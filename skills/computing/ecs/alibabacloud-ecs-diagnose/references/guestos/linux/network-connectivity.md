# Linux Network Connectivity Investigation

This is the Linux check subdocument for `network-connectivity`, not an independent domain. Execute only sections selected by the original branch, then return to that step.

## Execution Rules

- Target must be identified by L1 with `OSType=linux`. Reuse [Cloud Assistant Agent](../../cloud-assistant.md) session consent, per-instance probes, and `RunShellScript`. For both-end checks, reuse each instance's consent, OSType, and evidence separately.
- Reuse the original branch's target IP, protocol, port, source, and incident window. Ask only for missing parameters; reuse same-target/direction/window evidence.
- `<…>` placeholders must be replaced, never executed literally. Accept only verified IPs, integer ports 1–65535, valid domains, and account/service identifiers; forbid newlines, quotes, backticks, semicolons, and shell expressions. Account/service names allow letters, digits, `_-.@`, never leading `-`. Paths must be verified absolute paths without `..` components, single-quoted. If special names cannot be represented safely, request user-returned output; do not relax concatenation rules.
- Dispatch only necessary commands with script timeout ≤60 seconds. Missing tools/permissions, uncovered logs, and empty/truncated output mean not checked or pending verification; do not install tools. Retain command errors; final-command success does not erase earlier failures.
- Reaching example row limits means possible truncation. Narrow by actual chain/device if needed; incomplete output cannot rule out faults. Scope logs first; never read passwords/private keys.
- Return to the original domain: **check, evidence summary/sample time, Abnormal / No issues found / Pending verification / Not checked / Not applicable, gaps and next steps**. Current normality does not establish historical normality; no guest anomaly does not exclude platform/path causes.

## Firewall

Condition: actual protocol, direction, endpoint addresses, and ports are known. Determine local INPUT/OUTPUT versus container/forwarded FORWARD path first. Select commands for the active backend; a missing tool does not mean no firewall.

```bash
# iptables: retain policies, ordering, and jumps; use ip6tables -S for IPv6
iptables -S | head -n 200
# nftables: inspect when active; iptables views may not cover native nft rules
nft list ruleset | head -n 200
# firewalld: identify the matched interface/source zone, not just the default zone
firewall-cmd --get-active-zones
firewall-cmd --zone='<verified-zone>' --list-all
```

- Match address family, chain policy, ordering, protocol, port, source/destination subnet, and jumped chains to actual traffic.
- For refused connections, look for matching REJECT; DROP usually causes timeout.
- Confirm effective rules/default policy reject or drop this access based on direction, protocol, addresses, ports, and execution order → root cause 4.
- Record unverified container NAT/forwarding, ipset, dynamic sets, and other filtering components as gaps. A filter-table view or disabled firewalld cannot exclude all local filtering.
- Without confirmed blocking, return to the original step, distinguishing "no anomaly in checked rules" from "rules not fully verified". Do not stop other required platform checks.

## Services and Listeners

Condition: use the client's actual target port and application service name.

```bash
# TCP; use ss -lnup only when the original protocol is UDP
ss -lntp | head -n 100
systemctl is-active '<verified-service>'
# SSH only: verify the distribution's actual sshd / ssh unit
systemctl is-active sshd || systemctl is-active ssh
# SSH only: exit code distinguishes successful silent syntax checks from non-execution
sshd -t
printf 'sshd-test-exit=%s\n' "$?"
```

- Correlate listener ports, bind addresses, IPv4/IPv6, and original path. Loopback behind a local proxy may be intentional; UDP socket existence does not prove UDP reachability.
- Confirm no target listener only after successful commands and complete output. Missing systemd/unit does not prove the application stopped; it may run in a container/another process manager.
- Confirmed stopped service → root cause 5; actual target/listener mismatch → 6. Failed `sshd -t` means configuration/read/host-key issues need verification, not that running sshd stopped. Do not restart services.

## SSH Authentication

Condition: actual account, authentication method, and client error are available. Never request passwords, private keys, or authorized_keys contents.

```bash
# Account, uid/gid, home, and shell only; omit password field
getent passwd '<verified-account>' | cut -d: -f1,3,4,6,7
# -C uses actual connection context; omit host when unknown
sshd -T -C 'user=<account>,addr=<source-IP>,host=<client-hostname>,laddr=<instance-local-IP>,lport=<SSH-port>' | grep -E '^(permitrootlogin|passwordauthentication|pubkeyauthentication|authorizedkeysfile|strictmodes|authenticationmethods|allowusers|denyusers|allowgroups|denygroups) '
# After account/effective settings are known, inspect actual home and AuthorizedKeysFile metadata
stat -c '%a %U %G %n' -- '<home-directory>' '<home-directory/.ssh>' '<actual-authorized_keys-path>'
```

If needed, collect authentication-window logs for the verified unit:

```bash
journalctl -u '<actual-sshd-or-ssh-unit>' --since '<start-time>' --until '<end-time>' -n 50 --no-pager -o short-iso
```

- Resolve `AuthorizedKeysFile` using home and `%h/%u` semantics. Unknown custom key retrieval cannot be assumed to use `.ssh/authorized_keys`. If the service uses an uncovered custom config, default `sshd -T` is not the effective configuration.
- Assess ownership/directory writability with StrictModes and incident logs; modes other than 600/700 are not automatically faults. Failed `getent` may reflect NSS/directory-service failure, not account absence.
- Evaluate only this authentication method: disabled PermitRootLogin is not an error for non-root login; disabled PasswordAuthentication is not an error for key login. Permissions/configuration and errors jointly confirming this login is blocked → root cause 7. Otherwise list PAM, account lock/expiry, ACL/SELinux, and other coverage gaps.

## Addresses and Routes

Condition: original failed target IP and expected egress are known. Examples use IPv4; use `ip -6` for actual IPv6 traffic rather than substituting IPv4 results.

```bash
ip -br addr | head -n 50
ip -4 route get '<actual-target-IP>'
ip -4 rule show | head -n 100
ip -4 route show table all | head -n 150
```

- Compare selected source IP, device, and next hop with actual NAT/EIP/private paths. With multiple interfaces, retain missing cloud associations as gaps; lowest metric alone does not establish correct egress.
- No default route may be valid with a specific/policy route; missing `via` may mean directly connected. Confirmed no usable target route or selected route conflicting with a verified path → root cause 4.
- Route presence does not prove gateway, cloud route, or remote reachability.
- Return route results without independently expanding firewall scans.

## DNS

Condition: resolution fails inside the target instance; inputs are original domain, needed record type, and expected DNS. Query only verified DNS servers permitted to receive that domain; never arbitrarily send private names to public DNS.

```bash
ls -l /etc/resolv.conf
cat /etc/resolv.conf
# Only if resolv.conf points to systemd-resolved stub and the tool exists
resolvectl status | head -n 100
# Use the original domain; match the requested record type where supported.
if command -v nslookup >/dev/null 2>&1; then
    timeout 15 nslookup '<failing-domain>'
    printf 'nslookup_exit=%s\n' "$?"
elif command -v getent >/dev/null 2>&1; then
    timeout 15 getent ahostsv4 '<failing-domain>'
    printf 'getent_exit=%s\n' "$?"
elif command -v python3 >/dev/null 2>&1; then
    timeout 15 python3 -c 'import socket,sys; print(socket.getaddrinfo(sys.argv[1], None))' '<failing-domain>'
    printf 'python_dns_exit=%s\n' "$?"
else
    printf 'DNS_CHECK_NOT_RUN: no installed resolver tool\n'
fi
```

- `getent` and `socket.getaddrinfo` exercise the system resolver path; they are not direct queries to a DNS server. The `ahostsv4` result does not establish IPv6 resolution. If a direct query is needed, query only a verified server allowed to receive the domain, using installed `nslookup`, then immediately record its own exit status. If tooling is missing, mark the check not run; do not install anything.
- Symlinks or `127.0.0.53` are not inherently abnormal; verify the actual network manager/upstream DNS. If `resolvectl` is unavailable, mark upstream unverified; do not rewrite resolv.conf.
- Evaluate default/custom DNS against user expectations and available configuration. Not using `100.100.2.136/138` is not automatically wrong. Use Alibaba Cloud VPC DNS addresses for comparison only when their intended use is confirmed.
- Record timeout, NXDOMAIN, SERVFAIL, and actual answers separately. No ping response from DNS does not establish UDP/TCP 53 failure. Private/different answers may be normal split DNS/CDN behavior.
- Wrong/unreachable actual DNS configuration matching resolution failure → root cause 11. Single-domain failure, failure with both servers, or successful nslookup but application failure retains hosts/NSS/cache/application-resolver gaps; do not directly declare ECS failure.

## Latency and Packet Loss Clues

Condition: source-side probes and window are already available and guest clues need verification. Do not repeat probes/platform checks or execute unreviewed "reproduction commands".

```bash
journalctl -k --since '<start-time>' --until '<end-time>' -n 100 --no-pager -o short-iso
```

Look for incident-window NETDEV WATCHDOG, queue timeout, and driver-error logs.

- Cumulative drops or historical queue alerts are clues only, not proof of this incident's loss. Correlate interface, configuration, traffic, and time; current cumulative counts do not establish historical deltas.
- No clues cannot exclude local/path issues. Return pending directions without forcing an existing root-cause number.
