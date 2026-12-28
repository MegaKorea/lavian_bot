"""The agent's prompt modules stay pure: no service, framework or Telegram code (TC-57)."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import lavian.agent

AGENT_DIR = Path(lavian.agent.__file__).parent
MODULES = ("prompts", "context", "guard", "citations", "answer_check", "tools.search_documents")
# Redis and SQLAlchemy are left out on purpose: the shared types the context is built from
# (`memory.short_term.Session`, `identity.types`, `memory.long_term.types`) load them.
BANNED = ("langgraph", "sqlalchemy", "telegram", "celery", "lavian.bot", "lavian.llm.gateway")
NOT_LOADED = ("langgraph", "telegram", "celery", "litellm", "lavian.bot", "lavian.llm.gateway")


def imported_names(module: str) -> set[str]:
    path = AGENT_DIR.joinpath(*module.split(".")).with_suffix(".py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def is_within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


@pytest.mark.parametrize("module", MODULES)
def test_agent_module_imports_nothing_banned(module):
    names = imported_names(module)
    assert names
    assert not [name for name in names for banned in BANNED if is_within(name, banned)]


def test_agent_modules_load_no_framework():
    code = (
        "import sys\n"
        f"import {', '.join(f'lavian.agent.{module}' for module in MODULES)}\n"
        f"print(','.join(name for name in {NOT_LOADED!r} if name in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""


@pytest.mark.parametrize("module", MODULES)
def test_each_module_loads_alone(module):
    """An import cycle only fails for the module that is loaded first."""
    subprocess.run([sys.executable, "-c", f"import lavian.agent.{module}"], check=True)


def test_search_tool_does_not_load_the_modules_that_use_it():
    code = (
        "import sys, lavian.agent.tools.search_documents\n"
        "users = ('lavian.agent.prompts', 'lavian.agent.citations')\n"
        "print([name for name in users if name in sys.modules])"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
