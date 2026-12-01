#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the ECS performance-baseline skill
============================================================================
SECURITY: This skill is strictly READ-ONLY on the cloud side. It never reads,
prints, caches or passes any credential material; authentication is resolved
exclusively by the aliyun CLI default credential chain. No AK/SK handling
anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
every static reference value this skill needs (API metadata, CloudMonitor
metric defaults, spec-caliber explanations, the handoff map, the evidence
package fields) is embedded here as a Python constant. There are NO data
files in this skill's scripts/ directory.

The caliber texts below are distilled from the confirmed requirement document
for this tier (real support-ticket wording, product mechanisms, and the
official help-center pages cited in tickets). They explain measurement
calibers only; they never promise a numerical SLA that is not documented.
"""

# ---------------------------------------------------------------------------
# Skill identity / observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis: perf-baseline-diagnosis"

# Every OpenAPI call in this skill goes through _cli.call() with this UA:
#   AlibabaCloud-Agent-Skills/{skill-name}/{session-id}
UA_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session-id}"

# Per-call subprocess timeout in seconds (platform rule 7.6.1).
API_TIMEOUT_SECONDS = 60

# ---------------------------------------------------------------------------
# API metadata (verified against the tier's injected api-info contracts)
# ---------------------------------------------------------------------------

# Only these four actions may be invoked by this skill. Any other action is
# refused by design; see the API WHITELIST absolute rule in SKILL.md.
API_VERSIONS = {
    "ecs": "2014-05-26",
    "cms": "2019-01-01",
    "sts": "2015-04-01",
}

ALLOWED_ACTIONS = {
    ("ecs", "DescribeInstances"),
    ("ecs", "DescribeInstanceTypes"),
    ("cms", "DescribeMetricLast"),
    ("sts", "GetCallerIdentity"),
}

# CloudMonitor (cms) namespace for ECS dashboard metrics. Metric names and
# units follow the CloudMonitor metric reference; when a metric returns no
# datapoints the script degrades with a [WARN] line instead of guessing.
CMS_NAMESPACE_ECS = "acs_ecs_dashboard"

# Default metrics pulled for a performance-baseline window. Extend with
# --metrics only with names the customer confirms from the CloudMonitor
# console metric list (the instance OS memory metric requires the OS agent
# and is therefore NOT part of the defaults).
CMS_DEFAULT_METRICS = [
    "CPUUtilization",     # percent of vCPU capacity, 1-minute average
    "InternetOutRate",    # public egress throughput, bit/s
]

# Maximum number of instances to compare in one run.
MAX_COMPARE_INSTANCES = 4

# Upper bound for CloudMonitor datapoints kept per metric.
CMS_MAX_LENGTH = 1440

# ---------------------------------------------------------------------------
# Instance-series caliber notes (heuristic; always cross-checked in the report)
# ---------------------------------------------------------------------------
# Prefixes of instance types whose published caliber is shared / burstable
# (performance is not guaranteed to be stable; baseline credits apply).
# Anything else is treated as "dedicated assumption - verify with the
# instance-family overview doc". This is a HEURISTIC used for wording, never
# a hard conclusion.
BURSTABLE_OR_SHARED_TYPE_PREFIXES = (
    "ecs.t5", "ecs.t6", "ecs.s6", "ecs.e",
    "ecs.n4", "ecs.mn4", "ecs.xn4", "ecs.u1",
)

# ---------------------------------------------------------------------------
# Spec-caliber knowledge (customer-facing explanations; English only)
# ---------------------------------------------------------------------------

MEMORY_CALIBER = (
    "The memory size in an instance spec is the total usable memory of the "
    "instance, which includes what BIOS reservation, the running kernel and "
    "the Hypervisor consume; the memory visible inside the guest OS (for "
    "example the total shown by `free -h`) is therefore smaller than the "
    "purchased figure. The reserved ratio differs by instance family and "
    "generation because different series use different technology stacks. A "
    "gap between the purchased figure and the OS-visible figure, in this "
    "direction and of typical reservation size, is a caliber difference, not "
    "a configuration shortfall. Cross-check with `dmidecode -t memory | grep "
    "Size:` run BY THE CUSTOMER inside the instance: that command reads the "
    "physical memory presented to the OS."
)

BANDWIDTH_CALIBER = (
    "Public bandwidth sold as a peak figure (typical of Simple Application "
    "Server plans) is an upper bound, not a committed service level: during "
    "peak hours the effective rate can be dynamically limited and later "
    "recover. ECS fixed public bandwidth (pay-by-bandwidth billing) is the "
    "product line to recommend when a customer needs a committed rate. On "
    "ECS pay-by-traffic instances the sold figure is likewise a peak cap. "
    "CloudMonitor reports gateway-side aggregates in bit/s while downloads "
    "are read in KB/s: 1 Mbps equals about 128 KB/s of theoretical download "
    "speed, so a few-hundred-KB/s download on a few-Mbps line is consistent, "
    "and Mbps-to-KB/s unit confusion is the most common false alarm on this "
    "axis."
)

CONNECTION_CALIBER = (
    "The connection-count figure published with an instance spec is the "
    "network-stack connection-tracking upper bound of that spec (maximum "
    "concurrent TCP/UDP connections the underlying stack maintains). It is "
    "NOT a number of business users that can access the application at the "
    "same time: real concurrent-user capacity depends on the application, "
    "request size and keep-alive behavior, and the only sound way to "
    "establish it is a load test of the actual workload. For specs that "
    "publish no such figure, no guarantee is made and load testing is the "
    "stated path."
)

CPU_DISCLOSURE_CALIBER = (
    "ECS publishes the processor family of an instance type at series level "
    "(for example Intel Xeon Platinum); a more specific retail model number "
    "is not disclosed. Local-machine benchmark results (including WSL2 "
    "observations) CANNOT be converted to cloud CPU utilization or "
    "multiplied across environments: virtualization overhead, host "
    "scheduling, and shared versus dedicated series make cross-environment "
    "extrapolation invalid. For workloads that must exclude virtualization "
    "overhead entirely, bare-metal (ebm) families are the documented "
    "option -- presented as a spec-selection pointer, not a diagnosis."
)

INSTANT_FREEZE_CALIBER = (
    "CloudMonitor samples in minute-granularity averages. A short freeze or "
    "stall (seconds to a few minutes) can fall entirely between samples, so "
    "\"monitoring looked normal\" neither proves nor disproves a transient "
    "guest-side stall. Process-level history of such a moment is only "
    "recoverable from inside the guest with a continuously recording tool; "
    "installing one (for example atop) is a software-install action this "
    "skill never performs for the customer -- the official install guide is "
    "given instead, and after the customer installs it this skill's "
    "read-only comparison can be re-run to verify."
)

SWAS_NOTE = (
    "Simple Application Server (SAS-lightweight plans) is NOT visible to the "
    "ECS DescribeInstances / CloudMonitor ECS-metric channel used here. When "
    "the instance cannot be found in ECS under the checked region but the "
    "customer describes a lightweight-server plan, this skill explains the "
    "plan caliber (peak bandwidth, no bandwidth SLA) and points to the "
    "Simple Application Server console; it cannot pull cloud-side readings "
    "for that product line."
)

# ---------------------------------------------------------------------------
# Handoff map: adjacent symptom axes this skill must recognize and transfer
# (keys are stable identifiers; values are the customer-facing wording).
# ---------------------------------------------------------------------------

HANDOFF_MAP = {
    "resource-bottleneck": (
        "Process-level root cause of CPU / memory / load saturation (\"which "
        "process ate my CPU\", OOM, sustained high load): belongs to the "
        "resource-bottleneck diagnosis skill. This skill only compares "
        "spec-caliber versus measured readings."
    ),
    "network-quality": (
        "Packet loss, latency, ISP-link and cross-border access quality: "
        "belongs to the network-quality / cross-border link skills. This "
        "skill only explains the sold-bandwidth caliber and whether cloud "
        "monitoring shows the cap saturated."
    ),
    "disk-io": (
        "Disk IO / throughput tuning and performance-level changes after the "
        "spec ceiling is reached: belongs to the disk performance skill. "
        "This skill only checks the storage spec ceiling to decide "
        "\"below spec or not\" and stops there."
    ),
    "gpu-driver": (
        "GPU driver installation and device state: belongs to the GPU / "
        "heterogeneous-instance skill. Windows device-manager evidence must "
        "come from customer screenshots."
    ),
    "boot-recovery": (
        "Boot failure, fsck repair and configuration fixes: belong to the "
        "fault-recovery skills; they require write operations this "
        "read-only skill never performs."
    ),
    "backend-host": (
        "Suspected host-level contention or scheduling jitter after the "
        "cloud + guest readings were compared and no caliber explanation "
        "remains: only a backend engineer with host-side visibility can "
        "conclude. Submit the evidence package listed in "
        "references/evidence-package-template.md through a support ticket."
    ),
    "lifecycle-billing": (
        "Disk expansion, OS reinstallation, migration, order/billing and "
        "deployment-guide questions: out of this skill's scope; route to "
        "the corresponding product skill or general console guidance."
    ),
}

# ---------------------------------------------------------------------------
# Evidence package fields (prepared when a conclusion needs backend/host
# visibility; mirrors what tickets show support asking for repeatedly).
# ---------------------------------------------------------------------------

EVIDENCE_PACKAGE_FIELDS = [
    "instance id(s) + region + zone of every compared instance",
    "instance type and series (dedicated vs shared/burstable) of each",
    "image / OS and OS visible readings pasted by the customer "
    "(free -h, dmidecode -t memory, lscpu)",
    "exact benchmark or test method: tool, interpreter/runtime version, "
    "code or workload, data slice, concurrency, repeated runs",
    "time window of the discrepancy (UTC+8) and the CloudMonitor readings "
    "for that window (CPU / bandwidth curves)",
    "client-side measurement (traceroute / mtr, speedtest or scp run by "
    "the customer) when a network axis is involved",
    "what has already been excluded (core count, memory size, PPS, "
    "security group, application-layer bottleneck)",
]

# ---------------------------------------------------------------------------
# PTS (performance testing service) entry guidance for load-test validation
# requests; console link only, tool deep-dives are out of scope.
# ---------------------------------------------------------------------------

PTS_ENTRY = (
    "For load-test validation of a spec's real capacity use Performance "
    "Testing Service (PTS): console https://pts.console.aliyun.com/ and its "
    "quick-start guide https://help.aliyun.com/document_detail/184723.html"
)
