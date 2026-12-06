"""the posts an applicant is applying for, in order of preference"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "r0003"
down_revision = "r0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The default only fills rows made before posts were asked for.
    op.add_column(
        "applicant",
        sa.Column("post_preferences", ARRAY(sa.String()), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("applicant", "post_preferences")
