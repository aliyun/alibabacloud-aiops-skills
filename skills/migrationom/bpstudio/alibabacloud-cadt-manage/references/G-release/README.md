# Branch G · Release & Delete — FORBIDDEN, redirect to the CADT console

**This skill does NOT execute `release-application` or `delete-application`.** These two APIs destroy real, billing cloud resources across multiple downstream products and are irreversible. Per SKILL.md Hard Rule 12 and the "Forbidden Operations" section, the agent must NEVER run them, regardless of user confirmation. Instead: explain the impact with read-only calls, then guide the user to do it in the CADT console.

**Console**: https://bpstudio.console.aliyun.com

---

## Why forbidden

| API | CLI (do NOT run) | What it does | Reversible? |
|---|---|---|---|
| `ReleaseApplication` | `release-application` | Destroys the cloud resources in the application graph (ECS / VPC / SLB / RDS / …). May end in `Partially_Destroyed_Success`. | **NO** |
| `DeleteApplication` | `delete-application` | Deletes the CADT application record only. Live cloud resources become **orphans**. | Record gone forever |

Both are excluded from this skill because a single mistaken call can tear down a multi-product production footprint with no undo.

---

## TodoWrite

```
Task Progress:
- [ ] Recognize the release/delete intent (release / destroy / take offline / delete)
- [ ] Do NOT run release-application or delete-application (HARD FORBIDDEN)
- [ ] (optional) Read-only get-application to show what would be affected
- [ ] Split ResourceList by ResourceType: destroyed vs. detached-only
- [ ] Warn about orphans / continued billing for imported resources
- [ ] Give the CADT console link + step-by-step console guidance
- [ ] Generate branch G report (redirect outcome)
```

---

## Step 1 — Read-only impact inspection (optional, allowed)

You MAY call the read-only `get-application` to help the user understand what a console release would affect. This is a **read** call, not a write:

```bash
aliyun bpstudio get-application \
  --application-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Print the raw JSON to the user-visible terminal (SKILL.md Rule 18). Read `.Data.Name`, `.Data.Status`, `.Data.AreaId`, and `.Data.ResourceList[]` by eye.

## Step 2 — Split resources by `ResourceType` (NOT `Lifecycle`)

Every entry in `.Data.ResourceList[]` carries a `ResourceType` field — this is the reliable discriminator:

- **`ResourceType != "Import"`** (e.g. `OpenApi` = CADT-provisioned) → a console release **really destroys** the cloud resource.
- **`ResourceType == "Import"`** (user-owned, pre-existing resource added to the graph) → a console release **only detaches it from the graph**; the cloud resource stays alive and **keeps billing**.

`Lifecycle` is NOT reliable (`Lifecycle='Create'` appears on both origins). Present two explicit sections:

```
🔨 Console release will DESTROY (ResourceType≠Import, e.g. OpenApi, N items):
  - <ResourceName> [<ResourceCode>] <ResourceId>
🔗 Only detached from the graph; cloud resource kept and still billing (ResourceType=Import, M items):
  - <ResourceName> [<ResourceCode>] <ResourceId>
```

If any `Import` resource exists, warn: these M resources will remain on the cloud and keep billing after release — the user must clean them up manually via the per-service consoles if desired.

## Step 3 — Redirect to the CADT console

Give the user the exact console path and steps. Do NOT offer to run the CLI command yourself.

```
This skill does NOT execute release/delete (irreversible; destroys real, billing resources across multiple products). Complete it in the CADT console:

1. Open https://bpstudio.console.aliyun.com
2. Go to "My Applications", locate application <app-name> (<app-id>), region <AreaId>
3. Release resources: on the application detail page -> "Release", confirm as prompted (destroys the 🔨 N resources above; irreversible)
4. Delete the record (optional): after the release completes -> "Delete", removes the CADT application record
   ⚠️ If you skip release and delete directly, the 🔨 resources become orphans you must clean up yourself in each product console
5. If there are 🔗 Import resources: after release they remain and keep billing; handle them manually in the corresponding product console
```

---

## Step 4 — Report

Generate a Markdown report per `_shared/report-template.md` (Release/Delete **redirect** template). Must include:
- Statement that the skill does NOT execute release/delete
- Pre-inspection state + region + resource list (split by `ResourceType`)
- Orphan / continued-billing warnings (if any `Import` or if delete-without-release)
- The CADT console link + the step-by-step guidance given to the user

---

## Gotchas

- **Never run `release-application` or `delete-application`.** No confirmation, no emergency, no "the user insisted" overrides this. It is a hard forbidden operation.
- **Read-only `get-application` is allowed** for impact display — it changes nothing.
- **`ResourceType` (not `Lifecycle`)** decides destroy vs. detach. Always split the list.
- **Delete ≠ Release**: deleting the record without releasing leaves orphaned, still-billing cloud resources. Make this explicit in the console guidance.
- If the user actually wants to fix a failed deployment (not tear it down), route to branch D (`references/D-recover/README.md`) instead.
