"""A fake server for every recruiting department. It verifies each notice, keeps one copy of each
and can be switched off per department. State is in memory.
"""

import json
import os
import time

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from app.shared.app import create_app
from app.shared.departments import (
    NAMES,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    department_secret,
    verify_notice,
)


class Faults(BaseModel):
    down: list[str] = []  # department codes that answer nothing but errors


def create_simulator(secret: str) -> FastAPI:
    app = create_app("departments")
    inbox: dict[str, dict[str, dict]] = {}
    repeats: dict[str, int] = {}
    faults = Faults()

    def known(code: str) -> None:
        if code not in NAMES:
            raise HTTPException(404, "unknown department")

    @app.put("/faults")
    async def set_faults(body: Faults):
        nonlocal faults
        faults = body
        return body

    @app.post("/departments/{code}/notices")
    async def receive(code: str, request: Request):
        known(code)
        if code in faults.down:
            raise HTTPException(503, "this department's server is down")
        body = await request.body()
        if not verify_notice(
            department_secret(secret, code),
            body,
            request.headers.get(TIMESTAMP_HEADER, ""),
            request.headers.get(SIGNATURE_HEADER, ""),
            time.time(),
        ):
            raise HTTPException(401, "bad signature")
        notice = json.loads(body)
        kept = inbox.setdefault(code, {})
        if notice["notice_id"] in kept:
            repeats[code] = repeats.get(code, 0) + 1
        kept[notice["notice_id"]] = notice
        return {"accepted": True}

    @app.get("/departments/{code}/notices")
    async def listed(code: str):
        known(code)
        ordered = sorted(inbox.get(code, {}).values(), key=lambda n: n["revision"])
        return {"department": NAMES[code], "repeats": repeats.get(code, 0), "notices": ordered}

    return app


def app() -> FastAPI:
    return create_simulator(os.environ["DEPARTMENT_SECRET"])
