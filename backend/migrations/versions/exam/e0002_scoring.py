"""candidates, answer keys, scores, result revisions and merit"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "e0002"
down_revision = "e0001"
branch_labels = None
depends_on = None


def column(name: str, type_, *args, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, *args, **kwargs)


def number(name: str, *args, **kwargs) -> sa.Column:
    return column(name, sa.Integer(), *args, **kwargs)


def upgrade() -> None:
    moment = sa.DateTime(timezone=True)
    op.create_table(
        "exam_candidate",
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("date_of_birth", sa.String()),
        column("post_preferences", ARRAY(sa.String())),
        column("token_hash", sa.String()),
    )
    op.create_table(
        "answer_key",
        number("version", primary_key=True, autoincrement=False),
        column("answers", ARRAY(sa.String())),
        column("reason", sa.String()),
        column("published_at", moment),
    )
    op.create_table(
        "scoring_batch",
        number("key_version", sa.ForeignKey("answer_key.version"), primary_key=True),
        number("batch", primary_key=True, autoincrement=False),
        column("done", sa.Boolean()),
    )
    op.create_table(
        "score",
        column("barcode", sa.String(), sa.ForeignKey("sheet.barcode"), primary_key=True),
        number("key_version", sa.ForeignKey("answer_key.version"), primary_key=True),
        column("image_sha256", sa.String()),
        *(number(name) for name in ("correct", "wrong", "blank", "dropped", "quarters")),
    )
    op.create_index("ix_score_key_version", "score", ["key_version"])
    op.create_table(
        "result_revision",
        number("number", primary_key=True, autoincrement=False),
        number("key_version", sa.ForeignKey("answer_key.version"), unique=True),
        column("reason", sa.String()),
        column("created_at", moment),
        column("statistics", JSONB()),
        number("candidates"),
        column("release_at", moment, nullable=True),
    )
    op.create_table(
        "merit",
        number("revision", sa.ForeignKey("result_revision.number"), primary_key=True),
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("barcode", sa.String()),
        number("shift"),
        column("normalised", sa.Numeric(8, 2)),
        number("rank"),
        column("post", sa.String(), nullable=True),
        sa.UniqueConstraint("revision", "rank", name="merit_one_per_rank"),
    )


def downgrade() -> None:
    for table in ("merit", "result_revision", "score", "scoring_batch", "answer_key", "exam_candidate"):
        op.drop_table(table)
