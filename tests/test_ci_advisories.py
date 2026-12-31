"""Test the advisory decision paths without a scanner, images or advisory network."""

import copy
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import ci_advisories  # noqa: E402


def test_only_the_reviewed_identity_is_accepted(capsys):
    identity = "sample==1.0"
    accepted = {identity: ["GHSA-reviewed"]}
    reviewed = {(identity, "GHSA-reviewed")}
    assert not ci_advisories.report("PyPI", reviewed, accepted, "2099-01-01")
    assert ci_advisories.report("PyPI", reviewed, accepted, "2000-01-01")
    new_version = {("sample==1.1", "GHSA-reviewed")}
    new_advisory = {(identity, "GHSA-new")}
    assert ci_advisories.report(
        "PyPI", reviewed | new_version | new_advisory, accepted, "2099-01-01"
    )
    log = capsys.readouterr().out
    assert "open, reviewed sample==1.0 GHSA-reviewed" in log
    assert "REVIEW REQUIRED sample==1.1 GHSA-reviewed" in log
    assert "REVIEW REQUIRED sample==1.0 GHSA-new" in log


@pytest.mark.parametrize(
    "response",
    [{"results": []}, {"results": [{"vulns": [], "next_page_token": "more"}]}],
)
def test_incomplete_osv_responses_fail(monkeypatch, response):
    monkeypatch.setattr(ci_advisories, "fetch", lambda *args: json.dumps(response))
    with pytest.raises(ValueError, match="[Ii]ncomplete"):
        ci_advisories.python_findings({"sample": "1.0"})


def test_osv_outage_returns_a_failing_command_status(monkeypatch, capsys, tmp_path):
    def offline(*args):
        raise OSError("fixture advisory service offline")

    monkeypatch.setattr(ci_advisories, "fetch", offline)
    policy = {"python": {}, "review_by": "2099-01-01"}
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    monkeypatch.setattr(ci_advisories, "POLICY", path)
    monkeypatch.setattr(sys, "argv", ["ci_advisories.py", "python"])
    with pytest.raises(SystemExit, match="1"):
        ci_advisories.main()
    assert "security check failed" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("exit_code", "stderr", "message"),
    [
        (127, "", "could not complete"),
        (0, "ERROR: advisory service unavailable", "could not complete"),
        (1, "", "report and exit code disagree"),
    ],
)
def test_image_scanner_errors_cannot_pass_the_gate(
    monkeypatch, tmp_path, exit_code, stderr, message
):
    report = {"results": [], "image_metadata": {"os": "Debian GNU/Linux 13 (trixie)"}}

    def run(command, **kwargs):
        if command[0] == "docker":
            return subprocess.CompletedProcess(command, 0)
        return subprocess.CompletedProcess(command, exit_code, json.dumps(report), stderr)

    monkeypatch.setattr(ci_advisories.subprocess, "run", run)
    with pytest.raises(ValueError, match=message):
        ci_advisories.scan_image("osv-scanner", "fixture:local", tmp_path / "image.tar")


PACKAGE, ADVISORY = "pkg:deb/debian/less@668-1?arch=amd64&distro=trixie", "DEBIAN-CVE-2026-158802"
FINDING = (PACKAGE, ADVISORY)


def test_observability_scan_requires_inventory_and_denies_unreviewed_findings(monkeypatch, capsys):
    data = {
        "image_metadata": {"os": "Distroless"},
        "results": [{"packages": [
            {"package": {"ecosystem": "Debian:13", "purl": "pkg:deb/debian/sample@1"}},
            {"package": {"ecosystem": "Go", "purl": "pkg:golang/sample@1"},
             "vulnerabilities": [{"id": "GHSA-fixture"}]},
        ]}],
    }  # fmt: skip

    def scanned(scanner, image, archive, *, expected_os, inventory):
        assert expected_os == "Distroless" and inventory and "@sha256:" in image
        return data

    monkeypatch.setattr(ci_advisories, "scan_image", scanned)
    assert ci_advisories.check_observability_images("fixture")
    assert capsys.readouterr().out.count("REVIEW REQUIRED") == 2
    data["results"][0]["packages"].pop(0)
    assert ci_advisories.check_observability_images("fixture")
    assert "did not detect both" in capsys.readouterr().out


def digest(data):
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def tar(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


def write_image(path, *layers, diff_ids=None, architecture="amd64"):
    """Write an image as `docker image save` does. The second layer is compressed."""
    diff_ids = diff_ids or [digest(layer) for layer in layers]
    config = json.dumps(
        {"os": "linux", "architecture": architecture, "rootfs": {"diff_ids": diff_ids}}
    ).encode()
    blobs = {f"l{i}": gzip.compress(data) if i else data for i, data in enumerate(layers)}
    entry = [{"Config": "config", "Layers": list(blobs)}]
    path.write_bytes(tar({"manifest.json": json.dumps(entry).encode(), "config": config, **blobs}))
    return digest(config)


@pytest.fixture
def reviewed(monkeypatch, tmp_path):
    """A small image, its registry, an OSV report and a review that covers exactly this image."""
    archive = tmp_path / "image.tar"
    config = write_image(archive, tar({"usr/bin/less": b"old"}), tar({"./usr/bin/less": b"668"}))
    manifest = json.dumps({"config": {"digest": config}}).encode()
    rows = [
        {"digest": digest(manifest), "platform": {"os": "linux", "architecture": "amd64"}},
        {"digest": digest(b"arm"), "platform": {"os": "linux", "architecture": "arm64"}},
    ]
    index = json.dumps({"manifests": rows}).encode()
    registry = {digest(manifest): manifest, digest(index): index}

    def run(command, **kwargs):
        assert command[:5] == ["docker", "buildx", "imagetools", "inspect", "--raw"]
        return subprocess.CompletedProcess(command, 0, registry[command[5].partition("@")[2]])

    monkeypatch.setattr(ci_advisories.subprocess, "run", run)
    review = {
        "image": "postgres",
        "advisory": ADVISORY,
        "advisory_modified": "2026-12-27T22:00:10Z",
        "package": PACKAGE,
        "ecosystem": "Debian:13",
        "os": "Debian GNU/Linux 13 (trixie)",
        "platform": "linux/amd64",
        "index": digest(index),
        "manifest": digest(manifest),
        "file": "usr/bin/less",
        "file_sha256": hashlib.sha256(b"668").hexdigest(),
        "expires": "2099-01-01T00:00:00+00:00",
    }
    package = {
        "package": {"purl": PACKAGE, "ecosystem": "Debian:13"},
        "vulnerabilities": [{"id": ADVISORY, "modified": "2026-12-27T22:00:10Z"}],
    }
    return {
        "archive": archive,
        "registry": registry,
        "policy": {
            "not_affected": [review],
            "images": {"postgres": {"base": f"postgres:17@{digest(index)}", "packages": {}}},
        },
        "response": {
            "image_metadata": {"os": "Debian GNU/Linux 13 (trixie)"},
            "results": [{"packages": [package]}],
        },
    }


def gate(case):
    """Return whether the gate fails, as check_images decides it."""
    response, policy = case["response"], case["policy"]
    valid = ci_advisories.reviewed_not_affected("postgres", policy, response, case["archive"])
    findings, accepted = (
        ci_advisories.image_findings(response),
        policy["images"]["postgres"]["packages"],
    )
    return ci_advisories.report("postgres", findings, accepted, "2099-01-01", valid)


def test_a_not_affected_finding_stays_visible_and_is_not_called_accepted(reviewed, capsys):
    assert not gate(reviewed)
    log = capsys.readouterr().out
    assert f"not affected, reviewed until 2099-01-01T00:00:00+00:00 {PACKAGE} {ADVISORY}" in log
    assert "0 open findings, 0 require review" in log and "open, reviewed" not in log
    assert "1 reported findings reviewed as not affected" in log


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("expires", "2026-01-01T00:00:00+00:00", "expired"),
        ("expires", "2099-01-01T00:00:00", "does not apply"),  # Without a time zone.
        ("advisory_modified", "2026-12-28T00:00:00Z", "advisory record"),
        ("ecosystem", "Debian:12", "ecosystem"),
        ("os", "Debian GNU/Linux 12 (bookworm)", "operating system"),
        ("platform", "linux/arm64", "platform manifest"),
        ("index", digest(b"other"), "image index"),
        ("manifest", digest(b"other"), "platform manifest"),
        ("file", "usr/bin/more", "scanned image or its file"),
        ("file_sha256", "0" * 64, "scanned image or its file"),
        # A review of something else is not used for this finding at all.
        ("image", "api", "REVIEW REQUIRED"),
        ("advisory", "DEBIAN-CVE-2026-158803", "REVIEW REQUIRED"),
        ("package", PACKAGE.replace("668-1", "668-2"), "REVIEW REQUIRED"),
        ("package", PACKAGE.replace("amd64", "arm64"), "REVIEW REQUIRED"),
    ],
)
def test_a_review_with_another_identity_or_date_blocks(reviewed, capsys, field, value, reason):
    reviewed["policy"]["not_affected"][0][field] = value
    assert gate(reviewed)
    log = capsys.readouterr().out
    assert reason in log and f"REVIEW REQUIRED {PACKAGE} {ADVISORY}" in log


@pytest.mark.parametrize("field", ["expires", "manifest", "file_sha256", "advisory_modified"])
def test_a_review_with_a_missing_condition_blocks(reviewed, field):
    del reviewed["policy"]["not_affected"][0][field]
    assert gate(reviewed)


def test_the_approval_ends_at_its_exact_time(reviewed, monkeypatch):
    end = ci_advisories.datetime.fromisoformat("2027-01-11T00:00:00+00:00")
    reviewed["policy"]["not_affected"][0]["expires"] = end.isoformat()
    now = end

    class Clock(ci_advisories.datetime):
        @classmethod
        def now(cls, zone):
            return now.astimezone(zone)

    monkeypatch.setattr(ci_advisories, "datetime", Clock)
    assert gate(reviewed)
    now = end.replace(year=2026, month=12, day=31)
    assert not gate(reviewed)


def test_other_findings_still_block_next_to_a_valid_review(reviewed, capsys):
    package = reviewed["response"]["results"][0]["packages"][0]
    package["vulnerabilities"].append({"id": "DEBIAN-CVE-2099-1", "modified": "x"})
    other = copy.deepcopy(package)
    other["package"]["purl"] = "pkg:deb/debian/other@1?arch=amd64&distro=trixie"
    reviewed["response"]["results"][0]["packages"].append(other)
    assert gate(reviewed)
    log = capsys.readouterr().out
    assert "3 open findings, 3 require review" in log
    assert f"REVIEW REQUIRED {PACKAGE} DEBIAN-CVE-2099-1" in log
    assert f"REVIEW REQUIRED {other['package']['purl']} {ADVISORY}" in log


def test_an_ambiguous_report_blocks(reviewed):
    package = copy.deepcopy(reviewed["response"]["results"][0]["packages"][0])
    reviewed["response"]["results"].append({"packages": [package]})
    assert gate(reviewed)


def test_a_finding_cannot_be_both_accepted_and_not_affected(reviewed, capsys):
    reviewed["policy"]["images"]["postgres"]["packages"] = {PACKAGE: [ADVISORY]}
    gate(reviewed)
    assert "not affected, reviewed" not in capsys.readouterr().out


@pytest.mark.parametrize("change", ["file", "deleted", "layer", "architecture", "damaged"])
def test_another_scanned_image_blocks(reviewed, change):
    old, new = tar({"usr/bin/less": b"old"}), tar({"usr/bin/less": b"668"})
    archive = reviewed["archive"]
    if change == "file":
        write_image(archive, old, tar({"usr/bin/less": b"changed"}))
    elif change == "deleted":
        write_image(archive, new, tar({"usr/bin/.wh.less": b""}))
    elif change == "layer":  # The configuration is the reviewed one, and the content is not.
        diff_ids = [digest(old), digest(tar({"./usr/bin/less": b"668"}))]
        write_image(archive, tar({"etc/other": b""}), new, diff_ids=diff_ids)
    elif change == "architecture":
        write_image(archive, old, new, architecture="arm64")
    else:
        archive.write_bytes(archive.read_bytes()[:700])
    assert gate(reviewed)


def test_a_file_that_a_later_layer_deletes_is_not_found(tmp_path):
    archive = tmp_path / "image.tar"
    layers = tar({"usr/bin/less": b"668"}), tar({"usr/bin/.wh.less": b""})
    config = write_image(archive, *layers)
    assert ci_advisories.archive_identity(archive, "usr/bin/less") == ("linux/amd64", config, "")


def test_registry_content_that_does_not_match_its_digest_blocks(reviewed, capsys):
    for key in reviewed["registry"]:
        reviewed["registry"][key] += b" "
    assert gate(reviewed)
    assert "registry content does not match" in capsys.readouterr().out


def test_an_unavailable_registry_blocks(reviewed, monkeypatch):
    def offline(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(ci_advisories.subprocess, "run", offline)
    assert gate(reviewed)


def test_the_published_policy_has_only_the_approved_not_affected_review():
    policy = json.loads(ci_advisories.POLICY.read_text("utf-8"))
    (review,) = policy["not_affected"]
    assert (review["image"], review["package"], review["advisory"]) == ("postgres", *FINDING)
    assert review["expires"] == "2027-01-11T00:00:00+00:00"
    assert policy["images"]["postgres"]["base"].endswith("@" + review["index"])
    assert not any(ADVISORY in ids for ids in policy["images"]["postgres"]["packages"].values())
