"""Applies migrations to every service database, then checks the models match them."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config

SERVICES = ["registration", "allocation", "exam", "results", "notify"]

config = Config(Path(__file__).with_name("alembic.ini"))
password = os.environ["SERVICE_DB_PASSWORD"]
host = os.environ.get("DATABASE_HOST", "postgres:5432")

for service in SERVICES:
    os.environ["DATABASE_URL"] = f"postgresql+psycopg://{service}_user:{password}@{host}/{service}_db"
    print(f"migrating {service}_db", flush=True)
    command.upgrade(config, "head")
    command.check(config)
