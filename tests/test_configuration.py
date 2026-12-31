"""Keep the configuration reference tied to the shipped entry points and manifests."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SETTING = r"[A-Z][A-Z0-9_]*"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def environment_in_product() -> set[str]:
    python = [
        *(ROOT / "src/tainttrace/app").glob("*.py"),
        *(
            ROOT / "src/tainttrace" / name
            for name in ("runtime.py", "review_store.py", "semgrep.py")
        ),
        *(ROOT / "scripts" / name for name in ("local.py", "compose.py", "use-tools.ps1")),
        ROOT / "frontend/tests/e2e/services.py",
    ]
    native = "\n".join(read(path) for path in python)
    names = set(re.findall(r"\bTAINTTRACE_[A-Z_]+\b", native))
    names.update(
        re.findall(rf"""os\.environ(?:\.get\(|\[)["']({SETTING}|SystemRoot)["']""", native)
    )
    names.update(re.findall(r"\b((?:SEMGREP_|PYTHON)[A-Z0-9_]+)=", native))
    names.update(re.findall(r'"((?:COMPOSE|PGCLIENT|SEMGREP|PYTHON)[A-Z_]+)"\s*:', native))

    website = [*(ROOT / "frontend/src").rglob("*.ts"), ROOT / "frontend/next.config.ts",
               ROOT / "frontend/scripts/next.mjs"]  # fmt: skip
    names.update(re.findall(r"process\.env\.([A-Z_]+)", "\n".join(read(path) for path in website)))
    for name in ("Dockerfile", "frontend/Dockerfile"):
        dockerfile = read(ROOT / name).replace("\\\n", " ")
        for line in re.findall(r"^ENV (.+)$", dockerfile, flags=re.M):
            names.update(re.findall(rf"(?:^|\s)({SETTING})=", line))

    for filename in ("compose.yaml", "compose.observability.yaml"):
        compose = read(ROOT / filename)
        names.update(re.findall(rf"\$\{{({SETTING})(?=[:}}])", compose))
        for service in yaml.safe_load(compose)["services"].values():
            names.update(service.get("environment", {}))
    return names


def verify_settings(used: set[str], page: str) -> None:
    documented = re.findall(rf"^\| `({SETTING}|SystemRoot)` \|", page, flags=re.M)
    assert len(documented) == len(set(documented)), "duplicate environment rows"
    missing, orphaned = used - set(documented), set(documented) - used
    assert not (missing or orphaned), f"undocumented: {sorted(missing)}, unused: {sorted(orphaned)}"


def test_environment_reference_covers_exactly_the_settings_in_use():
    verify_settings(environment_in_product(), read(ROOT / "docs/configuration.md"))


@pytest.mark.parametrize("where", ["code", "docs"])
def test_reference_reports_both_kinds_of_drift(where):
    names = environment_in_product()
    page = read(ROOT / "docs/configuration.md")
    if where == "code":
        names.add("TAINTTRACE_TEST_ONLY_SETTING")
        wanted = r"undocumented: \['TAINTTRACE_TEST_ONLY_SETTING'\]"
    else:
        page += "\n| `TAINTTRACE_TEST_ONLY_SETTING` | fixture | fixture |\n"
        wanted = r"unused: \['TAINTTRACE_TEST_ONLY_SETTING'\]"
    with pytest.raises(AssertionError, match=wanted):
        verify_settings(names, page)
