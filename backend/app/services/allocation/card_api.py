"""What a candidate or someone at the centre gate can see. No staff token."""

import hashlib
import hmac
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Response

from app.services.allocation import cards
from app.services.allocation.card_pdf import signature_matches
from app.services.allocation.models import AdmitCard, CandidateRow, CentreRow
from app.services.allocation.runs import Sessions
from app.shared.schedule import sitting
from app.shared.storage import Storage


def build_card_router(sessions: Sessions, storage: Storage, secret: str) -> APIRouter:
    router = APIRouter()

    async def mine(applicant_id: UUID, token: str | None) -> tuple[AdmitCard | None, str | None]:
        async with sessions() as session:
            person = await session.get(CandidateRow, applicant_id)
            given = hashlib.sha256((token or "").encode()).hexdigest()
            # The same answer for "unknown" and "not yours" (invariant 10).
            if person is None or not person.token_hash or not hmac.compare_digest(person.token_hash, given):
                raise HTTPException(404, "no admit card found")
            card = await cards.live_card(session, applicant_id)
            centre = await session.get(CentreRow, card.centre_id) if card else None
        return card, centre.district if centre else None

    @router.get("/cards/mine/{applicant_id}")
    async def view(applicant_id: UUID, x_applicant_token: str | None = Header(None)):
        card, district = await mine(applicant_id, x_applicant_token)
        if card is None or card.status != "ISSUED":
            return {"status": "NOT_ISSUED", "stage": await cards.stage(sessions, applicant_id, card)}
        return {
            "status": "ISSUED",
            "card_id": card.id,
            "version": card.version,
            "district": district,
            "centre_id": card.centre_id,
            "shift": card.shift,
            "seat_no": card.seat_no,
            **sitting(card.shift),
        }

    @router.get("/cards/mine/{applicant_id}/pdf")
    async def download(applicant_id: UUID, x_applicant_token: str | None = Header(None)):
        card, _ = await mine(applicant_id, x_applicant_token)
        if card is None or card.status != "ISSUED":
            raise HTTPException(404, "no admit card found")
        pdf = await storage.get(cards.storage_key(card.id))
        if pdf is None or hashlib.sha256(pdf).hexdigest() != card.sha256:
            raise HTTPException(503, "the card file is not available")
        return Response(pdf, media_type="application/pdf")

    @router.get("/cards/verify")
    async def verify(card: UUID, sig: str):
        """The QR check. Looked up live, so a replaced card is refused at once."""
        if not signature_matches(secret, str(card), sig):
            return {"valid": False, "reason": "not a card issued by this board"}
        async with sessions() as session:
            row = await session.get(AdmitCard, card)
        if row is None or row.status != "ISSUED":
            return {"valid": False, "reason": "this card has been replaced or withdrawn"}
        return {
            "valid": True,
            "centre_id": row.centre_id,
            "shift": row.shift,
            "seat_no": row.seat_no,
            **sitting(row.shift),
        }

    return router
