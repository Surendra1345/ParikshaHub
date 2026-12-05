"""Stops a server start while any secret is missing, short or a published example.

Run by docker-compose.server.yml before anything else. Only names are printed, never values.
"""

import os
import re
import sys

SECRETS = (
    "POSTGRES_PASSWORD",
    "SERVICE_DB_PASSWORD",
    "RABBITMQ_PASSWORD",
    "PAYMENT_GATEWAY_SECRET",
    "STAFF_TOKEN",
    "CARD_SECRET",
    "SESSION_SECRET",
    "CANDIDATE_KEY_SECRET",
    "PASSWORD_CONTROLLER",
    "PASSWORD_FINANCE",
    "PASSWORD_SCANNING",
    "PASSWORD_EXPERT",
    "PASSWORD_DEPARTMENT",
    "DEPARTMENT_SECRET",
)
MINIMUM_LENGTH = 12
PUBLISHED = ("change_me", "local_")  # the values in this repository
SAFE = re.compile(r"[A-Za-z0-9_-]+")  # some values are placed inside connection URLs


def problems(environment) -> list[str]:
    found = []
    for name in SECRETS:
        value = environment.get(name, "")
        if len(value) < MINIMUM_LENGTH:
            found.append(f"{name} is missing or shorter than {MINIMUM_LENGTH} characters")
        elif value.startswith(PUBLISHED):
            found.append(f"{name} still holds an example value from the repository")
        elif not SAFE.fullmatch(value):
            found.append(f"{name} may only use letters, digits, - and _")
    return found


if __name__ == "__main__":
    found = problems(os.environ)
    for line in found:
        print(line)
    sys.exit(1 if found else 0)
