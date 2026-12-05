"""The recruiting departments, and how a notice to one of them is signed.

Each department has its own secret, derived from the board's, so one cannot forge another's notices.
"""

import hashlib
import hmac

from app.shared.posts import POSTS
from app.shared.signing import sign

SIGNATURE_HEADER = "x-parikshahub-signature"
TIMESTAMP_HEADER = "x-parikshahub-timestamp"
TOLERANCE = 300  # seconds a signed request stays acceptable

# Department code (the first part of its post codes) to name.
NAMES: dict[str, str] = {post.code.split("-")[0]: post.department for post in POSTS}


def department_secret(master: str, code: str) -> str:
    return hmac.new(master.encode(), f"department:{code}".encode(), hashlib.sha256).hexdigest()


def signed_headers(secret: str, body: bytes, timestamp: int) -> dict:
    return {
        TIMESTAMP_HEADER: str(timestamp),
        SIGNATURE_HEADER: sign(secret, f"{timestamp}.".encode() + body),
    }


def verify_notice(secret: str, body: bytes, timestamp: str, signature: str, now: float) -> bool:
    """What a department does before believing a notice."""
    if not timestamp.isdigit() or abs(now - int(timestamp)) > TOLERANCE:
        return False
    return hmac.compare_digest(sign(secret, f"{timestamp}.".encode() + body).encode(), signature.encode())
