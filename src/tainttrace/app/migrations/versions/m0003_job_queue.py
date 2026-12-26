"""Extend the job queue: scan and import jobs, leases with fences, waiting and job-first identities."""

from alembic import op

revision = "0003"
down_revision = "0002"

ACTIVE = "('queued', 'running', 'waiting')"


def upgrade() -> None:
    op.execute("ALTER TABLE tainttrace.jobs DROP CONSTRAINT jobs_investigation")
    op.execute("ALTER TABLE tainttrace.jobs ALTER COLUMN finding_id DROP NOT NULL")
    op.execute("""
        ALTER TABLE tainttrace.jobs
            ADD COLUMN kind text NOT NULL DEFAULT 'investigation',
            ADD COLUMN fence integer NOT NULL DEFAULT 0,
            ADD COLUMN not_before timestamptz NOT NULL DEFAULT now(),
            ADD COLUMN wait_reason text,
            ADD COLUMN payload json,
            ADD COLUMN scan_id uuid,
            ADD CONSTRAINT jobs_kind CHECK (kind IN ('investigation', 'scan', 'import')),
            ADD CONSTRAINT jobs_fence CHECK (fence >= 0),
            ADD CONSTRAINT jobs_kind_target CHECK ((kind = 'investigation') = (finding_id IS NOT NULL)),
            ADD CONSTRAINT jobs_payload CHECK ((kind = 'import') = (payload IS NOT NULL))
    """)
    op.execute(f"""
        CREATE UNIQUE INDEX jobs_one_active_project_job ON tainttrace.jobs (project_key)
            WHERE kind <> 'investigation' AND state IN {ACTIVE}
    """)
    op.execute("""
        CREATE UNIQUE INDEX jobs_one_per_investigation ON tainttrace.jobs (investigation_id)
            WHERE investigation_id IS NOT NULL
    """)
    op.execute("CREATE INDEX jobs_due ON tainttrace.jobs (state, not_before)")
    op.execute(
        "GRANT UPDATE (fence, not_before, wait_reason, scan_id) ON tainttrace.jobs TO tainttrace_app"
    )


def downgrade() -> None:
    op.execute("DROP INDEX tainttrace.jobs_due")
    op.execute("DROP INDEX tainttrace.jobs_one_per_investigation")
    op.execute("DROP INDEX tainttrace.jobs_one_active_project_job")
    op.execute("DELETE FROM tainttrace.jobs WHERE finding_id IS NULL")
    op.execute("""
        ALTER TABLE tainttrace.jobs
            DROP COLUMN kind, DROP COLUMN fence, DROP COLUMN not_before,
            DROP COLUMN wait_reason, DROP COLUMN payload, DROP COLUMN scan_id
    """)
    op.execute("ALTER TABLE tainttrace.jobs ALTER COLUMN finding_id SET NOT NULL")
    op.execute("""
        ALTER TABLE tainttrace.jobs ADD CONSTRAINT jobs_investigation
            FOREIGN KEY (investigation_id, finding_id)
            REFERENCES tainttrace.investigations (id, finding_id) NOT VALID
    """)
