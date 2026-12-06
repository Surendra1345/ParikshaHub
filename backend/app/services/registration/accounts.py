"""Candidate accounts. A code sent by mail proves the email address; the address and a password
sign the candidate in from any device. One account holds one application.

The access key other services check is derived from a server secret and the applicant ID, so
signing in can hand it out again although only its hash is stored.
"""

import asyncio
import base64
import hashlib
import hmac
import logging
import secrets
from datetime import date, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.registration.api import NewApplication, check_age, hash_token
from app.services.registration.models import Account, Applicant, EmailCode
from app.services.registration.payments import Sessions
from app.shared.clock import Clock
from app.shared.mail import MailUnavailable

log = logging.getLogger("parikshahub.accounts")

ACCOUNT_HEADER = "x-account-token"
SESSION_LIFE = timedelta(hours=8)
CODE_LIFE = timedelta(minutes=10)
RESEND_WAIT = timedelta(seconds=30)
CODE_ATTEMPTS = 5
LOGIN_ATTEMPTS = 5
LOCKED_FOR = timedelta(minutes=15)

EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Mailer(Protocol):
    async def send(self, to: str, subject: str, text: str) -> None: ...


class Address(BaseModel):
    email: str = Field(max_length=200, pattern=EMAIL)

    @field_validator("email")
    @classmethod
    def one_spelling(cls, value: str) -> str:
        """The same mailbox typed with capitals is the same account."""
        return value.strip().lower()


class SendCode(Address):
    purpose: Literal["register", "reset"]


class NewPassword(Address):
    password: str = Field(min_length=8, max_length=100)
    code: str = Field(pattern=r"^\d{6}$")


class Login(Address):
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


def _signature(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), f"account:{body}".encode(), hashlib.sha256).hexdigest()


def account_session(secret: str, account_id: UUID, now: datetime) -> str:
    body = f"{account_id}.{int((now + SESSION_LIFE).timestamp())}"
    return f"{body}.{_signature(secret, body)}"


def session_account(secret: str, session: str, now: datetime) -> UUID | None:
    body, _, signature = session.rpartition(".")
    if not body or not hmac.compare_digest(signature.encode(), _signature(secret, body).encode()):
        return None
    account_id, _, expires = body.partition(".")
    return UUID(account_id) if int(expires) > now.timestamp() else None


async def use_code(session: AsyncSession, now, email: str, code: str) -> bool:
    """True once for the right code. Wrong guesses are counted, so the caller must commit."""
    row = await session.get(EmailCode, email, with_for_update=True)
    if row is None or row.expires_at <= now or row.attempts >= CODE_ATTEMPTS:
        return False
    if not hmac.compare_digest(row.code_hash, hash_token(code)):
        row.attempts += 1
        return False
    await session.delete(row)
    return True


async def lock(session: AsyncSession, key: str) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})


def code_mail(purpose: str, code: str, registered: bool) -> tuple[str, str]:
    if purpose == "register" and registered:
        return (
            "You already have a ParikshaHub account",
            "Someone asked to create an account with this address, but you already have one. "
            "Sign in, or use 'Forgot password'. If this was not you, ignore this mail.",
        )
    action = "create your account" if purpose == "register" else "set a new password"
    return (
        "Your ParikshaHub code",
        f"Your code to {action} is {code}. It is valid for 10 minutes. "
        "Do not share it. If you did not ask for it, ignore this mail.",
    )


def build_account_router(sessions: Sessions, clock: Clock, secret: str, mailer: Mailer) -> APIRouter:
    router = APIRouter()
    wrong_code = HTTPException(422, "the code is wrong or has expired; ask for a new one")

    async def signed_in(session: AsyncSession, account: Account) -> dict:
        applicant = await session.scalar(select(Applicant).where(Applicant.account_id == account.id))
        return {
            "session": account_session(secret, account.id, await clock.now()),
            "email": account.email,
            "application": None if applicant is None else credentials(applicant),
        }

    def credentials(applicant: Applicant) -> dict:
        return {
            "applicant_id": str(applicant.id),
            "token": access_key(secret, applicant.id),
            "registration_no": applicant.registration_no,
        }

    async def current(token: str | None) -> UUID:
        account_id = session_account(secret, token or "", await clock.now())
        if account_id is None:
            raise HTTPException(401, "sign in required")
        return account_id

    @router.post("/accounts/code")
    async def send_code(body: SendCode):
        """The answer is the same whether or not the address has an account."""
        now = await clock.now()
        code = f"{secrets.randbelow(1_000_000):06d}"
        async with sessions.begin() as session:
            await lock(session, body.email)
            row = await session.get(EmailCode, body.email)
            if row and now - row.sent_at < RESEND_WAIT:
                raise HTTPException(429, "a code was just sent; wait half a minute")
            registered = await session.scalar(select(Account.id).where(Account.email == body.email))
            await session.merge(
                EmailCode(
                    email=body.email,
                    code_hash=hash_token(code),
                    sent_at=now,
                    expires_at=now + CODE_LIFE,
                    attempts=0,
                )
            )
        if body.purpose == "register" or registered:
            try:
                await mailer.send(body.email, *code_mail(body.purpose, code, registered is not None))
            except MailUnavailable as error:
                log.warning("a code mail could not be sent: %s", error)
                async with sessions.begin() as session:
                    # So that the candidate can ask again at once.
                    if row := await session.get(EmailCode, body.email):
                        await session.delete(row)
                raise HTTPException(503, "the mail could not be sent; try again shortly") from error
        return {"sent": True}

    @router.post("/accounts", status_code=201)
    async def create(body: NewPassword):
        now = await clock.now()
        async with sessions.begin() as session:
            accepted = await use_code(session, now, body.email, body.code)
        if not accepted:
            raise wrong_code
        # scrypt is slow on purpose: it runs on a thread so other requests are not held up.
        hashed = await asyncio.to_thread(password_hash, body.password)
        async with sessions.begin() as session:
            await lock(session, body.email)
            if await session.scalar(select(Account.id).where(Account.email == body.email)):
                raise HTTPException(409, "this email already has an account; sign in instead")
            account = Account(id=uuid4(), email=body.email, password_hash=hashed, created_at=now)
            session.add(account)
            await session.flush()
            return await signed_in(session, account)

    @router.post("/accounts/login")
    async def login(body: Login):
        now = await clock.now()
        wrong = HTTPException(401, "wrong email or password")
        locked = HTTPException(429, "too many wrong passwords; try again after 15 minutes")
        async with sessions() as session:
            found = await session.scalar(select(Account).where(Account.email == body.email))
        if found is None:
            raise wrong
        if found.locked_until and found.locked_until > now:
            raise locked
        # Checked with no row lock or database connection held.
        right = await asyncio.to_thread(password_matches, body.password, found.password_hash)
        failure: HTTPException | None = None
        answer: dict = {}
        async with sessions.begin() as session:
            account = await session.get_one(Account, found.id, with_for_update=True)
            # Looked at again: guesses sent together must not get past the lock.
            if account.locked_until and account.locked_until > now:
                failure = locked
            elif not right:
                account.failed_logins += 1
                if account.failed_logins >= LOGIN_ATTEMPTS:
                    account.failed_logins, account.locked_until = 0, now + LOCKED_FOR
                failure = wrong
            else:
                account.failed_logins, account.locked_until = 0, None
                answer = await signed_in(session, account)
        if failure:
            raise failure
        return answer

    @router.post("/accounts/password")
    async def reset(body: NewPassword):
        now = await clock.now()
        hashed = await asyncio.to_thread(password_hash, body.password)
        answer: dict | None = None
        async with sessions.begin() as session:
            accepted = await use_code(session, now, body.email, body.code)
            account = await session.scalar(
                select(Account).where(Account.email == body.email).with_for_update()
            )
            if accepted and account:
                account.password_hash = hashed
                account.failed_logins, account.locked_until = 0, None
                answer = await signed_in(session, account)
        if answer is None:
            raise wrong_code
        return answer

    @router.get("/account")
    async def mine(x_account_token: str | None = Header(None)):
        account_id = await current(x_account_token)
        async with sessions() as session:
            account = await session.get(Account, account_id)
            if account is None:
                raise HTTPException(401, "sign in required")
            return await signed_in(session, account)

    @router.post("/account/application", status_code=201)
    async def apply(body: NewApplication, x_account_token: str | None = Header(None)):
        account_id = await current(x_account_token)
        now = await clock.now()
        check_age(body, now)
        async with sessions.begin() as session:
            account = await session.get(Account, account_id, with_for_update=True)
            if account is None:
                raise HTTPException(401, "sign in required")
            if await session.scalar(select(Applicant.id).where(Applicant.account_id == account.id)):
                raise HTTPException(409, "you have already applied; see your account")
            # The same person must not apply twice from two accounts.
            await lock(session, body.mobile)
            if await _same_person(session, body.mobile, body.date_of_birth, body.name):
                raise HTTPException(409, "an application with this name, mobile and date of birth exists")
            applicant_id = uuid4()
            applicant = Applicant(
                id=applicant_id,
                account_id=account.id,
                token_hash=hash_token(access_key(secret, applicant_id)),
                applied_at=now,
                status="PENDING_FEE",
                registration_no=f"PH26-{secrets.token_hex(4).upper()}",
                # The proven address, whatever the form carried.
                **{**body.model_dump(exclude={"declaration"}), "email": account.email},
            )
            session.add(applicant)
        return credentials(applicant)

    return router


async def _same_person(session: AsyncSession, mobile: str, born: date, name: str) -> bool:
    found = await session.scalar(
        select(Applicant.id)
        .where(
            Applicant.mobile == mobile,
            Applicant.date_of_birth == born,
            func.lower(Applicant.name) == name.lower(),
            Applicant.account_id.is_not(None),
        )
        .limit(1)
    )
    return found is not None
