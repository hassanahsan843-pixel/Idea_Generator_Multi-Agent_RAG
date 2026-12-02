from alembic import context
from sqlalchemy import create_engine

from kbcore.db import kb_db_url, metadata

target_metadata = metadata


def run_migrations_online() -> None:
    engine = create_engine(kb_db_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
