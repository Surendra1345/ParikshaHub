from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.services.exam import ingest
from app.shared.staff import require_staff
from app.shared.storage import Storage

LARGEST_SHEET = 200_000  # bytes


class Review(BaseModel):
    answers: str = Field(pattern=ingest.ANSWER_PATTERN)
    reviewer: str = Field(min_length=1, max_length=60)


def build_router(sessions: ingest.Sessions, storage: Storage, token: str) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_staff(token))])

    @router.post("/batches", status_code=201)
    async def declare(manifest: ingest.Manifest):
        try:
            await ingest.declare(sessions, manifest)
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"declared": len(manifest.sheets)}

    @router.get("/batches/{batch_id}")
    async def state(batch_id: str):
        try:
            return await ingest.batch_state(sessions, batch_id)
        except ingest.NotFound as error:
            raise HTTPException(404, "batch not found") from error

    @router.post("/sheets/{barcode}/image")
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

    @router.post("/sheets/{barcode}/review")
    async def review(barcode: str, body: Review):
        try:
            await ingest.review(sessions, barcode, body.answers, body.reviewer)
        except ingest.NotFound as error:
            raise HTTPException(404, "sheet not found") from error
        except ingest.Conflict as error:
            raise HTTPException(409, str(error)) from error
        return {"status": "READ"}

    return router
