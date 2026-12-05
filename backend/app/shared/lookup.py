"""What lets the results service find a candidate from what they can type on result day,
without holding registration numbers or dates of birth.
"""

import hashlib
from datetime import date


def lookup_hash(registration_no: str, date_of_birth: date) -> str:
    text = f"{registration_no.strip().upper()}|{date_of_birth.isoformat()}"
    return hashlib.sha256(text.encode()).hexdigest()
