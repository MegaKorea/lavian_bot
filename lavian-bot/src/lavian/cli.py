"""Command line entry point: ``lavian api | bot | worker [arguments]``.

Each process module owns a ``run(argv: list[str]) -> int`` and parses its own arguments, so
this file does not change when a process is added to its package.
"""

import importlib
import sys
from typing import Final

import structlog

from lavian.core.config import LogSettings
from lavian.core.logging import configure_logging

ENTRYPOINTS: Final[dict[str, str]] = {
    "api": "lavian.api.main:run",
    "bot": "lavian.bot.runtime:run",
    "worker": "lavian.worker.celery_app:run",
}

EXIT_USAGE: Final = 2
EXIT_NOT_IMPLEMENTED: Final = 2

log = structlog.get_logger()


def main(argv: list[str] | None = None) -> int:
    """Run the process named by the first argument and return its exit code."""
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ENTRYPOINTS:
        sys.stderr.write(f"usage: lavian {{{','.join(ENTRYPOINTS)}}} [arguments]\n")
        return EXIT_USAGE

    configure_logging(LogSettings().log_level)
    module_name, _, function_name = ENTRYPOINTS[args[0]].partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        # Only the process module itself may be absent; a missing dependency is an error.
        if exc.name != module_name:
            raise
        log.error("cli.not_implemented", reason=module_name)
        return EXIT_NOT_IMPLEMENTED
    exit_code: int = getattr(module, function_name)(args[1:])
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
