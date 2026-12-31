# CLI Polling Guidance

BPStudio async APIs return immediately after kicking off work. You MUST poll for the final result. This document defines **what** to poll, **how to invoke the poll interactively**, and **when to bail out early**.

> **Platform note**: The polling logic is the same on all OS (Linux, macOS, Windows). Use your platform's native looping construct only in Auto-Poll mode (see below). **Never default to a blocking loop.**

---

## Pre-flight: Which APIs Even Need Polling?

Polling is for **async writes only**. Looping `get-application` on the wrong APIs / states wastes time and falsely trips Early-Bailout `NO_STATE_TRANSITION`.

| API | Sync / Async | Need polling? |
|---|---|---|
| `create-application` | **Sync** | **No** — returns `ApplicationId` immediately; resulting `Status` is `Modified` (= Create-initial / Modify-terminal). Do **not** poll waiting for `Modified` to change — it won't until the next API is called. Next action: call `validate-application`. |
| `delete-application` | — | **FORBIDDEN through this skill** — console only (see `G-release/README.md`) |
| `get-application` / `get-template` / `list-*` | Sync (read) | No |
| `validate-application` | **Async** | Yes — poll until `Verified_Success` / `Verified_Failure` |
| `valuate-application` | **Async** | Yes — poll until `Valuating_Success` / `Valuating_Failure` |
| `deploy-application` | **Async** | Yes — poll until `Deployed_*` (incl. `Partially_Deployed_Success`) |
| `release-application` | — | **FORBIDDEN through this skill** — console only (see `G-release/README.md`) |
| `modify-application` | **Async** | Yes — poll until `Modified_*` |
| `recover-application` (branch D) | **Async** | Yes |

**Common trap (empirically verified 2026-05-15, ApplicationId `AEC8MAYMJBC16BZA`)**: `create-application` returns success → `get-application` shows `Status: Modified` → agent loops `get-application` waiting for `Modified` to change → 3 rounds × ~10 s no transition → falsely raises `NO_STATE_TRANSITION`. The fix is **not** to wait longer; the fix is to call `validate-application` to push the app off the `Modified` terminal/initial state.

**Equivalent traps after each `*_Success` terminal of a poll** — `*_Success` is a stable terminal, NOT a hand-off:

- `Verified_Success` does not auto-progress to `Valuating` — must call `valuate-application`
- `Valuating_Success` does not auto-progress to `Deploying` — must call `deploy-application`
- `Deployed_Success` does not auto-progress anywhere — workflow ends (until the user calls `modify`, or releases/deletes via the CADT console)

**Rule**: when an `*_Success` terminal is reached, **stop polling immediately** and either (a) invoke the next async API per the workflow, or (b) end the workflow. Never keep `get-application`-looping past a terminal.

---

## Async Write Preconditions (MUST-DO before polling)

Before you even start polling, verify the async write was actually accepted by the backend:

1. **`--client-token` is mandatory on every token-enabled async write** (see `SKILL.md` Hard Rule 13). Generate a fresh lowercase UUID per call when the CLI exposes/requires this flag:
   ```bash
   CT=$(uuidgen | tr '[:upper:]' '[:lower:]')
   aliyun bpstudio <token-enabled-async-write> --application-id <id> --client-token "$CT" ...
   ```
   Without a fresh token on token-enabled async writes, the idempotency layer silently dedupes the call — response is `Code=200 Data=-1` but the backend does no work.

2. **Response body is an ACK, not a progress signal.** `Code=200 Data=-1` means "accepted" only if accompanied by a subsequent `Status` transition. If `Status` stays at the pre-call value, the request was silently dropped.

3. **Pre-call `Status` MUST be recorded** before invoking the write, so polling can detect "no transition". **Raw-output-first**: print the full `get-application` response and have the agent read `.Data.Status` by eye, then remember the value for the next-poll comparison. If a shell variable is unavoidable, use aliyun CLI's built-in JMESPath (NOT a stdin parser):
   ```bash
   # ✅ Recommended — raw print, agent reads .Data.Status with eyes
   aliyun bpstudio get-application --application-id <id> \
     --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
   # then the agent records:  PRE_STATUS = <value-read-from-raw-JSON>

   # ✅ Acceptable shell helper — built-in --output, single field, no post-parser
   PRE_STATUS=$(aliyun bpstudio get-application --application-id <id> \
     --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}" \
     --output cols=Data.Status --quiet)
   ```
   ❌ **Do NOT** pipe through `python3 -c "...data.get('Status','')..."` or `jq -r '.Data.Status // ""'` — when the field is absent or renamed they silently return `""`, causing every subsequent `[ "$PRE_STATUS" = "$NEW" ]` comparison to read "no transition" and falsely trip Early-Bailout `NO_STATE_TRANSITION` (or, worse, mask a real transition).

---

## Step-Wise Polling Protocol (DEFAULT MODE)

**Do NOT launch a blocking shell loop by default.** After every async write call:

1. **One independent command** `get-application --application-id <id>` — raw-print the full JSON; the agent reads `.Data.Status`.
2. On a terminal state → **stop immediately**, report the result, do not consume the remaining attempts.
3. On an intermediate state → sleep 5s → issue another `get-application` → re-evaluate.
4. **At most 6 rounds** (≤ 30s). Beyond that, stop and tell the user "still running; you can re-poll later".
5. If `Status` has NOT transitioned from pre-call value after the first snapshot → **do not continue polling**. Apply §Early-Bailout immediately (see below) to surface the probable root cause (missing `--client-token`, wrong precondition state, etc.).

**Forbidden**:
- `for i in {1..N}; do ... sleep; done` blocking loop — cannot exit early even when a terminal state is already reached mid-loop
- chaining multiple commands with `;`/`&&` in a single run_in_terminal — zsh paste echo + no way to observe intermediate state

❌ **WRONG** — every form below is forbidden:

```bash
for i in $(seq 1 6); do aliyun bpstudio get-application ... ; sleep 20; done
while [ ... ]; do ... ; sleep 5; done
aliyun bpstudio get-application ... && sleep 20 && aliyun bpstudio get-application ...
```

✅ **RIGHT** — one independent run_in_terminal per round, agent reads raw output and decides next round：

```bash
# round 1 (sleep may be prepended as a delay, but NO trailing API call)
sleep 5 && aliyun bpstudio get-application --application-id <id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
# agent eyes Status=Verifying → trigger round 2 in a NEW run_in_terminal
# round 2
sleep 5 && aliyun bpstudio get-application --application-id <id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
# Status=Verified_Success → stop, go to next step
```

This protocol is mandated by `SKILL.md` Hard Rule 14.

---

## Early-Bailout Multi-Signal Detection

When auto-polling (mode b) or validating a freshly-kicked async call, apply this bailout rule before wasting minutes of clock time:

**Signals to observe per poll** (from the same `get-application` response):

| Signal | Field | Meaning |
|---|---|---|
| `status_changed` | `.Data.Status` ≠ pre-call value | Backend picked up the task |
| `price_changed` | `len([p for p in .Data.PriceList if p.ChargeType not in ('Free',None)])` increased | Valuate is producing pricing rows |
| `resource_changed` | `len(.Data.ResourceList)` increased | Deploy is creating resources |
| `error_present` | `.Data.Error` is non-empty | Backend encountered a problem (surface and stop) |
| `percent_moved` | `.Data.DeployPercent` > 0 (deploy only) | Deploy is progressing |

**Bailout condition**: after **3 consecutive polls** (approx. 30 seconds) with ALL signals unchanged → abort with `NO_STATE_TRANSITION`. Do **not** retry silently. Enumerate root causes to the user:

1. **`--client-token` missing** on the async write → call was silently deduped. Fix: regenerate UUID, re-declare, re-confirm, re-invoke.
2. **Wrong precondition state**: e.g. trying to `valuate` on `Destroyed_Success`; trying to `deploy` on `Modified`. Check `references/_shared/application-states.md` state machine.
3. **Parameter missing / wrong**: run `aliyun bpstudio <cmd> --help` and compare against `references/_shared/related-commands.md`.
4. **Backend throttling / region-scoped issue**: pause, ask user to check CADT console, retry only after user decision.
5. **Request reached a different region**: check `--region` override or `~/.aliyun/config.json` default.

---

## Per-Branch Polling Tables

Token-enabled `Async trigger` rows below MUST include `--client-token <lowercase-uuid>` and every `aliyun bpstudio` command MUST include `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"`.

### B / D — Validate

| Parameter | Value |
|---|---|
| Async trigger | `aliyun bpstudio validate-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Pre-call Status (expected) | `Modified`, `Modified_Success` |
| Poll command | `aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Status field | `.Data.Status` |
| Intermediate | `Verifying` |
| Success value | `Verified_Success` |
| Failure value | `Verified_Failure` (extract `.Data.Error` + `.Data.Checklist[].Result=="Fail"`) |
| Default mode | **Step-wise** — one snapshot after ~15 s, then ask user |
| Auto-poll (on user request) | Interval 5 s / Max attempts 180 / Early-bailout enabled |

### B / D — Valuate

| Parameter | Value |
|---|---|
| Async trigger | `aliyun bpstudio valuate-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Pre-call Status (expected) | `Verified_Success`, `Verified_Success_In_Revision`, `Valuating_Success` (re-valuate) |
| Poll command | `aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Status field | `.Data.Status` |
| Intermediate | `Valuating` |
| Success value | `Valuating_Success` |
| Failure value | `Valuating_Failure` |
| Also verify | `.Data.PriceList` gains non-Free rows (e.g. ECS `PayAsYouGo`) |
| Default mode | **Step-wise** — one snapshot after ~10 s; if `Status` unchanged AND PriceList non-Free count == 0, IMMEDIATELY bailout (likely missing `--client-token`) |
| Auto-poll (on user request) | Interval 5 s / Max attempts 60 (5 min budget) / Early-bailout enabled |

### B / D — Deploy

| Parameter | Value |
|---|---|
| Async trigger | `aliyun bpstudio deploy-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Pre-call Status (expected) | `Valuating_Success` |
| Poll command | `aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Status field | `.Data.Status` |
| Intermediate | `Deploying` |
| Success value | `Deployed_Success` |
| Partial success | `Partially_Deployed_Success` → **not a failure**; show `.Data.ResourceList[]` + `.Data.Checklist[]` failed rows and route to branch D |
| Failure value | `Deployed_Failure` |
| Also verify | `.Data.DeployPercent` advances; `.Data.ResourceList` gains entries |
| Default mode | **Step-wise** — first snapshot after ~30 s, ask user whether to continue |
| Auto-poll (on user request) | Interval 10 s / Max attempts 240 (40 min budget) / Early-bailout enabled |

### E — Modify Spec

| Parameter | Value |
|---|---|
| Async trigger | `aliyun bpstudio modify-application-spec --application-id <app-id> --client-token <uuid> ... --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Poll command | `aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Status field | `.Data.Status` |
| Success value | `Modified_Success`, `Modified` (no-suffix variant also valid) |
| Failure value | `Modified_Failure` |
| Default mode | Step-wise — one snapshot, ask user |
| Auto-poll (on user request) | Interval 5 s / Max attempts 180 / Early-bailout enabled |

### G — Release / Delete (FORBIDDEN through this skill — NO polling)

> This skill NEVER runs `release-application` or `delete-application`, so there is nothing to poll. Both are irreversible and destroy real, billing cloud resources. Redirect the user to the CADT console: https://bpstudio.console.aliyun.com (see `G-release/README.md`).
>
> The only allowed call in branch G is the read-only `get-application` for impact display — split `.Data.ResourceList[]` by `ResourceType` (≠`Import` → console release destroys it; `Import` → only detached, keeps billing), then hand the console steps to the user.

### F — Async Execute Operations

| Parameter | Value |
|---|---|
| Async trigger | `aliyun bpstudio execute-operation-async --application-id <app-id> --service-type <type> --operation <op> --attributes '<json>' --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Poll command | `aliyun bpstudio get-execute-operation-result --operation-id <operation-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"` |
| Status field | `.Data.Status` |
| Success values | `Success`, `Succeeded`, `Completed` (case-insensitive) |
| Failure values | `Failed`, `Cancelled` |
| Default mode | Step-wise — one snapshot, ask user |
| Auto-poll (on user request) | Interval 5 s / Max attempts 120 (10 min budget) / Early-bailout enabled |

---

## Failure Handling (bare status is NOT enough)

Whenever a poll lands on a `*_Failure` terminal state, the agent MUST pull actionable detail from the same `get-application` response before reporting to the user. A bare `Verified_Failure` / `Valuating_Failure` / `Deployed_Failure` / `Modified_Failure` is useless.

Extract and display:

| From | Field | Why |
|---|---|---|
| `get-application` | `.Data.Error` | Top-level aggregate reason (human-readable) |
| `get-application` | `.Data.Checklist[]` where `Result == "Fail"` | Per-resource failure: `ResourceCode`, `ResourceName`, `Region`, `Specification`, `Remark` |
| `get-application` | `.Data.PriceList[]` (on `Valuating_Failure`) | Partial pricing may still be present for the resources that DID quote |
| `get-application` | `.Data.ResourceList[]` (on `Deployed_Failure` / `Partially_Deployed_Success`) | Per-resource actual state; contrast with `Checklist` |
| `get-application` | `.Data.AreaId` | Confirm which region the backend actually picked — often the surprise |

**Never auto-retry the failed async command.** Ask the user first; for `Verified_Failure` caused by template defects (missing security group etc.), retries without template fixes will loop. For variable-level failures route to branch D (recover / modify-application), not a fresh `create-application` (which would collide on `--name`).

---

## Timeout / Bailout Handling

On Early-Bailout (`NO_STATE_TRANSITION`) or timeout:

1. Show the user the **last known status** + all multi-signal values (`PriceList.non-Free.count`, `ResourceList.count`, `Error`, `DeployPercent`).
2. List the root-cause candidates from §Early-Bailout.
3. Resume command (non-destructive, safe to re-run at any time):
   ```bash
   aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
   ```
4. Point the user to CADT console: `https://bpstudio.console.aliyun.com/`
5. **Do not** restart the write operation automatically — the original async task may still be running server-side, and a retry without `--client-token` regeneration may be silently deduped (again).
