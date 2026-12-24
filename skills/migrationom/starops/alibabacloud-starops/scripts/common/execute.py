"""One business call per invocation, plus the mandatory pre-read for clearing-update APIs.

Employee, Skill, MCP, Mission and extension updates clear omitted fields.
Satellite retains an omitted description; all six commands still read the live
configuration first and resubmit it merged with this request. MCP retains omitted
fields for tools in the requested final list.
Other commands make a single request; no automatic retry or post-write readback happens here.
"""
from contextlib import nullcontext
from dataclasses import dataclass
import json
from pathlib import Path
import re
import secrets
import subprocess

from . import credentials, metadata, output
from .configuration import merge_configuration
from .metadata import ConditionRequired
from .inputs import validate_scope
from .process import clean_env, terminate_group
from .request_bodies import request_body

SKILL_NAME = "alibabacloud-starops"
SESSION_ID = secrets.token_hex(16)
MANIFEST = Path(__file__).resolve().parents[2] / "references" / "manifest.json"

# Updates that always read the live configuration before merging and submitting.
CURRENT_STATE_READS = {
    "update-digital-employee": "get-digital-employee",
    "update-digital-employee-skill": "get-digital-employee-skill",
    "update-mcp-service": "get-mcp-service",
    "update-mission": "get-mission",
    "update-satellite": "get-satellite",
    "update-satellite-extension": "get-satellite-extension",
}
CURRENT_RESPONSE_KEYS = {
    "update-mcp-service": "mcpService",
    "update-satellite": "satellite",
    "update-satellite-extension": "extension",
}
MASKED = re.compile(r"\*+")
CONCURRENT_WRITE_NOTE = (
    "The read and this update have no version anchor: a change made by another client in "
    "between can be overwritten by this submission.")


@dataclass(frozen=True, repr=False)
class RawResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class CliRunner:
    def __init__(self, timeout=30):
        self.timeout = timeout

    def run(self, argv, timeout=None, stdin=None):
        return self._run(argv, timeout, stdin, text=True)

    def run_bytes(self, argv, timeout=None):
        return self._run(argv, timeout, None, text=False)

    def _run(self, argv, timeout, stdin, text):
        limit = self.timeout if timeout is None else timeout
        environment = clean_env(ai_mode=Path(argv[0]).name == "aliyun" and "--help" not in argv)
        process = None
        try:
            process = subprocess.Popen(list(argv), stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text,
                                       start_new_session=True, env=environment)
            stdout, stderr = process.communicate(input=stdin, timeout=limit)
            return RawResult(process.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            self.terminate(process)
            stdout, stderr = process.communicate()
            return RawResult(-1, stdout, stderr, True)
        except OSError:
            if process is not None:
                self.terminate(process)
                return RawResult(-1, "", "CLI transport failed after process start", False)
            return RawResult(-2, "", "CLI execution unavailable", False)
        except BaseException:
            if process is not None:
                self.terminate(process)
            raise
        finally:
            if process is not None:
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()

    terminate = staticmethod(terminate_group)


def user_agent():
    try:
        version = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        version = None
    if not isinstance(version, str) or not version:
        raise ConditionRequired("skill_version_manifest_missing")
    return "AlibabaCloud-Agent-Skills/{}/{} skill-version/{}".format(SKILL_NAME, SESSION_ID, version)


def value_argument(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        raise ValueError("null argument is not a verified CLI input")
    return str(value)


def _error_fields(data):
    nested = data.get("error")
    if isinstance(nested, dict) and nested:
        data = dict(data, **nested)
    code = data.get("error_code") or data.get("code") or data.get("Code") or data.get("ErrorCode")
    status = data.get("status_code") or data.get("statusCode") or data.get("StatusCode")
    if isinstance(status, str) and status.isdigit():
        status = int(status)
    if type(status) is not int:
        status = None
    request_id = data.get("requestId") or data.get("request_id") or data.get("RequestId")
    message = data.get("message") or data.get("Message") or ""
    code = None if code == "<nil>" else code
    request_id = None if request_id == "<nil>" else request_id
    message = "" if message == "<nil>" else message
    return code, status, request_id, message


def _error_kind(code, status, writing):
    family = code.split(".", 1)[0] if isinstance(code, str) else ""
    if family in ("InvalidAccessKeyId", "InvalidAccessKeySecret", "InvalidSecurityToken",
                  "SignatureDoesNotMatch", "InvalidClientTokenId", "ExpiredToken",
                  "TokenExpired", "InvalidToken", "InvalidCredentials", "invalid_grant") or status == 401:
        return "authentication"
    if family in ("Forbidden", "NoPermission", "AccessDenied", "Unauthorized", "NotAuthorized") or status == 403:
        return "permission"
    if code == "SubscriptionFeatureNotSupported":
        return "subscription"
    if isinstance(code, str) and code.endswith("NotExist"):
        return "not_found"
    if status == 409:
        return "conflict"
    if family in ("MissingParameter", "InvalidParameter", "InvalidParameterValue", "ParameterInvalid"):
        return "parameters"
    if writing and (status is None or status >= 500):
        return "unknown"
    return "failed"


def _parsed_body(text):
    """A JSON object or array is a parsed response body; scalars and junk are not."""
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, (dict, list)) else None


def classify(raw, writing):
    stdout_data = _parsed_body(raw.stdout)
    data = stdout_data if isinstance(stdout_data, dict) else {}
    code, status, request_id, message = _error_fields(data)
    if not code and status is None:
        stderr_body = _parsed_body(raw.stderr)
        stderr_data = stderr_body if isinstance(stderr_body, dict) else {}
        ecode, estatus, ereq, emsg = _error_fields(stderr_data)
        if ecode or estatus is not None:
            data, code, status, request_id, message = stderr_data, ecode, estatus, ereq, emsg
    explicit_failure = (data.get("Success") is False or data.get("success") is False
                        or isinstance(data.get("error"), dict) and bool(data["error"]))
    has_error = (explicit_failure or bool(code and code not in ("OK", "Success", "200"))
                 or status is not None and status >= 400)
    if raw.timed_out:
        kind = "unknown" if writing else "timeout"
    elif raw.returncode == -2:
        kind = "cli_unavailable"
    elif raw.returncode == 0 and not has_error:
        if stdout_data is None:
            kind = "unknown" if writing else "failed"
        else:
            kind = "response"
    else:
        kind = _error_kind(code, status, writing)
        if explicit_failure and kind == "unknown" and status is None and not code:
            kind = "failed"
    return {"kind": kind, "error_code": code if isinstance(code, str) else None,
            "status_code": status, "request_id": request_id if isinstance(request_id, str) else None,
            "message": message if isinstance(message, str) else "",
            "returncode": raw.returncode, "stdout": raw.stdout, "stderr": raw.stderr}


SUGGESTIONS = {
    "response": "This is the final result of this call; further verification is arranged by the Agent.",
    "unknown": "The write result is unknown; query the resource before any new request. Do not resubmit blindly.",
    "timeout": "The read timed out; retry the read or check conditions.",
    "cli_unavailable": "Install or fix the Aliyun CLI, then retry.",
    "authentication": "Renew the CLI profile credentials through the user-side secure entry.",
    "permission": "The selected identity lacks permission; check the RAM policy.",
    "subscription": "The subscription plan does not include this capability.",
    "not_found": "The exact resource was not found; verify coordinates.",
    "conflict": "Read the current configuration before changing it.",
    "parameters": "Inspect the command help and correct the input.",
    "failed": "Review the error metadata and the command help.",
    "local_failure": "Fix the local environment (disk, temp files, permissions) before resuming; "
                     "no request was sent for this item.",
}
SKILL_FILE_COMMANDS = frozenset(("create-digital-employee-skill", "update-digital-employee-skill"))
GLOBAL_FAILURE_KINDS = {"authentication", "permission", "cli_unavailable", "subscription"}


def _business_argv(operation, parameters, scope, schema, body_file=None):
    argv = ["aliyun", operation["service"], operation["command"],
            "--profile", scope["profile"], "--region", scope["region"]]
    if operation.get("api_version"):
        argv.extend(["--api-version", operation["api_version"]])
    argv.extend(["--user-agent", user_agent()])
    for name, value in parameters.items():
        parameter = schema[name]
        if body_file is not None and parameter.get("location") == "body":
            continue
        argument = value_argument(value)
        if argument.startswith("--"):
            raise ConditionRequired("unsafe_cli_argument_value")
        argv.extend([metadata.flag_for(parameter), argument])
    if body_file is not None:
        argv.extend(["--body-file", str(body_file)])
    return argv


def _placeholder_free(value, sensitive=False):
    """Reject redacted values and masked secrets; policy wildcards are valid ordinary values."""
    if isinstance(value, dict):
        return all(_placeholder_free(item, sensitive or output._is_secret_field(key, item))
                   for key, item in value.items())
    if isinstance(value, list):
        return all(_placeholder_free(item, sensitive) for item in value)
    if isinstance(value, str):
        return value != output.REDACTED and not (sensitive and MASKED.fullmatch(value))
    return True


def _writable_value(name, value, parameter):
    """Shape one live field into the type the update API accepts."""
    kind = parameter.get("type", "string")
    if kind == "map" and isinstance(parameter.get("value"), dict) \
            and parameter["value"].get("type") == "string":
        # The API stores a string map; get may hand back booleans or numbers.
        if not isinstance(value, dict):
            raise ValueError("live field {} is not a map".format(name))
        result = {}
        for key, item in value.items():
            if item is None:
                continue
            if isinstance(item, bool):
                result[key] = "true" if item else "false"
            elif isinstance(item, (int, float)):
                result[key] = str(item)
            elif isinstance(item, str):
                result[key] = item
            else:
                raise ValueError("live field {}.{} is not a writable string value".format(name, key))
        return result
    if kind == "string":
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("live field {} is not a writable string".format(name))
        return value if isinstance(value, str) else str(value)
    if kind in ("object", "array") and not isinstance(value, (dict, list)):
        raise ValueError("live field {} is not a writable {}".format(name, kind))
    return value


def _schema_writable_value(value, parameter):
    """Keep update schema fields in response objects; maps keep their own keys."""
    if parameter.get("type") == "object" and isinstance(value, dict) and parameter.get("fields"):
        fields = metadata._fields_of(parameter)
        return {key: _schema_writable_value(item, fields[key])
                for key, item in value.items() if key in fields and item is not None}
    if parameter.get("type") == "array" and isinstance(value, list) and parameter.get("element"):
        return [_schema_writable_value(item, parameter["element"]) for item in value]
    return value


def _merge_mcp_tools(current, changes, rules):
    """The requested list replaces membership; retained names inherit omitted tool fields."""
    if not isinstance(current, list) or not isinstance(changes, list):
        raise ValueError("MCP tools must be arrays")
    existing = {}
    for tool in current:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or not name or name in existing:
            raise ValueError("current MCP tools need unique, nonempty names")
        existing[name] = tool
    seen, merged = set(), []
    for tool in changes:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or not name or name in seen:
            raise ValueError("requested MCP tools need unique, nonempty names")
        seen.add(name)
        merged.append(merge_configuration(existing.get(name, {}), tool, rules))
    return merged


def _writable_body(body, schema):
    """Keep only the fields the update API can write, so read-only state is never echoed back."""
    if not isinstance(body, dict) or not body:
        raise ValueError("the current configuration read is not a JSON object")
    current = {}
    for name, parameter in schema.items():
        if parameter.get("location") != "body" or body.get(name) is None:
            continue
        value = _writable_value(name, body[name], parameter)
        current[name] = _schema_writable_value(value, parameter)
    if not current:
        raise ValueError("the current configuration holds no writable field")
    return current


def _preserve_current(operation, parameters, scope, runner, schema, before_write=None):
    """Read the live configuration and merge this request onto it.

    Returns (merged_parameters, merged_body, preserved, live_secrets), or raises
    CurrentReadFailed with the result to return instead. No write is sent when the read
    cannot be trusted.
    """
    from . import catalog
    command = operation["command"]
    read_command = CURRENT_STATE_READS[command]
    read = catalog.resolve(operation["group"], read_command)
    read_schema = metadata.parameters(read, runner)
    coordinates = {name: value for name, value in parameters.items()
                   if read_schema.get(name, {}).get("location") in ("path", "query")}
    missing = sorted(name for name, parameter in read_schema.items()
                     if parameter.get("required") and name not in coordinates)
    if missing:
        raise CurrentReadFailed(_read_failure(operation, read_command, "coordinates",
                                              {"message": "cannot locate the resource to read: "
                                               + ", ".join(missing)}))
    try:
        raw = runner.run(_business_argv(read, coordinates, scope, read_schema), timeout=scope.get("timeout"))
    except (OSError, ValueError) as error:
        raise CurrentReadFailed(_read_failure(operation, read_command, "local_failure",
                                              {"message": type(error).__name__})) from None
    status = classify(raw, writing=False)
    if status["kind"] != "response":
        raise CurrentReadFailed(_read_failure(
            operation, read_command, status["kind"], status,
            credentials.response_secrets(read, raw.stdout, raw.stderr)))
    try:
        body = json.loads(raw.stdout)
        response_key = CURRENT_RESPONSE_KEYS.get(command)
        if response_key:
            body = body.get(response_key) if isinstance(body, dict) else None
        current = _writable_body(body, schema)
        if command == "update-mcp-service" and any(
                name not in current for name in operation.get("merge_rules", {}).get("required_body", [])):
            raise ValueError("the current MCP response is missing required configuration fields")
    except (ValueError, TypeError) as error:
        raise CurrentReadFailed(_read_failure(operation, read_command, "unusable_response",
                                              {"message": str(error)})) from None
    changes = {name: value for name, value in parameters.items()
               if schema[name].get("location") == "body"}
    try:
        rules = operation.get("merge_rules", {})
        merged = merge_configuration(current, changes, rules)
        if command == "update-mcp-service":
            merged["tools"] = _merge_mcp_tools(current["tools"], changes["tools"], rules)
        if not _placeholder_free(merged):
            raise ValueError("the merged configuration still holds masked or redacted values; "
                             "provide replacement credentials through --credentials-file where supported")
        metadata.validate(dict(parameters, **merged), schema)
        metadata.validate_nested(merged, schema, operation.get("sensitive_paths", []))
    except ValueError as error:
        raise CurrentReadFailed(_read_failure(operation, read_command, "merge_failed",
                                              {"message": str(error)})) from None
    live_secrets = credentials.response_secrets(read, raw.stdout)
    if before_write is not None:
        from .snapshots import changed_fields
        try:
            configuration = output.mask_paths(
                current, operation.get("sensitive_paths", []), live_secrets)
            fields = output.redact_value(changed_fields(changes), live_secrets)
            request_id = status.get("request_id")
            if request_id is not None:
                request_id = output.redact_text(request_id, live_secrets)
            before_write(configuration, coordinates, fields, read_command, request_id)
        except (OSError, ValueError, TypeError):
            raise CurrentReadFailed(({
                "status": "failed", "command": command, "service": operation["service"],
                "error": {"kind": "snapshot_failed", "reason": "snapshot_save_failed",
                          "message": "The private configuration snapshot could not be saved.",
                          "suggestion": "Repair the private snapshot directory before retrying; no update was sent.",
                          "request_state": "not_sent", "local": True}}, 2)) from None
    carried = {name: value for name, value in parameters.items() if name not in merged}
    preserved = tuple(sorted(name for name in merged if name not in changes))
    # Live values carried into this write must stay redacted in anything the write reports back.
    return dict(carried, **merged), merged, preserved, live_secrets


def _read_failure(operation, read_command, kind, status, secrets_list=()):
    """Build the result that replaces a write whose mandatory pre-read did not succeed."""
    suggestion = ("Fix the Aliyun CLI, then retry; no write was sent." if kind == "cli_unavailable"
                  else "No write was sent. Verify the resource coordinates, account and region, "
                       "then retry after the read succeeds.")
    error = {"kind": "condition" if kind == "cli_unavailable" else "read_failed",
             "reason": kind,
             "message": output.redact_text("the mandatory pre-read ({}) did not succeed: {}".format(
                 read_command, status.get("message") or kind), secrets_list),
             "suggestion": suggestion, "request_state": "not_sent", "read_command": read_command}
    for key in ("error_code", "status_code", "request_id"):
        if status.get(key) is not None:
            error[key] = status[key]
    if kind == "cli_unavailable":
        return dict({"command": operation["command"], "service": operation["service"]},
                    status="condition_required", condition="cli_unavailable", error=error), 5
    return {"status": "failed", "command": operation["command"],
            "service": operation["service"], "error": error}, 2


class CurrentReadFailed(Exception):
    """Carries the (result, code) pair to return instead of performing the write."""

    def __init__(self, failure):
        self.failure = failure
        super().__init__("current configuration read failed")


def _network_note(command, parameters):
    """Say plainly when a sandbox whitelist was submitted without the access-control switch."""
    if command not in ("create-digital-employee", "update-digital-employee"):
        return None
    policy = parameters.get("sandboxNetworkPolicy")
    if not isinstance(policy, dict):
        return None
    listed = any(policy.get(key) for key in ("allowFqdns", "allowCidrs"))
    if listed and policy.get("enableAcl") is not True:
        return ("sandboxNetworkPolicy.enableAcl is not true, so the employee sandbox keeps its "
                "default isolated state: the whitelist is stored but outbound access stays blocked. "
                "Set enableAcl explicitly when the user asks for egress; this script never enables "
                "it on its own. A saved policy is not proof it took effect on the sandbox.")
    if not listed and policy.get("enableAcl") is True:
        return ("sandboxNetworkPolicy.enableAcl is true with no allowFqdns/allowCidrs entry; the "
                "service requires at least one whitelist item, so access is not opened. Confirm "
                "the intended domains or IP ranges with the user.")
    return None


def execute(operation, parameters, scope, runner, secure=None, before_write=None):
    """Run the request, with mandatory clearing-update pre-reads and 0600 secure body files."""
    command = operation["command"]
    secrets_list = list(secure.get("secrets", [])) if secure else []
    schema = metadata.parameters(operation, runner)
    try:
        metadata.validate(parameters, schema)
        metadata.validate_nested(parameters, schema, operation.get("sensitive_paths", []))
        validate_scope(scope)
    except ValueError as error:
        return output.failure(command, "input_error", str(error),
                              "Inspect the command --help and correct the input."), 2
    preserved = ()
    if command in CURRENT_STATE_READS:
        try:
            parameters, body, preserved, live_secrets = _preserve_current(
                operation, parameters, scope, runner, schema, before_write=before_write)
            secrets_list.extend(live_secrets)
            metadata.validate(parameters, schema)
        except CurrentReadFailed as failure:
            return failure.failure
        except ValueError as error:
            return output.failure(command, "input_error", str(error),
                                  "Inspect the command --help and correct the input."), 2
    else:
        body = secure.get("body") if secure else None
    if body is None and command in SKILL_FILE_COMMANDS:
        # Skill file payloads are large; route the whole body through the 0600 file channel.
        body = {name: value for name, value in parameters.items() if schema[name].get("location") == "body"}
    body_path = None
    attempted = False
    base = {"command": command, "service": operation["service"]}

    def local_failure(error, kind, exit_code, suggestion):
        detail = {"kind": kind, "request_state": "unknown" if attempted else "not_sent", "local": True,
                  "message": output.redact_text(str(error), secrets_list)[:500],
                  "suggestion": suggestion}
        return dict(base, status="unknown" if kind == "unknown" else "failed", error=detail), exit_code

    try:
        body_context = request_body(body, "starops-body-") if body is not None else nullcontext(None)
        with body_context as body_path:
            argv = _business_argv(operation, parameters, scope, schema, body_path)
            attempted = True
            if command == "get-artifact":
                return _execute_artifact(operation, parameters, scope, runner, argv)
            raw = runner.run(argv, timeout=scope.get("timeout"))
    except (OSError, ValueError) as error:
        if not attempted:
            return local_failure(error, "local_failure", 2, SUGGESTIONS["local_failure"])
        if operation.get("kind") == "write":
            return local_failure(error, "unknown", 4,
                                 "The request may have reached the service; query the resource before any new request.")
        return local_failure(error, "local_failure", 2,
                             "The local transport failed after invocation; whether the request reached the service is unknown. Reads may be retried.")
    status = classify(raw, writing=operation.get("kind") == "write")
    kind = status["kind"]
    if kind == "response":
        data = json.loads(raw.stdout)
        export, export_secrets = credentials.export_response_credentials(
            operation, data, scope, status["request_id"],
            persist=(operation.get("kind") == "read"
                     or command in credentials.RESPONSE_EXPORT_COMMANDS))
        all_secrets = secrets_list + export_secrets
        if operation.get("sensitive_paths"):
            data = output.mask_paths(data, operation["sensitive_paths"], all_secrets)
        else:
            data = output.redact_value(data, all_secrets)
        result = dict(base, status="ok", data=data)
        if command in CURRENT_STATE_READS:
            result["preserved"] = {"read": CURRENT_STATE_READS[command], "fields": list(preserved),
                                   "note": "Omitted fields were read from the live configuration and "
                                           "resubmitted unchanged by this wrapper; "
                                           + CONCURRENT_WRITE_NOTE}
        note = _network_note(command, parameters)
        if note:
            result["network_note"] = note
        if status["request_id"]:
            result["request_id"] = status["request_id"]
        if export is not None:
            if "error" in export:
                result["credentials_export_error"] = export["error"]
            else:
                result["credentials_export"] = export
        return result, 0
    message = status["message"] or ("Remote request failed (HTTP {}) without error details".format(status["status_code"])
                                    if status["status_code"] is not None and status["status_code"] >= 400 else "") or raw.stderr.strip() or raw.stdout.strip() or "CLI exited with code {}".format(raw.returncode)
    failure_secrets = credentials.response_secrets(operation, raw.stdout, raw.stderr)
    error = {"kind": "condition" if kind == "cli_unavailable" else kind,
             "message": output.redact_text(message, secrets_list + failure_secrets)[:500],
             "suggestion": SUGGESTIONS[kind],
             "request_state": "not_sent" if kind == "cli_unavailable" else (
                 "response_received" if status["request_id"] or status["status_code"] is not None else "unknown")}
    for key in ("error_code", "status_code", "request_id"):
        if status[key] is not None:
            error[key] = status[key]
    if kind == "cli_unavailable":
        return dict(base, status="condition_required", condition="cli_unavailable", error=error), 5
    if kind == "unknown":
        return dict(base, status="unknown", error=error), 4
    return dict(base, status="failed", error=error), 2


def _execute_artifact(operation, parameters, scope, runner, argv):
    """GetArtifact returns the file itself, including JSON or binary, not an API envelope."""
    from . import state
    raw = runner.run_bytes(argv, timeout=scope.get("timeout"))
    if raw.returncode or raw.timed_out:
        decoded = RawResult(raw.returncode,
                            raw.stdout.decode("utf-8", "replace") if isinstance(raw.stdout, bytes) else raw.stdout,
                            raw.stderr.decode("utf-8", "replace") if isinstance(raw.stderr, bytes) else raw.stderr,
                            raw.timed_out)
        status = classify(decoded, writing=False)
        secrets_list = credentials.response_secrets(operation, decoded.stdout, decoded.stderr)
        kind = status["kind"]
        error = {"kind": "condition" if kind == "cli_unavailable" else kind,
                 "message": output.redact_text(status["message"] or decoded.stderr or "artifact request failed", secrets_list)[:500],
                 "suggestion": SUGGESTIONS[kind],
                 "request_state": "not_sent" if kind == "cli_unavailable" else (
                     "response_received" if status["request_id"] or status["status_code"] is not None else "unknown")}
        for key in ("request_id", "error_code", "status_code"):
            if status.get(key) is not None:
                error[key] = status[key]
        return {"status": "condition_required" if kind == "cli_unavailable" else "failed",
                "command": "get-artifact", "error": error,
                **({"condition": "cli_unavailable"} if kind == "cli_unavailable" else {})}, 5 if kind == "cli_unavailable" else 2
    body = raw.stdout if isinstance(raw.stdout, bytes) else raw.stdout.encode("utf-8")
    path = state.artifacts_dir() / (secrets.token_hex(16) + ".artifact")
    try:
        state.create_private_file(path, body)
    except OSError:
        return output.failure("get-artifact", "local_save_failed", "artifact received but local file save failed",
                              "Check the private state directory; the cloud read was completed."), 2
    return {"status": "ok", "command": "get-artifact", "service": operation["service"],
            "data": {"name": parameters["name"], "artifact_path": parameters["artifactPath"],
                     "file": str(path), "bytes": len(body)},
            "note": "The CLI file output is saved with mode 0600; content is not printed. CLI may format JSON or append a newline; use the signed download for an exact original copy."}, 0
