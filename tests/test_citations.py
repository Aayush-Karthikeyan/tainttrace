import json

import pytest
from test_investigation import Scripted
from test_investigation import verdict as proposal
from test_method_evidence import RULE, make, model, review

from tainttrace import verdict
from tainttrace.citations import check_citations
from tainttrace.evidence import EvidenceIntegrityError, RepositoryEvidence
from tainttrace.investigation import capture_spans
from tainttrace.investigation_model import InvestigationCitation
from tainttrace.legacy_agent import investigate
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import scan_for_review, snapshot_digest, validate_verdict

CASE = "BenchmarkTest01234"
LINE = 6
BODY = f'String sql = "{CASE}" + value; /* {CASE} note */ int n = 1;'
SHOWN = 'String sql = "SourceCase" + value;'


def capture(tmp_path, body=BODY):
    repository, alert = make(tmp_path, body)
    span = repository.read_span("Case.java", 1, 9)
    return repository, alert, capture_spans(repository, (), [(span, 0)])


def cite(quote, line=LINE, evidence_id="E1"):
    return InvestigationCitation(evidence_id=evidence_id, line=line, quote=quote)


def test_redacted_quote_is_valid_and_maps_to_the_original_text(tmp_path):
    repository, _, records = capture(tmp_path)
    (check,) = check_citations(repository, records, [cite(SHOWN)])
    assert check.problem is None and check.redacted
    assert check.original_text == f'String sql = "{CASE}" + value;'
    source = repository.read_reference(check.source)
    assert (check.source.start_line, check.source.end_line) == (LINE, LINE)
    assert source.text[check.start_column - 1 : check.end_column] == check.original_text
    assert check.source.file_sha256 == records[0].span.reference.file_sha256


@pytest.mark.parametrize(
    "quote, original",
    [
        ("Case", CASE),  # Part of a replaced name maps to the whole original name.
        ('"SourceCase"', f'"{CASE}"'),
        ("+ value", "+ value"),
        ("int n = 1;", "int n = 1;"),  # Text after a replaced name keeps its own columns.
    ],
)
def test_columns_stay_exact_around_a_replaced_name(tmp_path, quote, original):
    repository, _, records = capture(tmp_path)
    (check,) = check_citations(repository, records, [cite(quote)])
    line = repository.read_reference(check.source).text
    assert check.original_text == original == line[check.start_column - 1 : check.end_column]
    assert check.redacted == (quote != original)


@pytest.mark.parametrize(
    "citation, problem",
    [
        (cite('String sql = "invented" + value;'), "quote_not_on_line"),
        (cite('String sql = "SourceCase" + other;'), "quote_not_on_line"),
        (cite(f'String sql = "{CASE}" + value;'), "quote_not_on_line"),  # Never shown.
        (cite("note"), "quote_not_on_line"),  # Comments are hidden from the model.
        (cite(SHOWN, LINE + 1), "quote_not_on_line"),
        (cite(SHOWN, LINE - 1), "quote_not_on_line"),
        (cite(SHOWN, 500), "quote_not_on_line"),
        (cite(SHOWN, evidence_id="E7"), "unknown_evidence_id"),
    ],
)
def test_fabricated_or_misplaced_quotes_fail_and_get_no_location(tmp_path, citation, problem):
    repository, _, records = capture(tmp_path)
    good, bad = check_citations(repository, records, [cite(SHOWN), citation])
    assert good.problem is None
    assert bad.problem == problem
    assert bad.source is bad.original_text is bad.start_column is None


@pytest.mark.parametrize("change", [(CASE, "BenchmarkTest09999"), ("note", "text"), ("1;", "2;")])
def test_modified_source_is_rejected_even_if_the_redacted_view_is_the_same(tmp_path, change):
    repository, _, records = capture(tmp_path)
    path = tmp_path / "repo" / "Case.java"
    path.write_bytes(path.read_bytes().replace(change[0].encode(), change[1].encode()))
    with pytest.raises(EvidenceIntegrityError):
        check_citations(repository, records, [cite(SHOWN)])


def test_forged_saved_text_is_rejected(tmp_path):
    repository, _, records = capture(tmp_path)
    forged = list(records[0].model_lines)
    forged[LINE - 1] = 'String sql = "constant";'
    fake = records[0].model_copy(update={"model_lines": tuple(forged)})
    with pytest.raises(EvidenceIntegrityError):
        check_citations(repository, (fake,), [cite('String sql = "constant";')])


# Both workflows use the same check


def test_method_review_supports_a_redacted_quote_and_records_its_source(tmp_path):
    repository, alert = make(tmp_path, BODY)
    state = review(repository, alert, model("TRUE_POSITIVE", [("E1", LINE, SHOWN)]))
    assert state.termination_reason == "proposal_requires_review"
    assert [check.redacted for check in state.citation_checks] == [True]
    state = review(repository, alert, model("TRUE_POSITIVE", [("E1", LINE, "String sql = 1")]))
    assert state.termination_reason == "quote_not_on_line"
    assert [check.problem for check in state.citation_checks] == ["quote_not_on_line"]


@pytest.mark.parametrize(
    "quote, line, reason",
    [
        ('executeQuery("SourceCase" + sql)', 0, "proposal_requires_review"),
        ('executeQuery("SourceCase" + other)', 0, "invalid_citation"),
        ('executeQuery("SourceCase" + sql)', 1, "invalid_citation"),
    ],
)
def test_graph_uses_the_same_check(tmp_path, quote, line, reason):
    sink = f'statement.executeQuery("{CASE}" + sql);'
    repository, alert = make(tmp_path, "String sql = value;", sink=sink)
    cited = [{"evidence_id": "E1", "line": alert.start.line + line, "quote": quote}]
    state = investigate(
        alert, repository, snapshot_id="s", model=Scripted(proposal("TRUE_POSITIVE", cited))
    )
    assert state.termination_reason == reason
    assert state.accepted_verdict == "NEEDS_REVIEW"
    assert bool(state.citation_checks[0].source) == (reason == "proposal_requires_review")


# The guard keeps its own comparison with the original source


@pytest.mark.parametrize(
    "query, quote, accepted",
    [
        ('"select " + "1"', '"select " + "1"', True),
        (f'"select " + "{CASE}"', '"select " + "SourceCase"', False),
        (f'"{CASE}" + value', '"SourceCase" + value', False),
    ],
)
def test_corrected_check_does_not_widen_automatic_dismissal(
    tmp_path, monkeypatch, query, quote, accepted
):
    repository, alert = make(tmp_path, "", sink=f"statement.executeQuery({query});", rule=RULE)
    report = ScanReport(findings=(alert,), scanned_paths=("Case.java",), scanner_version="1.190.0")
    monkeypatch.setattr(verdict, "scan_directory", lambda root, *, timeout_seconds: report)
    _, binding = scan_for_review(tmp_path / "repo")
    cited = [("E1", alert.start.line, quote)]
    graph = [{"evidence_id": "E1", "line": alert.start.line, "quote": quote}]
    expected = snapshot_digest(repository)
    states = [
        review(repository, alert, model("FALSE_POSITIVE", cited)),
        investigate(
            alert,
            repository,
            snapshot_id=expected,
            model=Scripted(proposal("FALSE_POSITIVE", graph)),
        ),
    ]
    for state in states:
        assert state.termination_reason == "dismissal_requires_deterministic_guard"
        guard = validate_verdict(repository, state, expected, binding)
        assert (guard.verdict == "FALSE_POSITIVE") is accepted
        assert accepted or guard.reason == "invalid_citation"


def test_saved_records_without_citation_checks_still_load(tmp_path):
    repository, alert = make(tmp_path, BODY)
    state = review(repository, alert, model("TRUE_POSITIVE", [("E1", LINE, SHOWN)]))
    saved = json.loads(state.model_dump_json())
    assert type(state).model_validate(saved) == state
    del saved["citation_checks"]
    assert type(state).model_validate(saved).citation_checks == ()
    assert isinstance(repository, RepositoryEvidence)
