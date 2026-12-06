"""personal, contact, qualification and accessibility details on the application"""

import sqlalchemy as sa
from alembic import op

revision = "r0002"
down_revision = "r0001"
branch_labels = None
depends_on = None

TEXT = ("guardian_name", "gender", "mobile", "email", "address", "pincode", "home_district", "qualification")
FLAGS = ("needs_wheelchair_access", "needs_scribe")


def upgrade() -> None:
    # The defaults only fill rows made before these details were asked for.
    for name in TEXT:
        op.add_column("applicant", sa.Column(name, sa.String(), nullable=False, server_default=""))
    for name in FLAGS:
        op.add_column("applicant", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for name in (*TEXT, *FLAGS):
        op.drop_column("applicant", name)
