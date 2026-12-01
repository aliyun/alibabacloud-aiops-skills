# Guest-side read-only commands -- whitelist, confirmation gate, hand-back

This tier (RO_GUEST) exists because some decisive readings simply do not
exist on the cloud side: OS-visible memory, process-level history, client
throughput, Windows device state. This file defines **what may be looked
at inside a guest** and **how it is collected**.

## Hard execution boundary (mandatory)

1. This skill **never executes any command inside a customer instance**.
   The Cloud Assistant execution channel for this tier was not contract-
   verified, so per the confirmed requirement document it is not used; the
   skill's scripts contain no dispatch code path.
2. Every guest reading is collected by **the customer running a command
   themselves** and pasting the output back (fed to the entry script via
   `--customer-reading key=value`). Before asking, the agent MUST tell the
   customer, for the exact command: what it does, its scope, that it is
   read-only (reads state/config/logs, writes nothing), and whether it is
   reversible (all commands below: trivially -- they change nothing).
3. Commands outside the lists below -- and anything with a side effect
   (software installation, service restart, configuration change, disk
   writes, traffic generation FROM the server) -- are **refused**; output
   the manual steps plus a risk note instead. If the customer (or their
   own tooling) later performs such a step, this skill only RE-VERIFIES
   the result through its read-only comparison.
4. If the customer cannot or will not paste readings, or a required tool
   is missing (for example no atop history), the report says
   `STATUS: DEGRADED` and states exactly which conclusion the missing
   reading blocks. Never fill the gap by guessing.

## Group A -- low-risk read-only whitelist (class B of the batch low-risk
command list; paste-back preferred, safe to type into a terminal)

Linux (server-side inventory/OS; capacity-oriented subset of the batch list):

| Command | What it shows | Read-only / reversible |
|---|---|---|
| `df -h` | filesystem usage summary | yes -- nothing written |
| `df -i` | inode usage | yes; note: NTFS on Windows has no inode equivalent, do not translate literally |
| `du -sh <dir>` | size of one directory tree | yes; may be slow on large trees -- pick a bounded path |
| `lsof +L1` | deleted-but-open files holding space | yes |
| `findmnt` | mounted filesystem table | yes |
| `stat <file>` | metadata of one file | yes |
| `ls -l <dir>` | directory listing | yes |
| `wc -l <file>` | line count (log sizing) | yes |

Windows (PowerShell, read-only forms only):

| Command | What it shows | Read-only / reversible |
|---|---|---|
| `Get-Volume` | volume sizes/free space | yes |
| `Get-PSDrive` | drive usage | yes |
| `Get-ChildItem` (listing only) | directory entries | yes -- never with switches that write, move or delete |
| `fsutil` read-only subcommands (for example `fsutil volume diskfree C:`) | volume free space | yes -- any fsutil subcommand that modifies is refused |

## Group B -- evidence commands OUTSIDE the whitelist: explained, then run
by the customer

These are the commands the tickets show are decisive on this symptom axis,
and none is in the batch low-risk list, so they stay customer-executed
(explain first, then ask them to paste the output):

| Reading needed | Command (customer runs) | What to tell the customer |
|---|---|---|
| OS-visible memory total | `free -h` | reads the kernel's memory table; writes nothing |
| Physical memory presented to the OS | `dmidecode -t memory \| grep Size: \| grep -v "No Module Installed"` | reads SMBIOS tables (needs root; read-only); settles the "2 GiB shows 1.6 GiB" question together with `free -h` |
| CPU visible to the OS | `lscpu` | core count, model name line, virtualization flags; read-only |
| Live load snapshot | `top -bn1` | one-shot process table; read-only |
| Historical stall replay | `atop -r` on existing logs | read-back of logs only; **installing atop is a software install -- this skill only gives the official guide** (https://help.aliyun.com/document_detail/101877.html) and re-verifies afterwards |
| Server egress throughput | customer-run `iperf` / `scp` / speedtest | traffic generation is a client-side action; the skill never runs it; ask for endpoint + result + time |
| Windows device/driver state | Device Manager screenshot | no read-only CLI equivalent exists; GUI evidence only, mark confidence accordingly |

Platform rule: check the instance's `OSType` from the inventory leg FIRST
and only ever suggest commands of that platform (a Linux-only answer given
to a Windows customer escalated a real ticket; never repeat that).

## Confirmation wording (use verbatim shape)

> "To settle this I need one reading from inside the instance. I suggest
> `<command>`. It only <reads memory table / lists sizes / reads SMBIOS>;
> scope is this instance's <state>; it writes nothing and changes nothing
> (fully reversible -- nothing to undo). Please run it yourself and paste
> the full output here. I will not run anything inside your instance."

Only after the customer agrees and pastes, feed `--customer-reading
<key>=<value>` back to `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py`.
