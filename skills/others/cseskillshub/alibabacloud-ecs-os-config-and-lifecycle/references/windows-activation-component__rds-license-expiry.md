# Remote Desktop licensing expiry (ECS Windows)

Scope: a Windows Server ECS instance where a Remote Desktop session is
refused or dropped for licensing reasons. Load this file when the entry
script routes to `rds-license`.

This branch is checked **before** every other family, because the licensing
error strings are the most decisive customer-visible evidence in the reviewed
tickets: the customer quotes them word for word.

## The two error shapes

| Customer-visible wording | Meaning | Official article |
| --- | --- | --- |
| "No remote desktop authorization server can provide a license" | The instance has the multi-user **Remote Desktop Session Host** role installed, its 120-day free licensing trial has run out, and no license server or RDS CAL is configured | `https://help.aliyun.com/zh/ecs/user-guide/the-error-message-no-remote-desktop-authorization-server-can-provide-a-license-is-prompted-for-remote-login-to-a-windows-instance` |
| "There is a problem with your remote desktop license and your session will be disconnected after 60 minutes" | Same role, licensing grace period consumed: sessions are still allowed but torn down after 60 minutes | `https://help.aliyun.com/zh/ecs/user-guide/what-about-the-error-there-is-a-problem-with-your-remote-desktop-license-and-your-session-will-be-disconnected-after-60-minutes-when-connecting-to-a-windows-instance-via-remote-desktop.md` |

Both are **licensing**, not connectivity. If the symptom is instead a
timeout, a refused connection, a wrong port, or a credential problem, that
belongs to the Remote Desktop connection-path capability - see
[handoff-table.md](handoff-table.md).

## Evidence to collect

Customer-run display queries, pasted back in full:

| Command | What it reveals |
| --- | --- |
| `qwinsta` | Current Remote Desktop sessions and their state |
| `cscript //nologo slmgr.vbs /dli` | License status of the OS itself, to keep the two axes apart |
| Server Manager > Local Server > Roles | Whether "Remote Desktop Session Host" is present - the role is what starts the 120-day trial |
| The connection-time error dialog | Copy the **exact** wording; in the reviewed tickets this sentence alone decided the diagnosis |

## Fixed statement to relay

> The multi-user Remote Desktop role that ships as a Windows Server feature
> runs a 120-day licensing trial. Once it expires, the server refuses new
> sessions with the authorization-server error. There are exactly two exits,
> and **both require a reboot**: remove the multi-user role, or buy RDS CAL
> licenses from Microsoft and configure the licensing mode and license
> server.

Never imply that Alibaba Cloud sells or resells RDS CAL. Microsoft does; the
ECS platform provides Windows Server licenses with its images (background:
`https://help.aliyun.com/zh/ecs/user-guide/purchase-software-licenses-for-ecs-instances.md`),
which is a different thing from the per-device / per-user RDS CAL a
multi-user session host needs.

## Path A - remove the multi-user role

Restore the default two administrative sessions.

1. **Back up first** (see below). Role removal is followed by a reboot.
2. Tell the customer what will be lost: concurrent multi-user sessions stop
   working for anyone relying on them; administrative sessions remain.
3. In the guest, a human operator removes the Remote Desktop Session Host
   role through Server Manager > Manage > Remove Roles and Features.
4. Reboot in an agreed off-peak window, after applications have been
   stopped cleanly and buffers flushed.
5. Re-test the connection.

This skill never removes roles and never reboots instances. Both steps are
executed by the customer or a human engineer, and both are covered by the
risk statement above.

## Path B - license the role properly

1. The customer purchases RDS CALs from Microsoft.
2. A human administrator installs the CALs, sets the licensing mode, and
   points the session host at a reachable license server.
3. Reboot is required for the state change to settle.
4. Verify with `qwinsta` and a real login.

When the customer has no license server, Path A is normally the shorter
route; present both and let the customer choose.

## Temporary access while the box is locked out

Console **VNC** is not subject to the Remote Desktop licensing lock, so use
it to reach the instance while the fix is arranged (credential and logon
management:
`https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management.md`).

## Backup before either path

Both paths reboot the instance, so a snapshot of the system disk is mandatory
before starting, and a human creates it:

- Console route: ECS console > Storage & Snapshots > Snapshots > create a
  snapshot of this instance's system disk. Guide:
  `https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`.
- Wait for the snapshot to report `completed` before scheduling the reboot
  window. Snapshots bill storage until a human deletes them.
- This skill only points at that console route: it never creates, deletes or
  overwrites a snapshot and has no snapshot-related CLI mode.

## Evidence quality note

The 120-day trial length, the "both exits need a reboot" statement and the
"RDS CAL comes from Microsoft" wording are anchored on reviewed support
tickets. The dedicated official article for the exact authorization-server
error is listed above and was confirmed in this batch; where a ticket claim
could not be tied to an official document it is marked
`OFFICIAL DOC PENDING HUMAN SUPPLEMENT` in the script output and must be
relayed with that qualifier rather than restated as product policy.
