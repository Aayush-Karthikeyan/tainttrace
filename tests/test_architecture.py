"""The border between the application and the closed evaluation with its first agent loop."""

import ast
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
