# Branch B · Create → Validate → Valuate → Deploy

**CLI reference**: `references/_shared/related-commands.md` §B
**Polling**: `references/_shared/polling-guidance.md`

## Phase overview

| Step | CLI command | Sync/Async | Poll |
|---|---|---|---|
| Get variables | `get-template` | Sync | — |
| Create | `create-application` | Sync (returns app id) | — |
| Validate | `validate-application` | Async | `get-application` → `Verified_Success` |
| Valuate | `valuate-application` | Async | `get-application` → `Valuating_Success` |
| Deploy | `deploy-application` | Async | `get-application` → `Deployed_Success` |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites (aliyun configure list, ai-mode enable)
- [ ] Read _shared/template-variables.md
- [ ] Get template variables from branch A or get-template
- [ ] Confirm merged variables + parameters with user
- [ ] Create application
- [ ] Validate → poll to Verified_Success
- [ ] Valuate → poll to Valuating_Success
- [ ] Show pricing (3 columns) and ask user confirmation
- [ ] Deploy → poll to Deployed_Success
- [ ] Generate deploy report
- [ ] Disable AI mode
```

---

## Step 1 — Get template variables (and probe region if user specified one)

```bash
# Basic fetch (no region probe)
aliyun bpstudio get-template \
  --template-id <id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Extract `Variables[]` from the output. For each variable note
`Variable` (key, already `${}`-wrapped), `DataType`, `DefaultValue`.

### Region probing (only if the user specified a region)

There is no API to list regions a template supports. If (and only if) the
user explicitly asked for a region, probe it with `--biz-region`:

```bash
aliyun bpstudio get-template \
  --template-id <id> \
  --biz-region <region-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

- Success with non-empty `.Data.Variables[]` that still contains the variables needed for this scenario → the region is usable; use `--area-id <region-id>` later.
- Success but `.Data.Variables[]` is empty or missing required scenario variables → treat as **not usable for this region/template**; stop and ask the user to pick another region or template. Do not create the application.
- Error (unsupported region / template not found in that region) → stop and
  ask the user to pick another region. Do NOT silently fall back.

If the user did not specify a region, skip probing entirely and omit
`--area-id` on create-application (the backend will use the template's
default region).

## Step 2 — Confirm with user

Echo back the minimal parameter set — only what will actually appear on the
command line:

- `--name` (REQUIRED, account-unique)
- `--area-id` — **only if the user specified a region** (and it passed the
  probe in Step 1). Omit otherwise.
- `--variables` — **only the delta**: variables the user wants to override,
  plus any variable with no `DefaultValue` that is required. If every
  variable keeps its default, OMIT this flag entirely. See
  `_shared/template-variables.md` “Passing rule”.
- `--instances` — only if the user wants to reuse existing cloud resources.
  Default: omit.
- `--client-token` — lowercase UUID, auto-generated. Linux/macOS:
  `uuidgen | tr '[:upper:]' '[:lower:]'`; Windows PowerShell:
  `[guid]::NewGuid().ToString().ToLower()`.

Ask the user to confirm the overrides (if any) explicitly before
continuing.

## Step 3 — Create

Assemble the command from the confirmed flags only. Do not include
`--area-id`, `--variables`, or `--instances` when they are not needed.

```bash
# Minimal form — user kept every default, no region override
aliyun bpstudio create-application \
  --template-id <id> \
  --name '<app-name>' \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# With overrides — include only the flags that are needed
aliyun bpstudio create-application \
  --template-id <id> \
  --name '<app-name>' \
  --area-id <probed-region> \
  --variables '{"${var_to_change}":"new-value"}' \
  --instances '[{"Id":"i-xxxx","NodeName":"ecs-1","NodeType":"ecs"}]' \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> Passing rule reminder: DO NOT re-send variable defaults. The backend fills
> them automatically. Only the delta goes into `--variables`.

Capture the `application_id` from the response. IDs look like an
uppercase-alphanumeric 16-char string (e.g. `EZW8FKSLUAHEQYIU`).

> **Important: the response shape is `Data: "<id-string>"`, NOT
> `Data.ApplicationId`.** `create-application` returns the ID directly as
> the `Data` field value. Example:
> ```json
> {"Code": 200, "Data": "EZW8FKSLUAHEQYIU", "Message": "", "RequestId": "..."}
> ```
> **Read it directly from the raw response** — the response body is 1
> short JSON object; the agent should print it in full and read `Data` by
> eye. If a one-line helper is needed, prefer aliyun CLI's built-in
> JMESPath (single field, no parser): `--output cols=Data`. Avoid
> `... | python3 -c "json.load(...)['Data']"` — same parser-eats-output
> family that bites elsewhere in this skill (see `SKILL.md` Hard Rule on
> raw-output-first).
> (Other CADT APIs such as `get-application` wrap results in
> `Data: { ...fields... }` — don't confuse them.)
>
> If extraction fails, show the full response to the user.

### Step 3.5 — Report the actual region back to the user

Immediately after `create-application` succeeds, call `get-application`
once and **print the real `Data.AreaId`** to the user. When the agent
omitted `--area-id` (the common case), the backend picks the template's
default region, which is **NOT always `cn-hangzhou`** — empirically it can
be `cn-beijing`, `cn-shanghai`, etc. Showing the real region avoids
silent surprises at Valuate/Deploy time.

```bash
aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
# then echo to the user, e.g.:
#   → Region (resolved by backend): cn-beijing
```

## Step 4 — Validate

```bash
aliyun bpstudio validate-application \
  --application-id <app-id> \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Now poll for completion. See `references/_shared/polling-guidance.md` for parameters: poll with `get-application`, check `.Data.Status` for `Verified_Success` / `Verified_Failure`, interval 5s, max 180 attempts (15 min).

### On `Verified_Failure` — diagnose before bailing

A bare “Verified_Failure” is useless to the user. Always extract and
display the real diagnostic fields from `get-application`:

| Field | Meaning | How to use |
|---|---|---|
| `.Data.Error` | Short human-readable aggregate reason | Show verbatim |
| `.Data.Checklist[]` where `.Result == "Fail"` | Per-resource failure with `ResourceCode`, `ResourceName`, `Remark`, `Region`, `Specification` | Render as a small table |
| `.Data.AreaId` | Region the backend actually chose | Confirm this matches user expectation |

**Raw-output-first — DO NOT pipe into a parser.** `get-application`'s
field set is response-dependent; a `python3 -c "...data.get('Checklist')..."`
or `jq '.Data.Checklist[]'` block that hits an absent / renamed field
silently emits an empty result, leading the agent to declare "no failure
detail" while the user can clearly see one in the raw JSON. The correct
flow is:

```bash
# ✅ DO — print the full response, agent reads with eyes
aliyun bpstudio get-application \
  --application-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Then the agent **reads the raw JSON directly** and renders the Failure
table by hand from the visible `.Data.Error` + `.Data.Checklist[]`
entries. If a quick narrowing helper is desired, prefer the aliyun CLI
built-in JMESPath (same field names as the SDK, not a post-parser):

```bash
# Optional secondary helper — built-in JMESPath, NOT a stdin parser
aliyun bpstudio get-application --application-id <app-id> \
  --output cols=Data.Error,Data.AreaId \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Anti-pattern (forbidden):

```bash
# ❌ DO NOT — parser silently swallows absent fields
aliyun bpstudio get-application --application-id <app-id> 2>&1 | python3 -c "
import json, sys
d = json.load(sys.stdin)
for c in (d['Data'].get('Checklist') or []):  # ← swallows missing field as []
    ...
"
```

**Common failure categories (observed in real runs):**

| Symptom in `Remark` / `Error` | Root cause | Remediation |
|---|---|---|
| `Node has no security group configured` / similar “missing dependency” message | Template itself is incomplete (e.g. ECS without security group, VPC without vswitch) | Template defect. Fix the template in BPStudio console, or pick a different template. `create-application` retry will NOT help. |
| `region ... not supported` / `Instance type not available in AZ` | The resolved region / AZ does not offer the requested spec | Ask user for a different region (probe with `get-template --biz-region`) or different instance type (override via `--variables`). |
| Variable-level (e.g. disk size out of range, invalid enum) | User override is invalid | Route to branch D (recover) — call `modify-application` with corrected `--variables`, then re-validate. Do NOT re-`create-application`. |
| Quota / permission errors | RAM / quota limits | Show the error; user must fix outside CADT. |

**DO NOT re-run `create-application` on Verified_Failure.** The original
application record still holds the name; a second create with the same
name will collide (`DuplicateApplicationName`). Fix in place (branch D)
or destroy and restart (see Troubleshooting > “Cleaning up a failed
application”).

## Step 5 — Valuate

```bash
aliyun bpstudio valuate-application \
  --application-id <app-id> \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Now poll for completion: see `references/_shared/polling-guidance.md`, find **B / D — Valuate**. After it succeeds, extract `.Data.PriceList[]` from the response and display in three columns per `_shared/pricing-display.md`.

### On `Valuating_Failure` — diagnose

Same pattern as Validate: pull `.Data.Error`, `.Data.Checklist[Result=Fail]`
and any `.Data.PriceList[]` entries already partially computed (even a
failed quote sometimes returns prices for the resources that did quote
successfully — useful context for the user). Then classify by the table
above. Do not auto-retry.

## Step 6 — Deploy (user confirmation REQUIRED)

**Hard gate**: Show pricing first, wait for explicit confirmation from the user.

```bash
aliyun bpstudio deploy-application \
  --application-id <app-id> \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Poll for completion. See `references/_shared/polling-guidance.md`, table **B / D — Deploy**: check `.Data.Status` for `Deployed_Success` / `Partially_Deployed_Success` / `Deployed_Failure`, interval 10s, max 240 attempts (40 min).

The polling guide already documents that `Partially_Deployed_Success` is NOT a failure — show `resource_errors[]` and proceed to **On Partially_Deployed_Success** below.

## Step 7 — Report

Generate a Markdown report per `_shared/report-template.md` (Deploy template).

## On Partially_Deployed_Success

Route to branch D (recover). Tell the user:
```
Partially deployed. See resource_errors[] in the get-application output for the failed resources.
Do you want to enter the recovery phase (branch D)?
```

## Gotchas

- `--client-token` must be unique per write call. Generate a lowercase UUID:
  - Linux/macOS: `uuidgen | tr '[:upper:]' '[:lower:]'`
  - Windows PowerShell: `[guid]::NewGuid().ToString().ToLower()`
- Polling may take up to 40 min; warn the user about the duration before starting.
- `Partially_Deployed_Success` is not failure — don't retry deploy, go to branch D.
- **DO NOT re-send template variable defaults.** Only send the delta in
  `--variables`. Backend applies defaults automatically. See
  `_shared/template-variables.md` “Passing rule”.
- **DO NOT silently guess `--area-id`.** If the user did not specify a region,
  omit the flag — the backend picks the template default. If the user did
  specify, probe it with `get-template --biz-region <r>` first, and stop if
  the probe errors, returns empty `.Data.Variables[]`, or no longer contains
  the variables required by the chosen scenario. Never hard-code `cn-hangzhou`
  as a silent fallback.
- **Always surface `.Data.Error` and failed `.Data.Checklist[]` items on
  any `*_Failure` status.** The bare status name is not actionable.
- **DO NOT retry `create-application` after Verified_Failure** — the
  application name is now taken. Fix in place (branch D) or destroy
  first (see below).

## Troubleshooting

### Cleaning up a failed application — console only (release/delete FORBIDDEN)

`Verified_Failure` / `Valuating_Failure` on a freshly created app means
**no cloud resources exist yet** — only the CADT record and the reserved
`--name`. This skill does **NOT** delete or release anything. Guide the
user to the CADT console:

1. Open https://bpstudio.console.aliyun.com
2. Find the failed application `<app-id>`.
3. Never deployed (`Verified_Failure` / `Valuating_Failure` / `*_Success`
   pre-deploy) → **Delete Application** in the console is enough (no live cloud resources).
4. Already deployed (`Deployed_Failure` / `Partially_Deployed_Success` /
   `Deployed_Success`) → **Release Application** in the console first to destroy graph resources,
   then optionally delete the record. Deleting without releasing leaves
   **orphan resources that keep billing** — warn the user.

You MAY run the read-only `get-application` to show the current state and
resource impact before redirecting (see branch G). Consult
`_shared/application-states.md` → *Release / Delete — FORBIDDEN* for
state-by-state console guidance. Do NOT invoke
`release-application` / `delete-application` from this skill.
