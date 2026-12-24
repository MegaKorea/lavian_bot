"""Command line entry point: ``lavian api | bot | worker [arguments]``.

Each process module owns a ``run(argv: list[str]) -> int`` and parses its own arguments, so
this file does not change when a process is added to its package.
"""

import importlib
import sys
from typing import Final

import structlog
from pydantic import ValidationError

from lavian.core.config import LogSettings, Settings
from lavian.core.logging import configure_logging

ENTRYPOINTS: Final[dict[str, str]] = {
    "api": "lavian.api.main:run",
    "bot": "lavian.bot.runtime:run",
    "worker": "lavian.worker.celery_app:run",
}

EXIT_FAILURE: Final = 1
EXIT_USAGE: Final = 2
EXIT_NOT_IMPLEMENTED: Final = 2

log = structlog.get_logger()


def main(argv: list[str] | None = None) -> int:
    """Run the process named by the first argument and return its exit code."""
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ENTRYPOINTS:
        sys.stderr.write(f"usage: lavian {{{','.join(ENTRYPOINTS)}}} [arguments]\n")
        return EXIT_USAGE

    try:
        configure_logging(LogSettings().log_level)
    except ValidationError as exc:
        sys.stderr.write(_describe_invalid_settings(args[0], exc))
        return EXIT_USAGE
    module_name, _, function_name = ENTRYPOINTS[args[0]].partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        # Only the process module itself may be absent; a missing dependency is an error.
        if exc.name != module_name:
            raise
        log.error("cli.not_implemented", reason=module_name)
        return EXIT_NOT_IMPLEMENTED
    run = getattr(module, function_name)
    try:
        exit_code: int = run(args[1:])
    except Exception as exc:
        if isinstance(exc, ValidationError) and exc.title == Settings.__name__:
            sys.stderr.write(_describe_invalid_settings(args[0], exc))
            return EXIT_USAGE
        # The interpreter would print the message, which can hold a secret or message content.
        log.error("cli.failed", exc_info=True)
        return EXIT_FAILURE
    return exit_code


def _describe_invalid_settings(command: str, error: ValidationError) -> str:
    """Name each wrong variable and what is wrong with it, but never its value."""
    lines = [f"lavian {command}: invalid configuration"]
    lines += [f"  {str(item['loc'][0]).upper()}: {item['msg']}" for item in error.errors()]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
