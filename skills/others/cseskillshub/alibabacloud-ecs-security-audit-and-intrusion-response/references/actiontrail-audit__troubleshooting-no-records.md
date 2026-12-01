# "I Cannot Find Any Operation Record" - Troubleshooting Tree

This is the core judgment knowledge of the skill, distilled from real
tickets where customers could not find change/operation records (wrong
region, guessed event names, narrow filters, 90-day window) and from
"stopped by itself with no record" cases.

Golden rule: an empty search result is almost never "the record was
deleted". Walk the checklist in order BEFORE concluding anything, and never
react to an empty result with any write action.

## Ordered checklist (same order as the entry script output)

1. Region mismatch (most common)
   - The audit console opens in its default region; records only appear
     when the console region matches the resource's REAL region.
   - The entry script verifies the real region with a read-only
     `DescribeInstances` probe; give the customer the region-scoped deep
     link from the script output instead of the generic console home.
   - Ticket evidence: support first asked the customer to switch region;
     when that still returned nothing, the remaining causes below were
     walked one by one.

2. Wrong or guessed event name
   - Customers guess names (often singular forms); the verified stop event
     name is the plural `StopInstances` (see
     `references/actiontrail-audit__event-name-map.md`).
   - First pass: search by RESOURCE NAME (instance / disk / EIP ID) with
     no event-name filter at all.
   - Never assert an unverified event name as fact.

3. Filter conditions too narrow
   - Write-type / event-type / user filters can silently exclude the
     target record. Clear filters one by one and re-run the search.
   - Ticket evidence: a customer changed the write-type filter and then
     could no longer find start/stop records.

4. Outside the 90-day retention window
   - Console views cover the last 90 days by default. For an older time
     range, records exist only if a trail was created IN ADVANCE to
     deliver audit logs to OSS or SLS (see `references/actiontrail-audit__query-entry-urls.md`,
     entry 3). Without a pre-existing trail, older history is NOT
     retrievable -- say so honestly.

5. Audit data delay or configuration gap (last resort)
   - Very recent events can be delayed by minutes.
   - If items 1-4 are all excluded and the result is still empty, the
     record layer genuinely cannot confirm the operation. Do not keep
     guessing: report the exhausted checklist and hand off to human
     support with the material listed below.

## Material to attach when handing off an unexplained empty result

- Resource ID (instance / disk / EIP) and its verified region
- Exact time window of the suspected operation (with time zone)
- The event names and filters already searched (screenshots if possible)
- Source IP observed by the customer, if any
- Account UID of the credential used for the search

## Three-source discrimination: "resource changed / stopped by itself"

For "my instance stopped by itself and I see no record" (a standard ticket
pattern), discriminate between three sources and present the evidence for
each:

| Source | Where the evidence lives | What the entry script provides |
|---|---|---|
| Human operation (console / API / Terraform) | Audit trail event query + ECS "Operation Records" tab, searchable by resource name | Deep link with the verified region and (when verified) the mapped event name |
| Planned system event (maintenance, expiry, release) | Read-only full-status query: scheduled events with type, publish time and cycle status | The script runs the query and prints every scheduled event, or states that none is reported |
| Platform-side change (backend reallocation, EIP recycled and re-assigned, cross-account move, regional decommission) | NOT visible in user-side audit records | The script cannot see it either -- state the limit honestly and hand off (ticket with the material above); never claim backend query capability |

Supplementary evidence for the expiry/release branch: the instance's
`ExpiredTime` and `InstanceChargeType` from the read-only instance query --
an expired subscription instance stops without any user operation and
without any audit event.

## Adjacent misconception: "no alert = no intrusion"

Security Center showing no abnormal-logon alert AND guest logs showing no
login at the suspected time does NOT prove nothing happened: logs may have
been cleared, or the activity left no cloud-side trace. Report both
findings as-is, give hardening guidance, and hand off attack-emergency
cases per `references/actiontrail-audit__handoff-rules.md`.
