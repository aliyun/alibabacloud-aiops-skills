#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for Windows activation & component
install diagnosis (alibabacloud-ecs-windows-activation-component)
========================================================================
SECURITY: this module holds data only -- it performs no I/O, no network
calls and never touches credentials. Authentication is resolved
exclusively by the aliyun CLI default credential chain elsewhere.

Per platform rule 1.1.2, scripts/ may contain executable code only, so
every table below (query whitelist, official document URLs, symptom
classification rules, customer-run check lists, guided manual-step
templates, handoff routes) is embedded here as Python constants. There are
no data files.

Permission posture: this skill is READ-ONLY against the cloud control
plane. The whitelist below contains non-mutating query actions only; there
is no dispatch channel, no write channel and no confirmation gate, because
nothing in this skill can change a cloud resource. Remediation is emitted
as guided MANUAL steps for a human operator plus console entry points.

Knowledge provenance discipline (anti-hallucination, KB 04):
  * every root-cause branch and fixed statement below is distilled from
    reviewed support-ticket dialogues of this tier, or from the official
    help.aliyun.com URLs listed in DOCS;
  * statements that could NOT be confirmed against a pulled dialogue or
    an official document carry an explicit "confidence: low / pending
    human verification" tag in their text and must be relayed verbatim;
  * error codes other than the customer-visible strings listed here
    (e.g. 0x808, 0xC004F-series) are deliberately NOT asserted: the tier
    evidence marks them "pending human verification" -- the scripts echo
    any 0x-code the customer pasted back without interpreting it.
"""

# ---------------------------------------------------------------------------
# Skill identity / observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-windows-activation-component"

# Session-id: one 32-char lowercase hex string per script run, attached to
# every OpenAPI call as the User-Agent (see _cli.session_id / user_agent).
SESSION_ID_HEX_LEN = 32

# ---------------------------------------------------------------------------
# OpenAPI surface (verified for this tier; RPC product ecs keeps PascalCase
# actions, sts runs through the CLI plugin command
# `aliyun sts get-caller-identity`)
# ---------------------------------------------------------------------------

API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# Central, region-less STS endpoint.
STS_ENDPOINT = "sts.aliyuncs.com"

# ---------------------------------------------------------------------------
# OpenAPI action whitelist -- NON-MUTATING QUERIES ONLY.
#
# This is the complete call surface of the skill. _cli.ensure_whitelisted()
# refuses every (product, action) pair that is not listed here, before the
# CLI is ever reached, so there is no code path -- and no parameter -- that
# could mutate a cloud resource.
#
# Deliberately absent, and never to be added without a re-verified API
# contract for this tier: every Cloud Assistant dispatch action, every
# snapshot / disk / image action, every reboot and start-stop action, and
# every refund or billing action. Guest-side evidence is collected by the
# customer running the display-only checks in CUSTOMER_RUN_NOTE and pasting
# the raw output back (--checks-pasted).
# ---------------------------------------------------------------------------

AUTO_QUERY_ACTIONS = frozenset({
    "ecs:DescribeInstances",
    "ecs:DescribeInstanceStatus",
    "sts:GetCallerIdentity",
})

ACTION_WHITELIST = frozenset(AUTO_QUERY_ACTIONS)

# Per-call subprocess timeout in seconds (rule 7.6.1).
DEFAULT_TIMEOUT = 60

# Guardrails.
MAX_SYMPTOM_LEN = 500
MAX_PASTE_BYTES = 200 * 1024
MAX_PASTE_ECHO_LINES = 40

# ---------------------------------------------------------------------------
# Windows guest facts. The KMS host below appears verbatim in a reviewed
# support-ticket dialogue and in the official KMS activation document
# listed as DOCS["kms-activate"].
# ---------------------------------------------------------------------------

KMS_HOST = "kms.cloud.aliyuncs.com"
KMS_PORT = 1688

# ---------------------------------------------------------------------------
# Official documentation URLs (real links that appeared in the tier
# evidence / help-search hits; NEVER cite a URL not present in this table)
# ---------------------------------------------------------------------------

DOCS = {
    "kms-activate": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "how-to-use-the-kms-domain-name-to-activate-a-windows-instance-in-a-vpc"
    ),
    "rdp-license-60min": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "what-about-the-error-there-is-a-problem-with-your-remote-desktop-"
        "license-and-your-session-will-be-disconnected-after-60-minutes-"
        "when-connecting-to-a-windows-instance-via-remote-desktop.md"
    ),
    "rdp-license-server-error": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "the-error-message-no-remote-desktop-authorization-server-can-"
        "provide-a-license-is-prompted-for-remote-login-to-a-windows-instance"
    ),
    "ecs-software-licenses": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "purchase-software-licenses-for-ecs-instances.md"
    ),
    "instance-init-cloudinit": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "manage-the-instance-initialization-configuration.md"
    ),
    "instance-identity": (
        "https://help.aliyun.com/zh/ecs/user-guide/use-instance-identities.md"
    ),
    "iis-quickstart": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "quickly-purchase-a-windows-instance-and-build-an-iis-service.md"
    ),
    "logon-credentials": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "instance-logon-credential-management.md"
    ),
    "custom-init": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "customize-the-initialization-configuration-for-an-instance.md"
    ),
    "snapshot-guide": (
        "https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot"
    ),
    "icp-server-check": (
        "https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/"
        "icp-filing-server-access-information-check"
    ),
    "compliance-forms": (
        "https://page.aliyun.com/form/act294450682/index.htm"
    ),
    "idc-self-service": (
        "https://smartservice.console.aliyun.com/service/"
        "self-service-center/search?questionId=27082&trackFrom=searchResult"
    ),
    "self-service-refund": (
        "https://usercenter2.aliyun.com/refund/refund"
    ),
    "pending-doc-note": (
        "OFFICIAL DOC PENDING HUMAN SUPPLEMENT: this evidence batch found "
        "no dedicated official article for this sub-symptom; do not invent "
        "a URL -- relay the guidance marked here and state that official-"
        "doc confirmation is pending."
    ),
}

# ---------------------------------------------------------------------------
# Symptom classification (customer-visible symptom axis ONLY). The
# classifier routes evidence-gathering; it does NOT declare the final root
# cause -- guest readings must be pasted back first. Phrase lists use narrow
# combinations on purpose: bare words like "activate"/"install"/"license"
# mis-hit badly in this tier (service "activation", license "filing",
# IDC-address and refund traffic), and the customer's own wording is
# matched first in English (the agent translates CJK input before calling
# the script).
#
# Classifier priority (fixed):
#   1. rds-license          (explicit licensing error strings win)
#   2. activation family    (if activation core words present)
#   3. install family       (install core words; mismatch/lock/block sub-route)
#   4. hard handoffs        (gpu / linux / disk / instance-state / os-replace)
#   5. soft handoffs        (rdp path / pure time sync)
#   6. unknown
# ---------------------------------------------------------------------------

# Decisive licensing-error wording (checked before every other family;
# the first phrase is the customer-visible error string anchored in a
# reviewed support ticket and in the official article DOCS[
# "rdp-license-server-error"]).
RDS_LICENSE_PHRASES = (
    "no remote desktop authorization server",
    "remote desktop authorization server",
    "license servers available",
    "remote desktop license",
    "rds cal",
    "cal license",
    "licensing grace",
    "120 day",
    "120-day",
    "multi-user remote",
    "multiple users remote",
    "remote session was disconnected",
    "remote desktop services trial",
    "licensing mode",
    "license server",
    "problem with your remote desktop license",
)

# Commercial-intent wording: any branch that sees it appends the
# billing-handoff note (this skill never executes commercial actions).
COMMERCIAL_PHRASES = (
    "refund", "unsubscribe", "return the server", "money back",
    "cancel my instance", "give up the server",
)

ACTIVATION_CORE_PHRASES = (
    "activation", "activate", "activated", "genuine", "product key",
    "slmgr", "kms", "needs to be activated", "requires activation",
    "windows license", "licence", "reactivate", "re-activate",
    "activation code", "license has expired", "not genuine",
)

INSTALL_CORE_PHRASES = (
    "install", "installer", "setup", ".net", "net framework", "iis",
    "feature", "roles", "server manager", "quarantin", "defender",
    "security center", "msi", "exe", "can't run", "won't run",
    "cannot run", "unable to run", "can not install", "not install",
    "fails to install",
)

# Sub-routes inside the activation family, tried in order.
ACT_SUBROUTES = (
    ("act-time", (
        "timezone", "time zone", "wrong time", "wrong date", "clock",
        "system time", "time is off", "date is off", "time drift",
        "time is incorrect", "date is incorrect", "time and timezone",
    )),
    ("act-kms", (
        "kms", "kms.cloud", "activation server", "1688",
    )),
    ("act-domain", (
        "lost trust", "trust relationship", "domain controller",
        "desynchronized", "left the domain", "out of domain",
        "cannot access the domain", "the domain",
    )),
    ("act-upgrade", (
        "upgrade", "upgraded", "reinstalled", "reinstallation",
        "new system", "migrated", "image update", "service pack",
        "2012", "2016", "2019", "2022", "2025",
    )),
)

# Sub-routes inside the install family, tried in order; fallback is
# "install-general".
INSTALL_SUBROUTES = (
    ("install-mismatch", (
        "windows 10", "win10", "windows 11", "win11", "desktop windows",
        "windows client", "game", "gaming", "idle", "as a home pc",
        "like a pc", "refund", "unsubscribe", "return the server",
        "personal computer",
    )),
    ("install-locked", (
        # " locked" is deliberately space-padded: bare "locked" is a
        # substring of "blocked" and would steal install-blocked wording
        # (sub-routes are matched by substring containment, in order).
        " locked", "unblock", "zone identifier", "downloaded",
        "from the internet", "publisher could not be verified",
        "security warning", "could not be opened",
    )),
    ("install-blocked", (
        "blocked", "quarantin", "defender", "security center",
        "virus", "trojan", "malware", "false positive", "antivirus",
        "360", "automatically deleted", "deleted my", "removed my",
        "deleted the file", "control panel won't open", "msconfig",
        "task manager won't open",
    )),
    ("install-feature", (
        ".net", "net framework", "netfx", "iis", "add roles",
        "server manager", "feature", "3.5", "4.8", "directx",
        "visual c++", "vcredist",
    )),
)

# Hard out-of-tier handoffs. Checked after the two in-scope axes so that
# licensing / activation wording wins, and (inside the install family)
# after the install sub-routes so that "gpu driver will not install" still
# lands on the GPU handoff rather than on a generic install branch.
HARD_HANDOFFS = (
    ("handoff-gpu", (
        "gpu", "nvidia", "tesla", "geforce", "graphics card",
        "video card", "cuda", "graphics driver", "display driver",
        "device driver", "driver install",
    )),
    ("handoff-linux", (
        "linux", "centos", "ubuntu", "debian", "redhat", "yum ",
        "apt-get", "apt install", "baota", "bt panel", "nginx",
        "apache", "php", "systemd", "gdbus", "packagekit",
    )),
    ("handoff-disk-expand", (
        "extend volume", "expand disk", "disk expansion", "partition",
        "resized disk", "disk bigger", "full size",
    )),
    ("handoff-disk-io", (
        "io slow", "iops", "throughput low", "disk latency", "io hang",
        "slow disk",
    )),
    ("handoff-instance-state", (
        "cannot start", "won't start", "cannot boot", "won't boot",
        "stuck starting", "stuck stopping", "blue screen",
        "boot failure", "cannot shut down", "stuck in stopping",
    )),
    ("handoff-os-replace", (
        "replace operating system", "replace the os", "new system disk",
        "replace image", "change the image", "swap os",
    )),
    ("handoff-idc-address", (
        "machine room", "server room address", "idc address",
        "data center address", "which datacenter",
    )),
    ("handoff-icp", (
        "icp filing", "icp license", "filing materials", "beian",
        "filing certificate", "access unit",
    )),
    ("handoff-compliance", (
        "classified protection", "graded protection", "equal protection",
        "compliance materials", "sales license certificate",
        "security assessment report",
    )),
)

# Soft handoffs (only when no in-scope axis matched).
SOFT_HANDOFFS = (
    ("handoff-rdp-path", (
        "3389", "remote desktop", "rdp", "remote connection",
        "mstsc",
    )),
    ("handoff-timesync", (
        "sync time", "ntp", "clock drift", "time keeps", "timezone",
        "time zone",
    )),
)

# Branches considered in scope for this skill.
IN_SCOPE_BRANCHES = (
    "rds-license", "act-time", "act-kms", "act-domain", "act-upgrade",
    "activation", "install-mismatch", "install-locked", "install-blocked",
    "install-feature", "install-general",
)

# Intrusion markers inside install-blocked (host-intrusion axis belongs to
# the security tier; hitting one of these adds a security-handoff note).
INTRUSION_MARKERS = (
    "virus", "trojan", "malware", "miner", "mining", "xmrig",
    "control panel won't open", "msconfig", "task manager won't open",
    "pop-up", "browser hijack", "ransom",
)

# ---------------------------------------------------------------------------
# Guest checks emitted for the customer to run and paste back.
#
# This skill has NO in-guest execution channel: every check below is run by
# the customer (or by a human operator holding the customer's own
# authorization) inside the instance or through console VNC / Workbench, and
# the full raw output is pasted back for analysis with --checks-pasted.
# Every entry is a display/query command; the gate
# `is_display_only_check()` below asserts that none of the shipped checks
# mutates state, so a write command can never be handed to a customer as a
# "check".
# ---------------------------------------------------------------------------

CUSTOMER_RUN_NOTE = (
    "This skill is read-only against the cloud control plane and has NO "
    "in-guest execution channel. Activation, license, time-zone, feature, "
    "protection and file-lock state is invisible to cloud queries, so run "
    "the display-only checks below inside the instance yourself (or through "
    "console VNC / Workbench), save the FULL raw output to a text file and "
    "rerun the entry script with --checks-pasted <file>. Paste output "
    "verbatim -- do not summarise it."
)

_GUEST_CHECKS = {
    "activation-base": (
        {
            "cmd": "cscript //nologo slmgr.vbs /dli",
            "shows": ("current license display: License Status, KMS "
                      "machine name, remaining grace/rearm counters "
                      "(display only)"),
        },
        {
            "cmd": "cscript //nologo slmgr.vbs /status",
            "shows": ("software protection service status incl. the "
                      "configured KMS host name (display only)"),
        },
        {"cmd": "Get-Date", "shows": "current system date/time"},
        {"cmd": "Get-TimeZone", "shows": "current system time zone"},
        {
            "cmd": "w32tm /query /status",
            "shows": "time-sync source and last sync (display query)",
        },
        {
            "cmd": ("Test-NetConnection " + KMS_HOST +
                    " -Port " + str(KMS_PORT)),
            "shows": ("whether the VPC KMS endpoint is reachable from the "
                      "instance (outbound TCP check, no state change)"),
        },
    ),
    "rds-license": (
        {"cmd": "qwinsta",
         "shows": "current Remote Desktop sessions (display query)"},
        {
            "cmd": ("Server Manager > Local Server > Roles: check whether "
                    "'Remote Desktop Session Host' is present (GUI read)"),
            "shows": ("whether the multi-user Remote Desktop role exists "
                      "(its free trial lasts 120 days)"),
        },
        {
            "cmd": ("copy the EXACT wording of the connection-time error "
                    "dialog into the reply"),
            "shows": ("the licensing error string was the decisive "
                      "evidence in reviewed tickets"),
        },
    ),
    "install-feature": (
        {
            "cmd": ("Get-WindowsOptionalFeature -Online "
                    "-FeatureName NetFx3"),
            "shows": ("state (enabled/disabled) of the .NET Framework "
                      "3.5 feature"),
        },
        {
            "cmd": "DISM /Online /Get-FeatureInfo /FeatureName:NetFx3",
            "shows": "feature state query (no change applied)",
        },
        {
            "cmd": "Get-Volume",
            "shows": "volume free space (a full disk blocks installs)",
        },
        {
            "cmd": "Get-ChildItem <installer-folder-path>",
            "shows": "whether the setup file still exists on disk",
        },
    ),
    "install-blocked": (
        {
            "cmd": "Get-MpComputerStatus",
            "shows": ("Windows Defender state (real-time protection, "
                      "definitions) -- display query"),
        },
        {
            "cmd": "Get-MpThreatDetection",
            "shows": "recent threat detections (was the setup flagged?)",
        },
        {
            "cmd": ("Windows Security app > Protection history: look for "
                    "entries naming the setup file (GUI read)"),
            "shows": "whether the file was blocked or quarantined",
        },
        {
            "cmd": "Get-ChildItem <setup-file-path>",
            "shows": "whether the file still exists or was removed",
        },
    ),
    "install-locked": (
        {
            "cmd": "Get-Item -Path <setup-file-path> -Stream *",
            "shows": ("presence of the Zone.Identifier alternate data "
                      "stream (the 'downloaded from the internet' lock)"),
        },
        {
            "cmd": "Get-ChildItem <setup-file-path>",
            "shows": "file-exists check (display only)",
        },
    ),
    "mismatch": (
        {
            "cmd": ("ECS console > Images: browse the public and custom "
                    "image catalog for the instance's region (GUI read); "
                    "the ticket-derived claim 'ECS offers Windows Server "
                    "images only' is LOW CONFIDENCE here -- verify the "
                    "live console list before stating what is offered"),
            "shows": "which OS images are actually selectable",
        },
    ),
}

ACTIVATION_CHECKS = _GUEST_CHECKS["activation-base"]
RDS_CHECKS = _GUEST_CHECKS["rds-license"] + _GUEST_CHECKS["activation-base"]
FEATURE_CHECKS = _GUEST_CHECKS["install-feature"]
BLOCKED_CHECKS = _GUEST_CHECKS["install-blocked"]
LOCKED_CHECKS = _GUEST_CHECKS["install-locked"]
MISMATCH_CHECKS = _GUEST_CHECKS["mismatch"]
GENERAL_CHECKS = (
    _GUEST_CHECKS["install-feature"] + _GUEST_CHECKS["install-blocked"]
    + _GUEST_CHECKS["install-locked"]
)

# Checks belonging to each in-scope branch.
BRANCH_CHECKS = {
    "rds-license": RDS_CHECKS,
    "act-time": ACTIVATION_CHECKS,
    "act-kms": ACTIVATION_CHECKS,
    "act-domain": ACTIVATION_CHECKS,
    "act-upgrade": ACTIVATION_CHECKS,
    "activation": ACTIVATION_CHECKS,
    "install-feature": FEATURE_CHECKS,
    "install-blocked": BLOCKED_CHECKS,
    "install-locked": LOCKED_CHECKS,
    "install-mismatch": MISMATCH_CHECKS,
    "install-general": GENERAL_CHECKS,
}

# Substring gate: a "check" presented to the customer may not contain any
# of these mutating tokens. Display switches such as slmgr /dli, /status
# are allowed (note the leading spaces: " /ato" blocks the activation
# WRITE switch but not "/status").
_DISALLOWED_CHECK_TOKENS = (
    " -skms", " /skms", " -ato", " /ato", " -ipk", " /ipk",
    " -upk", " /upk", " -rearm", " /rearm", " -ckms", " /ckms",
    "set-", "remove-", "new-", "add-", "stop-", "restart-",
    "uninstall", "install-module", "disable-", "enable-", "unblock-",
    "reg add", "reg delete", "format ", "del ", "rd /s", "rmdir",
    "shutdown", "diskpart", "vssadmin", "cipher /w",
    "w32tm /register", "w32tm /resync", "change ", "move ", "ren ",
    "kill ", "net stop", "net start", "restart-computer",
)


def is_display_only_check(cmd_text):
    """True when a customer-run check string holds no mutating token.

    Pure function; case-insensitive substring gate over
    ``_DISALLOWED_CHECK_TOKENS``.
    """
    low = (cmd_text or "").lower()
    return not any(tok in low for tok in _DISALLOWED_CHECK_TOKENS)


# Inline boundary assertions for the display-only gate (normal / boundary /
# invalid inputs), executed on import -- a failure means the shipped check
# list is unsafe and the module must not run.
assert is_display_only_check("cscript //nologo slmgr.vbs /dli")
assert is_display_only_check("cscript //nologo slmgr.vbs /status")
assert is_display_only_check("Get-WindowsOptionalFeature -Online "
                             "-FeatureName NetFx3")
assert is_display_only_check("Test-NetConnection " + KMS_HOST +
                             " -Port 1688")
assert is_display_only_check("")
assert not is_display_only_check("slmgr /skms " + KMS_HOST)
assert not is_display_only_check("slmgr -ato")
assert not is_display_only_check("slmgr /ipk ABCDE-12345")
assert not is_display_only_check("Unblock-File -Path <file>")
assert not is_display_only_check("w32tm /resync")
assert not is_display_only_check("Enable-WindowsOptionalFeature -Online")
assert not is_display_only_check("Restart-Computer -Force")
for _branch in _GUEST_CHECKS:
    for _item in _GUEST_CHECKS[_branch]:
        assert is_display_only_check(_item["cmd"]), (_branch, _item["cmd"])
del _branch, _item

# ---------------------------------------------------------------------------
# Guided MANUAL steps per branch (a human executes them; the skill never
# does). "snapshot": True marks branches whose fix path touches reboots /
# activation writes -> snapshot-first wording is mandatory.
# ---------------------------------------------------------------------------

_SNAPSHOT_STEP = (
    "STEP 0 (mandatory first): back up the system disk in the ECS console "
    "(Storage & Snapshots > Snapshots > create a snapshot of this "
    "instance's system disk) and wait until it reports completed, before "
    "any fix that can reboot the instance or change activation / licensing "
    "state -- console guide: " + DOCS["snapshot-guide"] + ". This skill "
    "only points at that console route; it never touches a snapshot itself."
)

GUIDED_STEPS = {
    "act-time": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Correct the wrong date/time and time zone inside the "
            "instance (Settings > Time & language, or an administrator "
            "PowerShell session: Set-TimeZone -Id <correct-time-zone-id> "
            "then w32tm /resync) -- reviewed-ticket evidence: wrong time "
            "plus wrong time zone was the direct reason KMS activation "
            "kept failing.",
            "2. Re-verify with Get-Date and Get-TimeZone, then repeat "
            "the customer-run checks above.",
            "3. Re-activate with the official VPC KMS steps: slmgr /skms "
            + KMS_HOST + "  then  slmgr /ato  (official guide: "
            + DOCS["kms-activate"] + "). These writes are executed by "
            "the customer inside the instance, never by this skill.",
            "4. Confirm License Status shows Licensed via "
            "cscript slmgr.vbs /dli.",
        ),
        "risk": ("Re-activation counts against the license host; neither "
                 "time correction nor KMS activation normally requires a "
                 "reboot."),
    },
    "act-kms": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Confirm the KMS host displayed by cscript slmgr.vbs "
            "/status; inside the VPC it should be " + KMS_HOST + ".",
            "2. If wrong or unreachable (see the Test-NetConnection "
            "check), follow the official VPC KMS guide end-to-end: "
            + DOCS["kms-activate"],
            "3. If an activation command prints an 0x error code, record "
            "the EXACT code and sentence and paste them back -- this "
            "skill keeps no error-code table of its own for this tier "
            "(pending human verification); do not interpret codes from "
            "memory.",
        ),
        "risk": "No reboot required for KMS re-pointing / activation.",
    },
    "act-upgrade": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Reviewed ticket: after a major system upgrade (e.g. 2008 "
            "R2 to 2012) Windows may demand re-activation; follow the "
            "official VPC KMS guide: " + DOCS["kms-activate"],
            "2. If the guide's commands still fail, check the "
            "domain-trust sub-branch next (upgrades and reimages can "
            "break domain trust, which also blocks KMS sync).",
            "3. If the reviewed flow 'try a specified activation code' "
            "is needed, the key comes from the customer's own valid "
            "license; this skill never stores, requests or submits "
            "product keys.",
        ),
        "risk": ("Domain repair paths reboot the instance: snapshot "
                 "first, off-peak window."),
    },
    "act-domain": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Reviewed-ticket wording: a lost machine-trust against "
            "the domain controller prevents syncing with the KMS "
            "activation server, so Windows demands re-activation.",
            "2. Trust verification / repair and domain rejoin are done "
            "by the customer's domain administrator (reboot impact).",
            "3. When the trust is confirmed broken, escalate to a human "
            "engineer with the evidence package attached.",
        ),
        "risk": "Rejoin/reboot impacts workloads; snapshot first.",
    },
    "activation": {
        "snapshot": True,
        "steps": (
            "1. Collect the activation-base checks listed above and "
            "paste the outputs back -- no blind command attempts.",
            _SNAPSHOT_STEP,
            "2. With the evidence in hand the case narrows to: time "
            "drift / KMS configuration / domain trust / upgrade "
            "residual / image-level (never pre-activated) -- see "
            "references/activation-failure-tree.md.",
            "3. Generic fallback fix (same as reviewed tickets): the "
            "official VPC KMS guide " + DOCS["kms-activate"] + ".",
            "4. If the case stays complex, produce the structured "
            "handoff package (instance facts + pasted readings + steps "
            "already tried): reviewed tickets of this shape end up with "
            "a human specialist anyway.",
        ),
        "risk": "None of the guided commands is executed by this skill.",
    },
    "rds-license": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Temporary access while fixing: connect over VNC from "
            "the ECS console -- VNC is not blocked by the licensing "
            "lock (credential guide: " + DOCS["logon-credentials"] + ").",
            "2. Path A: uninstall the Remote Desktop Session Host role "
            "(multi-user component) via Server Manager, then reboot; "
            "the default administrative sessions are restored.",
            "3. Path B: purchase RDS CAL licenses from Microsoft and "
            "configure the licensing mode and license server. Fixed "
            "wording from reviewed tickets: RDS CAL must be bought "
            "from Microsoft; Alibaba Cloud does not provide or resell "
            "it. (Background on what licenses ECS does offer with "
            "images: " + DOCS["ecs-software-licenses"] + ")",
            "4. Either path requires a reboot to take effect (reviewed-"
            "ticket wording): schedule an off-peak window, stop and "
            "flush application data first, snapshot confirmed.",
        ),
        "risk": ("Role removal and reboots are human-executed, "
                 "service-impacting steps. The skill never uninstalls "
                 "roles, reboots instances or buys licenses."),
    },
    "install-feature": {
        "snapshot": True,
        "steps": (
            _SNAPSHOT_STEP,
            "1. Enable the feature through a supported path: Server "
            "Manager > Add Roles and Features (for IIS the official "
            "quick guide is " + DOCS["iis-quickstart"] + "), or "
            "PowerShell Enable-WindowsOptionalFeature -Online "
            "-FeatureName NetFx3 -All (a write operation executed by "
            "the customer).",
            "2. If the UI or command shows an error with an 0x code, "
            "record the exact code and sentence and paste it back.",
            "3. " + DOCS["pending-doc-note"],
            "4. Check free disk space (Get-Volume) and Windows "
            "Feature-on-Demand source reachability before retrying; "
            "source download problems are a common Windows-side cause.",
        ),
        "risk": "Feature enables may require a reboot.",
    },
    "install-blocked": {
        "snapshot": False,
        "steps": (
            "1. Verify the installer's authenticity first (official "
            "vendor URL, publisher signature) before assuming 'false "
            "positive'.",
            "2. If Windows Defender / Security Center quarantined the "
            "file: Windows Security > Protection history > restore and "
            "allow the specific file, or add a narrow targeted "
            "exclusion. GUI paths preferred: the registry route seen in "
            "a reviewed ticket is flagged 'complex, easy to break the "
            "system' -- if chosen, snapshot first and let an "
            "administrator do it.",
            "3. Never leave real-time protection permanently disabled; "
            "re-enable it right after the install.",
            "4. If intrusion characteristics appear (system tools "
            "blocked, security software unable to install or run, "
            "unexpected pop-ups or mining behavior), stop: this is the "
            "host-intrusion axis -- follow the security handoff note "
            "(isolate, snapshot, then the malware-cleanup tier).",
        ),
        "risk": ("Protection and registry changes are write paths: "
                 "human-executed only."),
    },
    "install-locked": {
        "snapshot": False,
        "steps": (
            "1. Windows marks files obtained from the network as "
            "locked; reviewed-ticket wording: the system enables a "
            "security lock on downloaded files by default and blocks "
            "the setup from running.",
            "2. Unblock the specific file: Properties > General > "
            "Unblock checkbox, or PowerShell Unblock-File -Path <file> "
            "(a human-executed, per-file reversible step).",
            "3. Re-run the setup.",
        ),
        "risk": ("Unlock one known-good file at a time; never "
                 "blanket-disable download marking."),
    },
    "install-mismatch": {
        "snapshot": False,
        "steps": (
            "1. Clarify the scenario: an ECS Windows Server instance is "
            "a server; desktop-only software, game idling and PC-style "
            "usage do not fit (fixed reviewed-ticket wording: game "
            "idling is not recommended).",
            "2. Desktop-OS availability (e.g. Windows 10): the claim "
            "'ECS officially provides only Windows Server images' comes "
            "from an unconfirmed ticket summary -- LOW CONFIDENCE; "
            "verify against the live console image catalog for the "
            "region before answering.",
            "3. Refund / unsubscribe intent is commercial: this skill "
            "never executes refunds or unsubscriptions. Point to the "
            "self-service refund entry " + DOCS["self-service-refund"]
            + " and the billing channel; present any refund-rule "
            "claims as 'pending confirmation by billing support'.",
        ),
        "risk": "No technical fix applies; do not guess compatibility.",
    },
    "install-general": {
        "snapshot": False,
        "steps": (
            "1. Collect the general install-blocker checks above and "
            "paste results back -- the four-way triage (missing "
            "feature / interception / download lock / scenario "
            "mismatch) needs the concrete error wording.",
            "2. See references/component-install-blockers.md for the "
            "per-sub-cause guidance once the reading narrows.",
        ),
        "risk": "None executed by this skill.",
    },
}

# Reference document belonging to each branch (agent loads it on demand).
BRANCH_REFS = {
    "rds-license": "references/rds-license-expiry.md",
    "act-time": "references/activation-failure-tree.md",
    "act-kms": "references/activation-failure-tree.md",
    "act-domain": "references/activation-failure-tree.md",
    "act-upgrade": "references/activation-failure-tree.md",
    "activation": "references/activation-failure-tree.md",
    "install-feature": "references/component-install-blockers.md",
    "install-blocked": "references/component-install-blockers.md",
    "install-locked": "references/component-install-blockers.md",
    "install-mismatch": "references/component-install-blockers.md",
    "install-general": "references/component-install-blockers.md",
    "unknown": "references/handoff-table.md",
}

# ---------------------------------------------------------------------------
# Fixed statements per branch (ticket-proven conclusions; relay them
# instead of improvising).
# ---------------------------------------------------------------------------

BRANCH_STATEMENTS = {
    "rds-license": (
        "Ticket-proven diagnosis: the error 'no remote desktop "
        "authorization server can provide a license' matches the "
        "multi-user Remote Desktop role whose free trial lasts 120 "
        "days; once it expires the server refuses new RDP sessions. "
        "Two exits exist and BOTH require a reboot: remove the "
        "multi-user role, or buy RDS CAL licenses from Microsoft "
        "(Alibaba Cloud does not sell RDS CAL). Use console VNC as the "
        "temporary channel; snapshot before acting. Official error "
        "article: " + DOCS["rdp-license-server-error"] + " ; the "
        "60-minute-disconnect license variant: "
        + DOCS["rdp-license-60min"] + ".",
    ),
    "act-time": (
        "Top candidate cause (reviewed ticket): an incorrect system "
        "time and/or time zone makes KMS activation fail. Correct "
        "time/zone first, then activate via the official VPC KMS "
        "guide.",
    ),
    "act-kms": (
        "KMS configuration candidate: inside the VPC, Windows should "
        "activate against " + KMS_HOST + " over TCP " + str(KMS_PORT)
        + ". Official guide: " + DOCS["kms-activate"],
    ),
    "act-domain": (
        "Domain-trust candidate (reviewed-ticket wording): when a "
        "domain-joined instance loses trust with its domain "
        "controller it can no longer sync with the KMS activation "
        "server, and Windows then demands re-activation.",
    ),
    "act-upgrade": (
        "Upgrade-residual candidate: after a major OS upgrade the "
        "system may request re-activation; run the official VPC KMS "
        "flow and verify domain trust next if it fails.",
    ),
    "activation": (
        "Generic not-activated symptom: cloud queries cannot see "
        "activation state -- it lives inside the guest. Collect the "
        "pasted checks first; reviewed tickets of this shape often "
        "end with a human specialist, so keep the evidence package "
        "ready.",
    ),
    "install-feature": (
        "Feature/framework install failure: triage Windows Feature-"
        "on-Demand source problems, supported role/feature enable "
        "paths and disk capacity. The dedicated official .NET 3.5 "
        "failure article is pending human verification for this "
        "batch.",
    ),
    "install-blocked": (
        "Setup blocked / file removed: the reviewed-ticket pattern is "
        "Windows Defender / Security Center judging a legitimate "
        "installer malicious (false positive) -- verify installer "
        "authenticity first, then restore/allow via Protection "
        "history. If system tools are disabled and security software "
        "cannot be installed, suspect intrusion and hand off to the "
        "security tier.",
    ),
    "install-locked": (
        "Downloaded-file lock (Mark-of-the-Web pattern from a reviewed "
        "ticket): Windows locks files downloaded from the network by "
        "default and blocks the setup; check the Zone.Identifier "
        "stream, then unblock the specific file.",
    ),
    "install-mismatch": (
        "Scenario mismatch rather than a fault: desktop-software or "
        "game-idling usage on a server instance, and desktop-OS image "
        "availability questions. Commercial actions (refund/"
        "unsubscribe) are never executed here -- only the "
        "self-service and human billing channels apply.",
    ),
    "install-general": (
        "Install failure not yet narrowed to a sub-cause: needs the "
        "exact error wording pasted back before the four-way triage "
        "can pick a branch.",
    ),
    "unknown": (
        "The symptom wording did not match a known trigger of this "
        "tier. Ask the customer for the exact error sentence / "
        "screenshot description and the instance ID; cloud facts are "
        "already collected for handoff if needed.",
    ),
}

# ---------------------------------------------------------------------------
# Cloud-side actions this skill will NEVER call, generate or hand to the
# customer as a command. Printed in the report so the boundary is explicit
# at the point of use, not only in SKILL.md.
# ---------------------------------------------------------------------------

PROHIBITED_CLOUD_ACTIONS = (
    "any Cloud Assistant command dispatch into the instance",
    "any snapshot, disk, image or key-pair lifecycle action",
    "any instance reboot, start, stop or release",
    "any security-group, network or attribute change",
    "any refund, unsubscription, renewal or other billing action",
)

# ---------------------------------------------------------------------------
# Out-of-scope handoff routes (tier boundary; targets are the real skill
# names of this batch).
# ---------------------------------------------------------------------------

HANDOFF = {
    "handoff-rdp-path": {
        "target": "alibabacloud-ecs-rdp-diagnosis",
        "note": ("RDP connection-path failures (port / protocol "
                 "negotiation / network-level authentication) belong to "
                 "the RDP diagnosis tier; this tier keeps only the "
                 "licensing-refuses-session axis."),
    },
    "handoff-gpu": {
        "target": "alibabacloud-ecs-gpu-diagnosis",
        "note": ("GPU / graphics driver recognition and install belongs "
                 "to the existing GPU / heterogeneous-instance tier."),
    },
    "handoff-linux": {
        "target": "(matching Linux / control-panel skill)",
        "note": ("This skill is on the Windows guest axis only; Linux "
                 "package or web-panel problems route to the "
                 "corresponding Linux tier."),
    },
    "handoff-disk-expand": {
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "note": ("Post-expansion partition / volume problems belong to "
                 "the disk-expand tier."),
    },
    "handoff-disk-io": {
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "note": "Disk IO performance belongs to the disk-io tier.",
    },
    "handoff-instance-state": {
        "target": "alibabacloud-ecs-instance-state-diagnosis",
        "note": ("Boot / start-stop state problems belong to the "
                 "instance-state tier; this skill never restarts or "
                 "starts anything."),
    },
    "handoff-os-replace": {
        "target": "alibabacloud-ecs-os-replace-risk-check",
        "note": ("OS/image replacement and its data-loss risk check "
                 "belong to the os-replace tier."),
    },
    "handoff-timesync": {
        "target": "alibabacloud-ecs-os-basic-config-check",
        "note": ("Pure time / time-zone synchronization WITHOUT an "
                 "activation failure belongs to the os-basic-config "
                 "tier; this tier takes the time axis only when "
                 "activation fails alongside it."),
    },
    "handoff-idc-address": {
        "target": "alibabacloud-ecs-idc-address-query",
        "note": ("Data-center address lookups are noise for this tier; "
                 "use the idc-address skill plus the self-service "
                 "entry " + DOCS["idc-self-service"] + ". Exact "
                 "addresses are confidential."),
    },
    "handoff-icp": {
        "target": "alibabacloud-ecs-icp-filing-guide",
        "note": ("ICP filing questions belong to the icp-filing tier; "
                 "reference: " + DOCS["icp-server-check"] + "."),
    },
    "handoff-compliance": {
        "target": "(official compliance-material request channel)",
        "note": ("Classified-protection / compliance materials are "
                 "requested via the official form "
                 + DOCS["compliance-forms"] + "; the fixed access-unit "
                 "answer from reviewed tickets is Alibaba Cloud's "
                 "registered legal entity name (do not guess other "
                 "wordings)."),
    },
    # Extra note attached to install-blocked when intrusion markers hit:
    "security": {
        "target": "alibabacloud-mining-attack-diagnosis",
        "note": ("Intrusion / malware cleanup belongs to the "
                 "host-intrusion tier. Interim human advice from "
                 "reviewed tickets: isolate the instance (restrict "
                 "security-group access), take a snapshot, then hand "
                 "cleanup to the security skill or a human specialist."),
    },
    # Commercial note appended whenever refund intent is detected:
    "billing": {
        "target": "(self-service refund + human billing channel)",
        "note": ("Refund / unsubscribe is a commercial action this skill "
                 "never executes; self-service entry "
                 + DOCS["self-service-refund"] + "."),
    },
    # Cloud Assistant extension / plugin install management (online dedup
    # neighbour -- different capability, must not be confused with this one):
    "extension": {
        "target": "alibabacloud-ecs-install-extension",
        "note": ("Installing or managing Cloud Assistant extensions and "
                 "plugins is a separate capability; this skill diagnoses "
                 "the Windows guest itself (activation, licensing, "
                 "features, installers)."),
    },
}

# ---------------------------------------------------------------------------
# Pasted-back output scanning (marker echo). There is deliberately NO
# interpretation table: the customer's own lines are echoed as readings
# (confidence = medium); this skill asserts no error-code semantics.
# ---------------------------------------------------------------------------

PASTE_MARKERS = (
    "license status",
    "kms machine name",
    "key management service",
    "partial product key",
    "grace",
    "notification",
    "out-of-tolerance",
    "rearm",
    "time zone",
    "timezone",
    "license server",
    "authorization server",
    "zone.identifier",
    "real-time protection",
    "real time protection",
    "threat",
    "not genuine",
    "software licensing",
    "state  :",       # DISM/feature state lines tolerate below too
    "state",
    "enabled",
    "disabled",
    "error",
)

PASTE_HEX_CODE_RE = r"\b0[xX][0-9a-fA-F]{6,10}\b"

# Quick pointer table used by report lines (relative paths, rule 6.2.4).
CHECKLIST_REFS = {
    "activation": "references/activation-failure-tree.md",
    "rds-license": "references/rds-license-expiry.md",
    "install": "references/component-install-blockers.md",
    "handoff": "references/handoff-table.md",
    "ram": "references/ram-policies.md",
}
