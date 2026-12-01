#!/usr/bin/env python3
"""
perf_baseline_diagnosis.py -- Entry script: ECS performance-baseline /
stress-test "below nominal spec" read-only diagnosis
===========================================================================
SECURITY / SCOPE (READ-ONLY enforcement):
  * Cloud side: this script ONLY invokes the whitelisted read-only actions
    `ecs DescribeInstances`, `ecs DescribeInstanceTypes`,
    `cms DescribeMetricLast` and `sts GetCallerIdentity` through the shared
    _cli layer. Every other action is refused by design.
  * Guest side: this script NEVER executes anything inside an instance.
    In-guest readings (free -h, dmidecode, top/atop replay, speedtest/iperf,
    Windows device manager screenshots) are only ever run BY THE CUSTOMER
    after the skill explains each command's purpose, read-only nature and
    reversibility; the customer pastes the readings back via
    --customer-reading and this script interprets them.
  * Credentials: resolved exclusively by the aliyun CLI default credential
    chain; no AK/SK/token is read, printed or passed anywhere.

WHAT IT DOES (fixed data-collection order; no step may be skipped):
  1. identity pre-check (sts GetCallerIdentity, UID used as a label only);
  2. cloud-side inventory per instance (ecs DescribeInstances);
  3. spec upper bounds per observed instance type (ecs DescribeInstanceTypes);
  4. CloudMonitor window readings (cms DescribeMetricLast, defaults
     CPUUtilization + InternetOutRate under acs_ecs_dashboard);
  5. three-source comparison (spec caliber vs cloud metric vs the
     customer-pasted guest/client readings) with a per-axis verdict;
  6. evidence package + handoff wording when the residual cause is outside
     read-only cloud visibility (host layer, ISP link, application layer).

Every failure degrades gracefully: a [WARN] line on stderr, an entry in
errors[], and a "Graceful Degradation Log" section in the report. The run
ends with the contract lines `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION:`.

Usage examples:
  python3 scripts/perf_baseline_diagnosis.py \
      --region-id cn-hangzhou --instance-id i-bp1example0001 \
      --symptom memory --customer-reading free_total_gib=1.6
  python3 scripts/perf_baseline_diagnosis.py \
      --region-id cn-hangzhou --instance-id i-bp1example0001 \
      --instance-id i-bp1example0002 --symptom compute --json
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys

import _cli
from _constants import (
    API_VERSIONS,
    ALLOWED_ACTIONS,
    BANDWIDTH_CALIBER,
    BURSTABLE_OR_SHARED_TYPE_PREFIXES,
    CMS_DEFAULT_METRICS,
    CMS_MAX_LENGTH,
    CMS_NAMESPACE_ECS,
    CONNECTION_CALIBER,
    CPU_DISCLOSURE_CALIBER,
    EVIDENCE_PACKAGE_FIELDS,
    HANDOFF_MAP,
    INSTANT_FREEZE_CALIBER,
    MAX_COMPARE_INSTANCES,
    MEMORY_CALIBER,
    PTS_ENTRY,
    SWAS_NOTE,
)

_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{2,24}$")
_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,24}$")
_READING_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

SYMPTOM_AXES = ("auto", "memory", "bandwidth", "compute", "spec")


# ---------------------------------------------------------------------------
# Pure calculation helpers (unit-testable; boundary asserts at the bottom)
# ---------------------------------------------------------------------------

def mbps_to_kbytes_per_sec(mbps: float) -> float:
    """Theoretical download conversion used in tickets: 1 Mbps ~ 128 KB/s."""
    return mbps * 128.0


def kbytes_per_sec_to_mbps(kbytes_per_sec: float) -> float:
    """Inverse of mbps_to_kbytes_per_sec (128 KB/s ~ 1 Mbps)."""
    return kbytes_per_sec * 8.0 / 1000.0


def kbps_to_mbps(kbit_per_sec: float) -> float:
    """DescribeInstanceTypes bandwidth fields are reported in Kbit/s."""
    return kbit_per_sec / 1000.0


def bits_per_sec_to_mbps(bit_per_sec: float) -> float:
    """CloudMonitor rate metrics are reported in bit/s."""
    return bit_per_sec / 1_000_000.0


def pct_below(spec: float, observed: float) -> float:
    """Percentage by which `observed` falls below `spec` (0 when not below)."""
    if spec <= 0:
        return 0.0
    return max(0.0, (spec - observed) / spec * 100.0)


def series_class(instance_type: str) -> str:
    """HEURISTIC only: shared/burstable vs dedicated-assumed.

    The report always instructs the reader to confirm against the official
    instance-family overview; this never carries a conclusion by itself.
    """
    lowered = (instance_type or "").lower()
    for prefix in BURSTABLE_OR_SHARED_TYPE_PREFIXES:
        if lowered.startswith(prefix):
            return ("shared/burstable series (heuristic by type prefix "
                    "'%s'): published performance is a baseline with "
                    "possible jitter -- confirm against the instance-family "
                    "overview" % prefix)
    return ("dedicated-assumed series (heuristic: no shared/burstable "
            "prefix matched) -- confirm against the instance-family overview")


def to_float(value: str):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _dig(obj, path, default=None):
    """Walk a nested dict along `path`; return `default` on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def _fmt_ts_ms(millis) -> str:
    """Render an epoch-milliseconds stamp as a UTC string (display only)."""
    try:
        moment = datetime.datetime.fromtimestamp(
            int(millis) / 1000.0, datetime.timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return "N/A"
    return moment.strftime("%Y-%m-%d %H:%M:%S UTC")


def _ensure_allowed(product: str, action: str) -> None:
    """Hard whitelist gate; anything else is a programming error, refused."""
    if (product, action) not in ALLOWED_ACTIONS:
        raise RuntimeError(
            f"action {product} {action} is not on this read-only skill's "
            "whitelist and will not be called"
        )


# ---------------------------------------------------------------------------
# Evidence collection (each step degrades, never aborts the whole run)
# ---------------------------------------------------------------------------

def fetch_instances(instance_ids, region, profile, log):
    """One DescribeInstances call carrying all requested ids."""
    params = {
        "RegionId": region,
        "InstanceIds": json.dumps(list(instance_ids)),
        "PageSize": 50,
    }
    _ensure_allowed("ecs", "DescribeInstances")
    try:
        body = _cli.call("ecs", "DescribeInstances", params,
                         region=region, profile=profile)
    except _cli.CliError as e:
        log.warn(f"DescribeInstances failed: {e.code or ''} {e}".strip())
        return []
    found = _dig(body, ["Instances", "Instance"], []) or []
    if not isinstance(found, list):
        found = [found]
    got_ids = {str(item.get("InstanceId") or "") for item in found}
    missing = [i for i in instance_ids if i not in got_ids]
    if missing:
        log.warn(
            "instances not returned by DescribeInstances in region %s: %s "
            "-- verify the RegionId (InvalidInstanceId.NotFound class) or "
            "consider that a lightweight (Simple Application Server) plan "
            "is not an ECS resource" % (region, ", ".join(missing))
        )
    if instance_ids:
        # A response that answers with instances nobody asked about is not
        # evidence for these ids: the baseline stays on the requested records.
        wanted = {str(i) for i in instance_ids}
        found = [item for item in found
                 if str(item.get("InstanceId") or "") in wanted]
    return found


def fetch_spec_rows(instance_types, region, profile, log):
    """Batch DescribeInstanceTypes for the observed instance types."""
    unique = sorted({t for t in instance_types if t})
    if not unique:
        return {}
    params = {"RegionId": region}
    for index, type_name in enumerate(unique[:20], start=1):
        params[f"InstanceTypes.{index}"] = type_name
    _ensure_allowed("ecs", "DescribeInstanceTypes")
    try:
        body = _cli.call("ecs", "DescribeInstanceTypes", params,
                         region=region, profile=profile)
    except _cli.CliError as e:
        log.warn(f"DescribeInstanceTypes failed: {e.code or ''} {e}".strip())
        return {}
    rows = _dig(body, ["InstanceTypes", "InstanceType"], []) or []
    if not isinstance(rows, list):
        rows = [rows]
    return {str(row.get("InstanceTypeId") or ""): row for row in rows}


def fetch_metrics(instance_ids, region, profile, metrics, start, end, log):
    """Latest CloudMonitor datapoints per instance x metric."""
    readings = []
    _ensure_allowed("cms", "DescribeMetricLast")
    for instance_id in instance_ids:
        for metric in metrics:
            params = {
                "Namespace": CMS_NAMESPACE_ECS,
                "MetricName": metric,
                "Dimensions": json.dumps([{"instanceId": instance_id}]),
                "Length": CMS_MAX_LENGTH,
            }
            if start:
                params["StartTime"] = start
            if end:
                params["EndTime"] = end
            try:
                body = _cli.call("cms", "DescribeMetricLast", params,
                                 region=region, profile=profile)
            except _cli.CliError as e:
                log.warn(
                    f"DescribeMetricLast {metric} for {instance_id} failed: "
                    f"{e.code or ''} {e}".strip()
                )
                log.degradations.append(
                    f"metric {metric} (instance {instance_id}): no data "
                    f"from CloudMonitor ({e.code or 'error'}); confirm the "
                    "metric name/window in the CloudMonitor console and "
                    "re-run -- the skill does not guess metric names"
                )
                continue
            raw = body.get("Datapoints") or "[]"
            try:
                points = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                points = []
            if not points:
                log.warn(f"DescribeMetricLast {metric} for {instance_id}: "
                         "empty datapoints for this window")
                log.degradations.append(
                    f"metric {metric} (instance {instance_id}): empty "
                    "datapoints for the requested window; widen the window "
                    "or confirm the metric applies to this instance"
                )
                continue
            latest = points[-1] if isinstance(points, list) else {}
            readings.append({
                "instanceId": instance_id,
                "metric": metric,
                "latest": latest,
                "point_count": len(points) if isinstance(points, list) else 0,
            })
    return readings


# ---------------------------------------------------------------------------
# Degradation log helper
# ---------------------------------------------------------------------------

class RunLog:
    """Collects [WARN] stderr lines and report-visible degradation notes."""

    def __init__(self):
        self.warnings = []
        self.degradations = []

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"[WARN] {message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Comparison / verdict builders
# ---------------------------------------------------------------------------

def _num_from(reading_key: str, readings: dict):
    value = readings.get(reading_key)
    if value is None:
        return None
    return to_float(str(value))


def choose_axes(symptom: str, readings: dict):
    """auto-symptom routing from the customer-pasted reading keys."""
    if symptom != "auto":
        return [symptom]
    axes = []
    if any(k in readings for k in ("free_total_gib", "free_available_gib",
                                   "dmidecode_mem_gib")):
        axes.append("memory")
    if any(k in readings for k in ("download_mbps", "download_kbytes_per_sec",
                                   "upload_mbps")):
        axes.append("bandwidth")
    if any(k in readings for k in ("bench_slowdown_factor",
                                   "local_bench_ratio")):
        axes.append("compute")
    if any(k in readings for k in ("connection_claim", "concurrent_users")):
        axes.append("spec")
    return axes or list(SYMPTOM_AXES[1:])


def verdict_memory(instances, spec_rows, readings, out):
    spec_mem = None
    spec_type = ""
    for instance in instances:
        type_name = str(instance.get("InstanceType") or "")
        row = spec_rows.get(type_name) or {}
        mem = to_float(str(row.get("MemorySize") or ""))
        if mem:
            spec_mem = mem
            spec_type = type_name
            break
    os_mem = _num_from("free_total_gib", readings)
    dmidecode_mem = _num_from("dmidecode_mem_gib", readings)
    out("  MEMORY axis:")
    if spec_mem is None:
        out("    spec memory not available -> cannot compare; degraded "
            "path only. Ask for the purchased spec or fix the spec query.")
        return "inconclusive"
    out(f"    purchased spec: {spec_mem:g} GiB (instance type {spec_type})")
    if os_mem is None:
        out("    no OS-visible reading pasted yet -> ask the customer to "
            "run `free -h` themselves and paste the Mem total.")
        return "await-customer-reading"
    gap = pct_below(spec_mem, os_mem)
    out(f"    OS-visible total: {os_mem:g} GiB -> {gap:.1f}% below spec")
    out(f"    caliber: {MEMORY_CALIBER}")
    if dmidecode_mem is not None:
        out(f"    dmidecode cross-check pasted: {dmidecode_mem:g} GiB "
            f"(physical presentation to the OS)")
    if os_mem <= spec_mem:
        out("    verdict: CALIBER-DIFFERENCE (reservation direction). This "
            "pattern matches the documented system-reservation caliber; no "
            "configuration shortfall is indicated. Confidence: medium-high "
            "given the pasted OS reading; final confirmation of the exact "
            "reserved ratio requires the family-specific documentation.")
        return "caliber"
    out("    verdict: OS shows MORE than the spec -- inconsistent; recheck "
        "which instance the reading came from. Confidence: low.")
    return "inconsistent"


def verdict_bandwidth(instances, spec_rows, metrics, readings, out):
    out("  BANDWIDTH axis:")
    download_mbps = _num_from("download_mbps", readings)
    kbytes = _num_from("download_kbytes_per_sec", readings)
    if download_mbps is None and kbytes is not None:
        download_mbps = kbytes_per_sec_to_mbps(kbytes)
        out(f"    pasted {kbytes:g} KB/s converted at the 128 KB/s per 1 "
            f"Mbps caliber -> {download_mbps:.2f} Mbps")
    sold = None
    for instance in instances:
        bw = to_float(str(instance.get("InternetMaxBandwidthOut") or ""))
        if bw:
            sold = bw
            out(f"    sold public bandwidth cap: {bw:g} Mbps "
                f"(InternetChargeType={instance.get('InternetChargeType') or 'N/A'}; "
                f"pay-by-traffic caps behave as peak figures)")
            break
    cap_readings = [m for m in metrics if m["metric"] == "InternetOutRate"]
    for item in cap_readings:
        latest = item["latest"] or {}
        maximum = to_float(str(latest.get("Maximum") or latest.get("Average") or ""))
        if maximum is None:
            continue
        mbps = bits_per_sec_to_mbps(maximum)
        out(f"    CloudMonitor InternetOutRate max for {item['instanceId']}: "
            f"{mbps:.2f} Mbps at {_fmt_ts_ms(latest.get('timestamp'))}")
        if sold and mbps >= 0.9 * sold:
            out(f"    verdict: cloud-side egress reached the sold cap "
                f"({sold:g} Mbps) during the window -> the cap, not a "
                f"fault, explains throttled throughput. Upgrade path is a "
                f"manual bandwidth change (console); this read-only skill "
                f"only cites the guidance.")
            return "cap-reached"
    if download_mbps is not None and sold:
        ratio = download_mbps / sold * 100.0
        out(f"    customer-measured download: {download_mbps:.2f} Mbps "
            f"= {ratio:.1f}% of the sold cap")
        if ratio >= 80.0:
            out("    verdict: measured throughput is consistent with the "
                "sold cap -> unit-caliber or expectation mismatch.")
            return "caliber"
    out("    caliber: " + BANDWIDTH_CALIBER)
    out("    next: ask the customer to run their own client-side test "
        "(speedtest / scp / iperf -- client actions, never executed here) "
        "and paste both endpoint and result; application-layer bottlenecks "
        "(security group ports, server limits) must be excluded first.")
    return "await-customer-reading"


def verdict_compute(instances, spec_rows, metrics, readings, out):
    out("  COMPUTE axis (stress-test / benchmark below expectation):")
    for instance in instances:
        type_name = str(instance.get("InstanceType") or "")
        out(f"    {instance.get('InstanceId')}: {type_name} -> "
            + series_class(type_name))
    factor = _num_from("bench_slowdown_factor", readings)
    if factor is not None:
        out(f"    reported slowdown vs baseline: x{factor:g}")
    out(f"    caliber: {CPU_DISCLOSURE_CALIBER}")
    out(f"    caliber: {INSTANT_FREEZE_CALIBER}")
    cpu_caps = [m for m in metrics if m["metric"] == "CPUUtilization"]
    for item in cpu_caps:
        latest = item["latest"] or {}
        average = to_float(str(latest.get("Average") or ""))
        if average is not None:
            out(f"    CloudMonitor CPUUtilization latest average for "
                f"{item['instanceId']}: {average:g}% at "
                f"{_fmt_ts_ms(latest.get('timestamp'))} (minute-granularity "
                "average -- sub-minute stalls are invisible by design)")
    out("    verdict path: if the two compared instances differ in series "
        "(shared vs dedicated), the series caliber alone may explain the "
        "gap; single-core ns/us-level gaps and host-layer contention "
        "CANNOT be concluded from read-only cloud APIs. Prepare the "
        "evidence package and hand off to a backend engineer (this is the "
        "same exit support uses in tickets).")
    return "handoff-possible"


def verdict_spec(instances, spec_rows, readings, out):
    out("  SPEC-PARAMETER axis (connections / capacity interpretation):")
    for type_name, row in spec_rows.items():
        pps = row.get("InstancePpsRx")
        conn = row.get("Connection")
        pps_text = "N/A (not returned)" if pps is None else str(pps)
        conn_text = "N/A (not returned)" if conn is None else str(conn)
        out(f"    {type_name}: published PPS/connections fields: "
            f"InstancePpsRx={pps_text}, Connection={conn_text} -- "
            "interpret only the fields the API actually returns")
    out(f"    caliber: {CONNECTION_CALIBER}")
    out(f"    {PTS_ENTRY} (tool deep-dives and billing are outside this "
        "skill; entry + doc pointer only)")
    return "caliber"


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def build_report(region, instances, spec_rows, metrics, readings, axes,
                 log, uid, auto_filled, requested_ids):
    lines = []
    out = lines.append
    out("=" * 72)
    out(" ECS PERFORMANCE-BASELINE DIAGNOSIS (cloud-side read-only pass)")
    out("=" * 72)
    out(f"Account UID (auto-derived via sts:GetCallerIdentity): "
        f"{uid or 'UNAVAILABLE (identity step degraded)'}")
    out(f"Region: {region}   API versions: ecs={API_VERSIONS['ecs']} "
        f"cms={API_VERSIONS['cms']}")
    out(f"Symptom axes evaluated: {', '.join(axes)}")
    out("Auto-filled / declared inputs: "
        + "; ".join(auto_filled) if auto_filled
        else "Auto-filled / declared inputs: none")

    out("")
    out("[1] Cloud-side inventory (ecs DescribeInstances)")
    if not instances:
        out("    no ECS instance returned in this region for the requested "
            "ids -> see degradation log; region mismatch and lightweight "
            "(Simple Application Server) plans are the two usual causes. "
            + SWAS_NOTE)
    for instance in instances:
        out(f"    - {instance.get('InstanceId')} ({instance.get('InstanceName') or 'unnamed'}): "
            f"type={instance.get('InstanceType')} status={instance.get('Status')} "
            f"zone={_dig(instance, ['ZoneId', 'ZoneId']) or instance.get('ZoneId') or 'N/A'} "
            f"charge={instance.get('InstanceChargeType')} "
            f"public-bw-out={instance.get('InternetMaxBandwidthOut')} Mbps "
            f"({instance.get('InternetChargeType') or 'N/A'})")
        out(f"      OS platform: {instance.get('OSType') or 'N/A'} / "
            f"{instance.get('OSName') or 'N/A'} -- ALL follow-up guidance "
            "must match this platform (Windows customers must not receive "
            "Linux instructions and vice versa)")

    out("")
    out("[2] Spec upper bounds (ecs DescribeInstanceTypes)")
    if not spec_rows:
        out("    no spec rows returned -> comparisons rely on the instance "
            "record only (degraded).")
    for type_name, row in spec_rows.items():
        bw_tx = to_float(str(row.get("InstanceBandwidthTx") or ""))
        bw_note = (f", bandwidth Tx {bw_tx:g} Kbit/s "
                   f"(about {kbps_to_mbps(bw_tx):g} Mbit/s; unit per the "
                   f"DescribeInstanceTypes documentation)") if bw_tx else ""
        out(f"    - {type_name}: {row.get('CpuCoreCount', 'N/A')} vCPU, "
            f"{row.get('MemorySize', 'N/A')} GiB{bw_note}, "
            f"processor family: {row.get('PhysicalProcessorModel') or 'N/A'}")
        out(f"      {series_class(type_name)}")

    out("")
    out("[3] CloudMonitor window readings (cms DescribeMetricLast, "
        "namespace %s)" % CMS_NAMESPACE_ECS)
    if not metrics:
        out("    no metric datapoints collected -> the CPU/bandwidth "
            "\"was it saturated in the window\" question stays open; ask "
            "the customer to confirm the window and metric names from the "
            "CloudMonitor console, then re-run.")
    for item in metrics:
        latest = item["latest"] or {}
        rendered = []
        for field in ("Average", "Maximum", "Minimum"):
            value = to_float(str(latest.get(field) or ""))
            if value is not None:
                rendered.append(f"{field}={value:g}")
        unit = latest.get("unit") or latest.get("Unit") or ""
        out(f"    - {item['instanceId']} {item['metric']}: "
            f"{' '.join(rendered) or 'no value fields'} {unit}".rstrip()
            + f" (latest of {item['point_count']} datapoints, at "
            f"{_fmt_ts_ms(latest.get('timestamp'))})")

    out("")
    out("[4] Customer-reported guest/client readings (paste-back; this "
        "skill executes nothing inside the instance)")
    if not readings:
        out("    none pasted yet. The decisive readings are cloud-invisible:")
        out("      OS-visible memory: `free -h` / `dmidecode -t memory | grep Size:`")
        out("      CPU flags/model: `lscpu`; Windows: device manager screenshot")
        out("      transient history: atop replay (customer installs it "
            "themselves after being told exactly what it does)")
        out("      client throughput: speedtest / scp / iperf run by the "
            "customer, never by this skill")
        out("    Each command must first be explained to the customer "
            "(what it does, read-only nature, reversibility) -- see "
            "references/lowrisk-commands.md for the sanctioned wording.")
    for key in sorted(readings):
        out(f"    - {key} = {readings[key]}")

    out("")
    out("[5] Three-source comparison & caliber verdicts")
    verdicts = {}
    if "memory" in axes:
        verdicts["memory"] = verdict_memory(instances, spec_rows, readings, out)
    if "bandwidth" in axes:
        verdicts["bandwidth"] = verdict_bandwidth(instances, spec_rows,
                                                  metrics, readings, out)
    if "compute" in axes:
        verdicts["compute"] = verdict_compute(instances, spec_rows, metrics,
                                              readings, out)
    if "spec" in axes:
        verdicts["spec"] = verdict_spec(instances, spec_rows, readings, out)

    out("")
    out("[6] Handoff & scope boundary")
    if any(v in ("handoff-possible", "await-customer-reading")
           for v in verdicts.values()) or not readings:
        out("    " + HANDOFF_MAP["backend-host"])
    out("    " + HANDOFF_MAP["resource-bottleneck"])
    out("    " + HANDOFF_MAP["network-quality"])
    out("    " + HANDOFF_MAP["disk-io"])
    out("    (full adjacency table: references/handoff-map.md)")

    out("")
    out("[7] Evidence package (fill every line before any handoff; "
        "references/evidence-package-template.md)")
    for field in EVIDENCE_PACKAGE_FIELDS:
        out(f"    - {field}")

    out("")
    out("[8] Confidence & uncovered (mandatory footer)")
    out("    Conclusions above use ONLY: values returned by the four "
        "whitelisted read-only APIs, customer-pasted readings, and the "
        "embedded caliber knowledge. Confidence per verdict is stated "
        "inline.")
    out("    Cloud-side read-only data cannot observe: guest OS internals, "
        "process-level history, client-side throughput, host-layer "
        "contention, ISP/cross-border link quality, Windows GUI device "
        "state. Where a verdict depends on those, this skill hands off -- "
        "it never concludes silently. Results cover only resources visible "
        "to the current credential account in the given region (cross-"
        "account diagnosis is not supported).")

    out("")
    out("Graceful Degradation Log")
    if not log.degradations and not log.warnings:
        out("    (none -- every evidence step succeeded)")
    for note in log.degradations:
        out(f"    - {note}")
    for warning in log.warnings:
        out(f"    - [stderr mirror] {warning}")

    out("")
    out("Summary")
    out("-------")
    out(f"Requested instances: {', '.join(requested_ids)} in {region}.")
    found = len(instances)
    out(f"ECS inventory found: {found}/{len(requested_ids)}.")
    if readings:
        out("Three-source comparison completed with pasted readings; see "
            "verdicts in section [5].")
    else:
        out("Comparison is partial: guest/client readings have not been "
            "pasted back yet, so caliber verdicts are prepared but the "
            "final judgement awaits the customer's own read-only command "
            "output.")
    return lines, verdicts


# ---------------------------------------------------------------------------
# Boundary asserts for the pure helpers (normal / boundary / invalid)
# ---------------------------------------------------------------------------

assert mbps_to_kbytes_per_sec(1) == 128.0
assert abs(kbytes_per_sec_to_mbps(128) - 1.024) < 1e-9
assert kbps_to_mbps(1000) == 1.0
assert bits_per_sec_to_mbps(2_097_152) > 2.0
assert pct_below(2.0, 1.6) == 20.0 or abs(pct_below(2.0, 1.6) - 20.0) < 1e-6
assert pct_below(2.0, 2.5) == 0.0
assert pct_below(0.0, 1.0) == 0.0
assert to_float("x") is None and to_float("1.5") == 1.5
assert _dig({"a": {"b": 3}}, ["a", "b"]) == 3
assert _dig({"a": 1}, ["a", "b"], "N/A") == "N/A"
assert _fmt_ts_ms("bad") == "N/A"
assert "shared/burstable" in series_class("ecs.u1-c1m2.xlarge")
assert "dedicated-assumed" in series_class("ecs.hfc6.xlarge")
assert "shared/burstable" in series_class("ECS.T6.LARGE".lower())


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="perf_baseline_diagnosis.py",
        description=(
            "Cloud-side read-only comparison for ECS performance-baseline / "
            "stress-test 'below nominal spec' disputes: spec vs CloudMonitor "
            "vs customer-pasted readings, with caliber verdicts, evidence "
            "package and handoff wording. Performs NO change and executes "
            "NOTHING inside any instance."
        ),
    )
    parser.add_argument("--region-id", required=True,
                        help="Alibaba Cloud region id, e.g. cn-hangzhou")
    parser.add_argument("--instance-id", action="append", required=True,
                        metavar="ID",
                        help=f"ECS instance id to check; repeat up to "
                             f"{MAX_COMPARE_INSTANCES} times to compare "
                             f"instances side by side")
    parser.add_argument("--symptom", choices=SYMPTOM_AXES, default="auto",
                        help="symptom axis; auto routes from the pasted "
                             "reading keys")
    parser.add_argument("--customer-reading", action="append", default=[],
                        metavar="KEY=VALUE",
                        help="one reading the customer ran and pasted "
                             "themselves, e.g. free_total_gib=1.6 or "
                             "download_kbytes_per_sec=90")
    parser.add_argument("--metrics", default=",".join(CMS_DEFAULT_METRICS),
                        help="comma-separated CloudMonitor metric names "
                             "(default: the CPU/bandwidth pair confirmed in "
                             "references/spec-calibers.md)")
    parser.add_argument("--start-time", default=None,
                        help="CloudMonitor window start (format per the "
                             "CloudMonitor API docs; omit for latest only)")
    parser.add_argument("--end-time", default=None,
                        help="CloudMonitor window end (same format)")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true",
                        help="machine-readable report (same content)")
    return parser


def _run_selftest() -> int:
    """Offline regression lock: pure core + contract guards."""
    results = {"pass": 0, "fail": 0}

    def check(name, got, want):
        if got == want:
            results["pass"] += 1
        else:
            results["fail"] += 1
            print("FAIL {0}: got {1!r} want {2!r}".format(name, got, want))

    # --- unit conversions ---
    check("mbps_to_kb", mbps_to_kbytes_per_sec(100), 12800.0)
    check("kb_to_mbps", round(kbytes_per_sec_to_mbps(1000), 3), 8.0)
    check("kbps_to_mbps", kbps_to_mbps(5000), 5.0)
    check("bits_to_mbps", bits_per_sec_to_mbps(1_000_000), 1.0)
    check("mbps_to_kb_zero", mbps_to_kbytes_per_sec(0), 0.0)
    check("bits_to_mbps_zero", bits_per_sec_to_mbps(0), 0.0)

    # --- pct_below ---
    check("pct_below_20", pct_below(100, 80), 20.0)
    check("pct_below_over", pct_below(100, 120), 0.0)
    check("pct_below_zero_spec", pct_below(0, 50), 0.0)
    check("pct_below_neg_spec", pct_below(-1, 0), 0.0)
    check("pct_below_exact", pct_below(100, 100), 0.0)

    # --- series_class ---
    check("sc_burstable_t6", "shared/burstable" in series_class("ecs.t6-c1m1.large"), True)
    check("sc_burstable_u1", "shared/burstable" in series_class("ecs.u1-c1m2.xlarge"), True)
    check("sc_dedicated", "dedicated-assumed" in series_class("ecs.g7.xlarge"), True)
    check("sc_empty", "dedicated-assumed" in series_class(""), True)
    check("sc_none", "dedicated-assumed" in series_class(None), True)
    check("sc_case", series_class("ECS.T6.LARGE") == series_class("ecs.t6.large"), True)

    # --- to_float ---
    check("tf_valid", to_float("3.14"), 3.14)
    check("tf_int", to_float(42), 42.0)
    check("tf_none", to_float(None), None)
    check("tf_bad", to_float("xyz"), None)

    # --- _dig ---
    check("dig_found", _dig({"a": {"b": {"c": 7}}}, ["a", "b", "c"]), 7)
    check("dig_miss", _dig({"a": 1}, ["a", "b"], "X"), "X")
    check("dig_zero_value", _dig({"a": 0}, ["a"]), 0)
    check("dig_none_value", _dig({"a": None}, ["a"], "D"), "D")
    check("dig_empty_path", _dig({"a": 1}, []), {"a": 1})

    # --- _fmt_ts_ms ---
    check("fmt_ts_valid", "2024" in _fmt_ts_ms(1704067200000), True)
    check("fmt_ts_none", _fmt_ts_ms(None), "N/A")
    check("fmt_ts_str", _fmt_ts_ms("abc"), "N/A")
    check("fmt_ts_neg", "1969" in _fmt_ts_ms(-1), True)

    # --- _num_from ---
    check("nf_found", _num_from("cpu", {"cpu": "95.2"}), 95.2)
    check("nf_missing", _num_from("gpu", {"cpu": "50"}), None)
    check("nf_bad_value", _num_from("cpu", {"cpu": "N/A"}), None)

    # --- choose_axes ---
    check("ca_explicit", choose_axes("memory", {}), ["memory"])
    check("ca_auto_from_readings", choose_axes("auto", {"free_total_gib": "1"}), ["memory"])
    check("ca_auto_no_match", set(choose_axes("auto", {"mem_used_pct": "95"})),
          set(SYMPTOM_AXES[1:]))
    check("ca_auto_no_readings", len(choose_axes("auto", {})) >= 4, True)

    # --- _ensure_allowed ---
    try:
        _ensure_allowed("ecs", "StopInstance")
        check("ea_denies_stop", False, True)
    except RuntimeError as exc:
        check("ea_denies_stop", "not on this read-only skill" in str(exc), True)

    # --- contract guards ---
    src = open(__file__, encoding="utf-8").read()
    check("exit_propagated", "sys.exit(main())" in src and "\n    main()\n" not in src, True)

    print("selftest: {0} passed, {1} failed".format(results["pass"], results["fail"]))
    return 1 if results["fail"] else 0


def main(argv=None) -> int:
    if argv is None and "--selftest" in sys.argv:
        return _run_selftest()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    log = RunLog()

    # ---- input validation (never guess mandatory values) ----
    region = args.region_id.strip()
    if not _REGION_RE.match(region):
        print(f"[ERROR] invalid region id: {region!r}", file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: ask the user for a valid region id (e.g. "
              "cn-hangzhou) and re-run")
        return 1
    instance_ids = []
    for raw in args.instance_id:
        value = raw.strip()
        if not _INSTANCE_ID_RE.match(value):
            print(f"[ERROR] invalid instance id: {value!r} (expected i-...)",
                  file=sys.stderr)
            print("\nSTATUS: FAIL")
            print("NEXT_ACTION: ask the user for the exact i-prefixed "
                  "instance id")
            return 1
        if value not in instance_ids:
            instance_ids.append(value)
    if len(instance_ids) > MAX_COMPARE_INSTANCES:
        print(f"[ERROR] at most {MAX_COMPARE_INSTANCES} instances per run",
              file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: re-run with fewer --instance-id values")
        return 1

    readings = {}
    for pair in args.customer_reading:
        if "=" not in pair:
            log.warn(f"ignoring malformed --customer-reading (no '='): "
                     f"{pair!r}")
            continue
        key, _, value = pair.partition("=")
        key = key.strip().lower()
        value = value.strip()[:200]
        if not _READING_KEY_RE.match(key) or not value:
            log.warn(f"ignoring malformed reading key/value: {pair!r}")
            continue
        readings[key] = value

    auto_filled = []
    if args.symptom == "auto":
        auto_filled.append("symptom axis auto-selected from pasted reading "
                           "keys" if readings else
                           "symptom axis defaulted to all four axes (no "
                           "readings pasted yet)")
    metrics = [m.strip() for m in args.metrics.split(",") if m.strip()]
    if not args.start_time and not args.end_time:
        auto_filled.append("CloudMonitor window defaulted to the latest "
                           "sample per metric (no start/end given)")

    _cli.check_cli_available()

    # ---- Step 1: identity ----
    uid = _cli.resolve_account_id(region=region, profile=args.profile)
    if not uid:
        log.degradations.append(
            "sts GetCallerIdentity unavailable: account label omitted; "
            "check the aliyun CLI default credential chain (run "
            "`aliyun configure`); never pass AK/SK manually"
        )

    # ---- Step 2..4: fixed evidence order ----
    instances = fetch_instances(instance_ids, region, args.profile, log)
    spec_rows = {}
    if instances:
        spec_rows = fetch_spec_rows(
            [str(i.get("InstanceType") or "") for i in instances],
            region, args.profile, log)
    metrics_data = []
    if instances and metrics:
        metrics_data = fetch_metrics(instance_ids, region, args.profile,
                                     metrics, args.start_time, args.end_time,
                                     log)

    axes = choose_axes(args.symptom, readings)
    lines, verdicts = build_report(region, instances, spec_rows, metrics_data,
                                   readings, axes, log, uid, auto_filled,
                                   instance_ids)

    # ---- status contract ----
    if not instances:
        status = "FAIL"
        next_action = ("confirm the region and instance id with the user "
                       "(InvalidInstanceId.NotFound class) and check "
                       "whether the resource is actually a Simple "
                       "Application Server plan; re-run once corrected")
    elif log.degradations or not readings:
        status = "DEGRADED"
        next_action = ("explain to the customer which read-only commands "
                       "to run inside the instance (references/"
                       "lowrisk-commands.md), collect the pasted readings, "
                       "re-run with --customer-reading, then deliver the "
                       "final three-source report")
    else:
        status = "OK"
        next_action = ("relay the report verbatim with per-verdict "
                       "confidence; where a verdict is 'handoff-possible', "
                       "attach the completed evidence package and use the "
                       "references/handoff-map.md wording")
    for line in lines:
        print(line)
    print(f"STATUS: {status}")
    print(f"NEXT_ACTION: {next_action}")

    if args.json:
        payload = {
            "status": status,
            "next_action": next_action,
            "region": region,
            "uid": uid or None,
            "instances": instances,
            "spec_rows": spec_rows,
            "metrics": metrics_data,
            "customer_readings": readings,
            "axes": axes,
            "verdicts": verdicts,
            "auto_filled": auto_filled,
            "degradations": log.degradations,
            "warnings": log.warnings,
            "evidence_package_fields": EVIDENCE_PACKAGE_FIELDS,
        }
        print(json.dumps(payload, indent=2, default=str))

    return 0 if status in ("OK", "DEGRADED") else 1


if __name__ == "__main__":
    sys.exit(main())
