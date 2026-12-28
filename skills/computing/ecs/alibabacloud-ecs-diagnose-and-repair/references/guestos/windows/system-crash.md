# Windows System Crash Evidence Collection (system-crash)

Windows subdocument for instance-down; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

> Guest checks can query historical crash records and configuration only, not perform live analysis. Never read, package, or upload dump contents (which may contain sensitive memory data), or trigger a dump on behalf of the user while the instance remains hung. The user performs deeper analysis through controlled channels.

## Checks and Assessment

### 1. BugCheck Blue-Screen Events

Query System log EventID=1001 with **ProviderName=BugCheck** (at most 20 records), defaulting to the last 30 days. Once the user gives a blue-screen time, **narrow the window around that time** (1 day before and after) and query again. No records in the default window must not be misreported as "no blue screen occurred".

- Records found → recent blue-screen crash (Critical); retain TimeCreated and complete Message.
- No records in the window → no blue-screen records found within that window (confirm coverage of incident time; logs may not have been written or may have rotated; **no record does not exclude a crash**).
- BugCheck Code in Message (0x9F/0xD1, etc.) supports initial classification; **confirming a crash differs from identifying its cause; never determine a cause from the code alone**. For driver-related codes (0xD1/0xCE), record clues; driver-version investigation is outside coverage.

### 2. Crash Dump Configuration

Read the entire CrashControl key (CrashDumpEnabled/DumpFile/MinidumpDir/AutoReboot/LogEvent); missing individual values are themselves findings.

- CrashDumpEnabled=0 → dumps disabled, leaving no file for analysis after a blue screen (Warning).
- 1=Complete, 2=Kernel, 3=Small, 7=Automatic (recommended) → normal.

### 3. Dump File Metadata

**Use DumpFile/MinidumpDir from check 2 first**. If unset, fall back to %SystemRoot%\MEMORY.DMP and Minidump\*.dmp. Inspect names/sizes/modification times only (latest 5 files), never contents.

- File exists with a timestamp matching the blue screen → available for later analysis; metadata proves existence, not completeness or usability. Provide the dump path and BugCheck Code; deeper WinDbg (!analyze -v) analysis is user guidance only, without guessing causes.
- No dump → correlate check 2 configuration, page file ([performance-slow](performance-slow.md)), and system-disk space ([storage-disk](storage-disk.md)). Write failure or cleanup is also possible; mark Pending verification.