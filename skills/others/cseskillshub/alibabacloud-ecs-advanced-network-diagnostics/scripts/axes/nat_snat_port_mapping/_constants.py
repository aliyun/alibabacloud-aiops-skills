#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the NAT / SNAT / DNAT port-mapping skill
==================================================================================
SECURITY: This skill is strictly READ-ONLY. It never reads, writes, caches or
logs any credential; authentication is resolved exclusively by the aliyun CLI
default credential chain (~/.aliyun/config.json or platform-injected
environment variables). No AK/SK handling anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
ALL static reference data (API versions, limits, the guided checklists, the
customer-side read-only command list, the handoff map and the embedded
domain knowledge) lives here as Python constants. There are NO data files.

Every action named in this module is part of the tier's verified read-only
API surface; mutating or unverified actions are intentionally absent.
"""

# ---------------------------------------------------------------------------
# Skill identity & API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-nat-snat-port-mapping"

# API versions actually invoked by this skill's scripts (verified surface).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "vpc": "2016-04-28",
    "sts": "2015-04-01",
}

# Central STS endpoint (region-less identity service).
STS_ENDPOINT = "sts.aliyuncs.com"

# ---------------------------------------------------------------------------
# Timeouts / pagination guardrails
# ---------------------------------------------------------------------------

# Per-call CLI subprocess timeout in seconds (MUST 7.6.1: every call carries it).
DEFAULT_TIMEOUT = 60

# Page size requested from the paginated Describe APIs.
PAGE_SIZE = 50
# Hard guardrail: never walk more pages than this per listing loop.
MAX_PAGES = 20
# Hard cap on how many instances / EIPs a single region-wide listing collects
# before the remainder is reported as a documented degradation.
MAX_LIST_ITEMS = 200
# Cloud Assistant history lookup is deliberately shallow (recent evidence only).
INVOCATION_MAX_PAGES = 2
# Cap on user-supplied instance-id arguments per run.
MAX_INSTANCE_ARGS = 20
# How many characters of a historical command output are previewed.
MAX_OUTPUT_PREVIEW = 800

# ---------------------------------------------------------------------------
# Official help documents (real URLs only; never fabricated here or in docs)
# ---------------------------------------------------------------------------

HELP_DOCS = {
    "public_bandwidth_best_practices": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "best-practices-for-configuring-public-bandwidth.md"
    ),
    "eip_bind_unbind": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "associate-or-disassociate-an-eip.md"
    ),
    "public_ip_to_eip": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "convert-the-public-ip-address-of-an-instance-in-a-vpc-to-an-eip.md"
    ),
    "network_bandwidth": (
        "https://help.aliyun.com/zh/ecs/user-guide/network-bandwidth.md"
    ),
    "security_group_guide": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md"
    ),
}

# ---------------------------------------------------------------------------
# Instance public-path judgment constants
# ---------------------------------------------------------------------------

# EIP InstanceType values that mean "the EIP is bound to a NAT gateway"
# (such an EIP is the one a SNAT / DNAT entry can use).
NAT_BOUND_EIP_TYPES = {"Nat", "NatGateway"}

# ---------------------------------------------------------------------------
# Guided checklists (output as manual guidance; the skill never applies them)
# ---------------------------------------------------------------------------

CHECKLIST_EGRESS = [
    ("Verify a NAT gateway exists for the instance VPC and is Available "
     "(VPC console > NAT Gateway > the gateway of this VPC)."),
    ("Verify at least one EIP is bound to that NAT gateway - the script "
     "already cross-checks the EIP list for Status=InUse with a NAT binding; "
     "attachment guide: {eip_bind}."),
    ("Verify a SNAT entry covers the instance's VSwitch (or the whole VPC, "
     "or the exact instance private IP) on the NAT gateway detail page "
     "(SNAT Management). Coverage granularity mismatch is the top cause of "
     "'configured SNAT but still no internet'."),
    ("Verify the VPC route table sends 0.0.0.0/0 to the NAT gateway as next "
     "hop (VPC console > Route Tables)."),
    ("Verify the instance security group allows the needed OUTBOUND traffic "
     "(ECS console > Security Groups > Outbound Rules): {sg_guide}."),
    ("Guest side (customer runs manually, read-only, then pastes output): "
     "ip addr show / ip route show / iptables -L -n -v / nft list ruleset - "
     "see references/guest-commands.md."),
    ("If reachable but slow or rate-limited: inspect the EIP bandwidth cap "
     "and the CloudMonitor bandwidth curves of the EIP in the console; "
     "bandwidth semantics: {bandwidth}."),
]

CHECKLIST_INGRESS = [
    ("Verify a DNAT / port-forwarding entry exists on the NAT gateway "
     "(NAT gateway detail > Forwarding Management) mapping "
     "<EIP>:<external port> -> <instance private IP>:<internal port>, with a "
     "matching protocol (TCP/UDP). Setting one up is a manual step this skill "
     "only guides."),
    ("Verify the EIP used by the DNAT entry is currently bound to the NAT "
     "gateway (the script lists every EIP with its live binding status)."),
    ("Verify the instance security group INBOUND rules allow the INTERNAL "
     "port of the mapping - a port mapping does NOT bypass the security "
     "group: {sg_guide}. Rule changes are manual; this skill never applies "
     "them."),
    ("Guest side (customer runs manually, read-only, then pastes output): "
     "confirm the service really listens on the mapped internal port - "
     "'ss -tlnp' / 'netstat -tlnp' on Linux, "
     "'Get-NetTCPConnection -State Listen' on Windows."),
    ("Guest side: confirm the guest firewall allows the port - "
     "'iptables -L -n -v' / 'nft list ruleset' on Linux, "
     "'Get-NetFirewallProfile' on Windows."),
    ("Test from a client outside the VPC against the EIP and the EXTERNAL "
     "port (not the private address); internal clients hitting the EIP may "
     "not traverse the NAT path."),
    ("If the instance has a fixed public IP or its own EIP, port mapping via "
     "DNAT is not needed for it - open the port on the instance directly; "
     "public-path options: {public_best}."),
]

CHECKLIST_CONSULT = [
    ("Compare the three public-access options for the account's current "
     "shape (the script prints it): fixed public IP vs EIP vs NAT-gateway "
     "SNAT (shared egress). Guide: {public_best}."),
    ("Billing / speed-limit semantics of public and internal bandwidth: "
     "{bandwidth}."),
    ("Changing what an EIP is attached to is a manual console operation "
     "(this skill only reads state): {eip_bind}."),
    ("Turning a fixed public IP into an EIP: manual conversion guide "
     "{public_ip_to_eip}."),
    ("Self-managed NAT (one ECS instance acting as the gateway with "
     "masquerade rules): read-only verification inside that guest is "
     "'sysctl net.ipv4.ip_forward', 'iptables -t nat -L POSTROUTING -n', "
     "'ip route show' - every change stays manual."),
]

# ---------------------------------------------------------------------------
# Cloud-chain links this build CANNOT query.
# The read APIs behind these links are not part of the verified read-only
# action set for this tier, so the report names them as gaps and prints the
# manual console check instead of inferring a value. No unverified action name
# is ever referenced here or in the output.
# Shape: direction -> list of (link_id, what_must_hold, where_to_check)
# ---------------------------------------------------------------------------

UNQUERYABLE_LINKS = {
    "egress": [
        ("nat-gateway",
         "a NAT gateway exists for the instance VPC and is Available",
         "VPC console > NAT Gateway"),
        ("snat-entry",
         "a SNAT entry covers the instance VSwitch, its private IP, or the "
         "whole VPC, and uses an EIP that is bound to that NAT gateway",
         "NAT gateway detail page > SNAT Management"),
        ("vpc-route",
         "the VPC route table sends 0.0.0.0/0 to the NAT gateway and the "
         "VSwitch is bound to that route table",
         "VPC console > Route Tables"),
        ("bandwidth-monitoring",
         "the EIP and NAT gateway bandwidth / connection curves stay below "
         "their caps",
         "CloudMonitor console"),
    ],
    "ingress": [
        ("dnat-entry",
         "a forwarding entry maps <EIP>:<external port> to "
         "<instance private IP>:<internal port> with the matching protocol",
         "NAT gateway detail page > Forwarding Management"),
        ("nat-gateway",
         "the NAT gateway that owns the forwarding entry is Available",
         "VPC console > NAT Gateway"),
        ("security-group-inbound",
         "an INBOUND rule on every security group of the instance allows the "
         "INTERNAL port of the mapping (a port mapping does not bypass the "
         "security group)",
         "ECS console > Security Groups > Inbound Rules"),
        ("bandwidth-monitoring",
         "inbound traffic is not limited by the EIP bandwidth cap",
         "CloudMonitor console"),
    ],
    "consult": [
        ("nat-gateway",
         "which NAT gateways exist in this region and which EIPs they use",
         "VPC console > NAT Gateway"),
        ("snat-entry",
         "the SNAT scope currently configured (VPC / VSwitch / instance)",
         "NAT gateway detail page > SNAT Management"),
        ("dnat-entry",
         "the forwarding entries currently configured",
         "NAT gateway detail page > Forwarding Management"),
    ],
}

# Links that no cloud API can settle at all - only read-only output from
# inside the guest can. The skill prints these commands for the customer to
# run; it never runs them.
GUEST_LINKS = [
    ("guest-listening",
     "the service really listens on the internal port of the mapping"),
    ("guest-firewall",
     "the guest firewall (iptables / nftables / Windows firewall) accepts "
     "the port"),
    ("guest-route",
     "the guest default route and address are the ones the NAT path expects"),
    ("guest-ip-forward",
     "for a self-managed NAT instance: IPv4 forwarding is enabled and the "
     "masquerade rule is present"),
]

REPORT_GAP_NOTE = (
    "Capability gap of this build: NAT gateways, SNAT entries, DNAT "
    "forwarding entries and VPC route tables are NOT readable through the "
    "verified read-only action set, and this build runs nothing inside your "
    "instance. Those links are therefore reported as MANUAL CHECK / AWAITING "
    "OUTPUT with the exact console page or read-only command to use - never "
    "as a guessed result. As soon as the corresponding read APIs are "
    "verified for this tier, these links become automated."
)

# ---------------------------------------------------------------------------
# Customer-side read-only guest commands (the skill NEVER executes anything;
# these are guided, the customer runs them and pastes the output back)
# ---------------------------------------------------------------------------

GUEST_COMMANDS = {
    "linux": [
        {"cmd": "ss -tlnp", "purpose": "TCP listening sockets + owning "
                                       "process (maps a DNAT port to a service)"},
        {"cmd": "netstat -tlnp", "purpose": "same as ss -tlnp on older images"},
        {"cmd": "ip addr show", "purpose": "interface addresses (check the "
                                           "private IP used in the DNAT entry)"},
        {"cmd": "ip route show", "purpose": "guest routing table (default "
                                            "route correctness)"},
        {"cmd": "sysctl net.ipv4.ip_forward",
         "purpose": "read-only lookup of the IPv4 forwarding switch "
                    "(self-managed NAT)"},
        {"cmd": "iptables -L -n -v", "purpose": "read-only listing of filter "
                                                 "rules (guest firewall)"},
        {"cmd": "iptables -t nat -L POSTROUTING -n",
         "purpose": "read-only listing of masquerade / SNAT rules "
                    "(self-managed NAT)"},
        {"cmd": "nft list ruleset", "purpose": "read-only listing of nftables "
                                               "rules"},
    ],
    "windows": [
        {"cmd": "Get-NetTCPConnection -State Listen",
         "purpose": "listening TCP ports (DNAT target verification)"},
        {"cmd": "Get-NetIPConfiguration", "purpose": "addresses and gateways"},
        {"cmd": "Get-NetRoute -DestinationPrefix '0.0.0.0/0'",
         "purpose": "default route"},
        {"cmd": "Get-NetFirewallProfile", "purpose": "firewall profile "
                                                     "state (on/off per profile)"},
    ],
}

# Substrings that mark a Cloud Assistant history record as reusable guest-side
# listening / routing / firewall evidence (case-insensitive).
GUEST_EVIDENCE_MARKERS = (
    "ss ", "netstat", "ip addr", "ip route", "iptables", "nft", "sysctl",
    "get-nettcpconnection", "get-netfirewall", "get-netipconfiguration",
    "get-netroute",
)

# Mandatory notice printed before any guest command list (confirmation gate).
# This build executes NOTHING inside customer instances; the commands are run
# by the customer (or reused from Cloud Assistant history, read-only).
GUEST_COMMANDS_NOTICE = (
    "NOTICE BEFORE ANY GUEST COMMAND: this skill build executes nothing "
    "inside your instance. Every command listed below is read-only: it only "
    "lists current network state, writes no files and changes no "
    "configuration, and is safe to repeat. Run them yourself (Workbench / SSH / RDP) and "
    "paste the output back. If a future build ever dispatches commands "
    "through a remote-execution channel, it MUST first show the exact "
    "command, its scope, its read-only nature and its reversibility, and "
    "obtain your explicit confirmation; confirmation is valid for that single "
    "command only, and any command outside this whitelist MUST be refused."
)

# Command-string fragments that would mark a proposed guest command as
# NOT read-only. Any command containing one of these fragments, any shell
# chaining (&&, ||, ;, |) or any output redirection must be refused
# (mirrors references/guest-commands.md).
GUEST_COMMAND_SIDE_EFFECT_TOKENS = (
    "rm ", "rm -", "mv ", "dd ", "truncate", "mkfs", "fdisk", "parted",
    "mount", "umount", "kill", "reboot", "shutdown", "systemctl", "service ",
    "sysctl -w", "iptables -A", "iptables -I", "iptables -D", "iptables -F",
    "iptables -X", "iptables -P", "iptables -Z", "nft add", "nft delete",
    "nft flush", "firewall-cmd --add", "firewall-cmd --remove", "sed -i",
    "tee ", ">", ">>", "&&", "||", ";",
    "set-net", "new-net", "remove-net", "enable-net", "disable-net",
)

# The ONLY cloud actions this skill may call (all read-only, all verified for
# this tier). Echoed in the report header; anything else is prohibited.
VERIFIED_READ_ACTIONS = (
    "sts get-caller-identity (plugin mode, 2015-04-01)",
    "ecs DescribeInstances (2014-05-26)",
    "ecs DescribeInstanceStatus (2014-05-26)",
    "ecs DescribeInvocations (2014-05-26, historical Cloud Assistant output only)",
    "vpc DescribeEipAddresses (2016-04-28)",
)

# ---------------------------------------------------------------------------
# Symptom classification (S1 egress / S2 ingress / S3 consult / S4 handoff)
# ---------------------------------------------------------------------------

DIRECTION_KEYWORDS = {
    "egress": [
        "snat", "nat gateway", "cannot access the internet",
        "can not access the internet", "can't access the internet",
        "cannot reach the internet", "no internet", "shared internet",
        "masquerade", "egress", "public egress", "internet access",
        "\u4e0a\u4e0d\u4e86\u7f51", "\u65e0\u6cd5\u8bbf\u95ee\u516c\u7f51",
        "\u5171\u4eab\u4e0a\u7f51",
    ],
    "ingress": [
        "dnat", "port mapping", "port forwarding", "forwarding rule",
        "mapped port", "forwarding entry", "cannot connect from outside",
        "ssh from the internet", "connect to my server", "public port",
        "\u7aef\u53e3\u6620\u5c04", "\u7aef\u53e3\u8f6c\u53d1",
        "\u8f6c\u53d1\u89c4\u5219",
    ],
    "consult": [
        "eip", "elastic ip", "public ip", "bind", "convert", "bandwidth",
        "how do i give", "which ip should", "difference between",
        "\u7ed1\u5b9a", "\u8f6c\u6362",
    ],
}

# Non-tier symptoms: recognized, reported, and handed off (never diagnosed here).
HANDOFF_MAP = [
    {
        "target": "the ECS disk-capacity diagnosis skill (batch sibling tier)",
        "reason": ("the wording describes disk space or inode exhaustion, "
                   "which is a capacity symptom, not a NAT path symptom"),
        "keywords": ["no space left", "disk full", "inode", "cannot create",
                     "unable to create new file", "not enough space",
                     "\u7a7a\u95f4\u4e0d\u8db3", "\u78c1\u76d8\u6ee1"],
    },
    {
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "reason": ("the wording describes a disk expansion that did not take "
                   "effect"),
        "keywords": ["expand disk", "resize disk", "extended disk",
                     "partition not", "\u6269\u5bb9"],
    },
    {
        "target": "alibabacloud-ecs-instance-state-diagnosis",
        "reason": ("the wording describes instance start / stop / reboot "
                   "state problems"),
        "keywords": ["cannot start", "can not start", "stuck starting",
                     "stuck stopping", "cannot boot", "does not come up",
                     "\u542f\u52a8\u4e0d\u4e86"],
    },
    {
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "reason": "the wording describes slow disk IO, not a network path",
        "keywords": ["slow disk", "io hang", "iops", "disk latency",
                     "\u78c1\u76d8\u6162"],
    },
    {
        "target": "human support (commercial process)",
        "reason": ("the wording is a commercial request (refund, plan change, "
                   "bandwidth purchase) which no read-only skill can execute"),
        "keywords": ["refund", "unsubscribe", "\u964d\u914d",
                     "\u9000\u8ba2", "\u4e70\u5e26\u5bbd"],
    },
]

# ---------------------------------------------------------------------------
# Embedded domain knowledge (root causes / customer misconceptions).
# Knowledge statements here are grounded in the official documents referenced
# in HELP_DOCS; where a claim is generic product behavior it is kept at the
# console-navigation level. Unverified specifics are NOT stated.
# ---------------------------------------------------------------------------

FAQ_TOPICS = {
    "snat-scope": {
        "question": "Is a SNAT entry enough for the whole VPC?",
        "answer": ("A SNAT entry covers a specific scope: one VSwitch, one "
                   "ECS instance (private IP), or a custom CIDR; a "
                   "VPC-scoped entry covers everything in the VPC. When a "
                   "new VSwitch was added after the SNAT entries were made, "
                   "instances in it have no egress - 'configured SNAT but "
                   "still no internet' is most often a coverage-granularity "
                   "gap. The reverse trap also exists: an instance-scoped "
                   "entry and a VSwitch-scoped entry competing for the same "
                   "instance make the effective egress IP hard to predict."),
    },
    "snat-route": {
        "question": ("The SNAT entry covers my VSwitch; why is there still "
                     "no egress?"),
        "answer": ("SNAT only works when the VPC route table sends the "
                   "traffic to the NAT gateway: check the 0.0.0.0/0 route "
                   "next hop in VPC console > Route Tables, and check that "
                   "the VSwitch is associated with that route table. Also "
                   "confirm the EIP used by the SNAT entry is bound to the "
                   "NAT gateway and InUse (the script prints this from live "
                   "EIP data)."),
    },
    "dnat-security-group": {
        "question": ("I created the port mapping, why is the port still "
                     "unreachable from the internet?"),
        "answer": ("A DNAT entry only forwards; it does not authorize. The "
                   "traffic still hits the ECS security group, whose INBOUND "
                   "rules must allow the INTERNAL port of the mapping "
                   "(security-group guide: "
                   + HELP_DOCS["security_group_guide"] + "). Then the guest "
                   "itself must listen (ss -tlnp) and its own firewall must "
                   "accept. Cloud-side and guest-side are two different "
                   "layers - check them in that order."),
    },
    "no-nat-direct": {
        "question": ("My instance already has a public IP / EIP - do I need "
                     "NAT for it?"),
        "answer": ("No. Fixed public IP and directly bound EIP both give the "
                   "instance its own public path; the script's instance "
                   "inventory shows which path each instance actually has. "
                   "NAT/SNAT is the shared egress for instances WITHOUT a "
                   "public path; DNAT is port mapping for instances reached "
                   "through a NAT gateway. Mixing the models (e.g. expecting "
                   "SNAT to affect an instance that has its own EIP) is a "
                   "frequent misconception."),
    },
    "self-managed-nat": {
        "question": ("We run our own NAT gateway on one ECS instance "
                     "(masquerade). What should be checked?"),
        "answer": ("Layered, read-only evidence chain: (1) the forwarding "
                   "switch inside that instance (sysctl net.ipv4.ip_forward), "
                   "(2) its NAT table rules (iptables -t nat -L POSTROUTING -n "
                   "listing), (3) the VPC route table pointing the traffic at "
                   "that instance, (4) its security group, (5) the client "
                   "side default route. All five steps are guidance; the "
                   "guest-side items come from customer-run read-only "
                   "commands, never from this skill."),
    },
    "egress-ip-identity": {
        "question": "What public IP does my instance really leave with?",
        "answer": ("Depends on the path: fixed public IP for a "
                   "bandwidth-enabled instance, its own EIP when bound, or "
                   "the SNAT entry's EIP when going through the NAT gateway. "
                   "Peer-side allow-lists must therefore use the SNAT EIP, "
                   "not the instance address. The EIP inventory printed by "
                   "the script shows which EIPs exist and what each is bound "
                   "to."),
    },
    "bandwidth-limits": {
        "question": "Traffic works but is slow / hits connection limits.",
        "answer": ("Public bandwidth is capped per billing form (fixed "
                   "bandwidth vs pay-by-traffic bursts); NAT-gateway "
                   "instances also carry per-gateway concurrent-connection "
                   "limits documented in the NAT gateway product docs. Read "
                   "the EIP Bandwidth values from the script output, then "
                   "confirm the live curve in CloudMonitor (console). "
                   "Semantics: " + HELP_DOCS["network_bandwidth"] + "."),
    },
    "windows-confidence": {
        "question": "Windows guests - how far does the guidance go?",
        "answer": ("The read-only guest commands for Windows "
                   "(Get-NetTCPConnection / Get-NetFirewallProfile etc.) are "
                   "equivalent in intent but differ in output format; when "
                   "conclusions rest on them, state them with reduced "
                   "confidence and quote the pasted output verbatim."),
    },
}

# ---------------------------------------------------------------------------
# Handoff sentence templates (S4)
# ---------------------------------------------------------------------------

HANDOFF_TEMPLATE = (
    "This looks like {reason}. It is outside the NAT / SNAT / DNAT "
    "port-mapping review scope; route it to {target}. Evidence already "
    "gathered here (instance inventory, EIP bindings, Cloud Assistant "
    "history) is summarized above - do not re-run the same queries there."
)
