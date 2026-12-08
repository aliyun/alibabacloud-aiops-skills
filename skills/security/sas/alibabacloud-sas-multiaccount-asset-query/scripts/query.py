#!/usr/bin/env python3
"""query.py — SAS multi-account asset overview / statistics concurrent collection (RD delegated query)

For every member account with enable=true, calls the SAS API with --resource-directory-account-id;
raw JSON is written to .asset-query-tmp-{type}-{date}/ in the current working directory for merge.py.

Usage (invoke with absolute paths from the business working directory):
  .venv/bin/python /path/to/scripts/query.py --type ai-asset --region ap-southeast-1
  .venv/bin/python /path/to/scripts/query.py --type asset-overview --region cn-shanghai
  .venv/bin/python /path/to/scripts/query.py --type exposure-detail --region cn-shanghai --account-id 1234567890

Constraints:
- QPS <= 5 (--concurrency capped at 5)
- the RD parameter is omitted when the target account == the caller itself
- Throttling: exponential backoff, at most 2 retries; skip-class errors never abort the whole run
- stderr containing unknown flag: --resource-directory-account-id -> abort immediately and prompt a plugin upgrade
"""

import argparse
import asyncio
import json
import re
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from accounts import (  # noqa: E402
    ACCOUNTS_FILE,
    REGION_CHOICES,
    build_user_agent,
    get_caller_account_id,
    get_enabled_accounts,
    load_accounts,
)

TODAY = date.today().strftime("%Y%m%d")
CLI_CONNECT_TIMEOUT_SECONDS = 10
CLI_READ_TIMEOUT_SECONDS = 60
MAX_QPS = 5
THROTTLE_MAX_RETRIES = 2  # exponential backoff 1s / 2s

# Error matrix: a hit skips this member + API without aborting the whole run.
# Ordered list, longest code first (longer codes precede their substring codes),
# so RdCheckNoPermission is not shadowed by the substring NoPermission.
_SKIP_ERROR_CODES = [
    "RdCheckNoPermission",
    "FreeVersionNotPermit",
    "NoPermission",
    "Forbidden",
]
# Error codes for members without SAS / instances cannot be enumerated locally; fall back to message keywords (pending joint verification with real DA credentials)
_NOT_OPEN_HINTS = (
    "not open",
    "not buy",
    "not purchased",
    "did not purchase",
    "instance not exist",
    "no valid instance",
)
_THROTTLE_HINTS = ("throttling", "flow control")

# ────────────────────────────── API registry ──────────────────────────────
# kind: ai-asset = F1 fixed 17 columns; detail = one row per record (no total row); summary = generic recursive flattening, one row per member
# args are the key parameters verified against --help (kebab-case)
# NOTE: "sheet" values are Chinese literals — they are the actual xlsx sheet names and must stay verbatim.
API_REGISTRY = {
    "describe-ai-asset-summary": {
        "sheet": "AI资产总览",
        "kind": "ai-asset",
        "args": [],
    },
    "get-cloud-asset-summary": {
        "sheet": "云资产概要",
        "kind": "summary",
        # The response GroupedFields.CloudAssetSummaryMetas[] is pre-aggregated by merge.py
        # into dedicated numeric columns (TotalInstanceCount / TotalRiskInstanceCount / CloudAssetTypeCount)
        "args": [],
    },
    "describe-field-statistics": {
        "sheet": "服务器统计",
        "kind": "summary",
        "args": ["--machine-types", "ecs"],
    },
    "describe-grouped-instances": {
        "sheet": "资产分组聚合",
        "kind": "detail",
        # --group-field is required; osName verified on the self account (cn-shanghai, 2026-11-27);
        # the CLI --help enum lists only groupId/regionId/vpcInstanceId; RD delegated consistency pending joint verification with real DA credentials.
        # Response Instances[]: one row per record; single page of 100, truncation judged by PageInfo.TotalCount
        "args": ["--group-field", "osName", "--page-size", "100"],
    },
    "get-client-ratio-statistic": {
        "sheet": "客户端安装率",
        "kind": "summary",
        "args": [],  # --time-start/--time-end generated at runtime (last 7 days, millisecond timestamps)
    },
    "get-check-summary": {
        "sheet": "配置检查CSPM",
        "kind": "summary",
        "args": ["--is-item-statistic", "true"],
    },
    "get-backup-storage-count": {
        "sheet": "备份存储量",
        "kind": "summary",
        "args": [],
    },
    "describe-once-task": {
        "sheet": "一次性任务",
        "kind": "detail",
        # At least one of TaskType / RootTaskId is required, otherwise -101;
        # ASSET_EXPOSURE_SCAN verified on the self account (cn-shanghai, 2026-11-27),
        # not listed in the CLI --help enum; RD delegated consistency pending joint verification with real DA credentials.
        # Response TaskManageResponseList[]: one row per record; paging via --pager path=TaskManageResponseList
        # (the CLI cannot auto-detect this API's collection path; explicit path required, verified on the self account)
        "args": ["--task-type", "ASSET_EXPOSURE_SCAN", "--page-size", "100"],
    },
    "describe-exposed-statistics": {
        "sheet": "暴露面统计",
        "kind": "summary",
        "args": [],
    },
    "describe-exposed-statistics-detail": {
        "sheet": "暴露面明细",
        "kind": "detail",
        "args": [],  # --statistics-type required; iterate the 4 types at runtime + manual paging
    },
    "describe-version-config": {
        "sheet": "版本与购买",
        "kind": "summary",
        "args": [],
    },
    "describe-grouped-vul": {
        "sheet": "漏洞分组列表",
        "kind": "detail",
        # Default: unhandled Linux software vulnerabilities (cve); paging via the native CLI --pager
        "args": [
            "--type", "cve",
            "--dealed", "n",
            "--necessity", "asap,later,nntf",
            "--lang", "zh",
            "--page-size", "100",
        ],
    },
    # ── Extended types (included after real-DA delegated verification on 2026-12-02, cn-shanghai) ──
    "describe-asset-summary": {
        "sheet": "资产概要",
        "kind": "summary",
        "args": [],
    },
    "describe-all-regions-statistics": {
        "sheet": "地域分布统计",
        "kind": "summary",
        "args": [],
    },
    "describe-container-field-statistics": {
        "sheet": "容器资产统计",
        "kind": "summary",
        "args": [],
    },
    "describe-property-port-detail": {
        "sheet": "端口指纹明细",
        "kind": "detail",
        "args": [],  # manual paging at runtime, cap 500 records per member
    },
    "describe-property-proc-detail": {
        "sheet": "进程指纹明细",
        "kind": "detail",
        "args": [],
    },
    "describe-property-user-detail": {
        "sheet": "账户指纹明细",
        "kind": "detail",
        "args": [],
    },
    "describe-property-sca-detail": {
        "sheet": "中间件指纹明细",
        "kind": "detail",
        "args": [],
    },
    "describe-property-cron-detail": {
        "sheet": "计划任务指纹明细",
        "kind": "detail",
        "args": [],
    },
    "describe-exposed-instance-list": {
        "sheet": "暴露实例列表",
        "kind": "detail",
        "args": [],  # manual paging at runtime, cap 500 records per member
    },
    "describe-exposed-instance-criteria": {
        "sheet": "暴露实例筛选条件",
        "kind": "detail",
        "args": [],
    },
    "describe-exposed-instance-detail": {
        "sheet": "暴露实例明细",
        "kind": "detail",
        # --uuid required: at runtime, first query the exposed instance list for uuids, then collect per uuid in a chain (cap 50 uuids)
        "args": [],
    },
    "get-vul-statistics": {
        "sheet": "漏洞统计",
        "kind": "summary",
        # --type-list / --group-id-list required; group-id 0 means all groups (verified)
        "args": ["--type-list", "cve", "--group-id-list", "0"],
    },
    "describe-vul-num-statistics": {
        "sheet": "漏洞数量统计",
        "kind": "summary",
        "args": [],
    },
    "describe-vul-fix-statistics": {
        "sheet": "漏洞修复统计",
        "kind": "summary",
        "args": [],
    },
    "describe-image-risk-level-statistic": {
        "sheet": "镜像风险等级统计",
        "kind": "summary",
        "args": [],
    },
    "describe-image-statistics": {
        "sheet": "镜像资产统计",
        "kind": "summary",
        "args": [],
    },
    "list-check-item-warning-summary": {
        "sheet": "基线检查项汇总",
        "kind": "detail",
        # Single page of 100; truncation judged by PageInfo.TotalCount
        "args": ["--current-page", "1", "--page-size", "100"],
    },
    "describe-risk-check-summary": {
        "sheet": "风险检查概要",
        "kind": "summary",
        "args": [],
    },
    "describe-check-warnings": {
        "sheet": "基线检查告警明细",
        "kind": "detail",
        # --uuid required (passed via --uuid at runtime); --risk-id required server-side, optional here
        # RD gateway verified open (2026-12-02); full data validation pending a real member server uuid
        "args": ["--page-size", "100"],
    },
    "get-suspicious-statistics": {
        "sheet": "告警数量统计",
        "kind": "summary",
        # --group-id-list required; 0 means all groups (verified)
        "args": ["--group-id-list", "0"],
    },
    "describe-suspicious-security-eventy-statistics": {
        "sheet": "安全事件统计",
        "kind": "summary",
        "args": [],
    },
    "describe-event-level-count": {
        "sheet": "事件等级统计",
        "kind": "summary",
        "args": [],
    },
    "describe-event-on-stage": {
        "sheet": "事件阶段统计",
        "kind": "summary",
        "args": [],
    },
    "get-instance-alarm-statistics": {
        "sheet": "实例告警统计",
        "kind": "summary",
        "args": [],
    },
    "get-alarm-machine-count": {
        "sheet": "告警机器数量",
        "kind": "summary",
        "args": [],
    },
    "query-attack-count": {
        "sheet": "攻击次数统计",
        "kind": "summary",
        "args": [],
    },
    "get-attack-path-event-statistics": {
        "sheet": "攻击路径统计",
        "kind": "summary",
        "args": [],
    },
    "get-defence-count": {
        "sheet": "防御次数统计",
        "kind": "summary",
        "args": [],
    },
    "get-auth-summary": {
        "sheet": "授权概要",
        "kind": "summary",
        "args": [],
    },
    "get-auth-version-statistic": {
        "sheet": "授权版本统计",
        "kind": "summary",
        "args": [],
    },
}

ASSET_OVERVIEW_APIS = [
    "get-cloud-asset-summary",
    "describe-field-statistics",
    "describe-grouped-instances",
    "describe-ai-asset-summary",
    "get-client-ratio-statistic",
    "get-check-summary",
    "get-backup-storage-count",
    "describe-once-task",
    "describe-exposed-statistics",
    "describe-exposed-statistics-detail",
]

TYPE_APIS = {
    "ai-asset": ["describe-ai-asset-summary"],
    "asset-overview": ASSET_OVERVIEW_APIS,
    "cloud-asset": ["get-cloud-asset-summary"],
    "field-statistics": ["describe-field-statistics"],
    "grouped-instances": ["describe-grouped-instances"],
    "client-ratio": ["get-client-ratio-statistic"],
    "cspm": ["get-check-summary"],
    "backup-storage": ["get-backup-storage-count"],
    "once-task": ["describe-once-task"],
    "exposure": ["describe-exposed-statistics"],
    "exposure-detail": ["describe-exposed-statistics-detail"],
    "version-config": ["describe-version-config"],
    "grouped-vul": ["describe-grouped-vul"],
    # Extended types (included after real-DA delegated verification on 2026-12-02)
    "asset-extra": [
        "describe-asset-summary",
        "describe-all-regions-statistics",
        "describe-container-field-statistics",
    ],
    "property-detail": [
        "describe-property-port-detail",
        "describe-property-proc-detail",
        "describe-property-user-detail",
        "describe-property-sca-detail",
        "describe-property-cron-detail",
    ],
    "exposure-instance": [
        "describe-exposed-instance-list",
        "describe-exposed-instance-criteria",
        "describe-exposed-instance-detail",
    ],
    "vul-stat": [
        "get-vul-statistics",
        "describe-vul-num-statistics",
        "describe-vul-fix-statistics",
        "describe-image-risk-level-statistic",
        "describe-image-statistics",
    ],
    "baseline-stat": [
        "list-check-item-warning-summary",
        "describe-risk-check-summary",
    ],
    "check-warnings": ["describe-check-warnings"],
    "alert-stat": [
        "get-suspicious-statistics",
        "describe-suspicious-security-eventy-statistics",
        "describe-event-level-count",
        "describe-event-on-stage",
        "get-instance-alarm-statistics",
        "get-alarm-machine-count",
        "query-attack-count",
        "get-attack-path-event-statistics",
        "get-defence-count",
    ],
    "auth": [
        "get-auth-summary",
        "get-auth-version-statistic",
    ],
}

EXPOSURE_STATISTICS_TYPES = [
    "exposureType",
    "exposurePort",
    "exposureComponent",
    "exposureIp",
]
EXPOSURE_DETAIL_CAP = 500  # exposure detail collection cap per member
EXPOSURE_PAGE_SIZE = 100

# Extended detail-type collection caps (per member)
PROPERTY_DETAIL_SLUGS = [
    "describe-property-port-detail",
    "describe-property-proc-detail",
    "describe-property-user-detail",
    "describe-property-sca-detail",
    "describe-property-cron-detail",
]
DETAIL_PAGE_SIZE = 100
PROPERTY_DETAIL_CAP = 500
EXPOSED_INSTANCE_LIST_CAP = 500
EXPOSED_INSTANCE_DETAIL_UUID_CAP = 50
# APIs whose truncation is judged by PageInfo.TotalCount after a single-page collection
PAGE_TRUNCATION_SLUGS = (
    "describe-grouped-instances",
    "list-check-item-warning-summary",
    "describe-check-warnings",
)

# ────────────────────────────── Exceptions ──────────────────────────────


class MemberSkippedError(Exception):
    """A member is skipped for permission/edition reasons; the whole run continues."""

    def __init__(self, account_id, slug, code):
        self.account_id = account_id
        self.slug = slug
        self.code = code
        super().__init__(f"account {account_id} {slug} skipped: {code}")


class PluginTooOldError(Exception):
    """The aliyun-cli-sas plugin is too old (no --resource-directory-account-id flag)."""


class CliFailedError(Exception):
    """Other CLI call failures (still failing after retries)."""

    def __init__(self, account_id, slug, code, message):
        self.account_id = account_id
        self.slug = slug
        self.code = code
        self.message = message
        super().__init__(f"account {account_id} {slug} failed: {code} {message}")


# ────────────────────────────── Async CLI wrapper ──────────────────────────────

_api_sem = None  # initialized inside the event loop
_abort_event = None
_region = "cn-shanghai"
_caller_account_id = ""
_uuid = ""  # required for --type check-warnings
_risk_id = ""  # optional for --type check-warnings


# Colored CLI stderr carries ANSI escapes; strip them before classification and
# note recording, otherwise control characters leak into manifest.json and crash
# openpyxl (IllegalCharacterError) at merge time.
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _classify_error(stderr_text):
    """Return (kind, code): plugin / skip / throttle / fail."""
    if "unknown flag: --resource-directory-account-id" in stderr_text:
        return "plugin", "PluginTooOld"
    for code in _SKIP_ERROR_CODES:
        if code in stderr_text:
            return "skip", code
    # \b anchors keep "StatusCode: 400" from shadowing the real "Code: NeedBuy"
    m = re.search(r"\bCode:\s*([A-Za-z0-9_.\-]+)", stderr_text) or re.search(
        r"\bErrorCode:\s*([A-Za-z0-9_.\-]+)", stderr_text
    )
    code = m.group(1) if m else "Unknown"
    lowered = stderr_text.lower()
    if any(h in lowered for h in _THROTTLE_HINTS):
        return "throttle", code
    if any(h in lowered for h in _NOT_OPEN_HINTS):
        return "skip", code if code != "Unknown" else "SasNotOpen"
    return "fail", code


async def run_cli(args, account_id, slug):
    """Run the aliyun CLI asynchronously; Semaphore limits QPS <= 5; Throttling retried with exponential backoff."""
    last_code, last_msg = "Unknown", ""
    for attempt in range(THROTTLE_MAX_RETRIES + 1):
        if _abort_event.is_set():
            raise asyncio.CancelledError("aborted")
        async with _api_sem:
            proc = await asyncio.create_subprocess_exec(
                "aliyun",
                "--user-agent",
                build_user_agent(),
                "--connect-timeout",
                str(CLI_CONNECT_TIMEOUT_SECONDS),
                "--read-timeout",
                str(CLI_READ_TIMEOUT_SECONDS),
                "sas",
                # action first, --region after it: `sas --region X action` is rejected by aliyun CLI 3.x
                *args,
                "--region",
                _region,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()
        err_text = _ANSI_ESCAPE_RE.sub("", stderr.decode(errors="replace"))
        if proc.returncode == 0:
            try:
                return json.loads(stdout.decode())
            except json.JSONDecodeError:
                raise CliFailedError(
                    account_id, slug, "InvalidJson", stdout.decode()[:200]
                )
        kind, code = _classify_error(err_text)
        first_line = err_text.strip().splitlines()[0] if err_text.strip() else ""
        if kind == "plugin":
            _abort_event.set()
            raise PluginTooOldError()
        if kind == "skip":
            raise MemberSkippedError(account_id, slug, code)
        if kind == "throttle" and attempt < THROTTLE_MAX_RETRIES:
            last_code, last_msg = code, first_line
            await asyncio.sleep(2**attempt)  # 1s, 2s
            continue
        raise CliFailedError(account_id, slug, code, first_line)
    raise CliFailedError(account_id, slug, last_code, last_msg)


def _rd_args(account_id):
    """Omit the RD parameter when the target account == the caller itself."""
    if str(account_id) == _caller_account_id:
        return []
    return ["--resource-directory-account-id", str(account_id)]


def _build_args(slug):
    args = [slug] + list(API_REGISTRY[slug]["args"])
    if slug == "get-client-ratio-statistic":
        now_ms = int(time.time() * 1000)
        args += [
            "--time-start", str(now_ms - 7 * 24 * 3600 * 1000),
            "--time-end", str(now_ms),
        ]
    if slug == "describe-grouped-vul":
        args += ["--pager"]  # prefer the native CLI --pager auto-merge for paging
    if slug == "describe-once-task":
        # The CLI cannot auto-detect this API's collection path; explicit path required (verified on the self account)
        args += ["--pager", "path=TaskManageResponseList"]
    return args


def extract_records(data):
    """Extract the record list from a response: prefer Records, then the longest dict list at the top/second level."""
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("Records"), list):
        return data["Records"]

    def _scan(d):
        candidates = [
            v
            for v in d.values()
            if isinstance(v, list) and v and all(isinstance(i, dict) for i in v)
        ]
        return max(candidates, key=len) if candidates else None

    found = _scan(data)
    if found is not None:
        return found
    for v in data.values():
        if isinstance(v, dict):
            found = _scan(v)
            if found is not None:
                return found
    return []


async def fetch_exposure_detail(account_id):
    """Exposure details: iterate the 4 statistics-types + manual paging (cap 500 records per member).

    Cap truncation needs an exact record count, which the native CLI --pager cannot enforce, hence manual paging.
    """
    records = []
    truncated = False
    for st in EXPOSURE_STATISTICS_TYPES:
        if len(records) >= EXPOSURE_DETAIL_CAP:
            truncated = True
            break
        page = 1
        while True:
            args = [
                "describe-exposed-statistics-detail",
                "--statistics-type", st,
                "--current-page", str(page),
                "--page-size", str(EXPOSURE_PAGE_SIZE),
            ] + _rd_args(account_id)
            data = await run_cli(args, account_id, "describe-exposed-statistics-detail")
            recs = extract_records(data)
            for r in recs:
                item = dict(r)
                item.setdefault("StatisticsType", st)
                records.append(item)
            if len(records) >= EXPOSURE_DETAIL_CAP:
                if len(records) > EXPOSURE_DETAIL_CAP:
                    records = records[:EXPOSURE_DETAIL_CAP]
                    truncated = True
                elif len(recs) == EXPOSURE_PAGE_SIZE:
                    truncated = True  # last page still full, there may be more data
                elif st != EXPOSURE_STATISTICS_TYPES[-1]:
                    truncated = True  # remaining types not collected
                break
            if len(recs) < EXPOSURE_PAGE_SIZE:
                break
            page += 1
    return {
        "Records": records,
        "CollectedCount": len(records),
        "Truncated": truncated,
    }


async def fetch_paged(slug, account_id, cap):
    """Generic manual-paging detail collection (cap records per member; truncation writes a marker)."""
    records = []
    truncated = False
    page = 1
    while True:
        args = [slug] + list(API_REGISTRY[slug]["args"]) + [
            "--current-page", str(page),
            "--page-size", str(DETAIL_PAGE_SIZE),
        ] + _rd_args(account_id)
        data = await run_cli(args, account_id, slug)
        recs = extract_records(data)
        records.extend(recs)
        if len(records) >= cap:
            if len(records) > cap:
                records = records[:cap]
            truncated = True
            break
        if len(recs) < DETAIL_PAGE_SIZE:
            break
        page += 1
    return {
        "Records": records,
        "CollectedCount": len(records),
        "Truncated": truncated,
    }


async def fetch_exposed_instance_detail(account_id):
    """Exposed instance details: first query the exposed instance list for uuids, then collect per uuid in a chain.

    uuid cap: EXPOSED_INSTANCE_DETAIL_UUID_CAP; a single-uuid failure never aborts the other uuids.
    """
    listing = await fetch_paged(
        "describe-exposed-instance-list", account_id, EXPOSED_INSTANCE_LIST_CAP
    )
    uuids = []
    for r in listing["Records"]:
        u = r.get("Uuid") or r.get("uuid")
        if u and u not in uuids:
            uuids.append(u)
    truncated = listing["Truncated"] or len(uuids) > EXPOSED_INSTANCE_DETAIL_UUID_CAP
    uuids = uuids[:EXPOSED_INSTANCE_DETAIL_UUID_CAP]
    records = []
    failed = 0
    for u in uuids:
        args = ["describe-exposed-instance-detail", "--uuid", u] + _rd_args(account_id)
        try:
            data = await run_cli(args, account_id, "describe-exposed-instance-detail")
        except (MemberSkippedError, CliFailedError):
            failed += 1
            continue
        for r in extract_records(data):
            item = dict(r)
            item.setdefault("Uuid", u)
            records.append(item)
    note = ""
    if not uuids:
        note = "no exposed instances; details not collected"
    elif failed:
        note = f"{failed} uuid(s) failed the detail query"
    return {
        "Records": records,
        "CollectedCount": len(records),
        "Truncated": truncated,
        "Note": note,
    }


async def fetch_one(account, slug, tmp_dir):
    """Collect one member + one API, write the raw JSON to disk, return result metadata."""
    account_id = str(account["AccountId"])
    filename = f"{account_id}-{slug}.json"
    try:
        note = ""
        if slug == "describe-exposed-statistics-detail":
            data = await fetch_exposure_detail(account_id)
            record_count = data["CollectedCount"]
            truncated = data["Truncated"]
            if truncated:
                note = f"per-member cap of {EXPOSURE_DETAIL_CAP} records reached; result truncated"
        elif slug in PROPERTY_DETAIL_SLUGS or slug == "describe-exposed-instance-list":
            cap = (
                PROPERTY_DETAIL_CAP
                if slug in PROPERTY_DETAIL_SLUGS
                else EXPOSED_INSTANCE_LIST_CAP
            )
            data = await fetch_paged(slug, account_id, cap)
            record_count = data["CollectedCount"]
            truncated = data["Truncated"]
            if truncated:
                note = f"per-member cap of {cap} records reached; result truncated"
        elif slug == "describe-exposed-instance-detail":
            data = await fetch_exposed_instance_detail(account_id)
            record_count = data["CollectedCount"]
            truncated = data["Truncated"]
            note = data.get("Note", "")
            if truncated:
                cap_note = (
                    f"exposed instances exceed the cap of {EXPOSED_INSTANCE_DETAIL_UUID_CAP} uuids; result truncated"
                )
                note = f"{note}; {cap_note}" if note else cap_note
        elif slug == "describe-check-warnings":
            args = _build_args(slug) + ["--uuid", _uuid]
            if _risk_id:
                args += ["--risk-id", str(_risk_id)]
            data = await run_cli(args + _rd_args(account_id), account_id, slug)
            record_count = len(extract_records(data))
            truncated = False
        else:
            data = await run_cli(
                _build_args(slug) + _rd_args(account_id), account_id, slug
            )
            record_count = (
                len(extract_records(data))
                if API_REGISTRY[slug]["kind"] == "detail"
                else None
            )
            truncated = False
        if slug in PAGE_TRUNCATION_SLUGS:
            # single-page collection; truncation judged by PageInfo.TotalCount
            total = (data.get("PageInfo") or {}).get("TotalCount")
            if (
                isinstance(total, int)
                and record_count is not None
                and total > record_count
            ):
                truncated = True
                note = (
                    f"single page collected {record_count} records < TotalCount {total}; result truncated"
                )
        (tmp_dir / filename).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        result = {
            "status": "success",
            "error_code": None,
            "file": filename,
            "record_count": record_count,
            "truncated": truncated,
            "note": note,
        }
        print(f"  [success] {account_id} {slug}" + (f" ({note})" if note else ""))
    except MemberSkippedError as e:
        result = {
            "status": "skipped",
            "error_code": e.code,
            "file": None,
            "record_count": None,
            "truncated": False,
            "note": "",
        }
        print(f"  [skipped] {account_id} {slug}: {e.code}")
    except CliFailedError as e:
        result = {
            "status": "failed",
            "error_code": e.code,
            "file": None,
            "record_count": None,
            "truncated": False,
            "note": e.message,
        }
        print(f"  [failed] {account_id} {slug}: {e.code} {e.message}", file=sys.stderr)
    return account_id, slug, result


async def do_query(query_type, region, accounts, concurrency, tmp_dir):
    global _api_sem, _abort_event, _region
    _api_sem = asyncio.Semaphore(concurrency)
    _abort_event = asyncio.Event()
    _region = region

    slugs = TYPE_APIS[query_type]
    tasks = [fetch_one(a, slug, tmp_dir) for a in accounts for slug in slugs]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    if any(isinstance(r, PluginTooOldError) for r in results):
        print(
            "Error: the aliyun-cli-sas plugin is too old and lacks the --resource-directory-account-id flag.\n"
            "Run `aliyun plugin update` to upgrade aliyun-cli-sas to >= 0.9.25, then retry.\n"
            "(plugin update may exit 1 due to unrelated plugins; it is fine as long as aliyun-cli-sas updated successfully in the output)",
            file=sys.stderr,
        )
        sys.exit(1)

    by_account = {str(a["AccountId"]): {} for a in accounts}
    for r in results:
        if isinstance(r, BaseException):
            if not isinstance(r, asyncio.CancelledError):
                print(f"  [exception] {r}", file=sys.stderr)
            continue
        account_id, slug, result = r
        by_account[account_id][slug] = result

    return by_account, slugs


def _resolve_accounts(account_id):
    if account_id:
        display = ""
        if ACCOUNTS_FILE.exists():
            for a in load_accounts():
                if str(a["AccountId"]) == str(account_id):
                    display = a.get("DisplayName", "")
                    break
        return [{"AccountId": str(account_id), "DisplayName": display}]
    accounts = get_enabled_accounts()
    if not accounts:
        print(
            "Error: no member account with enable=true; run accounts.py refresh first",
            file=sys.stderr,
        )
        sys.exit(1)
    return accounts


def _check_plugin():
    """Startup self-check: describe-ai-asset-summary --help must contain the RD flag."""
    try:
        result = subprocess.run(
            ["aliyun", "sas", "describe-ai-asset-summary", "--help"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
    except FileNotFoundError:
        print(
            "Error: aliyun CLI executable not found.\n"
            "Install it first: on macOS run `brew install aliyun-cli`; "
            "other platforms see https://github.com/aliyun/aliyun-cli/releases",
            file=sys.stderr,
        )
        sys.exit(1)
    if "--resource-directory-account-id" not in (result.stdout + result.stderr):
        print(
            "Error: the aliyun-cli-sas plugin is too old (< 0.9.25); "
            "describe-ai-asset-summary has no --resource-directory-account-id flag.\n"
            "Run `aliyun plugin install --names aliyun-cli-sas` or "
            "`aliyun plugin update`, then retry.",
            file=sys.stderr,
        )
        sys.exit(1)


def main():
    global _caller_account_id
    parser = argparse.ArgumentParser(
        description="SAS multi-account asset overview / statistics concurrent collection (RD delegated query)"
    )
    parser.add_argument(
        "--type",
        required=True,
        choices=sorted(TYPE_APIS.keys()),
        help="Query type: ai-asset = F1; asset-overview = F2 full 10 blocks; "
        "asset-extra/property-detail/exposure-instance/vul-stat/baseline-stat/"
        "alert-stat/auth are extended statistics types; check-warnings requires --uuid; the rest are single-block/optional types",
    )
    parser.add_argument(
        "--region",
        required=True,
        choices=REGION_CHOICES,
        help="SAS API region: cn-shanghai (Chinese mainland) / ap-southeast-1 (international); must be explicit",
    )
    parser.add_argument(
        "--account-id",
        help="Query only the given single member account (default: all enable=true accounts in accounts.json)",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=5,
        help="Concurrency (default 5; QPS cap 5, values above are clamped to 5)",
    )
    parser.add_argument(
        "--uuid",
        help="Server UUID (only for --type check-warnings; required)",
    )
    parser.add_argument(
        "--risk-id",
        help="Risk item ID (only for --type check-warnings; required server-side, recommended)",
    )
    args = parser.parse_args()

    if args.type == "check-warnings" and not args.uuid:
        parser.error("--type check-warnings requires --uuid (server UUID)")
    global _uuid, _risk_id
    _uuid = args.uuid or ""
    _risk_id = args.risk_id or ""

    concurrency = max(1, min(args.concurrency, MAX_QPS))
    if args.concurrency > MAX_QPS:
        print(f"Note: QPS cap {MAX_QPS}; --concurrency clamped to {concurrency}")

    _check_plugin()
    _caller_account_id = get_caller_account_id()
    accounts = _resolve_accounts(args.account_id)

    tmp_dir = Path(f".asset-query-tmp-{args.type}-{TODAY}")
    tmp_dir.mkdir(exist_ok=True)

    slugs = TYPE_APIS[args.type]
    print(
        f"Collection started: type={args.type}, region={args.region}, "
        f"DA={_caller_account_id}, members {len(accounts)}, "
        f"APIs {len(slugs)}, concurrency {concurrency}"
    )

    by_account, slugs = asyncio.run(
        do_query(args.type, args.region, accounts, concurrency, tmp_dir)
    )

    # write the manifest
    notes = []
    manifest = {
        "type": args.type,
        "region": args.region,
        "caller_account_id": _caller_account_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "apis": [
            {
                "slug": s,
                "sheet": API_REGISTRY[s]["sheet"],
                "kind": API_REGISTRY[s]["kind"],
            }
            for s in slugs
        ],
        "notes": notes,
        "accounts": [
            {
                "AccountId": str(a["AccountId"]),
                "DisplayName": a.get("DisplayName", ""),
                "results": by_account.get(str(a["AccountId"]), {}),
            }
            for a in accounts
        ],
    }
    (tmp_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # classification counts
    counts = {"success": 0, "skipped": 0, "failed": 0}
    rd_no_perm = 0
    total = 0
    for acc in manifest["accounts"]:
        for slug, r in acc["results"].items():
            counts[r["status"]] += 1
            total += 1
            if r.get("error_code") == "RdCheckNoPermission":
                rd_no_perm += 1
    missing = len(accounts) * len(slugs) - total
    print(
        f"\nCollection finished: {total} calls in total, success {counts['success']}, "
        f"skipped {counts['skipped']}, failed {counts['failed']}"
        + (f", not executed {missing}" if missing else "")
    )
    if total and rd_no_perm == total:
        print(
            "Note: all members returned RdCheckNoPermission; "
            "the current account may not be a DA, or SAS multi-account governance is not enabled.",
            file=sys.stderr,
        )
    print(f"Intermediate result directory: {tmp_dir.resolve()}")
    merge_py = Path(__file__).resolve().parent / "merge.py"
    print(f"Next step (merge): {sys.executable} {merge_py} --tmp-dir {tmp_dir}")


if __name__ == "__main__":
    main()