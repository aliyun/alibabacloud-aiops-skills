"""Per-group command indexes; only the requested group is loaded.

Definitions stay minimal (read/write lists, special index, service/api_version).
Merge rules and sensitive paths live in the shared configuration/credentials
code; resolve() normalizes them into the execution contract.
"""
import json
from pathlib import Path

from .configuration import MERGE_RULES
from .credentials import SENSITIVE_PATHS

DEFINITIONS = Path(__file__).resolve().parents[2] / "references" / "definitions"
DEFINITION_GROUPS = ("conversations", "missions", "resources", "notifications")


class UnknownCommand(KeyError):
    """The requested entry is absent; internal dictionary errors use plain KeyError."""


def load(group):
    if group not in DEFINITION_GROUPS:
        raise ValueError("unknown definition group: " + str(group))
    return json.loads((DEFINITIONS / (group + ".json")).read_text(encoding="utf-8"))


def entries(data):
    result = {}
    helps = data.get("helps", {})
    for name in data.get("read", []):
        result[name] = {"kind": "read", "help": helps.get(name, "")}
    for name in data.get("write", []):
        result[name] = {"kind": "write", "help": helps.get(name, "")}
    for name, help_text in data.get("special", {}).items():
        result[name] = {"special": True, "help": help_text}
    return result


def commands(group):
    return entries(load(group))


def resolve(group, command):
    data = load(group)
    entry = entries(data).get(command)
    if entry is None:
        raise UnknownCommand(command)
    operation = dict(entry)
    operation["group"] = group
    operation["command"] = command
    operation["service"] = data.get("service", "starops")
    if data.get("api_version"):
        operation["api_version"] = data["api_version"]
    if command in MERGE_RULES.get(group, {}):
        operation["merge_rules"] = MERGE_RULES[group][command]
    paths = SENSITIVE_PATHS.get(group, {}).get(command)
    if paths:
        operation["sensitive_paths"] = paths
    return operation