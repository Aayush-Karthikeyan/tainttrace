import hashlib
import os
from pathlib import Path

import pytest

from tainttrace.evidence import (
    EvidenceError,
    EvidenceIntegrityError,
    EvidenceLimitError,
    EvidenceLimits,
    RepositoryEvidence,
    SourceReference,
)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    return root


def test_inventory_only_lists_allowed_java_in_stable_order(tree):
    files = [
        "src/Z.java",
        "src/A.java",
        "README.md",
        ".env",
        ".git/Config.java",
        "datasets/Case.java",
        "benchmark/scorer/Answer.java",
        "secrets/Private.java",
        "src/Secrets.java",
        "target/generated/Proxy.java",
        "artifacts/Trace.java",
        ".ssh/Config.java",
    ]
    for name in files:
        file = tree / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    reader = RepositoryEvidence(tree)
    assert reader.list_java_files().paths == ("src/A.java", "src/Z.java")
    for path in files[2:]:
        with pytest.raises(EvidenceError):
            reader.read_span(path, 1, 1)


def test_reference_preserves_exact_text_and_detects_an_edit_outside_the_span(tree):
    (tree / "src").mkdir()
    file = tree / "src/Test.java"
    data = "class Test {\r\n  String café;\n}\r".encode()
    file.write_bytes(data)
    reader = RepositoryEvidence(tree)
    span = reader.read_span(r"src\Test.java", 2, 2)
    assert span.reference.path == "src/Test.java"
    assert (span.reference.start_line, span.reference.end_line) == (2, 2)
    assert span.reference.file_sha256 == hashlib.sha256(data).hexdigest()
    assert span.text == "  String café;\n"
    assert reader.read_span("src/Test.java", 3, 3).text == "}\r"
    serialized = SourceReference.model_validate_json(span.reference.model_dump_json())
    assert reader.read_reference(serialized) == span
    file.write_bytes(data.replace(b"class Test", b"class Changed"))
    with pytest.raises(EvidenceIntegrityError, match="since capture"):
        reader.read_reference(serialized)


@pytest.mark.parametrize(
    "path",
    [
        "../Outside.java",
        r"src\..\Outside.java",
        r"C:\Outside.java",
        r"C:Outside.java",
        r"\\server\share\Outside.java",
        "/Outside.java",
        "Test.java:stream",
        "NUL.java",
        "src/./../Test.java",
        "Test.java/",
    ],
)
def test_read_rejects_unsafe_paths(tree, path):
    with pytest.raises(EvidenceError):
        RepositoryEvidence(tree).read_span(path, 1, 1)


def test_invalid_roots_are_rejected(tree):
    (tree / "Test.java").touch()
    unsafe = tree / "scorer" / "source"
    unsafe.mkdir(parents=True)
    for candidate in (tree / "absent", unsafe, tree / "Test.java", tree / ".."):
        with pytest.raises(EvidenceError):
            RepositoryEvidence(candidate)


def test_canonical_path_is_rechecked_against_exclusions(tree, monkeypatch):
    requested = tree / "alias" / "Case.java"
    requested.parent.mkdir()
    requested.touch()
    protected = tree / "scorer" / "Case.java"
    reader = RepositoryEvidence(tree)
    original_resolve = Path.resolve

    def resolve_alias(path, *, strict=False):
        if path == requested:
            return protected
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve_alias)
    with pytest.raises(EvidenceError, match="source scope"):
        reader.read_span("alias/Case.java", 1, 1)


def test_replaced_root_is_rejected(tree):
    reader = RepositoryEvidence(tree)
    tree.rename(tree.with_name("previous"))
    tree.mkdir()
    with pytest.raises(EvidenceIntegrityError, match="authorized directory"):
        reader.list_java_files()


@pytest.mark.parametrize("start,end", [(0, 1), (2, 1), (True, 1), (1, 3)])
def test_invalid_ranges_are_rejected(tree, start, end):
    (tree / "Test.java").write_bytes(b"class Test {\n}\n")
    with pytest.raises(EvidenceError):
        RepositoryEvidence(tree).read_span("Test.java", start, end)


def test_missing_encoding_and_binary_files_fail_safely(tree):
    (tree / "Broken.java").write_bytes(b"\xff")
    (tree / "Binary.java").write_bytes(b"source\x00data")
    reader = RepositoryEvidence(tree)
    for path in ("Broken.java", "Binary.java", "Absent.java"):
        with pytest.raises(EvidenceError):
            reader.read_span(path, 1, 1)
    with pytest.raises(EvidenceError):
        reader.search_identifier("helper")


def test_identifier_and_declaration_search_preserve_ambiguity(tree):
    (tree / "A.java").write_bytes(
        b"class A {\r\n  // void helper() {}\r\n"
        b'  String s = "helper";\r\n  public static String helper(String x) {\r\n'
        b"    return helper(x);\r\n  }\r\n  void helpers() {}\r\n}\r\n"
    )
    (tree / "B.java").write_bytes(
        b"class B {\n  /* void helper() {} */\n"
        b'  String t = """\n  void helper() {}\n  """;\n'
        b"  public java.util.List<String> helper(int x) { }\n}\n"
    )
    reader = RepositoryEvidence(tree)
    hits = reader.search_identifier("helper")
    assert hits.complete
    assert [(hit.reference.path, hit.reference.start_line) for hit in hits.matches] == [
        ("A.java", 4),
        ("A.java", 5),
        ("B.java", 6),
    ]
    declarations = reader.find_declarations("helper")
    assert declarations.complete
    assert [(hit.reference.path, hit.reference.start_line) for hit in declarations.matches] == [
        ("A.java", 4),
        ("B.java", 6),
    ]
    assert declarations.matches[0].text.endswith("\r\n")
    assert reader.read_reference(declarations.matches[0].reference) == declarations.matches[0]
    assert reader.find_declarations("missing").matches == ()
    with pytest.raises(EvidenceError, match="simple Java identifier"):
        reader.search_identifier("helper.*")


def test_read_and_search_enforce_byte_and_line_budgets(tree):
    (tree / "A.java").write_bytes(b"helper\n" + b"x" * 200 + b"\n")
    with pytest.raises(EvidenceLimitError, match="file byte"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_file_bytes=20)).read_span("A.java", 1, 1)
    with pytest.raises(EvidenceLimitError, match="span line"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_span_lines=1)).read_span("A.java", 1, 2)
    with pytest.raises(EvidenceLimitError, match="output byte"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_output_bytes=200)).read_span(
            "A.java", 2, 2
        )
    with pytest.raises(EvidenceLimitError, match="Total search input"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_search_bytes=30)).search_identifier(
            "helper"
        )
    with pytest.raises(EvidenceLimitError, match="output byte"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_output_bytes=10)).list_java_files()


def test_search_signals_truncation_instead_of_claiming_uniqueness(tree):
    (tree / "A.java").write_bytes(b"helper\nhelper\n")
    result = RepositoryEvidence(tree, limits=EvidenceLimits(max_matches=1)).search_identifier(
        "helper"
    )
    assert not result.complete
    assert len(result.matches) == 1
    size = len(result.model_dump_json().encode())
    limited = RepositoryEvidence(tree, limits=EvidenceLimits(max_output_bytes=size))
    assert limited.search_identifier("helper") == result
    # An exact match at the limit is complete if nothing was omitted.
    (tree / "A.java").write_bytes(b"helper\n")
    assert (
        RepositoryEvidence(tree, limits=EvidenceLimits(max_matches=1))
        .search_identifier("helper")
        .complete
    )


def test_inventory_bounds_java_count_and_entries_including_exclusions(tree):
    (tree / "A.java").touch()
    (tree / "B.java").touch()
    (tree / ".env").touch()
    with pytest.raises(EvidenceLimitError, match="file count"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_files=1)).list_java_files()
    with pytest.raises(EvidenceLimitError, match="entry limit"):
        RepositoryEvidence(tree, limits=EvidenceLimits(max_entries=2)).list_java_files()


def test_hard_link_cannot_expose_an_external_file(tree):
    outside = tree.parent / "Outside.java"
    outside.write_bytes(b"class Outside {}\n")
    os.link(outside, tree / "Alias.java")
    reader = RepositoryEvidence(tree)
    with pytest.raises(EvidenceError, match="Hard-linked"):
        reader.read_span("Alias.java", 1, 1)


def test_symlink_to_an_inside_file_is_rejected(tree):
    target = tree / "Target.java"
    target.touch()
    link = tree / "Alias.java"
    try:
        link.symlink_to(target)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account cannot create symbolic links.")
        raise
    reader = RepositoryEvidence(tree)
    with pytest.raises(EvidenceError, match="links"):
        reader.read_span("Alias.java", 1, 1)
    with pytest.raises(EvidenceError, match="links"):
        reader.list_java_files()


@pytest.mark.skipif(os.name == "nt", reason="The junction test covers folder links on Windows.")
def test_folder_symlink_cannot_expose_an_external_directory(tree):
    outside = tree.parent / "outside"
    outside.mkdir()
    (outside / "Outside.java").touch()
    link = tree / "alias"
    link.symlink_to(outside, target_is_directory=True)
    reader = RepositoryEvidence(tree)
    with pytest.raises(EvidenceError):
        reader.read_span("alias/Outside.java", 1, 1)
    with pytest.raises(EvidenceError):
        reader.list_java_files()
    with pytest.raises(EvidenceError):
        RepositoryEvidence(link)


@pytest.mark.skipif(os.name != "nt", reason="Windows junction")
def test_junction_cannot_expose_an_external_directory(tree):
    from _winapi import CreateJunction

    outside = tree.parent / "outside"
    outside.mkdir()
    (outside / "Outside.java").touch()
    link = tree / "alias"
    CreateJunction(str(outside), str(link))
    assert link.is_junction()
    reader = RepositoryEvidence(tree)
    with pytest.raises(EvidenceError, match="junctions"):
        reader.read_span("alias/Outside.java", 1, 1)
    with pytest.raises(EvidenceError, match="junctions"):
        reader.list_java_files()
    with pytest.raises(EvidenceError, match="junctions"):
        RepositoryEvidence(link)


def test_file_descriptor_must_match_the_inspected_source(tree, monkeypatch):
    (tree / "Test.java").write_bytes(b"class Test {}\n")
    external = tree.parent / "External.java"
    external.write_bytes(b"class Evil {}\n")
    actual_open = os.open

    def changed_open(name, flags):
        return actual_open(external, flags)

    monkeypatch.setattr(os, "open", changed_open)
    with pytest.raises(EvidenceIntegrityError, match="before"):
        RepositoryEvidence(tree).read_span("Test.java", 1, 1)
