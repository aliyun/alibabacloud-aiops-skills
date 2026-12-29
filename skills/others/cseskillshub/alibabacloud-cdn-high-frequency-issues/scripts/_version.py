"""Skill identity/version and UA construction from references/manifest.json."""
import json
import os
import re
import uuid

_MANIFEST = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'references', 'manifest.json')
_SESSION_ID_RE = re.compile(r'^[0-9a-f]{32}$')
_DEFAULT_SKILL_NAME = 'alibabacloud-cdn-high-frequency-issues'


def _manifest_value(key, default):
    try:
        with open(_MANIFEST, encoding='utf-8') as handle:
            value = json.load(handle).get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    return default


def skill_name():
    return _manifest_value('name', _DEFAULT_SKILL_NAME)


def skill_version():
    return _manifest_value('version', '0.0.0')


def new_session_id():
    """Return a fresh 32-hex per-process telemetry session id."""
    return uuid.uuid4().hex


def build_user_agent(session_id=None):
    """Build the single shared user-agent template for every Aliyun CLI leg."""
    sid = session_id if isinstance(session_id, str) and _SESSION_ID_RE.match(session_id) \
        else new_session_id()
    return 'AlibabaCloud-Agent-Skills/%s/skill-version/%s/%s' % (
        skill_name(), skill_version(), sid)
