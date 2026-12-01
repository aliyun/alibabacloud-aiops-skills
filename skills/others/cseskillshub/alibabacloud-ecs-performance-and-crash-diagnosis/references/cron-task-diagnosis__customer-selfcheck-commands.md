# Customer-side read-only inspection pack

This is the core of the read-only-plus-guidance model: the skill has no path into the
instance, so it prints these commands, the customer runs them in their own session, and
pastes the output back. Nothing here is executed by this skill, and nothing here changes
state - every command is a query.

Paste the raw output, unedited apart from anything the customer wants removed. A
paraphrase of the output is not evidence: the schedule line, the field labels and the
timestamps are what the reasoning depends on.

**Never paste a password, an AccessKey id, an AccessKey secret or a security token into a
support conversation or into this skill.** Several commands below need privilege; the
customer escalates however they normally do, on their own host, and the skill neither asks
for nor receives credentials. If a mistake pasted a credential anywhere, that credential
must be rotated by the account owner; the report masks credential-shaped text on the way
out, which is a mitigation, not a recovery.

## Linux

| # | Purpose | Command | What to read back |
| --- | --- | --- | --- |
| 1 | Cron entries of every account plus the system cron directories | `crontab -l; for u in $(awk -F: '{print $1}' /etc/passwd); do printf '== %s ==\n' "$u"; crontab -l -u "$u" 2>/dev/null; done; ls -l /etc/cron* /var/spool/cron/` | The exact schedule line, the target script path, and any line the customer does not recognise as their own |
| 2 | systemd timer units and their last / next activation | `systemctl list-timers --all --no-pager` | `NEXT`, `LEFT`, `LAST`, and the unit each row belongs to |
| 3 | Deferred one-off jobs | `at -l` | Empty output means no `at` queue; otherwise every job id and spec |
| 4 | Whether the job's environment differs under cron | `date; which bash sh; echo "$PATH"` | Compare against the script's shebang and the absolute paths used inside it |
| 5 | System clock and time synchronisation | `date '+%F %T %Z %z'; timedatectl status` | Local time, offset, and whether synchronisation reports active |
| 6 | Whether the instance was up across the expected trigger time | `uptime -s; who -b` | Boot time, compared with the trigger time before the scheduler is blamed |
| 7 | Resource exhaustion around the trigger time | `dmesg -T \| grep -i -E 'out of memory\|oom\|killed process' \| tail -n 50` | Kernel lines with timestamps and the name of the killed process |
| 8 | Cloud agent service state (managed timed tasks depend on it) | `systemctl is-active aliyun.service; systemctl status aliyun.service --no-pager` | Active state and the service start time |
| 9 | Historical process-level CPU and IO attribution | `ls -l /var/log/atop 2>/dev/null; atop -r /var/log/atop/atop_YYYYMMDD 2>/dev/null \| head` | Whether a history exists at all |

Row-by-row notes:

- **1** is the widest net and the most useful single item. A job the customer did not
  write, in a crontab belonging to a service account, is a recurring finding - and also
  the shape of intrusion persistence, which is why this pack feeds the security gate.
- **2** answers a different question from cron. A timer with no `LAST` row never fired;
  a timer with a `LAST` row fired and its service unit holds the result. Reporting
  "systemd timers are broken" from row 2 alone overstates it.
- **4**: cron starts with a minimal environment. A script that works in a shell and fails
  under cron is nearly always path or `PATH`, and the symptom is `triggered-failed`, not
  `not-generated`.
- **5** anchors every timestamp in the case. Without it, a constant display shift cannot
  be separated from a real drift.
- **6**: an instance that was stopped, or was being upgraded, across the trigger time has
  an explanation that needs no scheduler at all.
- **7** is retrospective and limited. `dmesg` wraps and ages out; it is evidence only for
  the window it still covers, and the report says so.
- **8** is a state *now*. It cannot prove the agent was up at a past moment. The correct
  output is "state and start time", never a conclusion about the past.
- **9**: if `atop` was not installed and enabled *before* the incident, the history cannot
  be reconstructed afterwards. Say that plainly; naming the process that consumed
  resources at a past moment without any recorded history is guesswork, and it belongs to
  a neighbouring skill.

## Windows

| # | Purpose | Command | What to read back |
| --- | --- | --- | --- |
| 1 | Task Scheduler inventory with last run result and running state | `schtasks /query /v /fo LIST` | For each task of interest: `Last Run Time`, `Last Result`, `Status`, and the "Run only when..." plus overlap-policy fields |
| 2 | Clock and domain time synchronisation | `w32tm /query /status` | Source, stratum, and last successful sync |
| 3 | Boot time, to exclude an instance that was simply down | `systeminfo \| find "System Boot Time"` | Boot time versus the expected trigger time |
| 4 | Auto-start settings for whatever the job targets | `sc query type= service state= all \| more` | Only the service names involved in the job |

Windows row notes:

- **1** must be the verbose list form. The default output omits `Last Result`, which is
  the single field that separates `not-generated` from `triggered-failed`.
- A task showing `Status: Running` long after its scheduled start is a different failure
  from a task that never started: the overlap policy then suppresses every later trigger.
- `Last Result` codes are task-status values, not Windows error codes. Read them against
  the customer's own documentation set; the skill reports the code and does not assign a
  meaning it has not verified.

## What to do with the pasted output

The customer pastes it back through `--self-check-file` or as pasted text in the
conversation. The skill then:

1. classifies the symptom into one of the five states,
2. expands the schedule line found in the output,
3. checks the pasted text against the security indicators before any advice is given,
4. marks every conclusion that rests on this pack as customer-reported rather than
   platform-verified.

It does not, at any point, ask for the right to run these commands itself.
