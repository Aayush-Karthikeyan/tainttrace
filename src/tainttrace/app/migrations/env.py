"""Run migrations on the connection that tainttrace.app.schema opened as the owner role."""

from alembic import context

from tainttrace.app.tables import SCHEMA, metadata

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=metadata,
    version_table_schema=SCHEMA,
)
with context.begin_transaction():
    context.run_migrations()
