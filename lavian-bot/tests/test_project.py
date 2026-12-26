"""Static checks of the repository: packaging, secrets, README, Docker Compose."""

import importlib
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from lavian.core.config import Settings
from lavian.i18n.types import DEFAULT_LANG, LANG_LABELS, Lang

ROOT = Path(__file__).parent.parent
PACKAGES = [
    "core",
    "db",
    "identity",
    "memory",
    "knowledge",
    "llm",
    "agent",
    "bot",
    "api",
    "worker",
    "i18n",
]
SECRET_PATTERNS = [
    re.compile(r"\b\d{8,}:[A-Za-z0-9_-]{30,}"),  # Telegram bot token
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
]


def _read(name: str) -> str:
    return (ROOT / name).read_text("utf-8")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, encoding="utf-8", check=True
    ).stdout


def test_pyproject() -> None:
    config = tomllib.loads(_read("pyproject.toml"))
    project = config["project"]
    assert project["requires-python"] == ">=3.12,<3.13"
    assert project["scripts"] == {"lavian": "lavian.cli:main"}
    assert config["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/lavian"]
    assert config["tool"]["mypy"]["strict"] is True
    assert config["tool"]["mypy"]["files"] == ["src"]

    def names(requirements: list[str]) -> set[str]:
        return {re.split(r"[<>=]", requirement)[0] for requirement in requirements}

    # The new dependencies listed in DESIGN-001 and DESIGN-002.
    assert names(project["dependencies"]) >= {
        "python-telegram-bot[rate-limiter]",
        "fastapi",
        "uvicorn[standard]",
        "sqlalchemy[asyncio]",
        "asyncpg",
        "alembic",
        "pgvector",
        "redis",
        "celery[redis]",
        "litellm",
        "langgraph",
        "pydantic-settings",
        "structlog",
        "tzdata",
        "pypdf",
        "python-docx",
        "openpyxl",
        "defusedxml",
    }
    assert names(config["dependency-groups"]["dev"]) >= {
        "pytest",
        "pytest-asyncio",
        "fakeredis[lua]",
        "respx",
        "ruff",
        "mypy",
        "types-openpyxl",
    }


def test_document_libraries_are_installed() -> None:
    # A missing package must fail here, not in the middle of reading a file (DESIGN-002).
    for name in ("pypdf", "docx", "openpyxl", "defusedxml"):
        importlib.import_module(name)
    # Without defusedxml, openpyxl silently parses XML that can exhaust the memory.
    assert importlib.import_module("openpyxl.xml").DEFUSEDXML is True


def test_packages_import_without_side_effects(tmp_path: Path) -> None:
    """Importing needs no settings, logs nothing and leaves logging unconfigured."""
    code = (
        "import importlib, logging, structlog\n"
        f"for name in {PACKAGES}: importlib.import_module('lavian.' + name)\n"
        "import lavian.cli, lavian.core.clock, lavian.i18n.types\n"
        "assert not logging.getLogger().handlers and not structlog.is_configured()\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        encoding="utf-8",
        cwd=tmp_path,
        timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_no_secrets_in_repository() -> None:
    files = _git("ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    assert ".env.example" in files
    assert ".env" not in files
    found = [
        name
        for name in files
        if (ROOT / name).is_file()
        and any(p.search((ROOT / name).read_text("utf-8", "replace")) for p in SECRET_PATTERNS)
    ]
    assert found == []


def test_env_files_ignored() -> None:
    assert _git("check-ignore", ".env", ".venv").split() == [".env", ".venv"]


def test_env_example_matches_settings() -> None:
    lines = [line for line in _read(".env.example").splitlines() if line and line[0] != "#"]
    values = dict(line.split("=", 1) for line in lines)
    compose_only = set(re.findall(r"\$\{(\w+)", _read("docker-compose.yml")))
    assert set(values) == {name.upper() for name in Settings.model_fields} | compose_only
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET", "LLM_API_KEY"):
        assert values[name] == "changeme"


@pytest.mark.usefixtures("fake_env")
def test_env_example_is_loadable_and_shows_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    settings = Settings(_env_file=ROOT / ".env.example")
    for name, field in Settings.model_fields.items():
        if not field.is_required() and name not in {"telegram_webhook_secret", "llm_api_key"}:
            assert getattr(settings, name) == field.get_default(call_default_factory=True), name


# None: filled in by this task. Later tasks replace the placeholder in their own section.
README_SECTIONS = {
    "Cài đặt": None,
    "Hạ tầng dev": None,
    "Chạy test": None,
    "Chạy bot ở chế độ polling": "16",
    "Chạy API webhook": "14",
    "Chạy worker": "19",
    "Chạy kiểm thử nghiệm thu": "15",
    "Chạy LLM eval": "17",
    "Chạy LLM eval đa ngôn ngữ": "23",
}


def test_readme_sections() -> None:
    parts = re.split(r"^## (.+)$", _read("README.md"), flags=re.MULTILINE)[1:]
    bodies = dict(zip(parts[::2], (body.strip() for body in parts[1::2]), strict=True))
    assert list(bodies) == list(README_SECTIONS)
    for section, task in README_SECTIONS.items():
        assert bodies[section], section
        if "_Chưa có" in bodies[section]:
            assert task is not None, section
            assert bodies[section] == f"_Chưa có — TASK-001-{task}._"


def test_docker_compose() -> None:
    compose = yaml.safe_load(_read("docker-compose.yml"))
    postgres, redis = compose["services"]["postgres"], compose["services"]["redis"]

    assert postgres["image"] == "pgvector/pgvector:pg16"
    assert postgres["healthcheck"]["test"]
    assert postgres["environment"]["POSTGRES_DB"] == "lavian"
    assert postgres["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD")
    data, init = postgres["volumes"]
    assert data.split(":")[0] in compose["volumes"]
    source, target, _mode = init.split(":")
    assert target == "/docker-entrypoint-initdb.d"
    scripts = "".join(path.read_text("utf-8") for path in (ROOT / source).glob("*.sql"))
    assert "CREATE DATABASE lavian_test;" in scripts

    assert redis["image"] == "redis:7"
    assert redis["command"] == 'redis-server --save "" --appendonly no'
    assert redis["healthcheck"]["test"]
    assert "volumes" not in redis


def test_lang_types() -> None:
    assert [lang.value for lang in Lang] == ["vi", "en", "id"]
    assert DEFAULT_LANG is Lang.VI
    assert LANG_LABELS == {
        Lang.VI: "Tiếng Việt",
        Lang.EN: "English",
        Lang.ID: "Bahasa Indonesia",
    }
    with pytest.raises(ValueError, match="fr"):
        Lang("fr")
