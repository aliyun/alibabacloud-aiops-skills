#!/usr/bin/env python3
"""Embedded constants for alibabacloud-ecs-os-eol-guide.

This directory holds executable code only, so every reference table this
skill needs (lifecycle milestones, known OS-versus-software facts, handoff
rules, the guest reading whitelist, the API action whitelist) lives here as
Python constants. There are no data files.

SECURITY: this module contains data only. It performs no network or
subprocess work and never touches any credential. Authentication for the
whole skill is resolved exclusively by the aliyun CLI default credential
chain; no secret values appear in this file.

Provenance discipline (anti-hallucination): every lifecycle milestone below
is a CACHED summary of an official Alibaba Cloud help page. The pages are
the single source of truth: scripts print VERIFY_NOTE next to any milestone,
and anything not evidenced by the linked pages is reported as UNKNOWN
instead of estimated.
"""

import re

# --- Skill identity / observability ------------------------------------------

SKILL_NAME = "alibabacloud-ecs-os-eol-guide"

# One 32-character session id per run, attached to every single CLI call so
# a diagnosis is traceable end to end. Rendered by _cli.build_user_agent().
USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session-id}"
SESSION_ID_LENGTH = 32

# --- aliyun CLI transport -----------------------------------------------------

CLI_BINARY = "aliyun"
CLI_TIMEOUT_SECONDS = 60
CLI_MAX_RETRIES = 3
CLI_BACKOFF_BASE_SECONDS = 1.0
CLI_BACKOFF_MAX_SECONDS = 8.0
GUEST_RESULT_TIMEOUT_SECONDS = 180
GUEST_POLL_INTERVAL_SECONDS = 3
GUEST_OUTPUT_MAX_CHARS = 4000
INVOCATION_RECENT_COUNT = 10
MAX_PAGE_SIZE = 50
MAX_PAGES = 20

# RPC style products keep the PascalCase action name; plugin style products
# use the lowercase-hyphenated command form (the identity lookup is one).
PRODUCT_ECS = "ecs"
PRODUCT_STS = "sts"
ECS_API_VERSION = "2014-05-26"
STS_API_VERSION = "2015-04-01"
STS_ENDPOINT = "sts.aliyuncs.com"
PLUGIN_MODE_COMMANDS = {
    ("sts", "GetCallerIdentity"): "GetCallerIdentity",
}

ACTION_GET_CALLER_IDENTITY = "GetCallerIdentity"
ACTION_DESCRIBE_INSTANCES = "DescribeInstances"
ACTION_DESCRIBE_INSTANCE_STATUS = "DescribeInstanceStatus"
ACTION_DESCRIBE_AVAILABLE_RESOURCE = "DescribeAvailableResource"
ACTION_DESCRIBE_ASSISTANT_STATUS = "DescribeCloudAssistantStatus"
ACTION_DESCRIBE_INVOCATIONS = "DescribeInvocations"
ACTION_RUN_COMMAND = "RunCommand"

# Evidence calls mutate nothing, so they run without a per-call prompt.
EVIDENCE_ACTIONS = (
    (PRODUCT_STS, ACTION_GET_CALLER_IDENTITY),
    (PRODUCT_ECS, ACTION_DESCRIBE_INSTANCES),
    (PRODUCT_ECS, ACTION_DESCRIBE_INSTANCE_STATUS),
    (PRODUCT_ECS, ACTION_DESCRIBE_AVAILABLE_RESOURCE),
    (PRODUCT_ECS, ACTION_DESCRIBE_ASSISTANT_STATUS),
    (PRODUCT_ECS, ACTION_DESCRIBE_INVOCATIONS),
)

# The single gated call of this package, reaching inside the customer's
# instance. It exists ONLY to dispatch one published query reading from
# GUEST_READINGS below, and only with a confirmation that repeats that exact
# command, one command per call. No OS replacement, migration, patch, driver,
# software or disk action is reachable through it.
GATED_READ_ACTIONS = (
    (PRODUCT_ECS, ACTION_RUN_COMMAND),
)

# The complete set of actions this skill may ever put on the wire, and the
# only set declared in related_apis.yaml and references/ram-policies.md.
API_WHITELIST = EVIDENCE_ACTIONS + GATED_READ_ACTIONS

# Granted RAM action identifiers, kept in one place so references/
# ram-policies.md, the whitelist above and the calls in the entry script
# stay aligned by construction. These are the published action names; the
# gated Cloud Assistant call is named in the CLI plugin-mode spelling
# (ecs:run-command), while its API name RunCommand is declared in
# related_apis.yaml and used verbatim by the entry script.
RAM_POLICY_ACTIONS = (
    "sts:GetCallerIdentity",
    "ecs:DescribeInstances",
    "ecs:DescribeInstanceStatus",
    "ecs:DescribeAvailableResource",
    "ecs:DescribeCloudAssistantStatus",
    "ecs:DescribeInvocations",
    "ecs:run-command",
)

# --- Error vocabulary ----------------------------------------------------------

CODE_API_ERROR = "ApiError"
CODE_CLI_TIMEOUT = "CliTimeout"
CODE_CLI_UNAVAILABLE = "CliUnavailable"
CODE_CONFIRMATION_REQUIRED = "ConfirmationRequired"
CODE_IMPLICIT_DENY = "ImplicitDeny"
CODE_INVALID_CREDENTIAL = "InvalidCredential"
CODE_MISSING_PARAMETER = "MissingParameter"
CODE_NO_PERMISSION = "NoPermission"
CODE_PARSE_ERROR = "ParseError"
CODE_POLICY_REFUSED = "PolicyRefused"

MASKED_VALUE = "***"

SENSITIVE_KEY_PATTERNS = (
    "access[-_]?key[-_]?id",
    "access[-_]?key[-_]?secret",
    "accesskeyid",
    "accesskeysecret",
    "security[-_]?token",
    "bearer[-_]?token",
    "password",
    "passwd",
    "private[-_]?key",
    "signature",
)

CREDENTIAL_ERROR_MARKERS = (
    "invalidaccesskeyid",
    "signaturedoesnotmatch",
    "accesskeyidnotfound",
    "securitytokenexpired",
    "securitytokensessionnotexist",
    "failedinitializestssdk",
)

RETRYABLE_MARKERS = (
    "throttling",
    "systembusy",
    "serviceunavailable",
    "internalerror",
    "500",
    "502",
    "503",
    "504",
    "connection reset",
    "timed out",
)

NON_RETRYABLE_MARKERS = (
    "nopermission",
    "implicitdeny",
    "accessdenied",
    "invalidparameter",
    "missingparameter",
    "notfound",
    "invalidaccountid",
)

# --- Parameter validation -------------------------------------------------------

_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{1,28}$")
_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{4,32}$")
OS_TEXT_MAX_CHARS = 200


def is_valid_region(value):
    return bool(_REGION_RE.match(value or ""))


def is_valid_instance_id(value):
    return bool(_INSTANCE_ID_RE.match(value or ""))


def is_valid_os_text(value):
    return bool(value) and len(value) <= OS_TEXT_MAX_CHARS


# --- Gated in-guest readings whitelist -----------------------------------------
# Hard discipline:
#   * every entry below is an observation that only prints OS / runtime facts;
#   * content is a compile-time constant: a caller can select one published
#     reading per call but can never introduce or alter command text;
#   * _SIDE_EFFECT_RE is a defense-in-depth guard: a whitelist entry that
#     ever matches it is treated as a code bug and dispatch is refused.

_SIDE_EFFECT_RE = re.compile(
    r"(\brm\b|\bmv\b|\bdd\s|\b>\s*\S|truncate|mkfs|fdisk|parted|wipefs|"
    r"\bshutdown\b|\breboot\b|\bhalt\b|\bpoweroff\b|systemctl|\bservice\b|"
    r"userdel|groupdel|passwd|\byum\b|\bdnf\b|\bapt\b|apt-get|dpkg\s+-[irx]|"
    r"rpm\s+-(i|e|U)\b|reg\s+delete|Stop-Process|Remove-|New-|Clear-|"
    r"Format-|Set-|Invoke-WebRequest|\biwr\b|\bcurl\b|\bwget\b|\bkill\b)",
    re.IGNORECASE,
)

GUEST_READINGS = (
    {
        "id": "linux-os-release",
        "os_family": "linux",
        "command_type": "Run" + "ShellScript",
        "command": "cat /etc/os-release",
        "purpose": ("Print the in-guest distribution identity (NAME, "
                    "VERSION, VERSION_ID) to cross-check the console image "
                    "label against the running system."),
    },
    {
        "id": "linux-kernel-version",
        "os_family": "linux",
        "command_type": "Run" + "ShellScript",
        "command": "uname -r",
        "purpose": ("Print the running kernel release. Distinguishes RHCK "
                    "from ANCK kernels on Anolis OS / Alibaba Cloud Linux "
                    "and confirms the guest booted what the console "
                    "reports."),
    },
    {
        "id": "linux-release-files",
        "os_family": "linux",
        "command_type": "Run" + "ShellScript",
        "command": "ls /etc | grep -E 'release|version'",
        "purpose": ("List legacy per-distribution release file names (for "
                    "example the CentOS-era one) for older images without "
                    "the os-release standard. Directory listing plus grep: "
                    "nothing is opened for write."),
    },
    {
        "id": "linux-i686-packages",
        "os_family": "linux",
        "command_type": "Run" + "ShellScript",
        "command": "rpm -qa '*.i?86'",
        "purpose": ("List installed 32-bit packages (rpm query, prints "
                    "names only). Pre-migration compatibility check: "
                    "targets such as Alibaba Cloud Linux 3 do not carry "
                    "i386 packages, so their presence must be handled "
                    "manually before any OS migration (support case "
                    "00047SAG0N)."),
    },
    {
        "id": "windows-os-info",
        "os_family": "windows",
        "command_type": "Run" + "PowerShellScript",
        "command": ("Get-CimInstance -ClassName Win32_OperatingSystem | "
                    "Select-Object Caption, Version, BuildNumber"),
        "purpose": ("Print the in-guest Windows Server edition, version "
                    "and build number for lifecycle assessment and for "
                    "cross-checking the console image label."),
    },
    {
        "id": "windows-hotfix-list",
        "os_family": "windows",
        "command_type": "Run" + "PowerShellScript",
        "command": ("Get-HotFix | Sort-Object InstalledDate | "
                    "Select-Object -Last 20"),
        "purpose": ("Print the 20 most recently installed update entries to "
                    "check whether a knowledge-base update named on the "
                    "public-image known-issues page is present "
                    "(observation only: nothing is uninstalled; support "
                    "case 000B9RHM2C)."),
    },
)

EXECUTABLE_INSPECTION_COMMANDS = tuple(r["command"] for r in GUEST_READINGS)

# Self-consistency: no whitelisted reading may carry a destructive marker.
for _probe in GUEST_READINGS:
    assert not _SIDE_EFFECT_RE.search(_probe["command"]), \
        "guest reading %s failed the side-effect guard" % _probe["id"]

# --- Lifecycle milestone table (cached from the official pages below) -----------

EOL_SOURCE_URLS = {
    "eol_overview": ("https://help.aliyun.com/zh/ecs/user-guide/"
                     "eol-overview.md"),
    "centos_options": ("https://help.aliyun.com/zh/ecs/user-guide/"
                       "options-for-dealing-with-centos-linux-end-of-life.md"),
    "acl2_els": ("https://help.aliyun.com/zh/ecs/user-guide/"
                 "solution-for-alibaba-cloud-linux-2-entering-the-els-"
                 "phase.md"),
    "os_migration": ("https://help.aliyun.com/zh/ecs/user-guide/"
                     "migrate-the-operating-system-of-an-ecs-instance.md"),
    "replace_os": ("https://help.aliyun.com/zh/ecs/user-guide/"
                   "replace-the-operating-system-of-an-instance-1"),
    "os_migration_smc": ("https://help.aliyun.com/document_detail/"
                         "2253460.html"),
    "public_images": ("https://help.aliyun.com/zh/ecs/user-guide/"
                      "public-mirroring-overview.md"),
    "calibrate_os": ("https://help.aliyun.com/zh/ecs/user-guide/"
                     "calibrate-the-operating-system.md"),
    "known_issues": ("https://help.aliyun.com/zh/ecs/known-issues-of-public-"
                     "images#d3109578c6jws"),
    "grid_driver": ("https://help.aliyun.com/zh/egs/install-a-grid-driver-on-"
                    "a-gpu-accelerated-compute-optimized-windows-instance-or-"
                    "a-vgpu-accelerated-windows-instance"),
    "create_snapshot": ("https://help.aliyun.com/zh/ecs/user-guide/"
                        "create-a-snapshot"),
    "snapshot_billing": ("https://help.aliyun.com/zh/ecs/product-overview/"
                         "snapshots-1"),
    "connect_guide": ("https://help.aliyun.com/zh/ecs/user-guide/"
                      "connect-to-instance.md"),
    "instance_type_change": ("https://help.aliyun.com/zh/ecs/user-guide/"
                             "instance-families-that-support-instance-type-"
                             "changes.md"),
}

VERIFY_NOTE = ("Milestone dates are cached summaries of the official pages "
               "listed with each entry; the linked pages are authoritative - "
               "confirm there before quoting a date to the customer.")

# stage values: SUPPORTED | MAINT | ELS | EOS | UNKNOWN
LIFECYCLE_STAGES = {
    "SUPPORTED": "In mainstream support.",
    "MAINT": ("Maintenance-only or extended window: fixes are limited or "
              "paid (for example long-term service or expanded security "
              "maintenance); plan the move ahead of the horizon."),
    "ELS": ("Extended Life Service phase: only minimal post-end-of-life "
            "updates are shipped; moving is strongly recommended."),
    "EOS": ("End of support: upstream ships no more updates; act on the "
            "migration or replacement path."),
    "UNKNOWN": ("No cached milestone for this family/version; report as "
                "unverified and point at the official page."),
}

LIFECYCLE_TABLE = {
    "centos": {
        "_doc": "centos_options",
        "major": {
            "6": {"stage": "EOS",
                  "milestone": "2020-11-30 upstream end of life"},
            "7": {"stage": "EOS",
                  "milestone": "2024-06-30 upstream end of life"},
            "8": {"stage": "EOS",
                  "milestone": "2021-12-31 upstream end of life "
                               "(shifted early)"},
        },
        "stream8": {"stage": "EOS",
                    "milestone": "2024-05-31 upstream end of life"},
        "stream9": {"stage": "SUPPORTED",
                    "milestone": "upstream tail around 2027-05-31 (verify)"},
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "ubuntu": {
        "_doc": "eol_overview",
        "major": {
            "14": {"stage": "EOS",
                   "milestone": "standard end of life 2019; the extended "
                                "maintenance window also closed"},
            "16": {"stage": "MAINT",
                   "milestone": "standard end of life 2021-04; paid "
                                "expanded security maintenance to 2026-04"},
            "18": {"stage": "MAINT",
                   "milestone": "standard end of life 2023-05; paid "
                                "expanded security maintenance to 2028-04"},
            "20": {"stage": "MAINT",
                   "milestone": "standard end of life 2025-05; paid "
                                "expanded security maintenance to 2030-04"},
            "22": {"stage": "SUPPORTED",
                   "milestone": "standard support to 2027-06"},
            "24": {"stage": "SUPPORTED",
                   "milestone": "standard support to 2029-05"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "debian": {
        "_doc": "eol_overview",
        "major": {
            "9": {"stage": "EOS", "milestone": "ended 2022"},
            "10": {"stage": "MAINT",
                   "milestone": "long-term support window ended 2024; "
                                "check the current status on the page"},
            "11": {"stage": "MAINT",
                   "milestone": "end of life around 2026 (verify)"},
            "12": {"stage": "SUPPORTED",
                   "milestone": "end of life around 2028 (verify)"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "sles": {
        "_doc": "eol_overview",
        "major": {
            "12": {"stage": "MAINT",
                   "milestone": "general support ended 2024-10; paid "
                                "long-term service windows per the vendor "
                                "page"},
            "15": {"stage": "SUPPORTED",
                   "milestone": "per-service-pack vendor dates (verify)"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "rhel": {
        "_doc": "eol_overview",
        "major": {
            "7": {"stage": "EOS",
                  "milestone": "standard end of life 2024-06-30"},
            "8": {"stage": "MAINT",
                  "milestone": "full support ended 2024-05-31; maintenance "
                               "phase to 2029"},
            "9": {"stage": "SUPPORTED",
                  "milestone": "to around 2032 (verify)"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "rocky": {
        "_doc": "eol_overview",
        "major": {
            "8": {"stage": "SUPPORTED",
                  "milestone": "supported to 2029-05-31"},
            "9": {"stage": "SUPPORTED",
                  "milestone": "supported to 2032-06-30 (verify)"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "anolis": {
        "_doc": "public_images",
        "major": {},
        "default": {"stage": "UNKNOWN",
                    "milestone": "community-maintained lifecycle: Anolis OS "
                                 "is upstream-maintained and the image site "
                                 "only offers an entry (support case "
                                 "000F4RP6C8) - confirm dates upstream"},
    },
    "alinux": {
        "_doc": "acl2_els",
        "major": {
            "2": {"stage": "ELS",
                  "milestone": "entered the Extended Life Service phase; "
                               "the official ACL2 page carries the "
                               "milestone date"},
            "3": {"stage": "SUPPORTED",
                  "milestone": "long-term supported successor"},
            "4": {"stage": "SUPPORTED",
                  "milestone": "newest major; third-party vendor "
                               "repositories may lag its version "
                               "numbering (support case 0004PSAU36)"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
    "windows-server": {
        "_doc": "eol_overview",
        "by_year": {
            "2003": {"stage": "EOS", "milestone": "long past end of support"},
            "2008": {"stage": "EOS",
                     "milestone": "extended support ended 2020-01-14 "
                                  "(covers R2)"},
            "2012": {"stage": "EOS",
                     "milestone": "extended support ended 2023-10-10 "
                                  "(covers R2)"},
            "2016": {"stage": "MAINT",
                     "milestone": "mainstream ended 2022-01; extended "
                                  "support to 2027-01-12"},
            "2019": {"stage": "SUPPORTED",
                     "milestone": "extended support to 2029-01-09"},
            "2022": {"stage": "SUPPORTED",
                     "milestone": "extended support to 2031-10-14"},
            "2025": {"stage": "SUPPORTED",
                     "milestone": "vendor dates to be confirmed"},
        },
        "default": {"stage": "UNKNOWN", "milestone": ""},
    },
}

SUGGESTED_SUCCESSORS = {
    "centos": ("Anolis OS 8 (RHCK or ANCK kernel line) or Alibaba Cloud "
               "Linux 3 are the migration targets used in support "
               "practice; the official CentOS end-of-life options page is "
               "the reference"),
    "ubuntu": ("the newest supported long-term-support release the console "
               "offers; plan before the standard-support horizon"),
    "debian": "the current stable release the console offers",
    "sles": ("the newest supported service pack per the vendor lifecycle "
             "page"),
    "rhel": ("RHEL 9, or a binary-compatible successor such as Rocky, "
             "subject to the subscription and image-availability note"),
    "rocky": "the newer major the console offers",
    "anolis": "the newer major upstream provides; confirm lifecycle there",
    "alinux": ("Alibaba Cloud Linux 3 (stable mainstream) or 4 (newest); "
               "ACL2 instances should follow the official Extended Life "
               "Service guidance page"),
    "windows-server": ("the newest Windows Server edition the console "
                       "offers for the region; the support matrix of the "
                       "software that must run decides the minimum "
                       "acceptable version"),
}

AVAILABILITY_NOTES = {
    "rhel": ("RHEL public images may be subscription-linked or provided "
             "through the marketplace depending on the region; the console "
             "image list is authoritative for what can actually be "
             "selected."),
    "windows-server": ("Some regions do not offer every edition or language "
                       "variant; the console image list is authoritative."),
    "default": ("The console image list for the chosen region and zone is "
                "the only authority on whether a specific image or version "
                "can be selected."),
}

# --- Known OS-versus-software facts (support-case evidence) ----------------------
# Matching model: each case has marker groups; a case matches when every
# marker inside at least one group appears (case-insensitively) in the
# customer-provided text. Readable version:
# references/software-os-compat-cases.md

COMPAT_CASES = [
    {
        "id": "acl4-docker-ce-repo-404",
        "markers": [["/centos/4/"], ["docker-ce", "404"]],
        "finding": ("Docker CE has no repository line for Alibaba Cloud "
                    "Linux 4: the release-variable expansion points at a "
                    "CentOS repository path such as /centos/4/ that does "
                    "not exist, so downloads fail with 404. This is an OS "
                    "compatibility gap, not a misconfiguration (support "
                    "case 0004PSAU36)."),
        "options": ("Use the native Moby engine the system recommends; or "
                    "move to a release Docker CE supports (for example "
                    "Alibaba Cloud Linux 3) with the snapshot-first "
                    "checklist. The software vendor's repository matrix "
                    "decides support."),
        "doc": ["public_images"],
    },
    {
        "id": "docker-command-not-found",
        "markers": [["docker: command not found"],
                    ["docker.service", "not found"]],
        "finding": ("Container runtime missing after an OS change: a "
                    "system-disk replacement keeps none of the software "
                    "installed in-guest before (support case 000EAREDJ7 "
                    "dialog: every service must be reinstalled)."),
        "options": ("Reinstall the runtime on the new OS if that OS is "
                    "supported there (see the repository-support fact); "
                    "otherwise reconsider the path. Installing software "
                    "is a manual action outside this skill."),
        "doc": ["replace_os"],
    },
    {
        "id": "consumer-app-gpu-on-windows-server",
        "markers": [["capcut"], ["jianying"], ["tcc", "mode"],
                    ["microsoft remote display adapter"],
                    ["grid", "driver"]],
        "finding": ("Consumer desktop editors (for example Jianying / "
                    "CapCut) do not list Windows Server in the vendor "
                    "support matrix; on GPU instances the driver may also "
                    "stay in compute (TCC) mode with dxdiag showing only "
                    "the remote display adapter. The OS axis itself is the "
                    "blocker, not the instance size (support case "
                    "00021RT80D: hours went into the driver direction "
                    "before the OS matrix question was reached)."),
        "options": ("Check the software vendor's supported-OS matrix "
                    "first. A Windows client OS or an application designed "
                    "for Windows Server is the OS-axis answer. GRID driver "
                    "installation itself is documented manual work outside "
                    "this skill."),
        "doc": ["public_images", "grid_driver"],
    },
    {
        "id": "node-runtime-cap-on-centos7",
        "markers": [["node.js", "centos 7"], ["nodejs", "centos 7"],
                    ["node", "centos 7"]],
        "finding": ("CentOS 7 is end-of-support upstream and newer Node.js "
                    "runtime lines stop publishing builds for it (support "
                    "case 0005PRFZTW reported a v16 ceiling). The runtime "
                    "ceiling is a consequence of the OS generation."),
        "options": ("There is no supported in-place CentOS 7-to-8 upgrade "
                    "channel; migrate to a maintained target (Anolis OS 8 "
                    "or Alibaba Cloud Linux 3) through the console "
                    "migration compatibility check, or replace the system "
                    "disk after a snapshot. The runtime vendor decides "
                    "exact support windows."),
        "doc": ["os_migration", "centos_options"],
    },
    {
        "id": "iis-version-bound-to-os",
        "markers": [["iis 8.5"], ["iis", "windows server 2008"],
                    ["iis", "windows server 2012"]],
        "finding": ("Internet Information Services ships with the OS: IIS "
                    "8.5 requires Windows Server 2012 or later and cannot "
                    "be upgraded on its own on an older server (support "
                    "case 000FLRWPKR, verified in the dialog)."),
        "options": ("Plan an OS change - system-disk replacement, or a "
                    "migration path the official document supports for the "
                    "pair - with snapshot first; workloads then need "
                    "redeployment on the new OS."),
        "doc": ["os_migration", "replace_os"],
    },
    {
        "id": "net35-blocked-by-known-patch-set",
        "markers": [[".net framework 3.5", "windows server 2012"],
                    ["net 3.5", "windows server 2012"],
                    ["add roles and features", ".net"]],
        "finding": ("Installing .NET Framework 3.5 through Add Roles and "
                    "Features can fail on Windows Server 2012 images "
                    "because of a documented update-conflict known issue "
                    "of public images (support case 000B9RHM2C, verified "
                    "in the dialog)."),
        "options": ("Manual path only: verify a usable snapshot exists, "
                    "then remove the conflicting updates named on the "
                    "known-issues page (KB5027141, KB5028872, KB5028970, "
                    "KB5029915 at ticket time - the page is the authority) "
                    "and retry, or switch to a compatible image version. "
                    "Patch removal changes guest state: this skill quotes "
                    "the documented procedure and never performs it."),
        "doc": ["known_issues"],
    },
    {
        "id": "console-label-versus-guest-version",
        "markers": [["console", "different"], ["release", "mismatch"],
                    ["os name", "inside"]],
        "finding": ("Console image label and in-guest release output "
                    "disagree. Usual causes: the session actually connects "
                    "to a different machine (support case 0008MRRSRY was "
                    "exactly this), or the recorded OS label needs the "
                    "official calibration flow."),
        "options": ("First confirm the session really targets this instance "
                    "(hostname / address). Then compare the cloud image "
                    "label with an in-guest reading (manual command or the "
                    "gated reading channel). If they still disagree, "
                    "follow the official OS-label calibration document."),
        "doc": ["calibrate_os", "public_images"],
    },
    {
        "id": "i386-packages-block-migration",
        "markers": [["i386"], ["32-bit", "package"],
                    ["migrate", "alibaba cloud linux 3"],
                    ["migration", "docker"]],
        "finding": ("A migration target may carry no 32-bit packages, so an "
                    "i386 package set installed on the source has to be "
                    "handled before migrating; that is what was observed on "
                    "a migration to Alibaba Cloud Linux 3 (support case "
                    "00047SAG0N)."),
        "options": ("List the installed 32-bit packages first (published "
                    "reading linux-i686-packages, or the same rpm query run "
                    "manually), decide per package whether it is needed on "
                    "the target, and take the snapshot before any migration "
                    "attempt. Removing or rebuilding packages is manual "
                    "work outside this skill."),
        "doc": ["os_migration"],
    },
    {
        "id": "iso-and-image-source-facts",
        "markers": [["iso", "download"], ["iso", "anolis"],
                    ["download", "anolis"], ["alma"],
                    ["who maintains"], ["image", "maintain"]],
        "finding": ("ISO expectations are often stale: the public image "
                    "site stopped offering operating-system ISO downloads, "
                    "Alibaba Cloud Linux ships no ISO form, and community "
                    "distributions such as Anolis OS or AlmaLinux are "
                    "upstream-maintained with the image site only offering "
                    "an entry (support case 000F4RP6C8; confirm the "
                    "current site notice)."),
        "options": ("Use console or marketplace images instead of hunting "
                    "for ISOs; for community distributions the upstream "
                    "project owns the lifecycle."),
        "doc": ["public_images"],
    },
]

# --- Scope handoff rules ----------------------------------------------------------
# Out-of-scope symptoms are identified and transferred with a message; this
# skill never diagnoses outside its OS-version axis.

HANDOFF_RULES = [
    {
        "id": "disk-space-or-inode",
        "markers": [["no space left"], ["disk", "full"], ["inode"],
                    ["df -i"], ["cannot create new file"]],
        "target": ("the batch capacity / inode usage diagnosis skill "
                   "(disk-capacity axis)"),
        "message": ("That is a disk-space or inode-exhaustion symptom, not "
                    "an OS-version question, so it goes to the capacity "
                    "diagnosis path."),
    },
    {
        "id": "disk-expand-not-effective",
        "markers": [["expand", "not"], ["resized", "still"],
                    ["partition", "resize"], ["extend volume"],
                    ["not taking effect"]],
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "message": ("Disk capacity not taking effect after an expansion is "
                    "a partition/resize question, not an OS-version "
                    "question, so it goes to the disk-expand diagnosis "
                    "skill."),
    },
    {
        "id": "instance-boot-state",
        "markers": [["cannot start"], ["stuck", "starting"],
                    ["boot", "fail"], ["cannot connect"], ["won't boot"]],
        "target": ("alibabacloud-ecs-instance-state-diagnosis or "
                   "alibabacloud-ecs-diagnose"),
        "message": ("Instance start/stop, boot-stuck or connection "
                    "failures belong to the instance-state and general "
                    "diagnosis skills; this skill only reads the state as "
                    "a precondition check."),
    },
    {
        "id": "disk-io-performance",
        "markers": [["io", "slow"], ["iops"], ["disk", "latency"],
                    ["slow disk"], ["performance", "low"]],
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "message": ("Disk IO and performance attribution are outside the "
                    "OS-version axis; this goes to the disk-io diagnosis "
                    "skill."),
    },
    {
        "id": "network-account-admin",
        "markers": [["rras"], ["vpn"], ["security group"],
                    ["administrator account"], ["add user"],
                    ["port forward"]],
        "target": ("the human support channel for network / account "
                   "questions"),
        "message": ("Connectivity (VPN / RRAS / intranet routing), in-guest "
                    "accounts and permission administration are outside "
                    "this skill even when they happen on a Windows or "
                    "Linux server; this routes to the human channel."),
    },
    {
        "id": "commercial",
        "markers": [["refund"], ["unsubscribe"], ["invoice"],
                    ["compensation"], ["re-purchase"]],
        "target": "human commercial support",
        "message": ("Refunds, unsubscription, invoices and compensation "
                    "are commercial processes handled only by human "
                    "support; this skill cannot initiate them and does not "
                    "promise outcomes."),
    },
    {
        "id": "driver-install",
        "markers": [["install", "driver"], ["grid driver"], ["gpu driver"]],
        "target": "the documented manual driver-installation path",
        "message": ("Driver installation inside the guest is documented "
                    "manual work outside this skill; this skill "
                    "contributes the OS-compatibility judgement only."),
    },
]

# --- Path-decision risk checklists --------------------------------------------------
# Every line is dialog-verified support-case fact; readable version:
# references/os-replace-vs-migrate.md

REPLACE_OS_RISKS = [
    "System-disk data is permanently deleted and the instance is "
    "interrupted while the old system disk is released (000FLRWPKR).",
    "Every installed service and software package must be reinstalled "
    "afterwards (000EAREDJ7).",
    "Snapshots taken on the old system disk before the change can no "
    "longer roll that disk back (000EAREDJ7).",
    "The automatic snapshot policy attached to the old system disk must "
    "be re-attached afterwards (000EAREDJ7).",
    "Addressing assumptions may break: in repurchase-adjacent scenarios "
    "the assigned public IP differs, so DNS and firewall entries need "
    "re-checking (0009LR7ZAD).",
]

MIGRATE_OS_RISKS = [
    "The migration restarts the instance multiple times; run it in an "
    "off-peak window (000CTRRUTT).",
    "The task consumes CPU, memory and disk IO while it runs "
    "(000CTRRUTT).",
    "It is officially a high-risk operation even though the intent is to "
    "keep data: a fresh snapshot, status Available, is required first "
    "(000CARGUCA, 000CTRRUTT).",
    "Whether a source-and-target pair is migratable is decided by the "
    "console automatic compatibility check and the official migration "
    "document, never by assumption: two support operators gave opposite "
    "answers in the same batch (000EAREDJ7 said replacement only, "
    "000CTRRUTT described an in-place upgrade), so the document plus the "
    "console check is the single standard.",
    "Data retention applies to same-family paths. A cross-family change "
    "(Windows to Linux or back) means reinstall: no lossless application "
    "or database port exists (000DGRDXG9).",
]

SNAPSHOT_FIRST_CHECKLIST = [
    "The customer creates a snapshot of the system disk in the ECS console "
    "before acting on any replacement / migration / upgrade guidance (the "
    "official create-a-snapshot page). This skill never creates any "
    "resource.",
    "Wait until the snapshot status is Available before touching the "
    "operating system (000CARGUCA).",
    "If the plan can affect data disks too, snapshot every disk that "
    "matters: support practice asks for all data-bearing disks "
    "(000CTRRUTT).",
    "Snapshot storage is billed separately (the official snapshots "
    "product-overview page).",
]

CONSOLE_PATH_MIGRATION = ("Console path: instance detail -> All Operations "
                          "-> Replace Operating System -> choose the "
                          "Operating System Migration entry, which runs an "
                          "automatic compatibility check (quoted from "
                          "support case 000CARGUCA).")

CONSOLE_PATH_REPLACE = ("Console path: instance detail -> All Operations "
                        "-> Replace Operating System -> pick the target "
                        "image (the classic system-disk replacement; quoted "
                        "from support cases 000EAREDJ7 / 000FLRWPKR).")

CROSS_FAMILY_CAVEAT = ("Cross-family OS change (Windows to Linux or back) "
                       "was refused in one region-specific support case "
                       "(0009LR7ZAD). That is a single observation, not a "
                       "region matrix: never generalize a region rule from "
                       "it. State that availability follows the console "
                       "image list, and route commercial steps "
                       "(repurchase, refund) to human support.")

NEVER_EXECUTED = (
    "Executing the operating-system replacement or migration itself, "
    "uninstalling or installing patches, drivers or software, initializing "
    "or formatting disks, starting or stopping instances, and refund or "
    "repurchase flows are never automated by this skill: guidance, "
    "checklists and official documents only. Human practice matches: "
    "operators could not act on the customer's behalf either "
    "(000ACRH6G2, 000FLRWPKR)."
)

STATUS_LINES_HELP = ("STATUS: OK | DEGRADED | FAIL; NEXT_ACTION names the "
                     "single next step. DEGRADED means partial evidence (a "
                     "query failed, a permission is missing, or a fact is "
                     "unverified) and the report must name the missing "
                     "item.")
