"""Create or check the hashed Linux lockfiles in containers/.

    python scripts/linux_locks.py          # resolve in the pinned Python image, then write
    python scripts/linux_locks.py --check  # compare the files with pyproject, Windows pins and PyPI

Resolution runs in the base image of the Dockerfile, so markers and wheel tags are those of the real
target. Every version comes from requirements-win.lock. Only wheels are accepted. One hash is written
for each package, so an installation with --require-hashes takes exactly that file.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "containers"
WINDOWS = ROOT / "requirements-win.lock"
LINE = re.compile(r"^([A-Za-z0-9._-]+)==(\S+) --hash=sha256:([0-9a-f]{64})$")
FORBIDDEN = {
    "api": {"semgrep", "mcp", "wcmatch", "pytest", "ruff", "mypy", "pywin32", "colorama", "pip"},
    "worker": {"pytest", "ruff", "mypy", "pywin32", "pip"},
}


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def windows_pins() -> dict[str, str]:
    lines = WINDOWS.read_text(encoding="utf-8").splitlines()
    pins = (line.strip().split("==") for line in lines if "==" in line)
    return {normal(name): version for name, version in pins}


def wanted() -> dict[str, list[str]]:
    """The direct requirements of each image, taken from pyproject.toml."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = project["project"]["optional-dependencies"]
    api = (
        project["project"]["dependencies"] + extras["database"] + extras["api"] + extras["metrics"]
    )
    worker = api + extras["scanner"]
    pytest = [item for item in project["dependency-groups"]["dev"] if item.startswith("pytest")]
    return {
        "build": project["build-system"]["requires"],
        "api": api,
        "worker": worker,
        "test": worker + extras["review"] + pytest,
    }


def base_image() -> str:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    (image,) = re.findall(r"^FROM (python:\S+@sha256:[0-9a-f]{64}) AS python$", text, re.M)
    return image


def resolve(requirements: list[str]) -> dict[str, tuple[str, str]]:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "in.txt").write_text("\n".join(requirements), encoding="utf-8")
        pins = "\n".join(f"{name}=={version}" for name, version in windows_pins().items())
        (work / "pins.txt").write_text(pins, encoding="utf-8")
        command = (
            "docker run --rm --cap-drop ALL --security-opt no-new-privileges --cpus 2 --memory 1g"
        ).split()
        command += ["--mount", f"type=bind,source={work},target=/work,readonly", base_image()]
        command += "pip install --dry-run --ignore-installed --only-binary=:all: --quiet".split()
        command += "--disable-pip-version-check --no-cache-dir --report -".split()
        command += "-r /work/in.txt -c /work/pins.txt".split()
        result = subprocess.run(command, stdout=subprocess.PIPE, timeout=300, check=True)
    found = {}
    for item in json.loads(result.stdout)["install"]:
        data = item["metadata"]
        if not item["download_info"]["url"].endswith(".whl"):
            raise SystemExit(f"{data['name']} has no wheel.")
        digest = item["download_info"]["archive_info"]["hashes"]["sha256"]
        found[normal(data["name"])] = (data["version"], digest)
    return found


def write(name: str, packages: dict[str, tuple[str, str]]) -> None:
    lines = [
        f"# {name}: CPython 3.13, Linux x86-64 (glibc). Written by scripts/linux_locks.py. Do not edit.",
        f"# Resolved in {base_image()}",
        *(f"{key}=={v} --hash=sha256:{d}" for key, (v, d) in sorted(packages.items())),
    ]
    path = FOLDER / f"requirements-{name}-linux.lock"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{path.name}: {len(packages)} packages")


def read(name: str) -> dict[str, tuple[str, str]]:
    path = FOLDER / f"requirements-{name}-linux.lock"
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        match = LINE.match(line)
        if not match:
            raise SystemExit(f"{path.name}: this line is not a pinned, hashed package: {line}")
        found[match[1]] = (match[2], match[3])
    return found


def problems(name: str, packages: dict[str, tuple[str, str]]) -> list[str]:
    """Check one lockfile without the network."""
    pins = windows_pins()
    found = [
        f"{key} is {version}, and {pins.get(key, 'missing')} on Windows"
        for key, (version, _) in packages.items()
        if pins.get(key) != version
    ]
    found += [f"{key} must not be here" for key in FORBIDDEN.get(name, set()) & packages.keys()]
    direct = {normal(re.split(r"[\[<>=]", item)[0]) for item in wanted()[name]}
    return found + [f"{key} is required and missing" for key in direct - packages.keys()]


def published(item: tuple[str, tuple[str, str]]) -> str | None:
    """Ask PyPI whether this exact file exists, is a Linux or universal wheel, and is not yanked."""
    name, (version, digest) = item
    with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as response:
        files = json.load(response)["urls"]
    file = next((file for file in files if file["digests"]["sha256"] == digest), None)
    if file is None:
        return f"{name} {version}: PyPI does not list this hash"
    fits = file["filename"].endswith(("-none-any.whl", "x86_64.whl")) and not file["yanked"]
    return None if fits else f"{name} {version}: {file['filename']} does not fit"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="change nothing and compare with PyPI")
    check = parser.parse_args().check
    failed = []
    for name, requirements in wanted().items():
        if not check:
            write(name, resolve(requirements))
        packages = read(name)
        failed += [f"{name}: {text}" for text in problems(name, packages)]
        if check:
            with ThreadPoolExecutor(8) as pool:
                answers = list(pool.map(published, packages.items()))
            failed += [f"{name}: {text}" for text in answers if text]
            print(f"{name}: compared {len(packages)} hashes with PyPI")
    print(*failed, sep="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
