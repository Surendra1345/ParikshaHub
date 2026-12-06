"""Draws one admit card. The same card always produces the same bytes."""

import hashlib
import hmac
import io
from dataclasses import dataclass
from urllib.parse import urlencode

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.shared.schedule import sitting

NAVY = HexColor("#0b2e63")
QR_SIZE = 120


@dataclass(frozen=True)
class Card:
    card_id: str
    version: int
    applicant_id: str
    name: str
    date_of_birth: str
    centre_id: str
    district: str
    shift: int
    seat_no: int
    registration_no: str = ""


def signature(secret: str, card_id: str) -> str:
    return hmac.new(secret.encode(), card_id.encode(), hashlib.sha256).hexdigest()[:32]


def signature_matches(secret: str, card_id: str, given: str) -> bool:
    return hmac.compare_digest(signature(secret, card_id).encode(), given.encode())


def check_address(public_url: str, secret: str, card_id: str) -> str:
    """What the QR code holds: a signed card ID and nothing about the person."""
    return f"{public_url}/verify?{urlencode({'card': card_id, 'sig': signature(secret, card_id)})}"


def render(card: Card, qr_text: str) -> bytes:
    buffer = io.BytesIO()
    page = Canvas(buffer, pagesize=A4, invariant=1)
    width, height = A4
    page.setFillColor(NAVY)
    page.rect(0, height - 90, width, 90, fill=1, stroke=0)
    page.setFillColorRGB(1, 1, 1)
    page.setFont("Helvetica-Bold", 18)
    page.drawString(40, height - 45, "Saptagiri State Recruitment Board")
    page.setFont("Helvetica", 11)
    page.drawString(40, height - 68, "Combined Recruitment Examination - Admit Card (demonstration)")

    page.setFillColorRGB(0, 0, 0)
    when = sitting(card.shift)
    rows = [
        ("Name", card.name or "Not recorded"),
        ("Date of birth", card.date_of_birth or "Not recorded"),
        ("Registration number", card.registration_no or card.applicant_id),
        ("Exam district", card.district),
        ("Centre", card.centre_id),
        ("Shift", f"{card.shift} of 3"),
        ("Exam date", when["exam_date"]),
        ("Report by", when["reporting_time"]),
        ("Exam starts", when["start_time"]),
        ("Seat number", str(card.seat_no)),
        ("Card version", str(card.version)),
    ]
    y = height - 140
    for label, value in rows:
        page.setFont("Helvetica", 10)
        page.drawString(40, y, label)
        page.setFont("Helvetica-Bold", 11)
        page.drawString(170, y, value)
        y -= 24

    page.rect(width - 150, height - 250, 110, 130)
    page.setFont("Helvetica", 9)
    page.drawCentredString(width - 95, height - 188, "Photograph")

    code = QrCodeWidget(qr_text)
    left, bottom, right, top = code.getBounds()
    drawing = Drawing(
        QR_SIZE, QR_SIZE, transform=[QR_SIZE / (right - left), 0, 0, QR_SIZE / (top - bottom), 0, 0]
    )
    drawing.add(code)
    renderPDF.draw(drawing, page, 40, y - QR_SIZE - 10)
    page.setFont("Helvetica", 9)
    page.drawString(40, y - QR_SIZE - 26, "Scan to check that this card is still valid.")
    page.showPage()
    page.save()
    return buffer.getvalue()
