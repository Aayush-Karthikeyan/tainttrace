"""Check model quotations against the text the model saw and map them to the original source.

The model reads a redacted view, so a quotation is compared with that view only. The view is computed
again from the original file at its recorded hash. Saved text is therefore never trusted, and every
accepted quotation leads to an exact place in the original file.
"""

import hashlib
import io
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from tainttrace.evidence import (
    EvidenceIntegrityError,
    RepositoryEvidence,
    SourceReference,
    SourceSpan,
)
from tainttrace.investigation_model import InvestigationCitation
from tainttrace.redaction import CASE_ID, CASE_NAME, anonymize_source, blank_java_text


class EvidenceRecord(BaseModel):
    evidence_id: str
    span: SourceSpan
    helper_level: int
    model_lines: tuple[str, ...]


class CitationCheck(BaseModel):
    """The result for one quotation. The location fields are set only when it is valid."""

    model_config = ConfigDict(frozen=True)

    citation: InvestigationCitation
    problem: Literal["unknown_evidence_id", "quote_not_on_line"] | None = None
    source: SourceReference | None = None
    start_column: int | None = None  # One-based and inclusive, in the original line.
    end_column: int | None = None
    original_text: str | None = None

    @property
    def redacted(self) -> bool:
        """Whether the model saw different characters than the original file holds."""
        return self.original_text is not None and self.original_text != self.citation.quote


class _View(BaseModel):
    original: tuple[str, ...]
    code: tuple[str, ...]  # The original with comments blanked, so columns are unchanged.
    model: tuple[str, ...]


def lines(text: str) -> tuple[str, ...]:
    return tuple(line.rstrip("\r\n") for line in io.StringIO(text, newline=None))


def model_view(repository: RepositoryEvidence, reference: SourceReference) -> _View:
    """Compute the original and redacted lines of a reference from the file at its recorded hash."""
    raw = repository._read_file(reference.path)
    if hashlib.sha256(raw).hexdigest() != reference.file_sha256:
        raise EvidenceIntegrityError("Source differs from the recorded hash.")
    source = io.StringIO(repository._decode(raw), newline=None).read()
    texts = (source, blank_java_text(source, only_comments=True), anonymize_source(source))
    original, code, model = (lines(text) for text in texts)
    if not len(original) == len(code) == len(model) or reference.end_line > len(model):
        raise EvidenceIntegrityError("Model view does not align with the source reference.")
    wanted = slice(reference.start_line - 1, reference.end_line)
    return _View(original=original[wanted], code=code[wanted], model=model[wanted])


def _original_columns(code: str, visible: str, quote: str) -> tuple[int, int]:
    """Find a quotation in the visible line and return its place in the original line."""
    places: list[tuple[int, int]] = []
    position = 0
    for name in CASE_ID.finditer(code):
        places.extend((at, at + 1) for at in range(position, name.start()))
        places.extend([name.span()] * len(CASE_NAME))
        position = name.end()
    places.extend((at, at + 1) for at in range(position, len(code)))
    if len(places) != len(visible):
        raise EvidenceIntegrityError("Model view does not align with the original columns.")
    start = visible.index(quote)
    return places[start][0], places[start + len(quote) - 1][1]


def check_citations(
    repository: RepositoryEvidence,
    records: tuple[EvidenceRecord, ...],
    citations: Sequence[InvestigationCitation],
) -> tuple[CitationCheck, ...]:
    """Verify every evidence record against the source, then check each quotation."""
    views = {}
    for record in records:
        if repository.read_reference(record.span.reference) != record.span:
            raise EvidenceIntegrityError("Captured text no longer matches its reference.")
        view = model_view(repository, record.span.reference)
        if view.model != record.model_lines:
            raise EvidenceIntegrityError("The saved model view does not match the source.")
        views[record.evidence_id] = (record.span.reference, view)
    results = []
    for citation in citations:
        if citation.evidence_id not in views:
            results.append(CitationCheck(citation=citation, problem="unknown_evidence_id"))
            continue
        reference, view = views[citation.evidence_id]
        index = citation.line - reference.start_line
        quote = citation.quote
        if not 0 <= index < len(view.model) or quote not in view.model[index]:
            results.append(CitationCheck(citation=citation, problem="quote_not_on_line"))
            continue
        start, end = _original_columns(view.code[index], view.model[index], quote)
        results.append(
            CitationCheck(
                citation=citation,
                source=reference.model_copy(
                    update={"start_line": citation.line, "end_line": citation.line}
                ),
                start_column=start + 1,
                end_column=end,
                original_text=view.original[index][start:end],
            )
        )
    return tuple(results)
