"""Open a local durable review workflow using LangGraph's SQLite saver."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from tainttrace.evidence import RepositoryEvidence
from tainttrace.review import ReviewWorkflow


@contextmanager
def open_review_workflow(
    repository: RepositoryEvidence, *, directory: Path = Path(".local/reviews")
) -> Iterator[ReviewWorkflow]:
    """Keep checkpoint files in an operator-controlled private local directory."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    directory.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def submission_lock() -> Iterator[None]:
        # Use a separate database so holding this lock cannot block the saver writing
        # a new checkpoint. Every process using this directory takes the same lock.
        with closing(sqlite3.connect(directory / "submission-lock.sqlite", timeout=15)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            try:
                yield
            finally:
                lock.rollback()

    with closing(
        sqlite3.connect(directory / "checkpoints.sqlite", check_same_thread=False, timeout=15)
    ) as connection:
        checkpointer = SqliteSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        yield ReviewWorkflow(repository, checkpointer=checkpointer, submission_lock=submission_lock)
