"""index result rows by selected post"""

import sqlalchemy as sa
from alembic import op

revision = "p0002"
down_revision = "p0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("result_row", sa.Column("post", sa.String()))
    op.execute("UPDATE result_row SET post = result ->> 'post'")
    op.create_index("result_row_post", "result_row", ["revision", "post"])


def downgrade() -> None:
    op.drop_index("result_row_post", "result_row")
    op.drop_column("result_row", "post")
