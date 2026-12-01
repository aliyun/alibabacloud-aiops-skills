"""Constants for the VPN tunnel diagnosis skill.

Everything the entry point needs at runtime lives here: provider product and API
version identifiers, call limits, the User-Agent template, and the triage and
checklist tables. No data files are shipped beside the code, so these tables are
the single source of truth for the script; the prose around them lives in
``references/``.

Endpoints are deliberately not hardcoded: the CLI resolves the regional endpoint
from the account profile and the ``RegionId`` parameter passed on each call.
"""

SKILL_NAME = "alibabacloud-ecs-vpn-tunnel-diagnosis"

# --- provider call plumbing ---------------------------------------------------
ALIYUN_BIN = "aliyun"
ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"

USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session_id}"
USER_AGENT_FLAG = "--user-agent"

CLI_TIMEOUT_SECONDS = 30
STS_TIMEOUT_SECONDS = 20
MAX_ATTEMPTS = 3
RETRY_BACKOFF_BASE_SECONDS = 1.5
MAX_INSTANCE_IDS = 20

# Actions this skill is allowed to call. Anything else is refused.
VERIFIED_ACTIONS = {
    ECS_PRODUCT: (
        "DescribeInstances",
        "DescribeInstancesFullStatus",
        "DescribeCloudAssistantStatus",
    ),
    STS_PRODUCT: ("GetCallerIdentity",),
}

# Literals used when reporting authorization problems.
PERMISSION_ERROR_CODES = (
    "NoPermission",
    "ImplicitDeny",
    "AccessDenied",
    "InvalidSecurityToken",
    "SecurityTokenExpired",
    "MissingSecurityToken",
    "InvalidAccessKeyId",
)

TRANSIENT_ERROR_MARKERS = (
    "Throttling",
    "ThrottlingUser",
    "RequestTimeout",
    "ServiceUnavailable",
    "InternalError",
    "SystemBusy",
)

MINIMAL_POLICY_SNIPPETS = {
    "DescribeInstances": (
        '{"Effect":"Allow","Action":["ecs:DescribeInstances"],'
        '"Resource":"*"}'
    ),
    "DescribeInstancesFullStatus": (
        '{"Effect":"Allow","Action":["ecs:DescribeInstancesFullStatus"],'
        '"Resource":"*"}'
    ),
    "DescribeCloudAssistantStatus": (
        '{"Effect":"Allow","Action":["ecs:DescribeCloudAssistantStatus"],'
        '"Resource":"*"}'
    ),
    "GetCallerIdentity": (
        '{"Effect":"Allow","Action":["sts:GetCallerIdentity"],"Resource":"*"}'
    ),
}

# --- triage vocabulary -------------------------------------------------------
# A hit needs a tunnel element bound to a connectivity symptom.
TUNNEL_TERMS = (
    "vpn", "tunnel", "wireguard", "wg-quick", "openvpn", "tailscale", "zerotier",
    "frp", "frps", "frpc", "l2tp", "ipsec", "ikev2", "ike v2", "gre", "sd-wan", "nat traversal",
    "intranet penetration", "port forwarding", "split tunnel", "global proxy",
    "handshake", "leased line", "site-to-site", "ssl vpn", "tinc", "easytier",
    "n2n", "off-site networking", "multi-site networking",
)

CONNECTIVITY_TERMS = (
    "cannot connect", "can't connect", "cant connect", "connection timed out",
    "operation timed out", "timed out", "timeout", "connection refused",
    "no route to host", "unreachable", "not reachable", "ping", "drops",
    "dropped", "disconnect", "no latest handshake", "no inbound traffic",
    "connection closed", "reset by peer", "broken pipe", "will not start",
    "fails", "unable to access", "cannot access", "not working",
)

# Signals that pull a request out of this symptom axis.
HANDOFF_SIGNALS = {
    "swas_product_mismatch": (
        "simple application server", "swas", "lightweight server",
        "simple server",
    ),
    "remote_connection": (
        "rdp", "remote desktop", "mstsc", "vnc", "unable to connect to the remote computer",
        "account is locked", "account locked", "wrong password", "password is expired",
    ),
    "cross_border_quality": (
        "packet loss", "high latency", "cross-border", "ping.pe", "overseas visitors",
        "slow from china mainland", "international visitors",
    ),
    "log_export": (
        "export connection logs", "access log history", "who connected",
        "audit log export", "connection records",
    ),
    "commercial": (
        "refund", "renew", "price", "quotation", "discount", "coupon",
        "classified protection certificate", "migration between regions",
    ),
}

# Ordering is the routing priority: the first bucket with a signal wins.
HANDOFF_ORDER = (
    "swas_product_mismatch",
    "commercial",
    "log_export",
    "remote_connection",
    "cross_border_quality",
)

CLIENT_SIDE_SIGNALS = (
    "client", "laptop", "my mac", "my phone", "windows pc", "office network",
    "global proxy", "proxy on", "vpn on", "split", "local apps", "intranet apps",
    "egress ip", "exit ip", "after turning on the vpn", "when the vpn is on",
    "workbench works",
)

INTERMITTENT_SIGNALS = (
    "established", "was working", "worked before", "drops after", "intermittent",
    "sometimes", "only outbound", "request reaches", "reply never", "return traffic",
    "no response", "packets visible in tcpdump but", "udp forwarded but",
    "handshake completes then",
)

COMPLIANCE_SIGNALS = (
    "allowed", "compliant", "policy", "prohibited", "traffic penetration position",
    "official alternative", "recommended product", "can i build", "is it permitted",
    "which product should i use",
)

SERVER_SIDE_SIGNALS = (
    "server", "ecs", "instance", "deployed", "self-hosted", "self hosted",
    "listen", "listener", "frps", "wg-quick", "openvpn server",
)

SUB_SCENARIOS = {
    "S1": "Tunnel endpoint on ECS will not connect or never completes a handshake",
    "S2": "Tunnel establishes then loses return traffic, or penetration-shaped traffic is blocked",
    "S3": "Customer-side VPN or proxy client breaks access to the ECS service",
    "S4": "Compliance position and official alternatives for tunnel or penetration networking",
    "S5": "Tunnel wording present but the real symptom belongs to another axis",
}

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_BLOCKED = "BLOCKED"

# --- per-protocol knowledge --------------------------------------------------
# Each command list is guidance for a human to run and paste back: this skill
# never executes anything inside the instance.
TUNNEL_PROFILES = {
    "wireguard": {
        "label": "WireGuard (wg / wg-quick)",
        "transport": "UDP",
        "typical_ports": ("51820",),
        "priority_checks": (
            "Peer handshake: 'wg show' must report a recent 'latest handshake'. "
            "No handshake means keys, ports or the return path, not the client app.",
            "Return destination: the reply must be addressed to the client's public "
            "address and port. A reply aimed at a private address is the defect; that "
            "is usually policy routing or NAT on the instance, not the cloud network.",
            "Source/destination check on the serving network interface when the "
            "instance forwards traffic for other addresses.",
            "Clock skew between peers invalidates handshake timing.",
        ),
        "guest_commands": (
            "wg show",
            "wg show wg0 latest-handshakes",
            "ip -o addr show",
            "ip route show table all",
            "ip rule show",
            "ss -ulnp 'sport = :51820'",
            "iptables -S",
            "nft list ruleset",
            "timedatectl status",
            "systemctl is-enabled wg-quick@wg0",
        ),
    },
    "openvpn": {
        "label": "OpenVPN",
        "transport": "UDP or TCP",
        "typical_ports": ("1194", "443"),
        "priority_checks": (
            "Tunnel addressing: both ends of the point-to-point link must be up; "
            "'ping' between tunnel addresses failing while the outer connection is "
            "healthy points at routing or client-iroute, not at the port.",
            "Pushed routes and client-to-client settings decide whether tunnel-side "
            "addresses can reach each other at all.",
            "In-guest firewall on the tunnel port and on the tun interface.",
            "Certificate and key expiry, plus cipher or negotiation mismatch, "
            "surfaces in the server log before any packet flows.",
        ),
        "guest_commands": (
            "ip -o addr show dev tun0",
            "ip route show table all",
            "iptables -S",
            "nft list ruleset",
            "cat /etc/openvpn/server/*.conf",
            "ss -tulnp",
            "journalctl -u openvpn-server@server --no-pager -n 200",
            "tail -n 200 /var/log/openvpn/server.log",
            "sysctl net.ipv4.ip_forward",
        ),
    },
    "tailscale": {
        "label": "Tailscale",
        "transport": "UDP with DERP fallback",
        "typical_ports": ("41641",),
        "priority_checks": (
            "Virtual addresses in the 100.64.0.0/10 range are carrier-grade NAT "
            "space: they are reachable only while the local client is up, so a "
            "timeout to such an address is a tunnel-state finding, not an ECS "
            "network fault.",
            "State of the local and remote nodes, and whether the link is a direct "
            "one or relayed.",
            "Whether the target port is actually served on the node, and by which "
            "address family.",
            "Subnet route advertisement and forwarding on the node that is supposed "
            "to serve the LAN.",
        ),
        "guest_commands": (
            "tailscale status",
            "tailscale status --peers=true",
            "tailscale ip -4",
            "ip -o addr show",
            "ip route show table all",
            "ss -tlnp",
            "systemctl is-active tailscaled",
            "journalctl -u tailscaled --no-pager -n 200",
        ),
    },
    "zerotier": {
        "label": "ZeroTier",
        "transport": "UDP",
        "typical_ports": ("9993",),
        "priority_checks": (
            "Managed-address assignment and whether the member is authorized on the "
            "network.",
            "Physical-path reachability to the planet or controller endpoints.",
            "Route and firewall state on the managed interface.",
        ),
        "guest_commands": (
            "zerotier-cli info",
            "zerotier-cli listnetworks",
            "zerotier-cli peers",
            "ip -o addr show",
            "ip route show table all",
            "systemctl is-active zerotier-one",
        ),
    },
    "frp": {
        "label": "frp (frps server / frpc client)",
        "transport": "TCP control channel plus forwarded ports",
        "typical_ports": ("7000", "7500"),
        "priority_checks": (
            "Reachability of the bind port from outside, tested from a network the "
            "instance is not on.",
            "Whether the service is only listening on a loopback or private address.",
            "In-guest firewall rules that accept the bind and forwarded ports.",
            "Whether an auto-start unit re-creates the tunnel at boot; disabling it "
            "is a configuration change and needs a snapshot first.",
        ),
        "guest_commands": (
            "ss -tulpn",
            "ps -ef | grep -v grep | grep frps",
            "cat /etc/frp/frps.toml",
            "systemctl is-enabled frps",
            "systemctl is-active frps",
            "iptables -S",
            "nft list ruleset",
            "journalctl -u frps --no-pager -n 200",
        ),
    },
    "l2tp-ipsec": {
        "label": "L2TP / IPsec",
        "transport": "UDP plus ESP",
        "typical_ports": ("500", "4500", "1701"),
        "priority_checks": (
            "Encapsulation: L2TP over IPsec needs UDP 500 and 4500 plus ESP; a "
            "pure-L2TP path additionally needs protocol 47 (GRE). Some platform "
            "or carrier paths do not carry ESP or GRE at all, which is a statement "
            "to verify with the provider, not a conclusion to assert.",
            "NAT traversal: a client behind NAT must be reachable through UDP 4500.",
            "Forwarding and in-guest firewall on the tunnel interface.",
            "Service log for proposal or pre-shared-key mismatch.",
        ),
        "guest_commands": (
            "ip -o addr show",
            "ip route show table all",
            "iptables -t nat -S",
            "nft list ruleset",
            "ss -ulnp",
            "systemctl is-active xl2tpd",
            "systemctl is-active ipsec",
            "ipsec statusall",
            "journalctl -u xl2tpd -u ipsec --no-pager -n 200",
            "cat /proc/sys/net/ipv4/ip_forward",
        ),
    },
    "ikev2": {
        "label": "IKEv2 / IPsec (strongSwan charon)",
        "transport": "UDP 500 (IKE) plus NAT-T UDP 4500 and ESP",
        "typical_ports": ("500", "4500"),
        "priority_checks": (
            "IKE_SA then CHILD_SA establishment: UDP 500 must be reachable both "
            "ways, and a client behind NAT additionally needs UDP 4500 (NAT-T). "
            "Unlike L2TP/IPsec there is no UDP 1701 and no GRE/protocol 47 on the "
            "IKEv2 data path, so a probe aimed at those is the wrong test.",
            "ESP (IP protocol 50) carries the traffic; NAT-T wraps it in UDP 4500, "
            "so a path that drops raw ESP yet forwards UDP 4500 can still work - a "
            "raw-ESP-only failure is not by itself a conclusion.",
            "Authentication is the commonest road-warrior fault: a certificate or "
            "EAP mismatch stops the CHILD_SA even after the IKE_SA establishes, so "
            "read the charon log for the exact authentication or proposal error.",
            "Traffic-selector mismatch: the SA may establish yet carry the wrong "
            "subnet, so confirm the negotiated TS against the intended endpoints.",
        ),
        "guest_commands": (
            "ip -o addr show",
            "ip route show table all",
            "iptables -t nat -S",
            "ss -ulnp",
            "systemctl is-active strongswan",
            "ipsec statusall",
            "journalctl -u strongswan --no-pager -n 200",
            "cat /proc/sys/net/ipv4/ip_forward",
        ),
    },
    "vpn-gateway": {
        "label": "Official SSL/IPsec VPN gateway or leased line access",
        "transport": "IPsec or SSL",
        "typical_ports": ("500", "4500"),
        "priority_checks": (
            "Whether the intended path is an officially supported gateway or private "
            "network route rather than a self-hosted tunnel on the instance.",
            "Route tables and security rules on the gateway side.",
            "Whether the client is authenticated and has obtained an address pool "
            "address.",
            "Whether the destination network is advertised to the gateway.",
        ),
        "guest_commands": (
            "ip -o addr show",
            "ip route show table all",
            "ss -ulnp",
        ),
    },
    "unknown": {
        "label": "Unspecified tunnel product",
        "transport": "unknown",
        "typical_ports": (),
        "priority_checks": (
            "Identify the product, transport protocol and port before any reading is "
            "interpreted.",
            "Confirm which side fails: the endpoint on ECS, the tunnel path, or the "
            "client-side tunnel.",
            "Capture one concrete error string from the client; a symptom word alone "
            "does not localize the fault.",
        ),
        "guest_commands": (
            "ip -o addr show",
            "ip route show table all",
            "ss -tulpn",
            "iptables -S",
            "nft list ruleset",
        ),
    },
}

PROFILE_ALIASES = {
    "wg": "wireguard",
    "wg-quick": "wireguard",
    "wireguard": "wireguard",
    "openvpn": "openvpn",
    "open vpn": "openvpn",
    "tailscale": "tailscale",
    "tsnet": "tailscale",
    "zerotier": "zerotier",
    "zt": "zerotier",
    "frp": "frp",
    "frps": "frp",
    "frpc": "frp",
    "l2tp": "l2tp-ipsec",
    "ipsec": "l2tp-ipsec",
    "strongswan": "l2tp-ipsec",
    "charon": "l2tp-ipsec",
    "ikev2": "ikev2",
    "ike v2": "ikev2",
    "vpn gateway": "vpn-gateway",
    "ssl vpn": "vpn-gateway",
    "leased line": "vpn-gateway",
}

# --- guidance text -----------------------------------------------------------
GATE_SCRIPT = (
    "Before anything is run inside the instance, say what will be executed, which "
    "account and host it touches, that the commands only read state, and what would "
    "be irreversible. Then wait for an explicit yes. That yes covers the single "
    "listed execution only."
)
SNAPSHOT_GATE_SCRIPT = (
    "Guidance that changes configuration, restarts a service or removes anything "
    "requires a snapshot of the target disk taken first. Pure state inspection does "
    "not."
)
DEGRADED_FALLBACK_SCRIPT = (
    "If the agent is absent or confirmation is not given, do not approximate the "
    "reading. Name the missing reading, and ask for the command output to be pasted "
    "back."
)

SELF_CAUSE_FACTORS = (
    "security group does not admit the client's real egress address",
    "in-guest firewall blocks the tunnel port",
    "tunnel daemon not running or listening on the wrong address",
    "stale route or missing return path on the instance",
    "client-side tunnel rewrites the local default route",
)

CLOUD_SIDE_FACTORS = (
    "instance state and scheduled system events",
    "in-guest agent reachability",
)

EXTERNAL_FACTORS = (
    "carrier or cross-border path that blocks or reshapes tunnel traffic",
    "platform traffic-management position",
)
