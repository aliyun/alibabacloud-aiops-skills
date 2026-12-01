# Guest Login-Record Self-Check Guide (customer-run only)

EXECUTION RULE: this skill has NO remote execution channel and NEVER runs
commands inside a customer instance. Everything below is OUTPUT AS GUIDANCE;
the customer runs it in their own Workbench / VNC / SSH / RDP session and
pastes the readings back. State this explicitly whenever these commands are
given.

## Layer model (explain this first)

Login and access records live in four different layers, and the audit trail
is NOT one of the login layers:

1. Cloud API operation layer -- ActionTrail event query / ECS instance
   "Operation Records" tab. Records API and console ACTIONS (who called
   what, when), including operator and time. It does NOT record operating
   system logins.
2. Platform session layer -- Workbench login history (ECS console:
   System Management > Login History). Records console-side remote
   connection sessions.
3. Guest OS layer -- the commands below. The only layer that shows actual
   OS logins (SSH / RDP), source IPs and failed attempts.
4. Corroborating layer -- Security Center abnormal-logon / brute-force
   alerts (see `references/actiontrail-audit__query-entry-urls.md`, entry 5).

Expectation management (verified from real tickets): customers often
believe the audit trail can answer "who logged into my server". It cannot.
Say so first, then give the correct layer.

## Linux instances

Connect via Workbench, VNC or SSH, then:

```bash
# Who logged in recently (source host, login/logout time)
last -a | head -50

# Failed login attempts (requires root; empty file = no failures recorded)
lastb | head -50

# Current sessions
who

# SSH authentication log (path depends on the distribution)
#   Alibaba Cloud Linux / CentOS / RHEL family:
grep "sshd" /var/log/secure | tail -100
#   Debian / Ubuntu family:
grep "sshd" /var/log/auth.log | tail -100

# Successful password authentications with source IPs
grep "Accepted" /var/log/secure 2>/dev/null || grep "Accepted" /var/log/auth.log 2>/dev/null
```

Notes:

- Logs rotate (`/var/log/secure-*`, `/var/log/auth.log.*.gz`); to cover an
  older date, include the rotated files in the search.
- If the log files are missing or truncated around the suspected time, say
  honestly that the record layer cannot confirm or deny access -- deleted
  guest logs CANNOT be recovered from the platform side. This is a real
  outcome observed in tickets; switch to hardening guidance and, if an
  intrusion is suspected, hand off per `references/actiontrail-audit__handoff-rules.md`.

## Windows instances

1. If the account is locked out after repeated wrong passwords, connect
   through VNC in the ECS console (VNC does not depend on RDP or the locked
   account) and unlock / reset as needed; password reset path:
   <https://help.aliyun.com/zh/ecs/user-guide/reset-the-logon-password-of-an-instance>
2. Open Event Viewer (`eventvwr.msc`) -> Windows Logs -> Security.
3. Filter / find these common logon-related event IDs:
   - 4624: successful logon (source network address shows where from)
   - 4625: failed logon (brute-force evidence; check the source addresses)
   - 4740: account locked out
   - 4778 / 4779: RDP session reconnected / disconnected
4. To verify exposure, also review the security group rules of the
   instance: a 0.0.0.0/0 rule on port 3389 (or 22) invites internet-wide
   scanning; recommend narrowing it to known source IPs and using strong
   passwords (15+ characters). Changing security-group rules is a write
   operation -- guidance only, the customer performs it.

## What to report back

Ask the customer to paste: the `last` / `lastb` output lines around the
suspected time, the matching authentication-log lines (with source IPs), or
Windows event details (ID, time, source address). Then correlate with the
cloud-layer evidence from the entry script report.

Never conclude "no intrusion" from an empty result alone: absence of
records can mean rotated or deleted logs, or an attacker with
log-clearing capability. Report what the records show, what they do not
show, and recommend hardening (strong passwords, narrowed security-group
exposure, snapshot backups) where relevant.
