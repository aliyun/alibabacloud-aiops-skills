---
name: alibabacloud-sas-high-frequency-issues
description: |
  Guidance-only Alibaba Cloud Security Center (SAS) ticket support. Performs no cloud mutations and includes no write actions or write permissions. Domains: billing, threat alerts, vulnerabilities, agent/authorization, data protection, compliance, error triage. Built: pay-as-you-go T+1 billing, unexpected activation, annual auto-renewal/unsubscribe, multi-product postpay billing, advisory impact and public-vulnerability coverage/trial, fix failures, scan-task failure/timeout, file provenance, ACK RAM role/STS exposure. Never execute financial-proxy actions or generate change scripts. Triggers: "sas_issue_analyzer.py", "AccessKey", "WAF", "Security Center", "SAS".
---

# Security Center Ticket Support (read-only)

## Execution Principle


**This delivery is pure read-only.** It contains no write actions, write API permissions, or write execution modules. Never perform a configuration change and never generate a "change script for the customer to run manually": output the steps, consequences and verification method. Any change request is answered with a clear capability boundary and self-service guidance.

**Never execute financial-proxy actions**: refunds, vouchers/coupons, fee waivers, compensation, renewal/purchase/payment/top-up. Return `refused` with `disclosure_notice` and do not hand the request to a human.




**MANDATORY: single entry point.** Every diagnosis goes through `scripts/sas_issue_analyzer.py`. Do not bypass the entry to call APIs ad hoc or compose an answer by hand. `scripts/_lookup.py` enforces the read allowlist. 

**MANDATORY: degradation must not become a bare failure report.** On credential failure, permission denial or empty results, still provide the official rule, a self-service verification path and a direction, and state what information is needed to confirm. A pure failure report with no diagnosis is a degraded result.

**MANDATORY: never claim verification without evidence.** Self-checks are phrased as "please run this and read back the result", never "I confirmed / I read back / I fixed it".


**MANDATORY: an empty result is not "no problem".** Every account-level query result carries an account-scope statement (the account the current credential belongs to; under an assumed role an empty result does not mean absence).

**MANDATORY: use verified read capabilities before generic guidance.** For account-level facts (version, authorization, vulnerabilities, alerts, scan/quarantine state, assets, snapshots, security groups, RAM/AK state, ActionTrail, bills), follow the bounded read-only capability graph in `scripts/_evidence.py` and the verified declarations in `references/read-capabilities.json`. Query the current authorized account only. An empty page, a permission denial or an unavailable provider is not "no problem": state the query scope and degrade to self-check or an explicit boundary. Never echo raw API payloads, credentials or internal evidence; only a short customer-safe evidence sentence may enter `customer_answer`.

## Credentials

Use the default credential chain only (environment / credentials file / CLI profile). **Never hardcode or prompt for
AK/SK**, never print credentials in clear text. Use only the default credential chain or a short-lived assumed role; never use a long-lived AK as a stand-in for the runtime credential path. Complete injected `ALIBABA_CLOUD_ACCESS_KEY_ID` + `ALIBABA_CLOUD_ACCESS_KEY_SECRET` (optionally with `ALIBABA_CLOUD_SECURITY_TOKEN`) credentials are passed only through the child-process environment with `ALIBABA_CLOUD_IGNORE_PROFILE=TRUE`; they are never placed in argv, logs, stdout or files. Partial env credentials are never used: the entry ignores incomplete env variables, strips inherited env credential aliases, and falls back to an explicit `--profile` or the default CLI profile; if no usable credential source exists it fails closed (exit 3).

```bash
aliyun sts get-caller-identity --profile <profile>   # confirm AccountId / Arn / IdentityType first
export SAS_CLI_PROFILE=<profile>                     # the entry selects the profile from this
```

Exit codes: `0` normal, `3` CREDENTIAL-FAIL-CLOSED, `4` AUTHORIZATION-GAP, `5` TARGET-NOT-FOUND.
Credential failure and permission denial **must be separated**: the former fails closed, the latter records the missing
action and continues without aborting the whole diagnosis.

## Permissions and Side Effects

- **Network**: by default the only outbound calls are `aliyun` CLI requests to Alibaba Cloud OpenAPI endpoints (HTTPS). Only when `--resolve-handoff --download-if-missing` is invoked after the customer chose `A` and the consent token is valid, the resolver also performs HTTPS GETs to `skills.aliyun.com` and, for pinned fallback only, `api.github.com` and `raw.githubusercontent.com` to fetch one catalog-pinned companion skill package. No other hosts, no metadata endpoints, no webhooks, no telemetry, no external model providers; no credentials are sent; downloaded content is verified and never executed.
- **Files written**: stdout only by default. Files are written only when the caller explicitly passes `--json-out`, `--answer-out` or `--session-file`, and only to those given paths. When one of the four companion A/B handoff cards is issued, the analyzer also records that offer in a local consent ledger `handoff-cards.json` under the OS application state directory (`ALIBABACLOUD_SAS_HIGH_FREQUENCY_ISSUES_HOME` overrides; default `~/Library/Application Support/alibabacloud-sas-high-frequency-issues` on macOS, `%LOCALAPPDATA%/alibabacloud-sas-high-frequency-issues` on Windows, `$XDG_STATE_HOME/alibabacloud-sas-high-frequency-issues` on Linux) with mode `0600`, 24-hour TTL and at most 200 entries. The ledger stores only target skill, family, issue time, a random single-use consent token and its used/answer audit flags; it never stores customer prose or credentials. When `--resolve-handoff --download-if-missing` installs a missing companion skill, verified files are written only under `<state-dir>/.alibabacloud-sas-handoff-cache/<slug>/` with a `0700` cache directory and `0600`/`0644` files; an existing customer-local copy is never overwritten or hot-updated, and only this skill's own cache copy may be replaced. Nothing is written to the skill directory or any global configuration; no cron/systemd/launchd jobs, hooks or shell-profile edits.
- **Credentials**: default credential chain only (environment / credentials file / CLI profile); never hardcoded, never prompted, never printed. `SAS_CLI_PROFILE` selects the profile and `aliyun sts get-caller-identity --profile <profile>` confirms it first.
- **Subprocesses**: `aliyun` is invoked as an argument list with `shell=False`, a 60s timeout (`SAS_API_TIMEOUT`) and a per-turn call budget of 16 (`SAS_MAX_CALLS`).

- **Write actions**: none. This skill never executes configuration changes; change requests are answered with guidance and self-service steps only.


- **Data**: no customer data is sent anywhere; customer-facing output is sanitized; credentials, raw API payloads and customer prose are never persisted.

## User Confirmation

Read-only queries need no per-call confirmation. Any request recognized as a change is answered with guidance (`--requested-action` exercises the gate alone).

Refund/voucher/waiver/renewal/payment requests are **forbidden financial-proxy cases** in every profile: refuse and never transfer; feature launch dates, legal disclosure, penetration-test reports and compliance certificates are human-only cases and must be handed off honestly without promising an outcome. Downloading a missing companion skill is never automatic: it requires the customer's choice `A` on the offered A/B card and a valid single-use consent token; the code refuses otherwise.

## Trigger Conditions

Representative triggers for the seven domains are in the frontmatter description. The routing source of truth is
`references/routing-table.json` (it also carries the Chinese synonym lexicon used at runtime, because the platform
requires an English-only description). The first question establishes the initial scene. In multi-turn conversations
the priority is **current-turn strong domain signal > previously confirmed sticky scene > first question**; a short
follow-up with no strong signal keeps the confirmed scene. When the customer asks deictically ("what does this mean /
do I need to handle it") and the whole text contains no concrete object noun, **clarify first; never guess a domain**.

**MANDATORY companion-ownership gate before diagnosis.** Every request first passes the ownership check
(`python3 scripts/sas_issue_analyzer.py --handoff-check --text "<customer prose>"`; source of truth
`references/symptom-ownership.json`), which classifies it into exactly one of three hand-off classes and never
re-implements a capability owned elsewhere: (1) symptom families owned by the four companion published skills
(mining, AK-leak investigation, web tampering/hijack, access-log attack analysis) are recognized and handed off via
the A/B card below, never diagnosed here; (2) other-product requests (WAF, Cloud Firewall, DDoS, etc.) get plain-text
boundary guidance and a single referral, never solved here; (3) human-only cases (penetration-test reports, compliance
certificates, legal disclosure, feature-launch promises) are handed off honestly without promising an outcome. A hit
transfers or refers honestly together with its required-input gate (clarify first if the input is missing, never
blind-transfer); financial-proxy requests are refused, not transferred (see User Confirmation).

**A/B handoff card for four companion families.** When the route matches one of the four companion symptom families (mining, AK leak investigation, web tampering/hijack, access-log attack analysis), the analyzer returns `cardText`, `customerMessage` and the internal `handoffConsentToken`, and uses the card as the whole reply. Render `cardText.header` as the control's short chip, `cardText.question` as its single-line heading, and the two `cardText.options` in order as its only options. Option A transfers to the matched companion security skill; option B declines handling and keeps the request in this skill. Copy the card strings verbatim: never reword, translate, merge, reorder or extend them, and never also post the card in chat. When the host has no structured choice control, send `customerMessage` verbatim as the whole reply. Other-product requests stay plain-text boundary guidance. `handoffConsentToken` is a host-internal single-use handle bound to the offered target, persisted only in the local consent ledger, spent by the first authorized handoff and expired after 24 hours. **ABSOLUTE PROHIBITION** on showing or naming `handoffConsentToken` to the customer, asking the customer for it, or reusing a token from another card, target or run. **MANDATORY code-level gate**: only after the customer chooses `A` on the rendered card, call `python3 scripts/sas_issue_analyzer.py --resolve-handoff --target-skill <target_skill> --customer-answer A --consent-token <handoffConsentToken>`. If the JSON returns `"ok": false`, `"nextAction": "download_required"` and the customer still chose `A`, rerun once with `--download-if-missing` using the same token and `A` (this response did not spend the token). With `--download-if-missing`, the resolver validates the consent token in code before any network access, downloads only the catalog-pinned package into this skill's own verified cache, checks every file hash, and never overwrites or executes a customer-local copy. Proceed to load or invoke the matched companion skill from `local.path` only when the JSON returns `"ok": true`, `"decision": "authorized"` and `"nextAction": "transfer_to_skill"` (`reason` is `local_verified` or `installed_verified`). If the token is absent, malformed, expired, already spent, or bound to another target, the answer is not `A`, or download/verification fails, the resolver returns `ok: false`; then stay in this skill, do not transfer, and report that the handoff could not be authorized. On `B` or no answer: no resolver call, no download, no transfer, stay in this skill. **ABSOLUTE PROHIBITION** on passing an answer the customer did not choose: the resolver can prove a card was offered here and an answer was stated, but cannot prove the customer actually spoke.

## Input Parameters

| Parameter | Required | Meaning |
|---|---|---|
| `--text` | one of two | Customer prose |
| `--ticket-json` | one of two | Optional host context with `fq` / `cust_dialog` / `current_turn` / `prior_customer_turns` / `prior_agent_reply` / optional `attachment_ocr`; host metadata such as `ticket_id` is ignored and never echoed |
| `--profile` | no | CLI profile; defaults to `SAS_CLI_PROFILE` |
| `--billing-cycle` | no | Billing cycle `YYYY-MM`, used to break down bill items |
| `--ocr-file` | no | Local OCR text of screenshots the customer uploaded |
| `--no-api` | no | Offline knowledge leg (no API call; explicitly recorded as unavailable, never faked) |
| `--route-question` / `--handoff-check` / `--requested-action` | no | Route only / ownership only / capability gate only |
| `--resolve-handoff --target-skill <skill> --customer-answer A --consent-token <token> [--download-if-missing]` | only when resolving A/B handoff | Code-level consent verification, verified local-copy lookup, and optional hash-verified download into this skill's cache; refuses without a fresh matching offer token and stated `A` |

| `--capability-profile` | no | Only `sas_readonly` is accepted; unknown values fail closed to read-only |


| `--json-out` / `--answer-out` | no | Write the public JSON (`customer_answer`, `exit_code`) and the customer-facing answer |

**Multi-turn conversation entry.** For host-managed conversations, use `scripts/sas_conversation.py` with a per-turn
JSON request (previous `state`, current `turn.text` / same-turn `attachment_ocr`, and optional host-supplied
`prior_context` / `prior_agent_reply`). The host owns and persists `ConversationState` and any `ticket_id`; the skill
returns `customer_answer`, updated `state`, `pending_question`, `status` (`clarifying` / `answered` / `handoff` /
`awaiting_substantive`), and `exit_code`, with no `ticket_id` or internal audit payload. Internally the analyzer receives
explicit `current_turn`, `prior_customer_turns`, `prior_agent_reply`, `sticky_scene` and `current_topic` fields; branch
selection uses the current turn, while history is context only. The skill controls clarification policy and slot-filling;
short acknowledgements return a brief reply instead of repeating the prior answer. `--session-file` is only a local
debugging convenience, not the production state store.

**Prose and screenshot evidence are used separately.** Intent recognition, capability limits and the document leg use
customer prose only; OCR is used solely as error-string fingerprint evidence. Console menu noise (application
vulnerabilities / emergency vulnerabilities / security-operations agent / images) otherwise causes false capability
and container-intent hits.

## Module Index

| File | Responsibility |
|---|---|
| `scripts/sas_issue_analyzer.py` | Single-turn analysis entry: route, credential gate, area execution, intent disposition, internal contract assembly, customer answer rendering; CLI serializes customer-facing fields only |
| `scripts/sas_conversation.py` | Multi-turn orchestration: host-supplied `ConversationState`, slot extraction, clarification gate, state transition, calls `sas_issue_analyzer.py` |
| `scripts/_lookup.py` | Read-only OpenAPI throat (read allowlist, timeout, retry, masking, multi-region, User-Agent) |
| `scripts/_capabilities.py` | Loads the package `action-capabilities.json`; resolves the read-only profile; handles forbidden categories and generic change-request boundary classification |
| `scripts/_disclosure.py` | Track-3 `disclosure_notice` selection, short customer notice, overclaim guard |
| `scripts/_handoff_cards.py` | Pinned A/B handoff card lookup, single-use consent token ledger and `--resolve-handoff` verification for the four companion security skills |
| `scripts/_handoff_install.py` | Verified `--download-if-missing` package fetch, hash verification and cache install for the four companion security skills (never executes downloaded content) |

| `scripts/_guardrails.py` | Credential fail-closed, permission split, boundary gate, answer sanitizing, degradation floor |
| `scripts/_routing.py` | Seven-domain convergence, coarse-entry dispatch (C scheme), sub-scene branches, hand-off ownership, triage fallback |
| `scripts/_entry_run.py` | Entry-level answer when the branch inside a determined entry is still undetermined (criterion + shared rules + one discriminating question; never guesses a branch) |
| `scripts/_intents.py` | Multi-intent recall, explicit per-intent disposition, over-asking detection |
| `scripts/_doc_leg.py` | Frozen T1 anchor ranking, capability-limit check, action gate, self-check-first list |
| `scripts/_report.py` | Internal context assembly and customer answer rendering |
| `scripts/areas/billing/run.py` | Built billing sub-scenes, including annual auto-renewal/unsubscribe, multi-product postpay boundaries, and account-level paid-product/open-status self-check |
| `scripts/areas/vuln/run.py` | Built vulnerability sub-scenes, including public-vulnerability coverage/trial |
| `scripts/areas/consult/run.py` | The three built cross-domain consult sub-scenes (shared-knowledge direct answer, no hand-off, no hop) |
| `scripts/areas/{threat,access,dataprotect,compliance,triage}/run.py` | Honest fallback for unbuilt domains (direction + clarification, no guessed answer) |

## Orchestration

```
customer prose -> handoff_check (companion-skill families / cross-product / human-only)
                    | hit -> honest hand-off + input gate (clarify if input missing, never blind-transfer)
                    v
                  underspecified? yes --> triage clarification (no domain guessing)
                    | no
                    v
                  current-turn strong signal > sticky scene > first question
                    -> seven-domain convergence -> sub-scene (strong token adds specificity)
                    | built   -> areas/<domain>/run.py (read-only API self-check + knowledge leg)
                    | unbuilt -> areas/<domain>/run.py honest fallback
                    v
                  intent recall -> explicit per-intent disposition (silent ignore is a defect)
                    v
                  over-asking check -> contract assembly -> customer answer rendering
```

**Self-check first.** Any field obtainable via API or console is self-checked, never pushed back to the customer
(list in `references/selfcheck-first.json`). Business-side exclusive information (file/process ownership, the error
text the customer sees, the closure time the customer claims, whether a component is actually used) **must be asked**
and is exempt.

**MANDATORY: semantic dispatch for the billing cluster.** Lexical matching only recalls candidates and must never
dispatch on its own. When the contract reports `needs_semantic_dispatch=true`, you **must** choose the target
yourself using `references/dispatch-definitions.json` (six billing definitions plus decision rules), based on the
customer's **primary request in the first question** — not on every topic mentioned. Then re-run the entry with
`--dispatch-scene <chosen>`; the contract records `dispatch_basis=agent_semantic` and the overridden
`lexical_suggestion` for audit.

**The dispatch target is the coarse entry (C scheme).** `references/routing-table.json` `entries` holds the seven
canonical entries (four billing, one consult, two vulnerability); the 87 sub-scenes remain knowledge units and are
branches inside an entry. `--dispatch-scene` accepts **either** an entry name (take it verbatim from the `entries`
keys) or a built sub-scene name. Passing an entry records `dispatch_basis=agent_semantic_entry` with
`branch_undetermined=true`, and the answer comes from the entry layer: criterion, shared official rules, one
discriminating question, and an honest list of which branches are not implemented. **Prefer dispatching the entry
when you cannot determine the branch** — that is a valid, non-guessing outcome, not a failure. A sub-scene you pass
is only used as the answer branch when it belongs to the resolved entry; otherwise the entry wins and the branch
stays undetermined. `pred_entry`, `entry_basis`, `entry_children` and `branch_undetermined` are always reported.

If the first question is too vague to distinguish (for example a bare "billing
question" with no object or phenomenon), choose `CLARIFY` and ask one question instead of guessing. If the primary
request is not billing at all, choose `NOT_BILLING` and fall back to object-first judgement. Behavior: do not guess when the first question is too vague; choose CLARIFY and ask one question.

## Execution Flow

1. Route and confirm ownership: `python3 scripts/sas_issue_analyzer.py --route-question --text "<customer prose>"`.
2. Single-turn analysis: `python3 scripts/sas_issue_analyzer.py --text "<customer prose>" --profile <profile> --capability-profile sas_readonly --json-out /tmp/c.json --answer-out /tmp/a.txt`.
3. Multi-turn host step (per customer message): `python3 scripts/sas_conversation.py --turn-json /tmp/turn.json --profile <profile> --json-out /tmp/turn_out.json --answer-out /tmp/answer.txt`; the host persists `state` from the output and passes it back next turn.

4. Authorize a companion-skill handoff only after the customer chooses `A` on the A/B card: `python3 scripts/sas_issue_analyzer.py --resolve-handoff --target-skill <target_skill> --customer-answer A --consent-token <handoffConsentToken>`; if it returns `nextAction: download_required`, rerun the same call with `--download-if-missing`. Transfer and load the companion skill from `local.path` only when the JSON returns `ok: true`, `decision: authorized` and `nextAction: transfer_to_skill`; any refusal stays in this skill and reports the gap.
5. Exercise the capability gate when a change is requested: `python3 scripts/sas_issue_analyzer.py --requested-action "disable pay-as-you-go" --capability-profile sas_readonly`.

## Observability

Every CLI call carries a User-Agent built as
`AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{version}`, where `{skill}` is the package name
`alibabacloud-sas-high-frequency-issues`, `{session-id}` is a **32-character hex string** generated once per run with
`uuid4().hex` (only its last four characters are logged), and `{version}` is read from `references/manifest.json`.
The flag used is `--user-agent`; the header name is `User-Agent`.

The CLI emits **only customer-facing fields and host-internal handoff handles**: `customer_answer` plus `exit_code`,
optional `cardText`, `customerMessage` and `handoffConsentToken` for the four companion A/B handoff cards, and for
multi-turn the host-persisted `state`, `pending_question` and `status`. `handoffConsentToken`, `local.path`, `reason`
and `installResult` from `--resolve-handoff` are host-internal only: never place them in customer messages, card text,
logs or state shown to the customer. `ticket_id` is host-owned and must not appear in public output or state. Internal
evidence, audit traces and the internal contract are not part of CLI output and must not be shown to customers. Internally
the analyzer still builds a contract to drive answer rendering and contract checks; a separate harness may inspect it,
never the skill's public output.

## Important Notes

- **Billing cycles differ per product.** SAS bills hourly and settles daily (T+1); OSS settles hourly with a 1-3 hour
  delay; snapshots round up to one hour; Cloud Backup still bills on the deletion day and stops the next day.
  **Never extrapolate the SAS T+1 rule to hourly products.**
- **Alerts require a dual query**: both `Dealed=N` and `Dealed=Y` (querying only `N` can miss handled alerts, so it
  wrongly concludes "no alerts"). The alert view region must match the instance region.
- **Capability limits must be stated explicitly**: application/emergency/Web-CMS vulnerabilities have no one-click fix;
  the security-operations agent's pay-as-you-go cannot be disabled separately; security reports cannot target a single
  asset; logs can only be cleared in full. See `references/capability-limits.json`.
- **Time-source ranking**: backend activation record (second precision) > order detail page (self-service) >
  notification screenshot / SMS (**not admissible as time evidence**).
- **The SAS RAM action prefix is unverified** (`yundun-aegis:` vs `sas:`). An `eventSource` of `sas.*` does not imply
  the RAM prefix; do not infer it.
- **ActionTrail parameters** must use `LookupAttribute.n.Key/Value`; service-name and event-name flags are not valid
  parameter names. All CLI calls use the core `aliyun` CLI RPC form; no product plugin is required.
- Official document anchors are bundled in `references/doc-anchors.json`; there is no runtime web search for documents.
- Customer ticket data stays local: never exfiltrate it and never commit it to any git repository.

## Examples

**Input**: "vulnerability fix failed on my ECS" plus screenshot OCR containing `ErrorCode:133` and
`zhudongfangyu.exe is running`.
**Output**: third-party active defense blocking the fix, decisive check (is the
`zhudongfangyu.exe` process running), prefer uninstalling the third-party antivirus (**closing its UI does not stop
the active-defense process**), snapshot first, retry in the console and read back the status, and capture a new error
code if it still fails. Guidance only; the uninstall is never performed for the customer.

**Input**: "Kylin published a kylin-disk-encryption vulnerability KVE-2026-0559 on 2026-09-07; does it affect us?"
**Output**: account-level OS inventory, then an explicit "not affected" if all assets run Alibaba Cloud Linux, plus the
business-relevance decision rule, the note that components inside containers must be checked separately, and the
supported-vulnerability list page.

## Resources

- `references/routing-table.json` - seven-domain lexicon, sub-scene routing, deictic-ambiguity rule (source of truth)
- `references/intent-signatures.json` - intent signatures and already-provided-fact patterns (source of truth)
- `references/knowledge/error-strings.json` - error-string fingerprints, mitigations, advisory playbook, scan cycles
- `references/knowledge/billing-rules.json` - billing-cycle table, module map, misconception corrections
- `references/knowledge/billing.md` / `references/knowledge/vuln.md` - knowledge and criteria for the two built domains
- `references/areas/not-built.md` - honest boundaries and directions for the five unbuilt domains
- `references/doc-anchors.json` - bundled official documentation anchors
- `references/capability-limits.json` - "fundamentally unsupported" capability list
- `references/selfcheck-first.json` - self-check-first list (self-checkable fields vs must-ask fields)
- `references/read-capabilities.json` - verified read-only capability graph, API declarations and verification scope
- `references/action-classes.json` - action permission classes (auto-read / guide-only / not-built)
- `references/symptom-ownership.json` - unique symptom-family ownership and hand-off boundaries
- `references/handoff-cards.json` - pinned A/B handoff card copy and consent contract for the four companion security skills
- `references/handoff-catalog.json` - pinned public package integrity for verified `--download-if-missing` downloads of the four companion security skills
- `references/action-capabilities.json` - capability profile and read-action allowlist; forbidden categories; disclosure templates
- `references/ram-policies.md` - read-only RAM actions and unverified items
- `references/manifest.json` - package name and version (source of the User-Agent version)