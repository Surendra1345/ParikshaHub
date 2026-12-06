from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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
    status: Mapped[str]  # EXPECTED | UPLOADED | READ | NEEDS_REVIEW | CORRUPT | WITHDRAWN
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


class SheetDecision(ExamBase):
    """Every time a person left a sheet out of scoring, or put it back."""

    __tablename__ = "sheet_decision"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    barcode: Mapped[str] = mapped_column(ForeignKey("sheet.barcode"), index=True)
    action: Mapped[str]  # WITHDRAWN | RESTORED
    reason: Mapped[str | None]  # ABSENT | LOST | UNREADABLE
    officer: Mapped[str]
    note: Mapped[str]
    decided_at: Mapped[datetime]


class ExamCandidate(ExamBase):
    """Learned from FeeSettled: needed to break ties, choose posts and authorise result views."""

    __tablename__ = "exam_candidate"

    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    date_of_birth: Mapped[str]
    post_preferences: Mapped[list[str]] = mapped_column(ARRAY(String))
    token_hash: Mapped[str]
    lookup_hash: Mapped[str | None]


class AnswerKey(ExamBase):
    __tablename__ = "answer_key"

    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    answers: Mapped[list[str]] = mapped_column(ARRAY(String))  # used by every shift without its own key
    reason: Mapped[str]
    published_at: Mapped[datetime]
    shift_answers: Mapped[dict | None] = mapped_column(JSONB)  # {"1": [...], "2": [...]}: a paper per shift

    def for_shift(self, shift: int) -> list[str]:
        return (self.shift_answers or {}).get(str(shift), self.answers)


class ScoringBatch(ExamBase):
    __tablename__ = "scoring_batch"

    key_version: Mapped[int] = mapped_column(ForeignKey("answer_key.version"), primary_key=True)
    batch: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    done: Mapped[bool]


class Score(ExamBase):
    """Invariant 4: one score per sheet and key. Invariant 5: it names the image and the key."""

    __tablename__ = "score"

    barcode: Mapped[str] = mapped_column(ForeignKey("sheet.barcode"), primary_key=True)
    key_version: Mapped[int] = mapped_column(ForeignKey("answer_key.version"), primary_key=True, index=True)
    image_sha256: Mapped[str]
    correct: Mapped[int]
    wrong: Mapped[int]
    blank: Mapped[int]
    dropped: Mapped[int]
    quarters: Mapped[int]


class Revision(ExamBase):
    """One normalisation and merit list. Never edited: a correction is the next number."""

    __tablename__ = "result_revision"

    number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # One revision per key, plus corrections of its normalisation (those name the revision they correct).
    key_version: Mapped[int] = mapped_column(ForeignKey("answer_key.version"), index=True)
    reason: Mapped[str]
    created_at: Mapped[datetime]
    statistics: Mapped[dict] = mapped_column(JSONB)
    candidates: Mapped[int]
    release_at: Mapped[datetime | None]
    corrects: Mapped[int | None]
    normalisation: Mapped[dict | None] = mapped_column(JSONB)  # {"exclude_from_statistics": [barcodes]}


class Merit(ExamBase):
    __tablename__ = "merit"
    __table_args__ = (UniqueConstraint("revision", "rank", name="merit_one_per_rank"),)

    revision: Mapped[int] = mapped_column(ForeignKey("result_revision.number"), primary_key=True)
    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    barcode: Mapped[str]
    shift: Mapped[int]
    normalised: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    rank: Mapped[int]
    post: Mapped[str | None]
