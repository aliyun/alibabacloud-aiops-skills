"""Private pre-update configuration snapshots; cloud calls stay in the executor."""
from datetime import datetime, timezone
import hashlib
import json
import secrets

from . import state


def new_run_id():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + secrets.token_hex(4)


def changed_fields(changes):
    """Nested objects list leaf paths; arrays are restored as whole fields."""
    paths = []

    def visit(value, prefix):
        if isinstance(value, dict) and value:
            for name, item in value.items():
                visit(item, prefix + "." + name if prefix else name)
        elif prefix:
            paths.append(prefix)

    visit(changes, "")
    return sorted(paths)


def save(operation, scope, run_id, index, configuration, coordinates, fields,
         read_command, request_id):
    fingerprint = hashlib.sha256(json.dumps(
        coordinates, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
    path = state.manage_root() / "snapshots" / run_id / ("{:04d}-{}.json".format(index, fingerprint))
    snapshot = {
        "version": 1,
        "command": read_command,
        "update_command": operation["command"],
        "service": operation["service"],
        "scope": {"profile": scope["profile"], "region": scope["region"]},
        "coordinates": coordinates,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "request_id": request_id,
        "configuration": configuration,
        "changed_fields": list(fields),
    }
    state.create_private_file(path, json.dumps(
        snapshot, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
    return {"file": str(path), "read_command": read_command,
            "read_request_id": request_id, "changed_fields": list(fields)}
