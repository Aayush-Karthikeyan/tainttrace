"""Tables that hold a copy of the reviews for lists, search and history.

LangGraph checkpoints decide the state of a review. These rows are derived from them.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

SCHEMA, CHECKPOINTS = "tainttrace", "langgraph"
metadata = sa.MetaData(schema=SCHEMA)
SHA256 = "~ '^[0-9a-f]{64}$'"
ACTIVE_JOB = "state IN ('queued', 'running', 'waiting')"
_time = TIMESTAMP(timezone=True)


def _created() -> sa.Column:
    return sa.Column("created_at", _time, nullable=False, server_default=sa.func.now())


scans = sa.Table(
    "scans",
    metadata,
    sa.Column("id", UUID, primary_key=True),
    sa.Column("project_key", sa.Text, nullable=False),
    sa.Column("snapshot_sha256", sa.Text, nullable=False),
    sa.Column("source", sa.Text, nullable=False),
    sa.Column("scanner_version", sa.Text),
    sa.Column("finding_hashes", sa.JSON, nullable=False),
    _created(),
    sa.UniqueConstraint("id", "project_key", name="scans_id_project"),
    sa.CheckConstraint(f"snapshot_sha256 {SHA256}", name="scans_snapshot"),
    sa.CheckConstraint("source IN ('local', 'imported')", name="scans_source"),
)

findings = sa.Table(
    "findings",
    metadata,
    sa.Column("id", UUID, primary_key=True),
    sa.Column("scan_id", UUID, nullable=False),
    sa.Column("project_key", sa.Text, nullable=False),
    sa.Column("engine_finding_id", sa.Text, nullable=False),
    sa.Column("rule_id", sa.Text, nullable=False),
    sa.Column("path", sa.Text, nullable=False),
    sa.Column("start_line", sa.Integer, nullable=False),
    sa.Column("end_line", sa.Integer, nullable=False),
    sa.Column("severity", sa.Text, nullable=False),
    sa.Column("message", sa.Text, nullable=False),
    sa.Column("finding", sa.JSON, nullable=False),
    _created(),
    # The project is part of each key, so a row can never point into another project.
    sa.ForeignKeyConstraint(
        ["scan_id", "project_key"], [scans.c.id, scans.c.project_key], name="findings_scan"
    ),
    sa.UniqueConstraint("scan_id", "engine_finding_id", name="findings_once_per_scan"),
    sa.UniqueConstraint("id", "project_key", name="findings_id_project"),
)

investigations = sa.Table(
    "investigations",
    metadata,
    sa.Column("id", UUID, primary_key=True),
    sa.Column("finding_id", UUID, nullable=False),
    sa.Column("project_key", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("disposition", sa.Text, nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("recommendation", sa.Text),
    sa.Column("support", sa.Text),
    sa.Column("guard_reason", sa.Text),
    sa.Column("gap_count", sa.Integer, nullable=False),
    sa.Column("model", sa.Text),
    sa.Column("model_digest", sa.Text),
    sa.Column("prompt_sha256", sa.Text),
    sa.Column("engine_version", sa.Text, nullable=False),
    # JSON keeps every character of the engine's record. JSONB refuses some of them.
    sa.Column("record", sa.JSON, nullable=False),
    sa.Column("checkpoint_id", sa.Text, nullable=False),
    sa.Column("created_at", _time, nullable=False),
    sa.Column("updated_at", _time, nullable=False),
    sa.ForeignKeyConstraint(
        ["finding_id", "project_key"],
        [findings.c.id, findings.c.project_key],
        name="investigations_finding",
    ),
    sa.UniqueConstraint("id", "finding_id", name="investigations_id_finding"),
    sa.CheckConstraint(
        "disposition IN ('PENDING', 'RETAINED', 'DISMISSED')", name="investigations_disposition"
    ),
    # Only a person closes a case, so a closed case has at least one event.
    sa.CheckConstraint(
        "revision >= 0 AND (disposition = 'PENDING' OR revision > 0)",
        name="investigations_closed_by_person",
    ),
    sa.CheckConstraint("gap_count >= 0", name="investigations_gaps"),
    sa.Index("investigations_by_project", "project_key", "created_at"),
)

review_events = sa.Table(
    "review_events",
    metadata,
    sa.Column("investigation_id", UUID, primary_key=True),
    sa.Column("revision", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("request_id", sa.Text, nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("rationale", sa.Text, nullable=False),
    sa.Column("reviewer", sa.Text),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("recorded_at", _time, nullable=False),
    sa.ForeignKeyConstraint(
        ["investigation_id"], [investigations.c.id], name="review_events_investigation"
    ),
    sa.UniqueConstraint("investigation_id", "request_id", name="review_events_request_once"),
    sa.CheckConstraint("revision >= 0", name="review_events_revision"),
    sa.CheckConstraint("action IN ('retain', 'dismiss', 'defer')", name="review_events_action"),
    sa.CheckConstraint(
        "outcome IN ('retained', 'dismissed', 'deferred', 'source_unverified')",
        name="review_events_outcome",
    ),
)

# Checkpoint 4C adds the worker. The table is ready so that its rules are tested now.
jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("id", UUID, primary_key=True),
    sa.Column("project_key", sa.Text, nullable=False),
    sa.Column("kind", sa.Text, nullable=False, server_default="investigation"),
    sa.Column("finding_id", UUID),
    # Created with the job, so a crash cannot leave an investigation without its job.
    sa.Column("investigation_id", UUID),
    sa.Column("scan_id", UUID),
    sa.Column("payload", sa.JSON(none_as_null=True)),
    sa.Column("state", sa.Text, nullable=False, server_default="queued"),
    sa.Column("wait_reason", sa.Text),
    sa.Column("not_before", _time, nullable=False, server_default=sa.func.now()),
    sa.Column("fence", sa.Integer, nullable=False, server_default="0"),
    sa.Column("lease_owner", sa.Text),
    sa.Column("lease_expires_at", _time),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("last_error", sa.Text),
    _created(),
    sa.Column("updated_at", _time, nullable=False, server_default=sa.func.now()),
    sa.ForeignKeyConstraint(
        ["finding_id", "project_key"],
        [findings.c.id, findings.c.project_key],
        name="jobs_finding",
    ),
    sa.CheckConstraint(
        "state IN ('queued', 'running', 'waiting', 'done', 'failed')", name="jobs_state"
    ),
    sa.CheckConstraint("attempts BETWEEN 0 AND 2", name="jobs_attempts"),
    sa.CheckConstraint("kind IN ('investigation', 'scan', 'import')", name="jobs_kind"),
    sa.CheckConstraint("fence >= 0", name="jobs_fence"),
    sa.CheckConstraint(
        "(kind = 'investigation') = (finding_id IS NOT NULL)", name="jobs_kind_target"
    ),
    sa.CheckConstraint("(kind = 'import') = (payload IS NOT NULL)", name="jobs_payload"),
    sa.CheckConstraint(
        "state <> 'running' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL)",
        name="jobs_running_has_lease",
    ),
    sa.Index(
        "jobs_one_active_per_finding",
        "finding_id",
        unique=True,
        postgresql_where=sa.text(ACTIVE_JOB),
    ),
    sa.Index(
        "jobs_one_active_project_job",
        "project_key",
        unique=True,
        postgresql_where=sa.text(
            "kind <> 'investigation' AND state IN ('queued', 'running', 'waiting')"
        ),
    ),
    sa.Index(
        "jobs_one_per_investigation",
        "investigation_id",
        unique=True,
        postgresql_where=sa.text("investigation_id IS NOT NULL"),
    ),
    sa.Index("jobs_due", "state", "not_before"),
)
