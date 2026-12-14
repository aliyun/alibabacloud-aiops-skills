#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Draft 2020-12 JSON Schema 的最小子集校验器。

本机 python3(3.9) 没有 jsonschema 包，而 skill 需要可移植、不引入运行时依赖，
所以自己实现两份 Schema 用到的关键字：type / enum / const / properties / required /
additionalProperties / items / minItems / maxItems / uniqueItems / minLength /
minimum / maximum / pattern / $ref(本地指针) / allOf / anyOf / oneOf / not / if-then-else。

未实现的关键字会被显式报出来，不静默放过。
"""

import json
import re

UNSUPPORTED = frozenset([
    "prefixItems", "contains", "propertyNames", "patternProperties",
    "dependentRequired", "dependentSchemas", "$dynamicRef", "unevaluatedProperties",
    "contentMediaType", "multipleOf", "exclusiveMinimum", "exclusiveMaximum",
    "minContains", "maxContains", "minProperties", "maxProperties",
])

TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


def _resolve(root, ref):
    if not ref.startswith("#"):
        raise ValueError("only local $ref supported, got %r" % ref)
    node = root
    for part in ref[1:].split("/"):
        if part in ("", "#"):
            continue
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            node = node[int(part)]
        else:
            if part not in node:
                raise ValueError("unresolvable $ref %r (missing %r)" % (ref, part))
            node = node[part]
    return node


def _check_type(value, expected):
    if isinstance(expected, str):
        expected = [expected]
    return any(TYPE_CHECKS[t](value) for t in expected if t in TYPE_CHECKS)


def validate(instance, schema, root=None, path="$", errors=None, unsupported=None):
    """返回 (errors, unsupported)；两个都是字符串列表，空列表代表通过。"""
    root = schema if root is None else root
    errors = [] if errors is None else errors
    unsupported = [] if unsupported is None else unsupported

    if not isinstance(schema, dict):
        return errors, unsupported
    if schema == {}:
        return errors, unsupported

    for key in schema:
        if key in UNSUPPORTED:
            unsupported.append("%s: keyword %s is not implemented; this object was not fully validated" % (path, key))

    if "$ref" in schema:
        sub = dict(schema)
        ref = sub.pop("$ref")
        try:
            target = _resolve(root, ref)
        except (ValueError, KeyError, IndexError) as exc:
            errors.append("%s: %s" % (path, exc))
            return errors, unsupported
        merged = dict(target)
        merged.update(sub)
        return validate(instance, merged, root, path, errors, unsupported)

    if "type" in schema and not _check_type(instance, schema["type"]):
        errors.append("%s: type should be %s, actual %s" % (path, schema["type"], type(instance).__name__))
        return errors, unsupported

    if "const" in schema and instance != schema["const"]:
        errors.append("%s: should be constant %r, actual %r" % (path, schema["const"], instance))
    if "enum" in schema and instance not in schema["enum"]:
        errors.append("%s: value %r is not in enum %r" % (path, instance, schema["enum"]))

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append("%s: string length %d < minLength %d" % (path, len(instance), schema["minLength"]))
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append("%s: string length %d > maxLength %d" % (path, len(instance), schema["maxLength"]))
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append("%s: %r does not match pattern %r" % (path, instance, schema["pattern"]))

    if isinstance(instance, bool):
        pass
    elif isinstance(instance, (int, float)):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append("%s: %s < minimum %s" % (path, instance, schema["minimum"]))
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append("%s: %s > maximum %s" % (path, instance, schema["maximum"]))

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append("%s: item count %d < minItems %d" % (path, len(instance), schema["minItems"]))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append("%s: item count %d > maxItems %d" % (path, len(instance), schema["maxItems"]))
        if schema.get("uniqueItems"):
            seen = []
            for item in instance:
                key = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
                if key in seen:
                    errors.append("%s: uniqueItems violation, duplicate item %s" % (path, key))
                    break
                seen.append(key)
        if "items" in schema and isinstance(schema["items"], dict):
            for i, item in enumerate(instance):
                validate(item, schema["items"], root, "%s[%d]" % (path, i), errors, unsupported)

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append("%s: missing required field %r" % (path, key))
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:
                validate(value, props[key], root, "%s.%s" % (path, key), errors, unsupported)
            elif schema.get("additionalProperties") is False:
                errors.append("%s: undeclared field %r present (additionalProperties=false)" % (path, key))
            elif isinstance(schema.get("additionalProperties"), dict):
                validate(value, schema["additionalProperties"], root,
                         "%s.%s" % (path, key), errors, unsupported)

    for combiner in ("allOf", "anyOf", "oneOf"):
        if combiner in schema:
            branches = schema[combiner]
            outcomes = []
            for i, sub in enumerate(branches):
                sub_errors, _ = validate(instance, sub, root, path, [], [])
                outcomes.append(sub_errors)
            if combiner == "allOf":
                for sub_errors in outcomes:
                    errors.extend(sub_errors)
            elif combiner == "anyOf":
                if not any(len(o) == 0 for o in outcomes):
                    detail = " | ".join("; ".join(o[:3]) for o in outcomes)
                    errors.append("%s: does not satisfy any anyOf branch (%s)" % (path, detail))
            else:
                matched = sum(1 for o in outcomes if not o)
                if matched != 1:
                    errors.append("%s: oneOf should match exactly 1 branch, actually matched %d" % (path, matched))

    if "not" in schema:
        sub_errors, _ = validate(instance, schema["not"], root, path, [], [])
        if not sub_errors:
            errors.append("%s: should not satisfy the not branch" % path)

    if "if" in schema:
        if_errors, _ = validate(instance, schema["if"], root, path, [], [])
        branch = "then" if not if_errors else "else"
        if branch in schema:
            validate(instance, schema[branch], root, path, errors, unsupported)

    return errors, unsupported


def load(path):
    with open(path) as handle:
        return json.load(handle)
