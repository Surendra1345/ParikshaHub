"""Telling staff that something needs a person."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.events import Event
from app.shared.mail import SmtpMailer


def make_alerter(mailer: SmtpMailer, address: str):
    """SheetRejected consumer. A mail that cannot be sent is tried again through the queue; a crash
    just after sending can therefore repeat an alert, which is better than losing one.
    """

    async def handle(session: AsyncSession, event: Event) -> None:
        data = event.payload
        await mailer.send(
            address,
            f"Answer sheet {data['barcode']} needs a new scan",
            f"Sheet {data['barcode']} of batch {data['batch_id']} cannot be read: {data['reason']}. "
            "Ask the hub to scan it again, or have the controller leave it out.",
        )

    return handle
