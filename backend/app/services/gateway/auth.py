"""Sign-in for staff. There is no sign-up: each login is given out by whoever runs the system, as an
address in STAFF_DOMAIN and a password from the settings. Candidates have their own accounts.
"""

import asyncio
import hmac
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.shared.staff import issue_session

# role: scope. A department account sees only its own posts.
ROLES: dict[str, str | None] = {
    "controller": None,
    "finance": None,
    "scanning": None,
    "expert": None,
    "department": "Revenue",
}
DEFAULT_DOMAIN = "parikshahub.test"
FAILURE_DELAY = 1.0  # seconds; slows down password guessing

router = APIRouter(prefix="/auth")


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


@router.post("/login")
async def login(body: Login):
    secret = os.environ.get("SESSION_SECRET", "")
    email = body.email.strip().lower()
    role, _, domain = email.partition("@")
    expected = ""
    if role in ROLES and secret and domain == os.environ.get("STAFF_DOMAIN", DEFAULT_DOMAIN).lower():
        expected = os.environ.get(f"PASSWORD_{role.upper()}", "")
    if not expected or not hmac.compare_digest(body.password.encode(), expected.encode()):
        await asyncio.sleep(FAILURE_DELAY)
        raise HTTPException(401, "wrong email or password")
    scope = ROLES[role]
    return {
        "role": role,
        "scope": scope,
        "email": email,
        "session": issue_session(secret, role, scope, name=email),
    }
