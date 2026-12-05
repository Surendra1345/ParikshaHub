"""Writes docs/openapi.yaml from the running code, with the paths as the gateway serves them.

cd backend && .venv/bin/python -m app.tools.openapi > ../docs/openapi.yaml

JSON is valid YAML, so no extra library is needed.
"""

import importlib
import json
import os

DUMMY = {
    "DATABASE_URL": "postgresql+psycopg://u:p@localhost/db",
    "RABBITMQ_URL": "amqp://localhost/",
    "REDIS_URL": "redis://localhost/0",
    "STORAGE_URL": "http://localhost",
    "CARD_SECRET": "x",
    "STAFF_TOKEN": "x",
    "PAYMENT_GATEWAY_URL": "http://localhost",
    "PAYMENT_GATEWAY_SECRET": "x",
    "VENDOR_URL": "http://localhost",
    "CANDIDATE_KEY_SECRET": "x",
}
SERVICES = ("registration", "allocation", "exam", "results", "notify")
SKIP = ("/health", "/ready")


def spec() -> dict:
    os.environ.update({k: v for k, v in DUMMY.items() if k not in os.environ})
    paths: dict = {}
    schemas: dict = {}
    for name in ("gateway", *SERVICES):
        document = importlib.import_module(f"app.services.{name}.main").app.openapi()
        prefix = "" if name == "gateway" else f"/{name}"
        for path, operations in document["paths"].items():
            if path in SKIP or "{path}" in path:
                continue
            for operation in operations.values():
                operation["tags"] = [name]
                operation["operationId"] = f"{name}_{operation['operationId']}"
            paths[prefix + path] = operations
        schemas.update(document.get("components", {}).get("schemas", {}))
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "ParikshaHub",
            "version": "1.0",
            "description": "All paths go through the gateway (the web app serves it under /api). "
            "Staff calls send x-staff-token: a session from /auth/login (staff email and password) "
            "or the machine token. "
            "Candidate calls send x-applicant-token; account calls send x-account-token. "
            "Gateway and hub specific headers: "
            "x-signature (payment callback), x-sha256 (sheet upload, raw body).",
        },
        "paths": paths,
        "components": {"schemas": schemas},
    }


if __name__ == "__main__":
    print(json.dumps(spec(), indent=2))
