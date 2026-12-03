# OpenAPI and CLI call mechanics, and the errors that come from them

Most tickets in this half of the tier are not resource faults. They are the shape
of a call: which host, which parameter name, which case, which account, which
balance. This file is the mechanism behind those reports.

## 1. Two different ways a region enters a request

| Interface | Region carrier | Failure shape when it is wrong |
|---|---|---|
| ECS-family RPC OpenAPI | An explicit request parameter (`RegionId`) on every call | The action is rejected, or it silently reads a different region than the customer intended |
| OSS | The endpoint host name only; there is no region parameter | `must use specified endpoint`, or a timeout when the internal host of another region is addressed |

This asymmetry is the single most repeated cause in the tier. "I do not pass a
region and OSS still works" is correct behaviour; the same reasoning applied to
`DescribeInstances` is not.

A CLI profile can carry a default region. When it does, an omitted region flag is
not an error - it is a *different region*, which is worse: the call succeeds and
answers a question nobody asked. `scripts/axes/openapi_integration_guide/collect_integration_context.py` prints
the region it actually used, and reports in `auto_filled` any value it took from a
default rather than from the customer.

## 2. Parameter name and case

RPC actions keep PascalCase parameter names: the API parameter is `RegionId`, and
the CLI flag mirrors it. A lowercase variant is not a stylistic choice - it is a
different token, parsed as an unknown or missing parameter, and it can surface as
an endpoint-level error rather than as "bad parameter".

Read the shape from the CLI's own metadata before sending anything:

- `aliyun ecs describe-instances --help` prints the parameter names this CLI
  version accepts for that action. Help output is local: no request is sent.
- Products served by a CLI plugin use a lowercase-hyphenated command instead of a
  PascalCase action name - `aliyun sts get-caller-identity` is that case. Mixing
  the two styles is a usage error, not a permission error.

Re-verify with `--help` before trusting either form: the style is per product, and
this package documents only what it was able to check
([api-contract-gaps.md](api-contract-gaps.md)).

## 3. The error rows that settle this half of the tier

Each row is reproduced by `scripts/axes/openapi_integration_guide/openapi_error_triage.py`, which classifies
offline and calls nothing. Full cause, first check and boundary per row come from
`ERROR_TABLE` in `scripts/axes/openapi_integration_guide/_constants.py`.

| Code or wording | What it actually means | First check |
|---|---|---|
| `NotSupportedEndpoint` | The call reached an endpoint, or used a parameter style, that does not serve that action; the action never ran | Region flag versus endpoint, and the product the action belongs to |
| `must use specified endpoint` | An OSS call is being given a region parameter, or the host does not carry the bucket's region | The endpoint host, read from the console, not from the client file |
| `NotEnoughBalance` | Opening a pay-as-you-go instance through the API needs an available balance of at least 100 CNY (cash plus vouchers); the console wizard may accept less | Balance against that threshold. The same order succeeding in the console is expected, not a contradiction |
| `InvalidOperation.Conflict` | The instance is already in another transition, so the new operation conflicts with it | Instance state, read before anything is requested again; then the instance-state skill |
| `Throttling`, `Throttling.User` | Request rate, not a fault in the call | Back off and retry once with a delay; a script that retries in a tight loop is the cause |
| `NoPermission`, `ImplicitDeny` | The authorization check did not pass for that prefixed action | The missing action from [ram-policies.md](ram-policies.md), quoted verbatim with the returned code |
| `InvalidAccessKeyId`, `SignatureDoesNotMatch` | The credential the CLI resolved is not usable - wrong key, wrong account, or a key that has been disabled | Which principal the credential belongs to, via `sts_token.py` |
| `ERR_NAME_NOT_RESOLVED` | The host in the request does not exist: usually a mistyped bucket name, or a bucket name doubled into the endpoint | The host string, re-read from the console |

Two statements that must not be softened: a permission failure is reported as
**the authorization check did not pass**, quoting `NoPermission` or `ImplicitDeny`,
and the remedy is always the single missing prefixed action - never a wildcard,
never an administrator policy.

## 4. RequestId, and what it is good for

A well-formed `RequestId` (upper-case hexadecimal with hyphens, as the server
issues it) is proof that the request reached the service. That distinction is the
whole triage: a failure with a `RequestId` is a server-side decision that the
product side can look up; a failure without one never left the customer's network
stack and no cloud log will mention it.

Always capture the `RequestId` of at least one failing call before escalating.
Never invent one, and never present a `RequestId` from a *successful* call as
evidence about a failed one.

## 5. Credentials

Authentication is resolved by the `aliyun` CLI default credential chain. Nothing in
this package reads, prints, caches, forwards or accepts an AccessKey pair, an STS
token, or any password:

- There is no credential argument on any script, and none is accepted.
- `--profile` names a profile the customer already configured; it selects a
  credential, it does not carry one.
- Error text is masked before it is printed, so a credential value that appears in
  a CLI error cannot be copied into a ticket by this skill.
- The session id in the observability header is a random value per process; it is
  not a credential and carries none.

## 6. Cost and time statements this half needs

- Balance and refund handling is a commercial process: state the threshold, then
  route the money question to a support ticket. This skill performs no
  create, modify or release operation, so it can never resolve a balance by
  itself.
- Snapshot and custom-image storage is charged even when no instance runs, and a
  snapshot taken as a side effect of creating an image is a common cause of an
  unexpected line on a bill ([oss-mount-endpoint.md](oss-mount-endpoint.md)).
- An import, copy or export task runs for minutes to hours depending on size and
  cross-region distance, and the task state is read by the customer in the console
  ([image-import-export-copy.md](image-import-export-copy.md)).

## 7. What stays outside this skill

Instance type and zone availability beyond the one stock read that is whitelisted,
disk and bandwidth metrics, CDN domains, DNS records, RDS endpoints, RAM user
administration and every write operation. Where the answer needs one of those, this
skill prints the exact object ids to look at and hands the console over.
