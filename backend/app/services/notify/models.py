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
    email: Mapped[str] = mapped_column(default="", server_default="")
    # Lets the candidate read their own messages.
    token_hash: Mapped[str] = mapped_column(default="", server_default="")


class Notification(NotifyBase):
    """Invariant 9: the key allows one message per candidate, subject and channel. The subject is a
    result revision, the version of an admit card, or the one fee payment."""

    __tablename__ = "notification"
    __table_args__ = (
        Index("notification_applicant", "applicant_id"),
        Index(
            "notification_open", "check_at", postgresql_where=text("status IN ('PENDING', 'SENDING', 'SENT')")
        ),
    )

    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True, default="result")  # result | card | paid | released
    revision: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    channel: Mapped[str] = mapped_column(primary_key=True)
    # PENDING | SENDING | SENT | DELIVERED | UNCONFIRMED; for mail also MAILED | NO_ADDRESS
    status: Mapped[str]
    check_at: Mapped[datetime]
    created_at: Mapped[datetime | None]
