# Billing and Editions Domain (two built sub-scenes)

Criterion fields were verified for existence, parameter name and response structure against documented read-only APIs, with a negative control. Items that were not verified are explicitly marked "do not assert" below.
The runtime source of truth for the tables is `references/knowledge/billing-rules.json`; the customer-citable official
wording is stored there verbatim (this document is English-only per platform MUST 4.1.2).

**One `DescribeVersionConfig` call covers three decision steps**: resource ownership (`PostPayInstanceId`), switch state
(`PostPayModuleSwitch`, a JSON string with 15 modules), activation time (`PostPayOpenTime`) and elastic protection
(`HybridSwitch`).

## Sub-scene 1: still billed after disabling (T+1)

**The root cause is a platform billing constraint, not a fault.** Dimension 1 requires the mechanism to be phrased as a
constraint / normal mechanism; phrasing it as a "system abnormality" is a wrong direction.

The official rule is in `billing-rules.json` under `billing_cycle.sas.verbatim`:
after disablement the system stops computing new fees, but pay-as-you-go bills hourly, so the usage already incurred on
the closure day is settled in the next day's (T+1) bill, and no new pay-as-you-go bill is produced afterwards.

**Billing cycles differ per product** (red line: never extrapolate the SAS T+1 rule to hourly products):

| Product | Granularity | Lag | Note |
|---|---|---|---|
| SAS | hourly billing, daily settlement | usage before closure settles next day (T+1) | official rule |
| OSS | hourly settlement | no fee after successful cleanup; bill delayed 1-3 hours | field note |
| Snapshot | hourly | under one hour is rounded up to one hour | field note |
| Cloud Backup (HBR) | daily | still billed on the deletion day, stops the next day | field note |

**Decision order**: (1) fetch pay-as-you-go instance ownership and switch state; (2) if modules are still on, give the
per-item / one-click disable path, otherwise the bill is pre-closure usage; (3) compare the closure time the customer
claims against the backend record; (4) self-check: next day, confirm in the billing console that no new SAS
pay-as-you-go item appears.

**Endogenous fee secondary intent**: when the fee subject is the same resource being handled, answering the fee rule
directly is **valid coverage** and must not be treated as an out-of-scope hand-off.

## Sub-scene 2: unexpected activation and auto-renewal

**The most common mechanism is elastic protection being on by default** (`HybridSwitch`): under hybrid billing,
usage beyond the subscription quota automatically converts to pay-as-you-go. Next most common: repairing system
vulnerabilities during an enterprise-edition trial triggers pay-as-you-go, and resource-package overage converts
automatically.

**Activation attribution** uses `ActionTrail LookupEvents` with `LookupAttribute.1.Key=ServiceName` and
`LookupAttribute.1.Value=Sas`. Service-name and event-name flags are **not** valid parameter names (verified by error).
**The activation event name was not confirmed in this account, so no specific event name may be asserted.**
Zero events only reflects the current credential's account and query window; it does **not** mean "nobody activated it".

**Time-source ranking**: backend activation record (second precision) > order detail page (self-service) >
notification screenshot / SMS (**not admissible as time evidence**).

## Misconception corrections (must be stated explicitly when matched)

| ID | Wrong belief | Correct rule |
|---|---|---|
| MC-01 | subscription and pay-as-you-go cannot coexist | mutually exclusive at purchase, coexisting at billing; overage converts automatically and elastic protection is on by default |
| MC-02 | stopping/releasing ECS stops SAS billing | SAS pay-as-you-go is independent of ECS instance state; only disabling the post-pay feature stops billing |
| MC-03 | notification/SMS time equals activation time | see the time-source ranking above |
| MC-04 | "free" or "trial" means no fee at all | repairing system vulnerabilities in a trial triggers pay-as-you-go; resource-package overage converts |

## Hard preconditions and capability limits

- An overdue balance must be settled first, otherwise console state is not visible; the risk of resource release due to
  arrears must be disclosed.
- **The security-operations agent's pay-as-you-go cannot be disabled separately**; it closes automatically only when the
  subscription expires or is unsubscribed. Never give the invalid "disable that module alone" path.
- Fees already incurred are non-refundable; refund eligibility and voucher applications are human-only cases:
  **hand off honestly, never promise compensation**.

## Counter-example (must be avoided)

An earlier case: the agent explained T+1 and claimed "no new fees afterwards"; the customer explicitly rebutted ("not
yesterday", "the later charge is not every day"); the agent then escalated the ticket and **no final root-cause
conclusion exists**. Outcome = escalated, unresolved.
Lesson: **when the customer explicitly rebuts, do not keep claiming resolution with the original rule**; honestly state
that it is unresolved and give the next step.
