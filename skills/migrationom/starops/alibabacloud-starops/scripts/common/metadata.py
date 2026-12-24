"""Read current CLI help metadata; validate parameters and render help."""
import json
import math
import re

_HELP_CACHE = {}
REDACTED = "[REDACTED]"


class ConditionRequired(Exception):
    def __init__(self, condition, details=None):
        self.condition = condition
        self.details = details
        super().__init__(condition)


def clear_cache():
    _HELP_CACHE.clear()


def _fetch_help(argv, runner, command):
    raw = runner.run(argv)
    if raw.returncode == -2:
        raise ConditionRequired("cli_unavailable")
    if raw.timed_out:
        raise ConditionRequired("metadata_timeout:" + command)
    if raw.returncode:
        unavailable = False
        for text in (raw.stdout, raw.stderr):
            try:
                error = json.loads(text)
            except (ValueError, TypeError):
                error = {}
            if isinstance(error, dict):
                nested = error.get("error")
                if isinstance(nested, dict) and nested.get("code") in ("UNKNOWN_API", "UNKNOWN_COMMAND"):
                    unavailable = True
            lowered = (text or "").lower()
            if any(part in lowered for part in ("unknown api command", "unknown command",
                                               "command unavailable", "not a valid command",
                                               "no such command")):
                unavailable = True
        condition = "command_unavailable:" if unavailable else "metadata_failed:"
        raise ConditionRequired(condition + command)
    try:
        data = json.loads(raw.stdout)
    except (ValueError, TypeError):
        raise ConditionRequired("metadata_unavailable:" + command) from None
    if not isinstance(data, dict) or not isinstance(data.get("parameters"), list):
        raise ConditionRequired("metadata_unavailable:" + command)
    return data


def describe(operation, runner):
    """Fetch one command's machine-readable help; cached for this process."""
    service = operation["service"]
    command = operation["command"]
    version = operation.get("api_version", "")
    key = (service, command, version)
    if key in _HELP_CACHE:
        return _HELP_CACHE[key]
    argv = ["aliyun", service, command, "--help", "--cli-output", "json"]
    if version:
        argv.extend(["--api-version", version])
    data = _fetch_help(argv, runner, command)
    if isinstance(data.get("result"), dict) and data["result"].get("truncated"):
        data = _fetch_help(argv + ["--cli-section", "request"], runner, command)
        if isinstance(data.get("result"), dict) and data["result"].get("truncated"):
            raise ConditionRequired("metadata_truncated:" + command)
    _HELP_CACHE[key] = data
    return data


def parameters(operation, runner):
    data = describe(operation, runner)
    result = {}
    for parameter in data["parameters"]:
        name = parameter.get("rawName")
        if isinstance(name, str) and name:
            result[name] = parameter
    return result


def flag_for(parameter):
    for option in parameter.get("options", []):
        if isinstance(option, str) and option.startswith("--"):
            return option
    name = parameter.get("name")
    if isinstance(name, str) and name:
        return "--" + name
    raise ConditionRequired("parameter_flag_unavailable:" + str(parameter.get("rawName")))


def _reject_constant(text):
    raise ValueError("non-finite JSON number is not accepted: " + text)


def parse_value(text, parameter):
    kind = parameter.get("type", "string")
    if kind == "boolean":
        if text == "true":
            return True
        if text == "false":
            return False
        raise ValueError("boolean parameter accepts true or false")
    if kind == "integer":
        if not re.fullmatch(r"-?[0-9]+", text):
            raise ValueError("integer parameter requires digits")
        return int(text)
    if kind == "number":
        try:
            value = float(text)
        except ValueError:
            raise ValueError("number parameter requires a numeric value") from None
        if not math.isfinite(value):
            raise ValueError("number parameter must be finite")
        return value
    if kind in ("object", "array", "map", "any"):
        try:
            value = json.loads(text, parse_constant=_reject_constant)
        except (ValueError, TypeError):
            raise ValueError("parameter requires a valid JSON value") from None
        if kind == "object" and not isinstance(value, dict):
            raise ValueError("parameter requires a JSON object")
        if kind == "array" and not isinstance(value, list):
            raise ValueError("parameter requires a JSON array")
        return value
    return text


def check_type(name, value, parameter):
    kind = parameter.get("type", "string")
    if kind == "boolean" and type(value) is not bool:
        raise ValueError("parameter " + name + " must be a boolean")
    if kind == "integer" and (type(value) is not int):
        raise ValueError("parameter " + name + " must be an integer")
    if kind == "number" and type(value) not in (int, float):
        raise ValueError("parameter " + name + " must be a number")
    if kind == "object" and not isinstance(value, dict):
        raise ValueError("parameter " + name + " must be an object")
    if kind in ("array",) and not isinstance(value, list):
        raise ValueError("parameter " + name + " must be an array")
    if kind == "map" and not isinstance(value, dict):
        raise ValueError("parameter " + name + " must be an object")
    if kind == "string" and not isinstance(value, str):
        raise ValueError("parameter " + name + " must be a string")


def validate(parameters, schema):
    unknown = set(parameters) - set(schema)
    if unknown:
        raise ValueError("unknown parameter(s): " + ", ".join(sorted(unknown)))
    missing = [name for name, parameter in schema.items()
               if parameter.get("required") and name not in parameters]
    if missing:
        raise ValueError("missing required parameter(s): " + ", ".join(sorted(missing)))
    for name, value in parameters.items():
        check_type(name, value, schema[name])


def _fields_of(parameter):
    fields = parameter.get("fields")
    if isinstance(fields, list):
        return {item["rawName"]: item for item in fields
                if isinstance(item, dict) and item.get("rawName")}
    if isinstance(fields, dict):
        return fields
    return {}


def validate_nested(parameters, schema, sensitive_paths=()):
    """Recursive type/shape checks against help metadata.

    Declared sensitive subtrees may hold redacted placeholders or credential
    content; parameters without field metadata are only type-checked at top level.
    """
    split = [path.split(".") for path in sensitive_paths]

    def at_or_below(path):
        return any(len(path) >= len(s) and path[:len(s)] == s for s in split)

    def touches_sensitive(path):
        return any(path[:len(s)] == s[:len(path)] for s in split)

    def check(name, value, parameter, trail):
        path = trail + [name]
        if isinstance(value, str) and value == REDACTED and touches_sensitive(path):
            return
        check_type(name, value, parameter)
        kind = parameter.get("type", "string")
        if kind == "number" and isinstance(value, float) and not math.isfinite(value):
            raise ValueError("parameter " + ".".join(path) + " must be finite")
        if kind == "object" and isinstance(value, dict):
            fields = _fields_of(parameter)
            if not fields:
                return
            for key, item in value.items():
                if key in fields:
                    check(key, item, fields[key], path)
                elif not at_or_below(path + [key]):
                    raise ValueError("unknown nested parameter: " + ".".join(path + [key]))
            if not at_or_below(path):
                for key, field in fields.items():
                    if field.get("required") and key not in value:
                        raise ValueError("missing required nested parameter: "
                                         + ".".join(path + [key]))
        elif kind == "array" and isinstance(value, list):
            element = parameter.get("element")
            if isinstance(element, dict):
                for index, item in enumerate(value):
                    check("{}[{}]".format(name, index), item, element, trail)
        elif kind == "map" and isinstance(value, dict):
            value_schema = parameter.get("value")
            if isinstance(value_schema, dict) and value_schema.get("type") not in (None, "any"):
                for key, item in value.items():
                    check(key, item, value_schema, path)

    for name, value in parameters.items():
        check(name, value, schema[name], [])


def help_text(operation, schema):
    lines = ["API parameters (from local Aliyun CLI help):"]
    for name in sorted(schema):
        parameter = schema[name]
        mark = "required" if parameter.get("required") else "optional"
        lines.append("  {}  {}  {}  {}".format(
            flag_for(parameter), name, parameter.get("type", "string"), mark))
        description = (parameter.get("help") or parameter.get("description") or "").strip().splitlines()
        lines.extend("      " + line for line in description)

    def nested_fields(parameter, path):
        for name, field in _fields_of(parameter).items():
            if not isinstance(field, dict):
                continue
            child = path + "." + name
            yield child, field
            yield from nested_fields(field, child)
        if parameter.get("type") == "array" and isinstance(parameter.get("element"), dict):
            yield from nested_fields(parameter["element"], path + "[]")
        if parameter.get("type") == "map" and isinstance(parameter.get("value"), dict):
            yield from nested_fields(parameter["value"], path + ".<key>")

    nested = [(path, field) for name, parameter in schema.items()
              for path, field in nested_fields(parameter, name)]
    if nested:
        lines.append("Nested JSON fields (inside objects or arrays):")
        for path, field in nested:
            mark = "required" if field.get("required") else "optional"
            lines.append("  {}  {}  {}".format(path, field.get("type", "string"), mark))
            description = (field.get("help") or field.get("description") or "").strip().splitlines()
            lines.extend("      " + line for line in description)
    if not schema:
        lines.append("  (no business parameters)")
    return "\n".join(lines)
