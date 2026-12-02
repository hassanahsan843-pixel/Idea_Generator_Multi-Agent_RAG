from alembic import context
from sqlalchemy import create_engine

from src.db import database_url
from src.models import Base

target_metadata = Base.metadata


def run_migrations() -> None:
    engine = create_engine(context.config.get_main_option("sqlalchemy.url") or database_url())
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
