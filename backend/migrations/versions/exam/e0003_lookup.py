"""hash for finding a result by registration number and date of birth"""

import sqlalchemy as sa
from alembic import op

revision = "e0003"
down_revision = "e0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exam_candidate", sa.Column("lookup_hash", sa.String()))


def downgrade() -> None:
    op.drop_column("exam_candidate", "lookup_hash")
