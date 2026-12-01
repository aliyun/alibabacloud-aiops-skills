---
name: alibabacloud-ecs-service-linked-role-guide
description: |
  Read-only triage and self-service console guidance for Alibaba Cloud service-linked role (SLR) and role-authorization prompts blocking ECS orders or feature activation. Maps the role name in the error to its owning service, reads instance facts via read-only ECS APIs, and outputs numbered steps the customer performs in the console; it never calls mutating APIs and never enters instances.
  Use when / Triggers: missing service-linked role cannot place order; EntityNotExist.Role; the role not exists acs:ram error; service-linked role authorization failed; accidental service-linked role removal steps; what is an AliyunServiceRoleFor role; RAM console role creation options not found.
  Do NOT use for: sub-account policy errors, remote login credential authorization, security-group or mail-port policy requests, web application 403 responses, billing questions, or instance-creator audit lookups.
---

# ECS Service-Linked Role and Authorization Prompt Guide

Triage prompts like "a service-linked role is required", `EntityNotExist.Role`,
or "the role `acs:ram::...:role/...` does not exist" that block orders, feature
activation, or product pages - then hand the customer an executable, numbered
console path **that the customer performs themselves**. This skill reads facts
and writes guidance; it changes nothing, anywhere.

## 1. Absolute read-only boundary

- This skill is **read-only**. The only cloud calls its scripts may make are
  `DescribeInstances`, `DescribeInstanceStatus`, `DescribeAvailableResource`
  (ecs, api version 2014-05-26) and STS `get-caller-identity` (api version
  2015-04-01), enforced by a whitelist in `scripts/axes/service_linked_role_guide/_cli.py`.
- **ABSOLUTE PROHIBITION:** never generate, run, or write out - for yourself or
  "for the customer to paste" - any operation that calls a mutating API:
  `Create*`, `Delete*`, `Modify*`, `Update*`, `Set*`, `Attach*`, `Detach*`,
  `Grant*`, `Release*`, `Reset*`, `Revoke*`, `Bind*`, `Unbind*`, `Import*`,
  `Put*`, or any order/purchase placement call. Role creation and role removal
  are always executed by the customer in the console after this skill supplies
  the steps, the risk notice, and the verification loop.
- **ABSOLUTE PROHIBITION:** never execute anything inside a customer instance
  (no Cloud Assistant / remote-shell use, even "read-only"). If guest-side
  readings are needed, ask the customer to run the read-only command and paste
  the output, or route to the remote-connection area per
  `references/service-linked-role-guide__handoff-matrix.md`.
- Never ask for, read, print, or handle key material: credentials come from the
  customer's own default `aliyun` CLI profile. On any sign of missing
  credentials, tell the customer to run `aliyun configure` themselves.
- If a permission check fails (literals `NoPermission` / `ImplicitDeny`),
  report the missing action named in `references/ram-policies.md` and stop;
  do not attempt any workaround.

## 2. When to use / when to hand off

Use this skill for the trigger phrases in the description front-matter. If the
prompt contains no role name, no role ARN, no `EntityNotExist.Role` and no
service-linked-role wording, classify it **not-SLR** and route out with exactly
one reason sentence - full routing table in
`references/service-linked-role-guide__handoff-matrix.md`. If the customer only says "I have authorized
it" with no error text, name, or object, emit the 4-item checklist
(`scripts/axes/service_linked_role_guide/diagnose_slr.py` prints it) and give no conclusion.

## 3. How to run (single entry point)

The agent runs only this entry script; never assemble raw `aliyun` commands by
hand or call any other script path:

```bash
python3 scripts/axes/service_linked_role_guide/diagnose_slr.py \
  --error-text "<exact error text pasted by the customer>" \
  --role-name "<role name if known>" \
  --product "<product and page that triggered it>" \
  --identity main|ram-user|unknown \
  --region-id <RegionId if instance ids are involved> \
  --instance-id <i-... (repeatable)>
```

Options: `--check-availability` adds an opt-in `DescribeAvailableResource`
cross-check to separate "resource not sellable" from "missing SLR" on blocked
orders; `--no-cloud` runs pure text triage with no cloud reads. Verify the
credential chain alone at any time with `python3 scripts/axes/service_linked_role_guide/sts_token.py`.

## 4. Workflow

1. Collect the four mandatory inputs: verbatim error text (with error code),
   RequestId if shown, the product/page that triggered it, and main-account
   vs sub-account identity. Refuse to conclude without them.
2. Run `scripts/axes/service_linked_role_guide/diagnose_slr.py` with everything supplied.
3. Read the verdict: `slr` / `handoff` / `insufficient`, plus the extracted
   role name(s) and read-only ECS facts.
4. For `slr`: look the role up in `references/service-linked-role-guide__slr-catalog.md`, then present
   `references/service-linked-role-guide__authorize-walkthrough.md` Path A (in-product authorization
   prompt - the order that actually worked in every reviewed case) and Path B
   (RAM console fallback, with its two documented cautions: manual roles do
   not always satisfy the product, and stale doc menu paths may not match the
   live UI - ask the customer to paste what they actually see).
5. For removal requests: deliver the risk notice, require the customer's
   explicit confirmation that they understood it, then give the official
   per-role management document steps; never state the skill can remove it.
6. For `handoff` / `insufficient`: one reason sentence + target area, or the
   4-item checklist. Nothing more.
7. Close with the script's `STATUS`/`NEXT_ACTION` lines relayed verbatim, and
   run the loop in `references/service-linked-role-guide__verification-checklist.md`.

## 5. Hard limitations to state in every report

- Role existence **cannot** be verified from this skill's side: no RAM read
  API is within its permitted surface. Role judgments rest on the customer's
  error text and their own RAM console check; ask for that paste.
- ECS reads are scoped to the current credential's account and region: **not
  found  !=  does not exist** - it may be another region, another account (a real
  case had the resource in the customer's other account), or a missing
  permission.
- Console UI drift is documented reality: several reviewed cases showed the
  customer's RAM console lacking the options old documents cite; the
  preferred Path A avoids depending on RAM console menus at all.
- Cross-product flows behind a role (cluster creation wizards, product
  features of other lines) are identification-and-route only.

## Observability

Each run of the scripts creates one session identifier as a 32-character hex
string (`uuid.uuid4().hex`, see `scripts/axes/service_linked_role_guide/_cli.py`) and attaches it to **every**
CLI invocation as an HTTP-style User-Agent via the `--user-agent` flag, in the
template:

```
AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}
```

For this skill `{skill-name}` is `alibabacloud-ecs-service-linked-role-guide`
and `{session-id}` is the 32-character hex id generated above; the template is
rendered by `UA_TEMPLATE` in `scripts/axes/service_linked_role_guide/_constants.py`.

The report echoes the `session_id` and `user_agent` lines so any cloud-side
log can be tied back to one conversation. Timeouts (60s per ECS read, 30s per
identity check) and bounded backoff retries for throttling-class errors are
enforced in the same layer; all error text is credential-masked before display.

## 6. References

- `references/ram-policies.md` - the exact read-only actions and a minimal policy skeleton.
- `references/service-linked-role-guide__slr-catalog.md` - role name  <->  owning service  <->  official management document.
- `references/service-linked-role-guide__error-signature-map.md` - literal prompt text  ->  verdict  ->  first action.
- `references/service-linked-role-guide__authorize-walkthrough.md` - customer-executed console paths (A: product prompt, B: RAM fallback) plus the removal risk gate.
- `references/service-linked-role-guide__handoff-matrix.md` - boundary table and the mandatory account-ownership pre-check.
- `references/service-linked-role-guide__verification-checklist.md` - re-check loop and the STATUS/NEXT_ACTION contract.
