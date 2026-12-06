"""registration number, printed on the admit card"""

import sqlalchemy as sa
from alembic import op

revision = "a0003"
down_revision = "a0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("candidate", sa.Column("registration_no", sa.String(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("candidate", "registration_no")
