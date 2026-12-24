"""Shared child-process environment and cleanup for CLI and machine tools."""
import os
import signal
import subprocess


def clean_env(ai_mode=False):
    environment = dict(os.environ)
    for key in ("DEBUG", "STAROPS_DUMP_RAW", "ALIBABA_CLOUD_CLI_AI_MODE"):
        environment.pop(key, None)
    if ai_mode:
        environment["ALIBABA_CLOUD_CLI_AI_MODE"] = "1"
    return environment


def _killpg_quietly(process, sig):
    # A just-exited group can report EPERM instead of ESRCH during kernel teardown.
    # Only a still-running leader makes PermissionError a real cleanup failure.
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        return False
    except PermissionError:
        if process.poll() is not None:
            return False
        raise
    return True


def terminate_group(process):
    """Clean up the independent process group, including descendants after leader exit."""
    _killpg_quietly(process, signal.SIGTERM)
    try:
        process.wait(timeout=0.2)
    except subprocess.TimeoutExpired:
        pass
    _killpg_quietly(process, signal.SIGKILL)
    process.wait()
