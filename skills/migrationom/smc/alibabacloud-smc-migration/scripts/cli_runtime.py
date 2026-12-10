"""UTF-8 JSON transport shared by the SMC and Registry CLI entry points."""

import json
import sys
from typing import Any


def configure_cli_streams() -> None:
    """Configure streams in-process, including isolated Windows Python."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def print_cli_result(result: Any, *, pretty: bool = False) -> None:
    """Emit one JSON document, retaining each entry point's existing format."""
    options = {"ensure_ascii": False}
    if pretty:
        options.update(indent=2, default=str)
    print(json.dumps(result, **options))
