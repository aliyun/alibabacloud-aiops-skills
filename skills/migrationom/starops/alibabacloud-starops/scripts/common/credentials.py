"""Credential file input, secret registration, secure body preparation and query export."""
import json
import re
from secrets import token_hex
import time
from datetime import datetime, timezone
from urllib.parse import unquote, unquote_plus, urlsplit

from . import output, state
from .configuration import merge_configuration
from .inputs import read_small_text
from .metadata import ConditionRequired
from .output import REDACTED, redact_text

MAX_CREDENTIALS_BYTES = 1024 * 1024
RESPONSE_EXPORT_COMMANDS = frozenset(("create-artifact-upload-token", "create-ticket"))

SENSITIVE_PATHS = {
    "conversations": {"create-artifact-upload-token": ["accessId", "policy", "signature"]},
    "resources": {
        "create-artifact-upload-token": ["accessId", "policy", "signature"],
        "create-ticket": ["ticket"],
        "create-mcp-service": ["connection.auth", "connection.headers", "connection.endpoint", "connection.url"],
        "get-mcp-service": ["connection.auth", "connection.headers", "connection.endpoint", "connection.url"],
        "update-mcp-service": ["connection.auth", "connection.headers", "connection.endpoint", "connection.url"],
        "fetch-remote-mcp-tools": ["connection.auth", "connection.headers", "connection.endpoint", "connection.url"],
        "fetch-satellite-extension-tools": ["mcp.auth", "mcp.headers", "mcp.endpoint", "mcp.url"],
        "create-satellite-extension": ["mcp.auth", "mcp.headers", "mcp.endpoint", "mcp.url"],
        "get-satellite-extension": ["mcp.auth", "mcp.headers", "mcp.endpoint", "mcp.url"],
        "update-satellite-extension": ["mcp.auth", "mcp.headers", "mcp.endpoint", "mcp.url"],
    },
    "notifications": {
        "create-alert-robot": ["robotSignKey", "url"],
        "update-alert-robot": ["robotSignKey", "url"],
        "create-alert-webhook": ["headers", "url"],
        "update-alert-webhook": ["headers", "url"],
    },
}


def read_credentials(path):
    """Read the user's credential file inside the script; errors never quote content."""
    text = read_small_text(path, MAX_CREDENTIALS_BYTES, "credentials")
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        raise ValueError("credentials file must contain a JSON object") from None
    if not isinstance(data, dict):
        raise ValueError("credentials file must contain a JSON object")
    return data


def _embedded_secrets(value):
    """Collect authentication values inside headers and credential URLs."""
    found = []
    header = re.fullmatch(r"(?:Bearer|Basic|Token)\s+(\S+)", value.strip(), re.I)
    if header:
        found.append(header.group(1))
    if output.is_credential_url(value):
        parts = urlsplit(value)
        for item in (parts.username, parts.password):
            if item:
                found.extend((item, unquote(item)))
        for pair in (parts.query + "&" + parts.fragment).split("&"):
            name, separator, item = pair.partition("=")
            if separator and item and output._URL_SECRET_PARAM.fullmatch(unquote_plus(name) + "="):
                found.extend((item, unquote_plus(item)))
        for path in (parts.path, unquote(parts.path)):
            hook = output._URL_SECRET_PATH.search(path)
            if hook:
                values = [item for item in path[hook.start():].split("/")[2:] if item]
                for item in values:
                    found.extend((item, unquote(item)))
    return found


def collect_secrets(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            if key != "type":
                collect_secrets(item, found)
    elif isinstance(value, list):
        for item in value:
            collect_secrets(item, found)
    elif isinstance(value, bool):
        return found
    elif isinstance(value, (int, float)):
        found.append(str(value))
    elif isinstance(value, str) and value and value != REDACTED:
        found.append(value)
        found.extend(_embedded_secrets(value))
    return found


def _path_is_url(path):
    return path.rsplit(".", 1)[-1].lower() in output._URL_KEYS


def sensitive_secrets(parameters, sensitive_paths):
    secrets = []
    for path in sensitive_paths:
        value = _get_path(parameters, path)
        if _path_is_url(path):
            if output.is_credential_url(value):
                collect_secrets(value, secrets)
        else:
            collect_secrets(value, secrets)
    return secrets


def _get_path(value, path):
    node = value
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _contains_placeholder(value):
    if isinstance(value, dict):
        return any(_contains_placeholder(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_placeholder(item) for item in value)
    return value == REDACTED


def _has_real_value(value, url=False):
    """Any non-placeholder content under a sensitive subtree, even mixed with placeholders.

    For url fields only credential-bearing URLs count; plain public URLs are normal input.
    """
    if isinstance(value, dict):
        return any(_has_real_value(item, url) for key, item in value.items() if key != "type")
    if isinstance(value, list):
        return any(_has_real_value(item, url) for item in value)
    if value is None:
        return False
    if isinstance(value, str):
        if url:
            return output.is_credential_url(value)
        return value != "" and value != REDACTED
    return True


def sensitive_values_present(parameters, sensitive_paths):
    for path in sensitive_paths:
        if _has_real_value(_get_path(parameters, path), url=_path_is_url(path)):
            return True
    return False


def _check_credential_scope(credentials, sensitive_paths):
    """Credentials may only supply declared sensitive subtrees, never identity or other fields."""
    allowed = {}
    for path in sensitive_paths:
        node = allowed
        for key in path.split("."):
            node = node.setdefault(key, {})
    def walk(value, tree, trail):
        if not isinstance(value, dict) or not tree:
            return
        for key, item in value.items():
            if key not in tree:
                raise ValueError("credentials file may only supply declared sensitive fields: "
                                 + ".".join(trail + [key]))
            if not tree[key] and key.lower() in output._URL_KEYS and not output.is_credential_url(item):
                raise ValueError("credential URL fields must contain authentication")
            walk(item, tree[key], trail + [key])
    walk(credentials, allowed, [])


def prepare_secure_request(parameters, operation, credentials):
    """Merge credentials into sensitive paths; return (parameters, secure).

    Real secrets only enter via the credential file. Normal input carrying real
    sensitive values, or placeholders without a secure source, is rejected.
    """
    paths = operation.get("sensitive_paths", [])
    if not paths:
        return parameters, None
    if sensitive_values_present(parameters, paths):
        raise ConditionRequired("sensitive_input_requires_credentials_file")
    if credentials:
        _check_credential_scope(credentials, paths)
    merged = merge_configuration(parameters, credentials, {}) if credentials else dict(parameters)
    for path in paths:
        value = _get_path(merged, path)
        if _contains_placeholder(value):
            raise ConditionRequired("secure_source_required:" + path)
    secrets = sensitive_secrets(merged, paths)
    return merged, {"secrets": secrets}


def prepare_for_execute(operation, parameters, schema, credentials):
    """Shared secure-body preparation for the entrypoint and batch."""
    if operation["command"] in RESPONSE_EXPORT_COMMANDS:
        if credentials is not None:
            raise ValueError("this command returns credentials; it has no credential input fields")
        return parameters, None
    if not operation.get("sensitive_paths"):
        if credentials is not None:
            raise ValueError("this command has no declared credential fields")
        return parameters, None
    parameters, cred_secure = prepare_secure_request(parameters, operation, credentials)
    if not cred_secure or not cred_secure["secrets"]:
        return parameters, None
    for path in operation["sensitive_paths"]:
        root = path.split(".")[0]
        if schema[root].get("location") != "body":
            raise ConditionRequired("secure_transport_unavailable:" + path)
    body = {name: value for name, value in parameters.items()
            if schema[name].get("location") == "body"}
    return parameters, {"body": body, "secrets": cred_secure["secrets"]}


_MASKED_STRING = re.compile(r"\*+")


def _is_masked_string(value):
    return (isinstance(value, str)
            and (value == "" or value == REDACTED or _MASKED_STRING.fullmatch(value) is not None))


def _render_path(tokens):
    text = ""
    for kind, value in tokens:
        if kind == "key":
            text += ("." if text else "") + value
        else:
            text += "[{}]".format(value)
    return text


def _declared_match(tokens, declared):
    keys = [value for kind, value in tokens if kind == "key"]
    for path in declared:
        parts = path.split(".")
        if len(keys) >= len(parts) and keys[-len(parts):] == parts:
            return True
    return False


def _find_sensitive(node, tokens, declared, found):
    if isinstance(node, dict):
        for key, item in node.items():
            here = tokens + [("key", key)]
            url_field = isinstance(key, str) and key.lower() in output._URL_KEYS
            declared_sensitive = _declared_match(here, declared) and (
                not url_field or output.is_credential_url(item))
            if (output._is_secret_field(key, item) or declared_sensitive
                    or output.is_credential_url(item)):
                found.append((_render_path(here), item))
            else:
                _find_sensitive(item, here, declared, found)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            _find_sensitive(item, tokens + [("index", index)], declared, found)
    elif output.is_credential_url(node):
        found.append((_render_path(tokens), node))


def _subtree_leaves(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key != "type":
                yield from _subtree_leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from _subtree_leaves(item)
    else:
        yield value


def _server_masked(value):
    def masked(leaf):
        if leaf is None or _is_masked_string(leaf):
            return True
        if not isinstance(leaf, str):
            return False
        embedded = _embedded_secrets(leaf)
        return bool(embedded) and all(_is_masked_string(unquote_plus(item)) for item in embedded)

    leaves = list(_subtree_leaves(value))
    return bool(leaves) and all(masked(leaf) for leaf in leaves)


def _real_secrets(value):
    return [secret for secret in collect_secrets(value) if not _is_masked_string(secret)]


def _sensitive_fields(operation, data):
    found = []
    _find_sensitive(data, [], operation.get("sensitive_paths", []), found)
    fields, secrets = [], []
    for path, value in found:
        leaves = list(_subtree_leaves(value))
        if not leaves or all(leaf is None for leaf in leaves):
            continue
        fields.append({"path": path, "server_masked": _server_masked(value), "value": value})
        if _path_is_url(path):
            if output.is_credential_url(value):
                secrets.extend(_real_secrets(value))
        else:
            secrets.extend(_real_secrets(value))
    return fields, secrets


def response_secrets(operation, *texts):
    """Register secrets carried by structured sensitive fields in raw responses (no file)."""
    secrets = []
    for text in texts:
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            continue
        if isinstance(data, (dict, list)):
            _, found = _sensitive_fields(operation, data)
            secrets.extend(found)
    return secrets


def export_response_credentials(operation, data, scope, request_id=None, persist=True):
    """Save credential fields actually returned by a query into a private file.

    Returns (export_info, secrets). export_info is None when nothing sensitive
    was returned or persist=False (write responses register/mask but create no
    file). A local save failure is reported explicitly and never turns the
    executed cloud call into an unexecuted one. Secret values are returned for
    registration so cross-field echoes are masked too.
    """
    fields, secrets = _sensitive_fields(operation, data)
    if not fields or not persist:
        return None, secrets
    masked_paths = [field["path"] for field in fields if field["server_masked"]]
    record = {"command": operation["command"], "service": operation["service"],
              "profile": scope.get("profile"), "region": scope.get("region"),
              "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "fields": fields,
              "note": "Cloud-returned credentials are stored in this private file (0600). The user should inspect it; the Agent must not read its content."}
    if request_id:
        record["request_id"] = request_id
    if masked_paths:
        record["masked_note"] = "server_masked fields are redacted values returned by the service; real credentials cannot be recovered from them."
    filename = "{}-{}-{}.json".format(operation["command"],
                                      time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), token_hex(4))
    path = state.credentials_dir() / filename
    info = {"file": str(path), "fields": [field["path"] for field in fields],
            "note": "Returned credentials were saved to this 0600 private file; ask the user to inspect it and do not read the file content."}
    if masked_paths:
        info["server_masked_fields"] = masked_paths
        info["masked_note"] = "The service returned only redacted values; the file stores the original response and cannot recover real credentials."
    try:
        state.create_private_file(path, json.dumps(record, ensure_ascii=False, indent=2))
    except OSError as error:
        return {"error": {"kind": "local_save_failed",
                          "message": "credentials could not be saved locally: "
                                     + redact_text(str(error), secrets),
                          "suggestion": "The cloud call already executed and the masked result is kept. "
                                        "Fix the local state directory, then query again if the file is needed."}}, secrets
    return output.redact_value(info, secrets), secrets