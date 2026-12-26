"""Copy reviews from checkpoints into tables and refuse to continue when the two disagree.

The checkpoint is authoritative. A row may be missing or behind, and is then written again from
the checkpoint. A row that differs in any other way is never repaired silently.
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5

import psycopg
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from tainttrace.app.tables import CHECKPOINTS, findings, investigations, review_events, scans
from tainttrace.findings import Finding
from tainttrace.review import ReviewConflict

_IDS = UUID("5b0c7d0e-0d0a-4b0e-9a52-2f7c54b8e4b1")
_CLOSED = {"RETAINED": "retained", "DISMISSED": "dismissed"}


class RecordConflict(ReviewConflict):
    """Stored rows and the checkpoint disagree. Decisions stay blocked until a person looks."""


def project_key(root: Path) -> str:
    """Name a project by its folder and a hash of its full path. The path itself is not stored."""
    resolved = root.resolve(strict=True)
    digest = hashlib.sha256(str(resolved).casefold().encode()).hexdigest()
    return f"{resolved.name}-{digest[:12]}"


def scan_id(project: str, snapshot: str, source: str, hashes: list[str]) -> str:
    """The same alerts in the same source always get the same identifier."""
    return str(uuid5(_IDS, json.dumps([project, snapshot, source, hashes])))


def finding_row(scan: str, project: str, finding: dict) -> dict:
    return {
        "id": str(uuid5(_IDS, json.dumps([scan, finding["id"]]))),
        "scan_id": scan,
        "project_key": project,
        "engine_finding_id": finding["id"],
        "rule_id": finding["rule_id"],
        "path": finding["path"],
        "start_line": finding["start"]["line"],
        "end_line": finding["end"]["line"],
        "severity": finding["severity"],
        "message": finding["message"],
        "finding": finding,
    }


def status(record: dict, collected: dict | None) -> str:
    """Name the next step, or how the case was closed, from the saved record alone."""
    trace = record["investigation"]
    if record["disposition"] != "PENDING":
        return _CLOSED[record["disposition"]]
    if record["guard"]:
        return "await_review"
    if trace["termination_reason"]:
        return "validate_verdict"
    if trace["model_history"]:
        return "check_citations"
    return "recommend" if collected else "collect_evidence"


def _older_facts(record: dict, origin: dict) -> dict:
    """Checkpoints before 4C.1 did not name the facts of their scan, so they are worked out here."""
    binding = record["scan_binding"]
    finding_text = Finding.model_validate(record["investigation"]["finding"]).model_dump_json()
    digest = hashlib.sha256(finding_text.encode()).hexdigest()
    return {
        "snapshot_sha256": record["snapshot_sha256"],
        "source": "local" if binding else "imported",
        "scanner_version": origin["scanner_version"],
        "finding_hashes": binding["finding_hashes"] if binding else [digest],
    }


class Snapshot:
    """The rows that one checkpoint stands for."""

    def __init__(self, key: str, values: dict, checkpoint_id: str, saved_at: str) -> None:
        record, origin = values["record"], values["origin"]
        trace = record["investigation"]
        if trace["investigation_id"] != key:
            raise ValueError("The checkpoint belongs to another case.")
        project, scan = origin["project"], origin["scan_id"]
        facts = origin.get("scan") or _older_facts(record, origin)
        if (facts["source"] == "local") != bool(record["scan_binding"]):
            raise ValueError("Only an alert of a local scan has a trusted binding.")
        self.scan = {"id": scan, "project_key": project, **facts}
        self.finding = finding_row(scan, project, trace["finding"])
        event = trace["model_history"][-1] if trace["model_history"] else {}
        proposal, guard = trace["proposed_verdict"], record["guard"]
        history = record["human_history"]
        self.investigation = {
            "id": key,
            "finding_id": self.finding["id"],
            "project_key": project,
            "status": status(record, values.get("collected")),
            "disposition": record["disposition"],
            "revision": len(history),
            "recommendation": proposal["verdict"] if proposal else None,
            "support": trace["termination_reason"],
            "guard_reason": guard["reason"] if guard else None,
            "gap_count": len(trace["uncertainty"]),
            "model": event.get("model"),
            "model_digest": event.get("digest"),
            "prompt_sha256": event.get("prompt_sha256"),
            "engine_version": origin["engine_version"],
            "record": record,
            "checkpoint_id": checkpoint_id,
            "created_at": datetime.fromisoformat(origin["created_at"]),
            "updated_at": datetime.fromisoformat(saved_at),
        }
        self.events = [
            {
                "investigation_id": key,
                "revision": number,
                "request_id": item["submission"]["request_id"],
                "action": item["submission"]["action"],
                "rationale": item["submission"]["rationale"],
                "reviewer": item["submission"]["reviewer"],
                "outcome": item["outcome"],
                "recorded_at": datetime.fromisoformat(item["recorded_at"]),
            }
            for number, item in enumerate(history)
        ]


def _differences(expected: dict, row: sa.RowMapping) -> list[str]:
    return [name for name, value in expected.items() if _plain(row[name]) != value]


def _plain(value: object) -> object:
    return str(value) if isinstance(value, UUID) else value


def _refuse(key: str, reason: str) -> RecordConflict:
    return RecordConflict(f"Case {key[:8]} is blocked. {reason} Nothing was changed.")


def save_once(connection: sa.Connection, table: sa.Table, row: dict) -> None:
    """Insert a fact that never changes. The same fact again is accepted, a different one is not."""
    connection.execute(insert(table).values(row).on_conflict_do_nothing())
    found = connection.execute(sa.select(table).where(table.c.id == row["id"])).mappings()
    stored = found.one_or_none()
    problem = _differences(row, stored) if stored else ["identity"]
    if problem:
        raise RecordConflict(
            f"A stored row in {table.name} differs in: {', '.join(problem)}. Nothing was changed."
        )


class RecordCopier:
    """Bring the rows of a case forward to its latest checkpoint, or say why that is refused."""

    def __init__(self, engine: sa.Engine, saver) -> None:
        self._engine, self._saver = engine, saver

    def _snapshot(self, key: str, checkpoint_id: str | None = None) -> Snapshot | None:
        config = {"configurable": {"thread_id": key, "checkpoint_ns": ""}}
        if checkpoint_id:
            config["configurable"]["checkpoint_id"] = checkpoint_id
        try:
            found = self._saver.get_tuple(config)
            if found is None or "record" not in found.checkpoint["channel_values"]:
                return None
            saved = found.checkpoint
            return Snapshot(key, saved["channel_values"], saved["id"], saved["ts"])
        except psycopg.Error:
            raise
        except Exception as error:  # Any unreadable content is treated as damage.
            raise _refuse(key, "Its checkpoint cannot be read.") from error

    def copy(self, key: str) -> bool:
        """Write what is missing in one transaction. Repeating it changes nothing."""
        with self._engine.begin() as connection:
            query = sa.select(investigations).where(investigations.c.id == key).with_for_update()
            row = connection.execute(query).mappings().one_or_none()
            # The checkpoint is read after the row is locked, so an older copy cannot win a race.
            latest = self._snapshot(key)
            if latest is None:
                if row is not None:
                    raise _refuse(key, "Its rows exist, but its checkpoint is missing.")
                return False
            if row is None:
                save_once(connection, scans, latest.scan)
                save_once(connection, findings, latest.finding)
                added = connection.execute(
                    insert(investigations)
                    .values(latest.investigation)
                    .on_conflict_do_nothing()
                    .returning(investigations.c.id)
                ).first()
                if added is not None:
                    self._add_events(connection, latest.events)
                    return True
            else:
                self._advance(connection, key, row, latest)
                return True
        return self.copy(key)  # Another process added the row first, perhaps from an older step.

    def _advance(
        self, connection: sa.Connection, key: str, row: sa.RowMapping, latest: Snapshot
    ) -> None:
        self._check(connection, key, row, latest)
        if row["checkpoint_id"] == latest.investigation["checkpoint_id"]:
            return
        self._add_events(connection, latest.events[row["revision"] :])
        fixed = ("id", "finding_id", "project_key", "engine_version", "created_at")
        changes = {k: v for k, v in latest.investigation.items() if k not in fixed}
        connection.execute(
            sa.update(investigations).where(investigations.c.id == key).values(changes)
        )

    @staticmethod
    def _add_events(connection: sa.Connection, events: list[dict]) -> None:
        if events:
            connection.execute(sa.insert(review_events), events)

    def _check(
        self, connection: sa.Connection, key: str, row: sa.RowMapping, latest: Snapshot
    ) -> None:
        """The rows must be exactly what their own checkpoint said, and still lead to the latest."""
        copied = latest
        if row["checkpoint_id"] != latest.investigation["checkpoint_id"]:
            older = self._snapshot(key, row["checkpoint_id"])
            if older is None:
                raise _refuse(key, "Its rows do not follow from its saved checkpoints.")
            copied = older
        problem = _differences(copied.investigation, row)
        if problem:
            raise _refuse(key, f"Its row differs from its checkpoint in: {', '.join(problem)}.")
        for table, expected in ((scans, copied.scan), (findings, copied.finding)):
            query = sa.select(table).where(table.c.id == expected["id"])
            problem = _differences(expected, connection.execute(query).mappings().one())
            if problem:
                raise _refuse(key, f"Its {table.name} row differs in: {', '.join(problem)}.")
        query = (
            sa.select(review_events)
            .where(review_events.c.investigation_id == key)
            .order_by(review_events.c.revision)
        )
        stored = connection.execute(query).mappings().all()
        same = len(stored) == len(copied.events) and not any(
            _differences(expected, event)
            for expected, event in zip(copied.events, stored, strict=False)
        )
        if not same or latest.events[: len(copied.events)] != copied.events:
            raise _refuse(key, "Its decision history differs from its checkpoint.")
        if latest.finding != copied.finding or latest.scan != copied.scan:
            raise _refuse(key, "Its alert differs between checkpoints.")

    def catch_up(self) -> dict[str, str]:
        """Copy every case whose rows are missing or behind. Return the cases that are blocked."""
        return self._copy_all(
            "WHERE i.id IS NULL OR c.thread_id IS NULL OR i.checkpoint_id <> c.checkpoint_id"
        )

    def verify(self) -> tuple[int, dict[str, str]]:
        """Compare every case completely. Return how many were compared and which are blocked."""
        with self._engine.connect() as connection:
            total = connection.execute(sa.select(sa.func.count()).select_from(investigations))
            before = total.scalar_one()
        return before, self._copy_all("")

    def _copy_all(self, where: str) -> dict[str, str]:
        query = sa.text(f"""
            SELECT coalesce(c.thread_id, i.id::text)
            FROM (
                SELECT DISTINCT ON (thread_id) thread_id, checkpoint_id
                FROM {CHECKPOINTS}.checkpoints WHERE checkpoint_ns = ''
                ORDER BY thread_id, checkpoint_id DESC
            ) c
            FULL JOIN {investigations.fullname} i ON i.id::text = c.thread_id
            {where}
        """)
        with self._engine.connect() as connection:
            keys = connection.execute(query).scalars().all()
        blocked = {}
        for key in keys:
            try:
                self.copy(key)
            except RecordConflict as error:
                blocked[key] = str(error)
        return blocked
