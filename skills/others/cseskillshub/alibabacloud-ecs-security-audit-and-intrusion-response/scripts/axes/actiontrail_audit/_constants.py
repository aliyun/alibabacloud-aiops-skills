#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the ECS ActionTrail audit skill
=========================================================================
SECURITY: This skill is strictly READ-ONLY. It never reads, writes or caches
any credentials; authentication is resolved exclusively by the aliyun CLI
default credential chain. No explicit credential handling in this module.

Per the platform packaging rule, scripts/ may only contain executable code,
so all static reference data (query limits, region probe list, audit
event-name map, console entry URLs, no-record checklist) distilled from real
support tickets and official help documents is embedded here as Python
constants. There are NO data files in this skill.
"""

# ---------------------------------------------------------------------------
# Skill identity / CLI invocation defaults
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-actiontrail-audit"

# Per-call timeout (seconds) applied to every aliyun CLI subprocess run.
DEFAULT_TIMEOUT = 60

# Transient-error retry policy (Throttling / 5xx / timeout).
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 2  # wait before retry N is N * 2s (2s, 4s)

# Central STS endpoint (region-less identity service).
STS_ENDPOINT = "sts.aliyuncs.com"

# API versions (informational; the aliyun CLI carries its own metadata).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# ---------------------------------------------------------------------------
# Audit-record retention window
# ---------------------------------------------------------------------------

# The ActionTrail console event query and the ECS instance "Operation
# Records" tab both cover the last 90 days by default (verified from real
# support-ticket guidance). Older operations are only retrievable when a
# trail was created IN ADVANCE to deliver audit logs to OSS or SLS.
RETENTION_DAYS = 90

# ---------------------------------------------------------------------------
# Region probe list (used only when the caller does not provide a region)
# ---------------------------------------------------------------------------

COMMON_REGIONS = [
    "cn-hangzhou",
    "cn-shanghai",
    "cn-beijing",
    "cn-shenzhen",
    "cn-qingdao",
    "cn-zhangjiakou",
    "cn-huhehaote",
    "cn-wulanchabu",
    "cn-chengdu",
    "cn-heyuan",
    "cn-guangzhou",
    "cn-nanjing",
    "cn-fuzhou",
    "ap-southeast-1",
    "ap-northeast-1",
    "us-west-1",
    "us-east-1",
    "eu-central-1",
]

# ---------------------------------------------------------------------------
# Operation intent -> audit event name map
# ---------------------------------------------------------------------------
# verified=True entries were read from real support-ticket dialogues in which
# the event name was used successfully by support staff. Unverified entries
# carry event_name=None and MUST NEVER be asserted as fact; the guidance is
# then to search the audit trail by resource name (instance ID) and to
# consult the official audit-events catalog (DOC_AUDIT_EVENTS_OF_ECS).
EVENT_MAP = {
    "bandwidth-change": {
        "label": "Bandwidth / network specification change",
        "event_name": "ModifyInstanceNetworkSpec",
        "verified": True,
        "candidates": [],
        "note": ("Verified from a real ticket dialogue: support guided the "
                 "customer to search this exact event name in the audit "
                 "console for bandwidth upgrade history."),
    },
    "snapshot-rollback": {
        "label": "Disk rolled back to a snapshot",
        "event_name": "ResetDisk",
        "verified": True,
        "candidates": [],
        "note": ("Verified from a real ticket dialogue: searching this event "
                 "name shows snapshot-rollback records for the target disk "
                 "(filter additionally by the disk or instance ID as the "
                 "resource name)."),
    },
    "instance-stop": {
        "label": "Instance stopped / shut down",
        "event_name": "StopInstances",
        "verified": True,
        "candidates": [],
        "note": ("Verified from a real ticket dialogue: the stop event name "
                 "is the plural form. Customers who guessed a singular form "
                 "found nothing and wrongly concluded the record was "
                 "deleted."),
    },
    "instance-start": {
        "label": "Instance started",
        "event_name": None,
        "verified": False,
        "candidates": ["StartInstance", "StartInstances"],
        "note": ("NOT verified in this skill's evidence. Do not assert a "
                 "single name; search by resource name (instance ID) or try "
                 "both candidates in the console, and confirm against the "
                 "official audit-events catalog before quoting a name."),
    },
    "replace-system-disk": {
        "label": "System disk replaced / reinitialized",
        "event_name": None,
        "verified": False,
        "candidates": [],
        "note": ("NOT verified in this skill's evidence (the ticket only "
                 "confirms the console wording, not the event name). Search "
                 "by resource name (instance ID) around the suspected date "
                 "and confirm names against the official audit-events "
                 "catalog."),
    },
}

# Free-text intent words accepted by --intent normalization.
INTENT_ALIASES = {
    "bandwidth": "bandwidth-change",
    "network": "bandwidth-change",
    "spec": "bandwidth-change",
    "upgrade": "bandwidth-change",
    "stop": "instance-stop",
    "stopped": "instance-stop",
    "shutdown": "instance-stop",
    "shut": "instance-stop",
    "start": "instance-start",
    "boot": "instance-start",
    "snapshot": "snapshot-rollback",
    "rollback": "snapshot-rollback",
    "disk": "snapshot-rollback",
    "system": "replace-system-disk",
    "reinit": "replace-system-disk",
    "replace": "replace-system-disk",
}

# ---------------------------------------------------------------------------
# Console / documentation entry URLs
# ---------------------------------------------------------------------------
# All URLs below were verified from real support-ticket dialogues or from the
# official help-search results injected for this skill tier. Never fabricate
# additional URLs.

# ActionTrail console event query page (region-scoped; the console defaults
# to a fixed region, which is the #1 "no records" pitfall).
ACTIONTRAIL_EVENTS_URL = "https://actiontrail.console.aliyun.com/{region}/events"
# Same page pre-filtered by an event name.
ACTIONTRAIL_EVENT_FILTER_URL = (
    "https://actiontrail.console.aliyun.com/{region}/events?eventNames={event_name}"
)
# ECS console instance list (entry to the instance details page and its
# "Operation Records" tab).
ECS_CONSOLE_INSTANCE_LIST_URL = "https://ecs.console.aliyun.com/server/region"
# Security Center console (abnormal logon / brute-force alert corroboration).
SECURITY_CENTER_CONSOLE_URL = "https://yundun.console.aliyun.com/?p=sas"

# Official audit-events catalog for ECS (authoritative event-name source).
DOC_AUDIT_EVENTS_OF_ECS = (
    "https://help.aliyun.com/zh/actiontrail/product-overview/audit-events-of-ecs"
)
# ECS user guide: audit cloud operations with ActionTrail.
DOC_ECS_ACTIONTRAIL_GUIDE = (
    "https://help.aliyun.com/zh/ecs/user-guide/audit-cloud-operations-with-actiontrail.md"
)
# View operation records of an ECS instance (steps).
DOC_VIEW_OPERATION_RECORDS = "https://help.aliyun.com/document_detail/158343.html"
# Use ActionTrail to record and analyze cloud operations.
DOC_USE_ACTIONTRAIL = "https://help.aliyun.com/document_detail/2977247.html"
# ECS monitoring and logging overview (multi-channel log/login records).
DOC_MONITORING_LOGGING = (
    "https://help.aliyun.com/zh/ecs/user-guide/monitoring-and-logging.md"
)
# Reset the logon password of an instance (login-domain companion guidance).
DOC_RESET_LOGON_PASSWORD = (
    "https://help.aliyun.com/zh/ecs/user-guide/reset-the-logon-password-of-an-instance"
)
# Official aliyun CLI installation guide (used by the CLI availability check).
DOC_CLI_INSTALL = "https://help.aliyun.com/document_detail/121541.html"

# ---------------------------------------------------------------------------
# "No records found" checklist (ordered; verified from real tickets)
# ---------------------------------------------------------------------------

NO_RECORD_CHECKLIST = [
    ("Region mismatch",
     "The audit console opens in its default region; the operation records "
     "only appear when the console region matches the resource's real "
     "region. Re-check with the region verified by this script."),
    ("Wrong or guessed event name",
     "Search by resource name (instance / disk / EIP ID) instead of an "
     "event name first; when filtering by event name, use the verified name "
     "and remember singular/plural variants exist."),
    ("Filter conditions too narrow",
     "Clear write-type / event-type / user filters one by one; a narrow "
     "filter is a common reason for an empty result."),
    ("Outside the 90-day window",
     "Console queries cover the last 90 days by default. Older operations "
     "are only retrievable if a trail was created in advance to deliver "
     "audit logs to OSS or SLS."),
    ("Audit data delay or configuration gap",
     "Very recent events can be delayed; if every item above is excluded "
     "and the result is still empty, state honestly that the record layer "
     "cannot confirm the operation, and hand off to human support with the "
     "resource ID, exact time window, source IP and the event names "
     "already searched."),
]

# ---------------------------------------------------------------------------
# Three-source discrimination for "resource changed / stopped by itself"
# ---------------------------------------------------------------------------

THREE_SOURCE_MODEL = [
    ("Human operation",
     "A user or RAM identity performed an API/console action; it appears in "
     "the audit trail (search by resource name) and in the ECS instance "
     "Operation Records tab."),
    ("Planned system event",
     "Scheduled maintenance, expiry or release events are reported by the "
     "read-only full-status query this script runs; they do NOT appear as "
     "user operations in the audit trail."),
    ("Platform-side change",
     "Backend reallocation (for example an EIP recycled and re-assigned, a "
     "resource moved across accounts, or a regional infrastructure "
     "decommission) leaves no user-visible audit record. This skill has no "
     "backend or cross-account query capability: state the limit honestly "
     "and guide the customer to submit a ticket with resource ID, exact "
     "time and the observed change."),
]
