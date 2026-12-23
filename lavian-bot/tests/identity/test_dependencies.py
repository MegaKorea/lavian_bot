"""A role never comes from what the bot remembers (AC-27): `identity` cannot reach `memory`."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import lavian.identity

MODULES = sorted(Path(lavian.identity.__file__).parent.glob("*.py"))


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.stem)
def test_ac27_identity_imports_nothing_from_memory(path):
    """Finds imports inside functions too, which the test below does not run."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "this test does not resolve relative imports"
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    assert not [name for name in names if f"{name}.".startswith("lavian.memory.")]


def test_ac27_identity_loads_no_memory_module():
    imports = ", ".join(f"lavian.identity.{path.stem}" for path in MODULES)
    code = f"import sys; import {imports}; print(*sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code.replace(".__init__", "")],
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = result.stdout.split()
    assert "lavian.identity.service" in loaded
    assert not [name for name in loaded if f"{name}.".startswith("lavian.memory.")]
