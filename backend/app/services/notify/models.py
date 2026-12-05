from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class NotifyBase(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Contact(NotifyBase):
    __tablename__ = "contact"

    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    mobile: Mapped[str]


class Notification(NotifyBase):
    """Invariant 9: the key allows one message per candidate, subject and channel. The subject is a
    result revision, or the version of an admit card that stopped counting."""

    __tablename__ = "notification"
    __table_args__ = (
        Index(
            "notification_open", "check_at", postgresql_where=text("status IN ('PENDING', 'SENDING', 'SENT')")
        ),
    )

    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True, default="result")  # result | card
    revision: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    channel: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str]  # PENDING | SENDING | SENT | DELIVERED | UNCONFIRMED
    check_at: Mapped[datetime]
