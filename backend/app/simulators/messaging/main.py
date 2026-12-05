"""Fake SMS and WhatsApp vendors. SMS silently loses about 2% of messages. State is in memory."""

import hashlib
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.shared.app import create_app

CHANNELS = ("sms", "whatsapp")


class Message(BaseModel):
    id: str
    to: str
    text: str


class Faults(BaseModel):
    sms_loss_percent: int = 2
    whatsapp_loss_percent: int = 2


def create_simulator(seed: str = "1") -> FastAPI:
    app = create_app("messaging")
    sent: dict[tuple[str, str], int] = {}
    faults = Faults()

    def lost(channel: str, message_id: str) -> bool:
        percent = faults.sms_loss_percent if channel == "sms" else faults.whatsapp_loss_percent
        digest = hashlib.sha256(f"{seed}:{channel}:{message_id}".encode()).digest()
        return int.from_bytes(digest[:4]) % 100 < percent

    def known(channel: str) -> None:
        if channel not in CHANNELS:
            raise HTTPException(404, "unknown channel")

    @app.put("/faults")
    async def set_faults(body: Faults):
        nonlocal faults
        faults = body
        return body

    @app.post("/{channel}/messages")
    async def send(channel: str, body: Message):
        known(channel)
        sent[channel, body.id] = sent.get((channel, body.id), 0) + 1
        return {"accepted": True}  # also for messages that will never arrive

    @app.get("/{channel}/messages/{message_id}")
    async def status(channel: str, message_id: str):
        known(channel)
        if (channel, message_id) not in sent:
            raise HTTPException(404, "never received")
        return {"delivered": not lost(channel, message_id)}

    @app.get("/ledger")
    async def ledger():
        return {"messages": len(sent), "sent_more_than_once": sum(n > 1 for n in sent.values())}

    return app


def app() -> FastAPI:
    return create_simulator(os.environ.get("SEED", "1"))
