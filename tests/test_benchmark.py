from pathlib import Path

import pytest

from tainttrace import benchmark
from tainttrace.benchmark import (
    PilotCase,
    PilotManifest,
    check_sources,
    describe_case,
    digest,
    parse_labels,
    select_pilot,
)
from tainttrace.redaction import anonymize_source


def test_reads_owasp_labels():
    labels = parse_labels(
        b"# test name, category, real vulnerability, cwe\n"
        b"BenchmarkTest00001,sqli,true,89\r\n"
        b"BenchmarkTest00002,sqli,false,89\r\n"
        b"BenchmarkTest00003,hash,true,328\r\n"
    )
    assert labels == {"BenchmarkTest00001": True, "BenchmarkTest00002": False}


@pytest.mark.parametrize(
    "data",
    [
        b"../BenchmarkTest00001,sqli,true,89",
        b"BenchmarkTest00001,sqli,no,89",
        b"BenchmarkTest00001,sqli,true",
        b"BenchmarkTest00001,sqli,true,89\nBenchmarkTest00001,sqli,false,89",
    ],
)
def test_rejects_malformed_labels(data):
    with pytest.raises(ValueError):
        parse_labels(data)


def test_grouped_seed_42_split_is_stable_and_balanced():
    labels = {f"BenchmarkTest{i:05}": bool(i % 2) for i in range(64)}
    cases = {
        cid: PilotCase(case_id=cid, source_hash="unused", sql_lines=(1,), family=str(i // 8))
        for i, cid in enumerate(labels)
    }
    manifest = select_pilot(cases, labels)
    assert manifest == select_pilot(dict(reversed(list(cases.items()))), labels)
    assert len(manifest.development) == 20
    assert sum(labels[case.case_id] for case in manifest.development) == 10
    assert len(manifest.held_out) == 16
    assert {case.family for case in manifest.development}.isdisjoint(
        cases[cid].family for cid in manifest.held_out
    )


def test_sql_line_index_ignores_comments_and_strings_and_anonymizes_source():
    source = (
        "class BenchmarkTest00001 {\n"
        "  // expected=true; stmt.executeQuery(sql);\n"
        '  String sample = "stmt.executeQuery(fake)";\n'
        "  void lookUp() { stmt.executeQuery(sql); }\n"
        "}\n"
    )
    case = describe_case("BenchmarkTest00001", source.encode())
    assert case.sql_lines == (4,)
    anonymized = anonymize_source(source)
    assert "BenchmarkTest00001" not in anonymized
    assert "expected=true" not in anonymized
    assert anonymized.splitlines()[3] == source.splitlines()[3]


def test_snapshot_rejects_extra_or_changed_files(tmp_path: Path):
    sources = {
        f"BenchmarkTest{i:05}": (
            b"stmt.executeQuery(sql);" if i % 2 else b"connection.prepareStatement(sql);"
        )
        for i in range(1, 5)
    }
    cases = {cid: describe_case(cid, source) for cid, source in sources.items()}
    manifest = select_pilot(cases, {cid: True for cid in sources})
    for case in manifest.development:
        (tmp_path / f"{case.case_id}.java").write_bytes(sources[case.case_id])
    check_sources(manifest, tmp_path)
    extra = tmp_path / "labels.csv"
    extra.touch()
    with pytest.raises(ValueError, match="exactly"):
        check_sources(manifest, tmp_path)
    extra.unlink()
    (tmp_path / f"{manifest.development[0].case_id}.java").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        check_sources(manifest, tmp_path)


def _helper_root(tmp_path, monkeypatch):
    helper = b"class Helper {}\n"
    case = b"class Case {}\n"
    monkeypatch.setattr(benchmark, "HELPER_FILES", {"Helper.java": digest(helper)})
    monkeypatch.setattr(benchmark, "_download", lambda url, maximum: helper)
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "BenchmarkTest00001.java").write_bytes(case)
    manifest = PilotManifest(
        development=(
            PilotCase(
                case_id="BenchmarkTest00001", source_hash=digest(case), sql_lines=(), family="x"
            ),
        ),
        held_out=("BenchmarkTest00002",),
        unused_development_count=0,
    )
    return manifest


def test_context_holds_only_development_cases_and_pinned_helpers(tmp_path, monkeypatch):
    manifest = _helper_root(tmp_path, monkeypatch)
    benchmark.prepare_helpers(tmp_path)
    context = benchmark.prepare_context(tmp_path, manifest)
    files = {p.relative_to(context).as_posix() for p in context.rglob("*.java")}
    assert files == {"BenchmarkTest00001.java", "helpers/Helper.java"}
    assert "GPL-2.0" in (tmp_path / "provenance" / "helpers.json").read_text()
    (context / "BenchmarkTest00002.java").write_text("class Held {}")
    with pytest.raises(ValueError, match="unexpected files"):
        benchmark.prepare_context(tmp_path, manifest)


def test_changed_helper_or_context_is_rejected(tmp_path, monkeypatch):
    manifest = _helper_root(tmp_path, monkeypatch)
    helpers = benchmark.prepare_helpers(tmp_path)
    context = benchmark.prepare_context(tmp_path, manifest)
    (context / "helpers" / "Helper.java").write_text("changed")
    with pytest.raises(ValueError, match="Unexpected content digest"):
        benchmark.prepare_context(tmp_path, manifest)
    (helpers / "Helper.java").write_text("changed")
    with pytest.raises(ValueError, match="Unexpected content digest"):
        benchmark.prepare_helpers(tmp_path)


def test_validation_sample_is_balanced_and_avoids_used_and_held_out_cases():
    ids = [f"BenchmarkTest{number:05}" for number in range(100)]
    labels = {case_id: index % 2 == 0 for index, case_id in enumerate(ids)}
    manifest = PilotManifest(
        development=tuple(
            PilotCase(case_id=case_id, source_hash="x", sql_lines=(), family="x")
            for case_id in ids[:10]
        ),
        held_out=tuple(ids[10:30]),
        unused_development_count=70,
    )
    chosen = benchmark.select_validation(manifest, labels)
    assert chosen == benchmark.select_validation(manifest, labels)
    assert len(set(chosen)) == 40 and not set(chosen) & set(ids[:30])
    assert sum(labels[case_id] for case_id in chosen) == 20
    with pytest.raises(ValueError, match="frozen split"):
        benchmark.select_validation(
            manifest.model_copy(update={"unused_development_count": 69}), labels
        )
