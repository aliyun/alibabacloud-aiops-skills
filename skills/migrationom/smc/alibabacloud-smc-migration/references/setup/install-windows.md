# Windows Installation

## Automatic First-Call Setup

1. **Install the ZIP package through the current Agent's Skill manager**

   The installation layer must extract the single top-level
   `alibabacloud-smc-migration/` directory without flattening paths. Do not run
   ad-hoc download or extraction commands during a migration conversation.

2. **Call the launcher** — the first call checks the exact dependency versions and creates an isolated `.venv` in the Skill root when needed:

   ```powershell
   scripts\smc.cmd detect_credentials "{}"
   ```

3. Subsequent calls reuse the verified environment while its host-specific dependency pins, Python ABI, OS, and architecture remain compatible.

The bootstrap never installs dependencies into the system Python. A verified Python runtime bundled by an Agent platform can be used directly. Otherwise, missing venv support or package network access produces a structured recovery error.

## Optional Manual Initialization

Double-click `scripts\init-windows.bat` or run `scripts\setup.cmd`. The init script remains a compatibility alias. Both call the same standard-library `bootstrap.py` used by `smc.cmd`; neither contains an independent pip installation implementation. Manual initialization succeeds only after `smc.cmd diagnose_runtime` passes.

## Python Sources

- Python discovery supports platform-bundled Python, `python`, `python3`, and `py -3`
- Windows users may also consider using an embedded Python runtime version (package size approximately 50MB)
- Python 3.9+ is required
- The launcher selects `assets/requirements-legacy.txt` for 32-bit Python, including on 64-bit Windows, and `scripts/requirements.txt` for 64-bit Python.
