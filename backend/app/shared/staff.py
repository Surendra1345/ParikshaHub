"""A single shared staff token, until role sign-in is built."""

import hmac
import os
from collections.abc import Callable

from fastapi import Header, HTTPException

HEADER = "x-staff-token"


def require_staff(token: str) -> Callable:
    def check(x_staff_token: str | None = Header(None)) -> None:
        if x_staff_token is None or not hmac.compare_digest(x_staff_token.encode(), token.encode()):
            raise HTTPException(401, "staff token required")

    return check


def staff_token() -> str:
    return os.environ["STAFF_TOKEN"]
