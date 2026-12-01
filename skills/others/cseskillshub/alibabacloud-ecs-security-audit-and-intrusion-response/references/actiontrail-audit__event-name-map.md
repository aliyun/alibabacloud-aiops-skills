# Audit Event Name Map (operation intent -> event name)

Customers describe an OPERATION ("who stopped my server", "when was the
bandwidth changed"), but the audit console filters by EVENT NAME. Guessing
event names is one of the top reasons customers find no records (real
tickets show customers searching a singular guessed name while the verified
stop event is the plural `StopInstances`).

Anti-hallucination rule: only the VERIFIED entries below may be asserted as
fact. For anything else, do NOT invent a name -- search by resource name
(instance / disk / EIP ID) instead, and confirm names against the official
audit-events catalog for ECS:
<https://help.aliyun.com/zh/actiontrail/product-overview/audit-events-of-ecs>

## Verified entries (read from real support-ticket dialogues)

| Customer intent | Audit event name | Status | Evidence note |
|---|---|---|---|
| Bandwidth / network specification change | `ModifyInstanceNetworkSpec` | VERIFIED | Support guided the customer to search this exact name for bandwidth upgrade history |
| Disk rolled back to a snapshot | `ResetDisk` | VERIFIED | Support used this name to locate snapshot-rollback records, filtered by disk / instance ID |
| Instance stopped / shut down | `StopInstances` | VERIFIED | The stop event name is the PLURAL form; a customer searching a singular guess found nothing and wrongly concluded records were deleted |

## Unverified intents (never assert a name; use resource-name search)

| Customer intent | What to do |
|---|---|
| Instance started | Not verified in this skill's evidence. Candidates seen in the wild are `StartInstance` / `StartInstances`; present them only as "try in the console search box, unconfirmed", or skip names entirely and search by resource name (instance ID) around the suspected time |
| System disk replaced / reinitialized | Not verified (tickets confirm only the console wording, not the event name). Search by resource name around the suspected date |
| EIP unbound / rebound, resource moved across accounts | Outside the verified ECS scope. Search by the EIP / resource ID; cross-account movement is not visible under the current credential at all -- hand off per `references/actiontrail-audit__handoff-rules.md` |

## How to search without an event name (recommended first pass)

1. Open the region-scoped audit event query page (URL patterns in
   `references/actiontrail-audit__query-entry-urls.md`) with the console region set to the
   instance's REAL region (the entry script verifies it).
2. Set the resource-name filter to the instance ID (or disk / EIP ID).
3. Set the time range; remember the default retention is the last 90 days.
4. Only then narrow by event name, using a verified name from above or a
   name read from the official catalog page.

The same event names also drive the ECS console instance-details
"Operation Records" tab, which covers the last 90 days per instance
(steps: <https://help.aliyun.com/document_detail/158343.html>).

## Rule recap for the Agent

- Quote an event name ONLY when it is marked VERIFIED above, when the
  customer supplied it, or when it was read from the official catalog link.
- Mark every other name as unverified guidance, never as fact.
- An empty search result is NOT proof that nothing happened -- walk
  `references/actiontrail-audit__troubleshooting-no-records.md` before concluding.
