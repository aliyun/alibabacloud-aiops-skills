# Verification checklist (closing the loop)

The core judgement of this skill - "the required role now exists and the
product can use it" - **cannot be confirmed by a cloud API from this skill's
side**, because no RAM read operation is within its permitted surface. The
loop therefore closes on customer behavior plus the read-only ECS facts this
skill can legitimately see. State this limitation in every final report; do
not claim "role confirmed present" from an API.

## Behavioral re-verification (primary)

Ask the customer to re-run the exact action that was blocked and report:

- [ ] The same error code (`EntityNotExist.Role` or equivalent) no longer appears.
- [ ] The original operation completed (order paid / domain added / feature enabled).
- [ ] If it still fails: the new RequestId is captured verbatim for escalation.

## Customer-side self-checks (secondary evidence)

- [ ] RAM console role list now shows the expected role name
      (have the customer paste the row they see).
- [ ] The authorization prompt, if any, was confirmed while still inside the
      product's own page (this is the path that actually worked in all
      reviewed real exchanges).
- [ ] If removal was the request: the role no longer appears in the RAM role
      list, and the customer re-reads the risk notice - the dependent feature
      will fail until re-authorized.

## Read-only API re-checks (this skill side, where instance ids were supplied)

- [ ] `DescribeInstances` shows the reported instance(s) in the expected
      region under the expected account credential (visible list matches the
      ids given; a miss means wrong region, wrong account, or missing
      permission - never "does not exist").
- [ ] `DescribeInstanceStatus` state is consistent with the scenario
      (context only; role problems are not inferred from this).
- [ ] Where `--check-availability` was used: sellable-zone results distinguish
      "resource not available for order" from "authorization gate" causes of
      a blocked order.

## Report contract

The entry script closes every run with:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <one of: customer-performs-console-authorization | collect-4-required-inputs | handoff-to-other-skill | report-issue-with-full-error-text>
```

- `OK` - a verdict and a complete customer-executed path (or a clean handoff) was produced.
- `DEGRADED` - classification possible but a required input or a read call was missing; the `[WARN]` lines and the 4-item checklist say exactly what to collect next.
- `FAIL` - triage itself errored; retry once with the full verbatim error text, then escalate with the pasted `session_id`.

If the customer's next message shows the same error code after they followed
Path A and confirmed the prompt, stop looping: record attempted steps +
RequestId and escalate to the owning product's support channel (the role
prompt existing but the call still failing was a documented real behavior
needing product-side attention).
