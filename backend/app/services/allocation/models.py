from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class AllocationBase(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class CentreRow(AllocationBase):
    __tablename__ = "centre"
    __table_args__ = (
        CheckConstraint(
            "capacity >= 0 AND wheelchair_seats BETWEEN 0 AND capacity AND scribe_places >= 0",
            name="centre_numbers",
        ),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    district: Mapped[str]
    capacity: Mapped[int]
    wheelchair_seats: Mapped[int]
    scribe_places: Mapped[int]


class CandidateRow(AllocationBase):
    """Learned from FeeSettled: only people who paid (or were waived) are given seats."""

    __tablename__ = "candidate"

    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    applied_at: Mapped[datetime]
    district_preferences: Mapped[list[str]] = mapped_column(ARRAY(String))
    needs_wheelchair_access: Mapped[bool]
    needs_scribe: Mapped[bool]
    # Printed on the admit card, and what lets the candidate fetch it.
    name: Mapped[str] = mapped_column(default="")
    date_of_birth: Mapped[str] = mapped_column(default="")
    token_hash: Mapped[str] = mapped_column(default="")
    registration_no: Mapped[str] = mapped_column(default="")


class Run(AllocationBase):
    __tablename__ = "allocation_run"
    __table_args__ = (
        Index("allocation_run_one_active", "status", unique=True, postgresql_where=text("status = 'ACTIVE'")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    status: Mapped[str]  # REQUESTED | COMPLETE | INCOMPLETE | ACTIVE | SUPERSEDED
    requested_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    candidates: Mapped[int] = mapped_column(default=0)
    seated: Mapped[int] = mapped_column(default=0)
    unseated: Mapped[int] = mapped_column(default=0)
    outside_preference: Mapped[int] = mapped_column(default=0)
    input_hash: Mapped[str | None]
    output_hash: Mapped[str | None]


class Assignment(AllocationBase):
    __tablename__ = "assignment"
    # Invariants 2 and 3: within a run, one seat per candidate and one candidate per seat.
    __table_args__ = (
        UniqueConstraint("run_id", "centre_id", "shift", "seat_no", name="assignment_one_per_seat"),
        CheckConstraint("shift BETWEEN 1 AND 3 AND seat_no > 0", name="assignment_numbers"),
    )

    run_id: Mapped[UUID] = mapped_column(ForeignKey("allocation_run.id"), primary_key=True)
    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    centre_id: Mapped[str]
    shift: Mapped[int]
    seat_no: Mapped[int]
    preference: Mapped[int]


class UnseatedRow(AllocationBase):
    __tablename__ = "unseated"

    run_id: Mapped[UUID] = mapped_column(ForeignKey("allocation_run.id"), primary_key=True)
    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    reason: Mapped[str]


class AdmitCard(AllocationBase):
    __tablename__ = "admit_card"
    __table_args__ = (
        # No duplicates: one card per version, and only one that is not revoked.
        UniqueConstraint("applicant_id", "version", name="admit_card_version"),
        Index(
            "admit_card_one_live",
            "applicant_id",
            unique=True,
            postgresql_where=text("status <> 'REVOKED'"),
        ),
        Index("admit_card_batch", "run_id", "batch"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("allocation_run.id"))
    applicant_id: Mapped[UUID]
    version: Mapped[int]
    batch: Mapped[int]
    status: Mapped[str]  # QUEUED | ISSUED | REVOKED
    centre_id: Mapped[str]
    shift: Mapped[int]
    seat_no: Mapped[int]
    sha256: Mapped[str | None]
    issued_at: Mapped[datetime | None]
