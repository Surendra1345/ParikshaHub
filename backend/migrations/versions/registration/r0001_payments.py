"""applicants, fee payments, gateway signals and refunds"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "r0001"
down_revision = "0001"
branch_labels = None
depends_on = None

OPEN = "status IN ('CREATED', 'PENDING')"


def moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "applicant",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("district_preferences", ARRAY(sa.String()), nullable=False),
        moment("applied_at"),
        sa.Column("status", sa.String(), nullable=False),
    )
    op.create_table(
        "payment",
        sa.Column("order_id", sa.String(), primary_key=True),
        sa.Column("applicant_id", sa.Uuid(), sa.ForeignKey("applicant.id"), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        moment("created_at"),
        moment("next_check_at"),
        sa.Column("checks", sa.Integer(), nullable=False),
    )
    op.create_index(
        "payment_one_captured",
        "payment",
        ["applicant_id"],
        unique=True,
        postgresql_where=sa.text("status = 'CAPTURED'"),
    )
    op.create_index(
        "payment_one_open", "payment", ["applicant_id"], unique=True, postgresql_where=sa.text(OPEN)
    )
    op.create_index("payment_due", "payment", ["next_check_at"], postgresql_where=sa.text(OPEN))
    op.create_table(
        "payment_signal",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.String(), sa.ForeignKey("payment.order_id"), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        moment("received_at"),
    )
    op.create_index("ix_payment_signal_order_id", "payment_signal", ["order_id"])
    op.create_table(
        "refund",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.String(), sa.ForeignKey("payment.order_id"), nullable=False, unique=True),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        moment("next_attempt_at"),
    )


def downgrade() -> None:
    for table in ("refund", "payment_signal", "payment", "applicant"):
        op.drop_table(table)
