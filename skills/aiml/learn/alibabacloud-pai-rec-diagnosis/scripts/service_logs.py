#!/usr/bin/env python3
"""Fetch PAI-EAS log pages and report module latency statistics."""

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


MANIFEST_PATH = Path(__file__).resolve().parents[1] / "references" / "manifest.json"
PAGE_SIZE = 500
MAX_PAGES = 1000
BEIJING = timezone(timedelta(hours=8))
FIELD_PATTERN = re.compile(r'(?:^|\s)([A-Za-z_]\w*)=("(?:\\.|[^"\\])*"|.*?)(?=\s+[A-Za-z_]\w*=|$)')
TAB_FIELD_PATTERN = re.compile(r'(?:^|\t)([A-Za-z_]\w*)=([^\t\r\n]*)')
TIMESTAMP_PATTERN = re.compile(r'^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]')
LEVEL_PATTERN = re.compile(r'(?:^|\s)\[?(DEBUG|INFO|WARN|WARNING|ERROR|FATAL)\]?(?:\s|$)', re.IGNORECASE)
NUMBER_PATTERN = re.compile(r'(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?')
SECRET_PATTERN = re.compile(r'''(?i)\b([\w]*(?:password|accesskey|accesssecret|accessid|secretkey|token|secret)[\w]*|authorization)["']?\s*[:=]\s*(?:["'][^"']*["']|[^\s,;}]+)''')
DSN_PATTERN = re.compile(r'((?:postgres|mysql|redis|https?)://)[^\s]*@', re.IGNORECASE)


class LogError(Exception):
    pass


def time_window(value, minutes):
    try:
        if minutes <= 0 or not re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', value):
            raise ValueError
        center = datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=BEIJING)
        start, end = center - timedelta(minutes=minutes), center + timedelta(minutes=minutes)
        start_utc, end_utc = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise LogError("Use Beijing time YYYY-MM-DD HH:mm and a positive minute range.") from None
    return {
        "start_beijing": start.strftime("%Y-%m-%d %H:%M:%S"),
        "end_beijing": end.strftime("%Y-%m-%d %H:%M:%S"),
        "start_utc": start_utc.strftime("%Y-%m-%d %H:%M:%S"),
        "end_utc": end_utc.strftime("%Y-%m-%d %H:%M:%S"),
    }


def fields_from_log(line):
    pattern = TAB_FIELD_PATTERN if "\t" in line else FIELD_PATTERN
    fields = {}
    for match in pattern.finditer(line.rstrip()):
        value = match[2].strip()
        if value.startswith('"') and value.endswith('"'):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        if match[1] in ("requestId", "request_id"):
            value = value.split(",", 1)[0]
        fields[match[1]] = value
    return fields


def log_timestamp(line):
    match = TIMESTAMP_PATTERN.match(line)
    if match:
        try:
            return datetime.strptime(match[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
        except ValueError:
            pass
    return None


def cost_value(value):
    if not NUMBER_PATTERN.fullmatch(value):
        return None
    try:
        number = Decimal(value)
        return number if math.isfinite(float(number)) else None
    except (InvalidOperation, ValueError, OverflowError):
        return None


def json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def latency_statistics(costs):
    costs = sorted(costs)
    size = len(costs)
    return {
        "sample_count": size,
        "mean_ms": json_number(sum(costs, Decimal(0)) / size),
        "p50_ms": json_number(costs[(size * 50 + 99) // 100 - 1]),
        "p95_ms": json_number(costs[(size * 95 + 99) // 100 - 1]),
        "p99_ms": json_number(costs[(size * 99 + 99) // 100 - 1]),
        "max_ms": json_number(costs[-1]),
    }


def analyze_logs(logs, include_errors=False):
    groups = defaultdict(list)
    request_groups = defaultdict(list)
    errors = {}
    samples = []
    request_ids = set()
    invalid_cost_count = ungrouped_cost_count = missing_request_id_count = 0
    for index, line in enumerate(logs, 1):
        fields = fields_from_log(line)
        request_id = fields.get("requestId") or fields.get("request_id")
        if request_id:
            request_ids.add(request_id)
        level_match = LEVEL_PATTERN.search(line)
        level = fields.get("level") or (level_match[1] if level_match else "")
        if include_errors and level.upper() == "ERROR":
            message = fields.get("error") or fields.get("err") or fields.get("msg") or fields.get("message")
            if not message:
                message = FIELD_PATTERN.sub("", line)
                message = re.sub(r'^\s*\[?\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?\]?\s*', '', message)
                message = re.sub(r'\s+', ' ', message).strip()
            key = (fields.get("module"), fields.get("name"), fields.get("pipeline"), message)
            group = errors.setdefault(key, {
                "module": key[0], "name": key[1], "pipeline": key[2], "message": message,
                "count": 0, "request_ids": [], "samples": [],
            })
            group["count"] += 1
            if request_id and request_id not in group["request_ids"] and len(group["request_ids"]) < 5:
                group["request_ids"].append(request_id)
            if len(group["samples"]) < 3:
                group["samples"].append({"line_number": index, "log": line})
        if "cost" not in fields:
            continue
        cost = cost_value(fields["cost"])
        if cost is None:
            invalid_cost_count += 1
            continue
        count = fields.get("count", "")
        sample = {
            "line_number": index, "request_id": request_id,
            "module": fields.get("module") or None, "name": fields.get("name") or None,
            "pipeline": fields.get("pipeline") or None,
            "event": fields.get("event"), "uri": fields.get("uri"),
            "count": int(count) if count.isdecimal() else None,
            "cost_ms": json_number(cost), "log": line,
        }
        is_request_end = not sample["module"] and request_id and sample["event"] == "end" and sample["uri"]
        sample["kind"] = "request_total" if is_request_end else "module" if sample["module"] else "unclassified"
        samples.append((cost, sample))
        if not request_id:
            missing_request_id_count += 1
        if is_request_end:
            request_groups[sample["uri"]].append((cost, request_id))
        elif sample["module"]:
            groups[(sample["module"], sample["name"], sample["pipeline"])].append(cost)
        else:
            ungrouped_cost_count += 1
    modules = []
    for (module, name, pipeline), costs in groups.items():
        modules.append({"module": module, "name": name, "pipeline": pipeline, **latency_statistics(costs)})
    modules.sort(key=lambda group: (-group["p99_ms"], -group["max_ms"], group["module"], group["name"] or "", group["pipeline"] or ""))
    requests = []
    for uri, values in request_groups.items():
        requests.append({"uri": uri, "request_id_count": len(set(request_id for _, request_id in values)), **latency_statistics([cost for cost, _ in values])})
    requests.sort(key=lambda group: (-group["p99_ms"], group["uri"]))
    top_logs = [sample for _, sample in sorted(samples, key=lambda sample: sample[0], reverse=True)[:5]]
    report = {
        "log_count": len(logs), "request_id_count": len(request_ids),
        "cost_sample_count": len(samples), "invalid_cost_count": invalid_cost_count,
        "ungrouped_cost_count": ungrouped_cost_count,
        "missing_request_id_count": missing_request_id_count,
        "percentile_method": "nearest-rank", "modules": modules,
        "requests": requests,
        "request_latency_scope": "Recorded controller event=end logs only; early returns and missing end logs are not included.",
        "top_logs": top_logs,
        "top_request_ids": list(dict.fromkeys(log["request_id"] for log in top_logs if log["request_id"])),
    }
    if include_errors:
        report["errors"] = sorted(errors.values(), key=lambda group: (-group["count"], group["module"] or "", group["name"] or "", group["message"]))
        report["error_count"] = sum(group["count"] for group in errors.values())
    return report


def sanitize_report(value):
    if isinstance(value, dict):
        return {key: sanitize_report(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_report(item) for item in value]
    if isinstance(value, str):
        return DSN_PATTERN.sub(r"\1***REDACTED***@", SECRET_PATTERN.sub(r"\1=***REDACTED***", value))
    return value


def run_page(command, directory, page):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LogError(f"Aliyun CLI could not run: {type(error).__name__}.") from None
    (directory / f"page-{page}.json").write_text(result.stdout, encoding="utf-8")
    if result.stderr:
        (directory / f"page-{page}.stderr").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        error_file = directory / (f"page-{page}.stderr" if result.stderr else f"page-{page}.json")
        raise LogError(f"Aliyun CLI failed on page {page}; inspect {error_file}.")
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise LogError(f"Aliyun CLI returned invalid JSON on page {page}.") from None
    if not isinstance(response, dict) or not isinstance(response.get("Logs"), list) or not all(isinstance(line, str) for line in response["Logs"]):
        raise LogError(f"Aliyun CLI returned no valid Logs array on page {page}; inspect {directory / f'page-{page}.json'}.")
    return response


def fetch_query(base, keyword, directory):
    directory.mkdir()
    logs, issues = [], []
    expected_count = expected_pages = None
    pages_fetched = 0
    last_call = None
    for page in range(1, MAX_PAGES + 1):
        # DescribeServiceLog allows at most five requests per second.
        if last_call is not None:
            delay = 0.25 - (time.monotonic() - last_call)
            if delay > 0:
                time.sleep(delay)
        last_call = time.monotonic()
        try:
            response = run_page(base + ["--keyword", keyword, "--page-num", str(page)], directory, page)
        except LogError as error:
            if not pages_fetched:
                raise
            issues.append(str(error))
            break
        returned_page = response.get("PageNum")
        if returned_page is not None and (type(returned_page) is not int or returned_page != page):
            issues.append(f"Requested page {page}, received PageNum {returned_page}; stopped without counting that page.")
            break
        logs.extend(response["Logs"])
        pages_fetched += 1
        count, pages = response.get("TotalCount"), response.get("TotalPageNum")
        if returned_page is None or type(count) is not int or count < 0 or type(pages) is not int or pages < 0:
            issues.append("Missing or invalid pagination metadata; cannot establish completeness.")
            break
        if expected_count is None:
            expected_count, expected_pages = count, pages
        elif (count, pages) != (expected_count, expected_pages):
            issues.append("Pagination totals changed during retrieval; cannot establish a stable snapshot.")
            break
        if page >= expected_pages:
            break
        if not response["Logs"]:
            issues.append("An empty page was returned before the reported last page.")
            break
    else:
        issues.append(f"Stopped at the {MAX_PAGES}-page retrieval limit.")
    if expected_count is not None and len(logs) != expected_count:
        issues.append(f"Retrieved {len(logs)} log lines; the API reported {expected_count}.")
    complete = not issues and expected_pages is not None and pages_fetched >= expected_pages
    return logs, {
        "keyword": keyword, "pages_fetched": pages_fetched,
        "api_total_count": expected_count, "pagination_complete": complete,
        "issues": issues, "artifact_dir": str(directory),
    }


def fetch_logs(cluster_id, service_name, session_id, output_dir, query_time=None, minutes=None, request_id=None, include_errors=False, profile=None):
    for name, value in [("cluster-id", cluster_id), ("service-name", service_name)]:
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', value):
            raise LogError(f"Invalid {name}.")
    if not re.fullmatch(r'[0-9a-f]{32}', session_id):
        raise LogError("session-id must be 32 lowercase hexadecimal characters.")
    if bool(query_time) == bool(request_id) or (request_id and minutes is not None):
        raise LogError("Choose a time window or a request ID, never both.")
    if query_time and minutes is None:
        raise LogError("minutes is required for a time-window query.")
    if request_id and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', request_id):
        raise LogError("Invalid request ID.")
    if profile and (profile.startswith("-") or not profile.strip()):
        raise LogError("Invalid profile.")
    window = time_window(query_time, minutes) if query_time else None
    output_dir = Path(output_dir)
    if not output_dir.is_dir():
        raise LogError("output-dir must be an existing per-session work directory.")
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LogError("Cannot read references/manifest.json; restore a valid manifest before cloud calls.") from None
    skill_version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(skill_version, str) or not skill_version.strip():
        raise LogError("references/manifest.json must contain a non-empty string version.")
    directory = Path(tempfile.mkdtemp(prefix="service-logs-", dir=output_dir))
    base = ["aliyun", "eas", "describe-service-log", "--cluster-id", cluster_id,
            "--region", cluster_id, "--service-name", service_name, "--page-size", str(PAGE_SIZE),
            "--user-agent", f"AlibabaCloud-Agent-Skills/alibabacloud-pai-rec-diagnosis/{session_id} skill-version/{skill_version.strip()}"]
    if profile:
        base += ["--profile", profile]
    logs, metadata = fetch_query(base, "cost=" if window else request_id, directory / "cost" if window else directory / "trace")
    queries = [metadata]
    if window and include_errors and metadata["pagination_complete"]:
        try:
            error_logs, error_metadata = fetch_query(base, "ERROR", directory / "error")
            queries.append(error_metadata)
            overlap = Counter(logs)
            for line in error_logs:
                if overlap[line]:
                    overlap[line] -= 1
                else:
                    logs.append(line)
        except LogError as error:
            queries.append({"keyword": "ERROR", "pages_fetched": 0, "api_total_count": None, "pagination_complete": False, "issues": [str(error)]})
    issues = [issue for query in queries for issue in query["issues"]]
    if window and include_errors and len(queries) == 1:
        issues.append("ERROR retrieval was not attempted because the cost query was incomplete.")
    retrieved_log_count = len(logs)
    excluded_outside_window = unknown_timestamp_count = 0
    retained_stamps = []
    if window:
        start = datetime.strptime(window["start_beijing"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
        end = datetime.strptime(window["end_beijing"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
        selected = []
        for line in logs:
            stamp = log_timestamp(line)
            if stamp is None:
                unknown_timestamp_count += 1
            else:
                retained_stamps.append(stamp)
                if start <= stamp <= end:
                    selected.append(line)
                else:
                    excluded_outside_window += 1
        logs = selected
        if unknown_timestamp_count:
            issues.append(f"Excluded {unknown_timestamp_count} lines with no valid EAS Beijing timestamp; their time scope is unknown.")
    (directory / "selected_logs.json").write_text(json.dumps({"Logs": logs}, ensure_ascii=False), encoding="utf-8")
    report = analyze_logs(logs, include_errors)
    report.update({
        "cluster_id": cluster_id, "service_name": service_name,
        "time_window": window, "request_id": request_id,
        "queries": queries, "pages_fetched": sum(query["pages_fetched"] for query in queries),
        "retrieved_log_count": retrieved_log_count,
        "excluded_outside_window": excluded_outside_window,
        "unknown_timestamp_count": unknown_timestamp_count,
        "retained_range_beijing": [min(retained_stamps).strftime("%Y-%m-%d %H:%M:%S"), max(retained_stamps).strftime("%Y-%m-%d %H:%M:%S")] if retained_stamps else None,
        "pagination_complete": all(query["pagination_complete"] for query in queries) and not (window and include_errors and len(queries) == 1),
        "retrieval_complete": not issues,
        "issues": issues,
        "artifact_dir": str(directory), "report_file": str(directory / "report.json"),
        "selected_logs_file": str(directory / "selected_logs.json"),
    })
    report = sanitize_report(report)
    (directory / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    fetch = subparsers.add_parser("fetch", help="Fetch time-window logs or a request trace and analyze them.")
    fetch.add_argument("--cluster-id", required=True)
    fetch.add_argument("--service-name", required=True, help="Resolved PAI-EAS name; pass _pre exactly once for pre-release.")
    fetch.add_argument("--session-id", required=True)
    fetch.add_argument("--output-dir", required=True, type=Path)
    mode = fetch.add_mutually_exclusive_group(required=True)
    mode.add_argument("--time", dest="query_time", help="Beijing time YYYY-MM-DD HH:mm.")
    mode.add_argument("--request-id")
    fetch.add_argument("--minutes", type=int)
    fetch.add_argument("--include-errors", action="store_true")
    fetch.add_argument("--profile")
    analyze = subparsers.add_parser("analyze", help="Analyze a saved DescribeServiceLog JSON response.")
    analyze.add_argument("file", type=Path)
    analyze.add_argument("--include-errors", action="store_true")
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        if action == "fetch":
            report = fetch_logs(**args)
        else:
            response = json.loads(args["file"].read_text(encoding="utf-8"))
            if not isinstance(response, dict) or not isinstance(response.get("Logs"), list) or not all(isinstance(line, str) for line in response["Logs"]):
                raise LogError("Input must be a DescribeServiceLog response with a string Logs array.")
            report = analyze_logs(response["Logs"], args["include_errors"])
            report.update({"pagination_complete": False, "issues": ["Offline analysis covers this file only; source completeness is not verified."]})
        preview = sanitize_report(report)
        preview["module_count"] = len(report["modules"])
        preview["modules"] = preview["modules"][:20]
        if "errors" in preview:
            preview["error_group_count"] = len(report["errors"])
            preview["errors"] = preview["errors"][:20]
        print(json.dumps(preview, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if action == "analyze" or report["retrieval_complete"] else 1
    except (LogError, OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
