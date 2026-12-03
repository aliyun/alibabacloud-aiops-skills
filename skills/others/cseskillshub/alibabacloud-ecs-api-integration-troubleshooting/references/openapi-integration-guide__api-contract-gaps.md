# API contract gaps - what this release is not allowed to call

Every action this skill calls is listed in `related_apis.yaml` and in
[ram-policies.md](ram-policies.md). This file records the opposite: the
operations that real tickets in this tier touch, whose contract was **not**
verified for this release, and what the skill therefore does instead.

The rule behind this list: an operation is only callable once its existence, its
parameter names and its response shape have been checked against the API
metadata of the running CLI. Where a contract was not checked, the skill states
the limit and routes the customer to the console - it never guesses an operation
name or a parameter, because a guessed call either fails in front of the
customer or, worse, succeeds against the wrong resource.

## 1. Not callable this release

| Capability a ticket asks for | Operation a later release would need | What happens today |
|---|---|---|
| List snapshots, and which snapshot a policy produced | `DescribeSnapshots`, `DescribeAutoSnapshotPolicyEx` | Console guidance for the snapshot and auto-snapshot-policy pages; the billing wording (snapshots are charged, an unattached policy creates no further snapshots) is stated from [oss-mount-endpoint.md](oss-mount-endpoint.md) and [openapi-cli-errors.md](openapi-cli-errors.md) |
| See which images exist, and the state of an import, copy or export task | `DescribeImages` | The migration decision tree in [image-import-export-copy.md](image-import-export-copy.md) is walked with the customer, who reads the task state from the console |
| Import, copy, export, share or create an image | the image import, copy, export and creation operations, deliberately not named here | Steps plus cost and time warnings; the operations themselves are console-only, and the prerequisite service-role authorisation for an import or export belongs to the RAM console |
| Delete a snapshot, an auto-snapshot policy or an image | several, all destructive | Manual procedure with the irreversibility statement, including the fact that instances built from a deleted custom image cannot be reset |
| Read security-group rules, and block an address | `DescribeSecurityGroupAttribute`, plus the authorize and revoke rule operations | The skill prints the exact security group ids and ports to check and hands the change to the customer; see [cdn-oss-ecs-chain.md](cdn-oss-ecs-chain.md) and [ak-security-response.md](ak-security-response.md) |
| Take a snapshot before a change | the snapshot creation operation, deliberately not named here | Not issued automatically: the skill requires a snapshot to already exist as a precondition and states the console path and its cost |
| Run a read-only check inside the guest | an execute-class operation, deliberately not named here | **Not held at all.** The checklist in [guest-evidence-commands.md](guest-evidence-commands.md) is printed for the customer to run in their own session; the skill has no execution capability and does not seek one |
| Read bandwidth, disk or burst metrics | the monitoring read action, and its metric name and dimension parameters | Metric values are read by the customer from the monitoring page; this skill does not guess a metric name |
| Enumerate disks, instance types, CDN domains, DNS records, RDS instances | the matching product surfaces, none verified here | Not attempted. These are exactly the points where this skill hands over to another product's console or skill |
| ActionTrail event lookup | not verified, and the events may not exist in a free tier | Event-search path stated in [ak-security-response.md](ak-security-response.md) |

## 2. Permission points still to confirm

For the six whitelisted actions the prefixed RAM action name equals the product
prefix, a colon, and the API name, as recorded in [ram-policies.md](ram-policies.md).
That equality was **not** re-proved in this release by a denial-and-grant cycle
against a test account; it is carried over from the verified API surface of this
tier. Treat it as the one claim in this package that has not been re-tested, and
run the procedure in section 3 before adding anything.

The whitelisted set carries no write or execute action, so there is no
confirmation gate to document here: the gate exists in code as a refusal
(`scripts/axes/openapi_integration_guide/_cli.py`), not as a prompt the customer can answer.

## 3. Re-verification procedure before any addition

1. Print the operation's own help from the CLI metadata and check that the
   operation exists for the product and version.
2. Check every parameter name the script intends to send, including the
   repeated-list style (`InstanceId.1`, `Tag.1.Key`).
3. Check the response path the script reads (for example the wrapped list shape
   used by `DescribeInstances`), with one real call under a test credential.
4. Confirm the prefixed RAM action name by an actual denial-and-grant cycle, and
   note it in [ram-policies.md](ram-policies.md) - an action name is never
   derived from the operation name, because the two differ for some products.
5. Only then add the action to `related_apis.yaml`, the whitelist in
   `scripts/axes/openapi_integration_guide/_constants.py`, and the policy file, in one change.

An addition whose contract has not cleared all five steps is not added; the
capability stays console-guided and is recorded in section 1 instead.

## 4. Known shape caveats inside the whitelisted set

| Field | Caveat |
|---|---|
| `DescribeInstances` | Fields differ by network type: classic-network instances carry an inner address instead of a VPC private address, and an elasticity address appears under its own object rather than under the public address list. The script prints what is present and reports the rest as not returned; it never infers an address |
| `DescribeAvailableResource` | A zone with no stock is still returned, with its own status field, so "empty result" does not mean "unavailable": the status field is what decides |
| `DescribeCloudAssistantStatus` | The readiness flag is returned as a string, so a comparison against a boolean silently fails. `_constants.cloud_assistant_ready()` compares the string form and is asserted at import time |
| `DescribeInvocations` | A run that is still in progress reports a non-terminal status, and the output of a run is only returned when the caller asks for it. This skill never asks: `IncludeOutput` is not sent, so the status field is metadata about the customer's own earlier run and nothing more |
| Pagination | `DescribeInstances` and `DescribeInvocations` are paged. The scripts cap the number of pages and report the cap as a limit of the reading rather than presenting a partial list as the whole picture |
