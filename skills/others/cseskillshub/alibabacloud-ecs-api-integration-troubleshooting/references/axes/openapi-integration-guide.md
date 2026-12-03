---
name: alibabacloud-ecs-openapi-integration-guide
description: |
  Read-only guidance for ECS integration and OpenAPI usage: OSS mount and endpoint
  questions, custom images, cross-region RDS reachability, CDN origin and
  certificates, AccessKey containment, and API or CLI error codes.
  Use when another product appears next to ECS, or a call fails.
  Triggers:
  - "mount OSS on ECS, bucket files do not show up"
  - "OSS internal endpoint times out"
  - "import a server image, copy an image cross-region"
  - "cannot reach the RDS internal address cross-region"
  - "CDN origin 5xx, certificate, www CNAME"
  - "NotEnoughBalance on API create but console works"
  - "NotSupportedEndpoint, InvalidOperation.Conflict, NoPermission"
  - "AccessKey leaked in public code"
  - "my api call fails with a RequestId"
  Do NOT use for CLI install or syntax (alibabacloud-cli-guidance) or the four ECS
  diagnosis skills: disk resize, boot state, disk IO, disk capacity.
---

# ECS cross-product integration and OpenAPI usage guide

Answers the tickets where an ECS instance and something else have to work together,
and where "the API fails" needs an owner. It reads cloud state, it explains the
endpoint and parameter mechanism, and it hands every change to the console.

## Operating mode: read-only, plus manual guidance

This skill holds six query-class actions and no other capability. It never creates,
changes, deletes, mounts, formats, starts, stops or restarts a resource, and it never
runs a command inside a customer instance. Everything that alters state is a console
step the customer performs after a risk statement. See
[references/ram-policies.md](references/ram-policies.md) for the grant and
[references/openapi-integration-guide__api-contract-gaps.md](references/openapi-integration-guide__api-contract-gaps.md) for what is
deliberately not callable.

## ABSOLUTE PROHIBITION

- No credential is ever read, printed, cached, forwarded or accepted: no AccessKey
  pair, no STS token, no password. The `aliyun` CLI default credential chain resolves
  authentication, and there is no credential argument to pass one.
- Never ask a customer for a panel, server, database or console password to obtain a
  reading. Guest facts come from a command the customer runs in their own session. If
  a secret appears in the conversation, treat it as a leak and rotate it
  ([references/openapi-integration-guide__ak-security-response.md](references/openapi-integration-guide__ak-security-response.md)).
- No destructive operation is issued or scripted, even if confirmed: snapshot, image
  or policy deletion, disk format or wipe, file-system repair, partition rebuild,
  process kill, service or instance restart, refund and other commercial actions.
  Each gets a manual procedure and an explicit statement of what cannot be undone.
- No snapshot is skipped: any change that can damage data requires a snapshot that
  already exists. This skill states the console path and its cost; it does not take
  one.
- No invented facts. An action, parameter, limit, error meaning, ticket identifier or
  document URL that was not verified in this session is reported as unknown, and a
  missing reading is reported as unavailable rather than replaced by a guess.
- No wildcard permission and no administrator policy is ever suggested. A refusal is
  reported as "the authorization check did not pass", quoting the returned code and
  the single missing prefixed action.

## Observability

Every cloud request carries the skill attribution header required by the platform:

```
--user-agent AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

`scripts/axes/openapi_integration_guide/_cli.py` fills `{skill}` with `alibabacloud-ecs-openapi-integration-guide`,
appends the header to each call, builds `{session-id}` as a 32-character lowercase hex
string with `uuid.uuid4().hex` at process start, and prints that id once to stderr so a
run can be matched to server-side logs. The session id is random, per-process and
carries no account or resource identifier. Scripts that call nothing - the offline triage entry
point and the checklist printer - send no request and therefore attach nothing.

Every subprocess call uses an argument list, never a shell, with an explicit timeout
(60 seconds by default, `_constants.DEFAULT_TIMEOUT`), a capped retry count with
backoff, `stdin` closed, and error text masked for credential-shaped values before it
is printed.

## Allowed API surface

Enforced in `scripts/axes/openapi_integration_guide/_cli.py` against `_constants.ALLOWED_ACTIONS` before a request
leaves the process, and declared in `related_apis.yaml`:

| Product | Action | Purpose |
|---|---|---|
| ecs | `DescribeInstances` | Region, zone, VPC, vSwitch, addresses, image id, security groups, charge type |
| ecs | `DescribeInstanceStatus` | Lifecycle state, to spot a transitional state and hand it off |
| ecs | `DescribeAvailableResource` | Whether a destination region can sell an instance type |
| ecs | `DescribeCloudAssistantStatus` | Which read-only channel the customer can use in the guest |
| ecs | `DescribeInvocations` | Metadata of runs the customer already made, so a reading is not asked for twice |
| sts | `GetCallerIdentity` | Which account and principal a credential belongs to |

## Decision tree

1. **Attribute the interface.** Most "the API fails" reports are the customer's own
   business endpoint. One question settles it: what host did the call address, and is
   there a `RequestId` in the response? Run
   `python3 scripts/axes/openapi_integration_guide/openapi_error_triage.py --text "<verbatim>"` - it calls nothing
   and states its confidence. See
   [references/openapi-integration-guide__trigger-triage.md](references/openapi-integration-guide__trigger-triage.md).
2. **Name the topic and read the cloud state.**
   `python3 scripts/axes/openapi_integration_guide/collect_integration_context.py --region <region-id> --instance-id
   <id> --scenario <key>` returns the facts and prints the playbook for that scenario.
   Scenario keys: `oss-mount`, `image-migration`, `cross-region-rds`, `cdn-origin`,
   `ak-security`, `general`.
3. **Get the guest facts the API cannot see.**
   `python3 scripts/axes/openapi_integration_guide/guest_evidence.py --check <name> --os-type <linux|windows>` prints
   one read-only command and what it proves; the customer runs it and pastes the
   output. Never the whole checklist at once
   ([references/openapi-integration-guide__guest-evidence-commands.md](references/openapi-integration-guide__guest-evidence-commands.md)).
4. **Answer from the matching reference**, stating only what the readings support, and
   name the manual console step for anything that changes state.
5. **Close with the contract below**, and hand off where the hand-off matrix says the
   symptom belongs elsewhere.

## Scripts

Standard library only, Python 3.9 or newer, no install step; cloud reads need the
`aliyun` CLI on `PATH` with a configured profile.

| File | Role | Network |
|---|---|---|
| `scripts/axes/openapi_integration_guide/collect_integration_context.py` | Cloud facts for one or more instances plus the scenario playbook | query-class reads |
| `scripts/axes/openapi_integration_guide/guest_evidence.py` | Prints the read-only guest checklist; reports which channel can run it | query-class reads |
| `scripts/axes/openapi_integration_guide/openapi_error_triage.py` | Offline classification of a failure report and its evidence pack | none |
| `scripts/axes/openapi_integration_guide/sts_token.py` | Which account and principal the configured credential belongs to | one read |
| `scripts/axes/openapi_integration_guide/_cli.py`, `scripts/axes/openapi_integration_guide/_constants.py` | Shared call layer with the whitelist gate, masking and retries; all tables | no calls of its own |
| `scripts/axes/openapi_integration_guide/guest_probe.py` | Inert placeholder for a retired name; it refuses to run | none |

## Reference index

- [references/openapi-integration-guide__trigger-triage.md](references/openapi-integration-guide__trigger-triage.md) - whose interface, boundary, scenario routing
- [references/openapi-integration-guide__oss-mount-endpoint.md](references/openapi-integration-guide__oss-mount-endpoint.md) - endpoints, mounts, upload limits, storage cost
- [references/openapi-integration-guide__image-import-export-copy.md](references/openapi-integration-guide__image-import-export-copy.md) - formats, the four flows, irreversibility
- [references/openapi-integration-guide__cross-region-network.md](references/openapi-integration-guide__cross-region-network.md) - internal address reachability, placement at a fixed private IP
- [references/openapi-integration-guide__cdn-oss-ecs-chain.md](references/openapi-integration-guide__cdn-oss-ecs-chain.md) - origin gates, DNS records, where a certificate belongs
- [references/openapi-integration-guide__openapi-cli-errors.md](references/openapi-integration-guide__openapi-cli-errors.md) - region and parameter mechanics, error rows
- [references/openapi-integration-guide__ak-security-response.md](references/openapi-integration-guide__ak-security-response.md) - containment order for a misused credential
- [references/openapi-integration-guide__guest-evidence-commands.md](references/openapi-integration-guide__guest-evidence-commands.md) - the closed read-only checklist
- [references/ram-policies.md](references/ram-policies.md) - the six-action grant and policy document
- [references/openapi-integration-guide__api-contract-gaps.md](references/openapi-integration-guide__api-contract-gaps.md) - not callable, and how to re-verify
- [references/openapi-integration-guide__help-doc-index.md](references/openapi-integration-guide__help-doc-index.md) - what is verified, and the open gaps

## Hand-off matrix

Recognise and route, carrying the facts already collected: disk resize not reflected
in the partition, boot failure and stuck transitions, IO throttling, and inode or
capacity exhaustion go to the four ECS diagnosis skills. CLI installation, profiles
and generic syntax go to `alibabacloud-cli-guidance`. Billing, refunds and commercial
decisions go to a human support ticket. Credentials, RAM changes, CDN, DNS, RDS and
image operations are console actions in the customer's account.

## Interaction contract

Non-interactive: no prompt, no confirmation, no waiting for input, and nothing to
approve - the skill has no capability that a confirmation could unlock. Region,
instance ids and scenario come from arguments; defaults taken from a CLI profile are
reported as defaults, not presented as the customer's choice.

Every run ends with exactly these two lines, reproduced in the answer:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <the single next thing, and who does it>
```

`DEGRADED` is the honest default while a guest reading or a console fact is missing;
`FAIL` means no usable conclusion was produced and the next action names the one
question that would unblock it.
