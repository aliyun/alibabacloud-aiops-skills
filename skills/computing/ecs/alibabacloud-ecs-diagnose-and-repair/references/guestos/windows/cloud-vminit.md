# vminit Initialization Evidence Collection (cloud-vminit)

Windows subdocument for instance-status; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

Symptom entry: password reset/disk expansion/user-data not taking effect, or network configuration lost after reboot → checks 1/2; custom script not executed → checks 1→2→3.

## Checks and Assessment

### 1. vminit Service Status

Collect installation/running status, startup type (Win32_Service Name='vminit'), executable path, and file existence.

- Service not found → vminit not installed (Critical); initialization features are unavailable (network configuration/password reset/expansion do not occur).
- StartType=Disabled → service cannot run (Critical); executable absent → missing executable (Critical).
- **PathName pitfall**: Win32_Service.PathName can be `...\vminit.exe service`, including arguments; do not pass it directly to Test-Path. For quoted values, extract the quoted path; unquoted paths may contain spaces (Program Files), so match lazily through the first `.exe`. If parsing fails, mark existence as "Not evaluated"; **do not report False**.

### 2. Initialization Logs

Check %ProgramData%\aliyun\vminit\log (Test-Path the directory first; if absent, output "No logs" rather than an error). Select the latest *.log, scan the full file for userdata/user_data (at most 5 matching lines × 200 characters), and collect the last 200 lines of context. Match timestamps to the incident window; normal current logs do not prove historical initialization was healthy.

- No log file → may never have run successfully, or logs may have been removed; mark Pending verification, not a confirmed cause.
- Known error keywords → vminit initialization failure (Warning; classify by keyword):
  - Disk: extend_disk_error / online_disk_error / import_disk_error / format_disk_error / no_system_disk / disk_cannot_extend / disk_data_loss
  - Registry/driver: registry_access_error / install_virtio_error / netkvm_start_fail_onmoc
  - Management: unknown_operation / config_passwd_error / start_assist_error / config_ntp_error / meta_server_error
  - Other: sysprep_not_ready / unknown_win_version
- userdata/user_data error context → user-data execution failure (Warning). Common causes: stale cache after system-disk replacement, script syntax errors, missing dependencies.
- **No userdata log entry does not directly establish "execution not triggered"**. First use check 3 to confirm HTTP 200 with nonempty content (user-data is configured), and confirm the incident window includes first boot/reboot; only then assess execution not triggered (Warning). Otherwise, record only the observed facts.
- Reaching output limits means possible truncation; incomplete output cannot exclude faults.
- Follow-up: extend_disk_error → [storage-disk](storage-disk.md); config_passwd_error → [rdp-auth](rdp-auth.md). Specialized investigation for install_virtio_error / meta_server_error is outside coverage; record keyword evidence and recommend a support ticket.

### 3. user-data Endpoint

Use Invoke-WebRequest for MetaServer (100.100.100.200) /latest/user-data (-TimeoutSec 5 -UseBasicParsing). **Output only HTTP status and content length, never the body** (user-data may contain passwords). Extract status from an exception's Response to distinguish an HTTP response from no response.

- 200 with length >0 → user-data configured; 404/empty → user has not configured it, not a vminit fault.
- 403 → metadata access denied (Windows does not support hardened-only mode; 403 indicates misconfiguration directly causing initialization failure) (Warning). Record status and recommend a support ticket.
- Timeout/connection failure → MetaServer unreachable (specialized metadata diagnosis is outside coverage; record the gap and recommend a support ticket).
- The user must verify whether the content matches expectations.