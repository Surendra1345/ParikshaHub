"""Staff access. A person signs in at the gateway and gets a signed session naming their role;
every service checks it. The machine token is for the scenario runner and operators.
"""

import base64
import hashlib
import hmac
import json
import os
import time
from collections.abc import Callable

from fastapi import Header, HTTPException

HEADER = "x-staff-token"
SESSION_SECONDS = 8 * 3600


def _signature(body: str, secret: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def issue_session(
    secret: str, role: str, scope: str | None = None, now: float | None = None, name: str | None = None
) -> str:
    expires = int((now or time.time()) + SESSION_SECONDS)
    claims = {"role": role, "scope": scope, "name": name, "expires": expires}
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()
    return f"{body}.{_signature(body, secret)}"


def read_session(secret: str, session: str, now: float | None = None) -> dict | None:
    body, _, signature = session.partition(".")
    if not secret or not hmac.compare_digest(signature.encode(), _signature(body, secret).encode()):
        return None
    claims = json.loads(base64.urlsafe_b64decode(body))
    return claims if claims["expires"] > (now or time.time()) else None


def require_staff(token: str, *roles: str) -> Callable:
    """Lets in the machine token, or a signed-in person holding one of the roles."""

    def check(x_staff_token: str | None = Header(None)) -> dict:
        if x_staff_token is None:
            raise HTTPException(401, "sign in required")
        if token and hmac.compare_digest(x_staff_token.encode(), token.encode()):
            return {"role": "machine", "scope": None}
        claims = read_session(os.environ.get("SESSION_SECRET", ""), x_staff_token)
        if claims is None:
            raise HTTPException(401, "sign in required")
        if claims["role"] not in roles:
            raise HTTPException(403, "your role may not do this")
        return claims

    return check


def staff_token() -> str:
    return os.environ["STAFF_TOKEN"]
