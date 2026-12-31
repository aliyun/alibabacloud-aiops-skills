# Credential Flow (Aliyun CLI)

This skill uses the Aliyun CLI's built-in credential mechanism. Never expose AK/SK in output.

## Setup (one-time)

```bash
aliyun configure --profile default
```

Prompts for AccessKeyId, AccessKeySecret, Region (default `cn-hangzhou`), Language.

## Verify (per-session)

```bash
aliyun configure list
```

Check that `access_key_id` and `access_key_secret` are configured for the active profile. The output includes masked values — do NOT attempt to unmask or echo them.

## AI Mode (per-session, MANDATORY)

Before the first API call:

```bash
aliyun configure ai-mode enable
aliyun configure ai-mode set-user-agent --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

After session ends (normal, error, or cancellation):

```bash
aliyun configure ai-mode disable
```

## Hard Rules

1. **Never** output `$ALIBABA_CLOUD_ACCESS_KEY_ID` or equivalent.
2. **Never** run `aliyun configure set --access-key-id <literal>` in output.
3. **Never** echo AK/SK to log files, reports, or git repos.
4. Only use `aliyun configure list` to verify configuration exists.
5. If credentials are missing or expired, ask the user to re-run `aliyun configure`.
6. `ai-mode disable` is unconditional — even on error paths.

## Permission Pre-flight (MUST do AFTER credential check, BEFORE first write)

Valid credentials ≠ sufficient permissions. CADT proxies into many downstream
products; a RAM user that can `aliyun configure list` happily may still get
`NoPermission` on the first `bpstudio:CreateApplication` or `slb:CreateLoadBalancer`.
Before the first write call:

1. Read `references/_shared/ram-policies.md` §*Base Read Surfaces* and confirm the
   user's RAM policy grants every base read Action listed there (specific
   Actions only — never a wildcard, and never a broad all-actions managed
   policy as a shortcut).
2. Inspect the target template (`get-template --template-id <id>`).
   **Print the raw JSON to the user-visible terminal first** (do NOT pipe
   through a parser that returns only a summary — `.Data.Resources[]` is
   often absent in `get-template` responses, and a parser hitting an
   absent field silently returns an empty set, leading the agent to
   fabricate the product list). Then derive products from
   `.Data.Variables[]` (primary, see `SKILL.md` *Per-Product Actions*);
   cross-check against `.Data.Resources[]` if present. Confirm the user's
   RAM policy grants the matching per-product Actions from
   §*Downstream Product Actions*.
3. If unsure, run the read-only probes in §*Permission Verification* of that
   doc — do NOT use `valuate-application` or `validate-application` as a probe;
   they are async writes that mutate application state.
4. On any `NoPermission` / `Forbidden.RAM` later, follow `SKILL.md` Hard Rule 17:
   stop, name the specific missing Action(s), wait for the user to update the
   policy in the RAM console, retry once.
