# Matching and conclusion rules

## Do not confuse the three levels of evidence

1. **Address relevance**: an IP condition covers the target, or the target exists in an address book/major-event protection blocklist.
2. **Manual blocking configuration**: there is evidence of manual origin, the action is block, and the target satisfies the rule's IP conditions.
3. **The current request is blocked**: this also depends on the complete request, priorities, allowlists, the access path, and other factors. This Skill does not verify this level.

Answer only at the second level based on the current configuration, and disclose additional conditions and statuses; do not guarantee the third level. A list's creator or description does not automatically mean that every member was added manually.

## Origin and action

| Object | Required evidence |
| --- | --- |
| WAF2 blocklist/ACL | Use the documented originList=[custom] origin filter and save the request, or provide equally trusted origin evidence |
| WAF3 ordinary/BOT custom rules | Read DefenseOrigin=custom from the response; do not default to custom when it is missing |
| Major-event protection blocklist members | Evidence of manual entry for each member; custom on the parent rule is insufficient. Leave the origin unconfirmed if the API has no origin field |
| Address book | Not a standalone blocking rule; it must be referenced by a manual block rule, and the target must be in the matching set |

WAF2 `ac_blacklist` itself represents an IP blocklist and has no generic action field; judge it according to that module's contract rather than forcing WAF3 semantics onto it. For WAF3 blocklists and all custom rules, check the actual Config.action. Only `block` explicitly means blocking; `monitor`, `js`, `captcha`, `captcha_strict`, `sigchl`, `upstream_tag`, and `bypass` do not count as direct manual blocking.

## Condition extraction

- Extract IP sets only from `remoteAddr` or an explicit `conditions[].key=IP`.
- The stored `DefenseScene` of a rule is not always the scene name used when creating it. A verified BOT advanced custom rule is stored as `bot_manager_custom_acl`, and major-event sub-rules are stored as `major_protection_ip_blacklist`, `major_protection_waf_group`, `major_protection_cookie`, and `major_protection_intelligence`. Resolve these literals through the rule's TemplateId and the template's `DefenseScene`/`DefenseSubScene`; if the owning template's actual scene values do not correspond to a documented scenario, leave the scenario unconfirmed instead of inferring one from the rule-level literal. An unrecognized scene literal is a documentation gap to record, not evidence that the module or rule does not exist.
- If Config/Content is a JSON string, decode it once and verify that the result is an object; do not execute strings.
- Direct-address `values` may be a single-value string, a multi-value string as defined by the actual field/version contract, or an array. Split on commas only if that contract establishes comma-delimited lists; do not guess delimiters. Every address item must be valid. If any value is unknown, leave the entire condition unconfirmed; do not delete unknown items and continue calculating "no match".
- For WAF3 `in-list/not-in-list`, resolve the address book reference before parsing its members as addresses; the reference value is not itself an IP address.
- Do not recursively extract IPs from URLs, Headers, X-Forwarded-For, regular expressions, geolocation, statistical target=remote_addr, or distinctStat and treat them as a client IP list.
- Leave unsupported logical operators, nested expressions, unknown expression relationships, and similar cases unconfirmed. Do not infer complete semantics from rule names or expressions text.

### Operator mapping

Require `conditions[].key=IP` before applying these condition mappings. The verified `contain` and `not-contain` forms mean IP membership and exclusion for this field, not generic string matching.

| Version and form | Mathematical operation | Notes |
| --- | --- | --- |
| WAF2 key=IP, opCode=1 (contain) | in | Successfully compiled as source IP membership |
| WAF2 key=IP, opCode=0 (not-contain) | not-in | Successfully compiled as source IP exclusion; addresses in values do not match this condition |
| WAF3 key=IP, opValue=contain | in | Verified for source IP membership, including IPv4 CIDR and IPv6 |
| WAF3 key=IP, opValue=not-contain | not-in | Verified for source IP exclusion; confirm address-family support in the actual configuration |
| WAF3 key=IP, opValue=in-list | in an expanded address book | Prove the reference relationship, confirm valueType=ip, and retrieve all members |
| WAF3 key=IP, opValue=not-in-list | not-in an expanded address book | Apply the same resolution requirements; a target in the address book does not match |
| Generic WAF2 opCode=11/10/41/50 or WAF3 eq/ne and similar operators | Unconfirmed for source IP unless verified for the actual field/environment | opCode=11 failed with key=IP in the verified configuration; do not import generic operator mappings |
| URL/Header string contains, even with IP text | Not a source IP condition | Generic string contains must never mean network membership |
| Other operators | Unconfirmed | Do not infer IP semantics from an operator name or regular expression |

A sanitized WAF2 positive read-back included `opValue='contain'`, `pattern='contain'`, and `expressions=["remote_addr rangeip '192.0.2.10' "]`. Retain these as corroborating evidence for the verified IP condition, not as permission to infer arbitrary expression semantics. Preserve the original key and operator fields; conflicting fields leave the condition unconfirmed rather than allowing a preferred alias to override them.

WAF3 `in-list/not-in-list` used a decimal RuleId string in `values` in a verified fixture. This is an observed reference representation, not a universal contract for arbitrary future schemas. Establish the mapping to the address book in the actual response or contract; do not guess IDs, names, or delimiters.

Multiple values within one condition usually form a set union, but this must follow the actual condition definition. Combine multiple IP conditions using intersection or union according to their actual logical relationship. For OR/nested logic mixed with non-IP conditions, the mathematical helper returns only the results for the extracted IP branches; these results cannot exclude other branches. If the logic cannot be represented accurately, do not issue a complete determination.

## Mathematical helper

Run `scripts/ip_match.py --query <target> --groups-file <JSON> --mode all|any`.

- groups is a nonempty array of conditions; each item supports only `operator=in/not-in` and a `values` array of address strings.
- `all` intersects the condition results; `any` unions them. Do not combine different rules into one rule's condition groups.
- Inputs support IPv4, IPv6, CIDR, and inclusive same-address-family ranges in the form `start-end`. This is only a mathematical capability; it does not prove that a particular WAF version accepts these configuration forms.
- Calculate IPv4 and IPv6 separately; do not automatically convert IPv4-mapped IPv6 to IPv4. Reject IPv6 zone IDs, and do not query DNS.
- Use integer interval algorithms; do not enumerate every IP in /0 or a large IPv6 range.
- Return `coverage=full/partial/none`, intersection CIDRs, counts (as decimal strings to avoid loss of precision for 128-bit IP counts), input normalization warnings, and the original relevant address entries.
- `interpretation=ip_conditions_only`: excludes evaluation of action, origin, status, bindings, additional conditions, and allowlists.
- `--limit` limits display only; retain the complete calculated counts when truncated=true. Do not truncate raw API inputs for convenience. Files over 10MiB or containing more than 100,000 address entries are rejected; when batching, correctly merge the complete sets. For negative conditions, do not evaluate each batch independently and simply union the results.
- On error, exit with a nonzero status and `coverage=unknown`; never output none as if the operation succeeded.

## Determining whether a configuration is effective

Storing or reading back a rule is not proof that its source IP operator is supported or that the rule applies. In a verified WAF3 configuration, `key=IP, opValue=eq` was stored while the template was unbound, but actual binding failed with `remote_addr doesn't support ==`. Do not normalize eq/ne to IP membership/exclusion from storage success or generic documentation. Keep these operators unconfirmed unless verified for the actual field/environment, and validate scope, bindings/default inheritance, and status using authorized read-only evidence. Do not create or bind rules to test support during this query workflow.

Verify the following evidence; do not supply default values for anything missing. An **Enabled manual-block configuration match** requires every item below that applies to the rule's version and scope to have actual response evidence in this collection run: rule status, module or template status, a verified binding or inheritance for the protected object, an active instance and protected object, pause status read from `DescribePauseProtectionStatus` for the instance that owns the rule's template, and a schedule that is currently active. A rule Config that contains no schedule field does not prove an always-active schedule; name the missing item. If any applicable item is missing, report the rule under **Origin or status unconfirmed** and name the missing item; do not report the Enabled category with a caveat.

| Item | Interpretation |
| --- | --- |
| Rules[].Status | 1 means enabled, 0 means disabled; takes precedence over Config.status |
| WAF2 ModuleStatus | 1 means enabled, 0 means disabled |
| WAF3 TemplateStatus | 1 means enabled, 0 means disabled |
| WAF3 PauseStatus | 1 means paused; this is not an enable switch. Read from `DescribePauseProtectionStatus(InstanceId, RegionId)`, so the value applies to the whole instance rather than a single template. Only 1 and 0 are interpreted; any other value leaves pause status unconfirmed |
| Template bindings/default inheritance | Requires actual response evidence for protected objects, protection groups, and templates; an empty explicit binding must not be equated directly with being unbound |
| Instance/protected object status | Do not claim current effectiveness if the instance is expired/released or the protected object is not active |
| timeConfig | Calculate according to the official timeScope, time zone, and recurrence semantics; leave unknown formats unconfirmed, and do not assume permanence |
| Major-event protection ExpiredTime | The unit is not fixed: 13 digits mean milliseconds and 10 digits mean seconds, even though the write API documents seconds. Derive the unit, record the raw value and the derived unit, and compare with the current time from the same collection run; 0 means permanent, and list expired entries separately. Missing, non-numeric, or ambiguous values are unknown and must never be reported as permanent. |
| Time / GmtCreate / GmtModified | Creation/modification times, not expiration times |
| ttl | The duration of the action after triggering, not the rule's lifetime from creation |
| ccStatus / ratelimit | Has a threshold prerequisite; classify as Conditional blocking candidate. Leave it unconfirmed if a required switch is missing |
| grayStatus / grayConfig | If a gray-release prerequisite applies, do not guarantee effectiveness for all requests |
| Additional conditions such as URL/method/Header | Report only the IP portion as matching and list all additional conditions; do not claim pure IP blocking |

If fields contradict one another within the same source (for example, empty=true with remoteAddr entries, or a response template ID that differs from the request), flag an anomaly and fetch further details; do not select whichever field favors the conclusion.

See the [official parameter documentation](https://help.aliyun.com/zh/waf/web-application-firewall-3-0/developer-reference/protection-rule-parameter-configuration) for scheduling field semantics. Leave unimplemented or unconfirmed recurrence boundaries as "schedule status unconfirmed"; do not falsely claim that a configuration is expired or effective.

## Output categories and negative conclusions

- Manual origin + block + IP match + verified enabled status/scope/schedule, with no other required conditions: **Enabled manual-block configuration match**. Still state that this does not establish final request blocking.
- Additional request, threshold, or gray-release prerequisites: **Conditional blocking candidate**.
- Explicitly disabled, expired, paused (WAF3 `DescribePauseProtectionStatus` returns PauseStatus=1 for the owning instance), or demonstrably not applied: **Configured but inactive**. When an entry is expired and also lacks manual-origin evidence, use this category for the expiry and still state that the manual origin is unconfirmed; the expiry is not hidden by the origin gap.
- Matching due to a negative set: **Exclusion-based rule match**; explicitly state that "the target is not directly listed in the blocklist".
- Incomplete origin, binding, status, address book mapping, unknown operator, or similar evidence: **Origin or status unconfirmed**. An expired entry is the exception and follows the **Configured but inactive** bullet above.

Output a coverage checklist even if there are no matches. If there are unknown modules, parsing failures, outstanding pages, or unresolved references, the conclusion is "No match found in the completed portion; the overall result remains unconfirmed", not "this IP is not subject to manual blocking".
