# Windows Desktop Shell Evidence Collection (desktop-shell)

Windows subdocument for instance-down; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

Applies to: no desktop after login/wallpaper only/command window only, or a normal display with unresponsive controls. **VNC black/white screen or no display → [vnc-login-failed](vnc-login-failed.md)** (memory/GPU investigation), not this file.

> Cloud Assistant runs as SYSTEM in session 0: HKCU reflects the SYSTEM account, not the affected user's desktop. State this limitation for HKCU results; if necessary, ask the user to run the same commands in their own session and return output. Process lists are system-wide; an existing process does not prove the user's desktop session is healthy.

## Checks and Assessment

### 1. Login Shell / Userinit

Check Winlogon Shell and Userinit (HKLM and HKCU user-level overrides).

- Shell empty or not explorer.exe → abnormal login Shell configuration causing no desktop after login (Critical); Userinit empty/missing userinit.exe or pointing to an abnormal program → abnormal login initialization (Critical). Possible malicious modification; record actual values.
- Abnormal Shell plus system-disk root-directory permission issues → [rdp-certificate](rdp-certificate.md) (root-directory permission check).

### 2. Explorer Processes and Crashes

Check explorer process instances and resource usage. Query Application Error crash events in the Application log, **filtering for explorer within the query** (at most 20 records from the last 30 days); do not fetch N records before filtering, which can miss evidence when other application errors dominate.

- explorer not running → desktop/taskbar/Start menu unavailable (Critical), **provided a logged-in user session exists**. No explorer is normal when nobody is logged in or the system is at the login screen.
- Frequent explorer crashes → repeated crashes (Warning), possibly third-party Shell extensions or damaged configuration. Record suspicious-program evidence; malware forensics is outside coverage.

### 3. Console Session State

Use query session to inspect all sessions (check $LASTEXITCODE for cmd-tool errors), focusing on Console session State.

- Console State not Connected/Active (Disc/Down), or no Console session found → abnormal Console session state, potentially causing console unresponsiveness (Warning).
- To distinguish memory/GPU causes, use [vnc-login-failed](vnc-login-failed.md).