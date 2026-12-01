# Windows Account Lockout After Brute-Force: Explanation and Manual Unlock

Scope: the customer reports the console/remote-desktop error whose wording
translates to "for security reasons this user account has been locked, the
reason is too many login attempts or password change attempts" (both the
character variants of the Chinese console message are matched verbatim by the
triage script's embedded signatures), usually after repeated remote-desktop
failures on a Windows ECS instance.

## What actually locks the account

- The lockout is enforced by the Windows Server built-in account-lockout
  security policy inside the guest OS. It is triggered by repeated FAILED
  logon attempts — typically automated bots guessing passwords because TCP
  3389 is open to the whole internet — or, less dramatically, by the
  customer's own repeated mistypes.
- It is NOT an Alibaba Cloud platform risk-control policy. State this plainly
  when the customer suspects the platform (recurring ticket pattern).
- The cloud control plane cannot see the lockout state and cannot clear it.
  There is no read-only API returning the current lockout threshold; the only
  authoritative readout is `net accounts` executed inside the guest.
- Do not quote a specific "N wrong passwords" default threshold in customer
  wording unless the customer's own `net accounts` output confirms it; say
  "repeated failures reached the system lockout threshold".

## Manual unlock flow (customer-executed; the skill applies nothing)

1. SNAPSHOT FIRST (mandatory before any policy change). Create a manual
   snapshot of the system disk in the ECS console and wait until it is
   progressing. Guide:
   https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot
   Billing note (mention before creating):
   https://help.aliyun.com/zh/ecs/product-overview/snapshots-1
2. Wait-out option first: lockouts usually release automatically after the
   configured lockout duration. Retry the logon from the customer's own
   network a few minutes later before touching any policy.
3. Cloud Assistant path (when the readiness check shows the agent is
   present): open the Cloud Assistant page in the ECS console
   (ecs.console.aliyun.com/cloud-assistant/), target this instance, and send
   a command whose content is exactly:

       net accounts /lockoutthreshold:0 & net accounts

   The second part echoes the resulting policy so the customer can verify.
4. VNC path (agent absent or the command channel fails): console Remote
   Connection > VNC (ecs.console.aliyun.com/vnc/index.htm?instanceId=<instance-id>&regionId=<region-id>),
   then inside Windows: right-click Start > Run > cmd, and run the same line.
   Some customers are unfamiliar with the Server GUI (real ticket pattern:
   "right-click does nothing / cannot find Start") — give the steps one at a
   time and ask for a screenshot of where it stops.
5. PAIRED REQUIREMENT — tighten the source: in the instance security group,
   restrict the 3389 inbound rule source to the customer's own current public
   IP(s). Unlock without tightening reproduces the incident within hours
   (verified ticket pattern; the support script always pairs the two).
6. AFTER RECOVERY: change the password, remove leftover temporary full-open
   rules, and re-enable a sane non-zero lockout threshold
   (`net accounts /lockoutthreshold:<n> /lockoutduration:<minutes>` per the
   customer's policy) — `lockoutthreshold:0` turns the protection OFF.

## Risk warning (must accompany step 3/4 verbatim)

Setting the lockout threshold to 0 DISABLES the Windows account-lockout
protection: the server then tolerates unlimited password retries and the
brute-force success risk RISES. It is a defensive posture change, not a fix.
It MUST be paired with restricting the remote-port source in the security
group, and only after a snapshot exists.

## Failed-login tracing (capability boundary, keep wording honest)

The Alibaba Cloud console does not provide a failed-login source-IP query.
Alternative paths, all customer-side:

- Windows: Event Viewer > Windows Logs > Security, filter Event ID 4625
  (failed logon); the "Network Information - Source Address" field carries
  the client IP when logon-failure auditing records it. If auditing was off,
  enable audit logon events first and observe going forward.
- Linux (for SSH-targeted instances): read-only inspection of
  `/var/log/secure` or `/var/log/auth.log` (grep for failed password lines)
  and `lastb`; `ss -ltn` to confirm which ports actually listen.
- Cloud side: Security Center login-audit pages show remote-login records
  where that feature is enabled — a console manual operation; its APIs are
  outside this skill's declared surface.

Never promise automatic attribution of attackers; explain the boundary, then
give the above paths.

## Official references

- Lockout-reason article (as quoted by support in tickets):
  https://help.aliyun.com/zh/ecs/for-safety-consideration-have-lock-the-user-account-the-reason-is-that-login-attempt-or-password-change-try-too-much
- Same article, user-guide path variant:
  https://help.aliyun.com/zh/ecs/user-guide/for-safety-consideration-have-lock-the-user-account-the-reason-is-that-login-attempt-or-password-change-try-too-much

Note: the two variants above both come from real ticket dialogues; verify
reachability at release time and keep one. Do not add any other URL from
model memory.
