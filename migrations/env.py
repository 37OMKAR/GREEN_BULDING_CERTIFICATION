from alembic import context
from sqlalchemy import create_engine
import os
from app.models import Base, database_url, normalise_url

def migration_url():
    """Migrations run as the schema owner (MIGRATION_DATABASE_URL); the running app uses DATABASE_URL as the restricted gb_app role."""
    return normalise_url(os.environ["MIGRATION_DATABASE_URL"]) if os.environ.get("MIGRATION_DATABASE_URL") else database_url()

target_metadata = Base.metadata

def run_migrations_offline():
    context.configure(url=migration_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction(): context.run_migrations()

def run_migrations_online():
    engine = create_engine(migration_url())
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata)
        with context.begin_transaction(): context.run_migrations()

if context.is_offline_mode(): run_migrations_offline()
else: run_migrations_online()
