# VNC Login Failure Evidence Collection (vnc-login-failed)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

Symptom entry: VNC black/white screen/disconnection/no display → checks 1/2; normal display but unresponsive controls → [desktop-shell](desktop-shell.md); blue-screen/abnormal boot display → return to the original domain for [system-crash](system-crash.md).

## Checks and Assessment

### 1. Memory-Exhaustion Rendering Failure Assessment

Check total/available memory and Top 10 memory processes. Query System log 2004 resource-exhaustion events, **filtering ProviderName=Resource-Exhaustion-Detector** (2004 is not exclusive to this provider), at most 20 records, default 30-day window narrowed to the incident if needed.

- Available memory near 0 (physical usage ≈100%) → physical memory exhaustion causing VNC rendering failure (Critical). Record Top memory processes as evidence; use [performance-slow](performance-slow.md) for consumption attribution.
- **2004 indicates commit-limit (virtual memory) exhaustion, not necessarily physical exhaustion**. If 2004 occurs with sufficient physical memory → [performance-slow](performance-slow.md) check 3 for page-file configuration (disabled/too small). Record these evidence paths separately.
- Sufficient available memory and no 2004 → No issues found in this check (current normality does not prove normality at incident time).

### 2. GPU/Bare-Metal Display Driver Checks

Check display controllers and driver status (Win32_VideoController), machine-model clues (manufacturer/model), and display-related Error/Warning events (Display/dxgkrnl/GPU drivers, at most 20 records). The original domain provides instance specifications; do not query the platform here.

- GPU/bare-metal specification with missing/abnormal display driver (Status not OK, **ConfigManagerErrorCode not 0**, dxgkrnl error events) → display-driver anomaly causing no VNC output (Critical). Driver reinstallation/rollback is outside coverage; record evidence and recommend a support ticket.
- All normal → accurately state investigation coverage; return non-GuestOS factors to the original domain.