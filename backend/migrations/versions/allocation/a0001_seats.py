"""centres, candidates, allocation runs and seat assignments"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "a0001"
down_revision = "0001"
branch_labels = None
depends_on = None


def column(name: str, type_, **kwargs) -> sa.Column:
    kwargs.setdefault("nullable", False)
    return sa.Column(name, type_, **kwargs)


def upgrade() -> None:
    op.create_table(
        "centre",
        column("id", sa.String(), primary_key=True),
        column("district", sa.String()),
        column("capacity", sa.Integer()),
        column("wheelchair_seats", sa.Integer()),
        column("scribe_places", sa.Integer()),
        sa.CheckConstraint(
            "capacity >= 0 AND wheelchair_seats BETWEEN 0 AND capacity AND scribe_places >= 0",
            name="centre_numbers",
        ),
    )
    op.create_table(
        "candidate",
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("applied_at", sa.DateTime(timezone=True)),
        column("district_preferences", ARRAY(sa.String())),
        column("needs_wheelchair_access", sa.Boolean()),
        column("needs_scribe", sa.Boolean()),
    )
    op.create_table(
        "allocation_run",
        column("id", sa.Uuid(), primary_key=True),
        column("status", sa.String()),
        column("requested_at", sa.DateTime(timezone=True)),
        column("finished_at", sa.DateTime(timezone=True), nullable=True),
        column("candidates", sa.Integer()),
        column("seated", sa.Integer()),
        column("unseated", sa.Integer()),
        column("outside_preference", sa.Integer()),
        column("input_hash", sa.String(), nullable=True),
        column("output_hash", sa.String(), nullable=True),
    )
    op.create_index(
        "allocation_run_one_active",
        "allocation_run",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )
    op.create_table(
        "assignment",
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("allocation_run.id"), primary_key=True),
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("centre_id", sa.String()),
        column("shift", sa.Integer()),
        column("seat_no", sa.Integer()),
        column("preference", sa.Integer()),
        sa.UniqueConstraint("run_id", "centre_id", "shift", "seat_no", name="assignment_one_per_seat"),
        sa.CheckConstraint("shift BETWEEN 1 AND 3 AND seat_no > 0", name="assignment_numbers"),
    )
    op.create_table(
        "unseated",
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("allocation_run.id"), primary_key=True),
        column("applicant_id", sa.Uuid(), primary_key=True),
        column("reason", sa.String()),
    )


def downgrade() -> None:
    for table in ("unseated", "assignment", "allocation_run", "candidate", "centre"):
        op.drop_table(table)
