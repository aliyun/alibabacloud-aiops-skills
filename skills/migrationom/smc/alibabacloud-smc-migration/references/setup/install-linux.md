# Linux / macOS Installation

## Automatic First-Call Setup

1. **Install the ZIP package through the current Agent's Skill manager**

   The package records deterministic modes: directories and the five POSIX launchers are `0755`;
   every other regular file is `0644`. Every archive member must satisfy `mode & 0o022 == 0`. An
   archive extractor must preserve those modes from ZIP Unix attributes. If a platform uses a generic
   archive library that does not preserve modes, its controlled installation layer must restore each
   entry's recorded mode while extracting; do not defer permission repair to a migration conversation.

2. **Call the launcher** — the first call checks the exact dependency versions and creates an isolated `.venv` in the Skill root when needed:

   ```bash
   <posix_smc_launcher> detect_credentials '{}'
   ```

3. Subsequent calls reuse the verified environment while its host-specific dependency pins, Python ABI, OS, and architecture remain compatible.

The bootstrap never installs dependencies into the system Python. If Python venv support or package
network access is unavailable, the launcher returns a structured recovery error.

### Dependency recovery contract

- `python_too_old`, `python_not_found`, and other `dependency_bootstrap_failed` results stop the
  migration conversation as a single environment blocker.
- Do not probe interpreters outside the launcher, search the filesystem, run a package manager, change
  `alternatives`, or replace the system `python3` symlink.
- The host's controlled Skill installation/update channel may provide Python 3.9+ or a managed runtime.
  After it does, retry the same wrapper once. `bootstrap.sh` checks `python3.13` through `python3.9`
  before `python3`, so an available `python3.11` is selected without changing system defaults.

## OpenClaw POSIX Adapter

Use the generated POSIX decision table in `references/command-reference.md`:

| Trusted identity | Invocation |
|---|---|
| `smcclaw` | Absolute `smc.sh` / `registry.sh` is token 1; no carrier |
| `openclaw` | `bash <absolute wrapper>` |
| other runtime | Directly execute a safe executable absolute wrapper; no scheduler identity |

If another runtime sees a non-executable wrapper, stop with `wrapper_not_executable`; do not
guess `bash`, `sh`, or another carrier. Ordinary launcher capability never grants persistent scheduler
capability.

Every `smc.sh` / `registry.sh` call reaches the shared POSIX bootstrap guard before Python starts.
The guard reads the actual wrapper and bootstrap file metadata and fails on symlinks, non-regular
files, and group/world write bits. Direct SMCClaw/generic execution also requires executable mode;
the protected OpenClaw host marker preserves its documented safe non-executable `bash` adapter.
A caller-provided mode value is never authoritative.

Scheduler identity is separate: `SMCCLAW_CLI=1` or `OPENCLAW_CLI=1` must already be inherited from
the matching host process. These markers are host-owned capabilities, not launcher JSON fields; never
prefix a command with an environment assignment or attempt to create a marker in the conversation.

Do not run ad-hoc permission, package-manager, download, or build commands to repair the Skill during
a migration conversation. Unsafe group/world-writable wrappers stop with a package/update error; they
must never be routed through the OpenClaw adapter as a bypass.

## Optional Manual Initialization

```bash
cd <skill-dir>
bash scripts/setup.sh
```

`init.sh` remains a compatibility alias for `setup.sh`. Both call the same standard-library `bootstrap.py` used by `smc.sh`; neither contains an independent pip installation implementation. Manual initialization succeeds only after `smc.sh diagnose_runtime` passes.

## Dependency Notes

- Python 3.9+
- requests (HTTP client for SMC ROA API calls)
- PyYAML (YAML frontmatter validation)
- cryptography (encrypted local connection credential storage)

The launcher selects `assets/requirements-legacy.txt` for macOS x86_64 Python (including Rosetta) and `scripts/requirements.txt` for native Apple Silicon and Linux. Both include `assets/requirements-common.txt`.
