"""index result rows by the registration lookup hash"""

import sqlalchemy as sa
from alembic import op

revision = "p0003"
down_revision = "p0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("result_row", sa.Column("lookup_hash", sa.String()))
    op.create_index("result_row_lookup", "result_row", ["lookup_hash"])


def downgrade() -> None:
    op.drop_index("result_row_lookup", "result_row")
    op.drop_column("result_row", "lookup_hash")
