#!/usr/bin/env python3
"""
_constants.py -- Built-in constants, API whitelist and knowledge tables
======================================================================
Module role
-----------
Single place for every literal this skill depends on: API identity (product
code, version, action whitelist), limits, timeouts, the read-only guest
inspection checklist, the error-attribution table, the hand-off matrix and the
per-scenario routing facts. The tables are distilled from real support tickets
and from the official Alibaba Cloud help documents indexed in
``references/help-doc-index.md``; they are embedded here as code constants
because ``scripts/`` may contain executable code only.

SECURITY
--------
This skill is strictly READ-ONLY. Every action in ``ALLOWED_ACTIONS`` is a
query-class read (name starts with ``Describe`` or with ``Get``); the whitelist
contains no operation that alters a resource and no operation that executes
anything inside a customer instance. Facts that only exist inside a guest are
never fetched by this skill: ``GUEST_EVIDENCE_CHECKLIST`` lists read-only
inspection commands for the CUSTOMER to run in their own session and paste back.
Nothing here, and no code that imports this module, ever accepts, reads, prints
or forwards an AccessKey, a SecretKey or an STS token: the ``aliyun`` CLI default
credential chain resolves credentials on its own. No panel, server, database or
console password is ever requested.

Every value in this module is a plain constant or a pure function.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Skill identity / observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-openapi-integration-guide"

# User-Agent template: AlibabaCloud-Agent-Skills/{skill-name}/{session-id}
USER_AGENT_PREFIX = "AlibabaCloud-Agent-Skills"
SESSION_ID_HEX_LENGTH = 32  # uuid.uuid4().hex

# ---------------------------------------------------------------------------
# Cloud API surface (verified against the installed aliyun CLI metadata)
# ---------------------------------------------------------------------------

ECS_POP_CODE = "ecs"
ECS_API_VERSION = "2014-05-26"

STS_POP_CODE = "sts"
STS_API_VERSION = "2015-04-01"
STS_ENDPOINT = "sts.aliyuncs.com"

# Region used only as a CLI fallback when the caller has not supplied one;
# every mode of this skill declares the region it actually used.
DEFAULT_REGION = "cn-hangzhou"

# Query-class reads this skill may issue, as (popCode, actionName).
READ_ONLY_ACTIONS = frozenset(
    {
        ("ecs", "DescribeInstances"),
        ("ecs", "DescribeInstanceStatus"),
        ("ecs", "DescribeAvailableResource"),
        ("ecs", "DescribeCloudAssistantStatus"),
        ("ecs", "DescribeInvocations"),
        ("sts", "GetCallerIdentity"),
    }
)

# The complete set of actions any script in this skill may send. It is exactly
# the read-only set above: this skill holds no execution and no mutating
# capability, so there is nothing to add and nothing to gate.
ALLOWED_ACTIONS = READ_ONLY_ACTIONS

# ---------------------------------------------------------------------------
# Limits and timeouts
# ---------------------------------------------------------------------------

# Per-call subprocess timeout (MUST 7.6.1: every call passes this explicitly).
DEFAULT_TIMEOUT = 60

# Upper bound for reading back Cloud Assistant invocation history that the
# customer produced themselves. This skill only reads that history; it never
# produces it.
INVOCATION_HISTORY_PAGE_SIZE = 10

MAX_PAGES = 10
PAGE_SIZE = 50
MAX_INSTANCE_ROWS = 200

# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

REGION_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,40}$")
# ECS RequestId is an upper-case dashed UUID; the OSS-style id is 24 hex chars.
REQUEST_ID_RE = re.compile(
    r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
    r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$|^[0-9A-Fa-f]{16,32}$"
)
# Host names a customer may paste (endpoint / bucket / accelerated domain).
HOSTNAME_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,250}$")

# Guest platform family -> the command family the customer's own session uses.
# This is a labelling table for printed guidance; this skill dispatches nothing.
COMMAND_TYPE_BY_OS = {"linux": "Shell", "windows": "PowerShell"}


def is_valid_region(region: str) -> bool:
    """True when `region` looks like an Alibaba Cloud region id."""
    return bool(region) and bool(REGION_ID_RE.match(region))


def is_valid_instance_id(instance_id: str) -> bool:
    """True when `instance_id` looks like an ECS instance id."""
    return bool(instance_id) and bool(INSTANCE_ID_RE.match(instance_id))


def is_valid_host_name(host: str) -> bool:
    """True when `host` looks like a plain host name (no scheme, no path)."""
    return bool(host) and bool(HOSTNAME_RE.match(host.strip().lower()))


def looks_like_openapi_request_id(token: str) -> bool:
    """True when `token` has the shape of an OpenAPI RequestId.

    Used as an *evidence* signal in the triage step: a RequestId in the
    customer's own error message points at an Alibaba Cloud OpenAPI call,
    while its absence points at the customer's own business API (which is
    out of scope: see references/trigger-triage.md).
    """
    return bool(token) and bool(REQUEST_ID_RE.match(token.strip()))


def normalise_os_type(raw: str) -> str:
    """Map free text, or the OS type a read returned, onto a guest family.

    Pure function returning exactly "linux" or "windows"; anything
    unrecognisable is treated as linux, which is the more common guest here and
    the family whose checklist commands are harmless to print.
    """
    value = (raw or "").strip().lower()
    if not value:
        return "linux"
    if value.startswith("win") or "windows" in value:
        return "windows"
    return "linux"


def cloud_assistant_ready(row) -> bool:
    """True when one Cloud Assistant status row reports the agent as ready.

    The readiness flag is returned as the string "true"/"false", so it is
    compared as a string: a plain boolean comparison would silently report
    every instance as not ready.
    """
    if not isinstance(row, dict):
        return False
    return str(row.get("CloudAssistantStatus", "")).strip().lower() == "true"


# ---------------------------------------------------------------------------
# Guest evidence checklist -- read-only commands the CUSTOMER runs and pastes
# ---------------------------------------------------------------------------
# What no cloud read can see: whether an object-storage mount is really
# present, which mount options the kernel recorded, whether a file the
# application just wrote can be stat'ed, which port the service listens on,
# what the guest firewall allows, how much of a volume the guest reports. Those
# facts live inside the instance.
#
# This skill holds no capability to reach into a guest and never acquires one.
# The list below is therefore a *print-out*: scripts/guest_evidence.py renders
# it for the customer, who runs the command in their own Workbench, VNC or SSH
# session and pastes the output back. Every entry reads state only.
#
# `path_arg` marks an entry whose <path> placeholder the customer fills in with
# their own directory; the skill never assembles or executes the line.

GUEST_EVIDENCE_CHECKLIST = (
    {
        "name": "mounts",
        "os_type": "linux",
        "command": "findmnt -l",
        "path_arg": False,
        "shows": "every mounted filesystem, so an ossfs / NFS / block-device "
                 "mount and its mount point are visible at once",
    },
    {
        "name": "mount-point",
        "os_type": "linux",
        "command": "findmnt -T {path}",
        "path_arg": True,
        "shows": "the filesystem actually serving a given directory, which "
                 "answers 'is this path really the OSS mount'",
    },
    {
        "name": "dir-list",
        "os_type": "linux",
        "command": "ls -la {path}",
        "path_arg": True,
        "shows": "whether objects written through the bucket appear in the "
                 "mount, and with what size and timestamps",
    },
    {
        "name": "file-stat",
        "os_type": "linux",
        "command": "stat {path}",
        "path_arg": True,
        "shows": "metadata of one file: size, link count, change times",
    },
    {
        "name": "fs-usage",
        "os_type": "linux",
        "command": "df -h",
        "path_arg": False,
        "shows": "capacity the guest reports per filesystem; mounts such as "
                 "ossfs report synthetic values, so read this as a visibility "
                 "check and not as a capacity number",
    },
    {
        "name": "path-size",
        "os_type": "linux",
        "command": "du -sh {path}",
        "path_arg": True,
        "shows": "how much a single directory consumes; on a large tree this "
                 "is slow, so keep the path narrow",
    },
    {
        "name": "deleted-open",
        "os_type": "linux",
        "command": "lsof +L1",
        "path_arg": False,
        "shows": "files already unlinked but still held open - the classic "
                 "'space is gone yet nothing is in the directories' finding",
    },
    {
        "name": "listening-ports",
        "os_type": "linux",
        "command": "ss -lntp",
        "path_arg": False,
        "shows": "listening TCP ports with the owning process, which is the "
                 "only way to learn the port a CDN origin must point at",
    },
    {
        "name": "guest-firewall",
        "os_type": "linux",
        "command": "firewall-cmd --list-all",
        "path_arg": False,
        "shows": "the active guest firewall zone and the ports it allows - "
                 "listing only, it changes no rule",
    },
    {
        "name": "packet-filter",
        "os_type": "linux",
        "command": "iptables -L -n",
        "path_arg": False,
        "shows": "packet filter rules with counters - listing only, it changes "
                 "no rule",
    },
    {
        "name": "volumes",
        "os_type": "windows",
        "command": "Get-Volume",
        "path_arg": False,
        "shows": "Windows volume health, size and remaining free space",
    },
    {
        "name": "drives",
        "os_type": "windows",
        "command": "Get-PSDrive",
        "path_arg": False,
        "shows": "per-drive used and free space as the guest sees it",
    },
    {
        "name": "win-dir-list",
        "os_type": "windows",
        "command": "Get-ChildItem -Force {path}",
        "path_arg": True,
        "shows": "directory content including hidden entries, used to confirm "
                 "whether a mapped share exposes newly written objects",
    },
    {
        "name": "win-listening-ports",
        "os_type": "windows",
        "command": "Get-NetTCPConnection -State Listen",
        "path_arg": False,
        "shows": "listening TCP ports and their owning process",
    },
    {
        "name": "win-firewall-profile",
        "os_type": "windows",
        "command": "Get-NetFirewallProfile",
        "path_arg": False,
        "shows": "whether each Windows firewall profile is enabled - state "
                 "only, it changes no setting",
    },
)

_CHECKLIST_INDEX = {
    (entry["name"], entry["os_type"]): entry for entry in GUEST_EVIDENCE_CHECKLIST
}

GUEST_EVIDENCE_RULES = (
    "This skill never runs a command inside a customer instance and holds no "
    "permission that could. Every entry above is printed for the customer to "
    "run in their own session and paste back.",
    "Only these read-only listing commands are ever suggested. Nothing that "
    "writes, removes, moves, truncates, formats, remounts, restarts, reloads or "
    "kills is suggested, and the list is not widened on request.",
    "Suggest one command at a time, with its purpose and what it proves, so "
    "the customer knows exactly what will be read before running it.",
    "Never ask for, accept or record a panel, server, database or console "
    "password in order to obtain a reading; tell the customer explicitly not "
    "to paste one into a ticket.",
    "When the customer cannot run a command, the conclusion that depends on it "
    "is reported as unavailable. It is never inferred from a cloud read.",
    "NTFS has no inode equivalent. A file-count limit on Windows is reported "
    "with an explicit low-confidence note, never as a measured value.",
    "A capacity or inode reading belongs to the capacity axis: hand it off with "
    "the reading attached instead of diagnosing it here.",
)


def checklist_for(os_type: str) -> list:
    """Checklist entries for one guest platform family, in printed order."""
    family = normalise_os_type(os_type)
    return [e for e in GUEST_EVIDENCE_CHECKLIST if e["os_type"] == family]


def checklist_names(os_type: str) -> list:
    """Names of the checklist entries for one guest platform family."""
    return [entry["name"] for entry in checklist_for(os_type)]


def get_checklist_entry(name: str, os_type: str) -> dict:
    """Return one checklist entry, raising KeyError that names the allowed set.

    Pure lookup used for printing. It never builds, validates or returns a
    command for execution: the ``command`` field is text the customer reads.
    """
    family = normalise_os_type(os_type)
    entry = _CHECKLIST_INDEX.get((name, family))
    if entry is None:
        raise KeyError(
            f"no read-only checklist entry {name!r} for {family!r}; "
            f"available: {', '.join(checklist_names(family)) or '(none)'}"
        )
    return entry


# ---------------------------------------------------------------------------
# Preamble printed above every guest evidence checklist
# ---------------------------------------------------------------------------
# This skill holds no execution capability, so there is no confirmation gate to
# disclose: the preamble states plainly who runs the command and that the skill
# itself never does.

GUEST_CHECKLIST_PREAMBLE = (
    "The facts below exist only inside instance {instance_id} ({region_id}, "
    "{os_type}). This skill is read-only: it does not run anything inside your "
    "instance and it cannot. Run ONE command at a time in your own Workbench, "
    "VNC or SSH session and paste the output back.\n"
    "  effect  : every command listed reads state only - it writes nothing to "
    "disk, changes no configuration and restarts nothing.\n"
    "  scope   : the single instance named above.\n"
    "  secrets : do not paste a panel, server, database or console password "
    "into this conversation or into a support ticket; none of these commands "
    "needs one."
)


# ---------------------------------------------------------------------------
# Error / error-message attribution table
# ---------------------------------------------------------------------------
# Every row was observed in the tickets behind this tier or documented in the
# official help centre; `confidence` records how strong that basis is.

ERROR_TABLE = (
    {
        "code": "NotSupportedEndpoint",
        "product": "ecs",
        "cause": "The call reached an endpoint (or used a parameter style) "
                 "that does not support that action, so the action never ran.",
        "check_first": "Compare the region flag and the endpoint with the "
                       "action's documented product and region; a region "
                       "value passed in the wrong flag position is the usual "
                       "shape of this failure.",
        "next_step": "Re-issue the query with the region passed as the API "
                     "parameter, or read the same data in the console; the "
                     "clean-up the customer wanted next is irreversible and "
                     "stays a manual console step.",
        "handoff": "console-guidance",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "NotEnoughBalance",
        "product": "ecs",
        "cause": "Opening a pay-as-you-go instance through the API requires an "
                 "available balance of at least 100 CNY (cash plus vouchers), "
                 "while the console wizard may let a smaller balance through.",
        "check_first": "Compare the account's available balance with that "
                       "threshold; the same order succeeding in the console is "
                       "expected, not a contradiction.",
        "next_step": "Top up the account, or open the instance in the console. "
                     "Balance and refund handling is a commercial process: "
                     "hand off to a support ticket.",
        "handoff": "commercial",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "InvalidOperation.Conflict",
        "product": "ecs",
        "cause": "The instance is already inside another transition, so the "
                 "requested operation conflicts with it - typically a stop "
                 "requested while the instance is still stopping.",
        "check_first": "Read the instance state with "
                       "collect_integration_context.py before anything is "
                       "requested again.",
        "next_step": "Hand off to the instance-state diagnosis skill. A forced "
                     "stop needs a snapshot taken first, and that is a manual "
                     "decision the customer makes in the console.",
        "handoff": "alibabacloud-ecs-instance-state-diagnosis",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "must use specified endpoint",
        "product": "oss",
        "cause": "OSS carries its region inside the endpoint host name and has "
                 "no region parameter, unlike the ECS-family RPC APIs where the "
                 "region is a mandatory request parameter.",
        "check_first": "Confirm the endpoint host matches the bucket's own "
                       "region, and that no region parameter is being forced "
                       "into an OSS call.",
        "next_step": "Correct the endpoint in the client configuration; ask for "
                     "the RequestId of one failing request to confirm which "
                     "bucket the server resolved.",
        "handoff": "none",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "ERR_NAME_NOT_RESOLVED",
        "product": "oss",
        "cause": "The host name in the request does not exist: usually a "
                 "mistyped bucket name, or a bucket name embedded twice in the "
                 "endpoint.",
        "check_first": "Re-read the bucket name and the endpoint from the "
                       "console rather than from the client file; a RequestId "
                       "from the failing request lets support confirm which "
                       "bucket the server saw.",
        "next_step": "Correct the client configuration and retest one request.",
        "handoff": "none",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "403 WAF-style block page",
        "product": "self-hosted",
        "cause": "A block page that mentions a web application firewall is not "
                 "proof that Alibaba Cloud WAF produced it: an IIS module or "
                 "third-party security software on the customer's own server "
                 "can emit the same wording.",
        "check_first": "Read the response headers, especially the Server "
                       "header, and check whether the domain is really "
                       "onboarded to WAF.",
        "next_step": "If the header names the origin web server, investigate on "
                     "the instance (site configuration, security software); "
                     "otherwise hand off to the security axis.",
        "handoff": "manual-investigation",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "protocol and port not onboarded to WAF",
        "product": "target-site",
        "cause": "The block is enforced by the site being called, not by "
                 "anything in the caller's account.",
        "check_first": "Confirm which side produced the notice and capture one "
                       "full response.",
        "next_step": "Contact the target site's operator; only request headers "
                     "or a different access path on the caller side are in the "
                     "customer's control.",
        "handoff": "counterparty",
        "confidence": "ticket-evidenced",
    },
    {
        "code": "net::ERR_CONNECTION_CLOSED",
        "product": "compliance",
        "cause": "Connection resets that appear in one client but not in a "
                 "browser are commonly a filing-compliance block on the domain "
                 "or on the calling platform.",
        "check_first": "Compare a browser request with the failing client, and "
                       "check the filing state of the domain.",
        "next_step": "Hand off to the filing compliance channel; no cloud read "
                     "can settle a filing problem.",
        "handoff": "filing-compliance",
        "confidence": "summary-level",
    },
    {
        "code": "context deadline exceeded",
        "product": "cross-border",
        "cause": "The endpoint being called is outside the Chinese mainland and "
                 "the request path is unreliable, so the client gives up before "
                 "a session is established - typical of certificate-issuance "
                 "and third-party DNS API calls made from a mainland instance.",
        "check_first": "Resolve and time one request to that host from a "
                       "machine on the same network, and confirm the target is "
                       "an overseas endpoint.",
        "next_step": "Either use a certificate service hosted in the same "
                     "region as the instance, or move issuance to a host with "
                     "reliable reachability. Both are manual.",
        "handoff": "network-quality-manual",
        "confidence": "summary-level",
    },
    {
        "code": "TLS handshake failure",
        "product": "client-side",
        "cause": "Local protocol and cipher-suite configuration, a stale "
                 "certificate cache, or an unstable path to the revocation "
                 "server - not an Alibaba Cloud service fault. Certificate "
                 "revocation (CRL / OCSP) fetch failures land here.",
        "check_first": "Capture the handshake with a verbose client, and test "
                       "the exact port: a reachable host on one port says "
                       "nothing about port 443.",
        "next_step": "OS-level fixes such as editing the certificate store or "
                     "the system registry stay manual, and a snapshot has to "
                     "exist before the customer attempts them.",
        "handoff": "manual-investigation",
        "confidence": "summary-level",
    },
    {
        "code": "Throttling / Throttling.User",
        "product": "any",
        "cause": "Request rate limit hit; transient.",
        "check_first": "Nothing to fix on the resource: this skill retries with "
                       "backoff and reports the residual failure.",
        "next_step": "Rerun the mode that degraded, or read the value in the "
                     "console.",
        "handoff": "none",
        "confidence": "documented",
    },
    {
        "code": "NoPermission / ImplicitDeny",
        "product": "any",
        "cause": "The credential in use is not allowed to call that action, or "
                 "an explicit deny applies to it.",
        "check_first": "Name the missing action and confirm which account the "
                       "credential belongs to (sts_token.py prints it).",
        "next_step": "Attach the minimal policy in references/ram-policies.md "
                     "to the RAM user or role, then rerun the same command.",
        "handoff": "none",
        "confidence": "documented",
    },
)


def _code_tokens(code: str) -> list:
    """Split a table key into the individual code-shaped tokens it mentions.

    ``"Throttling / Throttling.User"`` covers two spellings of the same
    failure, so a lookup must be able to find either of them.
    """
    return [t for t in re.split(r"[\s/]+", (code or "").strip().lower()) if t]


# A token only counts as an error code when it is long, or carries one of the
# separators real codes use. Without that filter, an ordinary word inside a
# table key ("endpoint", "handshake", "protocol") would match half of the
# tickets in this tier and attribute them to the wrong cause.
_CODE_SEPARATOR_CHARS = (".", "_", "::")


def _is_code_shaped(token: str) -> bool:
    """True when `token` is plausible as a verbatim error code."""
    if not re.match(r"^[a-z][a-z0-9._:-]{7,}$", token):
        return False
    return any(sep in token for sep in _CODE_SEPARATOR_CHARS) or len(token) >= 14


def find_error_entry(code: str) -> dict:
    """Look an error row up by exact code, then by containment, then by token.

    Returns None when nothing matches: an unknown error is reported as unknown,
    never mapped onto the nearest-looking row.
    """
    needle = (code or "").strip().lower()
    if not needle:
        return None
    for row in ERROR_TABLE:
        if row["code"].lower() == needle:
            return row
    for row in ERROR_TABLE:
        if needle in row["code"].lower():
            return row
    for row in ERROR_TABLE:
        for token in _code_tokens(row["code"]):
            if _is_code_shaped(token) and token in needle:
                return row
    return None


# ---------------------------------------------------------------------------
# Hand-off matrix: symptoms this tier must recognise and route away
# ---------------------------------------------------------------------------

HANDOFF_RULES = (
    {
        "tokens": ("growpart", "extend not applied", "not visible after",
                   "partition table", "resize2fs"),
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "note": "a resized cloud disk whose partition or file system does not "
                "reflect the new size belongs to the expansion axis; attach the "
                "region, disk id and partition facts already collected.",
    },
    {
        "tokens": ("stuck stopping", "stuck starting", "cannot start",
                   "does not boot", "boot loop", "out of memory", "oom",
                   "invalidoperation.conflict"),
        "target": "alibabacloud-ecs-instance-state-diagnosis",
        "note": "an instance frozen in a transition state belongs to the "
                "instance-state axis; attach the state readings and any "
                "RequestId of a failed operation.",
    },
    {
        "tokens": ("inode", "file count limit", "too many small files",
                   "cannot create new file", "capacity almost exhausted"),
        "target": "the disk-capacity diagnosis skill",
        "note": "capacity and inode consumption belong to the capacity axis; "
                "this skill keeps only the integration half, which is moving "
                "attachments or backups to object storage.",
    },
    {
        "tokens": ("iops", "io slow", "io throttled", "throughput capped",
                   "burst credit"),
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "note": "disk IO performance against the instance and disk "
                "specification belongs to the IO axis.",
    },
    {
        "tokens": ("cli install", "configure profile", "command syntax",
                   "unknown flag", "command not found"),
        "target": "alibabacloud-cli-guidance",
        "note": "generic CLI installation, credential profiles and command "
                "syntax are that skill's scope; this skill keeps the "
                "per-product endpoint, parameter-set and error-code view.",
    },
    {
        "tokens": ("refund", "unsubscribe", "waive", "invoice", "coupon",
                   "billing dispute"),
        "target": "a human support ticket",
        "note": "commercial actions are never simulated: state the boundary, "
                "point at Billing Management, and hand off.",
    },
    {
        "tokens": ("format the disk", "wipe", "clear data", "purge",
                   "restart the instance", "power off"),
        "target": "manual console steps, with a risk statement first",
        "note": "irreversible operations get a manual procedure and an "
                "explicit statement of what cannot be undone; this skill never "
                "issues them and never writes a command for the customer to "
                "paste into a shell.",
    },
    {
        "tokens": ("cross border", "overseas api", "access from abroad",
                   "high latency to overseas", "packet loss abroad"),
        "target": "manual network-quality assessment",
        "note": "reachability across the border is a link-quality question; "
                "collect the evidence pack and hand off for a human assessment "
                "of overseas hosting or acceleration.",
    },
)


def match_handoff(text: str) -> dict:
    """Return the first hand-off rule whose token appears in `text`, else None.

    Short tokens are matched as whole words: "oom" must not fire because a
    sentence happens to contain "room" or "floor".
    """
    haystack = (text or "").lower()
    for rule in HANDOFF_RULES:
        for token in rule["tokens"]:
            if len(token) <= 4:
                if re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])",
                             haystack):
                    return rule
            elif token in haystack:
                return rule
    return None


# ---------------------------------------------------------------------------
# Aliyun OpenAPI vs the customer's own business API
# ---------------------------------------------------------------------------
# The dominant mis-triage in this tier is a customer saying "my API fails"
# while meaning their own application endpoint. Classifying that first is what
# keeps the diagnosis on the right side of the boundary.

ALIYUN_HOST_MARKERS = (
    ".aliyuncs.com",
    ".alibabacloud.com",
    ".console.aliyun.com",
    ".oss-",
    ".vpc-",
)

# OSS endpoint hosts start with this hint and carry the region inside the host
# name, which is why OSS takes no region parameter of its own.
OSS_ENDPOINT_HINT = "oss-"

# Read-only commands the CUSTOMER runs to produce reachability evidence. These
# are printed as text in an evidence pack; this skill never executes them.
EVIDENCE_COMMANDS_LINUX = (
    "curl -v --max-time 15 https://<target-host>/  # response headers, "
    "including Server, identify who is answering",
    "curl -s --max-time 10 https://<egress-address-lookup>/  # the source "
    "address the far side sees; the customer picks that service, this skill "
    "names none",
    "telnet <ip-address> <port>  # a port test needs an address plus a port, "
    "never a URL",
    "ip route get <destination-ip>  # which interface and gateway the host "
    "would use",
)

EVIDENCE_COMMANDS_WINDOWS = (
    "Test-NetConnection <host> -Port 443  # per-port reachability plus the "
    "resolved address",
    "Resolve-DnsName <host>  # what the host name currently resolves to",
    "curl.exe -v --max-time 15 https://<target-host>/  # headers of the "
    "answering component",
)

# ---------------------------------------------------------------------------
# Integration playbooks: what the cloud reads can and cannot settle per topic
# ---------------------------------------------------------------------------
# Detail lives in references/ (the sanctioned place for prose tables); these
# records keep only the routing facts the entry scripts must state verbatim.

SCENARIOS = (
    {
        "key": "oss-mount",
        "title": "OSS bucket presented as a directory of an ECS instance",
        "cloud_checks": (
            "instance region, OS name and VPC association from DescribeInstances: "
            "these decide whether the internal endpoint of the bucket is usable "
            "at all and which mount form applies",
        ),
        "checklist": ("mounts", "dir-list"),
        "manual": (
            "RAM authorization in the account that owns the bucket when the two "
            "resources sit in different accounts",
            "installing ossfs and issuing the mount statement inside the guest "
            "(a configuration change, so it is guided and never issued here)",
        ),
        "reference": "references/oss-mount-endpoint.md",
        "risk": (
            "an object storage mount is not a block disk: latency is tens of "
            "milliseconds, rename and append semantics differ, and it must not "
            "host a database or an application install"
        ),
    },
    {
        "key": "image-migration",
        "title": "Bringing an external or existing system into ECS as an image",
        "cloud_checks": (
            "instance region and current image id from DescribeInstances; "
            "target-region sellable instance types from DescribeAvailableResource "
            "when the plan involves another region"
        ),
        "checklist": (),
        "manual": (
            "format conversion outside Alibaba Cloud when the source export is "
            "not RAW / VHD / QCOW2 / VMDK",
            "the image upload, import, copy and share tasks in the console, plus "
            "the bucket that receives them",
        ),
        "reference": "references/image-import-export-copy.md",
        "risk": (
            "only a custom image can open an instance, and the upload, the "
            "resulting snapshot and any copied image all carry storage charges"
        ),
    },
    {
        "key": "cross-region-rds",
        "title": "ECS reaching an RDS instance in another region",
        "cloud_checks": (
            "instance region, VPC id, vSwitch id and private address from "
            "DescribeInstances: the region and VPC comparison is what proves the "
            "two ends are not already on one network"
        ),
        "checklist": (),
        "manual": (
            "transit-router or peering configuration, or the image copy plus a "
            "new purchase in the target region",
        ),
        "reference": "references/cross-region-network.md",
        "risk": (
            "cross-region interconnectivity is billed on the networking side, and "
            "a second instance means a second set of licences and data copies"
        ),
    },
    {
        "key": "cdn-origin",
        "title": "CDN or a certificate in front of an ECS origin",
        "cloud_checks": (
            "public address and security group ids from DescribeInstances so the "
            "origin address and the ports to open can be named exactly"
        ),
        "checklist": ("listening-ports",),
        "manual": (
            "security-group rule changes, web-server site port and certificate "
            "binding, CDN origin port, CNAME switch and cache refresh",
        ),
        "reference": "references/cdn-oss-ecs-chain.md",
        "risk": (
            "a layer-4 load balancer listener cannot carry the certificate: it "
            "belongs to the HTTPS service on the backend instances"
        ),
    },
    {
        "key": "ak-security",
        "title": "A credential or an instance is flagged as misused",
        "cloud_checks": (
            "caller identity from STS GetCallerIdentity to state which account "
            "and principal is affected; instance inventory from DescribeInstances "
            "to spot resources the customer does not recognise"
        ),
        "checklist": (),
        "manual": (
            "disabling or rotating the credential in RAM, enabling MFA, the "
            "action-audit event review, the security-centre alert workflow and "
            "the security-group block of a suspicious address",
        ),
        "reference": "references/ak-security-response.md",
        "risk": (
            "every containment step is a change: this skill lists the order and "
            "the console path, and never performs the disable, rotation or block "
            "itself"
        ),
    },
    {
        "key": "general",
        "title": "Integration question with no topic named yet",
        "cloud_checks": (
            "instance inventory, region, OS, network placement and current "
            "instance state from DescribeInstances and DescribeInstanceStatus"
        ),
        "checklist": (),
        "manual": ("clarify which product pair the customer is wiring up",),
        "reference": "references/trigger-triage.md",
        "risk": "no change is planned until the topic and the region are known",
    },
)

_SCENARIO_INDEX = {s["key"]: s for s in SCENARIOS}


def get_scenario(key: str) -> dict:
    """Return one scenario playbook, defaulting to the general one."""
    return _SCENARIO_INDEX.get((key or "general").strip().lower(),
                               _SCENARIO_INDEX["general"])


def scenario_keys() -> list:
    """All scenario keys, for argparse choices and error text."""
    return sorted(_SCENARIO_INDEX)


# ---------------------------------------------------------------------------
# Boundary assertions (normal / boundary / invalid) for the pure functions
# above, so a broken table or validator fails at import time.
# ---------------------------------------------------------------------------

assert is_valid_region("cn-hangzhou") and is_valid_region("cn-qingdao")
assert not is_valid_region("CN-Hangzhou") and not is_valid_region("")
assert is_valid_instance_id("i-2ze956yfs6tapjr23kvu")
assert not is_valid_instance_id("i-") and not is_valid_instance_id("disk-1")
assert is_valid_host_name("oss-cn-qingdao.aliyuncs.com")
assert not is_valid_host_name("https://oss-cn-qingdao.aliyuncs.com/")
assert not is_valid_host_name("")
# RequestId shapes: dashed UUID, compact hex, and a rejection.
assert looks_like_openapi_request_id("473469C7-AA6F-4DC5-B3DB-A3DC0DE3C83E")
assert looks_like_openapi_request_id("6A768BE45181143030564478")
assert not looks_like_openapi_request_id("request-1")
assert not looks_like_openapi_request_id("")
# OS family mapping: normal, alias, boundary (empty), invalid.
assert normalise_os_type("Windows Server 2022") == "windows"
assert normalise_os_type("windows") == "windows"
assert normalise_os_type("Alibaba Cloud Linux 3") == "linux"
assert normalise_os_type("") == "linux" and normalise_os_type(None) == "linux"
assert normalise_os_type("nonsense") == "linux"
# Cloud Assistant readiness is a string flag, not a boolean.
assert cloud_assistant_ready({"CloudAssistantStatus": "true"}) is True
assert cloud_assistant_ready({"CloudAssistantStatus": "false"}) is False
assert cloud_assistant_ready({"CloudAssistantStatus": True}) is True
assert cloud_assistant_ready({}) is False and cloud_assistant_ready(None) is False
# Guest evidence checklist: read-only, closed, grouped per family.
assert checklist_names("linux") and checklist_names("windows")
assert "mounts" in checklist_names("linux")
assert "volumes" in checklist_names("windows")
assert all(e["os_type"] == "linux" for e in checklist_for("linux"))
assert all(e["os_type"] == "windows" for e in checklist_for("windows"))
assert get_checklist_entry("mounts", "linux")["command"] == "findmnt -l"
assert get_checklist_entry("volumes", "Windows Server 2022")["command"] == "Get-Volume"
try:
    get_checklist_entry("remove-files", "linux")
except KeyError:
    pass
else:
    raise AssertionError("checklist lookup accepted an unlisted entry")
# No printable checklist entry may carry a side effect.
for _entry in GUEST_EVIDENCE_CHECKLIST:
    assert _entry["command"] and isinstance(_entry["shows"], str)
    assert not re.search(
        r"(?i)\b(rm|rmdir|del|erase|mv|dd|truncate|mkfs|format|fsck|touch|echo"
        r"|kill|killall|shutdown|reboot|halt|mount|umount|systemctl|service"
        r"|set|new|remove|clear|clean|write|out-file|del\b)",
        _entry["command"],
    ), f"checklist entry {_entry['name']} is not read-only"
# The whitelist is exactly the read-only set: no gated or mutating action exists.
assert ALLOWED_ACTIONS == READ_ONLY_ACTIONS
assert len(ALLOWED_ACTIONS) == 6
assert all(action.startswith(("Describe", "Get")) for _, action in ALLOWED_ACTIONS)
assert not any("*" in action for _, action in ALLOWED_ACTIONS)
# error lookup: exact, case-insensitive, multi-token, and unknown
assert find_error_entry("NotEnoughBalance")["handoff"] == "commercial"
assert find_error_entry("notsupportedendpoint")["product"] == "ecs"
assert find_error_entry("Throttling.User")["code"].startswith("Throttling")
assert find_error_entry("InvalidOperation.Conflict")["handoff"] == (
    "alibabacloud-ecs-instance-state-diagnosis")
assert find_error_entry("ERR_NAME_NOT_RESOLVED")["product"] == "oss"
assert find_error_entry("") is None
assert find_error_entry("SomethingUnheardOf") is None
# code-shaped filter: a verbatim code inside a sentence matches, an ordinary
# word lifted out of a table key must not drag in the wrong row.
assert _is_code_shaped("notsupportedendpoint")
assert _is_code_shaped("err_name_not_resolved")
assert not _is_code_shaped("endpoint") and not _is_code_shaped("handshake")
assert find_error_entry(
    "the mini program reports net::ERR_CONNECTION_CLOSED here")["handoff"] == (
    "filing-compliance")
assert find_error_entry("the endpoint value looks wrong to me") is None
assert find_error_entry("a TLS handshake failure on another site") is None
# hand-off matching
assert match_handoff("growpart failed after the disk was sized up")["target"] == (
    "alibabacloud-ecs-disk-expand-diagnosis")
assert match_handoff("INODES are exhausted")["target"] == (
    "the disk-capacity diagnosis skill")
assert match_handoff("please refund this order")["target"] == "a human support ticket"
assert match_handoff("unrelated wording") is None
assert match_handoff("aliyun: command not found")["target"] == (
    "alibabacloud-cli-guidance")
assert match_handoff("the guest was terminated by the oom killer")["target"] == (
    "alibabacloud-ecs-instance-state-diagnosis")
# Short tokens must not fire inside unrelated words, and a missing resource is
# not a CLI-installation question.
assert match_handoff("there is no room left in this report") is None
assert match_handoff("the instance was not found in the console") is None
# scenario routing
assert get_scenario("oss-mount")["checklist"] == ("mounts", "dir-list")
assert get_scenario("not-a-topic")["key"] == "general"
assert set(scenario_keys()) == {s["key"] for s in SCENARIOS}
for _scenario in SCENARIOS:
    assert _scenario["reference"].startswith("references/")
assert COMMAND_TYPE_BY_OS == {"linux": "Shell", "windows": "PowerShell"}
