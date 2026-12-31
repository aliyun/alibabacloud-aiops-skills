# Template Variables

## Key-wrapping rule (HARD — applies to ALL transports)

Every template-variable **key** on the wire to BPStudio must be wrapped in
`${}`. This is enforced by the **service**, not the CLI — so it applies
identically to:

- Aliyun CLI (`aliyun bpstudio ... --variables '{"${k}":"v"}'`)
- Java SDK (`request.setVariables("{\"${k}\":\"v\"}")`)
- Python SDK / `aliyun-python-sdk-bpstudio`
- Raw OpenAPI HTTP calls

Values are plain strings. Numbers and booleans **should be serialized as
strings** (`"15"`, `"true"`) for cross-transport safety; the service
accepts native numbers in some paths but string is the safe form.

```jsonc
// ✅ Correct
{ "${ecs_count}": "3", "${ecs_instance_type}": "ecs.g7.large" }

// ❌ Wrong — plain keys (no ${})
{ "ecs_count": "3", "ecs_instance_type": "ecs.g7.large" }

// ❌ Wrong — real PDSA case observed 2026-05-15 (Java SDK call)
{ "CPFSMemorySize": 10240, "CPFSZoneId": "cn-beijing-i",
  "IntelligentComputingLingjunResourcesType": "ml.gu8tf.8.40xlarge",
  "cpfsIgnoreDeployment": true }
// → create-application returned 200 OK, but EVERY key was silently
//   dropped; deployed resources used template defaults, not user spec.
```

## Where variable keys come from (only one legitimate source)

| Source | Format | Use as key directly? |
|---|---|---|
| `get-template` `.Data.Variables[].Variable` | **Already `${}`-wrapped** (e.g. `${IntelligentComputingLingjunResourcesType}`) | ✅ **YES, copy verbatim** — this is the ONLY legitimate creation-time variable-key source |
| `get-template` `.Data.Variables[].Attribute` | Plain resource attribute name (e.g. `size`, `resource_type`, `count`) | ❌ **NO** — do not use as `--variables` key |
| User / PDSA brief field name (e.g. `IntelligentComputingLingjunResourcesType`, `CPFSMemorySize`) | Plain name, **no** `${}` | ❌ Must wrap with `${}` before sending |
| Business DSL / hand-typed schema notes | Plain name | ❌ Must wrap |
| `get-application-variables` response (C-query — see below) | Format-dependent (see note) | ❌ This is a **query** API for an existing app's actual values, **NOT** a creation-time variable discovery source. Don't use it as the entry point for finding what keys to pass. |

> **`get-application-variables` is a query API, not a variable-discovery entry point.** It returns
> what variables the app was *actually* created with (post-creation
> introspection / debugging). Creation-time variable discovery is always
> `get-template` → read `.Data.Variables[]` → use `Variable` (already
> `${}`-wrapped) verbatim as the key. `Attribute` is only the underlying
> resource attribute name and MUST NOT be used as the wire key.

> **Recovery flow exception:** when fixing a failed deployment via
> `re-config-application`, fetch the failed-resource variables from
> `get-application-variables-4-fail` and follow whatever key format that
> response returns (raw-print and read by eye per Rule 18; do not assume).

## Failure mode (read this before debugging "values not applied")

| Wire payload | Service response | Effect |
|---|---|---|
| `{"${k}":"v"}` (key wrapped) | 200 OK | ✅ Override applied |
| `{"k":"v"}` (key NOT wrapped) | **200 OK** (does NOT reject!) | ❌ **SILENT DROP** — every plain key is ignored; template defaults are used |
| `{"${unknown_k}":"v"}` (wrapped but key not in template) | depends on path; usually 200 OK | Override ignored (key unknown to template) |

**The dangerous case is row 2** — `create-application` returns success,
the application even reaches `Verified_Success` / `Valuating_Success`,
but the deployed resource specs don't match what the user asked for. The
discrepancy only surfaces when you compare:

```bash
# Post-create verification — MANDATORY when --variables was sent
aliyun bpstudio get-application-variables --app-id <id> --user-agent "..."
```

against your intended override set. If a key you sent is missing from
the response, it was silently dropped — most likely because the key was
not `${}`-wrapped on the wire.

## Passing rule (HARD) — DO NOT re-send defaults

Only pass variables that actually need to change. The backend automatically
applies the template's default value for any variable not present in the
`--variables` JSON.

| Case | What to put in `--variables` |
|---|---|
| User keeps default | **Omit this variable entirely** (or omit the flag altogether if every variable is default) |
| User overrides default | Include it with the new value |
| Variable has **no** default and is required | Include it; ask the user for a value first |
| Variable has **no** default and is optional | Omit unless the user wants to set it |

> Anti-pattern: "merge defaults into a complete JSON and resend everything."
> This bloats the command line and makes diffs unreadable. Just send the
> delta (plus no-default required fields).

## Discovery flow

1. Get the template's variable schema:
   ```bash
   aliyun bpstudio get-template --template-id <id> --user-agent "..."
   ```
   The response's `.Data.Variables[]` lists each `Variable` (the
   `${}`-wrapped wire key), `Attribute` (resource attribute name),
   `DataType`, `DefaultValue`, and `Options`.
2. Identify which variables (a) have no default and (b) the user wants to
   override. Those are the ONLY ones to include in `--variables`.
3. Use `Variable` **verbatim** as the JSON key (do not strip `${}` and
   re-add — copy as-is). Never use `Attribute` as the key.
4. Always confirm the final override set with the user before
   `create-application`.
5. **After** `create-application` succeeds, run `get-application-variables
   --app-id <id>` and compare with your intended set; any missing entry
   was silently dropped.

## Empty / all-default variables

If every variable has a default AND the user keeps every default,
**omit `--variables` entirely**. Do NOT send `--variables '{}'` as a
formality — it adds no value and some clients choke on empty-JSON quoting.

## Linkage (dynamic options)

Some variables depend on the value of others (region → AZ, AZ → cluster ID,
instance family → instance type). Use branch A:

```bash
aliyun bpstudio get-linkage-attributes-template \
  --template-id <id> \
  --target-variable '${zone_id}' \
  --variables '{"${region_id}":"cn-hangzhou"}' \
  --user-agent "..."
```

> Both `--template-id` and `--target-variable` are REQUIRED. `--target-variable` is the single variable whose linkage options you want (e.g. `${zone_id}` to query AZs valid for the chosen region). Pass already-decided variables in `--variables`.

### Dependency resolution (critical)

How to know which variables to pass in `--variables`:

1. Read the **target variable's `Options`** field from `get-template` — it describes which upstream variables this variable depends on (e.g. `${CPFSHPNZoneId}` Options mentions `${CPFSZoneId}`)
2. Resolve those upstream variables first (from user input / brief / their own linkage)
3. Pass them as `${}`-wrapped keys in `--variables` JSON

**If `--variables` is omitted or incomplete**, the API uses the upstream variables' `DefaultValue` to evaluate — returning options valid for the *default* context, NOT the user's actual context. This leads to wrong available-value lists.

Example: querying `${CPFSHPNZoneId}` valid clusters when user chose AZ `cn-beijing-i`:

```bash
aliyun bpstudio get-linkage-attributes-template \
  --template-id <id> \
  --target-variable '${CPFSHPNZoneId}' \
  --variables '{"${CPFSZoneId}":"cn-beijing-i"}' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Without `--variables`, API would query with `DefaultValue` of `${CPFSZoneId}` (e.g. `cn-beijing-d`), returning clusters for the wrong AZ.

## `instances` (reuse existing resources)

When the user wants to bind an existing cloud resource instead of creating a
new one:

```json
[
  {"node_type": "ecs", "node_name": "ecs-1", "id": "i-xxxxx"}
]
```

Unused: pass `--instances '[]'`.

## `area_id` — region selection & probing

There is **no API** to enumerate the regions a template supports. Each
template is authored against 1 or a few specific regions; the service
rejects `create-application` / `get-template` against unsupported regions
with a region error.

Rules for the agent:

1. **If the user did NOT specify a region** — omit `--area-id` entirely on
   `create-application`. The backend picks the template's default region.
   The agent should NOT invent a region (e.g. do not silently fill
   `cn-hangzhou`).
2. **If the user specified a region** — probe it first before creating the
   application:
   ```bash
   aliyun bpstudio get-template \
     --template-id <id> \
     --biz-region <region-id> \
     --user-agent "..."
   ```
   - Success → region is supported; pass the same `--area-id <region-id>`
     to `create-application`.
   - Error (region not supported / InvalidRegion / template not found for
     that region) → stop and ask the user to pick another region. Do NOT
     fall back to a guessed region.
3. **Validate-stage mismatch is still possible** (template-level probe
   passed but a specific resource doesn't support the AZ) — surfaces as
   `Verified_Failure` with a region error. Route to branch D for recovery.

## `application_name`

Account-scoped and unique. Duplicate name yields `DuplicateApplicationName`;
ask the user to pick a different one.
