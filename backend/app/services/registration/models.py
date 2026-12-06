from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import String

OPEN = ("CREATED", "PENDING")


class RegistrationBase(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Applicant(RegistrationBase):
    __tablename__ = "applicant"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    token_hash: Mapped[str]
    name: Mapped[str]
    date_of_birth: Mapped[date]
    guardian_name: Mapped[str]
    gender: Mapped[str]
    mobile: Mapped[str]
    email: Mapped[str]
    address: Mapped[str]
    pincode: Mapped[str]
    home_district: Mapped[str]
    qualification: Mapped[str]
    needs_wheelchair_access: Mapped[bool]
    needs_scribe: Mapped[bool]
    district_preferences: Mapped[list[str]] = mapped_column(ARRAY(String))
    post_preferences: Mapped[list[str]] = mapped_column(ARRAY(String))
    applied_at: Mapped[datetime]
    status: Mapped[str]  # PENDING_FEE | CONFIRMED
    # Set for people who applied through the portal, from their own account.
    registration_no: Mapped[str | None] = mapped_column(unique=True)
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("account.id"), unique=True)


class Payment(RegistrationBase):
    __tablename__ = "payment"
    __table_args__ = (
        # Invariant 1: the database itself allows one captured fee and one open order per applicant.
        Index(
            "payment_one_captured", "applicant_id", unique=True, postgresql_where=text("status = 'CAPTURED'")
        ),
        Index(
            "payment_one_open",
            "applicant_id",
            unique=True,
            postgresql_where=text("status IN ('CREATED', 'PENDING')"),
        ),
        Index("payment_due", "next_check_at", postgresql_where=text("status IN ('CREATED', 'PENDING')")),
    )

    order_id: Mapped[str] = mapped_column(primary_key=True)
    applicant_id: Mapped[UUID] = mapped_column(ForeignKey("applicant.id"))
    amount_paise: Mapped[int]
    status: Mapped[str]  # CREATED | PENDING | CAPTURED | FAILED | DUPLICATE_CAPTURE
    created_at: Mapped[datetime]
    next_check_at: Mapped[datetime]
    checks: Mapped[int] = mapped_column(default=0)


class PaymentSignal(RegistrationBase):
    """Everything the gateway told us, repeats included."""

    __tablename__ = "payment_signal"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("payment.order_id"), index=True)
    source: Mapped[str]  # callback | query
    status: Mapped[str]
    received_at: Mapped[datetime]


class Refund(RegistrationBase):
    __tablename__ = "refund"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # One refund per captured order, however often the capture is reported.
    order_id: Mapped[str] = mapped_column(ForeignKey("payment.order_id"), unique=True)
    amount_paise: Mapped[int]
    status: Mapped[str]  # PENDING | REFUNDED
    next_attempt_at: Mapped[datetime]


class Account(RegistrationBase):
    """How a candidate signs in. The email address was proved by a code sent to it."""

    __tablename__ = "account"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[datetime]
    failed_logins: Mapped[int] = mapped_column(default=0, server_default="0")
    locked_until: Mapped[datetime | None]


class EmailCode(RegistrationBase):
    """The latest one-time code mailed to an address. Only its hash is kept."""

    __tablename__ = "email_code"

    email: Mapped[str] = mapped_column(primary_key=True)
    code_hash: Mapped[str]
    sent_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    attempts: Mapped[int]
