# Error-signature map

Maps what the customer literally sees to a triage verdict. The authoritative
copy of the patterns is the code constant `ERROR_SIGNATURES` in
`scripts/axes/service_linked_role_guide/_constants.py`.

| Signature the customer sees | Verdict | What it means | First action |
|---|---|---|---|
| `EntityNotExist.Role` | SLR | The service role a product needs has never been created in this account | Re-run the action on the product page and confirm the on-page authorization prompt (`references/service-linked-role-guide__authorize-walkthrough.md`, path A) |
| `... acs:ram::<account-id>:role/<role-name> ...` in the message | SLR | The message names the exact missing role; extract everything after `role/` | Look the role up in `references/service-linked-role-guide__slr-catalog.md`, then path A |
| Page states a service-linked role must be created before ordering / enabling | SLR | Pre-order authorization gate | Complete the authorization link on the purchase / enablement page, then retry payment |
| `AliyunServiceRoleFor...` role name anywhere in the text | SLR | Named service role involved | Catalog lookup, then path A |
| Role authorization step fails while creating a cluster / migration task | SLR-adjacent | Often a **prerequisite service not yet activated** (for example the RAM service itself); confirm prerequisites first | `references/service-linked-role-guide__authorize-walkthrough.md`, path B |
| "The document says option X, but I cannot find that option in the RAM console" | SLR, UI drift | The console no longer matches stale documentation; do not keep reading steps off the old doc | Ask the customer to paste the option names they actually see, and prefer path A (in-product prompt) |
| Only the words "needs authorization" / "I have authorized it", no error text, no role, no object | Insufficient | Nothing is decidable from this | Emit the 4-item checklist, draw no conclusion |
| Port 25 / SMTP / PTR / rDNS wording | Not SLR | Mail-port policy and compliance confirmation | Handoff (`references/service-linked-role-guide__handoff-matrix.md`) |
| Security group rule wording, or port opening under a special platform account system | Not SLR | Platform approval flow, not RAM roles | Handoff |
| Website / panel shows an "authorization" page, HTTP 403 from the site | Not SLR | Application-level permission on the site itself; also check the customer is in the right account | Handoff, after the account-ownership check |
| Snapshot cost / traffic cost / "authorize an engineer to look" | Not SLR | Billing explanation or remote-login consent, not service roles | Handoff |
| "Which sub-account created this instance" | Not SLR | Change tracing | Handoff to the audit skill |

## Authenticating-failure literals

When a read call is denied, quote the literal code returned (typically
`NoPermission` or `ImplicitDeny`) plus the missing action name from
`references/ram-policies.md`. Never paraphrase an access-denied result with
other wording.

## Regex honesty note

The "role ... not exist ..." wording row is intentionally a loose pattern:
real upstream sentences vary, and one customer-supplied message in the source
evidence was partially redacted. Do not tighten this regex against a guessed
verbatim sentence; if a new exact string must be matched, capture it verbatim
from the customer first and add it here.
