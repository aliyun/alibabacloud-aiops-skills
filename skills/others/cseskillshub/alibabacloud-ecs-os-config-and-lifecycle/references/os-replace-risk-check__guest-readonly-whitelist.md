# Guest inventory commands -- manual, read-only only

Cloud queries cannot see **what is actually inside the system disk** that a
customer must back up before a replacement (website roots, data directories,
scheduled jobs). This skill has **no command channel into the guest and never
dispatches anything**: it hands the customer the read-only commands below to run
in Workbench / the console terminal and asks for the pasted output.

This list is *not* a command runner and not an allow-list for automation.
Nothing here is executed by this skill, at any level of operator insistence.

## Hard rules
1. The customer runs each command themselves in the console terminal /
   Workbench, then pastes the output back into the conversation.
2. Only the listed commands, with only their listed flags, plus a path
   argument, are used for the inventory. Anything else -> refuse and turn it
   into explicit manual steps.
3. Never collect or act on an in-guest credential, password, key pair or
   verification code that appears in the pasted output.
4. Service-level state (firewalls, `sshd` / Remote Desktop, databases,
   auto-start lists) is intentionally out of scope here: give manual steps.
5. If the customer pastes output that cannot be read or is obviously
   truncated, report the gap; never fabricate guest values.

## Linux (read-only inventory)
| Command | Purpose for the backup inventory | Allowed flags |
|---|---|---|
| `df -h` | mounted filesystems and usage | exact |
| `findmnt` | confirm which data disks are mounted where | exact |
| `stat` | inspect a specific path's metadata | none (path arg only) |
| `ls` | list a directory to be backed up | `-l -a -h -lh -hl -la -al -lah -alh -1` |
| `du -x` | size up a candidate directory | `-x -s -h -sh -sx -xh -hx --max-depth=1` |

Windows has no `df -i` equivalent; nothing here makes an inode claim. If a
filesystem-type statement were ever needed, it must be flagged with its
confidence and source rather than asserted.

## Windows (read-only inventory)
| Command | Purpose | Allowed flags |
|---|---|---|
| `Get-Volume` | enumerate volumes and free space | exact, `-DriveLetter` |
| `Get-PSDrive` | enumerate drives and usage | exact |
| `Get-ChildItem` | list a directory to be backed up | `-Name`, `-Force` |

## Degradation
When the customer cannot run the commands (no console access, unfamiliar OS,
locked-out guest), the report stays `DEGRADED` on the guest-inventory axis and
falls back to: *list what must be backed up manually and hand off*. The skill
never substitutes an assumed guest result for a missing one.

## Relationship to the replacement itself
The inventory result feeds the risk checklist (what to back up). It does **not**
authorize the replacement: the replacement itself is never dispatched here
(see the never-automated list in `SKILL.md`).
