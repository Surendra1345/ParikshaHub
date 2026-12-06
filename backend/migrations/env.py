import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.services.allocation.models import AllocationBase
from app.services.exam.models import ExamBase
from app.services.notify.models import NotifyBase
from app.services.registration.models import RegistrationBase
from app.services.results.models import ResultsBase
from app.shared.models import Base

# DATABASE_URL picks the database; MIGRATE_SERVICE picks which service's tables belong in it.
SERVICE_TABLES = {
    "registration": RegistrationBase.metadata,
    "allocation": AllocationBase.metadata,
    "exam": ExamBase.metadata,
    "results": ResultsBase.metadata,
    "notify": NotifyBase.metadata,
}

# No longer used, but kept in existing databases so that nothing is lost. The check ignores them.
RETIRED_TABLES = {"otp_code"}
RETIRED_COLUMNS = {
    ("applicant", "password_hash"),
    ("applicant", "failed_logins"),
    ("applicant", "locked_until"),
}


def include_name(name, type_, parent_names) -> bool:
    if type_ == "table":
        return name not in RETIRED_TABLES
    return type_ != "column" or (parent_names.get("table_name"), name) not in RETIRED_COLUMNS


engine = create_engine(os.environ["DATABASE_URL"], poolclass=pool.NullPool)
own = SERVICE_TABLES.get(os.environ.get("MIGRATE_SERVICE", ""))
metadata = [Base.metadata, *([own] if own is not None else [])]

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata, include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()
