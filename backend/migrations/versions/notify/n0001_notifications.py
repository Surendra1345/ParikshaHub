"""contacts and notifications"""

import sqlalchemy as sa
from alembic import op

revision = "n0001"
down_revision = "0001"
branch_labels = None
depends_on = None


def column(name: str, type_, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, **kwargs)


def upgrade() -> None:
    op.create_table(
        "contact",
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("mobile", sa.String()),
    )
    op.create_table(
        "notification",
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("revision", sa.Integer(), primary_key=True, autoincrement=False),
        column("channel", sa.String(), primary_key=True),
        column("status", sa.String()),
        column("check_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "notification_open",
        "notification",
        ["check_at"],
        postgresql_where=sa.text("status IN ('PENDING', 'SENDING', 'SENT')"),
    )


def downgrade() -> None:
    op.drop_table("notification")
    op.drop_table("contact")
