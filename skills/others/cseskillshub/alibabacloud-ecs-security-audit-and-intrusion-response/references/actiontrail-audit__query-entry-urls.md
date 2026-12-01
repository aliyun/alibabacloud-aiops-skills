# Query Entry URLs and Console Paths

All URLs and paths below were verified from real support-ticket dialogues or
from the official help documents of this skill tier. Never fabricate
additional URLs or query parameters; only the patterns listed here may be
given to customers.

## 1. ActionTrail console - event query page (primary entry)

Region-scoped base page:

```text
https://actiontrail.console.aliyun.com/{region}/events
```

Pre-filtered by an event name (only use verified event names from
`references/actiontrail-audit__event-name-map.md`):

```text
https://actiontrail.console.aliyun.com/{region}/events?eventNames={EventName}
```

Real examples seen in ticket handling:

```text
https://actiontrail.console.aliyun.com/cn-beijing/events?eventNames=ResetDisk
https://actiontrail.console.aliyun.com/cn-beijing/events?eventNames=StopInstances
```

PITFALL (top "no records" cause): the console opens in a default region
(commonly cn-hangzhou). The `{region}` segment MUST be replaced with the
instance's REAL region -- the entry script verifies it via a read-only
query and prints the ready-to-open link.

On the page, the useful filters are: event name, resource name
(instance / disk / EIP ID), write type, and time range (default view covers
the last 90 days).

## 2. ECS console - instance "Operation Records" tab (secondary entry)

1. Instance list: <https://ecs.console.aliyun.com/server/region>
   (switch to the instance's real region).
2. Open the target instance's details page.
3. Switch to the "Operation Records" tab and filter by time range.

Covers the last 90 days of operations on that instance, including the
operator and time. Official steps:
<https://help.aliyun.com/document_detail/158343.html>

## 3. Retention beyond 90 days - trail delivery to OSS / SLS

Console views cover 90 days by default. To keep audit records longer, a
trail must be created IN ADVANCE to deliver audit logs to OSS or SLS.
Creating a trail is a write operation: this read-only skill only explains
the path (ActionTrail console -> Trails -> create trail) and cites the
official guides; the customer performs it themselves.

- Audit cloud operations with ActionTrail (ECS user guide):
  <https://help.aliyun.com/zh/ecs/user-guide/audit-cloud-operations-with-actiontrail.md>
- Use ActionTrail to record and analyze cloud operations:
  <https://help.aliyun.com/document_detail/2977247.html>

## 4. Workbench login history (platform session layer)

ECS console navigation: System Management > Login History -- shows Workbench
(remote connection) login history for instances under the current account.
This layer records console-side session logins only; it is NOT the same as
guest OS login records (see `references/actiontrail-audit__guest-log-guide.md`).

## 5. Security Center alerts (corroborating layer)

Console: <https://yundun.console.aliyun.com/?p=sas>
Path: Detection & Response > Security Alerts; filter by abnormal-logon /
brute-force alert types and the target instance.

Boundary: no alert does NOT prove no intrusion -- alerts depend on the
Security Center edition and on the attacker leaving detectable traces.

## 6. ECS monitoring and logging overview (multi-channel map)

Product-level overview of log/login channels for ECS:
<https://help.aliyun.com/zh/ecs/user-guide/monitoring-and-logging.md>

## 7. Orders page (purchase-account verification)

When a resource is "gone" or suspected to have moved to another account,
the customer can verify which account purchased it via the Orders page of
the Billing Management console. Cross-account movement details are NOT
visible under the current credential -- see `references/actiontrail-audit__handoff-rules.md`.

## 8. Companion guidance: instance logon password reset

When login-record tracing ends with the customer resetting access (for
example a locked Windows account), the official password-reset path is:
<https://help.aliyun.com/zh/ecs/user-guide/reset-the-logon-password-of-an-instance>
Resetting a password is a write operation performed by the customer in the
console; this skill only provides the link.
