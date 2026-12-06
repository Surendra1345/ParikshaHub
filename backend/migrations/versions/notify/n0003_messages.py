"""mail addresses, candidates' own message list"""

import sqlalchemy as sa
from alembic import op

revision = "n0003"
down_revision = "n0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contact", sa.Column("email", sa.String(), nullable=False, server_default=""))
    op.add_column("contact", sa.Column("token_hash", sa.String(), nullable=False, server_default=""))
    op.add_column("notification", sa.Column("created_at", sa.DateTime(timezone=True)))
    op.create_index("notification_applicant", "notification", ["applicant_id"])


def downgrade() -> None:
    op.drop_index("notification_applicant", "notification")
    op.drop_column("notification", "created_at")
    op.drop_column("contact", "token_hash")
    op.drop_column("contact", "email")
