#!/usr/bin/env python3
"""Generate command-reference tables and whitelist from command_registry.py."""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

from command_registry import (
    get_commands,
    render_markdown_command_card,
    render_markdown_command_index,
)
from launcher_contract import (
    render_posix_entry_launcher_contract,
    render_posix_launcher_contract,
)


ROOT = Path(__file__).resolve().parent.parent
REFERENCE_PATH = ROOT / "references" / "command-reference.md"
COMMAND_DIR = ROOT / "references" / "commands"

SECTIONS = (
    (
        "<!-- BEGIN GENERATED POSIX LAUNCHER CONTRACT -->",
        "<!-- END GENERATED POSIX LAUNCHER CONTRACT -->",
        render_posix_launcher_contract,
    ),
)


def render_reference(text: str) -> str:
    for begin, end, renderer in SECTIONS:
        if text.count(begin) != 1 or text.count(end) != 1:
            raise ValueError(
                f"command reference must contain exactly one marker pair: "
                f"{begin} / {end}"
            )
        prefix, tail = text.split(begin, 1)
        _, suffix = tail.split(end, 1)
        generated = renderer().rstrip()
        text = f"{prefix}{begin}\n{generated}\n{end}{suffix}"
    return text


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def expected_command_files() -> dict[Path, str]:
    expected = {COMMAND_DIR / "README.md": render_markdown_command_index()}
    for kind in ("smc", "registry"):
        for spec in get_commands(kind):
            card = render_markdown_command_card(kind, spec)
            if kind == "smc" and spec.name == "prepare_migration_entry":
                card = render_initial_entry_card(card)
            expected[COMMAND_DIR / f"{spec.name}.md"] = card
    return expected


def render_initial_entry_card(command_card: str) -> str:
    """Combine the one atomic entry card with its minimal launcher core."""
    return (
        command_card.rstrip()
        + "\n\n## Initial launcher core\n\n"
        + render_posix_entry_launcher_contract().rstrip()
        + "\n\n"
        + "- POSIX: execute `<posix_smc_launcher> prepare_migration_entry "
        + "--args-file <trusted_workspace>/prepare_migration_entry_request-1.json`.\n"
        + "- Windows: directly execute the absolute installed `smc.cmd` with the same "
        + "`--args-file`; never add `cmd /c`, PowerShell, a directory change, chaining, "
        + "or redirection.\n"
        + "- Exit `0` means complete JSON delivery, not business success; inspect top-level "
        + "`ok`, `error_code`, `message`, and `fatal`.\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify the command reference from the registry"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true", help="update generated sections")
    action.add_argument("--check", action="store_true", help="fail when sections are stale")
    args = parser.parse_args()

    current = REFERENCE_PATH.read_text(encoding="utf-8")
    rendered = render_reference(current)
    expected = expected_command_files()
    if args.check:
        stale = []
        if rendered != current:
            stale.append(str(REFERENCE_PATH.relative_to(ROOT)))
        for path, content in expected.items():
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(str(path.relative_to(ROOT)))
        if COMMAND_DIR.exists():
            extras = sorted(
                path
                for path in COMMAND_DIR.glob("*.md")
                if path not in expected
                and "GENERATED FROM scripts/command_registry.py"
                in path.read_text(encoding="utf-8")
            )
            stale.extend(str(path.relative_to(ROOT)) for path in extras)
        if stale:
            print("generated command references are stale: " + ", ".join(stale))
            print("run python3 scripts/generate_command_reference.py --write")
            return 1
        print("command core and cards are up to date")
        return 0

    write_atomic(REFERENCE_PATH, rendered)
    for path, content in expected.items():
        write_atomic(path, content)
    for path in sorted(COMMAND_DIR.glob("*.md")):
        if (
            path not in expected
            and "GENERATED FROM scripts/command_registry.py"
            in path.read_text(encoding="utf-8")
        ):
            path.unlink()
    print(
        f"updated {REFERENCE_PATH.relative_to(ROOT)} and "
        f"{len(expected) - 1} command cards"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
