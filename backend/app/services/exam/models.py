from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class ExamBase(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Batch(ExamBase):
    """A hub's list of what it is about to send."""

    __tablename__ = "upload_batch"

    id: Mapped[str] = mapped_column(primary_key=True)
    hub_id: Mapped[str]
    created_at: Mapped[datetime]


class Sheet(ExamBase):
    __tablename__ = "sheet"
    __table_args__ = (
        CheckConstraint("shift BETWEEN 1 AND 3", name="sheet_shift"),
        # Only a sheet that has been read carries answers, and every read sheet does.
        CheckConstraint("(status = 'READ') <= (answers IS NOT NULL)", name="sheet_read_has_answers"),
    )

    barcode: Mapped[str] = mapped_column(primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("upload_batch.id"), index=True)
    applicant_id: Mapped[UUID] = mapped_column(unique=True)  # one sheet per candidate
    shift: Mapped[int]
    expected_sha256: Mapped[str]
    stored_sha256: Mapped[str | None]
    status: Mapped[str]  # EXPECTED | UPLOADED | READ | NEEDS_REVIEW | CORRUPT
    answers: Mapped[str | None]
    note: Mapped[str | None]
    reviewed_by: Mapped[str | None]


class UploadAttempt(ExamBase):
    """Every file a hub sent and what became of it."""

    __tablename__ = "upload_attempt"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    barcode: Mapped[str] = mapped_column(ForeignKey("sheet.barcode"), index=True)
    sha256: Mapped[str]
    outcome: Mapped[str]  # stored | repeat | damaged | conflict
    received_at: Mapped[datetime]
