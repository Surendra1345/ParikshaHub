"""admit cards, and the candidate details printed on them"""

import sqlalchemy as sa
from alembic import op

revision = "a0002"
down_revision = "a0001"
branch_labels = None
depends_on = None

DETAILS = ("name", "date_of_birth", "token_hash")


def column(name: str, type_, nullable: bool = False, **kwargs) -> sa.Column:
    return sa.Column(name, type_, nullable=nullable, **kwargs)


def upgrade() -> None:
    for name in DETAILS:
        op.add_column("candidate", column(name, sa.String(), server_default=""))
    op.create_table(
        "admit_card",
        column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("allocation_run.id"), nullable=False),
        column("applicant_id", sa.Uuid()),
        column("version", sa.Integer()),
        column("batch", sa.Integer()),
        column("status", sa.String()),
        column("centre_id", sa.String()),
        column("shift", sa.Integer()),
        column("seat_no", sa.Integer()),
        column("sha256", sa.String(), nullable=True),
        column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("applicant_id", "version", name="admit_card_version"),
    )
    op.create_index(
        "admit_card_one_live",
        "admit_card",
        ["applicant_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'REVOKED'"),
    )
    op.create_index("admit_card_batch", "admit_card", ["run_id", "batch"])


def downgrade() -> None:
    op.drop_table("admit_card")
    for name in DETAILS:
        op.drop_column("candidate", name)
