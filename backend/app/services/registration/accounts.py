"""Candidate accounts: a one-time code proves the mobile number, a registration number and
password let the candidate come back from any device.

The access key other services check is derived from a server secret and the applicant ID, so
signing in can hand it out again although only its hash is stored.
"""

import asyncio
import base64
import hashlib
import hmac
import secrets
from datetime import date, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.registration.api import NewApplication, check_age, hash_token
from app.services.registration.models import Applicant, OtpCode
from app.services.registration.payments import Sessions
from app.shared.clock import Clock

CODE_LIFE = timedelta(minutes=5)
RESEND_WAIT = timedelta(seconds=30)
CODE_ATTEMPTS = 5
LOGIN_ATTEMPTS = 5
LOCKED_FOR = timedelta(minutes=15)

MOBILE = r"^[6-9]\d{9}$"


class SendCode(BaseModel):
    mobile: str = Field(pattern=MOBILE)


class Password(BaseModel):
    password: str = Field(min_length=8, max_length=100)
    otp: str = Field(pattern=r"^\d{6}$")


class Register(Password):
    application: NewApplication


class Reset(Password):
    registration_no: str = Field(max_length=20)
    mobile: str = Field(pattern=MOBILE)
    date_of_birth: date


class Login(BaseModel):
    registration_no: str = Field(max_length=20)
    password: str = Field(max_length=100)


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    return hmac.compare_digest(password_hash(password, bytes.fromhex(stored.split(":")[0])), stored)


def access_key(secret: str, applicant_id: UUID) -> str:
    digest = hmac.new(secret.encode(), str(applicant_id).encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


async def use_code(session: AsyncSession, now, mobile: str, code: str) -> bool:
    """True once for the right code. Wrong guesses are counted, so the caller must commit."""
    row = await session.get(OtpCode, mobile, with_for_update=True)
    if row is None or row.expires_at <= now or row.attempts >= CODE_ATTEMPTS:
        return False
    if not hmac.compare_digest(row.code_hash, hash_token(code)):
        row.attempts += 1
        return False
    await session.delete(row)
    return True


def build_account_router(
    sessions: Sessions, clock: Clock, secret: str, show_codes: bool, allow_reset: bool = True
) -> APIRouter:
    router = APIRouter()
    wrong_code = HTTPException(422, "the one-time code is wrong or has expired; ask for a new one")

    def signed_in(applicant: Applicant) -> dict:
        return {
            "applicant_id": applicant.id,
            "token": access_key(secret, applicant.id),
            "registration_no": applicant.registration_no,
        }

    @router.post("/otp")
    async def send_code(body: SendCode):
        now = await clock.now()
        code = f"{secrets.randbelow(1_000_000):06d}"
        async with sessions.begin() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:m))"), {"m": body.mobile})
            row = await session.get(OtpCode, body.mobile)
            if row and now - row.sent_at < RESEND_WAIT:
                raise HTTPException(429, "a code was just sent; wait half a minute")
            await session.merge(
                OtpCode(
                    mobile=body.mobile,
                    code_hash=hash_token(code),
                    sent_at=now,
                    expires_at=now + CODE_LIFE,
                    attempts=0,
                )
            )
        # There is no real SMS in this demonstration, so the code is shown on the screen instead.
        return {"sent": True, "demo_code": code if show_codes else None}

    @router.post("/accounts", status_code=201)
    async def register(body: Register):
        now = await clock.now()
        details = body.application
        check_age(details, now)
        async with sessions.begin() as session:
            accepted = await use_code(session, now, details.mobile, body.otp)
        if not accepted:
            raise wrong_code
        # scrypt is slow on purpose: it runs on a thread so other requests are not held up.
        hashed = await asyncio.to_thread(password_hash, body.password)
        async with sessions.begin() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:m))"), {"m": details.mobile})
            existing = await session.scalar(
                select(Applicant.registration_no).where(
                    Applicant.mobile == details.mobile,
                    Applicant.date_of_birth == details.date_of_birth,
                    func.lower(Applicant.name) == details.name.lower(),
                    Applicant.registration_no.is_not(None),
                )
            )
            if existing:
                raise HTTPException(409, f"you are already registered as {existing}; sign in instead")
            applicant_id = uuid4()
            applicant = Applicant(
                id=applicant_id,
                token_hash=hash_token(access_key(secret, applicant_id)),
                applied_at=now,
                status="PENDING_FEE",
                registration_no=f"PH26-{secrets.token_hex(4).upper()}",
                password_hash=hashed,
                **details.model_dump(exclude={"declaration"}),
            )
            session.add(applicant)
        return signed_in(applicant)

    @router.post("/login")
    async def login(body: Login):
        now = await clock.now()
        number = body.registration_no.strip().upper()
        wrong = HTTPException(401, "wrong registration number or password")
        locked = HTTPException(429, "too many wrong passwords; try again after 15 minutes")
        async with sessions() as session:
            found = await session.scalar(select(Applicant).where(Applicant.registration_no == number))
        if found is None:
            raise wrong
        if found.locked_until and found.locked_until > now:
            raise locked
        # Checked with no row lock or database connection held.
        right = await asyncio.to_thread(password_matches, body.password, found.password_hash)
        failure: HTTPException | None = None
        async with sessions.begin() as session:
            applicant = await session.get_one(Applicant, found.id, with_for_update=True)
            # Looked at again: guesses sent together must not get past the lock.
            if applicant.locked_until and applicant.locked_until > now:
                failure = locked
            elif not right:
                applicant.failed_logins += 1
                if applicant.failed_logins >= LOGIN_ATTEMPTS:
                    applicant.failed_logins, applicant.locked_until = 0, now + LOCKED_FOR
                failure = wrong
            else:
                applicant.failed_logins, applicant.locked_until = 0, None
        if failure:
            raise failure
        return signed_in(applicant)

    @router.post("/password-reset")
    async def reset(body: Reset):
        if not allow_reset:
            raise HTTPException(403, "password reset is switched off until a real SMS service is connected")
        now = await clock.now()
        hashed = await asyncio.to_thread(password_hash, body.password)
        async with sessions.begin() as session:
            accepted = await use_code(session, now, body.mobile, body.otp)
            applicant = await session.scalar(
                select(Applicant)
                .where(
                    Applicant.registration_no == body.registration_no.strip().upper(),
                    Applicant.mobile == body.mobile,
                    Applicant.date_of_birth == body.date_of_birth,
                )
                .with_for_update()
            )
            if accepted and applicant:
                applicant.password_hash = hashed
                applicant.failed_logins, applicant.locked_until = 0, None
        if not accepted:
            raise wrong_code
        if applicant is None:
            raise HTTPException(404, "these details do not match a registration")
        return signed_in(applicant)

    return router
