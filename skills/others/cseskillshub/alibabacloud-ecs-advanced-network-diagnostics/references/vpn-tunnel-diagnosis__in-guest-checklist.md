# In-guest verification checklist

Every command here only observes state: it lists interfaces, routes, listeners, rules, service
status and log lines. None of them is executed by this skill. They are printed for the customer or
the handling engineer to run and paste back.

## The gate before anything runs

1. Say what will be executed, on which host, and for which reading.
2. State that the commands do not modify anything, and name any step in the plan that would.
3. Get an explicit yes for that one execution. A yes for one command is not a yes for the list.
4. Anything that changes configuration, restarts a service, disables auto-start or removes data
   needs a disk snapshot of the target first. Pure state inspection does not.
5. Destructive operations are never automated here and never offered as a one-line suggestion;
   they are described with their impact and left to a human decision.
6. If a reading cannot be obtained, name the missing reading and degrade. Do not approximate it.

## Common core (any protocol)

| Reading | Command |
| --- | --- |
| Addresses on every interface, including tunnel interfaces | `ip -o addr show` |
| Main, policy and per-table routes | `ip route show table all` and `ip rule show` |
| Which ports are listening, on which address, in which process | `ss -tulpn` |
| Packet filter rules as configured, listed not modified | `iptables -S` and `nft list ruleset` |
| Whether forwarding is on | `sysctl net.ipv4.ip_forward` |
| Service installed, started, and its recent log | `systemctl is-enabled <unit>`, `systemctl is-active <unit>`, `journalctl -u <unit> --no-pager -n 200` |
| Clock discipline | `timedatectl status` |

Read the reply destination whenever the failure is "request arrives, reply leaves, client gets
nothing". If the destination is not the peer's real address, that is the defect, and the next
thing to read is `ip rule show` and the NAT tables - not the cloud network.

## WireGuard

`wg show`, `wg show wg0 latest-handshakes`, then the common core with the UDP port filtered
(`ss -ulnp 'sport = :51820'`). No `latest handshake` value narrows the cause to keys, port
admission or the return path. Where the instance forwards traffic for other addresses, review the
elastic network interface source-or-destination check for the serving interface:
`https://help.aliyun.com/zh/ecs/user-guide/source-and-destination-check.md`.

## OpenVPN

`ip -o addr show dev tun0`, `cat /etc/openvpn/server/*.conf`, plus the common core and the service
log. Distinguish "control channel up, tunnel addresses cannot reach each other" (pushed routes,
client-to-client, in-guest firewall) from "handshake never completes" (certificate or cipher
mismatch, usually visible in the log before any packet flows).

## Tailscale

`tailscale status`, `tailscale status --peers=true`, `tailscale ip -4`, `systemctl is-active
tailscaled`, `journalctl -u tailscaled --no-pager -n 200`. Addresses in `100.64.0.0/10` are only
meaningful while the client is up, so a timeout to such an address is a tunnel-state finding.

## ZeroTier

`zerotier-cli info`, `zerotier-cli listnetworks`, `zerotier-cli peers`, plus the common core.
Check whether the member is authorized on the network and what managed address it was given.

## frp

`ps -ef | grep -v grep | grep frps`, `ss -tulpn`, `cat /etc/frp/frps.toml`,
`systemctl is-enabled frps`, `systemctl is-active frps`, `journalctl -u frps --no-pager -n 200`,
plus the firewall rules. Test the bind port from a network the instance is not on. Disabling an
auto-start unit is a configuration change: snapshot first, human executes.

## L2TP / IPsec

`ipsec statusall`, `systemctl is-active ipsec`, `systemctl is-active xl2tpd`,
`iptables -t nat -S`, `cat /proc/sys/net/ipv4/ip_forward`, plus routes and listeners. Expect UDP
500 and 4500 and ESP; a pure-L2TP path additionally needs protocol 47. Paths that do not carry ESP
or GRE are a provider question to raise, not a conclusion to assert.

## IKEv2 / IPsec (strongSwan charon)

`ipsec statusall`, `systemctl is-active strongswan`, `journalctl -u strongswan --no-pager -n 200`,
`ip -o addr show`, `ip route show table all`, `iptables -t nat -S`, `ss -ulnp`,
`cat /proc/sys/net/ipv4/ip_forward`. Pure IKEv2 expects only UDP 500 (IKE) and 4500 (NAT-T) plus
ESP - there is no UDP 1701 and no GRE/protocol 47 on this path, so probing those is the wrong test
and would misreport an IKEv2 fault as an L2TP one. Most road-warrior failures are a certificate or
EAP authentication error that stops the CHILD_SA after the IKE_SA establishes; read the charon log
for the exact authentication or traffic-selector mismatch before concluding.

## Windows instances

The Linux set above does not apply. Use the native state queries: `Get-NetIPConfiguration`,
`Get-NetRoute`, `Get-NetUDPEndpoint`, `Get-NetTCPConnection`, `Get-Service`,
`Get-NetFirewallRule` with the listing switch only, and `w32tm /query /status` for time
discipline. Where an equivalent reading does not exist on that platform, say so in the report
instead of substituting a Linux-shaped conclusion.

## Reading the paste-back

Tie each returned line to the hypothesis it supports or kills, and quote the returned line. If a
line the diagnosis depends on is absent from the paste, say which one is missing rather than
inferring its content.
