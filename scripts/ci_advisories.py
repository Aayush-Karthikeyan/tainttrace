"""Hosted security checks for pinned dependencies, container images and runtime releases."""

import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

from linux_locks import ROOT, windows_pins

POLICY = ROOT / ".github/advisory-exceptions.json"
OSV = "https://api.osv.dev/v1/querybatch"
IMAGE_TAGS = {name: f"tainttrace-{name}:local" for name in ("api", "worker", "web")}
IMAGE_TAGS["postgres"] = "postgres:17.12-trixie"
OBSERVABILITY_IMAGES = {
    "prometheus": (
        "prom/prometheus-linux-amd64:v3.13.7-distroless"
        "@sha256:4d8daef6a5637305980a935df94f4b329dbcdbc022a64b35a7c584fa2a2c83de"
    ),
    "grafana": (
        "grafana/grafana:13.4.1-distroless-slim"
        "@sha256:7cc76953fd56a686f504fe3457bad766db2d2178285a087cb6c24c2b96502a0f"
    ),
}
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
    scope: str,
    findings: set[tuple[str, str]],
    accepted: dict[str, list[str]],
    expires: str,
    not_affected: dict[tuple[str, str], str] | None = None,
) -> bool:
    """Show every finding, and return whether the gate must fail."""
    active = datetime.now(UTC).date() < datetime.fromisoformat(expires).date()
    not_affected = {key: end for key, end in (not_affected or {}).items() if key in findings}
    rejected = 0
    for package, advisory in sorted(findings):
        if end := not_affected.get((package, advisory)):
            print(f"{scope}: not affected, reviewed until {end} {package} {advisory}")
            continue
        approved = active and advisory in accepted.get(package, [])
        print(
            f"{scope}: {'open, reviewed' if approved else 'REVIEW REQUIRED'} {package} {advisory}"
        )
        rejected += not approved
    opened = len(findings) - len(not_affected)
    print(f"{scope}: {opened} open findings, {rejected} require review (recheck by {expires})")
    if not_affected:
        print(f"{scope}: {len(not_affected)} reported findings reviewed as not affected")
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


def image_findings(response: dict, expected_os: str = "Debian") -> set[tuple[str, str]]:
    if not response["image_metadata"]["os"].startswith(expected_os):
        raise ValueError(f"OSV did not identify the pinned {expected_os} image")
    return {
        (item["package"]["purl"], advisory["id"])
        for result in response["results"]
        for item in result["packages"]
        for advisory in item.get("vulnerabilities", [])
    }


def sha256(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def registry_json(repository: str, digest: str) -> dict:
    """Read an image index or manifest, and check it against its own digest."""
    raw = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", "--raw", f"{repository}@{digest}"],
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
    ).stdout
    if sha256(raw) != digest:
        raise ValueError(f"the registry content does not match {digest}")
    return json.loads(raw)


def archive_identity(archive: Path, file: str) -> tuple[str, str, str]:
    """Return the platform, configuration digest and SHA-256 of one file of a saved image.

    Every layer must match the configuration, so the digest covers the complete content."""
    folder, _, name = file.rpartition("/")
    found = ""
    with tarfile.open(archive) as image:
        (entry,) = json.load(image.extractfile("manifest.json"))
        raw = image.extractfile(entry["Config"]).read()
        config = json.loads(raw)
        for path, expected in zip(entry["Layers"], config["rootfs"]["diff_ids"], strict=True):
            layer = image.extractfile(path)
            packed = layer.read(2) == b"\x1f\x8b"
            layer.seek(0)
            content = gzip.GzipFile(fileobj=layer) if packed else layer
            if f"sha256:{hashlib.file_digest(content, 'sha256').hexdigest()}" != expected:
                raise ValueError("a layer does not match the image configuration")
            content.seek(0)
            with tarfile.open(fileobj=content) as files:
                for member in files:
                    if member.name.removeprefix("./") == f"{folder}/.wh.{name}":
                        found = ""
                    elif member.name.removeprefix("./") == file:
                        data = files.extractfile(member) if member.isreg() else None
                        found = hashlib.file_digest(data, "sha256").hexdigest() if data else ""
    return f"{config['os']}/{config['architecture']}", sha256(raw), found


def check_not_affected(review: dict, scope: dict, response: dict, archive: Path) -> None:
    """Raise unless the review is current and covers exactly this advisory and this image."""
    if datetime.now(UTC) >= datetime.fromisoformat(review["expires"]):
        raise ValueError("the approval has expired")
    if review["advisory"] in scope["packages"].get(review["package"], []):
        raise ValueError("the policy also lists it as an accepted vulnerability")
    records = [
        (item["package"]["ecosystem"], advisory["modified"])
        for result in response["results"]
        for item in result["packages"]
        for advisory in item.get("vulnerabilities", [])
        if (item["package"]["purl"], advisory["id"]) == (review["package"], review["advisory"])
    ]
    if records != [(review["ecosystem"], review["advisory_modified"])]:
        raise ValueError("the advisory record or its package ecosystem changed")
    if response["image_metadata"]["os"] != review["os"]:
        raise ValueError("the operating system is not the reviewed one")
    repository, _, index = scope["base"].partition("@")
    if index != review["index"]:
        raise ValueError("the image index is not the reviewed one")
    system, architecture = review["platform"].split("/")
    manifests = [
        row["digest"]
        for row in registry_json(repository, index)["manifests"]
        if (row["platform"]["os"], row["platform"]["architecture"]) == (system, architecture)
    ]
    if manifests != [review["manifest"]]:
        raise ValueError("the platform manifest is not the reviewed one")
    config = registry_json(repository, review["manifest"])["config"]["digest"]
    if archive_identity(archive, review["file"]) != (
        review["platform"],
        config,
        review["file_sha256"],
    ):
        raise ValueError("the scanned image or its file is not the reviewed one")


def reviewed_not_affected(
    name: str, policy: dict, response: dict, archive: Path
) -> dict[tuple[str, str], str]:
    """Return the findings covered by a valid review. A finding without one stays blocking."""
    findings = image_findings(response)
    valid = {}
    for review in policy["not_affected"]:
        key = (review["package"], review["advisory"])
        if review["image"] != name or key not in findings:
            continue
        try:
            check_not_affected(review, policy["images"][name], response, archive)
        except (
            OSError,
            EOFError,
            ValueError,
            LookupError,
            TypeError,
            AttributeError,
            tarfile.TarError,
            subprocess.SubprocessError,
        ) as error:
            print(f"{name}: not-affected review of {review['advisory']} does not apply: {error}")
        else:
            valid[key] = review["expires"]
    return valid


def scan_image(
    scanner: str, image: str, archive: Path, *, expected_os: str = "Debian", inventory: bool = False
) -> dict:
    """Return the complete OSV report of one image, and leave the scanned archive in place."""
    subprocess.run(["docker", "image", "save", "-o", str(archive), image], check=True)
    command = [
        scanner,
        "scan",
        "image",
        "--format=json",
        "--verbosity=error",
        "--archive",
        str(archive),
    ]
    if inventory:
        command.append("--all-packages")
    checked = subprocess.run(
        command,
        text=True,
        encoding="utf-8",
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
    response = json.loads(checked.stdout)
    if bool(image_findings(response, expected_os)) != (checked.returncode == 1):
        raise ValueError(f"OSV report and exit code disagree for {image}")
    return response


def check_observability_images(scanner: str) -> bool:
    """Scan the approved local observability artifacts with no exception scope."""
    overlay = (ROOT / "compose.observability.yaml").read_text("utf-8")
    failed = False
    for name, image in OBSERVABILITY_IMAGES.items():
        if f"image: {image}\n" not in overlay:
            raise ValueError(f"Review the changed artifact for {name}")
        try:
            with tempfile.TemporaryDirectory(prefix="tainttrace-osv-") as temporary:
                response = scan_image(scanner, image, Path(temporary) / "image.tar",
                                      expected_os="Distroless", inventory=True)  # fmt: skip
            ecosystems = {
                item["package"]["ecosystem"]
                for result in response["results"]
                for item in result["packages"]
            }
            if not {"Debian:13", "Go"} <= ecosystems:
                raise ValueError("OSV did not detect both Debian 13 and Go packages")
            findings = image_findings(response, "Distroless")
            for package, advisory in sorted(findings):
                print(f"{name}: REVIEW REQUIRED {package} {advisory}")
            print(f"{name}: {len(findings)} package/advisory pairs require review")
            failed |= bool(findings)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(f"{name}: scan failed: {error}")
            failed = True
    return failed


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
                archive = Path(temporary) / "image.tar"
                response = scan_image(scanner, tag, archive)
                not_affected = reviewed_not_affected(name, policy, response, archive)
            findings = image_findings(response)
            failed |= report(name, findings, scope["packages"], policy["review_by"], not_affected)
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
    parser.add_argument("check", choices=("python", "images", "observability", "runtimes"))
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
        elif args.check == "observability":
            failed = check_observability_images(args.scanner)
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
