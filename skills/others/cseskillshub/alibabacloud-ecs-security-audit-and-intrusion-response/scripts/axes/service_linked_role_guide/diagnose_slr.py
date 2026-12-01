#!/usr/bin/env python3
"""Single entry point for the ECS service-linked-role (SLR) guide skill.

Pipeline:
  1. Classify the customer's authorization prompt (SLR / not-SLR / insufficient)
     from the pasted error text using built-in signatures.
  2. Optionally pull read-only ECS facts (instance existence, region, status,
     and for order-blocking cases, resource availability) via the aliyun CLI.
  3. Emit an evidence-based report: role explanation, customer-executed
     authorization guidance (product-page prompt first), risk notice for
     removal requests, verification loop, and a STATUS / NEXT_ACTION contract.

ABSOLUTE PROHIBITION (enforced by _cli.run_aliyun): this script only calls
DescribeInstances, DescribeInstanceStatus, DescribeAvailableResource and
STS get-caller-identity. It never calls, generates, or writes out any
Create / Delete / Modify / Update / Set / Attach / Detach / Grant / Release /
Reset / Revoke / Bind / Unbind style operation -- not for itself, and not as
a "script for the customer to run". Every remediation action in the report is
a numbered console step that the customer performs manually.
"""

import argparse
import json
import re
import sys

from _cli import CliError, build_user_agent, new_session_id, run_aliyun
from _constants import (
    DEFAULT_REGION,
    ECS_PRODUCT,
    ERROR_SIGNATURES,
    HANDOFF_CLOSE_TEMPLATE,
    LIMITATION_READ_SCOPE,
    LIMITATION_ROLE_EXISTENCE,
    MAX_INSTANCE_IDS_PER_CALL,
    PRIMARY_GUIDANCE,
    REQUIRED_INFO_CHECKLIST,
    SECONDARY_GUIDANCE,
    DELETE_RISK_NOTICE,
    SKILL_NAME,
    SLR_ROLE_CATALOG,
    STATUS_DEGRADED,
    STATUS_FAIL,
    STATUS_OK,
    UNKNOWN_ROLE_FALLBACK,
    VERIFICATION_STEPS,
)

ROLE_ARN_RE = re.compile(r"acs:ram::[0-9]+:role/([A-Za-z0-9._-]+)")
ROLE_NAME_RE = re.compile(r"(?i)\b(aliyun(?:servicerolefor|ooslifecyclehook)[a-z0-9]+)\b")
REQUEST_ID_RE = re.compile(r"(?i)\brequest\s*id[:=]\s*([0-9A-F-]{8,})")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="diagnose_slr.py",
        description="Classify an Alibaba Cloud authorization prompt and produce "
                    "customer-executed console guidance (read-only skill).",
    )
    parser.add_argument("--error-text", default="",
                        help="Exact error/prompt text from the console or API response.")
    parser.add_argument("--role-name", default="",
                        help="Role name if already known (e.g. AliyunServiceRoleForSWAS).")
    parser.add_argument("--product", default="",
                        help="Product whose page triggered the prompt (e.g. swas, ack, smc, ecs order).")
    parser.add_argument("--identity", choices=("main", "ram-user", "unknown"), default="unknown",
                        help="Whether the operator is the main account or a RAM sub-account.")
    parser.add_argument("--region-id", default="",
                        help="RegionId for optional read-only ECS checks.")
    parser.add_argument("--instance-id", action="append", default=[],
                        help="ECS instance id(s) to verify against the current credential (repeatable).")
    parser.add_argument("--check-availability", action="store_true",
                        help="For order-blocking cases: read DescribeAvailableResource to "
                             "separate 'resource not sellable' from 'missing SLR'.")
    parser.add_argument("--destination-resource", default="InstanceType",
                        help="DestinationResource for --check-availability (default: InstanceType).")
    parser.add_argument("--instance-type", default="",
                        help="InstanceType filter used with --check-availability.")
    parser.add_argument("--no-cloud", action="store_true",
                        help="Skip all cloud reads (pure text triage).")
    return parser.parse_args(argv)


def extract_roles(text):
    roles = [m.group(1) for m in ROLE_ARN_RE.finditer(text)]
    roles += [m.group(1) for m in ROLE_NAME_RE.finditer(text)]
    seen, ordered = set(), []
    for role in roles:
        low = role.lower()
        if low not in seen:
            seen.add(low)
            ordered.append(role)
    return ordered


def classify(error_text, role_name, product):
    """Return (verdict, hits) where verdict in {'slr','handoff','insufficient'}."""
    combined = " ".join(x for x in (error_text, role_name, product) if x)
    if not combined.strip():
        return "insufficient", []
    hits = []
    for sig in ERROR_SIGNATURES:
        if re.search(sig["pattern"], combined):
            hits.append(sig)
    if any(h["class"] == "slr" for h in hits):
        return "slr", hits
    if any(h["class"] == "handoff" for h in hits):
        return "handoff", hits
    # "authorized / needs authorization" with no role signal at all: undetermined.
    return "insufficient", hits


def role_guidance(role):
    entry = SLR_ROLE_CATALOG.get(role.lower())
    if entry:
        return entry
    return None


def read_ecs_facts(args, session_id, user_agent, warnings):
    """Best-effort read-only ECS facts; failures degrade, never abort."""
    facts = {"instances": [], "status": [], "availability": None}
    if args.no_cloud or not args.instance_id and not args.check_availability:
        return facts
    region = args.region_id or DEFAULT_REGION
    if region == DEFAULT_REGION and args.instance_id:
        warnings.append("RegionId not given; defaulted to %s for reads. "
                        "A miss here may just mean the instance lives in another region." % DEFAULT_REGION)

    if args.instance_id:
        ids = args.instance_id[:MAX_INSTANCE_IDS_PER_CALL]
        try:
            data = run_aliyun(
                ECS_PRODUCT, "DescribeInstances",
                params={"RegionId": region, "InstanceIds": json.dumps(ids),
                        "PageSize": max(len(ids), 10)},
                session_id=session_id, user_agent=user_agent,
            )
            found = {}
            for inst in (data.get("Instances") or {}).get("Instance", []) or []:
                found[inst.get("InstanceId", "")] = {
                    "InstanceId": inst.get("InstanceId"),
                    "Status": inst.get("Status"),
                    "RegionId": inst.get("RegionId", region),
                    "InstanceType": inst.get("InstanceType"),
                    "SecurityGroupIds": (inst.get("SecurityGroupIds") or {}).get("SecurityGroupId", []),
                }
            facts["instances"] = [found.get(i) or {"InstanceId": i, "Visible": False} for i in ids]
            facts["visible_in"] = "%s (current credential's account)" % region
        except CliError as exc:
            warnings.append("DescribeInstances failed [%s]; instance facts not retrieved. "
                            "If the message cites missing permission, the account administrator "
                            "must grant ecs:DescribeInstances (see references/ram-policies.md)." % exc.code)
        try:
            sdata = run_aliyun(
                ECS_PRODUCT, "DescribeInstanceStatus",
                params={"RegionId": region,
                        "InstanceId.1": args.instance_id[0]},
                session_id=session_id, user_agent=user_agent,
            )
            for st in (sdata.get("InstanceStatuses") or {}).get("InstanceStatus", []) or []:
                facts["status"].append({"InstanceId": st.get("InstanceId"), "Status": st.get("Status")})
        except (CliError, IndexError) as exc:
            code = getattr(exc, "code", "CliError")
            warnings.append("DescribeInstanceStatus skipped [%s]; status line omitted." % code)

    if args.check_availability:
        try:
            adata = run_aliyun(
                ECS_PRODUCT, "DescribeAvailableResource",
                params={"RegionId": region,
                        "DestinationResource": args.destination_resource,
                        "InstanceType": args.instance_type or None},
                session_id=session_id, user_agent=user_agent,
            )
            inv = (adata.get("AvailableZones") or {}).get("AvailableZone", []) or []
            facts["availability"] = {
                "zones_with_capacity": [z.get("ZoneId") for z in inv],
                "raw_status": adata.get("Code") or "OK",
            }
        except CliError as exc:
            warnings.append("DescribeAvailableResource failed [%s]; cannot separate "
                            "'resource not sellable' from 'missing SLR' automatically." % exc.code)
    return facts


def build_report(args):
    session_id = new_session_id()
    user_agent = build_user_agent(session_id)
    warnings = []

    text = args.error_text or ""
    roles = extract_roles(text)
    if args.role_name:
        roles = [args.role_name] + [r for r in roles if r.lower() != args.role_name.lower()]
    request_ids = [m.group(1) for m in REQUEST_ID_RE.finditer(text)]
    verdict, hits = classify(text, args.role_name, args.product)

    lines = []
    lines.append("=" * 72)
    lines.append("ECS SERVICE-LINKED ROLE / AUTHORIZATION PROMPT - TRIAGE REPORT")
    lines.append("skill: %s" % SKILL_NAME)
    lines.append("session_id: %s" % session_id)
    lines.append("user_agent: %s" % user_agent)
    lines.append("=" * 72)
    lines.append("")
    lines.append("[Evidence collected]")
    lines.append("- error text provided: %s" % ("yes" if text else "no"))
    lines.append("- role names extracted: %s" % (", ".join(roles) if roles else "none"))
    lines.append("- RequestId captured: %s" % (", ".join(request_ids) if request_ids else "none"))
    lines.append("- product/page: %s" % (args.product or "not stated"))
    lines.append("- operator identity: %s" % args.identity)
    for h in hits:
        lines.append("- signature matched: %s -> %s" % (h["meaning"], h["class"]))
    lines.append("")

    facts = read_ecs_facts(args, session_id, user_agent, warnings)
    if args.instance_id and not args.no_cloud:
        lines.append("[Read-only ECS facts (instance ownership / region / status)]")
        if facts["instances"]:
            for inst in facts["instances"]:
                if inst.get("Visible") is False:
                    lines.append("- %s: NOT visible via DescribeInstances in %s" %
                                 (inst["InstanceId"], facts.get("visible_in", "")))
                else:
                    lines.append("- %s: status=%s region=%s type=%s security_groups=%s" % (
                        inst.get("InstanceId"), inst.get("Status"), inst.get("RegionId"),
                        inst.get("InstanceType"), ",".join(inst.get("SecurityGroupIds") or [])))
            invisible = [i for i in facts["instances"] if i.get("Visible") is False]
            if invisible:
                lines.append("- ACTION REQUIRED: some instances are invisible under the current "
                             "credential/account. First confirm you are operating the account that "
                             "actually owns them (a frequent real-world cause: logged into the wrong "
                             "account). %s" % LIMITATION_READ_SCOPE)
        else:
            lines.append("- not retrieved (see warnings)")
        for st in facts["status"]:
            lines.append("- status: %s -> %s" % (st.get("InstanceId"), st.get("Status")))
        if facts["availability"]:
            lines.append("- availability: %s" % json.dumps(facts["availability"]))
        lines.append("")

    lines.append("[Classification] verdict=%s" % verdict)
    if verdict == "insufficient":
        lines.append("The prompt does not contain a role name, role ARN, EntityNotExist.Role, or "
                     "service-linked-role wording. With only generic 'authorization needed' text no "
                     "conclusion can be drawn. Please supply:")
        for item in REQUIRED_INFO_CHECKLIST:
            lines.append("  %s" % item)
        lines.append("")
        lines.append("Self-check while you gather them: if the full error text contains a role name "
                     "(AliyunServiceRoleFor...), an ARN (acs:ram::...:role/...), or the words "
                     "service-linked role / EntityNotExist.Role, this skill can proceed; otherwise "
                     "the issue lies in another area (policy approval, port rules, website itself).")
        status, next_action = STATUS_DEGRADED, "collect-4-required-inputs"
    elif verdict == "handoff":
        hit = next(h for h in hits if h["class"] == "handoff")
        lines.append(HANDOFF_CLOSE_TEMPLATE.format(reason=hit["meaning"],
                                                   target=hit["source"]))
        lines.append("The 4-item checklist below still helps the receiving area:")
        for item in REQUIRED_INFO_CHECKLIST:
            lines.append("  %s" % item)
        status, next_action = STATUS_OK, "handoff-to-other-skill"
    else:
        status = STATUS_OK
        next_action = "customer-performs-console-authorization"
        lines.append("This is a service-linked-role / service-role authorization issue.")
        lines.append("")
        lines.append("[Role explanation]")
        if roles:
            for role in roles:
                entry = role_guidance(role)
                if entry:
                    lines.append("- %s: owning service = %s (verified=%s)" %
                                 (entry["display"], entry["owning_service"], entry["verified"]))
                    lines.append("  typical trigger: %s" % entry["trigger_scenario"])
                    if entry["official_doc"]:
                        lines.append("  official management document: %s" % entry["official_doc"])
                    lines.append("  %s" % entry["note"])
                else:
                    lines.append("- %s: %s" % (role, UNKNOWN_ROLE_FALLBACK))
        else:
            lines.append("- No explicit role name appeared in the text you gave; the blocking "
                         "prompt itself names the required service role -- read it from the page "
                         "and paste it here for an owner lookup.")
        lines.append("")
        lines.append("[What this skill cannot see]")
        lines.append("- %s" % LIMITATION_ROLE_EXISTENCE)
        lines.append("")
        lines.append("[Guidance -- you perform every step in the console; this skill acts for nothing]")
        lines.append("- %s" % PRIMARY_GUIDANCE)
        lines.append("- %s" % SECONDARY_GUIDANCE)
        if args.identity == "ram-user":
            lines.append("- Sub-account note: if the console says YOUR operator lacks permission to "
                         "complete this authorization, that is a RAM sub-account policy issue, not a "
                         "missing service role -- stop here and route to sub-account policy guidance.")
        if any(k in text.lower() for k in ("delete", "remove")) or "removal" in args.product.lower():
            lines.append("")
            lines.append("[Risk notice before removing a role -- read first]")
            lines.append("- %s" % DELETE_RISK_NOTICE)
            lines.append("- If you cannot even enter the RAM console (for example due to unfinished "
                         "account verification), self-service removal is blocked; use the official "
                         "manual support channel instead of asking anyone to act on your behalf.")
        lines.append("")
        lines.append("[Verify it is solved]")
        lines.append("- %s" % VERIFICATION_STEPS)
        if request_ids:
            lines.append("- Keep RequestId %s in your notes: if the error persists after authorization, "
                         "include it when escalating." % request_ids[0])

    if warnings:
        lines.append("")
        lines.append("[Warnings]")
        for w in warnings:
            lines.append("- %s" % w)

    lines.append("")
    lines.append("STATUS: %s" % status)
    lines.append("NEXT_ACTION: %s" % next_action)
    return "\n".join(lines), status


def main(argv=None):
    args = parse_args(argv)
    try:
        report, status = build_report(args)
    except Exception as exc:  # never crash silently; contract requires a status
        print("[WARN] unexpected triage failure: %s" % exc, file=sys.stderr)
        print("STATUS: %s" % STATUS_FAIL)
        print("NEXT_ACTION: report-issue-with-full-error-text")
        return 2
    print(report)
    return 0 if status != STATUS_FAIL else 2


if __name__ == "__main__":
    sys.exit(main())
