#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the ECS brute-force defense guide
===========================================================================
SECURITY: This skill is strictly READ-ONLY. This module holds no credentials
and performs no I/O of any kind; authentication is resolved exclusively by the
aliyun CLI default credential chain. No AK/SK handling anywhere.

Platform packaging rules restrict scripts/ to executable code, so
all reference data (port taxonomy, error signatures distilled from real
support tickets and console messages, console paths, official help URLs,
manual-guidance topics) is embedded here as Python constants. There are NO
data files in this skill.

Every help URL below was quoted in real ticket dialogue or returned by the
official help-doc search for this tier; none are invented. If a URL is not
listed here, do not cite it.
"""

SKILL_NAME = "alibabacloud-ecs-bruteforce-defense-guide"

# API versions actually invoked through the aliyun CLI (verified per action).
ECS_API_VERSION = "2014-05-26"
VPC_API_VERSION = "2016-04-28"
STS_API_VERSION = "2015-04-01"

# Central (region-less) STS endpoint. ECS/VPC endpoints are resolved by the
# CLI from the supplied region.
STS_ENDPOINT = "sts.aliyuncs.com"

DEFAULT_REGION = "cn-hangzhou"

# Per-call timeout (seconds) passed to every CLI subprocess call.
CLI_TIMEOUT = 60

# Pagination guardrails.
PAGE_SIZE = 50
MAX_PAGES = 20

# Cap on the number of security groups whose rules are pulled per instance
# (defensive limit against accidental scope creep; beyond the cap the report
# records a [WARN] degradation note).
MAX_SG_DETAIL = 8

# Cap on CLI retries for transient errors.
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 2

# ---------------------------------------------------------------------------
# Management / brute-force-target ports (ticket evidence: 3389 RDP, 22 SSH,
# 3306 self-built MySQL; the rest are standard high-value admin services)
# ---------------------------------------------------------------------------
MANAGEMENT_PORTS = {
    "22": "SSH remote login (Linux)",
    "3389": "Windows Remote Desktop (RDP)",
    "3306": "MySQL (self-built database)",
    "1433": "SQL Server (self-built database)",
    "6379": "Redis (self-built cache)",
    "27017": "MongoDB (self-built database)",
    "5985": "WinRM",
    "5986": "WinRM over HTTPS",
    "21": "FTP",
    "23": "Telnet",
}

# High-risk when world-open: brute-force entry points seen in tickets.
HIGH_RISK_PORTS = {
    "22", "3389", "3306", "1433", "6379", "27017", "21", "23", "5985", "5986",
}

# CIDRs that mean "the whole internet" (case-folded comparison).
WORLD_CIDRS = {"0.0.0.0/0", "::/0"}

# ---------------------------------------------------------------------------
# Error / symptom signatures (verbatim from real tickets and console wording;
# Chinese strings are customer-pasted console errors, kept verbatim because
# triage must match what the customer actually sees)
# ---------------------------------------------------------------------------
LOCKOUT_SIGNATURES = [
    # Chinese console/RDP error, both character variants seen in tickets.
    "已锁定该用户帐户",
    "已锁定该用户账户",
    "登录尝试或密码更改尝试过多",
    # English console/RDP error variants.
    "the user account has been locked",
    "account has been locked because of too many",
    "too many login attempts or password change attempts",
    "to protect your system, the user account has been locked",
]

SSH_HANDOFF_SIGNATURES = [
    "permission denied, please try again",
    "permission denied (publickey",
    "root@xxx: permission denied",
]

DDOS_SIGNATURES = [
    "ddos",
    "cc attack",
    "denial of service",
    "high-frequency access",
    "large number of ips",
    "website is not accessible",
]

# ---------------------------------------------------------------------------
# Console entry points (guidance only -- never called as APIs)
# ---------------------------------------------------------------------------
CONSOLE_PATHS = {
    "cloud_assistant": "ECS console > Cloud Assistant "
                       "(ecs.console.aliyun.com/cloud-assistant/)",
    "vnc": "ECS console > instance row > Remote Connection > VNC "
           "(ecs.console.aliyun.com/vnc/index.htm?instanceId=<instance-id>"
           "&regionId=<region-id>)",
    "security_group": "ECS console > Network and Security > Security Group > "
                      "select the group > Inbound Rules (Manage Rules)",
    "instance_list": "ECS console > Instances (region selector first, then "
                     "filter by instance id)",
    "reset_password": "ECS console > instance row > All Operations > "
                      "Password/Key Pair > Reset Instance Password (online "
                      "reset depends on the Cloud Assistant agent)",
}

# ---------------------------------------------------------------------------
# Official help documents (each one traced to ticket dialogue or the official
# help-doc search hit for this tier; NEVER cite a URL outside this table)
# ---------------------------------------------------------------------------
HELP_DOCS = {
    "lockout_reason": {
        "title": "Why the console says the user account has been locked "
                 "(login attempt or password change try too much)",
        "url": "https://help.aliyun.com/zh/ecs/for-safety-consideration-have-lock-the-user-account-the-reason-is-that-login-attempt-or-password-change-try-too-much",
    },
    "lockout_reason_ug": {
        "title": "Same lockout-reason article (user-guide path variant)",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/for-safety-consideration-have-lock-the-user-account-the-reason-is-that-login-attempt-or-password-change-try-too-much",
    },
    "cloud_firewall": {
        "title": "Use Cloud Firewall to defend against public-network attacks",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/use-cloud-firewall-to-defend-against-public-network-attacks.md",
    },
    "sg_guide": {
        "title": "5-minute guide to security groups: secure and precise "
                 "network access control",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md",
    },
    "os_hardening": {
        "title": "Operating-system hardening knowledge list",
        "url": "https://help.aliyun.com/knowledge_list/60787.html",
    },
    "web_hardening": {
        "title": "Web application hardening",
        "url": "https://help.aliyun.com/document_detail/60859.html",
    },
    "create_snapshot": {
        "title": "Create a snapshot",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot",
    },
    "snapshot_billing": {
        "title": "Snapshot billing overview",
        "url": "https://help.aliyun.com/zh/ecs/product-overview/snapshots-1",
    },
    "reset_password": {
        "title": "Reset the logon password of an instance",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/reset-the-logon-password-of-an-instance#section-4dy-c3t-2qz",
    },
    "credential_mgmt": {
        "title": "Instance logon credential management",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management",
    },
    "ssh_permission_denied": {
        "title": "Linux SSH root login returns permission denied",
        "url": "https://help.aliyun.com/zh/ecs/user-guide/what-do-i-do-if-the-permission-denied-please-try-again-error-message-appears-when-i-log-on-to-a-linux-instance-as-the-root-user-by-using-ssh",
    },
}

# The unlock wording, verbatim from the confirmed ticket-handling script. The
# command itself is a GUEST-OS command the customer runs manually; this skill
# never executes it (no in-guest channel is whitelisted for this tier yet --
# requirements doc section 1.3 and section 8 item 3 default to guidance only).
UNLOCK_COMMAND = "net accounts /lockoutthreshold:0 & net accounts"
UNLOCK_RISK_WARNING = (
    "Setting the lockout threshold to 0 DISABLES the Windows account-lockout "
    "protection: the server then tolerates unlimited password retries and the "
    "brute-force risk RISES. It MUST be paired with restricting the remote "
    "port source in the security group (allow only your own client public "
    "IP), otherwise unlocking now invites a compromise later. Create a manual "
    "snapshot of the system disk before executing anything."
)

# ---------------------------------------------------------------------------
# Read-only evidence inventory: the ONLY OpenAPI actions this skill may call.
# ---------------------------------------------------------------------------
API_WHITELIST = {
    ("sts", "GetCallerIdentity"),
    ("ecs", "DescribeInstances"),
    ("ecs", "DescribeInstancesFullStatus"),
    ("ecs", "DescribeCloudAssistantStatus"),
    ("ecs", "DescribeSecurityGroups"),
    ("ecs", "DescribeSecurityGroupAttribute"),
    ("ecs", "DescribeInvocations"),
    ("vpc", "DescribeEipAddresses"),
}

# ---------------------------------------------------------------------------
# Knowledge topics (manual-guidance wording, distilled from real tickets of
# this tier; served by scripts/bruteforce_knowledge.py --topic <key>)
# ---------------------------------------------------------------------------
KNOWLEDGE_TOPICS = {
    "handoff-matrix": {
        "title": "Pseudo-brute-force triage: who owns what",
        "summary": (
            "Roughly 40% of 'cannot log in / under attack' tickets are NOT "
            "brute force. Route by symptom BEFORE offering any lockout fix."
        ),
        "steps": [
            "Instance stopped / OS crashed / stuck in a starting state -> "
            "instance-state diagnosis path (alibabacloud-ecs-instance-state-"
            "diagnosis); do not talk about lockout.",
            "Disk IO or memory exhaustion froze the OS and login times out -> "
            "disk-IO diagnosis path (alibabacloud-ecs-disk-io-diagnosis).",
            "Underlying network unreachable / 'OS running abnormally' with no "
            "login-failure evidence -> generic connectivity diagnosis "
            "(alibabacloud-ecs-diagnose) or a human offline ticket.",
            "Forgotten password, no lockout error, no attack evidence -> "
            "console password-reset flow (online reset requires the Cloud "
            "Assistant agent; offline reset requires a reboot and has data "
            "risk; snapshot first).",
            "Custom image sshd config (permission denied) -> not brute "
            "force; sshd-configuration login troubleshooting document.",
            "RAM / console sub-account cannot sign in -> outside ECS host "
            "scope entirely.",
            "Massive high-frequency IPs taking the website down -> DDoS/CC, "
            "not point-to-point brute force; Cloud Firewall / WAF / "
            "Anti-DDoS product path; this skill never promises bulk "
            "per-IP banning.",
            "Windows account locked after repeated failed logins AND the "
            "customer pastes the lockout error -> THIS skill's core path: "
            "see topic 'unlock-windows-account'.",
        ],
        "docs": ["credential_mgmt", "reset_password", "ssh_permission_denied"],
    },
    "unlock-windows-account": {
        "title": "Windows account lockout: safe unlock (manual only)",
        "summary": (
            "Windows locks the built-in security policy after repeated FAILED "
            "logins - typically because RDP 3389 is open to the internet and "
            "bots guessed wrong passwords. The lock is a guest-OS mechanism: "
            "cloud APIs neither see it nor clear it, and it is not an "
            "Alibaba Cloud platform policy."
        ),
        "steps": [
            "STEP 0 (mandatory): create a manual snapshot of the system disk "
            "first and wait until it is progressing/done before any config "
            "change. Snapshot billing applies; see the snapshot billing doc.",
            "STEP 1: wait out the lockout window first if possible - the "
            "lock usually releases by itself after the lockout duration; "
            "try logging in again from YOUR network a few minutes later.",
            "STEP 2a (Cloud Assistant path): open the Cloud Assistant page in "
            "the ECS console, target this instance, and send a command from "
            "the console page whose content is exactly: " + UNLOCK_COMMAND +
            "   (the trailing part echoes the resulting policy for "
            "verification).",
            "STEP 2b (VNC fallback when Cloud Assistant agent is absent): "
            "connect via VNC in the console, right-click Start > Run > cmd, "
            "then run the same command line above.",
            "STEP 3 (paired, never skip): in the instance security group, "
            "change the 3389 (and 22) inbound rules so the source is ONLY "
            "your own client public IP(s), then confirm the remote desktop "
            "still works.",
            "STEP 4: after recovery, change the password, and re-enable a "
            "non-zero lockout threshold once the source restriction is in "
            "place (net accounts /lockoutthreshold:<n> "
            "/lockoutduration:<minutes>, per your policy).",
        ],
        "warnings": [UNLOCK_RISK_WARNING,
                     "This skill outputs guidance only; every command above "
                     "is executed by the customer in the console or inside "
                     "the guest OS. Never paste an unlock command into a "
                     "cloud API call from this skill."],
        "docs": ["lockout_reason", "lockout_reason_ug", "create_snapshot",
                 "snapshot_billing", "sg_guide"],
    },
    "block-malicious-ip": {
        "title": "Blocking a malicious source IP (what works, what does not)",
        "summary": (
            "Security groups support rule-based deny for specific source "
            "IPs but have NO auto-blacklist capability; automatic per-attack "
            "blocking is a Cloud Firewall / paid-security-product feature."
        ),
        "steps": [
            "Confirm the attacker IP is actually matching an Accept rule: "
            "the triage script lists ingress rules with source CIDR, "
            "policy and priority.",
            "Manual deny: in the security group inbound rules, add a Drop "
            "rule for <attacker-ip>/32 on the attacked port with a HIGH "
            "priority (lower number wins over the existing Accept rule).",
            "Guest OS alternative: the instance's own firewall "
            "(iptables/firewalld on Linux, Windows firewall) can also deny "
            "the source; that is an in-guest manual operation.",
            "If your own client IPs are dynamic and a whitelist is "
            "impractical, the alternatives are: move the remote-desktop/SSH "
            "port off the default, or bind a new EIP (changing the public "
            "IP cuts off in-flight attackers) - both are stop-losses; "
            "restricting the source remains the root fix.",
            "For automatic blacklisting at scale, evaluate Cloud Firewall "
            "(paid product path).",
        ],
        "warnings": [
            "An attacker IP shown as 'Alibaba Cloud' belongs to some "
            "tenant's cloud resource, not to the platform itself; Alibaba "
            "Cloud disciplines confirmed abusing instances per platform "
            "rules, but this skill cannot query another tenant's assets "
            "nor promise a takedown time.",
        ],
        "docs": ["cloud_firewall", "sg_guide"],
    },
    "harden-ssh": {
        "title": "SSH / service-port brute-force hardening (five steps)",
        "summary": (
            "Standard hardening checklist from the verified ticket handling "
            "for SSH brute force (thousands of failed connections/week)."
        ),
        "steps": [
            "1. Ban confirmed attacker sources (see topic block-malicious-ip).",
            "2. Restrict the SSH (22) and RDP (3389) inbound source in the "
            "security group to trusted IPs only; remove 0.0.0.0/0 Accept "
            "rules for management ports.",
            "3. Switch to key-pair authentication and disable password "
            "login for SSH; retire weak passwords everywhere.",
            "4. Check Security Center (SAS) console for login/brute-force "
            "alerts and any signs of intrusion AFTER taking a snapshot.",
            "5. Configure an automatic snapshot policy so a clean recovery "
            "point always exists.",
        ],
        "docs": ["os_hardening", "web_hardening", "sg_guide",
                 "create_snapshot"],
    },
    "trace-failed-logins": {
        "title": "Who tried to break in: what can be traced and what cannot",
        "summary": (
            "The Alibaba Cloud console does NOT provide a query for the "
            "source IPs of failed logins. Never promise auto-attribution; "
            "give the two real paths below instead."
        ),
        "steps": [
            "Windows, in-guest: open Event Viewer > Windows Logs > Security "
            "and filter Event ID 4625 (failed logins); the source address "
            "column carries the client IP when auditing is recorded. If "
            "audit policy records no logon failures, enable audit logon "
            "first and observe going forward.",
            "Linux, in-guest: read-only inspection of auth logs (for "
            "example grep -i 'failed password' /var/log/secure or "
            "/var/log/auth.log, plus lastb) and listening sockets "
            "(ss -ltn) - all manual, read-only commands run by the customer.",
            "Cloud side: Security Center (SAS) login-audit pages show "
            "remote-login records where the feature is enabled - a console "
            "manual operation; its API is out of this skill's scope.",
        ],
        "docs": ["lockout_reason"],
    },
    "defense-limits": {
        "title": "What this skill (and the platform console) cannot do",
        "summary": (
            "Say it plainly, then route: customers often expect platform-"
            "side auto-defense or a log query that does not exist."
        ),
        "steps": [
            "No automatic IP blacklisting in security groups (rule-based "
            "deny only; automation requires Cloud Firewall-class products).",
            "No console query for failed-login source IPs (guest event "
            "logs / Security Center are the only sources).",
            "No cross-tenant visibility: attacker IPs owned by other "
            "Alibaba Cloud customers cannot be inspected from here; the "
            "platform disciplines confirmed abusers per its rules.",
            "No bulk takedown against DDoS/CC floods; that is a "
            "Anti-DDoS / WAF / Cloud Firewall scenario, not brute force.",
            "This skill itself is read-only: it never changes security "
            "groups, accounts, passwords, instances or snapshots.",
        ],
        "docs": ["cloud_firewall"],
    },
}
