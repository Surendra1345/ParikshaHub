"""notices to recruiting departments, sent until accepted"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "p0004"
down_revision = "p0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "department_notice",
        sa.Column("department_code", sa.String(), primary_key=True),
        sa.Column("revision", sa.Integer(), sa.ForeignKey("publication.revision"), primary_key=True),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
    )
    op.create_index("department_notice_waiting", "department_notice", ["status", "department_code"])


def downgrade() -> None:
    op.drop_table("department_notice")
