"""Constants for the ECS OS basic configuration check skill.

Everything the skill knows (API whitelist, guest command whitelist, repository and
NTP baselines, refusal patterns, handoff signatures, documentation links) lives here
as code constants. Data files are not allowed under ``scripts/``.

Facts are transcribed from the skill reference documents in ``references/``; when a
value is only supported by a ticket summary rather than a captured reading, the
adjacent note says so.
"""

SKILL_NAME = "alibabacloud-ecs-os-basic-config-check"

# ---------------------------------------------------------------------------
# Observability: user agent attached to every CLI call of one run.
# ---------------------------------------------------------------------------
UA_PREFIX = "AlibabaCloud-Agent-Skills"
UA_TEMPLATE = "{prefix}/{skill}/{session_id}"

# ---------------------------------------------------------------------------
# Product / API coordinates actually used by this skill.
# ---------------------------------------------------------------------------
ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"
# Plugin-mode sub-command form for the STS call (lowercase with hyphens).
STS_CALLER_IDENTITY_SUBCOMMAND = "GetCallerIdentity"
STS_CALLER_IDENTITY_ACTION = "GetCallerIdentity"

# (product, action) pairs this skill may call. Anything else is out of contract.
API_WHITELIST = frozenset(
    {
        ("ecs", "DescribeInstances"),
        ("ecs", "DescribeInstanceStatus"),
        ("ecs", "DescribeAvailableResource"),
        ("ecs", "RunCommand"),
        ("ecs", "DescribeInvocations"),
        ("sts", "GetCallerIdentity"),
    }
)

# Actions that are not classed as queries: they create an in-guest execution request
# and therefore require the confirmation gate.
CONFIRMATION_GATED_ACTIONS = frozenset({("ecs", "RunCommand")})

# ---------------------------------------------------------------------------
# Limits and timeouts (seconds).
# ---------------------------------------------------------------------------
CLI_TIMEOUT_SECONDS = 30
STS_TIMEOUT_SECONDS = 20
RUN_COMMAND_TIMEOUT_SECONDS = 45
INVOCATION_POLL_INTERVAL_SECONDS = 3
INVOCATION_MAX_POLLS = 20
MAX_INSTANCES = 20
MAX_PARAM_LENGTH = 300
GUEST_COMMAND_TIMEOUT_SECONDS = 60
RETRY_MAX_ATTEMPTS = 3
RETRY_BACKOFF_BASE_SECONDS = 1.5

# CLI error codes worth retrying with backoff.
TRANSIENT_ERROR_CODES = frozenset(
    {
        "Throttling",
        "Throttling.User",
        "Throttling.System",
        "InternalError",
        "ServiceUnavailable",
        "RequestTimeout",
        "SystemBusy",
    }
)

# Authorization failures this skill recognises and reports verbatim.
AUTH_ERROR_CODES = ("NoPermission", "ImplicitDeny")

# ---------------------------------------------------------------------------
# Guest command whitelist.
#   platform : linux | windows | any
#   external : the command sends a request to a host outside the instance
#   param    : the single %PARAM% placeholder of the command, when it has one
#   why      : what the reading is used for, shown in the confirmation message
# A command is one single line, never a chain, so that one confirmation covers exactly
# one action. ``%PARAM%`` is used instead of braces so that curl write-out formats such
# as %{http_code} can never be mistaken for a placeholder.
# ---------------------------------------------------------------------------
GUEST_COMMANDS = {
    # ---- distribution facts -------------------------------------------------
    "os-release": {
        "platform": "linux",
        "command": "cat /etc/os-release",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Distribution and version, to test end-of-life and repository generation match.",
    },
    "architecture": {
        "platform": "linux",
        "command": "uname -m",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "CPU architecture, to test the repository path architecture.",
    },
    "kernel-version": {
        "platform": "linux",
        "command": "uname -r",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Kernel release string, used only to correlate a boot failure handoff.",
    },
    # ---- repository state ---------------------------------------------------
    "repolist-yum": {
        "platform": "linux",
        "command": "yum repolist -v",
        "external": True,
        "param": None,
        "axis": ("repo",),
        "why": "Effective repository ids and baseurl values, the primary source reading.",
    },
    "repolist-dnf": {
        "platform": "linux",
        "command": "dnf repolist -v",
        "external": True,
        "param": None,
        "axis": ("repo",),
        "why": "Effective repository ids and baseurl values on dnf-based images.",
    },
    "repo-dir": {
        "platform": "linux",
        "command": "ls /etc/yum.repos.d",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Which repository definition files exist.",
    },
    "repo-file": {
        "platform": "linux",
        "command": "cat /etc/yum.repos.d/%PARAM%",
        "external": False,
        "param": "file",
        "axis": ("repo",),
        "why": "baseurl, metalink or mirrorlist value of one repository definition file.",
    },
    "apt-sources-list": {
        "platform": "linux",
        "command": "cat /etc/apt/sources.list",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Effective Debian or Ubuntu source lines.",
    },
    "apt-sources-dir": {
        "platform": "linux",
        "command": "ls /etc/apt/sources.list.d",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Additional source definition files on Debian or Ubuntu.",
    },
    "apt-source-file": {
        "platform": "linux",
        "command": "cat /etc/apt/sources.list.d/%PARAM%",
        "external": False,
        "param": "file",
        "axis": ("repo",),
        "why": "Source lines of one additional definition file.",
    },
    "apt-policy": {
        "platform": "linux",
        "command": "apt-cache policy",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Which URIs apt is actually consulting and at what priority.",
    },
    "apt-config-dump": {
        "platform": "linux",
        "command": "apt-config dump",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Configured apt host, proxy and directory values.",
    },
    "apt-hold-state": {
        "platform": "linux",
        "command": "apt-mark showhold",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Packages pinned back by the image, which is not a source outage.",
    },
    "rpm-provider-yum": {
        "platform": "linux",
        "command": "rpm -q --whatprovides yum",
        "external": False,
        "param": None,
        "axis": ("repo",),
        "why": "Whether the package manager binary itself is intact.",
    },
    # ---- layered reachability ---------------------------------------------
    "resolve-host": {
        "platform": "linux",
        "command": "getent hosts %PARAM%",
        "external": True,
        "param": "host",
        "axis": ("repo", "time"),
        "why": "Layer 1, name resolution of the source or time server.",
    },
    "http-probe": {
        "platform": "linux",
        "command": "curl -sS -o /dev/null -w '%{http_code} %{time_total}' %PARAM%",
        "external": True,
        "param": "url",
        "axis": ("repo",),
        "why": "Layers 2 to 4, HTTP status and total time for one repository URL.",
    },
    "http-probe-verbose": {
        "platform": "linux",
        "command": "curl -v --max-time 15 %PARAM%",
        "external": True,
        "param": "url",
        "axis": ("repo",),
        "why": "Where the handshake stops: connect, TLS, or response.",
    },
    # ---- local gateway ------------------------------------------------------
    "firewall-iptables": {
        "platform": "linux",
        "command": "iptables -L -n",
        "external": False,
        "param": None,
        "axis": ("repo", "time"),
        "why": "Local filter rules, a different layer from cloud security groups.",
    },
    "firewall-ufw": {
        "platform": "linux",
        "command": "ufw status",
        "external": False,
        "param": None,
        "axis": ("time", "repo"),
        "why": "Ubuntu front-end state, often reported as inactive.",
    },
    "firewall-nft": {
        "platform": "linux",
        "command": "nft list ruleset",
        "external": False,
        "param": None,
        "axis": ("time", "repo"),
        "why": "Rule set when the distribution uses nftables as the back end.",
    },
    "listen-udp-123": {
        "platform": "linux",
        "command": "ss -ulpn",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Whether a time daemon listens on UDP port 123, for a self-hosted server.",
    },
    # ---- time and timezone --------------------------------------------------
    "clock-now": {
        "platform": "linux",
        "command": "date",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Current clock and timezone as the guest sees them.",
    },
    "timedate-status": {
        "platform": "linux",
        "command": "timedatectl status",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Synchronisation state, NTP capability and timezone in one reading.",
    },
    "chrony-sources": {
        "platform": "linux",
        "command": "chronyc sources",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Configured sources and which of them answered.",
    },
    "chrony-tracking": {
        "platform": "linux",
        "command": "chronyc tracking",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Current offset, and whether the reference is reachable.",
    },
    "chrony-conf": {
        "platform": "linux",
        "command": "cat /etc/chrony.conf",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Configured server list, iburst and poll bounds.",
    },
    "chrony-conf-debian": {
        "platform": "linux",
        "command": "cat /etc/chrony/chrony.conf",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Configured server list on Debian and Ubuntu packaging.",
    },
    "ntp-peers": {
        "platform": "linux",
        "command": "ntpq -p",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Peer table when the image ships ntpd instead of chrony.",
    },
    "ntp-query": {
        "platform": "linux",
        "command": "ntpdate -q %PARAM%",
        "external": True,
        "param": "host",
        "axis": ("time",),
        "why": "Query-only offset test against one server; -q means the clock is not set.",
    },
    "service-active-chronyd": {
        "platform": "linux",
        "command": "systemctl is-active chronyd",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "State of the chrony daemon, no start or stop involved.",
    },
    "service-active-timesyncd": {
        "platform": "linux",
        "command": "systemctl is-active systemd-timesyncd",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "State of the systemd synchroniser, the implementation that owns set-ntp.",
    },
    "service-enabled-chronyd": {
        "platform": "linux",
        "command": "systemctl is-enabled chronyd",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Whether chrony comes back after a reboot.",
    },
    "resolver-config": {
        "platform": "linux",
        "command": "cat /etc/resolv.conf",
        "external": False,
        "param": None,
        "axis": ("repo", "time"),
        "why": "Name server in use, needed to judge a resolution failure.",
    },
    # ---- Windows ------------------------------------------------------------
    "win-clock": {
        "platform": "windows",
        "command": "Get-Date",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Current clock as the instance sees it.",
    },
    "win-timezone": {
        "platform": "windows",
        "command": "Get-TimeZone",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Configured timezone identifier and base offset.",
    },
    "win-w32tm-status": {
        "platform": "windows",
        "command": "w32tm /query /status",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Time source, Stratum, and last successful sync.",
    },
    "win-w32tm-peers": {
        "platform": "windows",
        "command": "w32tm /query /peers",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "Configured upstream peers.",
    },
    "win-service-w32time": {
        "platform": "windows",
        "command": "Get-Service -Name W32Time",
        "external": False,
        "param": None,
        "axis": ("time",),
        "why": "State of the Windows time service.",
    },
}

# Placeholder validation. A parameter is interpolated only after matching its pattern,
# and no pattern allows a shell metacharacter or a path separator.
PARAM_PATTERNS = {
    "file": r"^[A-Za-z0-9._+-]{1,80}$",
    "host": r"^[A-Za-z0-9._-]{1,253}$",
    "url": r"^https?://[A-Za-z0-9._~:/?#@!$&*+,;=%-]{1,300}$",
}

# Commands must never contain these, whatever the whitelist says. Checked against the
# fully composed guest command as a second, independent gate.
REFUSAL_PATTERNS = (
    r"\bdate\s+-s\b",
    r"\btimedatectl\s+set-(time|timezone|ntp)\b",
    r"\bhwclock\b",
    r"\bntpdate\s+(?!-q)",
    r"\bchronyc\s+(makestep|add|forcestep|allow|delete)\b",
    r"\bw32tm\s+/(config|resync|register|unregister)\b",
    r"\bsystemctl\s+(start|stop|restart|reload|enable|disable|mask|unmask|set-default)\b",
    r"\b(yum|dnf)\s+(install|update|upgrade|makecache|clean|remove|swap|downgrade)\b",
    r"\bapt(-get)?\s+(install|update|upgrade|remove|purge|autoremove|add-repository)\b",
    r"\badd-apt-repository\b",
    r"\bapt-mark\s+(hold|unhold)\b",
    r"\bservice\s+\S+\s+(start|stop|restart|reload)\b",
    r"\b(?:rm|mv|cp|tee|truncate|dd|mkfs\S*|fsck|parted|fdisk|growpart|resize2fs)\b",
    r"\b(shutdown|reboot|halt|poweroff|init)\b",
    r"\b(sed|awk)\b.*-i",
    r"\bchattr\b",
    r"\buser(add|mod|del)\b",
    r"\bpasswd\b",
    r"(^|[^<])>{1,}\s*\S",
)

# ---------------------------------------------------------------------------
# Repository baselines (see references/repos-baseline.md).
# ---------------------------------------------------------------------------
MIRROR_INTERNAL = "mirrors.cloud.aliyuncs.com"
MIRROR_PUBLIC = "mirrors.aliyun.com"
MIRROR_HOSTS = {
    MIRROR_INTERNAL: "internal",
    MIRROR_PUBLIC: "public",
    "mirrors.aliyuncs.com": "public-legacy",
}
UPSTREAM_REPO_HOSTS = (
    "mirrorlist.centos.org",
    "mirrors.fedoraproject.org",
    "vault.centos.org",
    "deb.debian.org",
    "archive.debian.org",
    "security.ubuntu.com",
    "archive.ubuntu.com",
    "ppa.launchpad.net",
    "download.rockylinux.org",
    "dl.fedoraproject.org",
    "repo.maven.apache.org",
    "registry.npmjs.org",
)

# End-of-life facts used for the first branch of the repository axis. The date column
# records what the skill states; anything not listed is reported as unknown rather
# than guessed.
END_OF_LIFE_RULES = (
    {
        "match": ("centos", "7"),
        "status": "end-of-life",
        "note": "CentOS 7 support ended 2024-06-30; mirrorlist.centos.org no longer resolves, "
                "so a repository pointing at it fails during name resolution. The archival "
                "repository layout is documented in the software-repositories help topic.",
    },
    {
        "match": ("centos", "8"),
        "status": "end-of-life",
        "note": "CentOS 8 reached end of life before 8.4-era content moved to the archival "
                "layout; a centos8 baseurl on the public mirror returns an error rather than "
                "repomd.xml.",
    },
    {
        "match": ("rhel", "7"),
        "status": "check-upstream",
        "note": "Red Hat Enterprise Linux 7 lifecycle must be confirmed with the distribution; "
                "this skill only reports the configured repository generation.",
    },
)

# Distribution names that are not the EL family, used to catch a repository path that
# mixes generations (for example an el8 third-party path on Alibaba Cloud Linux 3).
FAMILY_BY_ID = {
    "alinux": "alinux",
    "aliyun": "alinux",
    "anolis": "el",
    "centos": "el",
    "rhel": "el",
    "rocky": "el",
    "almalinux": "el",
    "fedora": "fedora",
    "debian": "debian",
    "ubuntu": "ubuntu",
    "opensuse": "suse",
    "sles": "suse",
}

# ---------------------------------------------------------------------------
# Time baselines (see references/ntp-and-timezone.md).
# ---------------------------------------------------------------------------
NTP_HOST_FAMILIES = {
    "internal": "ntp*.cloud.aliyuncs.com",
    "public": "ntp*.aliyun.com",
    "pool": "pool.ntp.org",
}
NTP_PORT = 123
NTP_PROTOCOL = "UDP"
# Offset above which the skill stops calling the drift tolerable, in seconds.
TIME_OFFSET_REPORT_SECONDS = 1.0
# The default timezone the Chinese mainland console expects for these tickets; the
# skill reports the reading and never changes it.
EXPECTED_TIMEZONE_CN = "Asia/Shanghai"

TIME_IMPLEMENTATIONS = ("chronyd", "ntpd", "systemd-timesyncd", "w32time", "none")

# Error text recognised in captured output, mapped to the conclusion it supports.
# Every pattern here was observed in the ticket corpus of this tier; see the
# evidence level column of the reference documents.
REPO_SIGNAL_PATTERNS = (
    ("name-resolution-failure", r"Could not resolve host|Name or service not known|Temporary failure in name resolution"),
    ("repository-metadata-missing", r"repomd.xml|Cannot prepare internal mirrorlist|Failed to download.*repomd"),
    ("http-not-found", r"\b404\b|Not Found"),
    ("connection-refused-or-reset", r"Connection refused|Connection reset by peer|Empty reply from server"),
    ("connection-timeout", r"Connection timed out|Operation timed out|timed out after"),
    ("tls-handshake-failure", r"SSL|TLS|certificate|handshake"),
    ("package-held", r"hold|held back"),
    ("no-package-available", r"No package .* available|Unable to locate package"),
)

TIME_SIGNAL_PATTERNS = (
    ("ntp-unsupported-by-implementation", r"NTP not supported"),
    ("no-time-service", r"Network time on: no|NTP enabled: no|synchronized: no|System clock not synchronized"),
    ("daemon-not-running", r"inactive|failed|deactivated"),
    ("no-server-response", r"No server suitable for synchronization|no peer|^\s*x\s|SPAN"),
    ("firewall-inactive", r"Status:\s*inactive"),
)

# ---------------------------------------------------------------------------
# Handoff signatures (see references/handoff-matrix.md).
# ---------------------------------------------------------------------------
HANDOFF_SIGNATURES = (
    ("boot-failure", r"GRUB|BIOS|cannot boot|stuck.*(booting|starting)|Kernel panic|emergency mode|fstab",
     "alibabacloud-ecs-instance-state-diagnosis"),
    ("disk-capacity", r"No space left on device|inode|disk full",
     "the disk capacity skill for this batch"),
    ("disk-io", r"IOPS|BPS|io util|iowait|frozen|unresponsive",
     "alibabacloud-ecs-disk-io-diagnosis"),
    ("disk-expand", r"expand|resize|partition.*not.*(grown|applied)",
     "alibabacloud-ecs-disk-expand-diagnosis"),
    ("certificate", r"certificate has expired|certbot|acme|letsencrypt|ERR_CERT",
     "the certificate channel, manually"),
    ("filing", r"beian|ICP|filing", "the ICP filing process at https://beian.aliyun.com/"),
    ("deep-os-troubleshooting", r"tcpdump|packet capture|kernel|driver|origin",
     "alibabacloud-ecs-linux-os-troubleshooting"),
    ("security-incident", r"virus|malware|trojan|ransomware", "security incident response, manually"),
    ("commercial", r"refund|order|purchase|instance type.*not.*(sold|available)", "commercial support"),
    ("instance-type-sale", r"FPGA|Vivado|invit|dedicated resource", "commercial support"),
)

# Documentation links confirmed by this round's help search (references/* point at the
# same list; links not on this list are marked as unverified in the reference files).
DOC_LINKS = {
    "software-repositories": "https://help.aliyun.com/zh/ecs/user-guide/manage-and-use-linux-software-repositories.md",
    "system-time-jump-drills": "https://help.aliyun.com/zh/ecs/user-guide/system-time-jump-drills.md",
    "security-group-guide": "https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md",
    "instance-overview": "https://help.aliyun.com/zh/ecs/user-guide/overview-52.md",
    "regions-and-zones": "https://help.aliyun.com/zh/ecs/user-guide/regions-and-zones.md",
    "product-features": "https://help.aliyun.com/zh/ecs/user-guide/product-function-custom-node-ecs-normal.md",
}

# Referenced inside ticket dialogue but not confirmed by this round's help search.
# The report marks these as "verify before quoting".
DOC_LINKS_UNVERIFIED = {
    "alibaba-cloud-ntp-servers": "https://help.aliyun.com/zh/ecs/user-guide/alibaba-cloud-ntp-server/",
}

CONSOLE_ENTRY = "https://ecs.console.aliyun.com/"

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"
