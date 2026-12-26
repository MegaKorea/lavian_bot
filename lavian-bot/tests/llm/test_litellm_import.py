"""Importing a gateway must not let LiteLLM read ``.env`` or go online.

Each case needs a fresh interpreter: LiteLLM reads its flags only while it is imported.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# Refuses to import LiteLLM unless it is offline, so a regression fails here instead of
# starting a real download. `python -c` makes LiteLLM look for .env in the working directory.
PROBE = """
import json, os, sys

class RequireOffline:
    def find_spec(self, name, path=None, target=None):
        if name == "litellm" and os.environ.get("LITELLM_OFFLINE_MODE") != "true":
            raise SystemExit("LiteLLM imported without offline mode")
        return None

sys.meta_path.insert(0, RequireOffline())
__import__(sys.argv[1])
assert "litellm" in sys.modules
names = ("DOTENV_PROBE", "LITELLM_MODE", "LITELLM_OFFLINE_MODE")
print(json.dumps({name: os.environ.get(name) for name in names}))
"""


def import_gateway(
    cwd: Path, module: str = "lavian.llm.litellm_gateway", **flags: str
) -> dict[str, str | None]:
    """Import the gateway next to a ``.env`` file and return the resulting environment."""
    (cwd / ".env").write_text("DOTENV_PROBE=leaked\n", "utf-8")
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("LITELLM_") and name != "DOTENV_PROBE"
    }
    result = subprocess.run(
        [sys.executable, "-c", PROBE, module],
        capture_output=True,
        encoding="utf-8",
        cwd=cwd,
        env=inherited | flags,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    environment: dict[str, str | None] = json.loads(result.stdout)
    return environment


@pytest.mark.parametrize("module", ["lavian.llm.litellm_gateway", "lavian.llm.embeddings"])
def test_env_file_is_not_loaded_into_environment(tmp_path: Path, module: str) -> None:
    assert import_gateway(tmp_path, module) == {
        "DOTENV_PROBE": None,
        "LITELLM_MODE": "PRODUCTION",
        "LITELLM_OFFLINE_MODE": "true",
    }


def test_operator_value_wins(tmp_path: Path) -> None:
    """Also shows that the probe above would notice a loaded ``.env``."""
    environment = import_gateway(tmp_path, LITELLM_MODE="DEV")

    assert environment["LITELLM_MODE"] == "DEV"
    assert environment["DOTENV_PROBE"] == "leaked"
