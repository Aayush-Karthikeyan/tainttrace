"""Give the application role only what it needs and make history append-only."""

from alembic import op

revision = "0002"
down_revision = "0001"

APPEND_ONLY = ("scans", "findings", "review_events")
MUTABLE = {
    "investigations": "status, disposition, revision, recommendation, support, guard_reason, "
    "gap_count, model, model_digest, prompt_sha256, record, checkpoint_id, updated_at",
    "jobs": "investigation_id, state, lease_owner, lease_expires_at, attempts, last_error, "
    "updated_at",
}


def upgrade() -> None:
    for table in (*APPEND_ONLY, *MUTABLE):
        op.execute(f"GRANT SELECT, INSERT ON tainttrace.{table} TO tainttrace_app")
    for table, columns in MUTABLE.items():
        op.execute(f"GRANT UPDATE ({columns}) ON tainttrace.{table} TO tainttrace_app")
    op.execute("GRANT SELECT ON tainttrace.alembic_version TO tainttrace_app")
    # The missing permission stops the application. The trigger also stops the owner role.
    op.execute("""
        CREATE FUNCTION tainttrace.refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Rows in % are never changed or deleted.', TG_TABLE_NAME;
        END $$
    """)
    for table in APPEND_ONLY:
        op.execute(f"""
            CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON tainttrace.{table}
            FOR EACH ROW EXECUTE FUNCTION tainttrace.refuse_change()
        """)
        op.execute(f"""
            CREATE TRIGGER append_only_truncate BEFORE TRUNCATE ON tainttrace.{table}
            FOR EACH STATEMENT EXECUTE FUNCTION tainttrace.refuse_change()
        """)


def downgrade() -> None:
    for table in APPEND_ONLY:
        op.execute(f"DROP TRIGGER append_only ON tainttrace.{table}")
        op.execute(f"DROP TRIGGER append_only_truncate ON tainttrace.{table}")
    op.execute("DROP FUNCTION tainttrace.refuse_change()")
    for table in (*APPEND_ONLY, *MUTABLE, "alembic_version"):
        op.execute(f"REVOKE ALL ON tainttrace.{table} FROM tainttrace_app")
