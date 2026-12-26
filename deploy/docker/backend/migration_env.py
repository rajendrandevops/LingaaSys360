"""Image-only Alembic environment: exclusively a caller-injected connection."""

from alembic import context

connection = context.config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise RuntimeError("An explicitly verified online migration connection is required")
context.configure(
    connection=connection, target_metadata=None, transaction_per_migration=False
)
with context.begin_transaction():
    context.run_migrations()
