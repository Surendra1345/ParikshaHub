"""publications and the result read model"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "p0001"
down_revision = "0001"
branch_labels = None
depends_on = None


def column(name: str, type_, *args, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, *args, **kwargs)


def upgrade() -> None:
    op.create_table(
        "publication",
        column("revision", sa.Integer(), primary_key=True, autoincrement=False),
        column("reason", sa.String()),
        column("release_at", sa.DateTime(timezone=True)),
        column("total", sa.Integer()),
        column("received", sa.Integer()),
        column("announced", sa.Boolean()),
    )
    op.create_table(
        "result_row",
        column("revision", sa.Integer(), sa.ForeignKey("publication.revision"), primary_key=True),
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("token_hash", sa.String()),
        column("result", JSONB()),
    )
    op.create_index("result_row_applicant", "result_row", ["applicant_id"])


def downgrade() -> None:
    op.drop_table("result_row")
    op.drop_table("publication")
