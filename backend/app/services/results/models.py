from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class ResultsBase(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Publication(ResultsBase):
    __tablename__ = "publication"

    revision: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    reason: Mapped[str]
    release_at: Mapped[datetime]
    total: Mapped[int]
    received: Mapped[int]
    announced: Mapped[bool]


class ResultRow(ResultsBase):
    __tablename__ = "result_row"
    __table_args__ = (
        Index("result_row_applicant", "applicant_id"),
        Index("result_row_post", "revision", "post"),
        Index("result_row_lookup", "lookup_hash"),
    )

    revision: Mapped[int] = mapped_column(ForeignKey("publication.revision"), primary_key=True)
    applicant_id: Mapped[UUID] = mapped_column(primary_key=True)
    token_hash: Mapped[str]
    lookup_hash: Mapped[str | None]
    post: Mapped[str | None]  # copied out of the result so a department's list is indexed
    result: Mapped[dict] = mapped_column(JSONB)


class DepartmentNotice(ResultsBase):
    """What one department must be told about one revision."""

    __tablename__ = "department_notice"
    __table_args__ = (Index("department_notice_waiting", "status", "department_code"),)

    department_code: Mapped[str] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(ForeignKey("publication.revision"), primary_key=True)
    body: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str]  # PENDING | DELIVERED
    attempts: Mapped[int]
    next_attempt_at: Mapped[datetime]
    delivered_at: Mapped[datetime | None]
