"""The border between the application and the closed evaluation with its first agent loop."""

import ast
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/tainttrace"
MODULES = {
    path.relative_to(SOURCE).with_suffix("").as_posix().replace("/", "."): path
    for path in SOURCE.rglob("*.py")
    if "migrations" not in path.parts and path.name != "__init__.py"
}
# The images leave these files out, so the application must work without them.
EVALUATION = {
    Path(line).stem
    for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    if line.startswith("src/")
}


def imports(path):
    """Every imported module of the project, also inside functions."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, path
            found.update({node.module, *(f"{node.module}.{alias.name}" for alias in node.names)})
    return {name.removeprefix("tainttrace.") for name in found} & MODULES.keys()


def test_the_first_loop_and_the_evaluation_are_left_out_of_the_images():
    assert {"legacy_agent", "baseline", "benchmark", "experiment", "phase3"} <= EVALUATION
    assert EVALUATION <= MODULES.keys()


@pytest.mark.parametrize("name", sorted(MODULES.keys() - EVALUATION))
def test_the_application_never_imports_the_evaluation(name):
    assert not imports(MODULES[name]) & EVALUATION


def test_every_other_module_belongs_to_the_application():
    """A module that no start command reaches would be a second, forgotten legacy part."""
    reached, waiting = set(), {"__main__", "app.health"}  # Compose starts the health checks.
    while waiting:
        name = waiting.pop()
        reached.add(name)
        waiting |= imports(MODULES[name]) - reached
    assert reached == MODULES.keys() - EVALUATION


# The verdict guard stays as it was evaluated. These are the names it takes and the names it lends.
PRIVATE = {
    ("verdict", "_lines"),
    ("verdict", "_JAVA"),
    ("verdict", "_read_unit"),
    ("investigation", "_lines"),
    ("app.store", "_finding_hash"),
    ("experiment", "_RULE"),
    ("experiment", "_literal_query"),
    ("phase3", "_finding_hash"),
    ("phase3_score", "_literal_query"),
}


def test_modules_share_only_public_names():
    found = {
        (name, private)
        for name, path in MODULES.items()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("tainttrace")
        for alias in node.names
        for private in {alias.name, alias.asname or alias.name}
        if private.startswith("_")
    }
    assert found == PRIVATE


def test_types_are_checked_everywhere_except_in_the_closed_evaluation():
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mypy"]
    (pattern,) = settings["exclude"]
    left_out = {name for name, path in MODULES.items() if re.search(pattern, path.as_posix())}
    # The first agent loop is checked, so that no error disappears by moving code into it.
    assert left_out == EVALUATION - {"legacy_agent"}
    assert "overrides" not in settings
