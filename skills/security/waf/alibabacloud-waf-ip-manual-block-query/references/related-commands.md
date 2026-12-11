# Commands and SDK Fallback Entry Point

## Prefer the CLI and Verify Help First

The official scaffolding requires plugin mode (kebab-case) and a User-Agent. The plugin uses `--api-version` to distinguish the two API versions; the main CLI's `--version` is not the version parameter for this plugin. In the current plugin's static help, `RegionId` maps to `--biz-region-id`, while the client uses `--region` to select an endpoint. The two must match.

SESSION_ID and SKILL_VERSION come from the export block in the SKILL.md Installation section; reuse the resulting UA on every call.

```bash
aliyun waf-openapi describe-protection-module-rules --api-version 2019-09-10 --help --user-agent "$UA"
aliyun waf-openapi describe-defense-rules --api-version 2021-10-01 --help --user-agent "$UA"
```

If the host architecture does not match, the main CLI may print only its version and return 0; this does not mean help verification succeeded. Continue only after seeing the subcommand's complete parameters and format descriptions. Perform the same help verification for every operation in the table below that is actually used; do not substitute name conversion for actual verification.

| API Version | Candidate Operations (Must Be Verified Against Current Plugin Help) |
| --- | --- |
| 2019-09-10 | describe-instance-info, describe-domain-list, describe-domain, describe-protection-module-rules, describe-protection-module-status |
| 2021-10-01 | describe-instance, describe-defense-resources, describe-defense-resource, describe-defense-templates, describe-defense-template, describe-defense-rules, describe-defense-rule, describe-defense-resource-templates, describe-template-resources, describe-addresses, describe-pause-protection-status, describe-major-protection-black-ips |

General query form after verification against help:

```bash
aliyun waf-openapi describe-defense-rules --api-version 2021-10-01 \
  --region "$REGION" --biz-region-id "$REGION" --instance-id "$INSTANCE_ID" \
  --defense-type template --query "$QUERY_JSON" --page-number 1 --page-size 20 \
  --user-agent "$UA"
```

REGION, INSTANCE_ID, and QUERY_JSON must come from the confirmed scope and discovered templates. Do not add an unverified `--output json` (this plugin's --output may select table columns), and do not parse human-readable table output as raw API JSON. If the CLI cannot provide reliable, complete JSON, use the fallback entry point or pause.

## Read Errors Are Still Reads

Every business call above must use the plugin subcommand form. If the plugin is missing, install it (`aliyun plugin install --names aliyun-cli-waf-openapi`) and re-run the same lowercase command; never substitute a capitalized API name, because that is not plugin mode and the platform scan rejects it.

A non-2xx response from a verified plugin command is a real API error carrying a `RequestId`: preserve the code, message, and `RequestId` in the evidence, do not treat the command as if it never ran, and do not retry with guessed parameters or a widened scope. Only a complete, parsed response counts as retrieved data.

## SDK Fallback Entry Point

Use only when the CLI is unavailable and the SDK identity has been confirmed to belong to the same account. The SDK's default credential chain is not equivalent to a CLI profile; the script does not automatically read or convert CLI profiles.

`waf_read.py` validates the API version, API name, parameter types, and required parameters against the read-only API contract list declared by SKILL.md, then lazily loads the SDK. It uses fixed official HTTPS endpoints, does not accept custom endpoints, and does not support any write APIs.

### 1. Save a Parameter File

Create a separate JSON file in the current working directory, using official API field names. The following is only a synthetic example; do not call the API using the example instance:

```json
{
  "InstanceId": "waf-example-not-real",
  "DefenseType": "template",
  "Query": "{\"templateId\":123}"
}
```

Replace the example values with the confirmed instance and actual template. The script fills in RegionId based on `--region`; if RegionId is already present in the parameter file, it must match. See `api-workflow.md` for Query differences between versions; the script does not guess or rewrite Query on the user's behalf.

### 2. Local Preflight Check (No SDK or Credentials Required)

```bash
python3 scripts/waf_read.py --api-version 2021-10-01 --api DescribeDefenseRules \
  --region "$REGION" --params-file params.json --session-id "$SESSION_ID" --dry-run
```

`--dry-run` only validates and displays the request design. It does not access the cloud or prove that account permissions or business parameter semantics are correct.

### 3. Execute an Authorized Query

```bash
python3 scripts/waf_read.py --api-version 2021-10-01 --api DescribeDefenseRules \
  --region "$REGION" --params-file params.json --session-id "$SESSION_ID" \
  --all-pages --output results.json
```

- Only `--all-pages` automatically retrieves subsequent pages; it must start from the first page/an empty Token. By default, only one page is read, and the result may have `complete=false`.
- The output includes the version, region, parameters, complete raw pages, actual parameters for each page, request_count, and complete. `complete` applies only to **this individual API query**, not to the entire WAF query.
- `--output` requires an existing parent directory and a file that does not yet exist; it rejects overwrites and symbolic links. It saves the file with private permissions and writes only a summary to standard output.
- Without `--output`, standard output is limited to 64KiB. Exceeding this raises OutputRequired; output is not truncated to pretend success. For configuration collection, using a file from the start is recommended.
- The default limit is 1000 pages. Reaching the limit is reported as incomplete and does not automatically expand the scope; assess the data volume before adjusting it.
- If pagination is interrupted, the file retains the raw pages already retrieved, with ok=false/complete=false; this file cannot support a negative conclusion.
- Errors output only safe code/type/request_id values, without full stack traces, signed URLs, or credentials. Follow the installation guide if dependencies are missing; do not interpret DependencyMissing as an API returning no data.

### Instance Pause Status

For each verified WAF3 instance and region, save a separate parameter file containing only `InstanceId` with the confirmed value; do not reuse a template-rule parameter file. RegionId is injected from `--region`. After the same SDK identity confirmation described above:

```bash
python3 scripts/waf_read.py --api-version 2021-10-01 --api DescribePauseProtectionStatus \
  --region "$REGION" --params-file pause-params.json --session-id "$SESSION_ID" \
  --output pause-result.json
```

This nonpaginated query makes one request even with `--all-pages`. A successful result file includes `pause_status` with `scope=instance`, `instance_id`, `region`, the raw integer `value`, `state=not_paused` for 0 or `state=paused` for 1, and `request_id`; `pages` retains the original response unchanged. No rule-effectiveness conclusion is derived. `--dry-run` produces no status evidence.

Only integer 0/1 and a valid RequestId produce a derived status. Missing fields, invalid types, unknown values, or API/transport errors exit nonzero with `ok=false` and `complete=false`; the private output file retains received raw bodies but has no `pause_status`. Unknown integer values use `InvalidPauseStatus`, and missing/invalid string RequestIds use `InvalidRequestId`; malformed fields may fail earlier generic validation. Treat all such failures as unconfirmed, never as not paused. With `--output`, read the result file for status evidence rather than relying on the stdout summary.

## IP Mathematics Verification

```bash
python3 scripts/ip_match.py --query "$QUERY_IP" --groups-file groups.json --mode all
```

See `matching-rules.md` for the groups.json format. This step requires no network or SDK and only verifies IP sets correctly extracted from rules.

## Current Verification Boundaries

The main CLI version has been checked locally, but the installed WAF plugin cannot run because of an architecture mismatch, so actual help verification of plugin subcommands has not been completed. API names, parameters, and responses have been checked against official machine-readable metadata. The SDK entry point has passed offline tests and dry-run checks. Live SDK network access and the cloud platform CLI still require integration testing; candidate CLI commands must not be labeled as having run successfully online.
