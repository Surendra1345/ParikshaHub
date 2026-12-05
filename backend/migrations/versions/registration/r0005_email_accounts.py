"""accounts signed in with an email address

The mobile sign-in columns and the otp_code table of r0004 are no longer used. They are left in
place so that an existing database loses nothing.
"""

import sqlalchemy as sa
from alembic import op

revision = "r0005"
down_revision = "r0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "email_code",
        sa.Column("email", sa.String(), primary_key=True),
        sa.Column("code_hash", sa.String(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.add_column("applicant", sa.Column("account_id", sa.Uuid(), sa.ForeignKey("account.id")))
    op.create_unique_constraint("applicant_account_id_key", "applicant", ["account_id"])


def downgrade() -> None:
    op.drop_constraint("applicant_account_id_key", "applicant")
    op.drop_column("applicant", "account_id")
    op.drop_table("email_code")
    op.drop_table("account")
