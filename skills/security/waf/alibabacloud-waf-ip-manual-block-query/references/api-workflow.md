# Read-only collection workflow for both versions

The contracts are based on Alibaba Cloud's official machine-readable metadata, checked on 2026-09-29. Both versions use the API product `waf-openapi`: WAF2 uses `2019-09-10`, and WAF3 uses `2021-10-01`.

The RegionId, InstanceId, and resource scope for every query must come from the user or confirmed platform context. Common authentication parameters are omitted below; the names shown are API parameters, not CLI flags.

## Common collection constraints

1. First check the identity, business scope, and tool availability. Stop if authentication fails; do not try another available account on the same machine in the hope that it works.
2. Save the version, parameters, RequestId, raw body, collection time, and pagination position for every request. Store temporary evidence in the current session's working directory (for example, the repository-ignored `.qoder/runtime/<session-id>/`); do not commit it.
3. `PageNumber/PageSize` pagination starts at 1; a page size of 20 is recommended. Continue until the number of entries actually read reaches TotalCount. Mark the collection as incomplete if there is an empty page, a changing total, a repeated page or duplicate ID, fewer returned entries than the total, or a stop due to a limit. Rule ID deduplication keys must include at least the version, instance, domain/template, and module; do not deduplicate across instances using only RuleId.
4. For `NextToken/MaxResults`, omit the Token on the first page; use the response Token on subsequent pages until no Token is returned. MaxResults=100 is recommended, and must not exceed 500; a Token loop or a Token returned without entries is an anomaly.
5. An empty array must be consistent with a valid response, the total, and pagination. A missing array is not generally an empty array. The verified exceptions are WAF3 (`2021-10-01`) `DescribeDefenseRules` with Rules absent and `DescribeDefenseTemplates` with Templates absent, on the first request/page 1 with no prior items, response NextToken field, or request continuation token: a valid nonempty RequestId and integer TotalCount=0 may be returned. Treat only that API query as empty while preserving the original response unchanged; do not insert the missing list into saved evidence. Do not extend these exceptions to null or malformed lists, noninteger totals, API error responses, other APIs/versions, or later pages. Completing pagination for one API does not mean collection is complete for every module across the instance.
6. Do not pass `IpLike` or `AddressLike`, or use the target IP as a search string: this would miss larger network ranges containing that IP. Retrieve the full set first, then compare numeric ranges.
7. Prefer a verified CLI plugin; if it is unavailable, see the SDK fallback entry point in `related-commands.md`. Record query failures separately from unsupported operations; do not repeatedly retry with guessed parameters.

## WAF 2.0

| Step | API | Parameters | Results to read |
| --- | --- | --- | --- |
| Instance discovery | DescribeInstanceInfo | RegionId; a known InstanceId may be passed | InstanceInfo; verify the actual instance fields |
| Domain enumeration | DescribeDomainList | InstanceId, RegionId, PageNumber, PageSize | DomainNames, TotalCount |
| Domain verification | DescribeDomain | InstanceId, Domain, RegionId | Domain configuration; verify the access scope against the returned structure |
| Rules | DescribeProtectionModuleRules | InstanceId, Domain, RegionId, DefenseType, Query, pagination | Rules, TotalCount |
| Module switch | DescribeProtectionModuleStatus | InstanceId, Domain, RegionId, DefenseType | ModuleStatus: 1 means enabled, 0 means disabled |

For each domain, set DefenseType separately to `ac_blacklist` and `ac_custom`. Do not treat fuzzy domain query results as exact matches; compare the actual names of the returned objects again.

Rule origin filtering: Query requires **Base64-encoded JSON**, not raw JSON. Use the following origin filter:

```json
{"filter":{"originList":["custom"]}}
```

Construct it with Python `base64.b64encode(json.dumps(query).encode()).decode()`; retain both the original JSON and the encoded value for review. Without a confirmed origin filter or a trusted origin field, do not assume that all rules were configured manually. Do not add `enabled=true`, because disabled configurations must also be reported.

The documented type of `Content` in the rule list is object, while the description calls it a JSON string: in actual processing, accept only an object or a JSON string that decodes to an object; record other structures as parsing failures.

- `ac_blacklist`: read the `remoteAddr` address array; `empty` is the empty-list marker. `area` represents geographic blocking, which must not be inferred to be manual IP blocking from IP geolocation.
- `ac_custom`: read `scene`. `custom_acl` is access control, and `custom_cc` is custom rate limiting that requires thresholds; even if the latter contains an IP and block, classify it only as a Conditional blocking candidate.
- `Rules[].Status` is the rule switch, and `Time` is the creation time (in seconds), **not the expiration time**. Do not infer current blocking from Time+ttl.
- Only `conditions[].key=IP` is a source IP condition. An IP string appearing in another Header/URL does not mean that it matches the client IP.

For `key=IP`, verified WAF2 configurations successfully compiled with `opCode=1` (`contain`, mathematical `in`) and `opCode=0` (`not-contain`, mathematical `not-in`). Positive read-back included `opValue='contain'`, `pattern='contain'`, and `expressions=["remote_addr rangeip '192.0.2.10' "]`. Retain the raw fields as evidence. `opCode=11` failed with IP even though generic operator documentation lists it for non-IP fields; do not map generic codes 11/10/41/50 to source IP membership or exclusion without verification for the actual field/environment. Unknown or conflicting operators remain unconfirmed. Generic string contains on URL/Header remains non-IP logic. See `matching-rules.md` for field-specific mappings and value parsing; split comma-delimited lists only when the actual contract establishes that format.

### WAF2 BOT and unavailable features

WAF 2.0 has no major-event protection or IP address book features. Mark these features Not applicable in WAF2 coverage and test matrices. Do not request WAF2 samples for them, call their WAF3 APIs with an older version, or treat their absence as an incomplete query.

The metadata for WAF2 has no verified, independent read workflow covering all traditional BOT scenarios. Inspect the condition rules actually returned in `ac_custom` whose semantics can be verified, but do not claim that this covers all traditional BOT scenarios. If the user confirms that the account uses legacy BOT, request sanitized responses exported from the console or formal API documentation; mark that specific coverage as "Unsupported/Unconfirmed", not "no match" or "module does not exist". Do not force WAF3 APIs to run by substituting the older version.

## WAF 3.0

### 1. Instances, protected objects, and pause status

- `DescribeInstance(RegionId)`: read the instance ID and instance status. A returned instance ID does not mean that the instance is healthy; check the actual status.
- `DescribeDefenseResources(InstanceId, RegionId, PageNumber, PageSize)`: retrieve all Resources and retain Resource, ResourceGroup, and ResourceStatus. Do not infer wildcard domains, cloud product objects, or domains from one another by concatenating strings.
- `DescribeDefenseResource(InstanceId, Resource, RegionId)`: supplement protected object details when needed.
- `DescribePauseProtectionStatus(InstanceId, RegionId)`: the official response enumeration defines integer PauseStatus=1 as paused and 0 as not paused; neither proves that a rule is enabled or effective. Missing fields, invalid types (including booleans and numeric strings), unknown values, or failed reads leave pause status unconfirmed. Query once per verified WAF3 instance and region in the same collection run; retain the RequestId and instance identity. This is instance-level evidence, not a template switch. The reader returns a derived `pause_status` object alongside unchanged raw pages; see [related-commands.md](related-commands.md#instance-pause-status). Do not reuse an older observation as current status.

### 2. Fully enumerate templates and template rules

1. Use `DescribeDefenseTemplates(InstanceId, RegionId, PageNumber, PageSize)` to retrieve all Templates. Do not retrieve only custom templates; user default templates may also contain manual rules.
2. Call `DescribeDefenseRules` for each template, specifying `DefenseType=template`, `RuleType=defense`, and `Query` as the raw JSON string `{"templateId":123}`, and retrieve all pages. Replace 123 with the actual ID.
3. Retrieve by TemplateId rather than relying only on a scene allowlist filter, to avoid missing newer BOT/major-event protection templates. Verify the TemplateId in every response; if a response contains a different template or lacks a template ID, do not silently use the request parameter as evidence. Verify with a detail API when necessary.
4. Read `Rules[].RuleId/RuleName/DefenseScene/DefenseOrigin/Status/Config`. JSON-decode Config before processing; Status takes precedence over Config.status.
5. Use `DescribeDefenseRule(InstanceId, TemplateId, RuleId, DefenseType=template, RegionId)` to complete the details of matching rules; do not substitute a nonexistent top-level Action field for Config.action.

### 3. Ordinary rules and newer BOT

| Actual scenario | Handling |
| --- | --- |
| ip_blacklist | Match Config.remoteAddr; only action=block is a blocking configuration |
| custom_acl | Match Config.conditions; check ccStatus, ratelimit, timeConfig, and grayStatus |
| bot_manager + advanced custom | Use the custom IP condition workflow when the template's DefenseSubScene=bot_custom_acl is consistent with evidence such as the actual conditions. The rule-level DefenseScene was observed stored as the concatenated value bot_manager_custom_acl rather than bot_manager; treat that literal value as the same scenario, resolve it through TemplateId, and keep the raw value in the evidence. Do not reclassify it as an ordinary custom_acl or ip_blacklist rule. When the owning template's actual DefenseScene/DefenseSubScene does not correspond to a documented scenario, leave the scenario unconfirmed from the literal alone instead of inferring one. |
| bot_manager + tags/scenario-based | botRuleDetail.ruleKey is a built-in behavior tag, not a manual IP blocklist; even with action=block, do not count the target IP as manually blocked based on tags |
| Legacy bot or unknown structure | Retain the template/rule IDs and report the Unsupported structure; do not skip it and then claim Complete coverage |

For `conditions[].key=IP`, verified WAF3 `opValue=contain` maps to mathematical `in`, and `opValue=not-contain` maps to `not-in`; successful source IP configurations include IPv4 CIDR and IPv6. Do not apply this mapping to URL/Header text or generic string contains. Preserve `eq`, `ne`, and similar generic operators as unconfirmed unless verified for the actual field/environment. Parse direct-address lists only according to the actual contract, using commas only if that delimiter is established; resolve `in-list/not-in-list` through the address book workflow below. Keep parsing failures and unknown operators as coverage gaps, not nonmatches.

Interpret BOT advanced custom `conditions`, `ccStatus`, `grayStatus`, and `timeConfig` according to the rule format in the official CreateDefenseRule documentation (use it only as format documentation; **do not call the write API**). In `ratelimit.distinctStat`, key=IP may mean a "threshold for the number of distinct IPs", not a list of IPs to block; do not perform recursive keyword searches.

Existing local internal console materials mention `DescribeSceneDefenseRules`, but this API is absent from the current public metadata and platform API list. Do not add or call internal paths on your own. Traditional BOT support requires separate integration verification.

### 4. Address books

1. Use `DescribeDefenseRules(DefenseType=global, InstanceId, RegionId, pagination)` to read global rules, and identify address books by the actual returned `DefenseScene=address_book`; do not force values into a scene filter enumeration that does not list them in the documentation.
2. Save each address book's RuleId, Config.name, and Config.valueType. Only `valueType=ip` supports IP set calculations.
3. For a rule's `key=IP` and `in-list/not-in-list` reference, prove the "reference value -> address book ID" relationship from the actual response or formal documentation. A verified fixture used a decimal RuleId string in `values`; this is an observed representation, not a universal contract for arbitrary future schemas. Public documentation does not uniformly establish whether the value is an ID or a name; do not try both names and IDs and then arbitrarily select an address book. Stop evaluating that reference if names are duplicated or the mapping is ambiguous. The reference value must not be parsed as an IP address.
4. For a verified address book ID, call `DescribeAddresses(InstanceId, RuleId, RegionId, MaxResults, NextToken)` to retrieve the entire AddressList. Here, RuleId is the **address book ID**, not the ACL rule ID.
5. Verify that each entry's RuleId matches the target address book; changing members, insufficient permissions, or missing pages must not be treated as an empty address book. Even if an address book contains the target, it does not count as blocking unless a blocking rule references it.

### 5. Major-event protection blocklist

Use `DescribeMajorProtectionBlackIps(InstanceId, RegionId, PageNumber, PageSize)` to read entries; if the API actually requires a template/rule constraint, use a discovered TemplateId/RuleId that has been verified as belonging to major-event protection. Do not guess scene enumeration values.

Retain `IpList[].Ip/RuleId/TemplateId/ExpiredTime/Description`; group cross-template results by their actual TemplateId/RuleId. Fetch the corresponding template and rule details, actual bindings, and statuses.

- ExpiredTime has no fixed unit. `CreateMajorProtectionBlackIp` documents seconds, but a verified `DescribeMajorProtectionBlackIps` response returned a 13-digit millisecond value (for example `1750000000000`, which is 2025-06-15T15:06:40Z) for an entry created as `now - 3600` seconds. Derive the unit from the digit count (13 digits means milliseconds, 10 digits means seconds), record both the raw value and the derived unit in the evidence, and compare against the current time taken from the same collection run. 0 means permanent; a nonzero value no later than the query time means expired. Missing, non-numeric, or ambiguous values are unknown; never default to permanent.
- When an entry is both expired and missing manual-origin evidence, report `Configured but inactive` for the expiry and still state that the manual origin is unconfirmed. Do not use the missing origin field to hide an expired entry, and do not count an expired entry as current blocking.
- This member response does not include whether a member was added manually or automatically. A rule origin of custom only means that the rule was configured by a user; it does not prove how members were added.
- Without additional trusted origin evidence, classify it as "Origin or status unconfirmed: major-event protection blocklist entry exists, but manual origin is unconfirmed"; it does not count as confirmed manual blocking.
- A verified major-event template reports `DefenseScene=major_protection` on the template, while one rule-creation request expands into sub-rules stored as `major_protection_ip_blacklist`, `major_protection_waf_group`, `major_protection_cookie`, and `major_protection_intelligence`. Blocklist members attach to the `major_protection_ip_blacklist` RuleId, whose `DefenseOrigin` was observed as `scene`. Match members to that sub-rule by RuleId and TemplateId; do not expect these values in the public `CreateDefenseRule` scene list and do not treat an unrecognized scene string as evidence that the module is absent.
- A feature being unpurchased or not applicable requires an explicit product capability response or user confirmation. Errors, 403 responses, or empty abnormal responses do not establish "Not applicable (with evidence)".

### 6. Protection scope and status

Use `DescribeDefenseTemplate` to complete candidate template details; `DescribeTemplateResources` can query bound resources. The official ResourceType values are `single` (protected object), `group` (protection group), and `asset` (protected asset). Enumerate each type involved in the current authorized scope and follow NextToken. Do not conclude that a template has no bindings after querying only single/group; retain a scope gap if asset IDs, APIs, or inheritance relationships cannot be verified.

Use the templates returned by `DescribeDefenseResourceTemplates(InstanceId, Resource, ResourceType, RegionId, RuleType=defense)` as association evidence, with ResourceType matching the actual protected object/protection group/protected asset rather than relying on a default. If ResourceGroup is present, also verify the protection group; do not mark a template as "unbound" before verifying inheritance/default relationships. Do not automatically treat a user_default template as effective for all protected objects. Failed resource initialization also cannot be treated as an effective configuration.

Successful rule storage/read-back is not proof of supported source IP semantics or effective scope. A verified WAF3 `key=IP, opValue=eq` rule was stored while its template was unbound, but actual binding failed with `remote_addr doesn't support ==`. Retain such failure evidence and verify the actual scope/binding and status; neither storage success nor Status=1 overrides an unsupported operator or failed binding. Use read-only evidence in this workflow; do not call create, modify, or binding APIs to reproduce the observation. An unresolved scope or operator must remain unconfirmed in the result and coverage checklist.

## Official sources

- [WAF2 metadata](https://api.aliyun.com/meta/v1/products/waf-openapi/versions/2019-09-10/api-docs.json)
- [WAF3 metadata](https://api.aliyun.com/meta/v1/products/waf-openapi/versions/2021-10-01/api-docs.json)
- [WAF2 rule retrieval](https://help.aliyun.com/zh/waf/web-application-firewall-2-0/developer-reference/api-describeprotectionmodulerules)
- [WAF3 rule retrieval](https://help.aliyun.com/zh/waf/web-application-firewall-3-0/developer-reference/api-waf-openapi-2021-10-01-describedefenserules)
- [WAF3 rule structure (read-only documentation)](https://help.aliyun.com/zh/waf/web-application-firewall-3-0/developer-reference/api-waf-openapi-2021-10-01-createdefenserule)
- [Operators and scheduling configuration](https://help.aliyun.com/zh/waf/web-application-firewall-3-0/developer-reference/protection-rule-parameter-configuration)
