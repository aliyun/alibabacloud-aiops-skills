#!/usr/bin/env python3
"""One allowlisted, read-only WAF RPC query; no CLI-profile credential inference."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re

CONTRACTS = Path(__file__).resolve().parent.parent / "references" / "api_contracts.json"
MANIFEST = Path(__file__).resolve().parent.parent / "references" / "manifest.json"
STDOUT_LIMIT = 65536
INPUT_LIMIT = 1048576


class ReadError(Exception):
    def __init__(self, code, request_id=None):
        self.code, self.request_id = code, request_id
        super().__init__(code)


def safe_identifier(value, default=None):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value) else default


def error_result(error):
    data = getattr(error, "data", None)
    data = data if isinstance(data, dict) else {}
    fallback = "DependencyMissing" if isinstance(error, ImportError) else "ReadFailed"
    if isinstance(error, KeyboardInterrupt):
        fallback = "Interrupted"
    result = {"ok": False, "code": safe_identifier(getattr(error, "code", None), fallback),
              "type": safe_identifier(type(error).__name__, "Error"),
              "request_id": safe_identifier(getattr(error, "request_id", None) or data.get("RequestId"))}
    if result["code"] == "OutputRequired":
        result["hint"] = "Result exceeds stdout limit; use --output FILE."
    return result


def json_text(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReadError("InvalidJson")
        result[key] = value
    return result


def invalid_constant(value):
    raise ReadError("InvalidJson")


def load_json(path):
    try:
        with Path(path).open("rb") as handle:
            data = handle.read(INPUT_LIMIT + 1)
        if len(data) > INPUT_LIMIT:
            raise ReadError("InputTooLarge")
        value = json.loads(data, object_pairs_hook=unique_object, parse_constant=invalid_constant)
        json_text(value)  # Also reject numeric overflow (e.g. 1e999) inside arrays.
        return value
    except (ValueError, UnicodeError) as error:
        raise ReadError("InvalidJson") from error


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ReadError("InvalidArguments")


def parse_args(argv):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--api-version", required=True, choices=("2019-09-10", "2021-10-01"))
    parser.add_argument("--api", required=True)
    parser.add_argument("--region", required=True, choices=("cn-hangzhou", "ap-southeast-1"))
    parser.add_argument("--params-file", required=True)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--all-pages", action="store_true", help="Require coverage from the first page/token")
    parser.add_argument("--max-pages", type=int, default=1000)
    parser.add_argument("--output", help="New private JSON file; parents must exist; stdout limit is 64 KiB")
    parser.add_argument("--dry-run", action="store_true", help="Output request design only; no SDK or network")
    return parser.parse_args(argv)


def skill_identity():
    manifest = load_json(MANIFEST)
    if not isinstance(manifest, dict):
        raise ReadError("InvalidManifest")
    name, version = manifest.get("name"), manifest.get("version")
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9-]{1,64}", name)
            or not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version)):
        raise ReadError("InvalidManifest")
    return name, version


def prepare(args):
    if not re.fullmatch(r"[0-9a-f]{32}", args.session_id) or args.max_pages <= 0:
        raise ReadError("InvalidArguments")
    skill_name, skill_version = skill_identity()
    contract = load_json(CONTRACTS).get(args.api_version, {}).get(args.api)
    if not contract or not args.api.startswith("Describe"):
        raise ReadError("ApiNotAllowed")
    query = load_json(args.params_file)
    schema = contract["parameters"]
    if not isinstance(query, dict) or set(query) - set(schema):
        raise ReadError("InvalidParameters")
    for name, spec in schema.items():
        if name not in query:
            if spec["required"]:
                raise ReadError("MissingParameter")
            continue
        value = query[name]
        if type(value) is not {"string": str, "integer": int, "array": list}.get(spec["type"]):
            raise ReadError("InvalidParameterType")
        if spec["required"] and isinstance(value, str) and not value.strip():
            raise ReadError("MissingParameter")
        if name in ("PageNumber", "PageSize", "MaxResults") and value <= 0:
            raise ReadError("InvalidPagination")
        if name == "MaxResults" and value > 500:
            raise ReadError("InvalidPagination")
    if query.get("RegionId", args.region) != args.region:
        raise ReadError("RegionMismatch")
    query["RegionId"] = args.region
    pagination = contract["pagination"]
    if pagination:
        if pagination[0] == "page":
            query.setdefault("PageNumber", 1)
            query.setdefault("PageSize", 20)
        else:
            query.setdefault("MaxResults", 100)
        if args.all_pages and (query.get("PageNumber", 1) != 1 or query.get("NextToken")):
            raise ReadError("IncompleteStartingPoint")
    return {"ok": True, "dry_run": args.dry_run, "api_version": args.api_version,
            "api": args.api, "region": args.region, "skill_version": skill_version,
            "parameters": query,
            "skill_name": skill_name, "skill_version": skill_version,
            "endpoint": "wafopenapi." + args.region + ".aliyuncs.com",
            "user_agent": ("AlibabaCloud-Agent-Skills/" + skill_name + "/" + args.session_id
                           + " skill-version/" + skill_version),
            "request": {"action": args.api, "version": args.api_version, "protocol": "HTTPS",
                        "pathname": "/", "method": contract["method"], "auth_type": "AK",
                        "style": "RPC", "req_body_type": "formData", "body_type": "json"},
            "pagination": pagination, "ram_actions": contract["ram_actions"], "source": contract["source"],
            "response_fields": contract["response_fields"], "response_lists": contract.get("response_lists", {}),
            "item_type": contract.get("item_type"), "item_identity": contract.get("item_identity", []),
            "all_pages": args.all_pages, "max_pages": args.max_pages,
            "complete_scope": "this_api_query_only_not_all_waf"}


def sdk_transport(plan):
    # Reached only after complete local validation. Uses the SDK's default credential chain.
    from alibabacloud_tea_openapi.client import Client as OpenApiClient
    from alibabacloud_tea_openapi.models import Config, Params, OpenApiRequest
    from alibabacloud_credentials.client import Client as CredentialClient
    from alibabacloud_openapi_util.client import Client as OpenApiUtilClient
    from alibabacloud_tea_util.models import RuntimeOptions

    client = OpenApiClient(Config(credential=CredentialClient(), endpoint=plan["endpoint"],
                                  user_agent=plan["user_agent"]))
    params = Params(**plan["request"])
    runtime = RuntimeOptions(autoretry=False, connect_timeout=5000, read_timeout=30000)

    def call(query):
        request = OpenApiRequest(query=OpenApiUtilClient.query(query))
        return client.call_api(params, request, runtime)
    return call


def response_body(response, result):
    if not isinstance(response, dict) or "body" not in response:
        raise ReadError("InvalidSdkResponse")
    body = response["body"]
    try:
        json_text(body)
    except (TypeError, ValueError):
        raise ReadError("InvalidBody") from None
    result["pages"].append(body)  # Preserve JSON bodies even when validation subsequently fails.
    request_id = body.get("RequestId") if isinstance(body, dict) else None
    status = response.get("statusCode")
    if type(status) is not int:
        raise ReadError("InvalidSdkResponse", request_id)
    if not 200 <= status < 300:
        code = safe_identifier(body.get("Code")) if isinstance(body, dict) else None
        raise ReadError(code or "HttpError", request_id)
    if not isinstance(body, dict) or not body:
        raise ReadError("InvalidBody", request_id)
    if body.get("Success") is False or body.get("Code") not in (None, "Success", "200", 200):
        raise ReadError(safe_identifier(body.get("Code"), "ApiError"), request_id)
    if not set(body) - {"RequestId", "Code", "Message", "Success"}:
        raise ReadError("InvalidBody", request_id)
    return body


def validate_fields(plan, body):
    fields = plan["response_fields"]
    if not (set(body) & set(fields)) - {"RequestId"}:
        raise ReadError("InvalidResponseFields", body.get("RequestId"))
    types = {"string": str, "integer": int, "array": list, "object": dict, "boolean": bool}
    for key in set(fields) & set(body):
        if type(body[key]) is not types.get(fields[key]):
            raise ReadError("InvalidResponseFields", body.get("RequestId"))
    for key, spec in plan["response_lists"].items():
        if key not in body:
            raise ReadError("InvalidResponseList", body.get("RequestId"))
        item_plan = {"item_type": spec["type"], "item_identity": spec["identity"]}
        identities = {item_identity(item_plan, item) for item in body[key]}
        if len(identities) != len(body[key]):
            raise ReadError("RepeatedItem", body.get("RequestId"))


def item_identity(plan, item):
    if plan["item_type"] == "string":
        if not isinstance(item, str) or not item:
            raise ReadError("InvalidResponseItem")
        return json_text(item)
    if not isinstance(item, dict):
        raise ReadError("InvalidResponseItem")
    keys = plan["item_identity"]
    if not keys or any(k not in item or type(item[k]) not in (str, int) or item[k] == "" for k in keys):
        raise ReadError("MissingItemIdentity")
    return json_text([str(item[k]) for k in keys])


def collect(plan, transport, result):
    query = dict(plan["parameters"])
    pagination = plan["pagination"]
    from_start = query.get("PageNumber", 1) == 1 and not query.get("NextToken")
    seen_tokens = {query["NextToken"]} if query.get("NextToken") else set()
    seen_pages, seen_items, received, total = set(), set(), 0, None
    for _ in range(plan["max_pages"]):
        result["request_count"] += 1
        result["page_parameters"].append(dict(query))
        body = response_body(transport(dict(query)), result)
        request_id = body.get("RequestId")
        if not pagination:
            validate_fields(plan, body)
            if plan["api"] == "DescribePauseProtectionStatus":
                value = body.get("PauseStatus")
                if type(value) is not int or value not in (0, 1):
                    raise ReadError("InvalidPauseStatus", request_id)
                if not safe_identifier(request_id):
                    raise ReadError("InvalidRequestId")
                result["pause_status"] = {
                    "scope": "instance", "instance_id": query["InstanceId"], "region": plan["region"],
                    "value": value, "state": "paused" if value == 1 else "not_paused",
                    "request_id": request_id}
            result["complete"] = True
            return
        mode, key = pagination
        items = body.get(key)
        current_total = body.get("TotalCount")
        # Observed WAF3 empty lists: preserve raw bodies, normalize only local items.
        if (plan["api_version"] == "2021-10-01"
                and (plan["api"], key) in (("DescribeDefenseRules", "Rules"),
                                           ("DescribeDefenseTemplates", "Templates"))
                and mode == "page" and key not in body
                and result["request_count"] == 1 and query.get("PageNumber") == 1
                and received == 0 and "NextToken" not in body and not query.get("NextToken")
                and safe_identifier(request_id) and type(current_total) is int and current_total == 0):
            items = []
        if not isinstance(items, list):
            raise ReadError("InvalidResponseList", request_id)
        if (mode == "page" or current_total is not None) and (type(current_total) is not int or current_total < 0):
            raise ReadError("InvalidTotalCount", request_id)
        if result["request_count"] == 1:
            total = current_total
        elif current_total != total:
            raise ReadError("TotalCountChanged", request_id)
        validate_fields(plan, body)
        if items:
            encoded = sorted(map(json_text, items))
            fingerprint = hashlib.sha256(json_text(encoded).encode()).digest()
            if fingerprint in seen_pages:
                raise ReadError("RepeatedPage", request_id)
            seen_pages.add(fingerprint)
            identities = {item_identity(plan, item) for item in items}
            if seen_items & identities or len(identities) != len(items):
                raise ReadError("RepeatedItem", request_id)
            seen_items.update(identities)
        received += len(items)
        if total is not None and received > total:
            raise ReadError("TotalCountMismatch", request_id)
        if not items and total is not None and received < total:
            raise ReadError("EmptyPage", request_id)
        size = query["PageSize" if mode == "page" else "MaxResults"]
        if len(items) > size:
            raise ReadError("PageSizeExceeded", request_id)
        if mode == "token":
            token = body.get("NextToken")
            if token is not None and not isinstance(token, str):
                raise ReadError("InvalidNextToken", request_id)
            more = bool(token)
            if more:
                if token in seen_tokens:
                    raise ReadError("TokenLoop", request_id)
                seen_tokens.add(token)
                query["NextToken"] = token
            elif total is not None and received != total:
                raise ReadError("TotalCountMismatch", request_id)
        else:
            more = received < total
            query["PageNumber"] += 1
        if more and not items:
            raise ReadError("EmptyPage", request_id)
        if not more:
            result["complete"] = from_start
            return
        if not plan["all_pages"]:
            return
    raise ReadError("MaxPagesExceeded", request_id)


def emit(value):
    text = json_text(value)
    if len(text.encode("utf-8")) > STDOUT_LIMIT:
        raise ReadError("OutputRequired")
    print(text)


def main(argv=None, transport_factory=None):
    output = None
    try:
        args = parse_args(argv)
        plan = prepare(args)
        if args.output:
            # O_EXCL rejects existing files and symlinks atomically; no mkdir or clobber.
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            output = os.fdopen(os.open(args.output, flags, 0o600), "w", encoding="utf-8")
        result = plan
        if not args.dry_run:
            result = {**plan, "pages": [], "page_parameters": [], "complete": False, "request_count": 0}
            try:
                transport = (transport_factory or sdk_transport)(plan)
                collect(plan, transport, result)
            except (Exception, KeyboardInterrupt) as error:
                result.update(ok=False, complete=False, error=error_result(error))
        if output is not None:
            output.write(json_text(result) + "\n")
            output.flush()
            os.fsync(output.fileno())
            output.close()
            output = None
        if not result["ok"]:
            emit(result["error"])
            return 1
        if args.output:
            keys = ("ok", "dry_run", "api_version", "api", "region", "complete", "request_count")
            emit({key: result[key] for key in keys if key in result})
        else:
            emit(result)
        return 0
    except (Exception, KeyboardInterrupt) as error:
        emit(error_result(error))
        return 1
    finally:
        if output is not None:
            with contextlib.suppress(OSError):
                output.close()


if __name__ == "__main__":
    raise SystemExit(main())
