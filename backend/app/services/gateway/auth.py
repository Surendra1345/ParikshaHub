"""Sign-in for staff roles. Candidates use the access key of their own application instead."""

import asyncio
import hmac
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.shared.staff import issue_session

# username: (role, scope). A department account sees only its own posts.
ACCOUNTS: dict[str, tuple[str, str | None]] = {
    "controller": ("controller", None),
    "finance": ("finance", None),
    "scanning": ("scanning", None),
    "expert": ("expert", None),
    "department": ("department", "Revenue"),
}
FAILURE_DELAY = 1.0  # seconds; slows down password guessing

router = APIRouter(prefix="/auth")


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


@router.post("/login")
async def login(body: Login):
    secret = os.environ.get("SESSION_SECRET", "")
    expected = os.environ.get(f"PASSWORD_{body.username.upper()}", "")
    if body.username not in ACCOUNTS or not secret or not expected:
        expected = ""
    if not expected or not hmac.compare_digest(body.password.encode(), expected.encode()):
        await asyncio.sleep(FAILURE_DELAY)
        raise HTTPException(401, "wrong username or password")
    role, scope = ACCOUNTS[body.username]
    return {"role": role, "scope": scope, "session": issue_session(secret, role, scope)}
