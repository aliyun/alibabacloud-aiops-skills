"""Batch: one approval for the whole list, sequential per-object results."""
import hashlib
import json
from .common.inputs import no_value_flag, positive_seconds, read_small_text, read_option, validate_scope

from .common import catalog, metadata, output, scope, skill_files
from .common import snapshots as configuration_snapshots
from .common.credentials import prepare_for_execute, read_credentials, sensitive_values_present
from .common.execute import CURRENT_STATE_READS, GLOBAL_FAILURE_KINDS, SKILL_FILE_COMMANDS, execute

RESERVED_ITEM_KEYS = frozenset(("group", "command", "scope", "profile", "region", "independent"))
# Commands that mutate one Satellite's extension group share a configuration revision.
SATELLITE_EXTENSION_COMMANDS = frozenset((
    "create-satellite-extension", "update-satellite-extension",
    "delete-satellite-extension", "recheck-satellite-extension"))


def _global_condition(condition):
    return isinstance(condition, str) and condition.split(":", 1)[0] in (
        "cli_unavailable", "skill_version_manifest_missing", "metadata_timeout", "metadata_failed",
        "metadata_unavailable", "metadata_truncated", "parameter_flag_unavailable", "command_unavailable")


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def read_credential_snapshots(document):
    """Read every referenced credential file exactly once, before any digest or request."""
    snapshots = {}
    for source in [document.get("common", {})] + list(document.get("items", [])):
        path = source.get("credentials_file")
        if path and path not in snapshots:
            snapshots[path] = read_credentials(path)
    return snapshots


def document_scope(document):
    """Resolve the single account/region this batch uses; a scope in the document is explicit."""
    if not isinstance(document, dict):
        raise ValueError("batch document must be an object")
    given = document.get("scope")
    if given is None:
        given = {}
    if not isinstance(given, dict):
        raise ValueError("batch scope must be an object with profile and region")
    unknown = set(given) - {"profile", "region", "timeout"}
    if unknown:
        raise ValueError("unknown batch scope fields: " + ", ".join(sorted(unknown)))
    resolved = scope.resolve_scope(given.get("profile"), given.get("region"))
    if "timeout" in given:
        resolved["timeout"] = positive_seconds(given["timeout"])
    validate_scope(resolved)
    return resolved


def approval_digest(document, snapshots=None, scope_info=None):
    """Digest binds the same snapshot content and the same resolved scope that execution will use."""
    if snapshots is None:
        snapshots = read_credential_snapshots(document)
    payload = {key: document.get(key) for key in
               ("group", "command", "scope", "common", "items", "independent")}
    resolved = scope_info or document_scope(document)
    payload["scope"] = {"profile": resolved["profile"], "region": resolved["region"]}
    if "timeout" in resolved:
        payload["scope"]["timeout"] = resolved["timeout"]
    payload["scope_source"] = resolved["source"]
    payload["credential_hashes"] = {
        path: hashlib.sha256(_canonical(content).encode("utf-8")).hexdigest()
        for path, content in snapshots.items()}
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def validate_document(document, runner, scope_info=None):
    """Validate the batch against one scope; return its operation and parameter schema."""
    if not isinstance(document, dict):
        raise ValueError("batch document must be an object")
    group, command = document.get("group"), document.get("command")
    if not isinstance(group, str) or not isinstance(command, str):
        raise ValueError("batch requires group and command")
    operation = catalog.resolve(group, command)
    if operation.get("special"):
        raise ValueError("special actions cannot run in a batch")
    if scope_info is None:
        scope_info = document_scope(document)
    common = document.get("common", {})
    items = document.get("items")
    if not isinstance(common, dict):
        raise ValueError("common must be an object")
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty list")
    if not isinstance(document.get("independent", False), bool):
        raise ValueError("independent must be a boolean")
    schema = metadata.parameters(operation, runner)
    seen = set()
    selectors = {"name", "skillName", "mcpServiceName", "satelliteId", "extensionName",
                 "blueprintId", "threadId", "contactName", "contactGroupName",
                 "robotId", "webhookId", "machineId", "artifactPath"}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError("item {} must be an object".format(index))
        reserved = set(item) & RESERVED_ITEM_KEYS
        if reserved:
            raise ValueError("item {} cannot override {}".format(index, ", ".join(sorted(reserved))))
        conflicts = [key for key in item if key in common and common[key] != item[key]
                     and key != "credentials_file"]
        if conflicts:
            raise ValueError("item {} conflicts with common on {}".format(index, ", ".join(conflicts)))
        merged = dict(common)
        merged.update(item)
        merged.pop("credentials_file", None)
        metadata.validate(merged, schema)
        metadata.validate_nested(merged, schema, operation.get("sensitive_paths", []))
        if operation["command"] in SKILL_FILE_COMMANDS:
            skill_files.validate(operation["command"], merged)
        if sensitive_values_present(merged, operation.get("sensitive_paths", [])):
            raise ValueError("item {} carries inline sensitive values; use credentials_file".format(index))
        coordinates = {name: value for name, value in merged.items()
                       if schema[name].get("location") == "path" or name in selectors}
        if not coordinates:
            raise ValueError("object coordinates unavailable at item {}; use a single command".format(index))
        fingerprint = _canonical(coordinates)
        if fingerprint in seen:
            raise ValueError("duplicate object at item {}; combine its changes into one item".format(index))
        seen.add(fingerprint)
    return operation, schema


def _item_outcome(result, code):
    if code == 0:
        return "success", result.get("request_id"), None
    error = result.get("error", {})
    if result.get("status") == "unknown":
        return "unknown", error.get("request_id"), error
    return "failed", error.get("request_id"), error or {"condition": result.get("condition")}


def _with_snapshot(record, snapshot):
    if snapshot:
        record["snapshot"] = dict(snapshot)
        if record["status"] in ("failed", "unknown"):
            record["snapshot"]["recovery_hint"] = (
                "Query the current configuration and compare it with this snapshot. "
                "Restore only confirmed fields through the existing update command; "
                "masked credentials require a user-provided credentials file. "
                "Verify unknown writes before deciding whether to restore.")
    return record


def run_batch(document, runner, approval_digest_value=None):
    try:
        # One resolved scope snapshot feeds both the digest and the execution.
        scope_info = document_scope(document)
        operation, schema = validate_document(document, runner, scope_info)
        snapshots = read_credential_snapshots(document)
        digest = approval_digest(document, snapshots, scope_info)
    except catalog.UnknownCommand:
        return output.failure(document.get("command") or "batch", "unknown_command",
                              "command not in group", "Check group and command."), 2
    except metadata.ConditionRequired as error:
        return output.failure(document.get("command") or "batch", "condition", error.condition,
                              "Resolve the environment condition before any request.",
                              status="condition_required", condition=error.condition), 5
    except ValueError as error:
        return output.failure((document.get("command") or "batch") if isinstance(document, dict) else "batch", "input_error", str(error),
                              "Fix the batch document before any request."), 2
    writing = operation.get("kind") == "write"
    shown_scope = {"profile": scope_info["profile"], "region": scope_info["region"],
                   "source": dict(scope_info["source"])}
    if writing and approval_digest_value is None:
        plan = output.redact_value({key: document.get(key) for key in
                                    ("group", "command", "common", "items", "independent")})
        plan["scope"] = dict(shown_scope)
        if "timeout" in scope_info:
            plan["scope"]["timeout"] = scope_info["timeout"]
        return {"status": "approval_required", "approval_digest": digest,
                "command": operation["command"], "plan": plan, "scope": shown_scope,
                "note": "Show the full list, the account/region it runs against and where each scope "
                        "field came from to the user once; rerun with --approval-digest. Changing the "
                        "list, common parameters, independent flag, resolved scope or its sources, or "
                        "the parsed content of any referenced credentials file invalidates this digest."}, 3
    if writing and approval_digest_value != digest:
        return output.failure(operation["command"], "approval_mismatch",
                              "the approved list differs from this execution plan",
                              "Re-confirm the changed list; the old approval is void."), 2
    scope_values = scope_info
    common = document.get("common", {})
    independent = document.get("independent", False)
    shared_state = operation["command"] in SATELLITE_EXTENSION_COMMANDS
    prepared = []
    for index, item in enumerate(document["items"]):
        merged = dict(common)
        merged.update(item)
        credentials_path = merged.pop("credentials_file", None)
        try:
            parameters, secure = prepare_for_execute(operation, merged, schema,
                                                     snapshots.get(credentials_path))
        except (ValueError, metadata.ConditionRequired) as error:
            condition = getattr(error, "condition", None)
            return output.failure(operation["command"],
                                  "condition" if condition else "input_error",
                                  "item {}: {}".format(index, error),
                                  "Fix the batch before any request.",
                                  status="condition_required" if condition else "failed",
                                  **({"condition": condition} if condition else {})), (
                                      5 if condition else 2)
        prepared.append((merged, parameters, secure))
    capture_snapshot = writing and operation["command"] in CURRENT_STATE_READS
    snapshot_run = configuration_snapshots.new_run_id() if capture_snapshot else None
    records, stopped_reason, affected_satellites = [], None, set()
    for index, item in enumerate(document["items"]):
        shown_item = output.redact_value(item)
        merged, parameters, secure = prepared[index]
        satellite = merged.get("satelliteId")
        if stopped_reason or (independent and shared_state and satellite in affected_satellites):
            records.append({"index": index, "object": shown_item, "status": "paused"})
            continue
        snapshot = {}

        def save_snapshot(configuration, coordinates, fields, read_command, request_id):
            snapshot.update(configuration_snapshots.save(
                operation, scope_values, snapshot_run, index, configuration, coordinates,
                fields, read_command, request_id))

        try:
            if capture_snapshot:
                result, code = execute(operation, parameters, scope_values, runner, secure,
                                       before_write=save_snapshot)
            else:
                result, code = execute(operation, parameters, scope_values, runner, secure)
        except metadata.ConditionRequired as error:
            records.append(_with_snapshot(
                {"index": index, "object": shown_item, "status": "failed",
                 "condition": error.condition,
                 "error": {"kind": "condition", "condition": error.condition, "message": str(error),
                           "suggestion": "Resolve the stated condition before resuming.",
                           "request_state": "not_sent"}}, snapshot))
            if _global_condition(error.condition):
                stopped_reason = "condition"
            elif independent and shared_state:
                affected_satellites.add(satellite)
            elif not independent:
                stopped_reason = "local_failure"
            continue
        except (OSError, ValueError) as error:
            # No stage evidence escaped with this exception; preserve the item without guessing that it was sent.
            record_status = "unknown" if writing else "failed"
            records.append(_with_snapshot(
                {"index": index, "object": shown_item, "status": record_status,
                 "error": {"kind": "local_failure", "request_state": "unknown",
                           "message": output.redact_text(str(error))[:500],
                           "suggestion": "Inspect local state before resuming the batch."}}, snapshot))
            stopped_reason = "local_failure"
            continue
        status, request_id, error = _item_outcome(result, code)
        record = {"index": index, "object": shown_item, "status": status}
        if request_id:
            record["request_id"] = request_id
        if error:
            record["error"] = error
        if status == "success":
            record["data"] = result.get("data")
            if result.get("credentials_export"):
                record["credentials_export"] = result["credentials_export"]
            if result.get("credentials_export_error"):
                record["credentials_export_error"] = result["credentials_export_error"]
        records.append(_with_snapshot(record, snapshot))
        kind = (error or {}).get("kind")
        if _global_condition(result.get("condition")):
            stopped_reason = "condition"
        elif kind in GLOBAL_FAILURE_KINDS:
            stopped_reason = "global_failure"
        elif status in ("unknown", "failed"):
            if (error or {}).get("local"):
                stopped_reason = "local_failure"
            elif independent and shared_state:
                affected_satellites.add(satellite)
            elif not independent:
                stopped_reason = "local_failure"
    counts = {status: sum(1 for record in records if record["status"] == status)
              for status in ("success", "failed", "unknown", "paused")}
    if stopped_reason == "condition":
        code = 5
    elif counts["unknown"]:
        code = 4
    elif counts["failed"]:
        code = 2
    else:
        code = 0
    summary = "ok" if counts["success"] == len(records) else (
        "partial" if counts["success"] else "failed")
    result = {"status": summary, "command": operation["command"], "counts": counts,
              "items": records, "approval_digest": digest, "scope": shown_scope,
            "note": "Unknown items are not resubmitted; success items are kept. "
                    "Verify unknown results before any new request."}
    return result, code


def dispatch(tokens, runner):
    filename, digest, help_requested = None, None, False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        head, separator, inline = token.partition("=")
        if head in ("--help", "-h"):
            no_value_flag(head, separator)
            help_requested = True
            index += 1
            continue
        if head == "--json":
            no_value_flag(head, separator)
            index += 1
            continue
        if head not in ("--file", "--approval-digest"):
            raise ValueError("unknown batch option: " + head)
        head, value, next_index = read_option(tokens, index)
        index = next_index - 1
        if head == "--file":
            filename = value
        else:
            digest = value
        index += 1
    if help_requested:
        print("Usage: python3 scripts/starops.py batch --file <BATCH_FILE> [--approval-digest D] [--json]")
        print("Format: {group, command, scope{profile,region,timeout?}, common{}, items[{}], independent}")
        print("scope may be absent/partial; profile resolves through the chain (explicit, defaults.json, CLI), region defaults to cn-beijing unless explicitly cn-beijing/ap-southeast-1. One account/region per batch.")
        print("Approval covers objects/common/independent/resolved scope/sources/timeout and credential-content hashes.")
        print("Relevant list/scope/default/credential changes invalidate approval. Agents pass paths without reading.")
        print("First write call previews list/digest only (exit 3). Verify authorization and rerun with --approval-digest. Read-only batches need no approval.")
        print("Six pre-read updates save private redacted snapshots before writes. Snapshot failure prevents writes; failures/unknowns retain recovery hints.")
        print("Output: RESULT_JSON or the same object with --json. Inspect successful/failed/unknown/paused items; no automatic resend/rollback.")
        print("Exit: 0 all succeeded, 2 explicit failure, 3 approval preview, 4 unknown, 5 condition stop; see references/common/exit-codes.md.")
        return None, 0
    if filename is None:
        return output.failure("batch", "input_error", "batch needs --file <BATCH_FILE>",
                              "Pass --file, or run batch --help for the document format."), 2
    try:
        document = json.loads(read_small_text(filename, 1024 * 1024, "batch"))
    except (OSError, ValueError):
        return output.failure("batch", "input_error", "batch file is not readable JSON",
                              "Check --file."), 2
    return run_batch(document, runner, digest)