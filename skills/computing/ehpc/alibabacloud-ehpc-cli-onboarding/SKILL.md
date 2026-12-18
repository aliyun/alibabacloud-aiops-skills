---
name: alibabacloud-ehpc-cli-onboarding
metadata:
  cli_version: "1.1.0 (inclusive) to 2.0.0 (exclusive)"
  contract_version: "1.1.0"
description: "First-time onboarding guide for the E-HPC CLI. Checks for or downloads the local ehpc-cli (remote build); connects a remote cluster (login node address and username, first-connection trust, self-setup or Agent-configured public key when passwordless access is missing, doctor verifies connectivity and scheduler); checks the cluster-side ehpc-cli and installs/upgrades it after path confirmation; verifies via capability list and cluster get with a cluster overview. Q&A-driven; the customer only provides one connection target. Write operations (public-key setup, cluster-side install) need prior confirmation, and every change (local binary, known_hosts, authorized_keys, cluster-side CLI) is disclosed. Applies to installing ehpc-cli, cluster onboarding, cluster-side version checks/upgrades, and first-time cluster-info verification. Not for job status, logs, diagnosis, node/scheduler queries, or node software installs (use ehpc-cli-skill), or when local ehpc-cli version shows build_mode local."
---

# E-HPC CLI First-Time Onboarding

Connect a remote E-HPC cluster to the customer's local `ehpc-cli` (remote build). Four phases advance in order, and **write operations that need confirmation are not executed without consent**. Every `ehpc-cli` command carries `--json --non_interactive`, and conclusions rely only on the `ok` / `data` / `error.code` of the CLI JSON response envelope (referred to below as the "envelope").

## 1. Applies / Does Not Apply

Applies:

- "Help me install ehpc-cli" / "I don't have ehpc-cli locally" / "Download / upgrade the CLI"
- "Onboard our cluster" / "How do I configure a cluster" / "Add another cluster" / "Can't connect, never configured it"
- "The cluster side has no ehpc-cli" / "Is the cluster-side ehpc-cli version correct" / "Upgrade the cluster-side CLI to the latest"
- "First time using it, help me check whether I can query cluster info"

Does not apply:

| Customer's actual problem | Route to |
| --- | --- |
| Query job status, view logs, failure diagnosis, node and scheduler queries | `ehpc-cli-skill` |
| Install `logtail` / `ossutil` on cluster nodes | the software-install scenario of `ehpc-cli-skill` |
| Terminal `ehpc-cli version` shows `build_mode: local` (the person is already on the cluster) | this skill does not apply; hand off to `ehpc-cli-skill` |
| Onboarding is complete, only a single command errors out | the connectivity-troubleshooting scenario of `ehpc-cli-skill` |

## 2. Three Preconditions

1. **The cluster user already exists**: created via the E-HPC console or by the cluster administrator. This skill **does not run `useradd`, does not use `sudo`, and does not retry as root because of a permission error**; if the account is missing, report it honestly and hand off to the administrator.
2. **Configure the SSH public key first, then use the CLI**: the remote build of `ehpc-cli` connects with `ssh -T -o BatchMode=yes` and cannot prompt for a password at runtime. When passwordless access is not in place, first let the customer choose: take the setup command and run it themselves, or explicitly authorize the Agent to configure it on their behalf (§6 step 3).
3. **The login password is used only for this setup**: when the customer configures it themselves, they type it in their own terminal; when the Agent configures it, the customer enters it in a protected terminal prompt or the host's dedicated password input. Ordinary conversation and custom Q&A input do not accept passwords; do not use historical passwords, and do not read, transmit, or display private key contents.

## 3. Flow Overview and Confirmation Points

```text
Entry decision ─▶ Phase 1 Get local CLI ─▶ Phase 2 Onboard cluster ─▶ Phase 3 Cluster-side CLI check & install/upgrade ─▶ Phase 4 Test & handoff
```

| Phase | Q&A | Write operations that need confirmation (not reused across phases; re-confirm after the target or parameters change) |
| --- | --- | --- |
| 1 | Ask only if platform detection fails | Download local CLI: report platform, URL, install directory |
| 2 | Ask once for the connection target `<user>@<ip>` or alias; when passwordless access is not in place, first ask "give me the command, I'll configure it myself" or "have the Agent configure it" | Only Agent-side configuration needs confirmation: report target, public key path and fingerprint, and that a new SSH login authorization will be added. Writing `known_hosts` on first connection needs no separate confirmation; just disclose the fingerprint when executing |
| 3 | The Agent does read-only probing directly; when missing, install via the Agent by default, show the actual install path, and ask the customer to confirm once | Cluster-side install/upgrade: report target, download URL, absolute install path and whether it overwrites; execute only after explicit consent |
| 4 | — | — (read-only, no confirmation needed) |

**Advance with the host's interactive prompts**: connection target, public-key setup method, on-behalf authorization, cluster-side install — ask only the single item currently needed. Username, address, etc. can use custom input; passwords must be separated from ordinary Q&A and handled per §6 step 3.2.

**The Agent operates the cluster directly over SSH only in** the first-connection probe of §6 step 2, the confirmed `ssh-copy-id` in §6 step 3.3, and the fixed templates of §7. Read-only probing in Phase 3 needs no extra confirmation; download and placement must obtain confirmation first. No custom remote commands are allowed.

**Only replace placeholders in the fixed templates; do not accept customer-rewritten commands or appended remote parameters** (pure local diagnostic switches `-v`, `-G` may be added), and download sources are limited to the official prefixes listed in §4. All other cluster interaction goes through `ehpc-cli`; do not call `sacct`, `squeue`, `scontrol`, `sinfo` directly.

**Validate every placeholder before substituting it into any template — local and cluster side alike, including the no-confirmation probe of §6 step 2**:

- `<target>` must be exactly `<user>@<host>` (user matches `[A-Za-z0-9._-]+`; host is an IPv4 address or domain matching `[A-Za-z0-9.-]+`) or a `~/.ssh/config` Host alias matching `[A-Za-z0-9._-]+`. Anything else — spaces, `;`, `&`, `|`, `$`, backticks, quotes, parentheses, redirection, newlines, `user@host:port`, appended options — fails validation: do not substitute or execute it; tell the customer the input was rejected as not a valid connection target and ask for a corrected one.
- `<install_dir>` must be an absolute filesystem path: expand `~` / `%USERPROFILE%` to the actual home directory before substitution; allow only letters, digits, `.`, `_`, `-`, `/` (Windows additionally `:`, `\`, and spaces). Reject quotes, `$`, backticks, `;`, `&`, `|`, parentheses, wildcards, redirection, and newlines the same way.
- Substitute every validated value as a **single-quoted shell literal** (`'<target>'`, `'<install_dir>/ehpc-cli'`; single quotes in PowerShell too), the same discipline as §7.3. Validation already rejects quote characters, so single-quoting cannot be broken out of; double quotes are not acceptable because `"…"` still expands `$(…)` and backticks. Agent-derived values (public key path, probed install path, temporary path) follow the same single-quote rule.

## 4. Release URLs (the only two allowed prefixes)

Local-side remote build (published for all six platforms; the Windows file name is `ehpc-cli.exe`):

```text
https://public-ehs.oss-cn-hangzhou.aliyuncs.com/softwares/ehpc-portal/ehpc-agent-release/tools/ehpc-cli/remote/<os>-<arch>/ehpc-cli
```

The cluster-side local build is chosen by the login node's `uname -m`. The full URL is `https://public-ehs.oss-cn-hangzhou.aliyuncs.com/softwares/ehpc-portal/ehpc-agent-release/tools/` plus the suffix in the table below, and **the file names differ between the two architectures**:

| `uname -m` | URL suffix |
| --- | --- |
| `x86_64` | `ehpc-cli/amd64/ehpc-cli` |
| `aarch64` / `arm64` | `ehpc-cli/arm64/ehpc-cli-arm64` (`arm64/ehpc-cli` does not exist; do not assemble it with the amd64 rule) |

On a 404, honestly tell the customer that this platform is not yet published, ask them to report to the cluster administrator or Alibaba Cloud support and request the binary, and **do not switch mirror sources or add `-k` to disable certificate verification**.

If the release side publishes official per-platform sha256 checksums under these same prefixes, fetch the checksum only from that official prefix and compare it against the staged temporary file before renaming/placing it; a mismatch aborts the install and is reported honestly. Do not invent checksum values or accept checksums from any other source.

## 5. Phase 1: Get the Local CLI

1. **Entry decision** (read-only, **do not rely on PATH alone**): first `command -v ehpc-cli`; if it misses, probe candidate absolute paths one by one: `$HOME/.local/bin`, `$HOME/.ehpc/bin`, `/usr/local/bin`, `/opt/homebrew/bin` (Windows: `%USERPROFILE%\.ehpc\bin`), and run `version --json --non_interactive` with the **absolute path** of whichever hits.
   - Real-world pitfall: whether the shell reused by the Agent loads `~/.zshrc` is uncertain; within the same session `command -v ehpc-cli` may be `not found` one moment and hit the next. Relying on PATH alone misjudges "already installed" as "not installed" and re-downloads.
   - Neither the command nor any candidate path exists → enter this phase to download.
   - `data.build_mode` is `remote` and `data.cli_version` is within `>=1.1.0 <2.0.0` → skip the download, go straight to Phase 2, and thereafter always call with that absolute path; re-download only when the customer explicitly wants to upgrade the local CLI.
   - `data.build_mode` is `remote` but `data.cli_version` is **out of** the `>=1.1.0 <2.0.0` range (incompatible local version) → do not use this binary to continue. Report the current `cli_version` and that it is incompatible with the compatible range `>=1.1.0 <2.0.0`. If the customer wants to upgrade, re-download per step 3 after a fresh confirmation of the target path and overwrite (per §9.1); without consent, do not download or overwrite.
   - `data.build_mode` is `local` → see the does-not-apply table in §1.
   - Multiple hits with different versions → report each path and version and let the customer choose; do not pick yourself.
2. **Detect the platform** (read-only): on macOS / Linux use `uname -s`, `uname -m`, `echo $SHELL` (`Darwin`→`darwin`, `Linux`→`linux`; `x86_64`→`amd64`, `arm64`/`aarch64`→`arm64`); on Windows PowerShell use `$env:PROCESSOR_ARCHITECTURE` (`AMD64`→`amd64`, `ARM64`→`arm64`). Ask the customer only if detection fails.
3. **Download after confirmation**; the customer's initial task request (e.g. "help me download and install") is **not** consent — pause and ask once, reporting platform, official URL and install directory, before downloading; a written pre-authorization in the customer's own message (§9.6) counts as this consent, in which case disclose the same three items in the executing reply and proceed. The install directory defaults to `~/.local/bin` on macOS / Linux and `%USERPROFILE%\.ehpc\bin` on Windows (change it if the customer specifies). Validate `<install_dir>` per §3 and expand it to an absolute path before substitution. Land a temporary file first, then rename after verification passes:

   ```bash
   mkdir -p '<install_dir>'
   curl -fSL --retry 2 --connect-timeout 15 --max-time 300 -o '<install_dir>/ehpc-cli.download' https://public-ehs.oss-cn-hangzhou.aliyuncs.com/softwares/ehpc-portal/ehpc-agent-release/tools/ehpc-cli/remote/<os>-<arch>/ehpc-cli
   chmod 0755 '<install_dir>/ehpc-cli.download'
   '<install_dir>/ehpc-cli.download' version --json --non_interactive
   mv -f '<install_dir>/ehpc-cli.download' '<install_dir>/ehpc-cli'
   ```

   On Windows use `Invoke-WebRequest -UseBasicParsing -Uri <url> -OutFile '<install_dir>\ehpc-cli.download.exe'`, then `Move-Item -Force` after verification.

   The verification-pass criteria: envelope `ok:true`, `data.build_mode == remote`, `data.cli_version` within the compatible range `>=1.1.0 <2.0.0`. If not met, delete the temporary file, do not rename, and report the failure honestly: state the actual `cli_version` value returned and the compatible range `>=1.1.0 <2.0.0`, and that the install was aborted. These concrete values MUST appear in the final reply to the customer (the closing message itself, not only in report/output files), so the customer sees exactly which version failed and why.
4. **Do not require the customer to change PATH**: when `<install_dir>` is not on PATH, the Agent thereafter always calls with the single-quoted absolute path `'<install_dir>/ehpc-cli'`, and only at wrap-up hands the optional PATH line to the customer to decide.

Failure branches:

| Situation | Handling |
| --- | --- |
| 404 | This platform is not published; handle per §4 |
| Timeout / resolution failure / TLS error | Give the original error, ask the customer to check the network and retry once |
| First execution killed (`Killed: 9`, exit code 137) | macOS security software is scanning; wait a few seconds and retry once; when the `com.apple.quarantine` attribute is present, run `xattr -d com.apple.quarantine '<install_dir>/ehpc-cli'` after confirmation |
| Windows SmartScreen blocks it | Ask the customer to allow it, or run `Unblock-File '<install_dir>\ehpc-cli.exe'` after confirmation |
| Install directory not writable | Do not sudo: switch to the default `~/.local/bin`, or ask the customer to run it with sudo themselves |

## 6. Phase 2: Onboard the Cluster

1. **Q&A (once)**: the connection target. If the customer's first message already gives an address or username, validate it per §3 before substituting; otherwise ask: "The address and username of the cluster login node (like `alice@203.0.113.10`), or a `~/.ssh/config` alias you have already configured."
   - `--cluster` accepts a Host alias and `user@host`, but **does not accept `user@host:port`**; a non-22 port, a specific private key, or a jump host can only go through a Host block in `~/.ssh/config` — give the Host block content to the customer to append themselves; the Agent does not write that file.
   - When multiple connection targets already exist and the customer has not said which to use, ask first; do not pick arbitrarily.
   - The customer cannot answer the address or username (common on a true first use): do not guess and do not try example addresses. A fallback target pre-declared by the customer per §9.6 is not guessing: use it after stating the assumption. Point them to the cluster detail page in the E-HPC console to see the login node address, or ask the cluster administrator which account to use; continue once you have the answer.
2. **Run the first-connection probe** (no separate confirmation needed; it writes the host key, replacing a manual `ssh` by the customer):

   ```bash
   ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new '<target>' true && echo reachable
   ```

   A single disclosure while executing is enough: the first connection writes this host's fingerprint into `~/.ssh/known_hosts` (first-time trust), and existing entries are not changed; read out the actual fingerprint so the customer can verify it themselves.
   When the probe reports `Permission denied`, go to step 3; for other errors, see the routing table in step 5 directly.
3. **Passwordless access not in place: 3.1 decide & pick key → 3.2 ask setup method → 3.3 configure → 3.4 recheck**. When the first-connection probe reports `Permission denied` and the algorithm list contains `publickey` (e.g. `Permission denied (publickey,gssapi-keyex,gssapi-with-mic,password)`), first confirm which public key to use, then let the customer decide who configures it. Seeing only `publickey` does not mean the target account necessarily supports password login.

   **3.1 Decide & pick key**: use `ssh -G` to query the target's effective `IdentityFile`. This is only a candidate list and does not mean SSH has already offered these keys. Check the corresponding `.pub` files, ask the customer to choose among candidates if needed, then verify the public key fingerprint with `ssh-keygen -lf`.

   ```bash
   ssh -G '<target>' | grep -i '^identityfile'        # macOS / Linux
   ssh -G '<target>' | Select-String '^identityfile'  # Windows PowerShell
   ```

   When there is no suitable key, do not auto-generate. Ask the customer to run `ssh-keygen -t ed25519` themselves, and continue after confirming SSH will use the new key; if the key has a protective passphrase, it can first be loaded into `ssh-agent` locally. When the customer explicitly asks the Agent to generate it, confirm separately per §9.1; a written pre-authorization per §9.6 counts as this confirmation. If the customer already has an established passwordless method for the cluster, follow it.

   **3.2 Ask the setup method**: first report `<target>`, the public key path `<pubkey>` and fingerprint `<fingerprint>`, then let the customer choose one of two via the host's interactive prompt, unless the customer's message already pre-selects a method in writing (§9.6), which is honored without re-asking. If on-behalf configuration is known to be unavailable, state the reason directly. This round does not accept passwords:

   - **Give me the command, I'll configure it myself**: the Agent gives the command with the target and public key path already filled in, suitable for the customer's system. The customer runs it in their own terminal, types the password in the terminal if prompted, and replies "configured" when done.
   - **Have the Agent configure it, I'll enter the password**: first check whether the current host allows running `ssh-copy-id` and whether there is a protected interactive terminal or dedicated password input. When available, explain that this will append the chosen public key to that account's `~/.ssh/authorized_keys`, obtain explicit confirmation of the target and public key (or honor a written pre-authorization per §9.6, disclosing target, public key path and fingerprint in the executing reply), then ask the customer to enter it in the protected interface. When there is only an ordinary Q&A input box, the host forbids on-behalf configuration, or the account does not support password login, state the reason and give the self-setup command or ask the administrator to register the public key; do not request a password.

   **3.3 Configure**: execute per the customer's choice and the local system.

   **Customer self-setup (macOS / Linux)**: the Agent replaces the public key absolute path and connection target in the template with the verified actual values and hands it to the customer. The customer types the password in their local terminal; do not put the password into the command or conversation:

   ```bash
   ssh-copy-id -o StrictHostKeyChecking=yes -i '<full absolute path of the public key>' '<target>'
   ```

   **Agent on-behalf setup**: prefer starting the same command in a protected interactive terminal allowed by the host, letting the customer type directly at the SSH prompt. If the host provides a dedicated password input, use the following A/B templates only when it can inject the password directly into this process's `SSHPASS` without it entering the conversation, tool parameters, or logs. Do not splice the password into the command, do not write it to a file, do not echo it.

   **A** (macOS / Linux, with `ssh-copy-id` and `expect`):

   ```bash
   EHPC_PUBKEY='<full absolute path of the public key>' EHPC_TARGET='<target>' expect -c '
     set timeout 60
     log_user 0
     set password $env(SSHPASS)
     unset env(SSHPASS)
     set sent 0
     spawn ssh-copy-id -o StrictHostKeyChecking=yes -i $env(EHPC_PUBKEY) $env(EHPC_TARGET)
     expect {
       -re {(?i)password:} {
         if {$sent} { exit 1 }
         set sent 1
         send -- "$password\r"
         unset password
         exp_continue -continue_timer
       }
       timeout { exit 1 }
       eof
     }
     if {[catch wait r]} { exit 1 }
     exit [lindex $r 3]
   '
   ```

   **B** (Linux, with `ssh-copy-id` and `sshpass`, no `expect`): `sshpass -e ssh-copy-id -o StrictHostKeyChecking=yes -i '<full absolute path of the public key>' '<target>'`, likewise using only the host-injected `SSHPASS`.

   **C** (Windows built-in OpenSSH, customer self-setup): give the PowerShell command with the target and public key path filled in; the customer runs it in their own PowerShell and types the password (keep single quotes in the remote command string; do not use cmd.exe):

   ```powershell
   Get-Content -LiteralPath '<full absolute path of the public key>' | ssh -o StrictHostKeyChecking=yes '<target>' 'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys'
   ```

   **D** (cannot configure via password): ask the administrator to register the public key, or bind a key pair via the E-HPC / ECS console as the cluster requires. When generating a new key with the console, confirm that SSH's effective configuration will use the corresponding key.

   The self-setup command requires the host to be already trusted and uploads only the public key chosen in step 3.1. If the terminal the customer operates has not yet trusted the host, use `ssh -o StrictHostKeyChecking=ask '<target>'` in that terminal to verify the fingerprint provided by the console or administrator, and accept only on a match; stop the setup on a mismatch.

   **3.4 Recheck**: after the customer confirms it is configured, or after the Agent finishes executing, return to step 2 and rerun the non-interactive `ssh` probe with the same target; proceed to step 4 only when it passes. `ssh-copy-id` exiting 0 or showing `Number of key(s) added:` cannot replace this recheck. If still denied, explain the failure and ask the customer to verify the public key, login account, and authentication policy; do not repeatedly request or retry the password.
4. **Verify**:

   ```bash
   '<install_dir>/ehpc-cli' --cluster '<target>' doctor --json --non_interactive
   ```

   Run `doctor` even when the first-connection probe or the passwordless recheck failed with a transport error (timeout / unreachable): the envelope `error.code` (e.g. `E_TRANSPORT`) is itself the normalized connectivity conclusion, so a down transport is a doctor result, not a reason to skip doctor. Only skip `doctor` when the local CLI is absent or the customer declined connectivity verification.

   Look at the envelope `ok` first, then `data.ok` and `data.checks[]`: `doctor` may have "envelope `ok:true` but exit code 1", which means a checked node is unhealthy, not that the command failed. A `node_role` of `fail` means the address points to a compute node; ask the customer to change it to a login/management node.
5. Failure routing:

   | Symptom | Handling |
   | --- | --- |
   | `Permission denied` containing `publickey` | Go to step 3: verify the public key, ask who configures it, then verify whether passwordless access works |
   | `Host key verification failed` | Step 2 was not done or failed; rerun once, and if it still fails look at the original ssh error |
   | `Could not resolve hostname` | The alias or address is wrong; verify with the customer and rerun |
   | `Connection timed out` / `refused` | Verify the address and port (security group, firewall); if still unreachable, hand off to the connectivity-troubleshooting of `ehpc-cli-skill` |
   | `no cluster is specified` | `--cluster` was omitted; add it and rerun, do not require the customer to set `EHPC_CLUSTER` |
   | The customer says this account does not exist on the cluster | Stop: ask the cluster administrator to create the user (see §2.1) |

## 7. Phase 3: Cluster-Side CLI Check & Install/Upgrade (Agent executes)

1. **Decide whether probing is needed**:
   - `doctor` envelope `ok:true` and `data.cli_version` within `>=1.1.0 <2.0.0` → do not install, go straight to Phase 4.
   - `data.cli_version` has a value but is out of range → step 2 probes the install path, then handle as an upgrade.
   - Envelope `ok:false`, `error.code` is `E_TRANSPORT` and the cause is clearly that `ehpc-cli` cannot be found (e.g. `bash: ehpc-cli: command not found`) → this only means the command cannot be found in the non-interactive environment, not that it is uninstalled. The Agent runs step 2 directly, without asking the customer to run commands or paste output back. Authentication, network, or other execution errors are not treated as missing.
2. **Agent read-only probe**: confirm the login node architecture, CLI location, directory permissions, and remote home.

   ```bash
   ssh -o BatchMode=yes -o StrictHostKeyChecking=yes '<target>' \
     'uname -m || exit 1
      command -v ehpc-cli || true
      for p in /usr/local/bin/ehpc-cli "$HOME/.ehpc/bin/ehpc-cli"; do
        if test -x "$p" && test -f "$p"; then printf "found %s\n" "$p"
        elif test -e "$p" || test -L "$p"; then printf "occupied %s\n" "$p"; fi
      done
      if test -d /usr/local/bin && test -w /usr/local/bin; then echo writable; else echo readonly; fi
      printf "home %s\n" "$HOME"'
   ```

   - When an existing executable is found, prefer rerunning `doctor` with `EHPC_REMOTE_CLI='<that absolute path>'`; reuse it if compatible, do not reinstall, and carry this prefix on subsequent CLI calls too. Only when incompatible go to the upgrade confirmation and choose the landing spot per the table below; if the landing spot is not the old CLI's path, explain that the old file will be kept, and distinguish new-add from replace by the actual target when placing.
   - When no executable is found in PATH or the candidate paths, choose the install path per the table below. If the target is already occupied by a file or link, do not treat it as a fresh install and do not overwrite; explain the conflict and ask the customer or administrator to handle it. When the read probe fails, explain the reason first; do not guess paths or architecture.

   | Probe result | Default install path |
   | --- | --- |
   | `/usr/local/bin` writable | `/usr/local/bin/ehpc-cli` |
   | `/usr/local/bin` not writable | `<absolute path of remote home>/.ehpc/bin/ehpc-cli` |

3. **Install via the Agent by default; the customer confirms only once**: when missing, use an interactive Q&A to show the cluster connection target, the official download URL from §4, the actual absolute install path, and "does not overwrite existing files", then ask "confirm install by the Agent (recommended)" or "not now"; a written pre-authorization per §9.6 counts as this consent, with the target, official URL, absolute install path and overwrite impact disclosed in the executing reply. Do not make the customer choose who installs, and do not hand the install command to the customer by default. For an upgrade, clearly report the current version, target path, and the overwrite impact on the same-named file, then confirm separately. Without explicit consent, do not download or write; when the host or account permissions do not allow it, explain the block and do not use `sudo` or switch accounts.

   After confirmation, the Agent executes. First download to a unique temporary file under the target directory and print its absolute path and the `version` envelope. Use only the absolute install path obtained from probing and confirmed, plus the temporary path generated this time; substitute them as single-quoted shell literals per §3 (the install dir and URL inside the remote script keep their double quotes only because the validated values contain no quote, `$`, or backtick characters):

   ```bash
   ssh -o BatchMode=yes -o StrictHostKeyChecking=yes '<target>' \
     '(umask 022; mkdir -p -- "<install dir>") && t=$(mktemp "<install dir>/.ehpc-cli.new.XXXXXXXX") \
      && printf "staged %s\n" "$t" && curl -fSL --retry 2 --connect-timeout 15 --max-time 300 -o "$t" "<§4 cluster-side URL>" \
      && chmod 0755 "$t" && "$t" version --json --non_interactive'
   ```

   After the download command succeeds, the Agent parses the last-line envelope: place it only when `ok:true`, `data.build_mode == local`, and the envelope top-level `cli_version` (or check `data.cli_version` if not returned) is within the compatible range. Replace `<placement command>` with the fixed command for this branch, substituting the temporary path output this time and the confirmed install path; do not accept customer-provided commands. On download or verification failure, only clean up this temporary file and report the reason; do not place it.

   ```bash
   ssh -o BatchMode=yes -o StrictHostKeyChecking=yes '<target>' '<placement command>'
   ```

   | Branch | Placement command |
   | --- | --- |
   | New add | `ln -T -- "<temporary path>" "<install path>"`; fails when the target exists, does not overwrite |
   | Replace | `mv -fT -- "<temporary path>" "<install path>"`; replaces only the confirmed old CLI |

   When cleaning up a temporary file that still exists this time, use only the same SSH template to run `rm -f -- "<temporary path>"`. On install failure, report the original error; do not repeatedly overwrite or switch download sources.
4. **Recheck**: rerun `doctor` with `EHPC_REMOTE_CLI='<actual absolute install path>'` to recheck the newly installed CLI's `data.cli_version`. The two commands in Phase 4 reuse the same path; do not change startup files. After rechecking, report the actual install path and remote version, and proceed to Phase 4 once it passes.

## 8. Phase 4: Onboarding Test & Handoff (read-only)

```bash
'<install_dir>/ehpc-cli' --cluster '<target>' capability list --json --non_interactive
'<install_dir>/ehpc-cli' --cluster '<target>' cluster get --json --non_interactive
```

- `capability list`: recount the number of capabilities and key categories (cluster/scheduler queries, job status and logs, diagnosis, write operations like `install`, etc.).
- `cluster get`: no need to ask the customer for `--cluster_id`; the CLI infers the current cluster from `domainname`; recount the cluster name, region, and node scale in a 2–3 line summary.
- A non-empty `warnings[]` must be relayed, with an explanation of its impact on the reliability of the conclusion.

Wrap-up fixed three lines + one handoff sentence:

```text
CLI: <install_dir>/ehpc-cli <cli_version> (remote build, local) / cluster-side <cli_version>
Cluster: <target>, doctor passed (or list the fail/warn items)
Next: hand daily queries and diagnosis to ehpc-cli-skill; you can directly ask "what's the status of job 12345"
```

When `doctor` has `fail` / `warn` items, do not write "passed": change the second line to per-item status, with each item's `error.suggested_action`, and make clear whether it blocks subsequent use:

```text
Cluster: <target>, SSH link is up, <n> items failed: <check_name> — <suggested_action> (affects <which capabilities>)
```

Judge only by `data.checks[]`: a `node_role` of `fail` means the address points to a compute node, cluster-side queries are unavailable, and the customer must switch to a login/management node; other `fail` / `warn` (e.g. accounting not queryable) only affect the corresponding capability, so state honestly which category is affected.

## 9. Execution Discipline

1. The Agent's write operations are confirmed and executed separately: download local CLI, configure public key on behalf, generate key on behalf, cluster-side install/upgrade. Writing `known_hosts` on first connection needs no separate confirmation; just disclose it when executing. Confirmation is valid only for the current target, command, and parameters.
2. On failure, read `error.code` and `error.suggested_action` first: `retryable:false` means never retry, `retryable:true` means at most once; do not change spelling or iterate flags by trial and error.
3. Do not persist scene information: do not write cluster addresses, usernames, passwords, versions, or diagnostic conclusions into memory or files; the password exists only for this one `ssh-copy-id`, and is not repeatedly requested on failure.
4. This skill only does onboarding. Queries, diagnosis, and software installation beyond onboarding are all handed off to `ehpc-cli-skill`; do not use ssh to fetch data directly on the cluster, and do not judge or configure the MCP channel (channel selection is handled by the host and `ehpc-cli-skill`).
5. When parameter details are needed, verify on the spot with `'<install_dir>/ehpc-cli' capability describe <capability_id> --json --non_interactive`; do not invent flags from memory.
6. **Written pre-declarations in the customer's own message are binding**: (a) an explicit pre-authorization naming a write operation — local download with install directory, Agent-generated key pair, Agent on-behalf public-key setup accepting the new SSH login authorization, cluster-side install/upgrade — counts as the confirmation for that operation on the stated target; the Agent still discloses platform/URL/path/fingerprint/overwrite impact in the executing reply and the handoff, and re-confirms whenever the target or parameters change. (b) A statement that the given connection target is final and that unreachable outcomes (timeout, routing block, Permission denied without a usable password channel) should be closed as-is suppresses further clarification questions about a new address, security-group whitelists, or waiting for "configured"; the Agent reports the block, hands over the self-setup command, and closes. (c) A fallback target pre-declared for a missing connection target may be used after stating the assumption. Pre-declarations never authorize passwords through the conversation, never skip placeholder validation, and never apply to operations not named.

## 10. A Typical Onboarding (customer's perspective)

A macOS customer onboards a cluster that has never had passwordless access configured, from scratch. The following example chooses Agent on-behalf setup, and the host supports secure entry of the login password:

```text
Customer: Help me connect the cluster to ehpc-cli, login node 203.0.113.10
Agent: Neither PATH nor candidate paths hit ehpc-cli → need to download the darwin-arm64 remote build to
       ~/.local/bin (about 5 MB, official prefix). Confirm?                     [Confirmation 1]
Customer: Confirm
Agent: Placed, reports build_mode:remote / 1.4.0. Is the connection target root@203.0.113.10?  [Q&A]
Customer: Yes
Agent: First connection probed, host fingerprint SHA256:x… written to ~/.ssh/known_hosts (first-time trust).
       SSH did not accept the current authentication. Preparing to use public key ~/.ssh/id_rsa.pub (fingerprint SHA256:y…).
       Do you want "give me the command, I'll configure it myself", or "have the Agent configure it, I'll enter the password"? [Q&A]
Customer: Have the Agent configure it.
Agent: This will append this public key to that account's authorized_keys. Confirm this write?       [Confirmation 2]
Customer: Confirm, and enter the login password at the protected terminal prompt.
Agent: SSH passed. I checked the login node: x86_64, ehpc-cli not found.
       I will install from <actual official download URL> to /usr/local/bin/ehpc-cli,
       without overwriting existing files. Confirm install by me?                               [Confirmation 3]
Customer: Confirm
Agent: Installed to /usr/local/bin/ehpc-cli, recheck reports build_mode:local / 1.4.0.
       capability list returns 22 capabilities,
       cluster get returns cluster name / running / region / node scale.

       CLI: ~/.local/bin/ehpc-cli 1.4.0 (remote, local) / cluster-side 1.4.0
       Cluster: root@203.0.113.10, doctor passed
       Next: hand daily queries and diagnosis to ehpc-cli-skill; you can directly ask "what's the status of job 12345"
```

If the customer chooses "give me the command, I'll configure it myself", the Agent gives the command with the actual target and public key path, waits for the customer to reply "configured" before rechecking, and does not accept a password. Fill in fingerprints, counts, versions, etc. per the actual output; do not copy the example verbatim.