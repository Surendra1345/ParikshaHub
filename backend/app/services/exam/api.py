from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.services.exam import ingest, rebuild, scoring
from app.services.exam.marking import valid_key
from app.services.exam.sheet_image import QUESTIONS
from app.shared.staff import require_staff
from app.shared.storage import Storage

LARGEST_SHEET = 200_000  # bytes


class Review(BaseModel):
    answers: str = Field(pattern=ingest.ANSWER_PATTERN)
    reviewer: str | None = Field(None, min_length=1, max_length=60)  # operators' scripts only


class NewKey(BaseModel):
    answers: list[str]
    reason: str = Field(min_length=3, max_length=300)
    by_shift: dict[int, list[str]] | None = None  # a key for a shift that sat a different paper

    @field_validator("by_shift")
    @classmethod
    def shift_keys(cls, value: dict[int, list[str]] | None) -> dict[int, list[str]] | None:
        for shift, key in (value or {}).items():
            if shift not in (1, 2, 3):
                raise ValueError("shifts are 1, 2 and 3")
            if not valid_key(key):
                raise ValueError(f"shift {shift}: give {QUESTIONS} entries")
        return value

    @field_validator("answers")
    @classmethod
    def whole_key(cls, value: list[str]) -> list[str]:
        if not valid_key(value):
            raise ValueError(
                f"give {QUESTIONS} entries: accepted options such as A or AC, or X for a dropped question"
            )
        return value


class Correction(BaseModel):
    leave_out: list[str] = Field(min_length=1, max_length=5000)
    reason: str = Field(min_length=3, max_length=300)


class Withdrawal(BaseModel):
    reason: Literal["ABSENT", "LOST", "UNREADABLE"]
    officer: str | None = Field(None, min_length=2, max_length=60)  # operators' scripts only
    note: str = Field(default="", max_length=300)


class Restoration(BaseModel):
    officer: str | None = Field(None, min_length=2, max_length=60)  # operators' scripts only
    note: str = Field(default="", max_length=300)


class Release(BaseModel):
    release_at: AwareDatetime


def actor(who: dict, given: str | None) -> str:
    """The signed-in person is recorded, whatever the request says. The machine token must name one."""
    name = who.get("name") or given
    if not name:
        raise HTTPException(422, "say who is deciding this")
    return name


def build_router(sessions: ingest.Sessions, storage: Storage, token: str) -> APIRouter:
    router = APIRouter()

    # Routes that record who decided take the signed-in person.
    a_scanner = Depends(require_staff(token, "scanning"))
    the_controller = Depends(require_staff(token, "controller"))

    def only(*roles: str) -> list:
        return [Depends(require_staff(token, *roles))]

    @router.post("/batches", status_code=201, dependencies=only("scanning"))
    async def declare(manifest: ingest.Manifest):
        try:
            await ingest.declare(sessions, manifest)
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"declared": len(manifest.sheets)}

    @router.get("/batches/{batch_id}", dependencies=only("scanning"))
    async def state(batch_id: str):
        try:
            return await ingest.batch_state(sessions, batch_id)
        except ingest.NotFound as error:
            raise HTTPException(404, "batch not found") from error

    @router.post("/sheets/{barcode}/image", dependencies=only("scanning"))
    async def image(barcode: str, request: Request, x_sha256: str = Header()):
        content = await request.body()
        if len(content) > LARGEST_SHEET:
            raise HTTPException(413, "file too large for an answer sheet")
        try:
            return {"outcome": await ingest.receive(sessions, storage, barcode, x_sha256, content)}
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet is not in any manifest") from error
        except ingest.Damaged as error:
            raise HTTPException(422, "the file arrived damaged; send it again") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error

    @router.get("/sheets/{barcode}", dependencies=only("scanning", "controller"))
    async def sheet(barcode: str):
        try:
            return await ingest.sheet_state(sessions, barcode)
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet is not in any manifest") from error

    @router.get("/sheets/{barcode}/image", dependencies=only("scanning", "controller"))
    async def view_image(barcode: str):
        """The sheet as received (a grayscale PGM file), for a person to compare with what was read."""
        try:
            content = await ingest.image(sessions, storage, barcode)
        except ingest.NotFound as error:
            raise HTTPException(404, "no file has been received for this sheet") from error
        except ingest.Unavailable as error:
            raise HTTPException(503, "the stored file is missing or altered") from error
        return Response(content, media_type="image/x-portable-graymap")

    @router.post("/sheets/{barcode}/review")
    async def review(barcode: str, body: Review, who: dict = a_scanner):
        try:
            await ingest.review(sessions, barcode, body.answers, actor(who, body.reviewer))
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"status": "READ"}

    @router.get("/outstanding", dependencies=only("scanning", "controller"))
    async def outstanding():
        return await ingest.outstanding(sessions)

    @router.post("/sheets/{barcode}/withdraw")
    async def withdraw(barcode: str, body: Withdrawal, who: dict = the_controller):
        try:
            await ingest.withdraw(sessions, barcode, body.reason, actor(who, body.officer), body.note)
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"status": "WITHDRAWN"}

    @router.post("/sheets/{barcode}/restore")
    async def restore(barcode: str, body: Restoration, who: dict = the_controller):
        try:
            return {"status": await ingest.restore(sessions, barcode, actor(who, body.officer), body.note)}
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error

    @router.get("/attention", dependencies=only("scanning"))
    async def attention():
        return await ingest.attention(sessions)

    @router.get("/overview", dependencies=only("scanning", "expert", "controller"))
    async def overview():
        return await scoring.overview(sessions)

    @router.post("/keys", status_code=202, dependencies=only("expert"))
    async def key(body: NewKey):
        try:
            return {"version": await scoring.publish_key(sessions, body.answers, body.reason, body.by_shift)}
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error

    @router.post("/revisions/{number}/publish", status_code=202, dependencies=only("controller"))
    async def publish(number: int, body: Release):
        release_at: datetime = body.release_at
        try:
            return {"candidates": await scoring.publish_revision(sessions, number, release_at)}
        except ingest.NotFound as error:
            raise HTTPException(404, "revision not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error

    @router.post("/revisions/{number}/correct", status_code=201, dependencies=only("controller"))
    async def correct(number: int, body: Correction):
        """A published revision's normalisation was wrong: makes the next revision, to publish as usual."""
        try:
            made = await scoring.correct_normalisation(sessions, number, body.leave_out, body.reason)
            return {"revision": made}
        except ingest.NotFound as error:
            raise HTTPException(404, "revision not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error

    @router.get("/revisions/{number}/verify", dependencies=only("controller"))
    async def verify(number: int):
        """Works the merit list out again from the sheets and the key; changes nothing."""
        try:
            async with sessions() as session:
                return await rebuild.verify(session, number)
        except ingest.NotFound as error:
            raise HTTPException(404, "revision not found") from error

    @router.post("/revisions/{number}/rebuild", dependencies=only("controller"))
    async def rebuild_list(number: int):
        """Deletes the merit list, builds it again from history, and keeps it only if it matches."""
        try:
            async with sessions.begin() as session:
                report = await rebuild.wipe_and_rebuild(session, number)
                if not report["matches"]:
                    await session.rollback()
                return report
        except ingest.NotFound as error:
            raise HTTPException(404, "revision not found") from error

    return router
