"""notices about more than results"""

import sqlalchemy as sa
from alembic import op

revision = "n0002"
down_revision = "n0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notification", sa.Column("kind", sa.String(), nullable=False, server_default="result"))
    op.drop_constraint("notification_pkey", "notification", type_="primary")
    op.create_primary_key(
        "notification_pkey", "notification", ["applicant_id", "kind", "revision", "channel"]
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification WHERE kind <> 'result'")
    op.drop_constraint("notification_pkey", "notification", type_="primary")
    op.create_primary_key("notification_pkey", "notification", ["applicant_id", "revision", "channel"])
    op.drop_column("notification", "kind")
