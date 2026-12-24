"""Pipe/JSON output and shared redaction; secrets never reach any stream."""
import json
import re
import sys
import urllib.parse

_SECRET_FIELD = (r"access[_-]?key[_-]?(?:id|secret)|security[_-]?token|"
                 r"sts[_-]?token|secret[_-]?access[_-]?key|secretkey|sign[_-]?key|password|authorization|bearer")
_SECRET_KEY = re.compile(
    r"(?:" + _SECRET_FIELD + r"|token|key[_-]?info|auth|credential|api[_-]?key|headers|secret)\s*\Z", re.I)
_SECRET_KEY_EXACT_IGNORE = {"nexttoken", "next_token"}
_SECRET_TEXT = re.compile(
    rf"""((?:{_SECRET_FIELD}|token)\s*["']?\s*[:=]\s*)"""
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z0-9/+=._-]+)""", re.I)
_STS = re.compile(r"\bSTS\.[A-Za-z0-9_-]{16,}\b")
_AK = re.compile(r"\bLTAI[A-Za-z0-9]{16,}\b")
_URL_SECRET_PARAM = re.compile(
    r"(?:access[_-]?token|security[_-]?token|(?:oss)?access[_-]?key[_-]?id|x-(?:oss|amz)-security-token|x-oss-signature|x-amz-signature|token|sig|sign(?:ature)?|api[_-]?key|key|secret|auth|password)=", re.I)
_URL_SECRET_PATH = re.compile(r"/(?:hook|hooks|services|robot|send|token)/[^/?#]+", re.I)
_URL_KEYS = {"url", "endpoint", "webhookurl", "webhook"}
_URL_TEXT = re.compile(r"""[A-Za-z][A-Za-z0-9+.-]*://[^\s<>"']+""")
REDACTED = "[REDACTED]"


def is_credential_url(value):
    """URLs carrying userinfo, token/signature/key parameters or hook tokens are credentials.

    Plain public URLs without authentication stay normal values.
    """
    if not isinstance(value, str) or "://" not in value:
        return False
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    if parts.username or parts.password:
        return True
    for name, _ in urllib.parse.parse_qsl(parts.query + "&" + parts.fragment, keep_blank_values=True):
        if _URL_SECRET_PARAM.fullmatch(name + "="):
            return True
    return bool(_URL_SECRET_PATH.search(urllib.parse.unquote(parts.path or "")))


def redact_text(text, secrets=()):
    text = str(text)
    for secret in secrets:
        if isinstance(secret, (int, float)) and not isinstance(secret, bool):
            secret = str(secret)
        if isinstance(secret, str) and secret:
            text = text.replace(secret, REDACTED)
    text = _AK.sub(REDACTED, _STS.sub("STS." + REDACTED, text))
    text = _URL_TEXT.sub(lambda match: REDACTED if is_credential_url(match.group(0))
                         else match.group(0), text)

    def mask(match):
        value = match.group(2)
        quote = value[0] if value[:1] in ("\"", "'") else ""
        return match.group(1) + quote + REDACTED + quote

    return _SECRET_TEXT.sub(mask, text)


def _is_secret_key(key):
    return (isinstance(key, str) and key.lower() not in _SECRET_KEY_EXACT_IGNORE
            and bool(_SECRET_KEY.search(key)))


def _is_secret_field(key, value):
    # The CLI response schema defines this exact field as a boolean control.
    if key == "enableShareToken" and type(value) is bool:
        return False
    return _is_secret_key(key)


def redact_value(value, secrets=(), sensitive_paths=()):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            shown_key = redact_text(key, secrets) if isinstance(key, str) else key
            if _is_secret_field(key, item):
                result[shown_key] = REDACTED
            elif isinstance(key, str) and key.lower() in _URL_KEYS and is_credential_url(item):
                result[shown_key] = REDACTED
            else:
                result[shown_key] = redact_value(item, secrets)
        return result
    if isinstance(value, list):
        return [redact_value(item, secrets) for item in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        registered = {str(secret) for secret in secrets
                      if isinstance(secret, (str, int, float)) and not isinstance(secret, bool)}
        return REDACTED if str(value) in registered else value
    return redact_text(value, secrets) if isinstance(value, str) else value


def _mask_subpath(node, keys):
    for key in keys[:-1]:
        if not isinstance(node, dict) or key not in node:
            return
        node = node[key]
    if isinstance(node, dict) and keys[-1] in node:
        if keys[-1].lower() in _URL_KEYS and not is_credential_url(node[keys[-1]]):
            return
        node[keys[-1]] = REDACTED


def mask_paths(value, paths, secrets=()):
    """Mask declared sensitive paths at any nesting depth, plus secret keys."""
    result = redact_value(value, secrets)
    split = [path.split(".") for path in paths]

    def walk(node):
        if isinstance(node, dict):
            for keys in split:
                if keys[0] in node:
                    _mask_subpath(node, keys)
            for item in node.values():
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(result)
    return result


def emit(result, json_mode=False, stream=None):
    stream = stream or sys.stdout
    text = json.dumps(result, ensure_ascii=False)
    if json_mode:
        print(text, file=stream, flush=True)
    else:
        print("RESULT_JSON: " + text, file=stream, flush=True)


def failure(command, kind, message, suggestion, request_id=None, status="failed", **extra):
    error = {"kind": kind, "message": redact_text(message), "suggestion": suggestion}
    if request_id:
        error["request_id"] = request_id
    result = {"status": status, "command": command, "error": error}
    result.update(extra)
    return result