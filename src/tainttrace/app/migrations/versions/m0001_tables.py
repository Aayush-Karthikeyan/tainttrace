"""Create the tables for scans, findings, investigations, decisions and jobs."""

from alembic import op

revision = "0001"
down_revision = None

TABLES = """
CREATE TABLE tainttrace.scans (
    id uuid PRIMARY KEY,
    project_key text NOT NULL,
    snapshot_sha256 text NOT NULL,
    source text NOT NULL,
    scanner_version text,
    finding_hashes json NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scans_id_project UNIQUE (id, project_key),
    CONSTRAINT scans_snapshot CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT scans_source CHECK (source IN ('local', 'imported'))
);
CREATE TABLE tainttrace.findings (
    id uuid PRIMARY KEY,
    scan_id uuid NOT NULL,
    project_key text NOT NULL,
    engine_finding_id text NOT NULL,
    rule_id text NOT NULL,
    path text NOT NULL,
    start_line integer NOT NULL,
    end_line integer NOT NULL,
    severity text NOT NULL,
    message text NOT NULL,
    finding json NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT findings_scan FOREIGN KEY (scan_id, project_key)
        REFERENCES tainttrace.scans (id, project_key),
    CONSTRAINT findings_once_per_scan UNIQUE (scan_id, engine_finding_id),
    CONSTRAINT findings_id_project UNIQUE (id, project_key)
);
CREATE TABLE tainttrace.investigations (
    id uuid PRIMARY KEY,
    finding_id uuid NOT NULL,
    project_key text NOT NULL,
    status text NOT NULL,
    disposition text NOT NULL,
    revision integer NOT NULL,
    recommendation text,
    support text,
    guard_reason text,
    gap_count integer NOT NULL,
    model text,
    model_digest text,
    prompt_sha256 text,
    engine_version text NOT NULL,
    record json NOT NULL,
    checkpoint_id text NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT investigations_finding FOREIGN KEY (finding_id, project_key)
        REFERENCES tainttrace.findings (id, project_key),
    CONSTRAINT investigations_id_finding UNIQUE (id, finding_id),
    CONSTRAINT investigations_disposition
        CHECK (disposition IN ('PENDING', 'RETAINED', 'DISMISSED')),
    CONSTRAINT investigations_closed_by_person
        CHECK (revision >= 0 AND (disposition = 'PENDING' OR revision > 0)),
    CONSTRAINT investigations_gaps CHECK (gap_count >= 0)
);
CREATE INDEX investigations_by_project ON tainttrace.investigations (project_key, created_at);
CREATE TABLE tainttrace.review_events (
    investigation_id uuid NOT NULL,
    revision integer NOT NULL,
    request_id text NOT NULL,
    action text NOT NULL,
    rationale text NOT NULL,
    reviewer text,
    outcome text NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (investigation_id, revision),
    CONSTRAINT review_events_investigation FOREIGN KEY (investigation_id)
        REFERENCES tainttrace.investigations (id),
    CONSTRAINT review_events_request_once UNIQUE (investigation_id, request_id),
    CONSTRAINT review_events_revision CHECK (revision >= 0),
    CONSTRAINT review_events_action CHECK (action IN ('retain', 'dismiss', 'defer')),
    CONSTRAINT review_events_outcome
        CHECK (outcome IN ('retained', 'dismissed', 'deferred', 'source_unverified'))
);
CREATE TABLE tainttrace.jobs (
    id uuid PRIMARY KEY,
    project_key text NOT NULL,
    finding_id uuid NOT NULL,
    investigation_id uuid,
    state text NOT NULL DEFAULT 'queued',
    lease_owner text,
    lease_expires_at timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT jobs_finding FOREIGN KEY (finding_id, project_key)
        REFERENCES tainttrace.findings (id, project_key),
    CONSTRAINT jobs_investigation FOREIGN KEY (investigation_id, finding_id)
        REFERENCES tainttrace.investigations (id, finding_id),
    CONSTRAINT jobs_state CHECK (state IN ('queued', 'running', 'waiting', 'done', 'failed')),
    CONSTRAINT jobs_attempts CHECK (attempts BETWEEN 0 AND 2),
    CONSTRAINT jobs_running_has_lease CHECK (
        state <> 'running' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX jobs_one_active_per_finding ON tainttrace.jobs (finding_id)
    WHERE state IN ('queued', 'running', 'waiting');
"""


def upgrade() -> None:
    op.execute(TABLES)


def downgrade() -> None:
    for table in ("jobs", "review_events", "investigations", "findings", "scans"):
        op.execute(f"DROP TABLE tainttrace.{table}")
