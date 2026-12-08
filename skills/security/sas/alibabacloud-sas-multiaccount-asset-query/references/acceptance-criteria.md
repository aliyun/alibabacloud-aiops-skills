# Acceptance Criteria: alibabacloud-sas-multiaccount-asset-query

**Scenario**: SAS multi-account asset query (RD delegated query + xlsx aggregation)
**Purpose**: Skill testing acceptance criteria

Correct/incorrect pattern pairs. Any ❌ pattern means acceptance failure — correct it and re-execute.

---

## 1. CLI Plugin Mode Naming (product / action / flags all kebab-case)

✅ CORRECT:

```bash
aliyun sas describe-ai-asset-summary --resource-directory-account-id <member-AccountId> --region cn-shanghai --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/<session-id> skill-version/1.0.0"
aliyun sas get-cloud-asset-summary --region ap-southeast-1 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/<session-id> skill-version/1.0.0"
```

❌ INCORRECT:

```bash
# PascalCase action (the raw API name, e.g. DescribeAIAssetSummary) fails: not a valid api
# PascalCase flag (e.g. --ResourceDirectoryAccountId) fails: unknown flag — flags must be kebab-case
# Underscore action naming (describe_ai_asset_summary) does not exist
# Legacy RPC form for sts (raw GetCallerIdentity) is not allowed; plugin mode: aliyun sts get-caller-identity
```

Reason: in plugin mode the action = the API name converted to kebab-case, and flags likewise; mixing the legacy RPC form or PascalCase flags fails directly.

## 2. RD Delegated Query Parameter Usage

✅ CORRECT:

```bash
# Delegated member query: carry the gateway-level common parameter
aliyun sas describe-ai-asset-summary --resource-directory-account-id <member-AccountId> --region <region> --user-agent ...
# Target == caller itself: omit the RD parameter (the script decides automatically)
aliyun sas describe-ai-asset-summary --region <region> --user-agent ...
```

❌ INCORRECT:

```bash
# Error 1: creating a role / assume-role in the member account for delegation (the sts assume-role route is out of scope; introduces write operations)
# Error 2: passing the DA's own AccountId to the RD parameter (self queries must omit it)
# Error 3: using a business flag such as --account-id to impersonate the RD common parameter
```

Reason: RD delegation always goes through `--resource-directory-account-id`; the assume-role route is out of scope and widens the authorization surface.

## 3. Region Must Be User-Confirmed, One of Two

✅ CORRECT: ask the user where the business belongs, then pass `--region cn-shanghai` (Chinese mainland) or `--region ap-southeast-1` (international) explicitly.

❌ INCORRECT:

```bash
--region cn-hangzhou        # SAS has no such endpoint
# Defaulting to either value without confirmation; or omitting --region (the script's required choices reject it)
```

Reason: SAS is a centralized service with only two endpoints; `--region` is required with restricted choices in the scripts, and the agent must not assume on the user's behalf.

## 4. Credential Security

✅ CORRECT:

```bash
aliyun configure list       # the ONLY allowed credential status inspection
aliyun sts get-caller-identity --user-agent ...   # identity verification
```

❌ INCORRECT:

```bash
echo $ALIBABA_CLOUD_ACCESS_KEY_ID          # reading/echoing AK/SK is forbidden
aliyun configure set --access-key-id LTAI... --access-key-secret ...   # literal credentials in commands are forbidden
# Asking the user to paste AK/SK into the conversation
```

Reason: credentials always go through CLI profiles, configured by the user in their own terminal via `aliyun configure`; any plaintext key appearing in the session fails acceptance.

## 5. Observability (--user-agent / SKILL_SESSION_ID / skill-version)

✅ CORRECT:

```bash
# Every cloud API command run directly by the agent carries the full UA explicitly:
aliyun sas get-auth-summary --region <region> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/<32-char-hex> skill-version/1.0.0"
# Script invocations inject the session-id inline (scripts attach --user-agent automatically, version from the skill manifest):
SKILL_SESSION_ID=<32-char-hex> <skill-path>/scripts/.venv/bin/python <skill-path>/scripts/query.py --type ai-asset --region <region>
```

❌ INCORRECT:

```bash
aliyun configure ai-mode enable                       # deprecated: mutates the global CLI config
export ALIBABA_CLOUD_USER_AGENT=...                   # deprecated: does not survive across shells
aliyun sas get-auth-summary --region <region>         # cloud API command missing --user-agent
# UA missing the required skill-version/{skill-version} suffix
SKILL_SESSION_ID=<id> python3 query.py ...            # not using the scripts/.venv interpreter / relative-path invocation
```

Reason: the session-id is 32-char lowercase hex, reused for the whole session; all channels (CLI flag / script env) stay consistent, and the UA always ends with `skill-version/{skill-version}` derived from the skill manifest.

## 6. Read-Only Boundary

✅ CORRECT: only `describe-*` / `get-*` / `list-*` / `query-*` read APIs and local file processing; write operations (e.g., enabling multi-account governance) are guided to the user, never executed.

❌ INCORRECT:

```bash
aliyun sas enable-service-access-resource-directory ...   # write operation, never executed by this skill
aliyun sas mark-monitor-accounts ...                      # write operation
aliyun sas export-record / export-vul ...                 # bulk detail export belongs to the manage skill
```

Reason: this skill is fully read-only; any out-of-scope write or export fails acceptance.

## 7. Script Invocation & Artifact Location

✅ CORRECT:

```bash
# In the business working directory, absolute path + venv interpreter
<skill-path>/scripts/.venv/bin/python <skill-path>/scripts/accounts.py refresh --region <region>
```

❌ INCORRECT:

```bash
cd <skill-path>/scripts && python3 accounts.py refresh ...   # cd into scripts/ drifts the artifact location
python3 <skill-path>/scripts/query.py ...                    # without the venv, openpyxl may be missing
```

Reason: accounts.json / intermediate directories / xlsx must land in the agent's current working directory; entering scripts/ is allowed only for venv initialization.

## 8. check-warnings Required Parameters

✅ CORRECT: obtain the server UUID (and risk-id) from the user first, then execute:

```bash
SKILL_SESSION_ID=<id> $PY <skill-path>/scripts/query.py --type check-warnings --region <region> --account-id <member> --uuid <server-UUID> --risk-id <risk-item-ID>
```

❌ INCORRECT:

```bash
$PY query.py --type check-warnings --region <region>              # missing --uuid, the script aborts with an error
$PY query.py --type check-warnings --region <region> --uuid 00000000-0000-0000-0000-000000000000   # fabricated placeholder uuid
```

Reason: the uuid must come from the member's real assets or the user; parameter values must never be fabricated.

## 9. Error Handling & HITL

✅ CORRECT: single-member/single-API failures are recorded by the script (skipped/failed + error code) without aborting the batch; unrecoverable errors are reported in the standard format:

```
Operation failed — requires human intervention: [error reason].
Please verify permissions/parameters and retry.
```

❌ INCORRECT:

```text
"I cannot help" / refusal phrasing in any language        # refusal phrases are forbidden
Swallowing the original error code and only paraphrasing  # the complete original error (HTTP status + Code + Message) must be output first
The agent re-running failed commands / retrying with changed parameters  # no auto-retry (the script's internal bounded backoff is tool behavior, exempt)
Calling NeedBuy / FreeVersionNotPermit "RD unsupported"   # these are member edition/purchase issues, not RD permission issues
```

## 10. Data Integrity

✅ CORRECT: summary numbers are exact counts from per-record parsing of the manifest/raw JSON; field values are output verbatim; truncation is explicitly declared.

❌ INCORRECT:

```text
"approximately 1000 assets" / "about 5 members"      # estimation wording is forbidden
Hand-rewriting AccountId / DisplayName / error codes
Presenting an "exact total" after truncation
```