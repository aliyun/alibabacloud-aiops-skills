#!/usr/bin/env python3
"""
diagnose_windows_activation_components.py -- single entry point for the
Windows activation & component install diagnosis skill
======================================================================
SECURITY / PERMISSION POSTURE -- this skill is READ-ONLY:
  * The only OpenAPI calls it can make are the non-mutating queries in
    _constants.ACTION_WHITELIST: ecs DescribeInstances,
    ecs DescribeInstanceStatus and sts GetCallerIdentity.
    _cli.ensure_whitelisted() refuses everything else in code, before the
    CLI is reached. There is no dispatch channel, no write channel and no
    confirmation gate, because nothing here can change a cloud resource.
  * There is NO in-guest execution path. Guest-only evidence (activation
    state, license state, time zone, feature state, protection state, file
    locks) is collected by the customer running the DISPLAY-ONLY checks
    this script prints, and pasting the raw output back for analysis with
    --checks-pasted.
  * Remediation is emitted as guided MANUAL steps for a human operator,
    with a snapshot-first backup step and an explicit risk note. The
    activation writes seen in reviewed tickets (slmgr /skms + /ato),
    time-zone changes, role removal, reboots, registry or protection
    changes, refunds and every other cloud-side mutation are NEVER
    executed and NEVER handed over as a CLI command -- only as console
    routes and in-guest steps for a human.
  * Authentication comes from the aliyun CLI default credential chain;
    this script never accepts, reads, prints or stores credential values,
    and CLI errors plus pasted guest output pass through
    _cli.mask_secret_text.
  * Inputs are strictly validated (regex / type / range) before use; free
    text is never interpolated into an API parameter.

Usage:
  # 1. Cloud-context diagnosis (instance facts + symptom routing +
  #    customer-run check list + guided manual steps):
  python3 diagnose_windows_activation_components.py \
      --region-id cn-hangzhou (--instance-id i-xxx | --public-ip x.x.x.x) \
      --symptom "<customer symptom wording in English>" \
      [--uid <account-uid>]

  # 2. Analyse customer-pasted guest output (offline, makes no API call):
  python3 diagnose_windows_activation_components.py \
      --checks-pasted <path-to-pasted-output.txt> [--branch <branch-id>]

Output contract:
  Structured plain-text report ending with exactly one
  `STATUS: OK|DEGRADED|FAIL` line and one `NEXT_ACTION: ...` line.
Exit codes: 0 = report produced (OK/DEGRADED), 2 = credential /
authorization failure, 1 = other failure (bad input, instance not found).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
from typing import Optional, Tuple

from _cli import CliError, call, check_cli_available, mask_secret_text, \
    session_id
from _constants import (
    ACTIVATION_CORE_PHRASES,
    ACT_SUBROUTES,
    BRANCH_CHECKS,
    BRANCH_REFS,
    BRANCH_STATEMENTS,
    CHECKLIST_REFS,
    COMMERCIAL_PHRASES,
    CUSTOMER_RUN_NOTE,
    GUIDED_STEPS,
    HANDOFF,
    HARD_HANDOFFS,
    INSTALL_CORE_PHRASES,
    INSTALL_SUBROUTES,
    IN_SCOPE_BRANCHES,
    INTRUSION_MARKERS,
    MAX_PASTE_BYTES,
    MAX_PASTE_ECHO_LINES,
    MAX_SYMPTOM_LEN,
    PASTE_HEX_CODE_RE,
    PASTE_MARKERS,
    PROHIBITED_CLOUD_ACTIONS,
    RDS_LICENSE_PHRASES,
    SKILL_NAME,
    SOFT_HANDOFFS,
)

INSTANCE_ID_RE = re.compile(r"^i-[A-Za-z0-9-]{4,30}$")
REGION_RE = re.compile(r"^[a-z][a-z0-9-]{1,24}$")
UID_RE = re.compile(r"^[0-9]{6,20}$")

_RULE_LINE = "=" * 72
_SEP_LINE = "-" * 72


# ---------------------------------------------------------------------------
# Pure classification logic (boundary-asserted inline below)
# ---------------------------------------------------------------------------

def _hits(low_text: str, phrases) -> list:
    return [p for p in phrases if p in low_text]


def classify_symptom(symptom: str) -> Tuple[str, list]:
    """Route free-text symptom wording to a branch id + all candidates.

    Returns (branch_id, candidates). Deterministic priority (documented
    in _constants): rds-license > activation family > install family >
    hard handoffs > soft handoffs > unknown. The branch routes
    evidence-gathering only; it is NOT a root-cause verdict.
    """
    low = (symptom or "").lower()
    candidates: list = []

    rds = _hits(low, RDS_LICENSE_PHRASES)
    if rds:
        return "rds-license", rds

    act = _hits(low, ACTIVATION_CORE_PHRASES)
    if act:
        for branch, phrases in ACT_SUBROUTES:
            got = _hits(low, phrases)
            if got:
                return branch, act + got
        return "activation", act

    inst = _hits(low, INSTALL_CORE_PHRASES)
    if inst:
        for branch, phrases in INSTALL_SUBROUTES:
            got = _hits(low, phrases)
            if got:
                return branch, inst + got
        # No install sub-cause wording yet: prefer an explicit out-of-tier
        # signal (e.g. "gpu driver won't install") over the generic branch.
        for branch, phrases in HARD_HANDOFFS:
            got = _hits(low, phrases)
            if got:
                return branch, inst + got
        return "install-general", inst

    for branch, phrases in HARD_HANDOFFS:
        got = _hits(low, phrases)
        if got:
            return branch, got
    for branch, phrases in SOFT_HANDOFFS:
        got = _hits(low, phrases)
        if got:
            return branch, got
    return "unknown", candidates


def commercial_intent(symptom: str) -> bool:
    """True when the wording carries refund/unsubscribe intent."""
    low = (symptom or "").lower()
    return bool(_hits(low, COMMERCIAL_PHRASES))


def intrusion_signal(symptom: str) -> bool:
    """True when install-block wording shows host-intrusion markers."""
    low = (symptom or "").lower()
    return bool(_hits(low, INTRUSION_MARKERS))


def parse_paste_findings(text: str) -> Tuple[list, list]:
    """Extract marker lines + 0x codes from pasted customer output.

    Echo-only discipline: customer lines are returned verbatim (the
    skill keeps no interpretation table); codes are listed unexplained.
    Returns (readings, hex_codes).
    """
    readings: list = []
    codes: list = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        if any(marker in low for marker in PASTE_MARKERS):
            if len(readings) < MAX_PASTE_ECHO_LINES:
                readings.append(stripped)
        for code in re.findall(PASTE_HEX_CODE_RE, stripped):
            code = code.lower()
            if code not in codes:
                codes.append(code)
    return readings, codes


# Inline boundary assertions for the pure functions (normal / boundary /
# invalid inputs), executed on import.
assert classify_symptom("the error says there is no remote desktop "
                        "authorization server can provide a license")[0] \
    == "rds-license"
assert classify_symptom("server activation failed, the time and time zone "
                        "look wrong")[0] == "act-time"
assert classify_symptom("kms activation error on my windows server")[0] \
    == "act-kms"
assert classify_symptom("windows asks for activation after I upgraded to "
                        "2012")[0] == "act-upgrade"
assert classify_symptom("product key is not accepted, says not genuine")[0] \
    == "activation"
assert classify_symptom("cannot install .net framework 3.5")[0] \
    == "install-feature"
assert classify_symptom("defender blocked my installer and deleted the "
                        "file")[0] == "install-blocked"
assert classify_symptom("downloaded setup says it is blocked, needs "
                        "unblock")[0] == "install-locked"
assert classify_symptom("wanted to install a game, this ecs is like a "
                        "home pc and it won't run, want a refund")[0] \
    == "install-mismatch"
assert classify_symptom("gpu driver will not install")[0] == "handoff-gpu"
assert classify_symptom("my yum install fails on centos")[0] \
    == "handoff-linux"
assert classify_symptom("the extended disk partition does not show full "
                        "size")[0] == "handoff-disk-expand"
assert classify_symptom("please icp filing materials for my server")[0] \
    == "handoff-icp"
assert classify_symptom("")[0] == "unknown"
assert classify_symptom(None)[0] == "unknown"
assert classify_symptom("hello")[0] == "unknown"
_rd, _cd = parse_paste_findings(
    "License Status: Notification\nName: Windows(R), OperatingSystem "
    "edition\nError: 0xA1B2C3D4 occurred\nirrelevant noise line")
assert any("License Status" in r for r in _rd)
assert "0xa1b2c3d4" in _cd
assert not any("irrelevant" in r for r in _rd)
assert parse_paste_findings("") == ([], [])
assert parse_paste_findings(None) == ([], [])
assert intrusion_signal("cannot install antivirus, msconfig won't open")
assert not intrusion_signal("cannot install .net framework 3.5")
assert commercial_intent("I want a refund")
assert not commercial_intent("activation failed")
del _rd, _cd


# ---------------------------------------------------------------------------
# Cloud fact collection (whitelisted non-mutating queries only)
# ---------------------------------------------------------------------------

def fetch_instance_facts(region: str, instance_id: Optional[str],
                         public_ip: Optional[str]) -> Tuple[dict, list]:
    """Locate the instance via DescribeInstances; return (facts, notes).

    Search order for an IP target: PublicIpAddresses, then EipAddresses.
    Raises CliError on API failure; returns ({}, notes) when no match.
    """
    notes: list = []
    bodies = []
    if instance_id:
        bodies = [{"InstanceIds": json.dumps([instance_id])}]
    else:
        bodies = [{"PublicIpAddresses": public_ip},
                  {"EipAddresses": public_ip}]
    for params in bodies:
        params = dict(params)
        params["RegionId"] = region
        params["PageSize"] = "50"
        body = call("ecs", "DescribeInstances", params, region=region)
        instances = (body.get("Instances") or {}).get("Instance") or []
        if instances:
            inst = instances[0]
            public_ips = ((inst.get("PublicIpAddress") or {})
                          .get("IpAddress") or [])
            eip = (inst.get("EipAddress") or {}).get("IpAddress", "")
            facts = {
                "InstanceId": inst.get("InstanceId", ""),
                "Name": inst.get("InstanceName", ""),
                "Status": inst.get("Status", ""),
                "OSType": inst.get("OSType", ""),
                "OSName": inst.get("OSName", ""),
                "ImageId": inst.get("ImageId", ""),
                "InstanceType": inst.get("InstanceType", ""),
                "ZoneId": inst.get("ZoneId", ""),
                "NetworkType": inst.get("InstanceNetworkType", ""),
                "PublicIp": ",".join(public_ips) or (eip or ""),
                "ChargeType": inst.get("InstanceChargeType", ""),
                "CreationTime": inst.get("CreationTime", ""),
            }
            if len(instances) > 1:
                notes.append("more than one instance matched the filter; "
                             "the first was used -- confirm the target")
            return facts, notes
    return {}, notes


def fetch_running_state(region: str, instance_id: str) -> str:
    """Return the authoritative status from DescribeInstanceStatus."""
    body = call("ecs", "DescribeInstanceStatus",
                {"RegionId": region, "InstanceId.1": instance_id},
                region=region)
    items = (body.get("InstanceStatuses") or {}).get("InstanceStatus") or []
    for item in items:
        if item.get("InstanceId") == instance_id:
            return str(item.get("Status", ""))
    return ""


# ---------------------------------------------------------------------------
# Shared auth-failure handling (NoPermission / ImplicitDeny wording only)
# ---------------------------------------------------------------------------
_AUTH_ERROR_MARKERS = (
    "nopermission", "implicitdeny", "accessdenied", "deny",
    "invalidaccesskeyid", "securitytokenexpired", "credential",
)


def is_auth_error(err: CliError) -> bool:
    """True when a CliError is an identity / authorization problem."""
    low = ("%s %s" % (err.code or "", str(err))).lower()
    return any(marker in low for marker in _AUTH_ERROR_MARKERS)


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def _w(text: str = "") -> None:
    print(text)


def _print_checks(branches_present: list) -> None:
    seen = set()
    idx = 0
    for branch in branches_present:
        for item in BRANCH_CHECKS.get(branch, ()):
            key = item["cmd"]
            if key in seen:
                continue
            seen.add(key)
            idx += 1
            _w("  [%d] %s" % (idx, key))
            _w("      shows: %s" % item["shows"])
    if idx == 0:
        _w("  (no guest checks apply to this route)")


def _print_steps(branch: str) -> None:
    guide = GUIDED_STEPS.get(branch)
    if not guide:
        _w("  (guided steps live in the reference doc for this branch)")
        return
    for step in guide["steps"]:
        _w("  " + step)
    if guide.get("risk"):
        _w("  RISK NOTE: " + guide["risk"])


def render_header(args_ns, uid: str, uid_source: str) -> None:
    _w(_RULE_LINE)
    _w(" Windows activation & component-install diagnosis report")
    _w(" skill: %s" % SKILL_NAME)
    _w(_RULE_LINE)
    _w("Run context:")
    _w("  Session-Id: %s  (32-hex, sent as User-Agent on every API call)"
       % session_id())
    _w("  Account-UID: %s  (source: %s)" % (uid or "UNKNOWN", uid_source))
    if args_ns.region_id:
        _w("  Region: %s  (source: %s)"
           % (args_ns.region_id, "user-provided"))
    target = args_ns.instance_id or args_ns.public_ip or "-"
    _w("  Target: %s  (source: user-provided)" % target)
    if args_ns.symptom:
        _w("  Symptom wording: \"%s\""
           % mask_secret_text(args_ns.symptom[:MAX_SYMPTOM_LEN]))
    _w("  Permission model: READ-ONLY. This run can only issue the")
    _w("    non-mutating queries ecs DescribeInstances,")
    _w("    ecs DescribeInstanceStatus and sts GetCallerIdentity; every")
    _w("    other action is refused in code. Nothing is dispatched into")
    _w("    the instance and no cloud resource is changed. Remediation is")
    _w("    returned as guided MANUAL steps plus console entry points.")
    _w()


def render_prohibitions() -> None:
    _w(_SEP_LINE)
    _w("SECTION: absolute prohibitions (this skill is read-only)")
    _w("  Never generated, never called and never handed to the customer")
    _w("  as a runnable cloud command:")
    for item in PROHIBITED_CLOUD_ACTIONS:
        _w("    - " + item)
    _w("  In-guest fixes (activation writes such as slmgr /skms or /ato,")
    _w("  time-zone changes, role removal, feature enables, protection or")
    _w("  registry changes, reboots) are relayed ONLY as manual steps for")
    _w("  a human operator, with the risk note and the snapshot-first step.")
    _w()


def render_facts(facts: dict, notes: list, running: str,
                 warn_lines: list) -> None:
    _w(_SEP_LINE)
    _w("SECTION 1: instance facts (confidence: high -- returned by the")
    _w("queries below; missing fields are shown as N/A, never guessed)")
    for key in ("InstanceId", "Name", "Status", "OSType", "OSName",
                "ImageId", "InstanceType", "ZoneId", "NetworkType",
                "PublicIp", "ChargeType", "CreationTime"):
        _w("  %s: %s" % (key, facts.get(key) or "N/A"))
    _w("  Source actions: ecs DescribeInstances"
       + (", ecs DescribeInstanceStatus" if running else ""))
    if running:
        _w("  Authoritative status: %s" % running)
    for note in notes:
        _w("  NOTE: " + note)
    for warn in warn_lines:
        _w("  " + warn)
    _w()


def render_routing(branch: str, candidates: list, symptom: str,
                   degraded: bool) -> None:
    _w(_SEP_LINE)
    _w("SECTION 2: symptom routing")
    _w("  Branch: %s" % branch)
    if candidates:
        _w("  Matched wording (verbatim): %s" % ", ".join(
            "\"%s\"" % c for c in candidates[:12]))
    _w("  In scope for this skill: %s"
       % ("yes" if branch in IN_SCOPE_BRANCHES else
          "no -- handoff/clarify"))
    statement = BRANCH_STATEMENTS.get(branch, "")
    if statement:
        _w("  STATEMENT (relay verbatim): " + statement)
    ref = BRANCH_REFS.get(branch, CHECKLIST_REFS["handoff"])
    _w("  Load on demand: " + ref)
    if branch == "activation" and degraded:
        _w("  NOTE: cloud queries cannot observe activation state itself;")
        _w("    the license status only exists inside the guest. The")
        _w("    wording the customer pastes back IS the deciding evidence,")
        _w("    so this route stays provisional until those outputs arrive.")
    if intrusion_signal(symptom) and branch.startswith("install"):
        _w("  NOTE: intrusion markers detected in the wording -- host")
        _w("    cleanup is out of scope (security handoff below).")
    _w()


def render_handoff(branch: str, symptom: str) -> None:
    handed = False

    def _open_section() -> None:
        nonlocal handed
        if not handed:
            _w(_SEP_LINE)
            _w("SECTION 3: handoff (out of this skill's scope -- identify")
            _w("and refer only; this skill does not diagnose the other tier)")
        handed = True

    if branch.startswith("handoff"):
        route = HANDOFF.get(branch, {})
        _open_section()
        _w("  Target: %s" % route.get("target", "(human channel)"))
        _w("  Why: %s" % route.get("note", ""))
    if intrusion_signal(symptom) and branch.startswith("install"):
        route = HANDOFF["security"]
        _open_section()
        _w("  Security axis detected: %s -- %s"
           % (route["target"], route["note"]))
    if branch == "install-mismatch" or commercial_intent(symptom):
        route = HANDOFF["billing"]
        _open_section()
        _w("  Commercial action requested: %s -- %s"
           % (route["target"], route["note"]))
        _w("  ABSOLUTE: this skill never executes refunds or")
        _w("  unsubscriptions -- self-service / human billing only.")
    if branch == "install-general":
        route = HANDOFF["extension"]
        _open_section()
        _w("  Neighbour check: %s -- %s" % (route["target"], route["note"]))
    if handed:
        _w()


def render_guidance(branch: str) -> None:
    _w(_SEP_LINE)
    _w("SECTION: guided MANUAL remediation (a human executes; the skill")
    _w("never does -- snapshot-first wherever the fix can reboot or touch")
    _w("activation/licensing)")
    if branch in GUIDED_STEPS:
        _print_steps(branch)
    elif branch.startswith("handoff") or branch == "unknown":
        _w("  No remediation in this tier -- complete the handoff above,")
        _w("  or collect the exact error wording first.")
    else:
        _print_steps("activation" if branch in IN_SCOPE_BRANCHES
                     else "install-general")
    _w()


def render_limitations(branch: str, partial: bool) -> None:
    _w(_SEP_LINE)
    _w("SECTION: limitations (recorded honestly; do not paper over)")
    _w("  * Activation / licensing / defender / feature state lives")
    _w("    inside the guest: cloud queries cannot see it, and this skill")
    _w("    has no in-guest execution channel. Verdicts are provisional")
    _w("    until the customer pastes the check outputs back.")
    _w("  * This tier ships no error-code interpretation table: any")
    _w("    0x-code is echoed verbatim, never decoded from memory.")
    _w("  * Fix-bearing writes are NEVER executed and NEVER emitted as a")
    _w("    cloud command -- license / product-key changes (slmgr /skms,")
    _w("    /ato, /ipk), time-zone changes, role removal, registry edits,")
    _w("    deletes, snapshots and instance reboots are manual steps for")
    _w("    a human, with the risk note relayed.")
    if branch == "unknown":
        _w("  * Symptom wording unmatched: ask for the exact error")
        _w("    sentence / screenshot description, then rerun.")
    if partial:
        _w("  * One or more queries failed or timed out; facts above are")
        _w("    partial ([WARN] lines).")
    _w()


def render_paste_report(path: str, branch_hint: str) -> int:
    """Offline analysis of customer-pasted check outputs."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(MAX_PASTE_BYTES)
    except OSError as err:
        _w("STATUS: FAIL")
        _w("NEXT_ACTION: cannot read the pasted-output file (%s); ask "
           "the customer to save the check outputs to a file and retry."
           % err.__class__.__name__)
        print("[WARN] paste file unreadable: %s" % err, file=sys.stderr)
        return 1
    readings, codes = parse_paste_findings(mask_secret_text(text))
    _w(_RULE_LINE)
    _w(" Guest evidence analysis (pasted-back output)")
    _w(_RULE_LINE)
    _w("  File: %s" % path)
    _w("  Branch hint: %s" % (branch_hint or "not given"))
    _w("  Session-Id: %s (read-only skill; no API call in this mode)"
       % session_id())
    _w(_SEP_LINE)
    _w("READINGS (customer lines echoed verbatim; confidence: medium --")
    _w("transcribed by the customer, machine values not independently")
    _w("verified):")
    if readings:
        for line in readings:
            _w("  | " + line)
    else:
        _w("  (no recognizable marker lines found -- ask the customer to")
        _w("   paste the FULL raw output of each check command)")
    _w(_SEP_LINE)
    _w("ERROR CODES OBSERVED (echoed without interpretation):")
    _w("  " + (", ".join(codes) if codes else "none found")
       + ("  <- map codes ONLY via the official docs referenced in the"
          " branch doc; no local code table exists for this tier"
          if codes else ""))
    _w(_SEP_LINE)
    if branch_hint in GUIDED_STEPS:
        _w("NEXT READING STEPS: interpret the lines above against")
        _w("  " + BRANCH_REFS.get(branch_hint, CHECKLIST_REFS["handoff"]))
        _w("  and its decision-tree table, then output the branch")
        _w("  conclusion + guided manual steps to the customer.")
    _w("STATUS: OK")
    _w("NEXT_ACTION: load the branch reference above, then compose the")
    _w("final answer: facts + readings table + root-cause candidates +")
    _w("guided manual steps (snapshot-first where flagged) + handoff.")
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diagnose_windows_activation_components.py",
        description=("Read-only diagnosis of Windows activation, licensing "
                     "and component-install symptoms on Alibaba Cloud ECS: "
                     "non-mutating cloud queries run automatically, "
                     "guest-only evidence is collected from customer-run "
                     "display-only checks, and remediation is emitted as "
                     "guided manual steps."))
    parser.add_argument("--region-id", dest="region_id", default="",
                        help="ECS region id of the instance, e.g. "
                             "cn-hangzhou (required unless --checks-pasted)")
    parser.add_argument("--instance-id", dest="instance_id", default="",
                        help="ECS instance id (i-...); one of "
                             "--instance-id / --public-ip is required")
    parser.add_argument("--public-ip", dest="public_ip", default="",
                        help="public IP or EIP of the instance (alternative"
                             " to --instance-id)")
    parser.add_argument("--symptom", dest="symptom", default="",
                        help="customer symptom wording (English; translate "
                             "CJK input first); used for branch routing")
    parser.add_argument("--uid", dest="uid", default="",
                        help="account uid label; auto-derived via "
                             "GetCallerIdentity when omitted")
    parser.add_argument("--checks-pasted", dest="checks_pasted", default="",
                        help="path to a file holding the customer-pasted "
                             "guest check output to analyze (offline mode; "
                             "makes no API call)")
    parser.add_argument("--branch", dest="branch_hint", default="",
                        help="branch id from an earlier run, used with "
                             "--checks-pasted")
    return parser


def validate_inputs(args_ns: argparse.Namespace) -> list:
    """Return a list of human-readable parameter problems."""
    problems = []
    if args_ns.instance_id and not INSTANCE_ID_RE.match(args_ns.instance_id):
        problems.append("--instance-id must match i-<alphanumeric id>")
    if args_ns.public_ip:
        try:
            addr = ipaddress.ip_address(args_ns.public_ip)
            if not addr.version == 4 or not addr.is_global:
                problems.append(
                    "--public-ip must be a public IPv4 address (private "
                    "addresses cannot locate an instance here; ask for the "
                    "instance id instead)")
        except ValueError:
            problems.append("--public-ip is not a valid IPv4 address")
    if args_ns.region_id and not REGION_RE.match(args_ns.region_id):
        problems.append("--region-id must be a region id like cn-hangzhou")
    if args_ns.uid and not UID_RE.match(args_ns.uid):
        problems.append("--uid must be a 6-20 digit account uid")
    if len(args_ns.symptom) > MAX_SYMPTOM_LEN:
        problems.append("--symptom exceeds %d characters"
                        % MAX_SYMPTOM_LEN)
    if args_ns.instance_id and args_ns.public_ip:
        problems.append("give either --instance-id or --public-ip, not both")
    return problems


def main(argv=None) -> int:
    args_ns = build_parser().parse_args(argv)

    # ---- offline paste-analysis mode (no cloud calls at all) ----
    if args_ns.checks_pasted:
        return render_paste_report(args_ns.checks_pasted,
                                   args_ns.branch_hint)

    problems = validate_inputs(args_ns)
    if not args_ns.instance_id and not args_ns.public_ip:
        problems.append("a target is required: --instance-id or --public-ip")
    if not args_ns.region_id:
        problems.append("--region-id is required (the search is region-"
                        "scoped; do not guess it)")
    if problems:
        for problem in problems:
            print("[WARN] invalid input: %s" % problem, file=sys.stderr)
        _w("STATUS: FAIL")
        _w("NEXT_ACTION: ask the customer for the missing/invalid values "
           "-- region id, instance id or public IP, and the exact symptom "
           "wording. Do NOT fabricate identifiers and do NOT retry with "
           "guessed values.")
        return 1

    symptom = args_ns.symptom.strip()[:MAX_SYMPTOM_LEN]
    region = args_ns.region_id
    check_cli_available()
    warn_lines: list = []

    # ---- account context (whitelisted sts query) ----
    uid, uid_source = args_ns.uid, "user-provided"
    auth_failed: Optional[str] = None
    if not uid:
        try:
            body = call("sts", "GetCallerIdentity", {}, region=region)
            uid = str(body.get("AccountId", "") or "")
            uid_source = "auto-derived via sts:GetCallerIdentity"
        except CliError as err:
            auth_failed = "%s: %s" % (err.code or "Unknown", str(err)[:200])
            print("[WARN] sts GetCallerIdentity failed: %s"
                  % str(err)[:200], file=sys.stderr)

    if auth_failed:
        _w(_RULE_LINE)
        _w(" Windows activation & component-install diagnosis report")
        _w(_RULE_LINE)
        _w("ERROR: %s" % auth_failed)
        _w("STATUS: FAIL")
        _w("NEXT_ACTION: credential or authorization problem "
           "(NoPermission / ImplicitDeny style). Ask the user to run "
           "`aliyun configure` with the default credential chain and to "
           "grant the actions listed in references/ram-policies.md. The "
           "account uid label failed to auto-derive: state that plainly "
           "in the answer. Do not retry through another endpoint, another "
           "profile or a hand-built request, and never ask for credential "
           "values.")
        return 2

    # ---- instance facts (whitelisted ecs queries) ----
    facts: dict = {}
    notes: list = []
    degraded = False
    try:
        facts, notes = fetch_instance_facts(
            region, args_ns.instance_id or None,
            args_ns.public_ip or None)
    except CliError as err:
        warn_lines.append("[WARN] instance lookup failed -> %s"
                          % (err.code or "error"))
        print("[WARN] DescribeInstances failed: %s" % str(err)[:200],
              file=sys.stderr)
        degraded = True
        if is_auth_error(err):
            _w(_RULE_LINE)
            _w(" Windows activation & component-install diagnosis report")
            _w(_RULE_LINE)
            _w("ERROR: %s" % str(err)[:300])
            _w("STATUS: FAIL")
            _w("NEXT_ACTION: the credential lacks the query permission "
               "shown above (NoPermission / ImplicitDeny). Output the "
               "missing action plus the minimum policy snippet from "
               "references/ram-policies.md and stop; do not retry with "
               "other endpoints or hand-built calls.")
            return 2

    if not facts and not degraded:
        render_header(args_ns, uid, uid_source)
        _w(_SEP_LINE)
        _w("SECTION 1: instance facts")
        _w("  (no instance matched in region %s -- queries returned empty;"
           " recorded honestly, nothing invented)" % region)
        _w()
        _w("STATUS: FAIL")
        _w("NEXT_ACTION: ask the customer to confirm the region and the "
           "instance id / public IP (the id must belong to THIS account); "
           "if the instance was released, route to billing/human support "
           "instead of diagnosing.")
        return 1

    running = ""
    if facts.get("InstanceId"):
        try:
            running = fetch_running_state(region, facts["InstanceId"])
        except CliError as err:
            warn_lines.append("[WARN] status query failed -> %s"
                              % (err.code or "error"))
            print("[WARN] DescribeInstanceStatus failed: %s"
                  % str(err)[:200], file=sys.stderr)
            degraded = True
            if is_auth_error(err):
                warn_lines.append(
                    "[WARN] status query not authorized (NoPermission / "
                    "ImplicitDeny) -> grant ecs:DescribeInstanceStatus, "
                    "see references/ram-policies.md")

    # ---- routing & guidance ----
    branch, candidates = classify_symptom(symptom)
    if facts.get("OSType") and facts["OSType"].lower() != "windows":
        branch = "handoff-linux"
        candidates = list(candidates) + ["instance OSType=%s (not "
                                         "Windows)" % facts["OSType"]]

    render_header(args_ns, uid, uid_source)
    render_prohibitions()
    render_facts(facts, notes, running, warn_lines)

    if running and running.lower() != "running":
        _w(_SEP_LINE)
        _w("  IMPORTANT: instance state is %s -- the customer-run guest"
           % running)
        _w("  checks cannot be executed until it boots; if it cannot")
        _w("  start at all this is the instance-state tier: "
           + HANDOFF["handoff-instance-state"]["target"])
        _w("  This skill never starts, stops or reboots an instance.")
        _w()

    render_routing(branch, candidates, symptom, degraded)
    render_handoff(branch, symptom)
    if branch in IN_SCOPE_BRANCHES:
        _w(_SEP_LINE)
        _w("SECTION: guest checks -- customer-run list (DISPLAY ONLY)")
        _w("  " + CUSTOMER_RUN_NOTE)
        _print_checks([branch])
        _w("  Reference tree to interpret results: "
           + BRANCH_REFS.get(branch, CHECKLIST_REFS["handoff"]))
        _w()
        render_guidance(branch)

    render_limitations(branch, degraded)

    if degraded or branch == "unknown":
        _w("STATUS: DEGRADED")
    else:
        _w("STATUS: OK")
    if branch in IN_SCOPE_BRANCHES:
        _w("NEXT_ACTION: give the customer the DISPLAY-ONLY check list "
           "above, wait for the pasted outputs, rerun with "
           "--checks-pasted, then relay the branch statement + guided "
           "manual steps + snapshot-first note verbatim from this report.")
    elif branch.startswith("handoff"):
        _w("NEXT_ACTION: state the scope boundary politely, name the "
           "target skill/console channel from SECTION 3, and stop this "
           "tier's work there.")
    else:
        _w("NEXT_ACTION: ask the customer for the exact error sentence or "
           "screenshot description (translated to English wording for "
           "routing), then rerun this script.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
