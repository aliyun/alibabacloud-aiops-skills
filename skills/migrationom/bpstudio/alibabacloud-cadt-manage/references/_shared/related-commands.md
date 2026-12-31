# Related Commands — BPStudio kebab-case Quick Reference

Full mapping of BPStudio OpenAPI names to Aliyun CLI kebab-case commands.

> **CRITICAL**: Every `aliyun bpstudio` call must carry `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"`. All command examples below include it explicitly.

---

## §A — Templates

```bash
# List templates (REQUIRED: --type private|public, --next-token int, --max-results 1..50, --order-type)
# Defaults: --max-results 10 (keep context short), --order-type 3 (system recommended; otherwise results are chaotic)
# --keyword matching rule (field-verified):
#   * Case-INSENSITIVE.
#   * The keyword must equal a SEMANTIC SEGMENT that actually appears in the template name as-is.
#     Template names may use ANY separator (or none): '-', '_', space, Chinese punctuation, digits, mixed —
#     do NOT hardcode '-' as the delimiter; what counts as a "segment" depends on the actual name.
#   * Concatenated phrases that mash up two non-adjacent segments → MISS.
#   * Multi-token (space-separated) keywords → MISS (CLI passes the whole string as one literal keyword; no fuzzy multi-token search).
#   * Substring of a segment → MISS (must be the whole segment).
#   * Strategy when the exact name is unknown — try LLM-driven progressive search:
#       1. Try ONE short single-segment keyword most likely to appear (e.g. "Lingjun" for AI-compute scenarios)
#       2. If 0 hits, try ANOTHER candidate semantic segment (e.g. "Beijing" by region, "PAI" by product)
#       3. If ALL candidate segments miss → drop --keyword ENTIRELY and list everything of that --type
#          (small --max-results page is fine; iterate --next-token), then read .Data[*] names by eye and pick
#   * Examples for a template named "PAI-Training-Lingjun-Beijing":
#       OK   "pai" / "PAI" / "Training" / "Lingjun" / "Beijing"      — single full segment present in the name, case-insensitive
#       MISS "BeijingLingjun"                                    — concatenation of non-adjacent segments
#       MISS "Beijing Lingjun"                                   — space-separated, becomes one literal keyword
#       MISS "Train"                                          — substring of a segment, not a whole segment
#   * Examples for hypothetical names with other delimiters (illustrating "delimiter not fixed"):
#       "ack_gpu_training_v2"      — segments by '_': "ack", "gpu", "training", "v2"
#       "RDS-HA Beijing Active-Active"      — segments by space: "RDS-HA", "Beijing", "Active-Active"
aliyun bpstudio list-template --type public --next-token 1 --max-results 10 --order-type 3 --keyword <one-segment> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get template detail + variables (REQUIRED: --template-id)
aliyun bpstudio get-template --template-id <id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get linkage attributes (REQUIRED: --target-variable, --template-id)
aliyun bpstudio get-linkage-attributes-template --template-id <id> --target-variable <var-name> --variables '<json>' --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Valuate template (REQUIRED: --client-token, --template-id)
aliyun bpstudio valuate-template --template-id <id> --client-token <uuid> --area-id <region> --variables '<json>' --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §B — Create / Validate / Valuate / Deploy

```bash
# Probe whether a template supports a specific region (ONLY if user asked for one; no API lists supported regions)
aliyun bpstudio get-template --template-id <id> --biz-region <region> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Create application from template (REQUIRED: --template-id, --name; --client-token strongly recommended for idempotency)
# --area-id   : OPTIONAL. Omit when user did NOT specify a region (backend uses template default). Only pass after the --biz-region probe above succeeded.
# --variables : DELTA ONLY. Include user overrides + no-default required vars. DO NOT resend defaults. Omit entirely when user keeps every default.
# --instances : OPTIONAL. Only when reusing existing resources; omit otherwise.
aliyun bpstudio create-application \
  --template-id <id> \
  --name '<app-name>' \
  --client-token <uuid> \
  [--area-id <probed-region>] \
  [--variables '{"${var_to_change}":"new-value"}'] \
  [--instances Id=<id> NodeName=<name> NodeType=<type>] \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Validate application (async → poll GetApplication for Verified_Success)
aliyun bpstudio validate-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Valuate application (async → poll for Valuating_Success)
aliyun bpstudio valuate-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Deploy application (async → poll for Deployed_Success)
aliyun bpstudio deploy-application --application-id <app-id> --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §C — Query

```bash
# List applications
aliyun bpstudio list-application --keyword <word> --next-token 1 --max-results 10 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get application detail (status, price, errors)
aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get current variables (NOTE: param is --app-id, NOT --application-id)
aliyun bpstudio get-application-variables --app-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §D — Recover

```bash
# Get variables of failed resources (NOTE: command is `-4-fail` with hyphens; param is --app-id, NOT --application-id)
aliyun bpstudio get-application-variables-4-fail --app-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# ReConfig application with fixed variables (NOTE: param is --app-id, NOT --application-id)
aliyun bpstudio re-config-application --app-id <app-id> --variables '<json>' --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Then re-run validate → valuate → deploy (same as §B)
```

---

## §E — Modify Spec

```bash
# Query available specs (REQUIRED: --application-id, --instance-id; --method-name optional, see CLI --help for full enum like describeResourcesModification/listAvailableClasses/...)
aliyun bpstudio query-instance-spec-4-modify --application-id <app-id> --instance-id <instance-id> --method-name <method> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Trigger modify pricing (REQUIRED: --application-id, --instance-id; param is --configuration not --new-spec)
aliyun bpstudio query-instance-price-4-modify --application-id <app-id> --instance-id <instance-id> --configuration key1=value1 key2=value2 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get price result (REQUIRED: --task-id; --application-id optional)
aliyun bpstudio get-result-4-query-instance-price-4-modify --task-id <task-id> --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Submit modify (REQUIRED: --application-id; --instance-spec is a list of {Configuration, InstanceId})
aliyun bpstudio modify-application-spec --application-id <app-id> --instance-spec InstanceId=<id> Configuration.key1=value1 Configuration.key2=value2 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get modify history (REQUIRED: --application-id; --next-token, --max-results paginate; default --max-results 10)
aliyun bpstudio get-resource-4-modify-record --application-id <app-id> --next-token 1 --max-results 10 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §F — Execute Operations

```bash
# List services
aliyun bpstudio list-services --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# List operations for a service (REQUIRED: --service-type)
aliyun bpstudio list-operations --service-type <service> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get operation parameter schema (REQUIRED: --operation, --service-type)
aliyun bpstudio get-operation-params --service-type <service> --operation <operation> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Execute sync operation (REQUIRED: --operation, --service-type; payload param is --attributes, NOT --params)
aliyun bpstudio execute-operation-sync --service-type <service> --operation <operation> --application-id <app-id> --attributes key1=value1 key2=value2 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Execute async operation (NOTE: command is `execute-operation-async` (single word), NOT `execute-operation-a-sync`)
aliyun bpstudio execute-operation-async --service-type <service> --operation <operation> --application-id <app-id> --attributes key1=value1 key2=value2 --client-token <uuid> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get async operation result (REQUIRED: --operation-id, NOT --task-id)
aliyun bpstudio get-execute-operation-result --operation-id <operation-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §G — Release / Delete (FORBIDDEN through this skill — console only, see `G-release/README.md`)

> **This skill NEVER runs `release-application` or `delete-application`.** Both are irreversible and destroy real, billing cloud resources. Guide the user to the CADT console: https://bpstudio.console.aliyun.com

```bash
# ALLOWED — read-only impact inspection only (changes nothing):
aliyun bpstudio get-application --application-id <app-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
# Read .Data.ResourceList[] and split by ResourceType:
#   ResourceType != "Import" (e.g. OpenApi)  -> console release will DESTROY it
#   ResourceType == "Import"                 -> console release only DETACHES it; stays alive & keeps billing

# FORBIDDEN — do NOT run these (shown only so you recognize the request):
#   aliyun bpstudio release-application ...   -> redirect to CADT console (Release)
#   aliyun bpstudio delete-application ...    -> redirect to CADT console (Delete)
```

---

## §I — Resource Group

```bash
# Change resource group
aliyun bpstudio change-resource-group \
  --resource-id <app-id-or-template-id> \
  --resource-type <Application|Template> \
  --new-resource-group-id <rg-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

---

## §K — Tags / Tasks

```bash
# List tag resources (REQUIRED: --biz-region-id, --resource-id (list, up to 50), --resource-type)
aliyun bpstudio list-tag-resources --biz-region-id <region> --resource-type <Application|Template> --resource-id <id1> <id2> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Create task (REQUIRED: --app-id, --process-id, --task-name. There is NO --task-type parameter.)
aliyun bpstudio create-task --app-id <app-id> --process-id <process-id> --task-name <name> --variables '<json>' --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Execute task (kicks off a previously created task; --task-id is int)
aliyun bpstudio execute-task --task-id <task-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# Get task
aliyun bpstudio get-task --task-id <task-id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```
