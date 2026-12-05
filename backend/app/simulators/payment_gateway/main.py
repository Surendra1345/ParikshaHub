"""A fake payment gateway with switches for failure. State is in memory and lost on restart.

Faults are set per reference (the applicant), so one scenario never disturbs another.
"""

import asyncio
import json
import logging
import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.shared.app import create_app
from app.shared.signing import HEADER, sign

log = logging.getLogger("parikshahub.gateway-sim")


class Faults(BaseModel):
    outcome: Literal["SUCCESS", "FAILED"] = "SUCCESS"
    response_delay: float = 0  # longer than the caller's timeout makes the call "time out"
    callbacks: int = 1  # callbacks sent automatically; 2 or more sends repeats
    query_status: str | None = None  # make the status query disagree


class Order(BaseModel):
    order_id: str
    reference: str
    amount_paise: int


class RefundRequest(BaseModel):
    idempotency_key: str
    amount_paise: int


def create_simulator(secret: str, callback_url: str) -> FastAPI:
    app = create_app("payment-gateway")
    faults: dict[str, Faults] = {}
    orders: dict[str, dict] = {}
    background: set[asyncio.Task] = set()

    async def send_callback(order_id: str) -> int | None:
        order = orders[order_id]
        body = json.dumps(
            {"order_id": order_id, "status": order["status"], "amount_paise": order["amount_paise"]}
        ).encode()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                headers = {HEADER: sign(secret, body), "content-type": "application/json"}
                return (await client.post(callback_url, content=body, headers=headers)).status_code
        except httpx.HTTPError:
            log.warning("callback for %s could not be delivered", order_id)
            return None

    async def callbacks_later(order_id: str, count: int) -> None:
        for _ in range(count):
            await asyncio.sleep(0.3)
            await send_callback(order_id)

    @app.put("/faults/{reference}")
    async def set_faults(reference: str, body: Faults):
        faults[reference] = body
        return body

    @app.post("/orders")
    async def create_order(body: Order):
        plan = faults.get(body.reference, Faults())
        if body.order_id not in orders:  # the same order ID never charges twice
            orders[body.order_id] = {**body.model_dump(), "status": plan.outcome, "refunds": {}}
            if plan.callbacks:
                task = asyncio.create_task(callbacks_later(body.order_id, plan.callbacks))
                background.add(task)
                task.add_done_callback(background.discard)
        await asyncio.sleep(plan.response_delay)
        return {"order_id": body.order_id}

    @app.get("/orders/{order_id}")
    async def order_status(order_id: str):
        if order_id not in orders:
            raise HTTPException(404, "unknown order")
        plan = faults.get(orders[order_id]["reference"], Faults())
        return {"order_id": order_id, "status": plan.query_status or orders[order_id]["status"]}

    @app.post("/orders/{order_id}/refunds")
    async def refund(order_id: str, body: RefundRequest):
        if order_id not in orders:
            raise HTTPException(404, "unknown order")
        orders[order_id]["refunds"].setdefault(body.idempotency_key, body.amount_paise)
        return {"refunded": True}

    @app.post("/admin/orders/{order_id}/callback")
    async def callback_now(order_id: str):
        if order_id not in orders:
            raise HTTPException(404, "unknown order")
        return {"delivered_status": await send_callback(order_id)}

    @app.get("/admin/references/{reference}")
    async def ledger(reference: str):
        mine = [o for o in orders.values() if o["reference"] == reference]
        return {
            "orders": len(mine),
            "charges": sum(o["status"] == "SUCCESS" for o in mine),
            "refunds": sum(len(o["refunds"]) for o in mine),
        }

    return app


def app() -> FastAPI:
    return create_simulator(os.environ["PAYMENT_GATEWAY_SECRET"], os.environ["CALLBACK_URL"])
