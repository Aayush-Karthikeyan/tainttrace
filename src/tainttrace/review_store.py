"""Open local durable review workflows using LangGraph's SQLite saver."""

import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing, contextmanager
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from tainttrace.evidence import RepositoryEvidence
from tainttrace.method_review import MethodReviewWorkflow, Recommender
from tainttrace.review import ReviewConflict, ReviewWorkflow

REVIEWS = Path(".local/reviews")
METHOD_REVIEWS = Path(".local/method-reviews")
# One file for every process that may run the model, in either store. Tests point it elsewhere
# with TAINTTRACE_HEAVY_LOCK, so that the processes they start use the same test file.
HEAVY_LOCK = Path(os.environ.get("TAINTTRACE_HEAVY_LOCK", METHOD_REVIEWS / "run-lock.sqlite"))


def _file_lock(path: Path, *, wait: float, busy: str) -> Callable[[], AbstractContextManager[None]]:
    @contextmanager
    def lock() -> Iterator[None]:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Use a separate database so holding this lock cannot block the saver writing
        # a new checkpoint. Every process using this directory takes the same lock, and
        # Windows releases it if the process stops.
        with closing(sqlite3.connect(path, timeout=wait)) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                raise ReviewConflict(busy) from error
            try:
                yield
            finally:
                connection.rollback()

    return lock


@contextmanager
def _saver(directory: Path) -> Iterator:
    from langgraph.checkpoint.sqlite import SqliteSaver

    directory.mkdir(parents=True, exist_ok=True)
    with closing(
        sqlite3.connect(directory / "checkpoints.sqlite", check_same_thread=False, timeout=15)
    ) as connection:
        yield SqliteSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))


def _submission_lock(directory: Path) -> Callable[[], AbstractContextManager[None]]:
    return _file_lock(
        directory / "submission-lock.sqlite", wait=15, busy="Another decision is being saved."
    )


@contextmanager
def open_review_workflow(
    repository: RepositoryEvidence, *, directory: Path = REVIEWS
) -> Iterator[ReviewWorkflow]:
    """Keep checkpoint files in an operator-controlled private local directory."""
    with _saver(directory) as saver:
        yield ReviewWorkflow(
            repository, checkpointer=saver, submission_lock=_submission_lock(directory)
        )


@contextmanager
def open_method_review(
    repository: RepositoryEvidence,
    *,
    directory: Path = METHOD_REVIEWS,
    model: Recommender | None = None,
) -> Iterator[MethodReviewWorkflow]:
    """Open the complete-method workflow. One investigation can run at a time per directory."""
    with _saver(directory) as saver:
        yield MethodReviewWorkflow(
            repository,
            model=model,
            checkpointer=saver,
            submission_lock=_submission_lock(directory),
            run_lock=_file_lock(HEAVY_LOCK, wait=0, busy="Another investigation is running."),
        )
