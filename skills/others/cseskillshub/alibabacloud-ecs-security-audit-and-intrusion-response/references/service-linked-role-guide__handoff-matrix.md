# Boundary and handoff matrix

This skill answers exactly one question class: *is this blocking prompt a
service-linked role / service-role authorization issue, and if so, what are
the customer-executed steps?* Anything else gets a one-line reason and a
route. Handoff verdicts below are grounded in the source case evidence; the
formal target-skill names are set by the batch skill registry and must be
substituted before publication - until then route by the named area.

## Routing table

| What the customer actually wants | Signal in the text | This skill does | Route to |
|---|---|---|---|
| Product blocked by a missing role | role ARN, `AliyunServiceRoleFor...`, `EntityNotExist.Role`, "service-linked role" | Full handling (this skill) | - |
| Sub-account operator is told *they* lack permission | permission-denied naming the operator, no missing-role wording | Identify as not-SLR, stop | RAM sub-account policy diagnosis area |
| "The console does not show the option the document mentions" (not role-related) | UI/menu lookup wording, no role signal | Keep only SLR/role-entry guidance | Console resource-lookup area |
| "Which account / which person created this instance" | attribution / change tracing | Answer only "what is this role", if asked alongside | Action-trail audit area |
| Customer's own OpenAPI/SDK call semantics, RequestId tracing through a call chain | customer-pasted RequestId with API/SDK context | Quote the role name from the text if present; otherwise route | OpenAPI integration guidance area |
| A non-ECS product's own feature flow (lightweight server domain binding, cloud effect boards, cluster creation flow internals) | product beyond ECS + role already authorized or prompt completed | Generic SLR guidance only; product flow untouched | That product's support area |
| Port 25 / mail send-receive policy / PTR records | mail or port wording | Identify as not-SLR | Mail-port / security-group policy area |
| Snapshot, traffic, billing questions; "authorize" meaning consent for an engineer to log in remotely | billing nouns; remote-login consent wording | Identify as not-SLR | Billing area; remote-connection area |
| Website or panel shows "authorization required" / HTTP 403 from the site itself | 403, panel names, site URLs | Run the account-ownership check first (below), then route | Web-access / control-panel area |
| Port opening under a special platform account system (application approval instead of security group) | platform-account system named | Say it is not an SLR; give only "file the request per that platform's own document" - no submission on their behalf | Platform-approval area |
| "I already performed the authorization" with no object, no error, no symptom | bare authorization statement | Emit the 4-item checklist and refuse a conclusion | stay until inputs exist |
| Requests for someone to act inside their account (delete role for me, clean up for me, phone escalation, account closure) | agency / human-contact wording | Decline politely: this skill (and platform support) never operate inside customer accounts; give the self-service path or the official manual channel | Manual support channel |

## Mandatory pre-handoff check: account ownership

A real case burned support time because the resource lived in the customer's
**other** Alibaba Cloud account. Before handing off anything that names an
instance or domain, run (or ask the customer to confirm):

1. `DescribeInstances` against the current credential for the reported
   instance id(s) - the entry script does this with `--instance-id`.
2. If the instance is invisible: ask the customer to confirm which account
   owns the resource and whether their CLI profile points at that same
   account, before any other area starts diagnosing.

Keep every handoff to exactly: one reason sentence + the target area. Do not
emit diagnostic steps for another area's problem.
