"""Controls for testing: move the shared clock and switch failures on. They exist only while
FAULTS_ENABLED is true, and only the machine token may use them.
"""

import os
from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, Field
from redis.asyncio import Redis

from app.shared.clock import OFFSET_KEY, SharedClock
from app.shared.faults import EXAM_DOWN
from app.shared.staff import require_staff

WORKER_KEYS = {"admit-card": "fault:admitcard", "scoring": "fault:scoring"}


class Moment(BaseModel):
    now: AwareDatetime


class Kills(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9-]{1,60}$")  # an allocation run ID, or an answer key version
    kills: int = Field(ge=0, le=20)


class Down(BaseModel):
    down: bool


def _allowed(request: Request) -> None:
    if os.environ.get("FAULTS_ENABLED") != "true":
        raise HTTPException(404, "test controls are switched off")
    require_staff(os.environ.get("STAFF_TOKEN", ""))(request.headers.get("x-staff-token"))


def _redis() -> Redis:
    return Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))


router = APIRouter(prefix="/test", dependencies=[Depends(_allowed)])


async def _clock(redis: Redis) -> dict:
    offset = float(await redis.get(OFFSET_KEY) or 0)
    now: datetime = await SharedClock(redis).now()
    return {"now": now, "offset_seconds": round(offset, 3)}


@router.get("/clock")
async def read_clock():
    async with _redis() as redis:
        return await _clock(redis)


@router.put("/clock")
async def set_clock(body: Moment):
    """Every service that asks the shared clock sees this time, and time carries on from it."""
    async with _redis() as redis:
        await SharedClock(redis).set(body.now)
        return await _clock(redis)


@router.delete("/clock")
async def reset_clock():
    async with _redis() as redis:
        await SharedClock(redis).reset()
        return await _clock(redis)


@router.put("/faults/workers/{worker}")
async def kill_workers(worker: Literal["admit-card", "scoring"], body: Kills):
    """The next so many workers to reach the fault point of this job kill themselves."""
    async with _redis() as redis:
        await redis.set(f"{WORKER_KEYS[worker]}:{body.key}", body.kills, ex=3600)
    return body


@router.put("/faults/exam")
async def exam_down(body: Down):
    """While down, the exam service refuses every request."""
    async with _redis() as redis:
        if body.down:
            await redis.set(EXAM_DOWN, 1, ex=3600)
        else:
            await redis.delete(EXAM_DOWN)
    return body


async def _pass_on(variable: str, default: str, method: str, path: str, request: Request) -> Response:
    async with httpx.AsyncClient(base_url=os.environ.get(variable, default), timeout=30) as client:
        try:
            answer = await client.request(
                method, path, content=await request.body(), headers={"content-type": "application/json"}
            )
        except httpx.HTTPError as error:
            raise HTTPException(502, "the simulator did not answer") from error
    return Response(answer.content, answer.status_code, media_type=answer.headers.get("content-type"))


GATEWAY_SIMULATOR = ("PAYMENT_GATEWAY_URL", "http://payment-gateway:3000")
MESSAGING = ("MESSAGING_URL", "http://messaging:3000")
DEPARTMENTS = ("DEPARTMENT_URL", "http://departments:3000")


@router.put("/faults/payments/{reference}")
async def payment_faults(reference: str, request: Request):
    """Slow answers, missing or repeated callbacks for one applicant (see the simulator)."""
    return await _pass_on(*GATEWAY_SIMULATOR, "PUT", f"/faults/{reference}", request)


@router.post("/payments/orders/{order_id}/callback")
async def send_callback(order_id: str, request: Request):
    return await _pass_on(*GATEWAY_SIMULATOR, "POST", f"/admin/orders/{order_id}/callback", request)


@router.put("/faults/messaging")
async def messaging_faults(request: Request):
    return await _pass_on(*MESSAGING, "PUT", "/faults", request)


@router.get("/messaging/ledger")
async def messaging_ledger(request: Request):
    return await _pass_on(*MESSAGING, "GET", "/ledger", request)


@router.put("/faults/departments")
async def department_faults(request: Request):
    return await _pass_on(*DEPARTMENTS, "PUT", "/faults", request)


@router.get("/departments/{code}/notices")
async def department_inbox(code: str, request: Request):
    return await _pass_on(*DEPARTMENTS, "GET", f"/departments/{code}/notices", request)
