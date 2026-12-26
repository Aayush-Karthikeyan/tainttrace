"""Let a new job continue an open investigation. Only one job of an investigation can be active."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("DROP INDEX tainttrace.jobs_one_per_investigation")
    op.execute("""
        CREATE UNIQUE INDEX jobs_one_active_per_investigation ON tainttrace.jobs (investigation_id)
            WHERE state IN ('queued', 'running', 'waiting')
    """)


def downgrade() -> None:
    op.execute("DROP INDEX tainttrace.jobs_one_active_per_investigation")
    # The older rule allows one job for each investigation, so only the newest one is kept.
    op.execute("""
        DELETE FROM tainttrace.jobs older USING tainttrace.jobs newer
        WHERE older.investigation_id = newer.investigation_id
            AND (older.created_at, older.id) < (newer.created_at, newer.id)
    """)
    op.execute("""
        CREATE UNIQUE INDEX jobs_one_per_investigation ON tainttrace.jobs (investigation_id)
            WHERE investigation_id IS NOT NULL
    """)
