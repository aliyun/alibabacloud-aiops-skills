#!/usr/bin/env python3
"""merge.py — merge the multi-member JSON collected by query.py into xlsx (openpyxl)

Reads manifest.json and each member's raw JSON under .asset-query-tmp-{type}-{date}/,
outputs ai-asset-summary-merged-{YYYYMMDD}.xlsx (F1) or {type}-merged-{YYYYMMDD}.xlsx.

Usage (invoke with absolute paths from the business working directory):
  .venv/bin/python /path/to/scripts/merge.py --tmp-dir .asset-query-tmp-ai-asset-20261127
  .venv/bin/python /path/to/scripts/merge.py            # auto-pick the latest intermediate directory in the cwd
  .venv/bin/python /path/to/scripts/merge.py --keep-tmp # keep the intermediate JSON after merging (debug)

Rules:
- F1 sheet "AI资产总览": fixed 17 data columns (SensitiveSummary expanded)
- cloud asset summary: GroupedFields.CloudAssetSummaryMetas[] pre-aggregated into dedicated numeric columns
- other summary types: generic recursive flattening (nested dicts joined with underscores, lists serialized as JSON strings), total row at the end
- detail types (exposure-detail / grouped-vul / grouped-instances / once-task / property-detail /
  exposure-instance / the baseline-stat warning list / check-warnings): one row per record, no total row
- ratio/percentage/timestamp/version/ID fields are excluded from totals (whole-word match after camelCase tokenization)
- failed/skipped members keep one row (collection status + error code); the "说明" (notes) sheet records uncollected items and truncation notes
- after a successful merge the intermediate JSON is cleaned up: the whole directory is removed only when its name matches .asset-query-tmp-*;
  otherwise only manifest.json and the registered result files are removed

NOTE: sheet names and the member/status column headers below are Chinese literals —
they are the actual workbook sheet names / headers and must stay verbatim.
"""

import argparse
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

TODAY = date.today().strftime("%Y%m%d")

MEMBER_HEADERS = ["成员AccountId", "成员DisplayName"]
TAIL_HEADERS = ["采集状态", "备注"]

# F1 fixed column order (17 data columns)
AI_ASSET_COLUMNS = [
    "TotalAssetCnt",
    "PaiInstanceCnt",
    "PaiServerlessAssetCnt",
    "PaiContainerCnt",
    "LingjunAssetCnt",
    "EcsAssetCnt",
    "ImageAssetCnt",
    "SnapshotAssetCnt",
    "AispmRiskAssetCnt",
    "VulRiskAssetCnt",
    "ExposedRiskAssetCnt",
    "TotalRiskCnt",
    "SensitiveSummary_TotalCnt",
    "SensitiveSummary_EcsCnt",
    "SensitiveSummary_SnapshotCnt",
    "SensitiveSummary_ImageCnt",
    "SensitiveSummary_ContainerImageCnt",
]
SENSITIVE_FIELDS = [
    "TotalCnt",
    "EcsCnt",
    "SnapshotCnt",
    "ImageCnt",
    "ContainerImageCnt",
]

# Total-row exclusions: ratio/percentage/timestamp/version/ID fields.
# Whole-word match after camelCase tokenization, so UpdateCount/CandidateCount containing the "date" substring are not wrongly excluded
_NON_SUM_WORDS = {
    "ratio", "rate", "percent", "percentage",
    "time", "date", "stamp", "timestamp", "datetime",
    "version", "uuid", "id",
}

# Console "key totals" candidate columns (printed only when present).
# The first element of each tuple is a Chinese sheet-name literal used for lookup — keep verbatim.
_KEY_TOTAL_COLUMNS = [
    ("AI资产总览", "TotalAssetCnt", "AI asset total"),
    ("AI资产总览", "TotalRiskCnt", "AI risk assets"),
    ("云资产概要", "TotalInstanceCount", "cloud asset total"),
    ("暴露面统计", "ExposedInstanceCount", "exposed assets"),
    ("暴露面统计", "ExposedPortCount", "exposed ports"),
    ("暴露面统计", "ExposedComponentCount", "exposed components"),
    ("备份存储量", "BackupStorageCount_UsageStorageByte", "backup storage usage (bytes)"),
    ("告警数量统计", "TotalCount", "total alerts"),
    ("漏洞数量统计", "VulAsapSum", "urgent-fix vulnerabilities"),
    ("镜像资产统计", "InstanceCount", "image asset count"),
    ("攻击次数统计", "Count", "attack count"),
    ("防御次数统计", "DefenceCountTotal", "total defences"),
]

# Skip-reason distribution: error code -> label
_SKIP_REASON_LABELS = {
    "FreeVersionNotPermit": "free edition",
    "RdCheckNoPermission": "not governed / no delegated permission",
    "NoPermission": "RAM unauthorized",
    "Forbidden": "RAM unauthorized",
    "SasNotOpen": "SAS not enabled",
}


def flatten(obj, prefix=""):
    """Generic recursive flattening: nested dicts joined with underscore prefixes, lists serialized as JSON strings."""
    out = {}
    if not isinstance(obj, dict):
        return out
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "_"))
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False)
        elif v is None:
            out[key] = ""
        else:
            out[key] = v
    return out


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


def ai_asset_row(data):
    """F1 fixed 17-column values (response Data + SensitiveSummary expanded)."""
    d = data.get("Data") or {}
    sensitive = d.get("SensitiveSummary") or {}
    row = {}
    for col in AI_ASSET_COLUMNS:
        if col.startswith("SensitiveSummary_"):
            row[col] = sensitive.get(col[len("SensitiveSummary_"):], "")
        else:
            row[col] = d.get(col, "")
    return row


def cloud_asset_aggregate(data):
    """Cloud asset summary pre-aggregation: expand GroupedFields.CloudAssetSummaryMetas[] into dedicated numeric columns.
    
    Prefer the server-side InstanceCountTotal / InstanceRiskCountTotal (verified equal to per-record summation);
    fall back to per-record summation when missing; CloudAssetTypeCount is the number of cloud product type entries.
    """
    gf = data.get("GroupedFields") or {}
    metas = gf.get("CloudAssetSummaryMetas") or []

    def _sum(field):
        return sum(
            m.get(field, 0)
            for m in metas
            if isinstance(m.get(field, 0), (int, float))
        )

    total = gf.get("InstanceCountTotal")
    if not isinstance(total, (int, float)):
        total = _sum("InstanceCount")
    risk_total = gf.get("InstanceRiskCountTotal")
    if not isinstance(risk_total, (int, float)):
        risk_total = _sum("InstanceRiskCount")
    return {
        "TotalInstanceCount": total,
        "TotalRiskInstanceCount": risk_total,
        "CloudAssetTypeCount": len(metas),
    }


def _summable(col, values):
    """Summable-column check: exclude ratio/timestamp/version/ID fields and non-numeric columns.

    For flattened columns only the last-segment field name is considered (so InstallRatio_TotalCount is not hurt by its prefix);
    the last segment is then camelCase-tokenized and whole-word-matched (so UpdateCount/CandidateCount containing "date" are not hurt).
    """
    seg = col.rsplit("_", 1)[-1]
    seg = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", seg)
    seg = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", seg)
    words = re.split(r"[^A-Za-z0-9]+", seg.lower())
    if any(w in _NON_SUM_WORDS for w in words):
        return False
    nums = [v for v in values if v != "" and v is not None]
    if not nums:
        return False
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in nums)


def _clean_cell(value):
    """Strip control characters openpyxl rejects (e.g. ANSI escapes leaked from CLI stderr notes)."""
    if isinstance(value, str):
        return ILLEGAL_CHARACTERS_RE.sub("", value)
    return value


def _write_sheet(ws, headers, rows, total_row=None):
    ws.append([_clean_cell(v) for v in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([_clean_cell(v) for v in row])
    if total_row is not None:
        ws.append([_clean_cell(v) for v in total_row])
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    # simple column-width auto-fit
    for idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for row in rows[:50]:
            if idx <= len(row):
                max_len = max(max_len, min(len(str(row[idx - 1])), 60))
        ws.column_dimensions[get_column_letter(idx)].width = min(max(max_len + 2, 12), 60)


def _load_member_data(tmp_dir, result):
    if result.get("status") != "success" or not result.get("file"):
        return None
    path = tmp_dir / result["file"]
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print(f"Warning: result file {path} is not valid JSON; treated as no data", file=sys.stderr)
        return None


def _status_tail(result):
    status = {"success": "success", "skipped": "skipped", "failed": "failed"}.get(
        result.get("status"), "not executed"
    )
    remark = result.get("error_code") or result.get("note") or ""
    if result.get("error_code") and result.get("note"):
        remark = f"{result['error_code']}: {result['note']}"
    return [status, remark]


def build_summary_sheet(ws, api, accounts, tmp_dir):
    """Summary types: one row per member, generic flattening, total row at the end. Returns (data column -> total) for the console summary."""
    kind = api["kind"]
    columns = []
    member_rows = []
    for acc in accounts:
        result = acc["results"].get(api["slug"], {"status": "missing"})
        data = _load_member_data(tmp_dir, result)
        if data is not None:
            if kind == "ai-asset":
                flat = ai_asset_row(data)
            elif api["slug"] == "get-cloud-asset-summary":
                flat = cloud_asset_aggregate(data)
            else:
                flat = flatten(data)
            for col in flat:
                if col not in columns:
                    columns.append(col)
            member_rows.append((acc, result, flat))
        else:
            member_rows.append((acc, result, {}))

    if kind == "ai-asset":
        columns = list(AI_ASSET_COLUMNS)

    headers = MEMBER_HEADERS + columns + TAIL_HEADERS
    rows = []
    for acc, result, flat in member_rows:
        rows.append(
            [acc["AccountId"], acc.get("DisplayName", "")]
            + [flat.get(c, "") for c in columns]
            + _status_tail(result)
        )

    totals = {}
    total_row = ["Total", ""]
    for col in columns:
        values = [flat.get(col, "") for _, _, flat in member_rows]
        if _summable(col, values):
            s = sum(v for v in values if isinstance(v, (int, float)))
            totals[col] = s
            total_row.append(s)
        else:
            total_row.append("")
    total_row += ["", ""]
    _write_sheet(ws, headers, rows, total_row=total_row)
    return totals


def build_detail_sheet(ws, api, accounts, tmp_dir):
    """Detail types: one row per record + the two member columns; no total row."""
    columns = []
    rows = []
    for acc in accounts:
        result = acc["results"].get(api["slug"], {"status": "missing"})
        data = _load_member_data(tmp_dir, result)
        prefix = [acc["AccountId"], acc.get("DisplayName", "")]
        tail = _status_tail(result)
        if data is None:
            rows.append(prefix + tail)  # failed/skipped members keep one row
            continue
        records = extract_records(data)
        if not records:
            rows.append(prefix + tail)
            continue
        flats = [flatten(r) for r in records]
        for flat in flats:
            for col in flat:
                if col not in columns:
                    columns.append(col)
        for flat in flats:
            rows.append((prefix, flat, tail))

    headers = MEMBER_HEADERS + columns + TAIL_HEADERS
    final_rows = []
    for row in rows:
        if isinstance(row, tuple):
            prefix, flat, tail = row
            final_rows.append(prefix + [flat.get(c, "") for c in columns] + tail)
        else:
            # no-data row: the two member columns + empty data columns + the two status columns
            final_rows.append(row[:2] + [""] * len(columns) + row[2:])
    _write_sheet(ws, headers, final_rows)


def build_notes_sheet(ws, manifest, accounts):
    headers = ["项目", "内容"]
    rows = [
        ["Query type", manifest["type"]],
        ["region", manifest["region"]],
        ["DA / caller account", manifest["caller_account_id"]],
        ["Collection time", manifest.get("generated_at", "")],
        ["Merge time", date.today().isoformat()],
        ["Total members", len(accounts)],
    ]
    for note in manifest.get("notes", []):
        rows.append(["Uncollected item", note])
    for acc in accounts:
        for slug, r in acc["results"].items():
            if r.get("truncated"):
                rows.append(
                    [
                        "Truncation note",
                        f"member {acc['AccountId']} ({acc.get('DisplayName', '')})"
                        f" {slug}: {r.get('note', 'result truncated')}",
                    ]
                )
    # per-API collection statistics
    for api in manifest["apis"]:
        counts = {"success": 0, "skipped": 0, "failed": 0}
        for acc in accounts:
            r = acc["results"].get(api["slug"])
            if r and r["status"] in counts:
                counts[r["status"]] += 1
        rows.append(
            [
                f"Collection stats: {api['sheet']}",
                f"success {counts['success']} / skipped {counts['skipped']} / "
                f"failed {counts['failed']} ({api['slug']})",
            ]
        )
    _write_sheet(ws, headers, rows)


def merge(tmp_dir, output=None, keep_tmp=False):
    manifest_path = tmp_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"Error: {manifest_path} does not exist; not a valid intermediate result directory", file=sys.stderr)
        sys.exit(1)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(
            f"Error: {manifest_path} is not valid JSON ({exc}); "
            "the intermediate results may be corrupted; re-run query.py to collect again",
            file=sys.stderr,
        )
        sys.exit(1)
    accounts = manifest["accounts"]
    query_type = manifest["type"]

    prefix = "ai-asset-summary" if query_type == "ai-asset" else query_type
    output_path = Path(output) if output else Path(f"{prefix}-merged-{TODAY}.xlsx")

    wb = Workbook()
    wb.remove(wb.active)
    sheet_totals = {}
    for api in manifest["apis"]:
        ws = wb.create_sheet(title=api["sheet"][:31])
        if api["kind"] == "detail":
            build_detail_sheet(ws, api, accounts, tmp_dir)
        else:
            sheet_totals[api["sheet"]] = build_summary_sheet(
                ws, api, accounts, tmp_dir
            )
    build_notes_sheet(wb.create_sheet(title="说明"), manifest, accounts)
    wb.save(output_path)

    # member-level classification: any success = success (plus a note on partial skips); no success but any failure = failed; otherwise = skipped
    member_counts = {"success": 0, "skipped": 0, "failed": 0}
    call_counts = {"success": 0, "skipped": 0, "failed": 0}
    partial_skip_members = 0
    skip_reason_counts = {}
    for acc in accounts:
        statuses = [r["status"] for r in acc["results"].values()]
        for s in statuses:
            if s in call_counts:
                call_counts[s] += 1
        for r in acc["results"].values():
            if r["status"] == "skipped":
                code = r.get("error_code") or "Unknown"
                label = _SKIP_REASON_LABELS.get(code, code)
                skip_reason_counts[label] = skip_reason_counts.get(label, 0) + 1
        if any(s == "success" for s in statuses):
            member_counts["success"] += 1
            if any(s == "skipped" for s in statuses):
                partial_skip_members += 1
        elif any(s == "failed" for s in statuses):
            member_counts["failed"] += 1
        else:
            member_counts["skipped"] += 1

    print(
        f"Multi-account asset summary (region={manifest['region']}, "
        f"DA={manifest['caller_account_id']}, type={query_type})"
    )
    partial_note = (
        f" (incl. {partial_skip_members} partial-success+partial-skip)"
        if partial_skip_members
        else ""
    )
    print(
        f"Member accounts: total {len(accounts)}, success {member_counts['success']}{partial_note}, "
        f"skipped {member_counts['skipped']}, failed {member_counts['failed']} "
        f"(per call: success {call_counts['success']} / skipped {call_counts['skipped']} / "
        f"failed {call_counts['failed']})"
    )
    if skip_reason_counts:
        dist = "; ".join(
            f"{label} {n}"
            for label, n in sorted(
                skip_reason_counts.items(), key=lambda kv: -kv[1]
            )
        )
        print(f"Skip-reason distribution (per call): {dist}")
    print(
        "Collected blocks: "
        + " / ".join(api["sheet"] for api in manifest["apis"])
        + f" ({len(manifest['apis'])} data sheets + notes sheet)"
    )
    for note in manifest.get("notes", []):
        print(f"Uncollected: {note}")
    key_parts = []
    for sheet, col, label in _KEY_TOTAL_COLUMNS:
        totals = sheet_totals.get(sheet, {})
        if col in totals:
            key_parts.append(f"{label} {totals[col]}")
    if key_parts:
        print("Key totals: " + "; ".join(key_parts))

    # Top risk members (printed when ai-asset / asset-overview includes the AI asset summary sheet)
    if any(api["slug"] == "describe-ai-asset-summary" for api in manifest["apis"]):
        risks = []
        for acc in accounts:
            result = acc["results"].get(
                "describe-ai-asset-summary", {"status": "missing"}
            )
            data = _load_member_data(tmp_dir, result)
            if data is None:
                continue
            cnt = (data.get("Data") or {}).get("TotalRiskCnt")
            if isinstance(cnt, (int, float)) and cnt > 0:
                risks.append((acc, cnt))
        risks.sort(key=lambda x: -x[1])
        if risks:
            top = "; ".join(
                f"{acc['AccountId']}({acc.get('DisplayName', '')}) TotalRiskCnt={cnt}"
                for acc, cnt in risks[:3]
            )
            print(f"Top risk members: {top}")
        else:
            print("Top risk members: no risk assets")

    abs_path = output_path.resolve()
    print(f"Report: file://{abs_path}")

    if keep_tmp:
        print(f"Intermediate result directory kept: {tmp_dir}")
    elif tmp_dir.name.startswith(".asset-query-tmp-"):
        shutil.rmtree(tmp_dir)
        print(f"Intermediate result directory cleaned up: {tmp_dir}")
    else:
        # directory name does not match the convention: never remove the whole directory; only remove the manifest and registered result files
        removed = 0
        for acc in accounts:
            for r in acc["results"].values():
                fname = r.get("file")
                if fname:
                    fpath = tmp_dir / fname
                    if fpath.is_file() and fpath.suffix == ".json":
                        fpath.unlink()
                        removed += 1
        manifest_path.unlink(missing_ok=True)
        print(
            f"Directory name does not match the .asset-query-tmp-* convention; only manifest.json and "
            f"{removed} registered result files cleaned up; directory kept: {tmp_dir}"
        )
    return abs_path


def _latest_tmp_dir():
    candidates = [
        p
        for p in Path(".").glob(".asset-query-tmp-*")
        if p.is_dir() and (p / "manifest.json").exists()
    ]
    if not candidates:
        print(
            "Error: no .asset-query-tmp-* intermediate result directory in the current directory; "
            "run query.py first or specify --tmp-dir",
            file=sys.stderr,
        )
        sys.exit(1)
    return max(candidates, key=lambda p: p.stat().st_mtime)


def main():
    parser = argparse.ArgumentParser(
        description="Merge the multi-member JSON results from query.py into xlsx"
    )
    parser.add_argument(
        "--tmp-dir",
        help="Intermediate result directory produced by query.py (default: auto-pick the latest .asset-query-tmp-* in the cwd)",
    )
    parser.add_argument("--output", help="Output xlsx filename (default {type}-merged-{date}.xlsx)")
    parser.add_argument(
        "--keep-tmp",
        action="store_true",
        help="Keep the intermediate JSON directory after merging (cleaned up by default)",
    )
    args = parser.parse_args()
    tmp_dir = Path(args.tmp_dir) if args.tmp_dir else _latest_tmp_dir()
    merge(tmp_dir, output=args.output, keep_tmp=args.keep_tmp)


if __name__ == "__main__":
    main()