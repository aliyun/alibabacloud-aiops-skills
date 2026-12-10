#!/usr/bin/env python3
"""Dependency bootstrap for alibabacloud-smc-migration.

This module intentionally uses Python standard library only. It can therefore
repair a missing Skill virtual environment before smc_ops.py imports requests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any


BOOTSTRAP_VERSION = 1
MIN_PYTHON = (3, 9)
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
REQUIREMENTS_FILE = SCRIPT_DIR / "requirements.txt"
VENV_DIR = SKILL_DIR / ".venv"
MARKER_NAME = ".smc-skill-bootstrap.json"
LOCK_FILE = SKILL_DIR / ".bootstrap.lock"
LOCK_TIMEOUT_SECONDS = 900
TARGETS = {
    "smc": SCRIPT_DIR / "smc_ops.py",
    "registry": SCRIPT_DIR / "registry_ops.py",
}
IMPORT_NAME_OVERRIDES = {
    "pyyaml": "yaml",
}


class BootstrapError(RuntimeError):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.details = details


def _log(message: str) -> None:
    print(f"[smc-skill-bootstrap] {message}", file=sys.stderr)


def _python_in_venv(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _requirements_hash() -> str:
    if not REQUIREMENTS_FILE.is_file():
        raise BootstrapError(
            "requirements_missing",
            f"Dependency declaration not found: {REQUIREMENTS_FILE}",
        )
    return hashlib.sha256(REQUIREMENTS_FILE.read_bytes()).hexdigest()


def _load_requirements() -> list[dict[str, str]]:
    requirements: list[dict[str, str]] = []
    for line_number, raw_line in enumerate(
        REQUIREMENTS_FILE.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^;\s]+)", line)
        if not match:
            raise BootstrapError(
                "requirements_unsupported",
                "Only exact name==version requirements are supported.",
                line=line_number,
            )
        distribution = match.group(1)
        normalized = distribution.lower().replace("_", "-")
        requirements.append(
            {
                "distribution": distribution,
                "import_name": IMPORT_NAME_OVERRIDES.get(
                    normalized,
                    normalized.replace("-", "_"),
                ),
                "version": match.group(2),
            }
        )
    return requirements


_RUNTIME_PROBE = r"""
import importlib
import importlib.metadata
import json
import platform
import sys

requirements = json.loads(sys.argv[1])
errors = []
for requirement in requirements:
    try:
        importlib.import_module(requirement["import_name"])
    except Exception as exc:
        errors.append({
            "distribution": requirement["distribution"],
            "kind": "import",
            "message": f"{type(exc).__name__}: {exc}",
        })
        continue
    try:
        actual = importlib.metadata.version(requirement["distribution"])
    except importlib.metadata.PackageNotFoundError:
        errors.append({
            "distribution": requirement["distribution"],
            "kind": "metadata",
            "message": "distribution metadata not found",
        })
        continue
    if actual != requirement["version"]:
        errors.append({
            "distribution": requirement["distribution"],
            "kind": "version",
            "expected": requirement["version"],
            "actual": actual,
        })

print(json.dumps({
    "ok": not errors,
    "errors": errors,
    "signature": {
        "cache_tag": sys.implementation.cache_tag,
        "machine": platform.machine(),
        "platform": sys.platform,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
    },
}))
"""


def _probe_runtime(
    python_executable: Path,
    requirements: list[dict[str, str]],
) -> dict[str, Any]:
    if not python_executable.is_file():
        return {
            "ok": False,
            "errors": [{"kind": "python_missing", "message": str(python_executable)}],
            "signature": None,
        }
    try:
        result = subprocess.run(
            [
                str(python_executable),
                "-c",
                _RUNTIME_PROBE,
                json.dumps(requirements, separators=(",", ":")),
            ],
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "ok": False,
            "errors": [{"kind": "probe_failed", "message": str(exc)}],
            "signature": None,
        }
    if result.returncode != 0:
        return {
            "ok": False,
            "errors": [
                {
                    "kind": "probe_failed",
                    "message": (result.stderr or result.stdout).strip()[:500],
                }
            ],
            "signature": None,
        }
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "errors": [{"kind": "probe_invalid_json", "message": result.stdout[:500]}],
            "signature": None,
        }


def _validate_seed_python(python_executable: Path) -> None:
    result = subprocess.run(
        [
            str(python_executable),
            "-c",
            (
                "import sys;"
                f"raise SystemExit(0 if sys.version_info >= {MIN_PYTHON!r} else 1)"
            ),
        ],
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
    )
    if result.returncode != 0:
        raise BootstrapError(
            "python_version_unsupported",
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required.",
            python=str(python_executable),
        )


def _read_marker(venv_dir: Path) -> dict[str, Any] | None:
    marker_path = venv_dir / MARKER_NAME
    try:
        data = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_marker(
    venv_dir: Path,
    requirements_sha256: str,
    signature: dict[str, Any],
) -> None:
    marker = {
        "bootstrap_version": BOOTSTRAP_VERSION,
        "requirements_sha256": requirements_sha256,
        "runtime_signature": signature,
    }
    marker_path = venv_dir / MARKER_NAME
    marker_path.write_text(
        json.dumps(marker, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _managed_runtime_if_healthy(
    requirements: list[dict[str, str]],
    requirements_sha256: str,
) -> Path | None:
    python_executable = _python_in_venv(VENV_DIR)
    marker = _read_marker(VENV_DIR)
    if not marker:
        return None
    probe = _probe_runtime(python_executable, requirements)
    if not probe.get("ok"):
        return None
    expected = {
        "bootstrap_version": BOOTSTRAP_VERSION,
        "requirements_sha256": requirements_sha256,
        "runtime_signature": probe.get("signature"),
    }
    return python_executable if marker == expected else None


class _InstallationLock:
    def __init__(self, path: Path, timeout: int):
        self.path = path
        self.timeout = timeout
        self.handle: Any = None

    def __enter__(self) -> "_InstallationLock":
        self.handle = self.path.open("a+b")
        if self.handle.tell() == 0:
            self.handle.write(b"\0")
            self.handle.flush()
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self._try_lock()
                return self
            except (BlockingIOError, OSError):
                if time.monotonic() >= deadline:
                    self.handle.close()
                    raise BootstrapError(
                        "bootstrap_lock_timeout",
                        "Timed out waiting for another dependency installation.",
                    )
                time.sleep(0.1)

    def _try_lock(self) -> None:
        if os.name == "nt":
            import msvcrt

            self.handle.seek(0)
            msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        if not self.handle:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()


def _path_is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _install_managed_runtime(
    seed_python: Path,
    requirements: list[dict[str, str]],
    requirements_sha256: str,
) -> Path:
    if _path_is_within(seed_python, VENV_DIR):
        raise BootstrapError(
            "bootstrap_seed_is_stale_venv",
            "The only available Python belongs to an outdated Skill virtual environment.",
            recovery="Install Python 3.9+ and retry.",
        )

    temporary = SKILL_DIR / f".venv.next.{os.getpid()}.{uuid.uuid4().hex}"
    backup = SKILL_DIR / ".venv.previous"
    temporary_python = _python_in_venv(temporary)
    try:
        _log(f"Creating isolated runtime at {temporary}")
        create = subprocess.run(
            [str(seed_python), "-m", "venv", str(temporary)],
            capture_output=True,
            check=False,
            text=True,
            timeout=180,
        )
        if create.returncode != 0 or not temporary_python.is_file():
            raise BootstrapError(
                "venv_creation_failed",
                "Unable to create the Skill virtual environment.",
                details=(create.stderr or create.stdout).strip()[-1000:],
                recovery="Install the Python venv module, then retry.",
            )

        install = subprocess.run(
            [
                str(temporary_python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--quiet",
                "-r",
                str(REQUIREMENTS_FILE),
            ],
            capture_output=True,
            check=False,
            text=True,
            timeout=600,
        )
        if install.returncode != 0:
            raise BootstrapError(
                "dependency_install_failed",
                "Unable to install the Skill Python dependencies.",
                details=(install.stderr or install.stdout).strip()[-1500:],
                recovery="Check Python package network access and retry.",
            )

        probe = _probe_runtime(temporary_python, requirements)
        if not probe.get("ok"):
            raise BootstrapError(
                "dependency_verification_failed",
                "Installed dependencies failed import or version verification.",
                errors=probe.get("errors", []),
            )
        _write_marker(temporary, requirements_sha256, probe["signature"])

        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        had_existing = VENV_DIR.exists()
        if had_existing:
            os.replace(VENV_DIR, backup)
        try:
            os.replace(temporary, VENV_DIR)
        except Exception:
            if had_existing and backup.exists() and not VENV_DIR.exists():
                os.replace(backup, VENV_DIR)
            raise

        final_python = _python_in_venv(VENV_DIR)
        final_probe = _probe_runtime(final_python, requirements)
        if not final_probe.get("ok"):
            if VENV_DIR.exists():
                shutil.rmtree(VENV_DIR)
            if backup.exists():
                os.replace(backup, VENV_DIR)
            raise BootstrapError(
                "dependency_activation_failed",
                "The new Skill virtual environment failed after activation.",
                errors=final_probe.get("errors", []),
            )
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        _log("Dependency bootstrap completed")
        return final_python
    finally:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)


def ensure_runtime(
    seed_python: Path,
    *,
    allow_current_runtime: bool,
) -> tuple[Path, str]:
    _validate_seed_python(seed_python)
    requirements = _load_requirements()
    requirements_sha256 = _requirements_hash()

    managed = _managed_runtime_if_healthy(requirements, requirements_sha256)
    if managed:
        return managed, "skill_venv"

    if allow_current_runtime:
        current_probe = _probe_runtime(seed_python, requirements)
        if current_probe.get("ok"):
            return seed_python, "bundled_runtime"

    with _InstallationLock(LOCK_FILE, LOCK_TIMEOUT_SECONDS):
        managed = _managed_runtime_if_healthy(requirements, requirements_sha256)
        if managed:
            return managed, "skill_venv"
        return (
            _install_managed_runtime(
                seed_python,
                requirements,
                requirements_sha256,
            ),
            "skill_venv",
        )


def _result_payload(runtime: Path, source: str) -> dict[str, Any]:
    return {
        "status": "success",
        "bootstrap_version": BOOTSTRAP_VERSION,
        "requirements_sha256": _requirements_hash(),
        "runtime": str(runtime),
        "runtime_source": source,
        "venv": str(VENV_DIR),
    }


def _error_payload(exc: BootstrapError) -> dict[str, Any]:
    recovery = exc.details.pop(
        "recovery",
        "Run scripts/setup.sh (Windows: scripts\\setup.cmd) and retry.",
    )
    return {
        "status": "dependency_bootstrap_failed",
        "error_code": exc.code,
        "message": str(exc),
        "details": exc.details,
        "recovery": recovery,
    }


def _run_target(runtime: Path, target: Path, target_args: list[str]) -> int:
    """Run the selected CLI while preserving its process exit status."""
    command = [str(runtime), str(target), *target_args]
    if os.name == "nt":
        # os.execv does not reliably preserve the child status on supported
        # Windows runtimes. With no redirection, subprocess.run inherits the
        # current stdin/stdout/stderr handles and waits for the real exit code.
        completed = subprocess.run(command, check=False)
        return completed.returncode

    os.execv(str(runtime), command)
    raise BootstrapError(
        "target_exec_returned",
        "The target process launcher returned unexpectedly.",
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SMC Skill dependency bootstrap")
    parser.add_argument(
        "--allow-current-runtime",
        action="store_true",
        help="Use the selected embedded runtime when it already satisfies requirements.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("ensure")

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("target", choices=sorted(TARGETS))
    run_parser.add_argument("target_args", nargs=argparse.REMAINDER)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Environment variables are ignored by isolated embedded Windows Python.
    # The child CLI configures its own streams after inheriting these handles.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    seed_python = Path(sys.executable).resolve()
    try:
        runtime, source = ensure_runtime(
            seed_python,
            allow_current_runtime=args.allow_current_runtime,
        )
        if args.command == "ensure":
            print(json.dumps(_result_payload(runtime, source), ensure_ascii=False))
            return 0

        target_args = list(args.target_args)
        if target_args[:1] == ["--"]:
            target_args = target_args[1:]
        target = TARGETS[args.target]
        return _run_target(runtime, target, target_args)
    except BootstrapError as exc:
        print(json.dumps(_error_payload(exc), ensure_ascii=False), file=sys.stderr)
        return 70
    except (OSError, subprocess.SubprocessError) as exc:
        wrapped = BootstrapError(
            "bootstrap_internal_error",
            "Dependency bootstrap failed unexpectedly.",
            details=str(exc),
        )
        print(json.dumps(_error_payload(wrapped), ensure_ascii=False), file=sys.stderr)
        return 70


if __name__ == "__main__":
    raise SystemExit(main())
