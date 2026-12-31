# Branch A · Template Browsing

**CLI reference**: `references/_shared/related-commands.md` §A

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| List | `aliyun bpstudio list-template` | Sync |
| Detail | `aliyun bpstudio get-template` | Sync |
| Linkage | `aliyun bpstudio get-linkage-attributes-template` | Sync |
| Valuate | `aliyun bpstudio valuate-template` | Sync |

---

## TodoWrite

```
Task Progress:
- [ ] Verify aliyun CLI & credentials (aliyun configure list)
- [ ] Enable AI mode (ai-mode enable + set-user-agent)
- [ ] List/search templates per user criteria
- [ ] Get template detail + variables
- [ ] (if user changes variable) Get linkage attributes
- [ ] (optional) Valuate template for price estimate
- [ ] Show result and suggest next branch
- [ ] Disable AI mode
```

---

## Step 1 — List / Search

```bash
# REQUIRED flags: --type (private|public), --next-token, --max-results (1..50)
# Default --max-results 10 (keep context short; only enlarge if user explicitly asks)
# --order-type ALWAYS 3 by default (system recommended). Without it, results are chaotic.
#   Override only on explicit user request: 1=latest update, 2=create time, 4=usage count.
aliyun bpstudio list-template \
  --type private \
  --next-token 1 --max-results 10 \
  --order-type 3 \
  --keyword '<search-term>' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Present results as a table: TemplateId / Name / Category / Status. Let the user pick one.

## Step 2 — Detail

```bash
aliyun bpstudio get-template \
  --template-id <id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

**Print the raw JSON in full to the user-visible terminal — do NOT pipe
through `python3 -c` / `jq` that returns only a parsed summary.**
`get-template` responses are field-unstable: `.Data.Resources[]` is
OFTEN ABSENT (only `.Data.Name`, `.Data.ImageURL`, `.Data.Variables[]`
are reliably present in many responses). A parser hitting an absent
field silently emits an empty set, the agent reads the empty summary
as ground truth, and falls back to fabricating product / permission
claims. After printing raw, the agent reads with eyes; a parser MAY be
added afterward only to highlight specific fields.

Extract and show:
- `template_name` (`.Data.Name`), `description`
- `variables[]` (`.Data.Variables[]` — `Variable` / type / required / default_value; `Variable` is the `${}`-wrapped wire key, `Attribute` is only the resource attribute name)
- **products derived from variable names** — `${IntelligentComputingLingjun*}` → PAI Lingjun; `${CPFS*}` → CPFS (NAS); `${OssBucketName}` → OSS; `${EcsInstance*}` / `${ImageId}` → ECS; `${VpcId}` / `${VSwitchId}` (if user-overridable) → VPC. See `SKILL.md` *Per-Product Bundle* for the full reverse-mapping rule.
- `.Data.Resources[]` IF present — bonus cross-check; otherwise derive from variables.

## Step 3 — Linkage (only when user picks from a dependent variable)

```bash
# REQUIRED: --target-variable (which variable to query options for), --template-id
aliyun bpstudio get-linkage-attributes-template \
  --template-id <id> \
  --target-variable <variable-name> \
  --variables '{"${region_id}":"cn-hangzhou"}' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Show the list of valid options for downstream variables. If a variable has no constraint, skip this step.

## Step 4 — Template-level Valuate (optional)

```bash
# REQUIRED: --client-token (idempotency UUID), --template-id
aliyun bpstudio valuate-template \
  --template-id <id> \
  --client-token <uuid> \
  --area-id <region> \
  --variables '<json>' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Display pricing in three columns (see `_shared/pricing-display.md`).

## Gotchas

- `get-template` may not return a `supported_regions` field in all CLI versions. Do **not** assume `cn-hangzhou` or any other region from an empty field; probe the requested region and require a non-empty `.Data.Variables[]` that contains the needed scenario variables before treating the template as usable.
- Template-level `valuate-template` is a rough estimate; application-level (branch B) is more accurate.
- Always confirm with the user which template to proceed with before branching to B.
- **`get-template` transient 403/8004**: unlike `get-application` where 403/8004 is the definitive "resource deleted" signal (see `_shared/polling-guidance.md`), `get-template` can return 403/8004 on CLI cold-start or network flicker even when the template is valid. **Retry policy**: on first 403/8004 from `get-template`, sleep 2s and retry exactly **once**. If the second call still fails with 403/8004, then treat as "not accessible" (template deleted, wrong id, or tenant has no permission) — do NOT loop retries.
