#!/usr/bin/env python3
"""
_constants.py -- Embedded constants and static knowledge for the
alibabacloud-ecs-nic-ip-route-diagnosis skill.

SECURITY: This skill is strictly READ-ONLY. It never reads, writes, caches or
prints any AccessKey ID / Secret; authentication is resolved exclusively by
the aliyun CLI default credential chain (environment or CLI config). No
credential handling exists anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
every static table used by the diagnosis (endpoint map, verified help-center
document URLs, guest self-check command guidance, handoff matrix) is embedded
here as Python constants. There are NO data files in this skill's scripts/.

Knowledge provenance (anti-hallucination discipline):
  * API actions / versions below are exactly the verified read-only surface
    of this tier: ecs DescribeInstances (2014-05-26), ecs
    DescribeInstanceStatus (2014-05-26), vpc DescribeEipAddresses
    (2016-04-28), sts GetCallerIdentity (2015-04-01, plugin mode).
  * HELP_DOC_URLS contains ONLY document URLs that were confirmed by the
    tier's help-center search. Never fabricate additional URLs; gaps (VPC
    route-table docs, EIP bind/unbind operation docs, secondary-private-IP
    configuration docs) are recorded as gaps in references/, not invented.
"""

# ---------------------------------------------------------------------------
# Skill identity / observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-nic-ip-route-diagnosis"

# User-Agent template attached to EVERY aliyun CLI invocation of a run:
#   AlibabaCloud-Agent-Skills/<skill-name>/<32-char hex session-id>
UA_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill_name}/{session_id}"

# ---------------------------------------------------------------------------
# API metadata (verified read-only actions only)
# ---------------------------------------------------------------------------

API_VERSIONS = {
    "ecs": "2014-05-26",
    "vpc": "2016-04-28",
    "sts": "2015-04-01",
}

# Central (region-less) STS endpoint.
STS_ENDPOINT = "sts.aliyuncs.com"

# Regional public endpoint templates for the RPC-style products.
REGIONAL_ENDPOINT_TEMPLATES = {
    "ecs": "ecs.{region}.aliyuncs.com",
    "vpc": "vpc.{region}.aliyuncs.com",
}

# Fallback region used only for the region-less STS identity call when the
# caller did not supply one; every ECS/VPC query REQUIRES an explicit region.
FALLBACK_REGION = "cn-hangzhou"

# ---------------------------------------------------------------------------
# Limits / timeouts (MUST 7.6.1: every subprocess call carries a timeout)
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 60          # seconds, per CLI attempt
MAX_ATTEMPTS = 3              # transient-error retry budget
BACKOFF_BASE_SECONDS = 2      # wait before retry N is N * 2s
PAGE_SIZE = 50                # DescribeInstances / DescribeEipAddresses page
MAX_PAGES = 10                # hard guardrail for region-level listing
MAX_LIST_INSTANCES = 100      # cap on listed instances in listing mode

# ---------------------------------------------------------------------------
# Verdicts (three-state conclusion model of the confirmed requirement doc)
# ---------------------------------------------------------------------------

VERDICT_CLOUD_MISCONFIGURED = "CLOUD_SIDE_MISCONFIGURED"
VERDICT_NEED_GUEST_READINGS = "CLOUD_SIDE_CONSISTENT_NEED_GUEST_READINGS"
VERDICT_NOT_RUNNING_HANDOFF = "INSTANCE_NOT_RUNNING_HANDOFF"
VERDICT_NOT_FOUND = "INSTANCE_NOT_FOUND_IN_REGION"
VERDICT_REGION_LISTING = "REGION_LISTING_NEED_TARGET"
VERDICT_GUIDANCE_ONLY = "GUEST_SELFCHECK_GUIDANCE_ONLY"

# Marker emitted whenever the cloud side is proven but guest-internal
# readings (route table / NIC config inside the OS) are still required from
# the customer. The skill NEVER executes anything inside the guest.
GUEST_READINGS_MARKER = "DEGRADED-NEED-GUEST-READINGS"

# Status an EIP must have while it is bound to an instance.
EIP_EXPECTED_STATUS_WHEN_BOUND = "InUse"

# Instance-family prefixes whose networking behaves differently (bare metal,
# SCC clusters, HPC, GPU families, DPDK-takeover candidates). Hitting one
# lowers the confidence of guest-side baselines and points to dedicated docs.
SPECIAL_FAMILY_PREFIXES = (
    "ecs.ebm", "ecs.scc", "ecs.hpc", "ecs.gn", "ecs.vgn", "ecs.sgn",
)

# ---------------------------------------------------------------------------
# Verified help-center document URLs (ONLY these may be cited by this skill)
# ---------------------------------------------------------------------------

HELP_DOC_URLS = {
    "nic_policy_routing": (
        "https://help.aliyun.com/zh/ecs/user-guide/configure-nic-routing.md"),
    "eni_retention_reuse": (
        "https://help.aliyun.com/zh/ecs/user-guide/eni-retention-and-reuse.md"),
    "ecs_instance_overview": (
        "https://help.aliyun.com/zh/ecs/user-guide/overview-52.md"),
    "purchase_flow": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "a-picture-is-to-teach-you-how-to-buy-cloud-server-ecs.md"),
    "what_is_ecs": (
        "https://help.aliyun.com/zh/ecs/user-guide/what-is-ecs.md"),
    "security_group_guide": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "5-minute-guide-to-security-groups-secure-and-precise-network-"
        "access-control.md"),
    "pmtud": (
        "https://help.aliyun.com/zh/ecs/user-guide/pmtu-discovery.md"),
    "vfio_dpdk": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "replace-uio-drivers-with-vfio-drivers.md"),
    "sccgn_family": (
        "https://help.aliyun.com/zh/ecs/user-guide/sccgn-instance-family.md"),
    "enhanced_families": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "enhanced-instance-families.md"),
    "cloud_assistant_troubleshoot": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "check-execution-results-and-troubleshoot-common-issues.md"),
    "windows_remote_vs_local": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "differences-between-running-commands-remotely-and-locally-on-"
        "windows-instances.md"),
    "fault_drill_plugin": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "use-the-cloud-assistant-plug-in-ecsgo-scarlet-to-perform-ecs-fault-"
        "drills.md"),
    "user_data_init": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "customize-the-initialization-configuration-for-an-instance.md"),
}

# ---------------------------------------------------------------------------
# Guest-side self-check guidance (READ-ONLY commands the CUSTOMER runs; this
# skill never executes anything inside the instance -- guidance only)
# ---------------------------------------------------------------------------

GUEST_SELF_CHECKS = (
    {
        "id": "nic-ip-inventory",
        "title": "NIC and IP inventory inside the guest OS",
        "command": "ip -brief addr show",
        "expect": (
            "Every cloud-side NIC (ENI) of the instance appears, and each "
            "ENI's primary private IP plus ALL secondary private IPs listed "
            "in the cloud baseline are configured on the matching interface "
            "(match by MAC address)."),
    },
    {
        "id": "main-route-table",
        "title": "Main routing table",
        "command": "ip route show",
        "expect": (
            "Exactly one default route, via the gateway of the PRIMARY NIC's "
            "vSwitch subnet, plus one on-link subnet route per NIC. A "
            "missing default route or a default route pointing at a "
            "secondary NIC's gateway is a classic asymmetric-return-path "
            "misconfiguration."),
    },
    {
        "id": "policy-rules",
        "title": "Policy routing rules (multi-NIC instances)",
        "command": "ip rule show",
        "expect": (
            "For every SECONDARY NIC: a rule of the form "
            "'from <secondary NIC private IP> lookup <dedicated table>' "
            "plus a subnet rule for that NIC. Single-NIC instances need no "
            "extra policy rules."),
    },
    {
        "id": "all-route-tables",
        "title": "All routing tables (multi-NIC instances)",
        "command": "ip route show table all",
        "expect": (
            "Each dedicated per-NIC table contains a default route via that "
            "NIC's OWN gateway and the NIC's subnet route. Compare against "
            "the official policy-routing baseline document cited in the "
            "report."),
    },
    {
        "id": "persistent-config",
        "title": "Persistent NIC configuration files",
        "command": (
            "cat /etc/sysconfig/network-scripts/ifcfg-* 2>/dev/null; "
            "cat /etc/netplan/*.yaml 2>/dev/null"),
        "expect": (
            "Static IP / netmask / gateway entries match the cloud baseline "
            "and survive reboot. Check for leftover DHCP configuration on "
            "NICs that must be static, and for boot-time scripts "
            "(cloud-init / user-data) that may rewrite network files."),
    },
    {
        "id": "mtu-link-detail",
        "title": "Link details and MTU",
        "command": "ip -d link show",
        "expect": (
            "All NICs show state UP with a consistent MTU. When only large "
            "packets fail while small pings succeed, suspect path-MTU "
            "discovery problems and follow the PMTUD document cited in the "
            "report instead of changing routes."),
    },
    {
        "id": "gateway-neighbors",
        "title": "Gateway reachability at layer 2",
        "command": "ip neigh show",
        "expect": (
            "The gateway IP of each NIC's subnet has a REACHABLE/STALE "
            "entry on that NIC. A FAILED entry means the subnet route or "
            "the IP/netmask pair on that NIC is wrong."),
    },
)

# Windows guests have no automated guest-side baseline in this skill (the
# documented command forms are Linux-only); identify the OS and hand over
# manual guidance instead.
WINDOWS_NOTE = (
    "This instance reports a Windows OS. Automated guest-side baselines in "
    "this skill cover Linux guests only. For Windows, provide manual "
    "self-check guidance (adapter IP/gateway/route inspection) and cite the "
    "verified document on remote-vs-local command differences; do NOT "
    "execute anything inside the instance.")

# ---------------------------------------------------------------------------
# Handoff matrix (strict narrow scope: identify + hand off, never diagnose)
# ---------------------------------------------------------------------------

HANDOFF_TARGETS = {
    "instance_state": {
        "symptom": (
            "Instance will not start, is stuck between states, or is "
            "unresponsive as a whole"),
        "target": "alibabacloud-ecs-instance-state-diagnosis",
        "reference": "",
    },
    "disk_capacity": {
        "symptom": "Disk full / inode exhausted / expansion not effective",
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "reference": "",
    },
    "disk_io": {
        "symptom": "Slow disk IO / performance below instance spec",
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "reference": "",
    },
    "security_group": {
        "symptom": (
            "Traffic blocked by security-group rules (cloud-side NIC/IP/"
            "route configuration itself is consistent)"),
        "target": "",
        "reference": "security_group_guide",
    },
    "pmtud": {
        "symptom": (
            "Configuration is correct but large packets are dropped / small "
            "ping succeeds while bulk transfer stalls"),
        "target": "",
        "reference": "pmtud",
    },
    "dpdk_vfio": {
        "symptom": (
            "NIC is invisible to normal guest commands because a "
            "user-space driver stack (DPDK/VFIO) took it over"),
        "target": "",
        "reference": "vfio_dpdk",
    },
    "cloud_assistant": {
        "symptom": "Cloud Assistant command execution itself fails",
        "target": "",
        "reference": "cloud_assistant_troubleshoot",
    },
    "boot_script": {
        "symptom": (
            "Network settings keep changing after boot because an "
            "initialization/user-data script rewrites them"),
        "target": "",
        "reference": "user_data_init",
    },
}

# ---------------------------------------------------------------------------
# RAM / permission guidance literals (platform discipline: authorization
# failures are reported with the literals NoPermission / ImplicitDeny)
# ---------------------------------------------------------------------------

RAM_POLICY_REFERENCE = "references/ram-policies.md"

PERMISSION_HINT = (
    "Authorization failed (NoPermission / ImplicitDeny). Grant the exact "
    "missing read-only action listed in references/ram-policies.md "
    "(minimal policy: sts:GetCallerIdentity, ecs:DescribeInstances, "
    "ecs:DescribeInstanceStatus, vpc:DescribeEipAddresses) and re-run.")

# ---------------------------------------------------------------------------
# Inline boundary assertions (pure-function self-test executed on import;
# a failure here means the embedded knowledge is broken and the module must
# not run)
# ---------------------------------------------------------------------------

assert SKILL_NAME == "alibabacloud-ecs-nic-ip-route-diagnosis"
assert DEFAULT_TIMEOUT > 0 and MAX_PAGES > 0 and PAGE_SIZE > 0
assert UA_TEMPLATE.format(skill_name="s", session_id="x") == \
    "AlibabaCloud-Agent-Skills/s/x"
assert REGIONAL_ENDPOINT_TEMPLATES["ecs"].format(region="cn-hangzhou") == \
    "ecs.cn-hangzhou.aliyuncs.com"
assert all(url.startswith("https://help.aliyun.com/")
           for url in HELP_DOC_URLS.values())
assert all(entry["command"] and entry["expect"] for entry in GUEST_SELF_CHECKS)
assert EIP_EXPECTED_STATUS_WHEN_BOUND == "InUse"
