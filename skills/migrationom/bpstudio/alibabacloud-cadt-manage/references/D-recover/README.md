# Branch D · Variable Recovery & Redeploy

**CLI reference**: `references/_shared/related-commands.md` §D + §B
**Polling**: `references/_shared/polling-guidance.md`

Trigger: A previous deploy returned `Partially_Deployed_Success`.

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| Get fail variables | `get-application-variables-4-fail` | Sync |
| ReConfig | `re-config-application` | Sync |
| Validate | `validate-application` | Async |
| Valuate | `valuate-application` | Async |
| Deploy | `deploy-application` | Async |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites
- [ ] Get failed resource variables (get-application-variables-4-fail)
- [ ] Show current values and ask user for corrections
- [ ] ReConfig application with fixed variables
- [ ] Validate → poll to Verified_Success
- [ ] Valuate → poll to Valuating_Success
- [ ] Show pricing and ask user confirmation
- [ ] Deploy → poll to Deployed_Success
- [ ] Generate deploy report
- [ ] Disable AI mode
```

---

## Step 1 — Get failed variables

```bash
aliyun bpstudio get-application-variables-4-fail \
  --app-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI naming traps (verified):
> - Command is `get-application-variables-4-fail` (with the dash before `fail`, NOT `-4fail`).
> - Flag is `--app-id` (short form, NOT `--application-id`).

Present the variables of the failed resources. Highlight which ones differ from the app's current `get-application-variables`.

## Step 2 — User correction

Ask the user which variables to change. Remember: keys must be `${}`-wrapped.

## Step 3 — ReConfig

```bash
aliyun bpstudio re-config-application \
  --app-id <app-id> \
  --variables '<json>' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI naming trap: `re-config-application` uses `--app-id` (NOT `--application-id`).

## Step 4–7 — Same as Branch B

Re-run the validate → valuate → confirm → deploy pipeline from branch B.

Use the polling templates in `_shared/polling-guidance.md`.

## Gotchas

- `get-application-variables-4-fail` only returns variables related to the failed resources — not all app variables.
- ReConfig is synchronous but may transition the app to `Modifying` state briefly.
- Do not ReConfig without user confirmation on variable values.
- CLI naming traps for branch D commands (`get-application-variables-4-fail`, `re-config-application`): use `--app-id`, NOT `--application-id`.
