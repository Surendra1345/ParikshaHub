"""candidate accounts and one-time codes"""

import sqlalchemy as sa
from alembic import op

revision = "r0004"
down_revision = "r0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("applicant", sa.Column("registration_no", sa.String()))
    op.add_column("applicant", sa.Column("password_hash", sa.String()))
    op.add_column("applicant", sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("applicant", sa.Column("locked_until", sa.DateTime(timezone=True)))
    op.create_unique_constraint("applicant_registration_no_key", "applicant", ["registration_no"])
    op.create_table(
        "otp_code",
        sa.Column("mobile", sa.String(), primary_key=True),
        sa.Column("code_hash", sa.String(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("otp_code")
    op.drop_constraint("applicant_registration_no_key", "applicant")
    for column in ("locked_until", "failed_logins", "password_hash", "registration_no"):
        op.drop_column("applicant", column)
