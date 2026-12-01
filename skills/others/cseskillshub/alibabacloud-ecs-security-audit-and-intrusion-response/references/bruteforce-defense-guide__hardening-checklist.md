# Brute-Force Hardening Checklist (manual, ticket-verified wording)

Every item is performed by the customer in the ECS console, inside the guest
OS, or in another product's console. This skill only reads evidence and
lists what to change; it applies nothing.

## Five-step hardening (verified handling for SSH brute force, e.g. thousands
of failed connections per week against port 22)

1. Block the confirmed attacker sources — see
   references/bruteforce-defense-guide__block-and-exposure.md for the security-group deny-rule entry
   and the honest limits (no automatic blacklisting).
2. Restrict the logon-source of management ports: security group inbound
   rules for 22 (SSH) and 3389 (RDP) allow ONLY trusted client public IPs;
   remove or narrow every `0.0.0.0/0` Accept rule those ports match. Entry
   guide (5-minute security-group guide):
   https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md
3. Strengthen authentication: switch SSH to key-pair logon and disable
   password authentication; retire weak passwords on every account; never
   leave self-built services (MySQL 3306, Redis 6379, MongoDB 27017, SQL
   Server 1433, WinRM 5985/5986, FTP 21, Telnet 23) listening on the public
   interface without a source whitelist — an ECS-hosted service is the
   owner's responsibility for access control; the platform provides the
   base network layer only.
4. Check for intrusion signs: review Security Center (SAS) alerts for
   brute-force / login anomalies in its console — a manual console
   operation; this skill never calls SAS APIs. Take a snapshot BEFORE any
   deeper incident handling.
5. Backups: configure an automatic snapshot policy so a clean restore point
   always exists. Create-snapshot guide:
   https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot
   Snapshot billing overview:
   https://help.aliyun.com/zh/ecs/product-overview/snapshots-1

## Windows-side additions

- Operating-system hardening knowledge list:
  https://help.aliyun.com/knowledge_list/60787.html
- Web application hardening (when the instance hosts web workloads):
  https://help.aliyun.com/document_detail/60859.html
- Keep the account-lockout policy ENABLED with a sane threshold; the
  lockout itself is the shield — see
  references/bruteforce-defense-guide__unlock-windows-account.md for why
  `net accounts /lockoutthreshold:0` is only ever a paired, temporary
  recovery measure.

## Anti-patterns observed in tickets (call them out when detected)

- Unlocking the account (or waiting the lockout out) and stopping there —
  without source tightening the same bots return within hours.
- Opening 3389/22 back to `0.0.0.0/0` as "self-rescue" after a dynamic client
  IP change and forgetting to re-tighten (real lock-yourself-out pattern):
  if a temporary full-open is unavoidable to regain access, tighten back to
  the current client IP in the SAME session.
- Treating a non-default port or a fresh public IP as the fix: both are
  stop-loss measures that reduce noise; the durable fix is source
  restriction plus strong authentication.
- Manual per-IP banning at scale during a flood: that is a DDoS/CC pattern,
  route to Cloud Firewall / WAF / Anti-DDoS product guidance instead (see
  references/bruteforce-defense-guide__handoff-matrix.md).
