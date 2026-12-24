"""Mechanical merge of current configuration plus changes; no cloud queries."""
from copy import deepcopy

MERGE_RULES = {
    "resources": {
        "update-mcp-service": {"required_body": ["connection", "network", "tools", "enable"],
                               "clearable": []},
        "update-satellite-extension": {"clearable": []},
        "update-digital-employee": {"clearable": []},
        "update-digital-employee-skill": {"clearable": []},
        "update-satellite": {"clearable": []},
    },
    "missions": {
        "update-mission": {"clearable": []},
    },
}


def _merge_object(current, changes, rules, path):
    result = deepcopy(current)
    for key, value in changes.items():
        here = path + [key]
        if value is None:
            if ".".join(here) not in rules.get("clearable", []):
                raise ValueError("field " + ".".join(here) + " is not verified clearable; omit it to keep it")
            result[key] = None
            continue
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_object(result[key], value, rules, here)
        else:
            result[key] = deepcopy(value)
    return result


def merge_configuration(current, changes, rules):
    """Objects merge recursively; arrays replace wholesale; omitted fields stay.

    Inputs are never modified. Explicit null clears only fields the interface
    has verified as clearable; omission never means deletion.
    """
    if not isinstance(current, dict) or not isinstance(changes, dict):
        raise ValueError("current and changes must be objects")
    return _merge_object(current, changes, rules or {}, [])