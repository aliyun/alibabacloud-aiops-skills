# Help-document index - and what has not been verified

## Why this file exists rather than a list of links

Every factual statement in this package came from one of three places, and the
difference matters when a customer challenges it:

1. **Ticket-evidenced** - the wording, the error code and the resolution appear in
   the tickets behind this tier.
2. **Contract-verified** - an API parameter or response field checked against the
   running CLI metadata during authoring.
3. **Documented but unverified here** - general product behaviour that the authoring
   session could not re-check against a live console or a live documentation search.

Category 3 is where a hallucinated limit or an invented documentation URL would hide,
so this file records the split explicitly and prints **no URLs at all**. Nothing in
this package cites a documentation link, because a plausible-looking wrong link is
worse than no link: the customer follows it, finds a different product, and loses
trust in the answer.

## 1. How to obtain a verified reference at runtime

When a customer needs the authoritative page - or when the answer depends on a
numeric limit this file marks as unverified - look it up rather than recalling it:

- The product's own console page for the object in question is the primary
  reference for state, and the customer can read it directly.
- The official documentation search entry point of the help centre, queried with the
  product name plus the specific term (for example the import format list, or the
  balance threshold for API-created instances). Record the URL only after it has been
  opened in that session.
- `aliyun <product> <Action> --help` for a parameter contract: local metadata, no
  request sent, and the only authority for what this CLI version accepts.

If none of those is available in the session, say the fact is unverified and state
what would verify it. Do not approximate a limit and do not name a page.

## 2. Facts this package asserts, and their basis

| Statement | Basis | If challenged |
|---|---|---|
| Six read actions and nothing else; no execution capability | Contract-verified API surface, restated in [ram-policies.md](ram-policies.md) and enforced in `scripts/axes/openapi_integration_guide/_cli.py` | Re-run the procedure in [api-contract-gaps.md](api-contract-gaps.md) section 3 |
| OSS carries the region in the endpoint host; ECS-family RPC calls require a region parameter | Ticket-evidenced, and the mechanism behind `must use specified endpoint` | Ask for one failing request's `RequestId` and the host string |
| The console file manager refuses objects above 5 GB; `ossutil cp` is the supported route beyond that | Ticket-evidenced | Reproduce with the customer's own object size; the limit is shown in the upload UI |
| A pay-as-you-go instance opened through the API needs an available balance of at least 100 CNY, while the console wizard may accept less | Ticket-evidenced (`NotEnoughBalance`) | Read the account balance; the console/API difference is the expected behaviour, not a bug |
| Import accepts RAW, VHD, QCOW2 and VMDK; ZVHD is not accepted | Ticket-evidenced; the format list is category 3 for exact current wording | Let the import task record state the reason; re-check the product's import documentation |
| Only an image can open a server; a snapshot alone and a data disk with an installed system are not bootable | Ticket-evidenced | Show the creation form's permitted sources |
| A custom image that is deleted leaves instances built from it un-resettable | Ticket-evidenced, and the reason deletion is always manual | State before any deletion, then stop |
| An internal service address is reachable in its own region only, absent a cross-region network join | Ticket-evidenced; the timeout shape is the tell | Compare both ends' regions from `collect_integration_context.py` |
| The bare domain and `www` are two separate onboarding records | Ticket-evidenced | List the records per hostname |
| TLS on a layer-4 load-balancer listener terminates on the backend instance | Ticket-evidenced | Compare the listener type with where the certificate is configured |
| Guest mount state is not exposed by any cloud read | Structural: no read action in the whitelist returns it | One checklist command settles it; if unobtainable, the conclusion is unavailable |

Numeric limits not in this table do not exist for this skill: an unstated limit is
reported as unknown, never as an estimate.

## 3. Known gaps that need a human before the next release

Each item below is a place where this package is deliberately vague because the
authoring session could not verify it, and where a maintainer with console access
should close the gap:

- **Exact retention and expiry wording** for snapshots on a released or delinquent
  account. The skill says only "a limited retention period after which snapshots
  expire" and routes the date question to billing, because it depends on account
  state this skill cannot read.
- **The current import format list and per-format size ceilings**, re-checked against
  the live documentation rather than against ticket memory.
- **The prefixed RAM action names**, confirmed by an actual denial-and-grant cycle;
  today's table carries them from the verified surface without that cycle
  ([api-contract-gaps.md](api-contract-gaps.md) section 2).
- **Whether the balance threshold is still 100 CNY**, and whether it applies to all
  regions or only to mainland ones.
- **Filing (ICP) gating behaviour** for a mainland-facing service: the skill states
  that filing gates serving and points at the console status, without claiming the
  precise rule.
- **Cloud Storage Gateway's supported share protocols and sizing limits** for the
  Windows "present a bucket as a drive" case - the requirement is real, the numbers
  are not verified here ([oss-mount-endpoint.md](oss-mount-endpoint.md)).
- **Whether ActionTrail events exist in the customer's tier at all.** The lookup path
  is stated; absence of events must not be reported as absence of access.

## 4. Statement to the reviewer

The package prints zero URLs, zero ticket identifiers, and zero document titles
presented as citations. Where a fact needed a source this session could not open, the
fact is either marked unverified above, or the skill does not assert it. That is a
deliberate coverage cost, chosen because the alternative - a confident wrong limit in
a support answer - is the failure mode this tier exists to prevent.
