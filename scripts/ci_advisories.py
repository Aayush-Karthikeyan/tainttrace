"""Hosted security checks for pinned dependencies, container images and runtime releases."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

from linux_locks import ROOT, windows_pins

POLICY = ROOT / ".github/advisory-exceptions.json"
OSV = "https://api.osv.dev/v1/querybatch"
IMAGE_TAGS = {name: f"tainttrace-{name}:local" for name in ("api", "worker", "web")}
IMAGE_TAGS["postgres"] = "postgres:17.12-trixie"
POSTGRES_RELEASES = "https://www.postgresql.org/versions.json"
NODE_RELEASES = "https://nodejs.org/dist/index.json"
PYTHON_RELEASES = "https://www.python.org/ftp/python/"


def fetch(url: str, body: dict | None = None) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept": "application/json", "User-Agent": "TaintTrace-CI"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(url, data=data, headers=headers), timeout=40) as response:
        if response.status != 200:
            raise ValueError(f"{url} returned HTTP {response.status}")
        return response.read()


def report(
    scope: str, findings: set[tuple[str, str]], accepted: dict[str, list[str]], expires: str
) -> bool:
    """Show every finding, and return whether the gate must fail."""
    active = datetime.now(UTC).date() < datetime.fromisoformat(expires).date()
    rejected = 0
    for package, advisory in sorted(findings):
        approved = active and advisory in accepted.get(package, [])
        print(
            f"{scope}: {'open, reviewed' if approved else 'REVIEW REQUIRED'} {package} {advisory}"
        )
        rejected += not approved
    print(
        f"{scope}: {len(findings)} open findings, {rejected} require review (recheck by {expires})"
    )
    return bool(rejected)


def python_findings(pins: dict[str, str]) -> set[tuple[str, str]]:
    queries = [
        {"package": {"ecosystem": "PyPI", "name": name}, "version": version}
        for name, version in pins.items()
    ]
    if not queries:
        raise ValueError("No Python package pins were read")
    results = json.loads(fetch(OSV, {"queries": queries}))["results"]
    if len(results) != len(queries):
        raise ValueError("Incomplete OSV batch response")
    findings = set()
    for (name, version), result in zip(pins.items(), results, strict=True):
        if result.keys() - {"vulns", "next_page_token"} or result.get("next_page_token"):
            raise ValueError(f"Incomplete or unexpected OSV response for {name}")
        for advisory in result.get("vulns", []):
            findings.add((f"{name}=={version}", advisory["id"]))
    return findings


def image_findings(response: dict) -> set[tuple[str, str]]:
    if not response["image_metadata"]["os"].startswith("Debian"):
        raise ValueError("OSV did not identify the pinned Debian image")
    return {
        (item["package"]["purl"], advisory["id"])
        for result in response["results"]
        for item in result["packages"]
        for advisory in item.get("vulnerabilities", [])
    }


def scan_image(scanner: str, image: str, archive: Path) -> set[tuple[str, str]]:
    subprocess.run(["docker", "image", "save", "-o", str(archive), image], check=True)
    checked = subprocess.run(
        [scanner, "scan", "image", "--format=json", "--verbosity=error", "--archive", str(archive)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=420,
    )
    if checked.stderr:
        print(checked.stderr, end="" if checked.stderr.endswith("\n") else "\n")
    if checked.returncode not in (0, 1) or re.search(
        r"\b(error|failed|warning|unavailable)\b", checked.stderr, re.IGNORECASE
    ):
        raise ValueError(f"OSV could not complete {image} (exit {checked.returncode})")
    findings = image_findings(json.loads(checked.stdout))
    if bool(findings) != (checked.returncode == 1):
        raise ValueError(f"OSV report and exit code disagree for {image}")
    return findings


def check_images(scanner: str, policy: dict) -> bool:
    # Each image scope is tied to the reviewed base. A digest change requires a new review.
    reviewed = policy["images"]
    if reviewed.keys() != IMAGE_TAGS.keys():
        raise ValueError("Image exception scopes must match the four image targets")
    failed = False
    for name, tag in IMAGE_TAGS.items():
        scope = reviewed[name]
        base = scope["base"]
        recipe = "frontend/Dockerfile" if name == "web" else "Dockerfile"
        if f"FROM {base} AS " not in (ROOT / recipe).read_text("utf-8"):
            raise ValueError(f"Review exceptions for {name}: its base image changed")
        if name == "postgres":
            if f"image: {base}" not in (ROOT / "compose.yaml").read_text("utf-8"):
                raise ValueError("Review PostgreSQL exceptions: its Compose image changed")
            pinned = f"postgres@{base.split('@', 1)[1]}"
            tag = subprocess.check_output(
                ["docker", "image", "inspect", "--format", "{{.Id}}", pinned], text=True
            ).strip()
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", tag):
                raise ValueError("Docker did not return the ID of the pinned PostgreSQL image")
        try:
            with tempfile.TemporaryDirectory(prefix="tainttrace-osv-") as temporary:
                findings = scan_image(scanner, tag, Path(temporary) / "image.tar")
            failed |= report(name, findings, scope["packages"], policy["review_by"])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(f"{name}: scan failed: {error}")
            failed = True
    return failed


def check_runtimes() -> bool:
    postgres = next(row for row in json.loads(fetch(POSTGRES_RELEASES)) if row["major"] == "17")
    pg_minor = int(postgres["latestMinor"])
    node = [
        tuple(map(int, row["version"][1:].split(".")))
        for row in json.loads(fetch(NODE_RELEASES))
        if row["security"] is True and re.fullmatch(r"v24\.\d+\.\d+", row["version"])
    ]
    # CPython 3.13 is in security-only maintenance. Use final release directories only.
    python = {int(patch) for patch in re.findall(rb'href="3\.13\.(\d+)/"', fetch(PYTHON_RELEASES))}
    if not postgres["supported"] or pg_minor < 12 or max(node) < (24, 24, 0) or 18 not in python:
        raise ValueError("An upstream feed does not contain the expected supported releases")
    checks = [
        ("PostgreSQL", (17, pg_minor), (17, 12)),
        ("Node security", max(node), (24, 24, 0)),
        ("CPython", (3, 13, max(python)), (3, 13, 18)),
    ]
    for name, newest, reviewed in checks:
        version = ".".join(str(part) for part in newest)
        print(
            f"{name}: latest {version}{' requires review' if newest > reviewed else ' is reviewed'}"
        )
    print(
        "Windows CPython 3.13.7 is retained for historical regression coverage. See the 5A review."
    )
    return any(newest > reviewed for _, newest, reviewed in checks)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("python", "images", "runtimes"))
    parser.add_argument("scanner", nargs="?", default="osv-scanner")
    args = parser.parse_args()
    try:
        policy = json.loads(POLICY.read_text("utf-8"))
        if args.check == "python":
            failed = report(
                "PyPI", python_findings(windows_pins()), policy["python"], policy["review_by"]
            )
        elif args.check == "images":
            # Keep one image archive at a time in runner-local temporary storage.
            os.environ["TMPDIR"] = os.environ.get("RUNNER_TEMP", tempfile.gettempdir())
            failed = check_images(args.scanner, policy)
        else:
            failed = check_runtimes()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        StopIteration,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"{args.check}: security check failed: {error}\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
