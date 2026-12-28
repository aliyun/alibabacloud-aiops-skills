# Windows Sluggish Performance Evidence Collection (performance-slow)

Windows subdocument for performance-issue; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check. The original domain provides instance specification memory; do not query the platform here.

Symptom entry: sluggishness/slow response → checks 1/2; insufficient memory/new programs cannot start → checks 2/3; available memory far below specifications → check 4; core count/memory below specifications → checks 5/6; slow file opening → check 8; unclear direction → 1→2→3→7→8.

## Checks and Assessment

### 1. CPU Utilization

Get-Counter '\Processor(*)\% Processor Time' (_Total and individual cores; use the second sample in a 1-second window. Extend for trends if needed, within timeout) + Top 5 CPU processes. English counter paths fail on localized systems such as German/French; mark errors as Not checked.

- _Total >85% → high host CPU (Warning); correlate Top 5 processes. A single core persistently >85% → single-core overload (Warning; single-threaded application or interrupt affinity).
- **Get-Process.CPU is cumulative seconds, not a percentage**; use counter samples. One sample does not prove sustained high usage throughout the incident window.
- High-usage third-party antivirus among Top 5 → record process evidence (specialized malware investigation is outside coverage).

### 2. Memory and Handles

Collect Win32_OperatingSystem total/available memory/utilization + total system handles + Top 5 memory/handle processes.

- Utilization >80%, or available memory <5% of total (use proportions for small-memory instances, not a fixed MB threshold) → memory pressure (Warning); correlate Top 5 processes.
- Total handles >100000 → handle-leak clue (Warning).

### 3. Page File

Collect Memory Management PagingFiles/ExistingPageFiles, AutomaticManagedPagefile, Win32_PageFileUsage/Setting, and CrashControl.

- **With automatic management (True), PagingFiles/PageFileSetting may be empty; do not report "not configured"**. Use actual PageFileUsage allocation.
- Manual mode with empty PagingFiles/ExistingPageFiles and PageFileUsage → no page file configured (Warning); applications crash directly upon memory exhaustion.
- CurrentUsage near AllocatedBaseSize → nearly exhausted; PeakUsage significantly above AllocatedBaseSize → previously insufficient.
- Dump dependencies: CrashDumpEnabled=1 (Complete) requires page file ≥physical memory+257MB; =2 (Kernel) depends on kernel virtual memory usage, not a fixed proportion; =7 is calculated automatically. Without a page file, blue-screen dumps are lost.

### 4. Hardware-Reserved Memory

Collect raw OS-visible physical memory (Win32_OperatingSystem.TotalVisibleMemorySize) and GetPhysicallyInstalledSystemMemory (SMBIOS; requires read-only Add-Type kernel32 probe). Hardware reservation = **instance specification memory − OS-visible memory**.

- **SMBIOS measurement pitfall**: on ECS VMs, GetPhysicallyInstalledSystemMemory returns OS-visible memory (Installed==Visible), so the difference stays ≈0; **never use it as evidence of "no hardware reservation"**.
- Significantly high reservation (e.g., >25% of specification memory, or visible memory ≤2GB) → excessive hardware reservation (Warning). Directions: edition licensing limits (e.g., Home 128GB), BCD memory limits (check 6), 32-bit addressing limits. Activation anomalies causing reservation lack official support and must not be proposed as a direction.

### 5. Hyper-Threading and Mitigation Settings

Collect Win32_Processor physical core/logical processor counts + FeatureSettingsOverride/Mask.

- Logical count=physical core count → Hyper-Threading not enabled (Warning; visible cores are half the specification count); logical count>physical core count is normal. Core counts are supporting evidence only; use the following rule for registry attribution.
- Mitigation disabling Hyper-Threading: **(FeatureSettingsOverride -band 0x2000) is nonzero** (bit13, the HT-disable bit for L1TF/MDS mitigations) → registry mitigation disables Hyper-Threading (Warning). Official combinations: 72(0x48)/Mask=3 enables mitigations while **retaining** HT; 8264(0x2048)/Mask=3 disables HT. **Do not use bit6(0x40) or AND with the same bit in Mask**: standard Mask=3 does not contain bit13, so AND would miss actual disabled values.
- Removing the override restores OS-default mitigation policies (mostly enabled by default on Server 2019+); it does not mean disabling protection. Changes still require trade-off assessment.

### 6. BCD Boot Limits

bcdedit /enum '{current}' (check $LASTEXITCODE; query only the current boot entry to avoid omissions from all-entry truncation).

- numproc exists and is **less than the logical processor count** → processor-count limit (Warning). Equal to the logical count means no effective limit; do not report an anomaly.
- usebootprocessoronly enabled (Yes or its localized equivalent; **boolean values follow the OS language**) → only 1 CPU used (Warning).
- truncatememory/removememory present → memory truncated (Warning).
- These settings can also come from msconfig advanced boot options.

### 7. Power Plans

powercfg /getactivescheme and /list.

- Power saver (a1841308-3541-4fab-bc81-f71556f20b4a) → CPU frequency limited (Warning).
- Balanced (381b4222-f694-41f0-9685-ff5bb260df2e) is the Server 2016+ default, optimized for servers. For latency-sensitive workloads, suggest High performance (8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c) to exclude frequency-scaling effects.

### 8. File System Filter Drivers

Use fltmc filters to list all minifilters.

- Non-Microsoft filter drivers → check known performance issues: **CcProtect** (security software delaying all file opens, with prolonged unresponsiveness after double-clicking; vendor experience, not Microsoft official documentation). Backup/encryption drivers are also possible sources.
- Num Instances is the number of volumes attached to the driver; **it does not establish resource leakage**. Investigate only when clearly inconsistent with volume count.
- Confirmed performance source → record driver name/vendor evidence; remediation is outside coverage.