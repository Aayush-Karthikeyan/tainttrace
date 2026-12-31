"""Inspect the build contexts and the built images. It needs a running Docker engine.

    python scripts/check_images.py context   # which files can enter a build
    python scripts/check_images.py images    # users, contents, layers and runtime limits

The context check plants harmless files with private names in a temporary folder and asks Docker which
of them it accepts. No real private file is read. Containers run without a network and are removed.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXTS = (".", "frontend")
IMAGES = ("tainttrace-api:local", "tainttrace-worker:local", "tainttrace-web:local")
LIST = b"FROM scratch\nCOPY . /\n"
LIMITS = (
    "--rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --init "
    "--pids-limit 256 --memory 1g --cpus 2 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777"
).split()

PRIVATE = """
.local/postgres/data/PG_VERSION .local/backups/old/dump .local/app/startup-token.txt
.local/app/projects.json .venv/Lib/a.py .git/config .env .env.local .aws/credentials id_rsa
node_modules/a.js datasets/held-out.json artifacts/phase3.2/x.json models/a.gguf
TaintTrace_Personal_Project_Guide.docx tests/t.py docs/d.md Secret.java private/Secret.java
src/Secret.java src/other/Secret.java src/other/a.py src/tainttrace/Secret.java src/tainttrace/.env
src/tainttrace/.env.production src/tainttrace/server.key src/tainttrace/cert.pem
src/tainttrace/data.json src/tainttrace/rules/other.yaml src/tainttrace/app/__pycache__/a.pyc
src/tainttrace/phase3.py containers/notes.txt containers/secret.env requirements-win.lock
frontend/.env frontend/.env.local frontend/src/.env frontend/node_modules/a/index.js
frontend/.next/a.js frontend/.next-e2e/a frontend/test-results/a frontend/tests/e2e/a.ts
frontend/src/key.pem frontend/src/a.test.tsx frontend/src/data.json frontend/scripts/other.mjs
""".split()
WANTED = """
pyproject.toml containers/requirements-api-linux.lock src/tainttrace/app/api.py
src/tainttrace/rules/java-sql.yaml frontend/package.json frontend/src/app/page.tsx
""".split()

# Names that must not exist anywhere in a final image.
NAMES = re.compile(
    r"(^|/)(\.env(\..*)?|\.git|\.venv|\.local/.+|startup-token\.txt|projects\.json|[^/]*\.pgpass|PG_VERSION"
    r"|TaintTrace_Personal.*|[^/]*\.(java|gguf|docx|sqlite3?))$"
)
FOLDERS = re.compile(r"(^|/)(datasets|artifacts|backups|benchmark|tests)(/|$)")
PACKAGES = re.compile(r"/(site-packages|node_modules)/|^/(usr|var)/")  # Third-party file names.
SECRET = re.compile(r"password|passwd|secret|token|api[_-]?key|private[_-]?key", re.I)
ABSENT = {
    "tainttrace-api:local": "semgrep mcp wcmatch pip pytest ruff mypy",
    "tainttrace-worker:local": "pip pytest ruff mypy",
}


def docker(*words: str, data: bytes | None = None, timeout: int = 300, check: bool = True):
    return subprocess.run(
        ["docker", *words], input=data, capture_output=True, timeout=timeout, check=check
    )


def context_files(folder: Path) -> set[str]:
    """Ask BuildKit itself. A home-made matcher could disagree with the real rules."""
    result = docker(
        "build", "--quiet", "--file", "-", "--output", "type=tar,dest=-", str(folder), data=LIST
    )
    with tarfile.open(fileobj=BytesIO(result.stdout)) as archive:
        return {item.name for item in archive if not item.isdir()}


def check_context() -> list[str]:
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for name in PRIVATE + WANTED:
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            (copy / name).write_text("planted", encoding="ascii")
        accepted = set()
        for name in CONTEXTS:
            shutil.copy(ROOT / name / ".dockerignore", copy / name / ".dockerignore")
            accepted |= {str(Path(name, item).as_posix()) for item in context_files(copy / name)}
        problems += [f"private file accepted: {item}" for item in accepted & set(PRIVATE)]
        problems += [f"needed file refused: {item}" for item in set(WANTED) - accepted]
    print(f"planted {len(PRIVATE)} private names; accepted {sorted(accepted)}")
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.split("\n")  # fmt: skip
    for name in CONTEXTS:
        files = {str(Path(name, item).as_posix()) for item in context_files(ROOT / name)}
        print(f"real context {name!r}: {len(files)} files")
        problems += [f"not a repository file: {item}" for item in files - set(tracked)]
    return problems


def image_files(image: str) -> set[str]:
    """List the merged file system of a container that is created and never started."""
    name = docker("create", "--network", "none", image).stdout.decode().strip()
    try:
        archive = docker("export", name).stdout
    finally:
        docker("rm", name)
    with tarfile.open(fileobj=BytesIO(archive)) as files:
        return {item.name for item in files}


def check_image(image: str) -> list[str]:
    details = json.loads(docker("image", "inspect", image).stdout)[0]
    history = docker("history", "--no-trunc", "--format", "{{.CreatedBy}}", image).stdout.decode()
    settings = details["Config"]
    files = image_files(image)
    problems = []
    if settings.get("User") != "10001:10001":
        problems.append(f"user is {settings.get('User')!r}")
    if settings.get("ExposedPorts") or settings.get("Volumes"):
        problems.append("it declares a port or a volume")
    # GPG_KEY and *_SHA256 are public values of the official base images.
    names = [entry.split("=")[0] for entry in settings["Env"]]
    problems += [f"environment name {name}" for name in names if SECRET.search(name)]
    problems += [
        f"file {name}"
        for name in sorted(files)
        if NAMES.search(name) or (FOLDERS.search(name) and not PACKAGES.search("/" + name))
    ]
    problems += [f"history: {line[:120]}" for line in history.splitlines() if SECRET.search(line)]
    if image == "tainttrace-web:local":
        found = [n for n in files if re.search(r"(^|/)(npm|yarn[^/]*|corepack)(/|$)|\.tsx?$", n)]
        problems += [f"build tool or source {name}" for name in sorted(found)[:5]]
        identity = ["--entrypoint", "id", image]
    else:
        code = (
            "import importlib.util as u,sys;"
            f"print([n for n in {ABSENT[image].split()!r} if u.find_spec(n)]);"
        )
        found = docker("run", *LIMITS, "--entrypoint", "python", image, "-c", code).stdout.decode()
        if found.strip() != "[]":
            problems.append(f"unwanted packages {found.strip()}")
        identity = ["--entrypoint", "id", image]
    who = docker("run", *LIMITS, *identity).stdout.decode().strip()
    probe = (
        "grep -E '^(CapEff|CapBnd|NoNewPrivs|Seccomp):' /proc/self/status;"
        "for d in / /etc /usr /opt /app /srv/tainttrace /srv/tainttrace/.local /tmp; do"
        " [ -d $d ] && { touch $d/.probe 2>/dev/null && echo writable $d; }; done; true"
    )
    limits = docker("run", *LIMITS, "--entrypoint", "sh", image, "-c", probe).stdout.decode()
    writable = re.findall(r"^writable (\S+)$", limits, re.M)
    if "uid=10001" not in who or writable != ["/tmp"] or "NoNewPrivs:\t1" not in limits:
        problems.append(f"runtime limits: {who}, writable {writable}")
    if "CapEff:\t0000000000000000" not in limits or "CapBnd:\t0000000000000000" not in limits:
        problems.append("capabilities remain")
    print(
        f"{image}: {details['Size'] / 1e6:.0f} MB unpacked, {len(files)} files, {who.split()[0]}, "
        f"writable {writable}, {details['Id']}"
    )
    return [f"{image}: {text}" for text in problems]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("part", choices=("context", "images"))
    part = parser.parse_args().part
    problems = check_context() if part == "context" else []
    if part == "images":
        for image in IMAGES:
            problems += check_image(image)
    print(*(problems or ["No problem found."]), sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
