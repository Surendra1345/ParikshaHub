"""upload batches, answer sheets and upload attempts"""

import sqlalchemy as sa
from alembic import op

revision = "e0001"
down_revision = "0001"
branch_labels = None
depends_on = None


def column(name: str, type_, *args, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, *args, **kwargs)


def upgrade() -> None:
    op.create_table(
        "upload_batch",
        column("id", sa.String(), primary_key=True),
        column("hub_id", sa.String()),
        column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "sheet",
        column("barcode", sa.String(), primary_key=True),
        column("batch_id", sa.String(), sa.ForeignKey("upload_batch.id")),
        column("applicant_id", sa.Uuid(), unique=True),
        column("shift", sa.Integer()),
        column("expected_sha256", sa.String()),
        column("stored_sha256", sa.String(), nullable=True),
        column("status", sa.String()),
        column("answers", sa.String(), nullable=True),
        column("note", sa.String(), nullable=True),
        column("reviewed_by", sa.String(), nullable=True),
        sa.CheckConstraint("shift BETWEEN 1 AND 3", name="sheet_shift"),
        sa.CheckConstraint("(status = 'READ') <= (answers IS NOT NULL)", name="sheet_read_has_answers"),
    )
    op.create_index("ix_sheet_batch_id", "sheet", ["batch_id"])
    op.create_table(
        "upload_attempt",
        column("id", sa.Integer(), primary_key=True, autoincrement=True),
        column("barcode", sa.String(), sa.ForeignKey("sheet.barcode")),
        column("sha256", sa.String()),
        column("outcome", sa.String()),
        column("received_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_upload_attempt_barcode", "upload_attempt", ["barcode"])


def downgrade() -> None:
    for table in ("upload_attempt", "sheet", "upload_batch"):
        op.drop_table(table)
