# Linux Crash and System Failure Investigation

This is the Linux check subdocument for `instance-down`. Execute only sections selected by the original branch, then return to that step.

## Execution Rules

- Target must be identified with `OSType=linux`. Dispatch only when currently running and the Cloud Assistant probe succeeds, reusing [Cloud Assistant Agent](../../cloud-assistant.md) consent and `RunShellScript`. If stopped or the probe fails, analyze existing screens, console logs, and user returns only; do not start/reboot for collection.
- Reuse the original incident window, system events, and logs; verify log timezone and boot association first. Current command execution establishes present collectability only, not no historical crash or business recovery.
- Replace `<…>` with verified parameters under Cloud Assistant constraints. Obtain boot ID from the boot list. Inspect crash-file metadata only in known directories/confirmed paths; never read, archive, or upload dump contents.
- Each script timeout must be ≤60 seconds. Missing commands/permissions, unretained logs, or capped output require explicit gaps. No tool installation, kdump enablement, crash triggering, or repair.
- Return check, evidence/time, confirmed symptoms, and gaps. Confirming a crash and identifying its cause are distinct; guest clues alone do not justify guessing underlying hardware failure.

## Incident-Window Kernel Logs

Condition: whole-system unresponsiveness, crash, or unexpected reboot needs guest logs. Reuse complete same-window logs.

```bash
# Not implicitly limited to the current boot; history depends on retention
journalctl _TRANSPORT=kernel --since '<start-time>' --until '<end-time>' -n 100 --no-pager -o short-iso
```

- Look for `Kernel panic`, `Oops`, `soft lockup`, `hard LOCKUP`, `blocked for more than`, retaining nearby timestamps, tasks, and stacks. A keyword without context needs a narrower incident-window query, not immediate attribution.
- This incident's panic or explicit kernel hang matching user symptoms/time → root cause 1. Oops may not stop the whole system; one blocked task is not a whole-instance crash. Such records alone are system-anomaly clues.
- For explicit OOM/file-system errors, return matching process/device/logs for original-domain interpretation or added domains; do not duplicate performance/disk collection here.
- No matching logs cannot rule out a crash: records may be unwritten, rotated, or nonpersistent. Reaching 100 lines does not mean the entire window was checked.

## Crash File Metadata

Condition: screens/logs indicate a crash and retained files for later analysis need confirmation.

```bash
# vmcore-related file metadata within two levels of the default directory; do not follow directory symlinks
timeout 15 find /var/crash -maxdepth 2 -type f -name 'vmcore*' -printf '%TY-%Tm-%TdT%TH:%TM:%TS %s %p\n' | head -n 50
# If the user confirms another location, inspect only that specific file's metadata
stat -c '%n %s %y' -- '<verified-absolute-crash-file-path>'
```

- Name, size, and modification time establish file presence only, not completeness, usability, or association with this incident. Correlate incident time and existing records.
- Empty/missing `/var/crash` does not mean no crash; kdump may be unconfigured, writing may fail, or files may be elsewhere. Deeper directories, remote storage, and unverified paths are outside coverage; no whole-disk search.
- Return location/metadata for later user analysis through controlled channels. File existence adds no root cause and does not authorize upload; dumps may contain sensitive memory data.

## Boot and Shutdown Records

Condition: an unexpected reboot requires distinguishing boot facts, orderly shutdown sequences, and unexplained interruption. Empty cloud events do not end guest-evidence interpretation.

```bash
journalctl --list-boots --no-pager | tail -n 10
# If wtmp exists, inspect boot/shutdown only, not ordinary user login history
last -x -F -n 20 reboot shutdown
# Select the incident's boot ID from the list; inspect only system-manager logs in that window
journalctl -b '<boot ID>' _PID=1 --since '<start-time>' --until '<end-time>' -n 100 --no-pager -o short-iso
```

- Align boot list, wtmp, and user incident times by timezone, then compare cloud events/audit from the original domain. Boot lists show first/last retained log times, not exact boot/shutdown times; wtmp may be missing/rotated.
- A `last` `crash` marker may only indicate no matching orderly-shutdown record, not confirmed kernel crash. If prior-boot logs are absent, report missing history instead of substituting normal current-boot logs.
- Service stops and shutdown/reboot target entries support a shutdown sequence, not who initiated it. Return requester clues to the original domain only with explicit request records and matching target/time.
- A new boot or abrupt log ending alone means "boot/interruption clues; cause not identified", not proven forced reboot, hardware fault, or platform operation. If complete cloud queries still return no reboot events, retain the original domain's required output, but never interpret it as no actual reboot ever occurred.
