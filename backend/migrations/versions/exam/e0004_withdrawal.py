"""decisions to leave a sheet out of scoring"""

import sqlalchemy as sa
from alembic import op

revision = "e0004"
down_revision = "e0003"
branch_labels = None
depends_on = None


def column(name: str, type_, *args, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, *args, **kwargs)


def upgrade() -> None:
    op.create_table(
        "sheet_decision",
        column("id", sa.Integer(), primary_key=True, autoincrement=True),
        column("barcode", sa.String(), sa.ForeignKey("sheet.barcode")),
        column("action", sa.String()),
        column("reason", sa.String(), nullable=True),
        column("officer", sa.String()),
        column("note", sa.String()),
        column("decided_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_sheet_decision_barcode", "sheet_decision", ["barcode"])


def downgrade() -> None:
    op.drop_table("sheet_decision")
