"""Parser-backed helper selection and the single bounded recovery."""

import json
from pathlib import Path
from shutil import copytree

import pytest
from test_investigation import Scripted, finding, request, run
from test_investigation import verdict as proposal

from tainttrace.evidence import EvidenceIntegrityError, EvidenceLimits, RepositoryEvidence
from tainttrace.investigation import InvestigationLimits, InvestigationState
from tainttrace.investigation_model import (
    ACTION,
    CandidateContext,
    HelperOption,
    InvestigationContext,
    action_schema,
)
from tainttrace.java_resolution import find_candidates
from tainttrace.review import ReviewWorkflow
from tainttrace.verdict import scan_for_review

ROOT = Path(__file__).with_name("fixtures") / "evidence_requests"
ORDERS = "store/Orders.java"
LINES = json.loads((ROOT / "expectations.json").read_text())[ORDERS]


def alert(method):
    line = list(LINES)["abcdefgh".index(method)]
    return finding(line=int(line), path=ORDERS)


def pick(call):
    """Choose a call by name from everything listed, including calls that cannot be read."""

    def action(context):
        listed = (*context.helper_candidates, *context.other_calls)
        found = next(item for item in listed if item.call == call)
        return {"kind": "select_helper", "candidate_id": found.candidate_id}

    return action


def investigate_orders(method, *actions, **kwargs):
    model = Scripted(*actions)
    return run(model, alert=alert(method), root=ROOT, **kwargs), model


def write(root, name, text):
    (root / name).write_text(text, encoding="utf-8")


def java(root, body, *, extra=""):
    write(root, "Caller.java", f"class Caller {{\n  void f(java.sql.Statement s, String x) {body}")
    if extra:
        write(root, "Extra.java", extra)
    return RepositoryEvidence(root)


@pytest.mark.parametrize(
    ("method", "options", "others", "unread"),
    [
        ("a", ["Keys.side", "Keys.escaped"], {"statement.executeQuery": "library"}, ()),
        ("b", ["Keys.unsafeRaw"], {"statement.executeQuery": "library"}, ()),
        ("c", ["Audit.note"], {"statement.executeQuery": "library"}, (20,)),
        ("d", ["direction"], {"statement.executeQuery": "library"}, ()),
        ("e", ["Audit.note", "Keys.escaped"], {"statement.executeQuery": "library"}, ()),
        (
            "f",
            [],
            {"formatter.format": "unsupported", "statement.executeQuery": "library"},
            (),
        ),
        ("g", ["Keys.number"], {"statement.executeQuery": "library"}, ()),
        ("h", ["Audit.note"], {"statement.executeQuery": "library"}, ()),
    ],
)
def test_calls_are_classified_and_listed(method, options, others, unread):
    result, model = investigate_orders(method, proposal())
    context = model.calls[0]
    assert [item.call for item in context.helper_candidates] == options
    assert {item.call: item.status for item in context.other_calls} == others
    assert context.unread_call_lines == unread and context.call_list_complete
    assert result.tool_history[0].candidate_ids == tuple(
        item.candidate_id for item in result.candidates
    )
    assert InvestigationState.model_validate_json(result.model_dump_json()) == result


def test_relevance_separates_shared_data_from_a_nearby_call():
    _, model = investigate_orders("h", proposal())
    assert not model.calls[0].helper_candidates[0].shares_data_with_alert
    _, model = investigate_orders("e", proposal())
    assert all(item.shares_data_with_alert for item in model.calls[0].helper_candidates)


@pytest.mark.parametrize(
    ("method", "call", "body"),
    [
        ("a", "Keys.escaped", "return value;"),
        ("b", "Keys.unsafeRaw", 'return "1";'),
        ("d", "direction", '"ASC" : "DESC"'),
    ],
)
def test_selected_helper_body_is_retrieved_whatever_its_name_suggests(method, call, body):
    result, model = investigate_orders(method, pick(call), proposal())
    assert result.termination_reason == "model_requested_review"
    assert body in result.evidence[1].span.text
    assert model.calls[1].evidence[1].helper_level == 1
    assert call not in [item.call for item in model.calls[1].helper_candidates]
    assert not result.rejected_requests


def test_both_calls_on_one_line_can_be_read():
    result, _ = investigate_orders("a", pick("Keys.side"), pick("Keys.escaped"), proposal())
    assert [item.call.method for item in result.helper_calls] == ["side", "escaped"]
    assert len({item.call.column for item in result.helper_calls}) == 2
    assert result.selected_candidates == ("C1", "C2")
    assert result.termination_reason == "model_requested_review"


def test_library_calls_inside_a_retrieved_helper_do_not_end_the_run():
    result, _ = investigate_orders("g", pick("Keys.number"), proposal())
    assert [(item.call.method, item.status, item.library) for item in result.helper_calls] == [
        ("number", "resolved", False),
        ("valueOf", "unresolved", True),
        ("parseInt", "unresolved", True),
    ]
    assert result.termination_reason == "model_requested_review" and not result.uncertainty


def test_unread_line_can_be_read_and_adds_a_candidate():
    result, model = investigate_orders(
        "c", request("read_source", start_line=19, end_line=21), pick("Keys.escaped"), proposal()
    )
    assert model.calls[1].unread_call_lines == ()
    assert "Keys.escaped" in [item.call for item in model.calls[1].helper_candidates]
    assert "return value;" in result.evidence[-1].span.text


def test_library_lookup_recovers_once_without_running_a_tool():
    result, model = investigate_orders(
        "e", pick("statement.executeQuery"), pick("Keys.escaped"), proposal()
    )
    assert result.termination_reason == "model_requested_review"
    assert [item.reason for item in result.rejected_requests] == ["library_call"]
    assert model.calls[0].rejected_request is None
    assert "library call" in model.calls[1].rejected_request
    assert [item.operation for item in result.tool_history] == [
        "initial_context",
        "resolve_helper",
        "verify_evidence",
    ]
    assert result.remaining.model_calls == 0 and result.remaining.tool_calls == 3
    assert not result.errors


def test_second_mistake_ends_in_review():
    wrong = pick("statement.executeQuery")
    result, model = investigate_orders("e", wrong, wrong)
    assert result.termination_reason == "lookup_recovery_exhausted"
    assert len(result.rejected_requests) == len(model.calls) == 2
    assert result.proposed_verdict is None and result.accepted_verdict == "NEEDS_REVIEW"


def test_rereading_captured_source_uses_the_same_single_recovery():
    again = request("read_source", start_line=36, end_line=36)
    result, _ = investigate_orders("e", again, proposal())
    assert result.rejected_requests[0].reason == "source_already_captured"
    assert result.termination_reason == "model_requested_review"
    result, _ = investigate_orders("e", again, pick("statement.executeQuery"))
    assert result.termination_reason == "lookup_recovery_exhausted"


def test_rejection_on_the_last_model_call_respects_the_budget():
    result, _ = investigate_orders(
        "e", pick("statement.executeQuery"), limits=InvestigationLimits(model_calls=1)
    )
    assert result.termination_reason == "model_call_budget"
    assert result.accepted_verdict == "NEEDS_REVIEW" and len(result.tool_history) == 1


def test_unsupported_relevant_call_is_critical_and_ends_in_review():
    result, _ = investigate_orders("f", pick("formatter.format"))
    assert result.termination_reason == "unresolved_helper"
    assert result.uncertainty == ("unsupported",) and not result.rejected_requests


def test_missing_and_ambiguous_calls_are_critical_only_when_they_share_data(tmp_path):
    body = """{
    Gone.log("start");
    String part = Gone.clean(x);
    String other = Extra.pick(null) + part;
    s.executeQuery("a" + other);
  }
}
"""
    overloads = (
        "class Extra { static String pick(String v) { return v; }"
        ' static String pick(Integer v) { return "1"; } }\n'
    )
    java(tmp_path, body, extra=overloads)
    target = finding(line=6, path="Caller.java")
    listed = run(Scripted(proposal()), alert=target, root=tmp_path)
    assert [(i.found.label, i.found.kind, i.critical) for i in listed.candidates] == [
        ("Gone.log", "unavailable", False),
        ("Gone.clean", "unavailable", True),
        ("Extra.pick", "ambiguous", True),
        ("s.executeQuery", "library", False),
    ]
    assert len(listed.open_questions()) == 2
    for call, status in (("Gone.clean", "unresolved"), ("Extra.pick", "ambiguous")):
        result = run(Scripted(pick(call)), alert=target, root=tmp_path)
        assert result.termination_reason == "unresolved_helper"
        assert result.uncertainty == (status,)
    harmless = run(Scripted(pick("Gone.log"), proposal()), alert=target, root=tmp_path)
    assert harmless.rejected_requests[0].reason == "irrelevant_unavailable_call"
    assert harmless.termination_reason == "model_requested_review"


def test_conditions_and_same_class_calls_stay_relevant(tmp_path):
    body = """{
    prepare();
    if (Gone.ready("k")) { x = "b"; }
    s.executeQuery("a" + x);
  }
}
"""
    java(tmp_path, body)
    result = run(Scripted(proposal()), alert=finding(5, "Caller.java"), root=tmp_path)
    assert [item.found.relevant for item in result.candidates[:2]] == [True, True]


def test_no_helper_calls_allows_a_direct_verdict(tmp_path):
    java(tmp_path, '{\n    s.executeQuery("a" + x);\n  }\n}\n')
    citation = {"evidence_id": "E1", "line": 3, "quote": "s.executeQuery"}
    model = Scripted(proposal("TRUE_POSITIVE", [citation]))
    result = run(model, alert=finding(3, "Caller.java"), root=tmp_path)
    assert model.calls[0].helper_candidates == () and len(model.calls) == 1
    assert "SelectHelper" not in action_schema(model.calls[0])["$defs"]
    assert result.termination_reason == "proposal_requires_review"


def test_schema_offers_only_authorized_ids_and_possible_actions():
    base = dict(
        objective="o",
        finding_start=1,
        finding_end=1,
        evidence=(),
        helper_candidates=(
            HelperOption(candidate_id="C2", line=1, call="A.b", shares_data_with_alert=True),
        ),
    )
    context = CandidateContext(model_calls_remaining_after_this_request=1, **base)
    schema = action_schema(context)
    assert schema["$defs"]["SelectHelper"]["properties"]["candidate_id"]["enum"] == ["C2"]
    assert len(schema["oneOf"]) == len(schema["discriminator"]["mapping"]) == 3
    last = action_schema(CandidateContext(model_calls_remaining_after_this_request=0, **base))
    assert last["oneOf"] == [{"$ref": "#/$defs/VerdictProposal"}]
    assert "SelectHelper" in ACTION.json_schema()["$defs"]
    assert "helper_candidates" not in InvestigationContext.model_fields


def test_model_view_has_no_paths_comments_or_benchmark_names(tmp_path):
    body = '{\n    String p = BenchmarkTest00001 /* safe */ .run(x);\n    s.executeQuery("a" + p);\n  }\n}\n'
    java(tmp_path, body)
    model = Scripted(proposal())
    run(model, alert=finding(4, "Caller.java"), root=tmp_path)
    sent = model.calls[0].model_dump_json()
    assert not any(text in sent for text in ("BenchmarkTest", "safe", "Caller.java"))
    assert "SourceCase.run" in [item.call for item in model.calls[0].other_calls]


def test_source_changed_after_listing_is_rejected(tmp_path):
    root = tmp_path / "copy"
    copytree(ROOT, root)

    def edit_then_select(context):
        path = root / ORDERS
        path.write_bytes(path.read_bytes() + b"\n")
        return pick("Keys.escaped")(context)

    result = run(Scripted(edit_then_select), alert=alert("e"), root=root)
    assert result.termination_reason == "source_integrity" and not result.helper_calls
    evidence = RepositoryEvidence(root)
    reference = evidence.read_span(ORDERS, 1, 1).reference
    path = root / ORDERS
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(EvidenceIntegrityError):
        find_candidates(evidence, reference, ((1, 1),))


def test_incomplete_index_and_too_many_calls_are_reported(tmp_path):
    calls = "".join(f"    Gone.c{i}(x);\n" for i in range(20))
    evidence = java(tmp_path, "{\n" + calls + '    s.executeQuery("a" + x);\n  }\n}\n')
    reference = evidence.read_span("Caller.java", 1, 23).reference
    search = find_candidates(evidence, reference, ((1, 23),), alert=((23, 1), (23, 5)))
    assert search.gap == "candidate_limit" and len(search.candidates) == 16
    assert search.candidates[-1].label == "s.executeQuery"
    small = RepositoryEvidence(tmp_path, limits=EvidenceLimits(max_search_bytes=32))
    assert find_candidates(small, reference, ((1, 23),)).gap == "source_index_unavailable"
    write(tmp_path, "Broken.java", "class Broken {\n")
    model = Scripted(proposal())
    result = run(model, alert=finding(23, "Caller.java"), root=tmp_path)
    assert result.candidate_gaps == ("unsupported_source_index",)
    assert not model.calls[0].call_list_complete and result.open_questions()


def dismiss(context):
    line = context.finding_start
    citation = {"evidence_id": "E1", "line": line, "quote": "statement.executeQuery"}
    return proposal("FALSE_POSITIVE", [citation])


@pytest.fixture(scope="module")
def scanned():
    report, binding = scan_for_review(ROOT)
    assert {item.start.line for item in report.findings} == {int(line) for line in LINES}
    return {item.start.line: item for item in report.findings}, binding


@pytest.mark.parametrize(
    ("line", "actions", "reason", "disposition"),
    [
        (51, [dismiss], "scanner_matched_literal_only_query", "DISMISSED"),
        (
            51,
            [pick("statement.executeQuery"), dismiss],
            "rejected_lookup_requires_review",
            "PENDING",
        ),
        (51, [pick("Audit.note"), dismiss], "helper_semantics_require_review", "PENDING"),
        (46, [pick("Keys.number"), dismiss], "helper_semantics_require_review", "PENDING"),
        (16, [dismiss], "unsupported_query_or_irrelevant_citation", "PENDING"),
    ],
)
def test_guard_scope_is_unchanged(scanned, line, actions, reason, disposition):
    findings, binding = scanned
    record = ReviewWorkflow(RepositoryEvidence(ROOT)).start(
        findings[line], snapshot_id="orders", scan_binding=binding, model=Scripted(*actions)
    )
    assert (record.guard.reason, record.disposition) == (reason, disposition)


def test_reviewer_sees_unresolved_and_unread_calls(scanned):
    findings, binding = scanned
    service = ReviewWorkflow(RepositoryEvidence(ROOT))

    def questions(line):
        return (
            service.start(
                findings[line],
                snapshot_id="orders",
                scan_binding=binding,
                model=Scripted(proposal()),
            )
            .request()
            .unresolved_questions
        )

    assert any("formatter.format on line 40 is unsupported" in item for item in questions(41))
    assert "A relevant call on line 20 was not read." in questions(25)
    assert "Keys.number on line 45 was available and was not read." in questions(46)


def test_records_saved_before_candidates_still_load():
    result, _ = investigate_orders("d", proposal())
    saved = result.model_dump(mode="json")
    for name in (
        "candidates",
        "selected_candidates",
        "unread_call_lines",
        "candidate_gaps",
        "rejected_requests",
    ):
        del saved[name]
    saved["tool_history"][0].pop("candidate_ids")
    saved["tool_history"][0]["request"] = request(line=10)
    restored = InvestigationState.model_validate(saved)
    assert restored.tool_history[0].request.line == 10 and restored.open_questions() == ()


def test_early_verdict_is_returned_once_for_a_readable_helper():
    result, model = investigate_orders("b", proposal(), pick("Keys.unsafeRaw"), proposal())
    first, second, third = model.calls
    assert first.rejected_request is None and not first.verdict_withheld
    assert "C2" in second.rejected_request and second.verdict_withheld
    kinds = set(action_schema(second)["discriminator"]["mapping"])
    assert kinds == {"select_helper"}  # Every relevant line is already in the evidence.
    assert third.rejected_request is None and not third.verdict_withheld
    assert "verdict_withheld" not in second.model_dump_json()
    assert [item.outcome for item in result.model_history] == ["returned_for_evidence", "ok", "ok"]
    assert len(result.returned_proposals) == 1 and result.helper_calls[0].status == "resolved"
    assert result.termination_reason == "model_requested_review"


def test_early_verdict_is_returned_for_an_unread_relevant_line():
    _, model = investigate_orders(
        "c", proposal(), request("read_source", start_line=20, end_line=20), proposal()
    )
    assert "line 20" in model.calls[1].rejected_request
    # The only listed helper is unrelated, so the retry offers source reading alone.
    assert set(action_schema(model.calls[1])["discriminator"]["mapping"]) == {"read_source"}
    assert len(model.calls) == 3


def test_a_repeated_early_verdict_ends_with_an_open_question():
    result, model = investigate_orders("b", proposal())
    assert len(model.calls) == 2 and not result.helper_calls
    assert any("was not read" in item for item in result.open_questions())
    assert result.accepted_verdict == "NEEDS_REVIEW"


@pytest.mark.parametrize("method", ["f", "h"])
def test_verdict_stands_when_no_relevant_helper_can_be_read(method):
    result, model = investigate_orders(method, proposal())
    assert len(model.calls) == 1 and not result.returned_proposals


@pytest.mark.parametrize("limits", [{"model_calls": 2}, {"evidence_follow_ups": 0}])
def test_verdict_is_not_returned_without_budget_to_use_it(limits):
    result, model = investigate_orders("b", proposal(), limits=InvestigationLimits(**limits))
    assert len(model.calls) == 1 and not result.returned_proposals


def test_verdict_cannot_be_returned_twice():
    result, model = investigate_orders("a", proposal(), pick("Keys.side"), proposal())
    assert len(model.calls) == 3 and len(result.returned_proposals) == 1
    assert any("Keys.escaped" in item for item in result.open_questions())


def test_returned_dismissal_gains_no_authority(scanned):
    dismissal = proposal(
        "FALSE_POSITIVE",
        [{"evidence_id": "E1", "line": 30, "quote": 'ORDER BY id " + part'}],
    )
    alerts, binding = scanned
    record = ReviewWorkflow(RepositoryEvidence(ROOT)).start(
        alerts[30], snapshot_id="x", scan_binding=binding, model=Scripted(dismissal)
    )
    assert record.investigation.returned_proposals
    assert record.guard.reason == "unsupported_query_or_irrelevant_citation"
    assert record.disposition == "PENDING" and record.automated_verdict == "NEEDS_REVIEW"
