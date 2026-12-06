"""an answer key may carry its own answers for each shift"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e0005"
down_revision = "e0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("answer_key", sa.Column("shift_answers", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("answer_key", "shift_answers")
