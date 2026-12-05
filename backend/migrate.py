"""Applies migrations to every service database, then checks the models match them."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config

SERVICES = ["registration", "allocation", "exam", "results", "notify"]
ROOT = Path(__file__).parent


def config_for(service: str) -> Config:
    """Shared migrations, followed by the service's own if it has any."""
    config = Config(ROOT / "alembic.ini")
    versions = ROOT / "migrations" / "versions"
    locations = [versions / "shared", versions / service]
    config.set_main_option("path_separator", "os")
    config.set_main_option("version_locations", os.pathsep.join(str(p) for p in locations if p.is_dir()))
    return config


def main() -> None:
    password = os.environ["SERVICE_DB_PASSWORD"]
    host = os.environ.get("DATABASE_HOST", "postgres:5432")
    for service in SERVICES:
        os.environ["DATABASE_URL"] = f"postgresql+psycopg://{service}_user:{password}@{host}/{service}_db"
        os.environ["MIGRATE_SERVICE"] = service
        print(f"migrating {service}_db", flush=True)
        config = config_for(service)
        command.upgrade(config, "head")
        command.check(config)


if __name__ == "__main__":
    main()
