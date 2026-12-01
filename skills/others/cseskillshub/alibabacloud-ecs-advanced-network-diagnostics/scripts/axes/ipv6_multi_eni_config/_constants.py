#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the ECS IPv6 / multi-ENI skill
=======================================================================
SECURITY: this skill is strictly READ-ONLY. Nothing in this module performs
authentication, and no credential is ever read, written, cached or printed
here: authentication is resolved exclusively by the aliyun CLI default
credential chain.

Per platform rule MUST 1.1.2, ``scripts/`` may contain executable code only,
so every table this skill needs (diagnosis layers, guest read-only self-check
list, manual guidance text, hand-off boundary table, error classification) is
embedded here as Python constants. There are no data files in this skill.

Honesty rule (anti-fabrication): every statement below either (a) describes
what a read-only API response field means, or (b) tells the customer which
manual, read-only step to take. No numeric quota, no error code and no
per-instance-type capability figure is invented: where the value is not
obtainable from the verified read-only surface of this skill, the entry says
so explicitly and points to the console.
"""

# ---------------------------------------------------------------------------
# Skill identity / API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-ipv6-multi-eni-config"
SKILL_TITLE = "ECS IPv6 / elastic network interface / multi-NIC configuration diagnosis"

# Informational only: the aliyun CLI carries its own API metadata.
API_VERSIONS = {
    "ecs": "2014-05-26",
    "vpc": "2016-04-28",
    "sts": "2015-04-01",
}

# Central, region-less STS endpoint used for the identity pre-check.
STS_ENDPOINT = "sts.aliyuncs.com"

DEFAULT_REGION = "cn-hangzhou"

# ---------------------------------------------------------------------------
# Call limits / guardrails
# ---------------------------------------------------------------------------

# Per-call timeout in seconds for every CLI invocation (MUST 7.6.1).
DEFAULT_TIMEOUT = 60

# Page size requested for NextToken-style queries.
MAX_RESULTS = 50

# Page size for the EIP inventory listing (PageNumber/PageSize style).
EIP_PAGE_SIZE = 50

# Maximum number of Cloud Assistant history records kept in the report.
INVOCATION_LIMIT = 20

# Hard guardrail on pagination loops.
MAX_PAGES = 10

# How many raw values are echoed per scanned evidence key.
MAX_SCANNED_VALUES = 12

# ---------------------------------------------------------------------------
# Diagnosis layers (the layered model of this skill)
# ---------------------------------------------------------------------------
# Order matters: a layer is only meaningful once the previous one is settled,
# because a stopped instance or a missing ENI makes every later reading moot.

LAYERS = (
    {
        "id": "L1",
        "name": "Instance lifecycle and placement",
        "question": ("Does the instance exist, is it Running, and in which "
                     "VPC / VSwitch / zone does it sit?"),
        "evidence": ("ecs DescribeInstances (Status, VpcAttributes, ZoneId, "
                     "InstanceType, InstanceNetworkType) plus ecs "
                     "DescribeInstanceStatus for the lifecycle cross-check"),
        "gate": ("A stopped instance or a classic-network instance explains "
                 "most 'nothing answers on IPv6' reports before any address "
                 "question is asked."),
    },
    {
        "id": "L2",
        "name": "Cloud-side IPv6 address and ENI evidence",
        "question": ("Does the cloud-side instance description carry an IPv6 "
                     "address, and how many network interfaces does it "
                     "describe?"),
        "evidence": ("ecs DescribeInstances response payload; this skill "
                     "scans the returned object for IPv6-bearing fields and "
                     "for attached network interfaces instead of assuming a "
                     "fixed field layout"),
        "gate": ("A global-scoped IPv6 address in the cloud-side description "
                 "means the allocation exists; an empty scan means this API "
                 "shows no address for the instance, which is reported as a "
                 "LIMITED verdict and confirmed in the console - it is never "
                 "silently read as 'not allocated'."),
    },
    {
        "id": "L3",
        "name": "Security group binding (rule level is a manual read)",
        "question": ("Which security groups are bound, and do their IPv6 "
                     "ingress/egress rules allow the traffic being tested?"),
        "evidence": ("Bound security group ids come from ecs DescribeInstances. "
                     "Rule-level readings are NOT part of this skill's "
                     "verified read-only surface, so the rule set is read by "
                     "the customer in the console and pasted back."),
        "gate": ("A bound group whose rules were never written for IPv6 "
                 "(IPv6 traffic is matched by IPv6 CIDR ranges, not by IPv4 "
                 "CIDR ranges) blocks ping6 even when the address is "
                 "perfectly configured on both ends."),
    },
    {
        "id": "L4",
        "name": "Guest operating system readings",
        "question": ("Is the address actually present inside the OS, is the "
                     "kernel IPv6 stack enabled, is there an IPv6 route, and "
                     "does the OS see every attached interface?"),
        "evidence": ("Cloud APIs cannot see the inside of the guest. This "
                     "layer is filled by the customer running the read-only "
                     "command checklist in references/"
                     "guest-readonly-checks.md and pasting the output back; "
                     "when an evidence file is supplied this skill parses it "
                     "deterministically"),
        "gate": ("'Allocated in the console but absent inside the OS' and "
                 "'visible in the console but not seen by the OS' are two "
                 "different root causes and need two different manual fixes."),
    },
    {
        "id": "L5",
        "name": "Public reachability path (IPv6 vs IPv4 confusion)",
        "question": ("Is the test target a public IPv6 address, and is the "
                     "customer possibly judging IPv6 health from an IPv4 EIP "
                     "or public IP?"),
        "evidence": ("ecs DescribeInstances public address fields plus the "
                     "vpc DescribeEipAddresses inventory of the region, "
                     "matched against the instance"),
        "gate": ("An EIP and a pay-by-bandwidth public IPv4 address provide no "
                 "IPv6 connectivity at all; an IPv6 internet path is a "
                 "separate resource. Public IPv6 ingress/egress bandwidth is "
                 "also a separate purchase from the address allocation."),
    },
    {
        "id": "L6",
        "name": "Instance type and zone inventory context",
        "question": ("Is the instance type of this instance still an "
                     "available one in its zone (context for the 'spec limit' "
                     "branch)?"),
        "evidence": ("ecs DescribeAvailableResource with "
                     "DestinationResource=InstanceType"),
        "gate": ("Context only. Per-instance-type interface counts, private "
                 "IP counts and IPv6 support limits are NOT readable through "
                 "this skill's verified surface, so a quota verdict is never "
                 "claimed here - the console specification page is the source."),
    },
    {
        "id": "L7",
        "name": "Cloud Assistant history (past changes as evidence)",
        "question": ("Has anyone already run configuration or diagnostic "
                     "commands against this instance, and did they succeed?"),
        "evidence": ("ecs DescribeInvocations (history query only). This "
                     "skill never sends, invokes or re-runs a command"),
        "gate": ("A failed or partially applied past change explains 'it "
                 "worked yesterday'; knowing it happened avoids repeating the "
                 "same manual step."),
    },
)

# Ordered evidence keys scanned inside the DescribeInstances payload.
# Key substrings are matched case-insensitively against the response JSON;
# whatever the API actually returns is echoed verbatim, nothing is assumed.
CLOUD_SCAN_KEYS = (
    "ipv6",
    "networkinterface",
    "privateipaddress",
    "publicipaddress",
    "eipaddress",
    "securitygroup",
    "vpcattributes",
    "instancenetworktype",
    "instancetype",
    "status",
)

# Values that mean "the instance is not usable for a connectivity test".
NON_RUNNING_STATES = ("Stopped", "Stopping", "Starting", "Pending")

# ---------------------------------------------------------------------------
# Guest-side read-only self-check checklist (customer-executed)
# ---------------------------------------------------------------------------
# This skill does NOT log into the instance and does NOT run anything in the
# guest: the commands below are printed for the customer to run and paste
# back. Every one of them is a pure read; none of them changes an address, a
# route, a sysctl value, a service state or a packet filter rule.

GUEST_READONLY_CHECKS = (
    {
        "id": "os-interface-inventory",
        "command": "ip -o link show",
        "shows": ("the interfaces the OS actually sees, with their state; "
                  "compare the count against the network interfaces the "
                  "cloud side describes (layer L2)"),
        "look_for": ("an extra interface (usually eth1 / ens5 / a name with a "
                     "pci suffix) that exists but is DOWN or has no IP: the "
                     "auxiliary ENI is attached but not configured in the OS"),
    },
    {
        "id": "os-ipv6-addresses",
        "command": "ip -6 addr show",
        "shows": "every IPv6 address per interface together with its scope",
        "look_for": ("a scope global (or scope global dynamic) address matching "
                     "the console value; only scope link entries beginning "
                     "with fe80:: means the OS has no usable IPv6 address"),
    },
    {
        "id": "os-ipv6-address-table",
        "command": "cat /proc/net/if_inet6",
        "shows": ("the kernel table of IPv6 addresses per interface (address, "
                  "index, prefix length, scope, flags) as a compact cross-check "
                  "of the ip command output"),
        "look_for": ("entries whose address starts with fe80 have scope link; "
                     "a routable address appears with scope 00 (global)"),
    },
    {
        "id": "os-ipv6-kernel-switch",
        "command": "grep -H . /proc/sys/net/ipv6/conf/*/disable_ipv6",
        "shows": ("whether the kernel IPv6 stack is switched off, printed one "
                  "labelled line per scope: globally (all), for newly created "
                  "interfaces (default) and per interface"),
        "look_for": ("a value of 1 means disabled for that scope, which alone "
                     "makes every console-side allocation invisible inside the "
                     "OS; 0 means enabled. This is a read of the value only - "
                     "changing it is a separate, human-executed step"),
    },
    {
        "id": "os-ipv6-routes",
        "command": "ip -6 route show table all",
        "shows": "the IPv6 routing and policy-routing tables",
        "look_for": ("a default route (begins with 'default via') and an "
                     "on-link route for the allocated prefix on the expected "
                     "interface; no default route means no IPv6 path out of "
                     "the instance"),
    },
    {
        "id": "os-ipv4-policy-routes",
        "command": "ip route show table all",
        "shows": ("IPv4 routes plus every policy-routing table, which is where "
                  "multi-NIC source-address and return-path problems appear"),
        "look_for": ("per-interface tables and rules that only cover one "
                     "interface: on a multi-NIC box asymmetric paths are the "
                     "usual cause of 'reachable from one NIC, silent on the "
                     "other'"),
    },
    {
        "id": "os-listening-sockets",
        "command": "ss -lntp",
        "shows": ("which ports are listening and on which address family; "
                  "requires root to resolve process names"),
        "look_for": ("a service bound to 0.0.0.0 or to one IPv4 address only "
                     "has no IPv6 listener, so an IPv6 test to it fails "
                     "regardless of network configuration"),
    },
    {
        "id": "os-packet-filter",
        "command": "ip6tables -S",
        "shows": ("the packet filter rules that apply to IPv6 only, printed as "
                  "a list; read-only, requires root"),
        "look_for": ("a DROP or REJECT rule covering the tested port or "
                     "address range; note that an IPv4 firewall state says "
                     "nothing about IPv6"),
    },
    {
        "id": "os-packet-filter-nftables",
        "command": "nft list ruleset",
        "shows": ("the ruleset on systems managed by nftables instead of the "
                  "legacy ip6tables interface; read-only, requires root"),
        "look_for": ("a family inet6 chain with a drop policy; skip this "
                     "command when the ip6tables output already explains the "
                     "symptom"),
    },
    {
        "id": "os-network-manager-state",
        "command": "nmcli -t -f DEVICE,TYPE,STATE device status",
        "shows": ("whether NetworkManager manages the extra interface and "
                  "whether it has an active connection profile"),
        "look_for": ("an unmanaged or unavailable device: the address will "
                     "never arrive inside the OS in that state. On images "
                     "using systemd-networkd the equivalent read is "
                     "'networkctl status'"),
    },
)

# ---------------------------------------------------------------------------
# Manual guidance per finding
# ---------------------------------------------------------------------------
# Each entry: what the evidence means, the manual console path (human executed,
# this skill never applies it), and the risk statement that must accompany it.
# Console navigation is described in words only; no unverifiable deep links and
# no fabricated request parameters.

MANUAL_GUIDANCE = {
    "instance-not-running": {
        "meaning": ("The instance is not in the Running state, so no "
                    "connectivity conclusion about its addresses is valid yet."),
        "manual_steps": ("Start the instance from the ECS console (Instances > "
                         "the instance > Start) or first diagnose the lifecycle "
                         "state itself; a start or stop operation is a change "
                         "action and is always human-executed."),
        "risk": ("Starting an instance changes its billing state and may fail "
                 "while an operation is in progress; this skill performs no "
                 "start or stop."),
    },
    "no-cloud-ipv6-evidence": {
        "meaning": ("The cloud-side instance description this skill can read "
                    "carries no global IPv6 address, and the ENI-level and "
                    "IPv6-address-level query actions are outside this skill's "
                    "verified surface, so the allocation state is unproven."),
        "manual_steps": ("In the ECS console open the instance, go to its "
                         "elastic network interfaces and read the IPv6 address "
                         "column for each interface; if no address is "
                         "allocated, IPv6 must first be enabled for the VPC "
                         "and the VSwitch and an address assigned to the "
                         "interface - every one of those is a change action "
                         "performed by a human."),
        "risk": ("Enabling IPv6 for a VPC, assigning an address and changing "
                 "an interface are configuration changes that can interrupt "
                 "networking for the attached instance; review the official "
                 "IPv6 documentation before applying them."),
    },
    "eni-count-mismatch": {
        "meaning": ("The number of interfaces the cloud-side description "
                    "reports and the number the OS reports differ: an attached "
                    "interface is not visible or not configured inside the "
                    "guest."),
        "manual_steps": ("Confirm in the console that the interface is attached "
                         "to this instance and read its private IPs; then make "
                         "the interface configured inside the OS according to "
                         "the distribution's network configuration mechanism "
                         "(a network configuration change is human-executed, "
                         "and on many images a reboot or a service restart is "
                         "needed for it to take effect)."),
        "risk": ("Touching network configuration of a running instance can cut "
                 "the session you are working from; plan the change for a "
                 "maintenance window and keep the console session available."),
    },
    "guest-ipv6-disabled": {
        "meaning": ("The kernel IPv6 stack is disabled inside the guest, which "
                    "makes any console-side allocation unusable."),
        "manual_steps": ("Re-enable IPv6 in the guest kernel settings and make "
                         "the change persistent for boot; the exact file "
                         "depends on the image. This skill only reports the "
                         "read-only value it was given."),
        "risk": ("Changing kernel settings and restarting network services is a "
                 "write operation with session-loss potential; human-executed."),
    },
    "guest-no-global-address": {
        "meaning": ("The OS has no global-scoped IPv6 address on the interface "
                    "(only a link-local one), while the cloud side may already "
                    "have allocated one."),
        "manual_steps": ("Check whether the interface is configured for DHCPv6 "
                         "or stateless address autoconfiguration in the guest, "
                         "and whether a security or configuration tool removed "
                         "the address; correcting the interface configuration "
                         "is human-executed."),
        "risk": ("Interface reconfiguration can drop the management path; "
                 "human-executed with a console session available."),
    },
    "guest-no-ipv6-default-route": {
        "meaning": ("There is no IPv6 default route inside the guest, so "
                    "off-prefix and internet IPv6 traffic cannot leave."),
        "manual_steps": ("Have the prefix and its gateway delivered by the "
                         "configured network mechanism (routing daemons or "
                         "interface configuration), not by a one-shot command; "
                         "route changes are human-executed."),
        "risk": ("A wrong route can make the instance unreachable on other "
                 "paths as well."),
    },
    "no-ipv6-listener": {
        "meaning": ("The tested service has no IPv6 listening socket, so the "
                    "network path is not the failure."),
        "manual_steps": ("Bind the service to the IPv6 wildcard address or to "
                         "its IPv6 address in the service configuration; "
                         "service configuration and restart are human-executed."),
        "risk": ("Restarting a service causes an availability gap."),
    },
    "local-filter-may-block-ipv6": {
        "meaning": ("A local packet filter rule seen in the pasted evidence "
                    "can block the tested IPv6 traffic."),
        "manual_steps": ("Compare the rule with the intended access pattern and "
                         "adjust the local firewall if it is the blocker; "
                         "firewall changes are human-executed and must be "
                         "reviewed for every other service on the host."),
        "risk": ("A loose firewall rule widens exposure; a wrong edit can lock "
                 "you out."),
    },
    "security-group-rules-unread": {
        "meaning": ("This skill can read which security groups are bound but "
                    "not their rule set, so IPv6 allow rules are unproven."),
        "manual_steps": ("Open each bound security group in the console and "
                         "list its rules; IPv6 traffic is matched against IPv6 "
                         "CIDR ranges, so a rule set written for IPv4 only "
                         "does not allow it. Read the rules first; adding a "
                         "rule is a change action and is human-executed."),
        "risk": ("Overly broad rules (for example allowing a port from the "
                 "whole internet) increase the attack surface; grant the "
                 "narrowest source range that works."),
    },
    "ipv6-egress-unread": {
        "meaning": ("Whether a public IPv6 path exists (gateway and bandwidth "
                    "for IPv6) is not readable through this skill's verified "
                    "surface."),
        "manual_steps": ("Check the IPv6 gateway resource for the VPC in its "
                         "console and whether public IPv6 bandwidth has been "
                         "purchased for the address under test; allocation and "
                         "bandwidth purchases are human-executed and "
                         "cost-relevant."),
        "risk": ("Bandwidth purchases create charges; a gateway change affects "
                 "every instance in the VPC."),
    },
    "eip-confusion": {
        "meaning": ("An EIP or a public IPv4 address is present, which is "
                    "often mistaken for 'the instance has public access' while "
                    "the IPv6 test still fails."),
        "manual_steps": ("Keep the two paths apart when testing: an IPv6 test "
                         "must target an IPv6 address and needs an IPv6 public "
                         "path, never an IPv4 EIP."),
        "risk": "None (interpretation only).",
    },
    "spec-context-only": {
        "meaning": ("The inventory query returned context about the instance "
                    "type in its zone; it says nothing about interface counts, "
                    "private IP counts or IPv6 support."),
        "manual_steps": ("Read the per-instance-type limits in the official "
                         "specification documentation or the console purchase "
                         "page; if a limit is really reached, changing the "
                         "instance type or removing interfaces is a "
                         "human-executed change."),
        "risk": ("Changing an instance type requires a stop and restart and is "
                 "cost-relevant."),
    },
    "invocations-history-note": {
        "meaning": ("Past Cloud Assistant invocations were found for this "
                    "instance; their recorded status is evidence of what has "
                    "already been attempted."),
        "manual_steps": ("Review those invocations before repeating any "
                         "configuration step; this skill only reads the "
                         "history and never sends a command."),
        "risk": "None (history read only).",
    },
    "guest-evidence-missing": {
        "meaning": ("No guest-side reading was supplied, so the OS half of the "
                    "diagnosis is unproven and the report stops at the cloud "
                    "boundary."),
        "manual_steps": ("Run the read-only checklist in references/"
                         "guest-readonly-checks.md inside the instance (a "
                         "session you open yourself, for example through the "
                         "console workbench) and paste the output back, or "
                         "pass it to the entry script with "
                         "--guest-evidence-file."),
        "risk": "None for the read-only checklist; do not run write commands.",
    },
}

# ---------------------------------------------------------------------------
# Hand-off boundary (what this skill must NOT take on)
# ---------------------------------------------------------------------------

HANDOFF_BOUNDARIES = (
    {
        "signal": "disk space, inode usage or capacity question",
        "terms": ("inode", "disk full", "no space left", "df -h", "df -i",
                  "out of space"),
        "route_to": "the disk capacity and inode governance skill",
    },
    {
        "signal": ("a disk expansion that did not take effect, partition not "
                   "visible"),
        "terms": ("expand", "resize", "growpart", "partition"),
        "route_to": "alibabacloud-ecs-disk-expand-diagnosis",
    },
    {
        "signal": "instance stuck starting or stopping, cannot boot",
        "terms": ("cannot start", "cant start", "stuck", "cannot boot",
                  "boot loop", "unbootable", "won't power on"),
        "route_to": "alibabacloud-ecs-instance-state-diagnosis",
    },
    {
        "signal": "disk IO slow, throughput below the specification",
        "terms": ("io slow", "iops", "disk latency", "throughput",
                  "disk hang"),
        "route_to": "alibabacloud-ecs-disk-io-diagnosis",
    },
    {
        "signal": ("pure VPC route table, vSwitch or internal cross-instance "
                   "reachability question with a single interface and no IPv6"),
        "terms": ("route table", "vswitch", "prefix list", "network acl",
                  "peering"),
        "route_to": "the VPC connectivity skill",
    },
    {
        "signal": "EIP management, public bandwidth or billing question",
        "terms": ("refund", "invoice", "unsubscribe", "overdue",
                  "bandwidth bill"),
        "route_to": "the corresponding public network and billing skill",
    },
    {
        "signal": "domain name resolution question",
        "terms": ("dns record", "cannot resolve", "nxdomain", "domain not"),
        "route_to": "the DNS skill",
    },
    {
        "signal": "a request to have a configuration change applied",
        "terms": ("apply for me", "change it for me", "fix it for me",
                  "run it for me"),
        "route_to": ("human execution in the console; this skill prints the "
                     "steps and the risk statement only"),
    },
)

# ---------------------------------------------------------------------------
# Error classification for read-only API failures
# ---------------------------------------------------------------------------
# Prefix-driven classification, so no specific error code is asserted to exist
# for a given action. Authentication failures are reported with the literals
# NoPermission and ImplicitDeny only.

ERROR_CATEGORIES = (
    {
        "prefixes": ("nopermission", "implicitdeny", "accessdenied",
                     "unauthorized"),
        "category": "permission",
        "guidance": ("The credential lacks one of the read-only actions this "
                     "skill needs. Grant only the missing action from the "
                     "minimal policy in references/ram-policies.md; do not "
                     "attach an administrator policy."),
    },
    {
        "prefixes": ("invalidparameter", "missingparameter", "parameter",
                     "invalidinstanceid", "notfound", "nosuch"),
        "category": "parameter",
        "guidance": ("A request parameter is wrong or the resource does not "
                     "exist in this region. Re-check the region id and the "
                     "instance id; the region cannot be inferred from an "
                     "instance id."),
    },
    {
        "prefixes": ("throttling", "flowcontrol", "serverbusy"),
        "category": "throttling",
        "guidance": ("Request rate limited. The shared CLI layer already "
                     "retried the transient failures; keep the degraded "
                     "finding and state which layer is missing evidence."),
    },
    {
        "prefixes": ("internalerror", "serviceunavailable", "unavailable",
                     "unknownerror", "sdk."),
        "category": "internal",
        "guidance": ("Service or transport level failure. Keep the degraded "
                     "finding, report the raw code verbatim and continue with "
                     "the remaining layers."),
    },
)

# Literal the report uses when the credential chain itself is unusable.
CREDENTIAL_FAILURE_HINT = (
    "Credential resolution failed. Run `aliyun configure` to set up the "
    "default credential chain; never paste or pass an AccessKey pair to this "
    "skill."
)
