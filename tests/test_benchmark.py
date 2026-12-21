from pathlib import Path

import pytest

from tainttrace.benchmark import (
    PilotCase,
    anonymize_source,
    check_sources,
    describe_case,
    parse_labels,
    select_pilot,
)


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
