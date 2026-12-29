"""Minimal child-process environment allowlist.

Only system variables required by the official CLI and explicitly skill-scoped
variables are passed to child processes. Full os.environ copies are forbidden.
Credential variables are forwarded only when explicitly requested by the
non-isolated default chain; isolation mode injects lease credentials separately.
"""
import os

SAFE_ENV_KEYS = (
    'PATH', 'HOME', 'USER', 'LOGNAME',
    'LANG', 'LC_ALL', 'LC_CTYPE',
    'TMPDIR', 'TMP', 'TEMP', 'TZ',
    'XDG_STATE_HOME', 'CODEX_THREAD_ID', 'QODER_SESSION_ID',
    'ALIBABA_CLOUD_REGION_ID', 'CDN_SKILL_ISOLATED_CREDENTIALS',
)
ALIBABA_CREDENTIAL_KEYS = (
    'ALIBABA_CLOUD_ACCESS_KEY_ID',
    'ALIBABA_CLOUD_ACCESS_KEY_SECRET',
    'ALIBABA_CLOUD_SECURITY_TOKEN',
)
EXTRA_ALLOWED_KEYS = SAFE_ENV_KEYS + ALIBABA_CREDENTIAL_KEYS + (
    'ALIBABA_CLOUD_IGNORE_PROFILE',
)


def minimal_env(extra=None, include_alibaba_credentials=False):
    """Build a minimal child environment from fixed allowlists only."""
    env = {key: os.environ[key] for key in SAFE_ENV_KEYS if key in os.environ}
    if include_alibaba_credentials:
        for key in ALIBABA_CREDENTIAL_KEYS:
            if key in os.environ:
                env[key] = os.environ[key]
    if isinstance(extra, dict):
        for key, value in extra.items():
            if key in EXTRA_ALLOWED_KEYS and isinstance(value, str):
                env[key] = value
    return env
