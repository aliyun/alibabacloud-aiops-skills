"""Local pre-request validation for skill file uploads (ported from the pre-refactor rules).

MAX_SKILL_FILE_BYTES mirrors a measured server rule: STAROps rejects a single file
over 128KiB. The file count and the payload budget are local policy, not API limits.
"""
import json
import os
import re

from .metadata import ConditionRequired

MAX_SKILL_FILES = 64
MAX_SKILL_FILE_BYTES = 128 * 1024 - 1
MIN_PAYLOAD_BUDGET = 64 * 1024
FALLBACK_PAYLOAD_BUDGET = 256 * 1024

EXCLUDED_DIRECTORIES = frozenset({
    "node_modules", "__pycache__", "dist", "build", "vendor", "venv",
    "target", "out", "temp", "tmp", "env", "coverage", "htmlcov", "bower_components",
})
EXCLUDED_SUFFIXES = (
    ".pyc", ".pyo", ".pem", ".key", ".min.js", ".min.css", ".map",
    ".bak", ".tmp", ".temp", ".swp", ".swo", "~", ".class", ".o", ".obj", ".log",
)
EXCLUDED_FILE_NAMES = frozenset({
    "desktop.ini", "thumbs.db", "coverage.out", "npm-debug.log", "pnpm-debug.log",
    "yarn-error.log", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "known_hosts",
    "credentials.json", "credentials.ini", "secrets.json", "secrets.yaml", "service-account.json",
})
ROOT_FILES = frozenset({"SKILL.md"})
TOP_LEVEL_DIRECTORIES = frozenset({"references", "scripts", "assets"})


def payload_budget():
    """Bound the serialized --files payload against the system single-argument ceiling."""
    try:
        arg_max = int(os.sysconf("SC_ARG_MAX"))
    except (AttributeError, KeyError, OSError, ValueError):
        arg_max = 0
    if arg_max < MIN_PAYLOAD_BUDGET * 4:
        return FALLBACK_PAYLOAD_BUDGET
    return arg_max * 3 // 4


def _parse_frontmatter(content):
    """Read the required scalar fields; the original file content stays unchanged."""
    match = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|$)", content, re.S)
    if not match:
        return None
    fields, key, block = {}, None, False
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        item = re.match(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$", line)
        if item:
            key = item.group(1)
            raw = re.split(r"[ \t]+#", item.group(2).strip(), maxsplit=1)[0].strip()
            block = bool(re.fullmatch(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?", raw))
            fields[key] = "" if block else _plain_scalar(item.group(2))
        elif key is not None and line[:1] in (" ", "\t"):
            value = line.strip() if block else _plain_scalar(line)
            fields[key] = (fields[key] + " " + value).strip()
    return fields


def _plain_scalar(text):
    text = text.strip()
    if not text or text.startswith("#"):
        return ""
    if text.startswith('"'):
        try:
            value, end = json.JSONDecoder().raw_decode(text)
        except ValueError:
            raise ValueError("invalid quoted SKILL.md frontmatter value") from None
        tail = text[end:].strip()
        if not isinstance(value, str) or tail and not tail.startswith("#"):
            raise ValueError("invalid quoted SKILL.md frontmatter value")
        return value
    if text.startswith("'"):
        value, index = "", 1
        while index < len(text):
            char = text[index]
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    value += "'"
                    index += 2
                    continue
                tail = text[index + 1:].strip()
                if tail and not tail.startswith("#"):
                    raise ValueError("invalid quoted SKILL.md frontmatter value")
                return value
            value += char
            index += 1
        raise ValueError("unclosed quoted SKILL.md frontmatter value")
    value = re.split(r"[ \t]+#", text, maxsplit=1)[0].strip()
    return "" if value.casefold() == "null" or value == "~" else value


def _validate_files(files):
    positions = set()
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            raise ValueError("each skill file needs a nonempty string name")
        name = item["name"]
        if name in positions:
            raise ValueError("duplicate skill file name: " + name)
        positions.add(name)
        parts = name.split("/")
        if (any(ord(character) < 32 or ord(character) == 127 for character in name)
                or "\\" in name or name.startswith("/")
                or re.match(r"^[A-Za-z]:", name)
                or any(part in {"", ".", ".."} for part in parts)):
            raise ValueError("unsafe skill file name")
        leaf = parts[-1].casefold().rstrip(".")
        if (any(part.startswith(".") for part in parts)
                or any(part.casefold() in EXCLUDED_DIRECTORIES for part in parts[:-1])
                or leaf.endswith(EXCLUDED_SUFFIXES)
                or leaf in EXCLUDED_FILE_NAMES):
            raise ConditionRequired("skill_file_excluded:" + name)
        if len(parts) == 1:
            if name not in ROOT_FILES:
                raise ConditionRequired("skill_top_level_not_allowed:" + name)
        elif parts[0].casefold() not in TOP_LEVEL_DIRECTORIES:
            raise ConditionRequired("skill_top_level_not_allowed:" + name)
        if not isinstance(item.get("content"), str):
            raise ValueError("skill file content must be a string: " + name)
        if len(item["content"].encode("utf-8")) > MAX_SKILL_FILE_BYTES:
            raise ConditionRequired("skill_file_too_large:" + name)


def validate(operation_command, parameters):
    """Reject non-conforming skill files before any cloud request (create and update)."""
    files = parameters.get("files")
    if files is None:
        return
    if not isinstance(files, list):
        raise ValueError("files must be a JSON array")
    if len(files) > MAX_SKILL_FILES:
        raise ConditionRequired("skill_file_count_exceeded:" + str(MAX_SKILL_FILES))
    _validate_files(files)
    budget = payload_budget()
    if len(json.dumps(files, ensure_ascii=False).encode("utf-8")) > budget:
        raise ConditionRequired("skill_payload_too_large:" + str(budget))
    if operation_command != "create-digital-employee-skill":
        # Update submits exactly the listed files as this request's changes;
        # the pre-read preserves metadata, not file membership. Frontmatter checks
        # apply to create only.
        return
    entry = next((item for item in files if item["name"] == "SKILL.md"), None)
    if entry is None:
        raise ValueError("SKILL.md is required when creating a skill")
    fields = _parse_frontmatter(entry["content"])
    if fields is None:
        raise ValueError("SKILL.md frontmatter required")
    name = fields.get("name", "")
    description = fields.get("description", "")
    if not name or not description:
        raise ValueError("SKILL.md name and description required")
    if name != parameters.get("skillName"):
        raise ValueError("SKILL.md name must match skillName")
