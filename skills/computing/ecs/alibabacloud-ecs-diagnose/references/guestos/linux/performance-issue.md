# Linux Performance Investigation

This is the Linux check subdocument for `performance-issue`. Execute only sections selected by the original branch, then return to that step.

## Execution Rules

- Target must be identified with `OSType=linux`. Reuse [Cloud Assistant Agent](../../cloud-assistant.md) session consent, per-instance probe, and `RunShellScript`; if unavailable, ask the user to execute necessary commands and return redacted output.
- Reuse monitoring, incident window, and guest samples; fill only evidence gaps. Current samples do not represent historical faults. Shared specifications or peak workload do not justify ending investigation.
- Replace `<…>` with verified parameters under Cloud Assistant constraints. PID must be a positive integer; confirm cgroup paths belong to the affected workload. Read only the specified memory files below, without traversing other groups.
- Each script timeout must be ≤60 seconds. Missing tools/permissions, truncated output, or missing log coverage require explicit gaps. No installation, process termination, or memory-limit changes.
- Return check, evidence/sample time, assessment, and gaps. Return IO/other-domain clues to the original domain rather than expanding independently.

## CPU and Load

Condition: high CPU/load or general sluggishness needs CPU queue/wait/process differentiation.

```bash
uptime
vmstat 1 5
# Process names only; full command lines may contain credentials
ps -eo pid,ppid,stat,comm,%cpu,%mem --sort=-%cpu | head -n 21
```

- Compare load and `vmstat` `r` with instance vCPU count, then inspect `us`, `sy`, `wa`, `st`. High load may reflect runnable tasks or uninterruptible waits, not necessarily high CPU utilization.
- First-row `vmstat` CPU/IO statistics are usually since-boot averages; use subsequent interval samples for short-term changes. High `wa` is an IO-wait clue; high `st` alone does not prove a platform fault.
- `ps %cpu` is average usage over process lifetime, suitable only for candidate selection. To confirm current CPU consumption, briefly sample an identified PID:

```bash
# Use only if pidstat is installed; omit -l to avoid full command lines
pidstat -u -p '<PID>' 1 3
```

- Incident-window high CPU with short samples confirming sustained process consumption → return PID, name, and values for original-domain workload/concurrency verification. High usage does not establish an abnormal process or mining.
- For high load without high CPU, or remaining queue/blocked-task gaps, add state only:

```bash
# Observe thread-level R/D states; absence within capped output does not prove a task does not exist
ps -eLo stat,pid,tid,comm | grep -E '^[[:space:]]*(STAT|[RD])' | head -n 51
```

- `R` includes running and CPU-waiting tasks; `D` means uninterruptible wait, not necessarily local disk. Correlate `vmstat`, symptoms, and disk evidence. Without target-device evidence, return wait clues, not disk damage.

## Memory and Paging

Condition: high/growing memory or sluggishness requires memory-pressure verification.

```bash
free -m
ps -eo pid,ppid,comm,%mem,rss --sort=-rss | head -n 21
# Inspect memory composition beyond processes; never read full process address spaces
grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree|Buffers|Cached|Slab|SReclaimable|SUnreclaim|PageTables|AnonHugePages|Shmem):' /proc/meminfo
```

Use `vmstat 1 5` for current paging; reuse samples already collected this round.

- Focus on `available`/`MemAvailable`. Low free memory or large caches alone do not prove shortage. If older kernels lack `MemAvailable`, retain the limitation; missing is not 0.
- Used swap does not mean active heavy paging. Sustained `si/so` in subsequent samples, low available memory, and simultaneous sluggishness support paging pressure. No swap alone is not a fault.
- No swap and zero `si/so` do not rule out memory-driven disk reads: reclaim of file-backed pages forces re-reads (major faults) of the working set without any swap activity. When low `MemAvailable` coincides with read-dominant IO saturation, return the clue to the original domain for the memory-driven read-IO pattern (performance domain step B6); do not exclude memory-driven paging because swap is absent.
- RSS is usually KiB; processes may share pages. Summed top-process RSS is neither all process usage nor a value to subtract from host usage to prove a kernel leak.
- `Slab`, `SUnreclaim`, `Shmem`, etc. indicate usage direction only. Growth requires comparable historical/interval samples; one large value does not prove a leak.
- Memory pressure matching symptoms → return usage direction/evidence for workload, limit, and capacity assessment. For killed processes/suspected OOM, use the next section; high utilization does not replace OOM records.

## OOM

Condition: killed process, OOM error, or existing insufficient-memory logs, with a known incident window.

```bash
# Retained kernel logs for the incident window, not implicitly current-boot-only
journalctl _TRANSPORT=kernel --since '<start-time>' --until '<end-time>' -n 100 --no-pager -o short-iso
```

- Look for `Out of memory`, `oom-kill`, `Killed process`, and surrounding limits, usage, and victim-process details. Narrow the incident interval for missing context. No logs/truncation cannot rule out OOM.
- `Memory cgroup out of memory`, `CONSTRAINT_MEMCG`, etc. support cgroup-limit investigation. Only explicit global OOM records support host-wide OOM. One `Killed process` line does not distinguish these, and arbitrary SIGKILL is not OOM.
- Once logs identify the affected cgroup, select the correct version's commands for current limits. If path is unknown/group exited, request container/service configuration; never guess:

```bash
# cgroup v2: <cgroup-path> is a verified relative path
cat '/sys/fs/cgroup/<cgroup-path>/memory.max'
cat '/sys/fs/cgroup/<cgroup-path>/memory.current'
# cgroup v1: only if the memory controller is actually mounted here
cat '/sys/fs/cgroup/memory/<cgroup-path>/memory.limit_in_bytes'
cat '/sys/fs/cgroup/memory/<cgroup-path>/memory.usage_in_bytes'
# systemd-managed unit: only for a verified unit name
systemctl show '<verified-unit>' -p MemoryMax --no-pager
```

- Usage/numeric limits above are bytes. v2 `max` means this group has no limit for that setting; v1 may use a huge value for unlimited. Ancestor limits may still apply; this group's value alone cannot rule out limits. `systemctl show -p MemoryMax` reports the unit-level setting (`infinity` = no unit limit); it does not replace cgroup-file evidence, and ancestor limits still apply.
- When the victim was not the largest memory consumer, read its kill priority for the verified victim PID:

```bash
# <PID> is the verified victim PID from the OOM log; positive integer
cat '/proc/<PID>/oom_score_adj'
```

- A raised `oom_score_adj` (positive, up to 1000) makes a process preferred by the OOM Killer and supports misconfiguration as the kill reason; `-1000` exempts a process from OOM killing. The current value does not reconstruct the value at OOM time. A normal score alone does not identify the allocator.
- Check the allocation policy once per diagnosis:

```bash
sysctl vm.overcommit_memory vm.overcommit_ratio vm.panic_on_oom
```

- `vm.overcommit_memory=2` enforces a strict commit limit (`SwapTotal + RAM × overcommit_ratio/100`): allocation can fail while `MemAvailable` still looks sufficient. Combine with `free -m` swap data already collected; do not change any sysctl. `panic_on_oom=1` means a global OOM triggers a kernel panic — correlate with `instance-down` evidence instead of treating it as a simple process kill.
- Current limits/usage do not reconstruct OOM-time configuration. Lower usage after termination does not negate historical OOM. The victim need not be the allocating or primary growing process.
- Confirmed incident global/cgroup OOM → return time, scope, and affected process for the original domain's memory/OOM remediation. Preserve unclear scope/growth source as pending; do not immediately recommend host expansion.
- **Console-output fallback**: when Cloud Assistant is unavailable, consent is declined, or the instance is unreachable, search the decoded V2 console output (`ecs get-instance-console-output`, `cli-commands.md` §6) for `Out of memory`, `oom-kill`, and `Killed process`, reusing the instance-down collection if already performed. The serial buffer retains only recent output: absence of OOM lines does not rule out an earlier OOM, and record the covered time range. This fallback confirms occurrence and time only; cgroup limits, `oom_score_adj`, and overcommit checks remain not checked.
