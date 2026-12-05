import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.shared.models import Base

# DATABASE_URL picks which service's database is migrated.
engine = create_engine(os.environ["DATABASE_URL"], poolclass=pool.NullPool)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
