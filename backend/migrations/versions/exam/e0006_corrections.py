"""a corrected revision: the same key, a different normalisation, naming the revision it corrects"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e0006"
down_revision = "e0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("result_revision_key_version_key", "result_revision", type_="unique")
    op.create_index("ix_result_revision_key_version", "result_revision", ["key_version"])
    op.add_column("result_revision", sa.Column("corrects", sa.Integer(), nullable=True))
    op.add_column("result_revision", sa.Column("normalisation", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("result_revision", "normalisation")
    op.drop_column("result_revision", "corrects")
    op.drop_index("ix_result_revision_key_version", "result_revision")
    op.create_unique_constraint("result_revision_key_version_key", "result_revision", ["key_version"])
