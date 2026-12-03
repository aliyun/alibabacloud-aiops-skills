#!/usr/bin/env python3
"""Single entry point of the alibabacloud-ecs-iac-orchestration-guide skill.

Read-only. The three ECS actions reachable from here are enumerated in
``_constants.READ_ONLY_ACTIONS``; ``_cli.call_ecs`` rejects anything else, so a
weaker agent cannot turn this skill into a change tool by asking it to call
another action.

Observability
    Every CLI call made from here carries the skill-level User-Agent template
    ``AlibabaCloud-Agent-Skills/{skill}/{session-id}`` (``_constants.USER_AGENT_TEMPLATE``),
    with the session id generated once per process, so all evidence in a run traces back to
    one skill invocation.

Sub-commands
    preflight        effective identity of the default credential chain
    analyze-authz    parse a pasted CLI/OpenAPI denial, locate the failing layer
    verify-network   reconcile a Terraform parameter against cloud facts (IP/CIDR)
    az-impact        which of the account's ECS instances sit in a target zone
    run-state        read-only power-state read-back of instances
    capacity         zone / instance-type stock read-back
    handoff          recognise a neighbouring-tier symptom, build the hand-off note
"""

import argparse
import ipaddress
import json
import re
import sys

import _cli
import _constants as C
import sts_token
from _cli import CliError

# --------------------------------------------------------------------------- #
# Evidence extraction patterns
# --------------------------------------------------------------------------- #
_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
_CIDR_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}/\d{1,2})\b")
_REQUEST_ID_RE = re.compile(r"(?:RequestId|request-id|requestid)[\"'\s:=]+([0-9A-Za-z-]{8,})")
_ACTION_RE = re.compile(r"\b((?:ecs|vpc|ram|ros|bssopenapi|workbench|slb|ess|cms):[A-Za-z][A-Za-z0-9]+)\b")
_NO_PERMISSION_TYPE_RE = re.compile(r"NoPermissionType[\"'\s:=]+([A-Za-z]+)", re.IGNORECASE)
_POLICY_TYPE_RE = re.compile(r"PolicyType[\"'\s:=]+([A-Za-z]+)", re.IGNORECASE)
_RESOURCE_GROUP_RE = re.compile(r"\b(rg-[a-z0-9]{4,})\b", re.IGNORECASE)
_REGION_RE = re.compile(r"\b((?:cn|ap|us|eu|me|na|rus)-[a-z]+(?:-\d+)?)\b", re.IGNORECASE)
_ARN_SHAPE_RE = re.compile(r"^acs:[a-z0-9-]+:[a-z0-9*-]*:[0-9*]*:.+$")

MAX_LISTED_ITEMS = 40

# Product rows already confirmed line by line in ticket 0006SRUFME. Anything not
# listed here is deliberately reported as NEEDS_CONFIRMATION instead of guessed.
AZ_PRODUCT_ROWS = (
    ("ECS instance", "zonal", "This skill reads it with DescribeInstances."),
    ("vSwitch", "zonal", "Customer console self-check, per-region vSwitch list."),
    ("VPC", "region-level", "Not tied to a single zone."),
    ("Security group", "region-level", "Not tied to a single zone."),
    ("EIP", "region-level", "Not tied to a single zone."),
    ("NAT gateway", "zonal", "Bound to a vSwitch; customer self-check required."),
    ("ROS template", "depends on template", "A template that contains resources in the "
     "stopped zone is unusable (operator statement in ticket 0006SRUFME)."),
    ("Cloud-native API Gateway", "zonal", "Instance placement is a customer self-check; the "
     "operator statement is that it does not support changing VPC or vSwitch."),
    ("RocketMQ 5.x", "zonal", "Instance placement is a customer self-check; the operator "
     "statement is that it does not support changing VPC or vSwitch."),
    ("Object Storage Service", "region-level", "Confirmed not affected in ticket 0006SRUFME."),
    ("Tablestore", "region-level", "Confirmed not affected in ticket 0006SRUFME."),
    ("Simple Log Service", "not established", "Confirm against the official zone-closure notice."),
)

AZ_STATE_AFFECTED = "AFFECTED"
AZ_STATE_NOT_AFFECTED = "NOT_AFFECTED"
AZ_STATE_REGION_LEVEL = "REGION_LEVEL_NOT_APPLICABLE"
AZ_STATE_NEEDS_CONFIRMATION = "NEEDS_CUSTOMER_CONFIRMATION"


# --------------------------------------------------------------------------- #
# Report assembly
# --------------------------------------------------------------------------- #
class Report(object):
    _RANK = {C.STATUS_OK: 0, C.STATUS_DEGRADED: 1, C.STATUS_FAIL: 2}

    def __init__(self, title):
        self.title = title
        self.sections = []
        self.status = C.STATUS_OK
        self.next_actions = []
        self.limitations = []

    def section(self, name, lines=None):
        body = [] if lines is None else lines
        self.sections.append((name, [str(item) for item in body if item is not None]))
        return self.sections[-1]

    def add(self, name, line):
        for position, section in enumerate(self.sections):
            if section[0] == name:
                section[1].append(str(line))
                return
        self.section(name, [line])

    def degrade(self, reason=None):
        self._raise(C.STATUS_DEGRADED, reason)

    def fail(self, reason=None):
        self._raise(C.STATUS_FAIL, reason)

    def _raise(self, status, reason):
        if self._RANK[status] >= self._RANK[self.status]:
            self.status = status
        if reason:
            self.limitations.append(str(reason))

    def limitation(self, text):
        self.limitations.append(str(text))

    def next(self, text):
        self.next_actions.append(str(text))

    def render(self):
        out = ["=== %s ===" % self.title,
               "Session-Id: %s" % _cli.session_id(),
               "User-Agent: %s" % _cli.user_agent()]
        for name, lines in self.sections:
            out.append("")
            out.append("[%s]" % name)
            if not lines:
                out.append("  (nothing to report)")
            for line in lines:
                out.append("  - %s" % line)
        if self.limitations:
            out.append("")
            out.append("[Limitations]")
            for line in self.limitations:
                out.append("  - %s" % line)
        out.append("")
        out.append("STATUS: %s" % self.status)
        out.append("NEXT_ACTION: %s" % ("; ".join(self.next_actions)
                                        if self.next_actions else "await customer paste-back"))
        return "\n".join(out)


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def read_text(value, file_path, label, report):
    """Text may arrive inline or from a customer-supplied file."""
    if value:
        return value
    if file_path:
        try:
            with open(file_path, "r") as handle:
                return handle.read()
        except (IOError, OSError) as exc:
            report.degrade("%s could not be read from %s (%s); paste the text directly "
                           "instead." % (label, file_path, type(exc).__name__))
            return ""
    return ""


def contains_any(lowered_text, tokens):
    for token in tokens:
        if token.lower() in lowered_text:
            return token
    return None


def dig(obj, keys, default=None):
    current = obj
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def split_csv(value):
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_error_body(text):
    """Pull every field of a denial body that this tier is allowed to reason about."""
    lowered = (text or "").lower()
    evidence = {
        "raw_length": len(text or ""),
        "no_permission_type": None,
        "policy_type": None,
        "actions": [],
        "request_id": None,
        "resource_group_ids": [],
        "regions": [],
        "http_status": None,
        "is_denial_like": bool(contains_any(lowered, C.DENIAL_TOKENS)),
        "has_password_login_token": C.NO_PASSWORD_LOGIN_TOKEN in lowered,
    }
    match = _NO_PERMISSION_TYPE_RE.search(text or "")
    if match:
        evidence["no_permission_type"] = match.group(1)
    match = _POLICY_TYPE_RE.search(text or "")
    if match:
        evidence["policy_type"] = match.group(1)
    evidence["actions"] = sorted(set(_ACTION_RE.findall(text or "")))
    match = _REQUEST_ID_RE.search(text or "")
    if match:
        evidence["request_id"] = match.group(1)
    evidence["resource_group_ids"] = sorted(set(item.lower()
                                                for item in _RESOURCE_GROUP_RE.findall(text or "")))
    evidence["regions"] = sorted(set(item.lower() for item in _REGION_RE.findall(text or "")))
    for status in C.DENIAL_HTTP_STATUS:
        if re.search(r"\b%s\b" % status, text or ""):
            evidence["http_status"] = status
            break
    return evidence


def classify_denial(text, evidence):
    """Map the error-body triple onto the authorization layer that failed."""
    lowered = (text or "").lower()
    if contains_any(lowered, C.WORKBENCH_TOKENS) or evidence["has_password_login_token"]:
        return "workbench-credential-chain"
    no_permission_type = (evidence["no_permission_type"] or "").lower()
    policy_type = (evidence["policy_type"] or "").lower()
    if no_permission_type == "explicitdeny" or "explicitdeny" in lowered:
        return "explicit-deny"
    if C.RESOURCE_GROUP_LEVEL_TOKEN in policy_type or evidence["resource_group_ids"]:
        return "resource-group-level-implicit-deny"
    if no_permission_type == "implicitdeny":
        return "resource-group-level-implicit-deny" if "resourcegroup" in policy_type else \
            "implicit-deny-scope-unknown"
    if C.ACCOUNT_LEVEL_TOKEN in policy_type:
        return "account-level"
    if evidence["is_denial_like"]:
        return "undetermined-ram"
    return "not-a-ram-denial"


LINT_SCOPE_NOTE = (
    "Scope of this lint: it inspects the policy document text the customer pasted. It does "
    "not, and cannot, read which policies are attached to the RAM user or the group, so an "
    "attachment gap stays invisible to it - that part stays a customer self-check."
)


def lint_policy(json_text, report):
    """Static checks for the three format faults observed in ticket 0008MRM9JY."""
    findings = []
    if not json_text or not json_text.strip():
        report.limitation("No policy document was pasted, so the format lint was skipped.")
        return findings
    try:
        document = json.loads(json_text)
    except ValueError:
        findings.append("LINT-0 The pasted text is not valid JSON; fix the syntax first, "
                        "because a rejected document leaves the RAM user with the previous "
                        "(or no) grant.")
        return findings
    if str(document.get("Version", "")) != "1":
        findings.append("LINT-5 Version is missing or not \"1\"; RAM policy documents use "
                        "Version \"1\".")
    statements = document.get("Statement") or []
    if not isinstance(statements, list) or not statements:
        findings.append("LINT-5 No Statement array found; the document grants nothing.")
        return findings
    for index, statement in enumerate(statements, start=1):
        if not isinstance(statement, dict):
            findings.append("LINT-5 Statement %d is not an object." % index)
            continue
        effect = str(statement.get("Effect", ""))
        if effect not in ("Allow", "Deny"):
            findings.append("LINT-5 Statement %d: Effect must be Allow or Deny "
                            "(found %r)." % (index, effect or "empty"))
        if effect == "Deny":
            findings.append("LINT-6 Statement %d is an explicit Deny. An explicit Deny always "
                            "wins over any Allow, so this statement - not a missing Allow - "
                            "is what the reported error points at." % index)
        if statement.get("Condition"):
            findings.append("LINT-1 Statement %d carries a Condition block. A condition key "
                            "the listed actions do not support (a resource-group condition key "
                            "on ECS network actions is the known case) silently neutralises the "
                            "Allow. Delete unsupported keys, then re-test." % index)
        actions = _as_list(statement.get("Action"))
        resources = _as_list(statement.get("Resource"))
        for action in actions:
            if ":" not in str(action):
                findings.append("LINT-4 Action %r has no service prefix; use the "
                                "<service>:<Action> form." % action)
        joined_actions = " ".join(str(action) for action in actions).lower()
        joined_resources = " ".join(str(resource) for resource in resources).lower()
        addresses_interface = "networkinterface" in joined_actions or "privateip" in joined_actions
        bare_wildcard_resource = any(str(resource).strip() == "*" for resource in resources)
        if addresses_interface and not bare_wildcard_resource \
                and "networkinterface" not in joined_resources:
            findings.append("LINT-2 The actions in this statement address network interfaces, but "
                            "no acs:ecs:<region>:<account>:networkinterface/<id> entry appears in "
                            "Resource. An instance ARN - even a wildcarded one - is a different "
                            "resource type and does not cover them, so the call is evaluated "
                            "against a resource it does not match.")
        for resource in resources:
            value = str(resource)
            if value == "*":
                continue
            if not _ARN_SHAPE_RE.match(value):
                findings.append("LINT-4 Resource %r is not a valid acs ARN "
                                "(acs:<service>:<region>:<account>:<type>/<id>)." % value)
                continue
            mismatch = _arn_type_mismatch(value)
            if mismatch:
                findings.append("LINT-3 %s" % mismatch)
    report.limitation(LINT_SCOPE_NOTE)
    return findings


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


# Id prefixes and the ECS resource type segment each one belongs to.
_ID_PREFIX_TO_TYPE = {
    "i-": "instance",
    "eni-": "networkinterface",
    "sg-": "securitygroup",
    "d-": "disk",
    "vsw-": "vswitch",
    "vpc-": "vpc",
}


def _arn_type_mismatch(value):
    """Return a description when an ARN's id prefix contradicts its type segment."""
    segments = value.split(":")
    if len(segments) < 5:
        return None
    tail = ":".join(segments[4:])
    resource_type, slash, resource_id = tail.partition("/")
    if not slash or "*" in resource_type:
        return None
    for prefix, expected in sorted(_ID_PREFIX_TO_TYPE.items()):
        if resource_id.startswith(prefix) and resource_type != expected:
            return ("Resource %r puts an id with the %s prefix behind the %s resource type; the "
                    "type segment must name the resource the action addresses, which for a %s id "
                    "is %s." % (value, prefix, resource_type, prefix, expected))
    return None


# --------------------------------------------------------------------------- #
# Read-only fact gathering
# --------------------------------------------------------------------------- #
def instance_rows(instance):
    private_ips = dig(instance, ["VpcAttributes", "PrivateIpAddress", "IpAddress"], []) or []
    security_groups = dig(instance, ["SecurityGroupIds", "SecurityGroupId"], []) or []
    return {
        "instance_id": instance.get("InstanceId"),
        "name": instance.get("InstanceName"),
        "status": instance.get("Status"),
        "zone_id": instance.get("ZoneId"),
        "instance_type": instance.get("InstanceType"),
        "charge_type": instance.get("InstanceChargeType"),
        "vpc_id": instance.get("VpcId") or dig(instance, ["VpcAttributes", "VpcId"]),
        "vswitch_id": dig(instance, ["VpcAttributes", "VSwitchId"]),
        "private_ips": private_ips,
        "security_groups": security_groups,
        "resource_group_id": instance.get("ResourceGroupId"),
        "network_type": instance.get("InstanceNetworkType"),
    }


def describe_instances(region_id, report, zone_id=None, instance_ids=None, vswitch_id=None,
                       private_ip=None, resource_group_id=None):
    """Paged DescribeInstances. Returns (rows, ok)."""
    rows = []
    ok = True
    page = 1
    while page <= C.MAX_PAGES:
        params = [("RegionId", region_id), ("PageNumber", page), ("PageSize", C.PAGE_SIZE)]
        if zone_id:
            params.append(("ZoneId", zone_id))
        if vswitch_id:
            params.append(("VSwitchId", vswitch_id))
        if resource_group_id:
            params.append(("ResourceGroupId", resource_group_id))
        if private_ip:
            params.append(("PrivateIpAddresses", json.dumps([private_ip])))
        if instance_ids:
            params.append(("InstanceIds", json.dumps(list(instance_ids))))
        try:
            payload = _cli.call_ecs("DescribeInstances", params)
        except CliError as exc:
            _cli.warn("DescribeInstances page %s failed (%s)" % (page, exc.code))
            report.degrade("DescribeInstances could not be completed for RegionId=%s "
                           "(error code %s). Facts marked as read from the cloud are missing; "
                           "the guidance below still holds." % (region_id, exc.code))
            ok = False
            break
        batch = dig(payload, ["Instances", "Instance"], []) or []
        for item in batch:
            rows.append(instance_rows(item))
        if len(batch) < C.PAGE_SIZE:
            break
        page += 1
    else:
        report.degrade("Instance paging stopped at the %d page ceiling; a larger estate needs "
                       "one run per resource group or zone." % C.MAX_PAGES)
    return rows, ok


def format_instance_row(row):
    return ("%s status=%s zone=%s type=%s vswitch=%s privateIp=%s rg=%s charge=%s" % (
        row.get("instance_id"), row.get("status"), row.get("zone_id"),
        row.get("instance_type"), row.get("vswitch_id"),
        ",".join(row.get("private_ips") or []) or "none",
        row.get("resource_group_id") or "default-account-scope",
        row.get("charge_type")))


def describe_instance_status(region_id, report, zone_id=None, instance_ids=None):
    params = [("RegionId", region_id), ("PageNumber", 1), ("PageSize", C.PAGE_SIZE)]
    if zone_id:
        params.append(("ZoneId", zone_id))
    if instance_ids:
        params.append(("InstanceId", list(instance_ids)))
    try:
        payload = _cli.call_ecs("DescribeInstanceStatus", params)
    except CliError as exc:
        _cli.warn("DescribeInstanceStatus failed (%s)" % exc.code)
        report.degrade("DescribeInstanceStatus was unavailable (error code %s); ask the "
                       "customer for a console screenshot of the instance state instead."
                       % exc.code)
        return None
    return dig(payload, ["InstanceStatuses", "InstanceStatus"], []) or []


def parameters_section(args, defaults):
    """Echo what was used, flagging what this skill filled in itself."""
    lines = []
    for name, value in sorted(vars(args).items()):
        if name in ("command", "func") or value is None or callable(value):
            continue
        text = _cli.mask_secret(str(value))
        if len(text) > 120:
            text = text[:120] + "... (%d chars)" % len(str(value))
        if name in defaults and value == defaults[name]:
            lines.append("%s=%s (defaulted by this skill)" % (name, text))
        else:
            lines.append("%s=%s" % (name, text))
    return lines


def add_identity_context(report):
    ok, identity, guidance = sts_token.preflight()
    report.section("Effective identity", guidance)
    if not ok:
        report.degrade("Identity echo failed; conclusions that depend on which RAM user signed "
                       "the call stay customer self-checks.")
    return ok, identity


# --------------------------------------------------------------------------- #
# Sub-commands
# --------------------------------------------------------------------------- #
def cmd_preflight(args):
    report = Report("preflight")
    report.section("Invocation parameters", parameters_section(args, {}))
    ok, identity = add_identity_context(report)
    report.section("Read-only API whitelist", [
        "%s %s (%s)" % (C.ECS_PRODUCT, action, C.ECS_API_VERSION)
        for action in C.READ_ONLY_ACTIONS
    ] + ["%s %s (%s) - identity echo only" % (C.STS_PRODUCT,
                                              C.STS_CALLER_IDENTITY_COMMAND, C.STS_API_VERSION)])
    report.section("Boundary", [
        "This skill performs read-only calls only. No cloud resource is changed by it, and no "
        "command is executed inside an instance.",
    ])
    if ok:
        report.next("run analyze-authz / verify-network / az-impact / capacity as the symptom "
                    "requires")
    else:
        report.next("customer: run `aliyun configure` (default credential chain), then re-run "
                    "preflight; never paste credential values into the chat")
    return report.render()


def cmd_analyze_authz(args):
    report = Report("analyze-authz")
    report.section("Invocation parameters", parameters_section(args, {}))
    text = read_text(args.error_text, args.error_file, "error body", report)
    policy_text = read_text(args.policy_text, args.policy_file, "policy document", report)
    if not text:
        report.fail("No error body was supplied. Ask the customer for the full CLI or OpenAPI "
                    "response, including the Code, message, RequestId and any "
                    "NoPermissionType / PolicyType fields.")
        report.next("customer: paste the complete error body")
        return report.render()

    evidence = parse_error_body(text)
    layer = classify_denial(text, evidence)
    masked_sample = _cli.mask_secret(" ".join((text or "").split()))[:300]

    report.section("Error evidence read from the pasted body", [
        "sanitized excerpt: %s" % masked_sample,
        "HTTP status token: %s" % (evidence["http_status"] or "not present"),
        "NoPermissionType: %s" % (evidence["no_permission_type"] or "not present"),
        "PolicyType: %s" % (evidence["policy_type"] or "not present"),
        "action names mentioned: %s" % (", ".join(evidence["actions"]) or "none"),
        "RequestId: %s" % (evidence["request_id"] or "not present"),
        "resource group ids mentioned: %s" % (", ".join(evidence["resource_group_ids"]) or "none"),
        "regions mentioned: %s" % (", ".join(evidence["regions"]) or "none"),
    ])
    report.section("Denial layer attributed", [LAYER_SUMMARY[layer]])

    mentioned_group = (evidence["resource_group_ids"] or [None])[0]
    if args.region_id:
        rows, _ok = describe_instances(
            args.region_id, report,
            instance_ids=split_csv(args.instance_ids),
            resource_group_id=mentioned_group)
        report.section("Cloud facts (DescribeInstances, RegionId=%s)" % args.region_id,
                       [format_instance_row(row) for row in rows[:MAX_LISTED_ITEMS]]
                       or ["no instance returned for these filters"])
        if mentioned_group:
            report.add("Cloud facts (DescribeInstances, RegionId=%s)" % args.region_id,
                       "resource group referenced by the error body: %s" % mentioned_group)
        report.limitation("DescribeInstances shows the resource group of existing resources only. "
                          "Whether the RAM user is granted in that group is visible in the RAM "
                          "console to the customer, never to this skill.")
    else:
        report.limitation("RegionId was not supplied, so no cloud-side resource facts were read; "
                          "add --region-id (and ideally --instance-ids) to attach them.")

    findings = lint_policy(policy_text, report)
    report.section("Policy document lint",
                   findings or ["no lint findings (either nothing was pasted, or the pasted "
                                "document passed the checks)"])

    for line in LAYER_STEPS[layer]:
        report.add("Guidance for the customer (customer-operated)", line)
    report.add("Guidance for the customer (customer-operated)", C.NO_ADMIN_POLICY_NOTE)
    report.section("Risk note", RISK_NOTES[layer])
    report.section("Re-verification (read-only)", REVERIFY_STEPS[layer])

    report.limitation("This skill cannot query the server-side authorization evaluation behind a "
                      "RequestId; that lookup belongs to the ticket-owning engineer. The layer above "
                      "is attributed from the error body plus read-only resource facts, and stays a "
                      "hypothesis until the customer re-runs the call.")
    if not evidence["is_denial_like"]:
        report.degrade("The pasted body carries no authorization token; the RAM analysis may not "
                       "be the right branch.")
    report.next("customer: apply the guidance in the RAM console with the target resource group "
                "as authorization scope, re-run the failing call, then paste the new response "
                "(and, for a success, the new RequestId) for read-only confirmation")
    return report.render()


LAYER_SUMMARY = {
    "resource-group-level-implicit-deny":
        "Resource-group scope gap: the identity has no grant in the scope of the target resource "
        "group, and a resource-group-level ImplicitDeny is not lifted by an account-level Allow. "
        "The PolicyType field in the body is what identifies this layer.",
    "implicit-deny-scope-unknown":
        "ImplicitDeny without a stated scope: the identity simply has no matching Allow anywhere. "
        "Determine whether the failing call is authorized at account scope or must be granted in "
        "the resource group.",
    "explicit-deny":
        "ExplicitDeny: some statement denies the call. Removing or narrowing that statement is the "
        "only way through; adding more Allows does not help.",
    "account-level":
        "Account-scope identity-based policy gap: the denial was evaluated at account level, so the "
        "grant belongs at account scope.",
    "workbench-credential-chain":
        "Workbench CLI credential chain: this CLI authenticates by calling cloud APIs, so a "
        "permission problem on the AccessKey surfaces as a login failure. It is not an OS password "
        "problem, and the two credential chains are independent.",
    "undetermined-ram":
        "Authorization-shaped failure, layer undetermined: not enough fields in the body to place "
        "it. The next step is evidence collection, not a policy change.",
    "not-a-ram-denial":
        "No authorization signature in the body. Route the failure as a parameter, quota, stock or "
        "account-threshold problem instead.",
}

LAYER_STEPS = {
    "resource-group-level-implicit-deny": list(C.RESOURCE_GROUP_CONSTRAINTS) + [
        "Give the RAM user the complete action set the orchestration actually calls, including "
        "the post-launch metadata call; see references/ram-authz-failure-guide.md for the "
        "ticket-derived checklist.",
    ],
    "implicit-deny-scope-unknown": [
        "Confirm which RAM user and which AccessKey signed the call by running the preflight "
        "sub-command; the principal in the ARN is the object that needs the grant.",
        "Choose the authorization scope deliberately: account scope, or the resource group the "
        "target resources belong to.",
        "Attach a policy that lists the exact actions of the failing call; a resource-group launch "
        "additionally needs the networking and image read actions used during planning.",
        "Move the VPC, vSwitch and security group referenced by the same configuration into that "
        "resource group if the grant is group-scoped.",
    ],
    "explicit-deny": [
        "Locate the Deny statement in the attached policies, including any group-inherited or "
        "organization-level policy, and narrow or remove it.",
        "Re-test after each change so the denial owner is attributable.",
    ],
    "account-level": [
        "Attach the grant at account scope; group scope has no effect on a call evaluated at "
        "account level.",
        "Keep billing/cost actions at account scope, since they are not group-authorizable.",
    ],
    "workbench-credential-chain": [
        "Explain to the customer that the CLI login path and the OS password path are separate: "
        "the login failure means the cloud API call behind it was refused.",
        "Ask the customer to run the preflight sub-command to see which RAM user the configured "
        "AccessKey belongs to, then verify that user's grants against the Workbench CLI "
        "prerequisites in references/workbench-cli-login-guide.md.",
        "Do not state specific Workbench permission point names: they were not verified for this "
        "tier. Point to the official credential-and-configuration document instead.",
        "Confirm the OS-level login works out-of-band (for example VNC) so the two chains are "
        "separated, and hand the residual connection problem to the remote-connection tier.",
    ],
    "undetermined-ram": [
        "Ask the customer for: the full response body, the RAM user ARN from the preflight "
        "sub-command, the target resource group id, and the policy document JSON.",
        "Ask the customer to state, from the RAM console, which policies are attached to that user "
        "and with which authorization scope.",
        "Re-run analyze-authz once the fields are available so the layer can be placed.",
    ],
    "not-a-ram-denial": [
        "Route the body to verify-network (parameter versus cloud fact, account threshold) or to "
        "capacity (zone and instance-type availability) as the wording indicates.",
        "Ask the customer for the accompanying Terraform plan output or CLI command line, since "
        "parameter mismatches are only visible in what the plan actually sent.",
    ],
}

RISK_NOTES = {
    "resource-group-level-implicit-deny": [
        "Editing a live policy can break other workloads that share the RAM user; change a test "
        "user first, and never widen a production grant just to make one call pass.",
    ],
    "implicit-deny-scope-unknown": [
        "Attaching the grant at account scope is broader than group scope; prefer the narrowest "
        "scope that satisfies the workload and record the decision.",
    ],
    "explicit-deny": [
        "A Deny may exist deliberately, as part of an organization guardrail. Confirm with the "
        "account owner before narrowing it.",
    ],
    "account-level": ["Account-scope grants apply to every resource group; list the actions "
                      "precisely."],
    "workbench-credential-chain": [
        "Credential repair touches the customer's local CLI configuration; the skill only "
        "describes the check, and the customer performs it.",
    ],
    "undetermined-ram": ["No change should be made before the layer is known; a guessed policy "
                         "edit adds noise to the next diagnosis."],
    "not-a-ram-denial": ["Do not change permissions for a failure that carries no authorization "
                         "signature."],
}

REVERIFY_STEPS = {
    "resource-group-level-implicit-deny": [
        "Re-run the failing plan or call; then run this skill's run-state sub-command with the "
        "new instance id to confirm the resource exists in the intended region, zone and resource "
        "group.",
        "Have the customer post back the RAM console authorization-scope view so the grant is "
        "recorded as evidence.",
    ],
    "implicit-deny-scope-unknown": ["Re-run the failing call and confirm the error token is gone."],
    "explicit-deny": ["Re-run the failing call; if it still fails, the remaining denial belongs to "
                      "another attached policy and must be enumerated."],
    "account-level": ["Re-run the failing call at account scope and capture the new RequestId."],
    "workbench-credential-chain": ["Retry the CLI login. A successful login plus a failed session "
                                   "start is a remote-connection-tier problem, not a permission "
                                   "problem."],
    "undetermined-ram": ["Nothing to re-verify yet; collect the missing fields first."],
    "not-a-ram-denial": ["Re-run after the parameter or threshold fix, and paste the new output."],
}


def cmd_verify_network(args):
    report = Report("verify-network")
    report.section("Invocation parameters", parameters_section(args, {}))
    text = read_text(args.error_text, args.error_file, "error body", report)
    lowered = text.lower()

    if contains_any(lowered, C.BALANCE_TOKENS):
        report.section("Account threshold branch", [
            "The wording matches an account-balance refusal rather than an API fault: the "
            "validation runs against the account balance state at creation time.",
            C.BALANCE_THRESHOLD_NOTE,
            "The customer tops up in the Billing Center console themselves; this skill neither "
            "reads the balance nor submits an order.",
            "Re-verification: after the top-up is visible in the console, re-run the plan; the "
            "refusal should disappear without any parameter change.",
        ])
        report.limitation("No account-balance read API is declared by this tier, so the current "
                          "balance stays a customer console check.")

    private_ip = args.private_ip
    if not private_ip:
        # Blank out CIDR blocks first: without this the vSwitch network address inside
        # the reported CIDR would be mistaken for the private IP being asked for.
        stripped = _CIDR_RE.sub(" ", text or "")
        found = _IPV4_RE.search(stripped)
        private_ip = found.group(1) if found else None
    cidr = args.vswitch_cidr
    if not cidr:
        found = _CIDR_RE.search(text or "")
        cidr = found.group(1) if found else None

    report.section("IP / vSwitch CIDR reconciliation", _cidr_verdict(private_ip, cidr, report))

    if args.region_id:
        rows, _ok = describe_instances(args.region_id, report,
                                       instance_ids=split_csv(args.instance_ids),
                                       vswitch_id=args.vswitch_id,
                                       private_ip=private_ip)
        report.section("Cloud facts (DescribeInstances, RegionId=%s)" % args.region_id,
                       [format_instance_row(row) for row in rows[:MAX_LISTED_ITEMS]]
                       or ["no instance matched the supplied filters"])
        for row in rows[:MAX_LISTED_ITEMS]:
            if private_ip and private_ip in (row.get("private_ips") or []):
                report.add("Cloud facts (DescribeInstances, RegionId=%s)" % args.region_id,
                           "note: %s already owns %s on %s" % (row.get("instance_id"),
                                                               private_ip, row.get("vswitch_id")))
    else:
        report.limitation("RegionId was not supplied, so no cloud facts were read; only the "
                          "supplied text was reconciled.")

    if args.instance_ids and not args.region_id:
        report.fail("--instance-ids requires --region-id for the read-only lookup.")

    report.section("Customer self-check items", [
        "The vSwitch CIDR is not returned by the actions this tier declares, so the CIDR above "
        "came from the customer's own text; ask them to confirm it from the console.",
        "Ask the customer to paste the variable definitions plus the plan output for the failing "
        "resource: which vswitch_id and which private_ip the plan actually resolves to is only "
        "visible locally.",
        "The provider version matters for what a resource does after creation; ask the customer "
        "for `terraform version` and the provider line.",
        "The customer edits their own Terraform configuration; this skill never rewrites it.",
    ])
    report.next("customer: reconcile private_ip with the vSwitch the primary network interface "
                "binds to, re-run the plan, and paste the new output")
    return report.render()


def _cidr_verdict(private_ip, cidr, report):
    if not private_ip or not cidr:
        report.limitation("Either the private IP or the vSwitch CIDR was missing, so the "
                          "containment test could not be decided. Ask the customer for both "
                          "values; the CIDR comes from the console, the IP from their variables.")
        return ["private ip: %s" % (private_ip or "not supplied"),
                "vswitch cidr: %s" % (cidr or "not supplied"),
                "verdict: undetermined (missing input)"]
    try:
        address = ipaddress.ip_address(private_ip)
        network = ipaddress.ip_network(cidr, strict=False)
    except ValueError as exc:
        report.degrade("The supplied IP or CIDR could not be parsed (%s)." % type(exc).__name__)
        return ["private ip: %s" % private_ip, "vswitch cidr: %s" % cidr,
                "verdict: unparseable input"]
    inside = address in network
    lines = [
        "private ip: %s" % private_ip,
        "vswitch cidr: %s" % cidr,
        "verdict: %s" % ("inside the CIDR - the pair is consistent" if inside
                         else "NOT inside the CIDR - this is the inconsistency the refusal is "
                              "reporting"),
        "Rule the refusal enforces: the primary private IP of the primary network interface must "
        "belong to the CIDR block of the vSwitch it is bound to. A secondary interface in a "
        "different CIDR belongs to a different vSwitch, so the two must not be conflated in one "
        "resource block.",
    ]
    if not inside:
        lines.append("Fix owner is the customer: point private_ip at an address inside the chosen "
                     "vSwitch, or change vswitch_id to the vSwitch whose CIDR contains that "
                     "address, then re-plan.")
    return lines


def cmd_az_impact(args):
    report = Report("az-impact")
    report.section("Invocation parameters", parameters_section(args, {}))
    if not args.region_id:
        report.fail("--region-id is required: every read-only call in this tier is scoped to one "
                    "region.")
        report.next("agent: re-run with --region-id")
        return report.render()

    rows, ok = describe_instances(args.region_id, report,
                                  instance_ids=split_csv(args.instance_ids))
    all_rows = rows
    if args.zone_id:
        target = args.zone_id.lower()
        affected = [row for row in all_rows if (row.get("zone_id") or "").lower() == target]
        affected_ids = set(row.get("instance_id") for row in affected)
        others = [row for row in all_rows if row.get("instance_id") not in affected_ids]
    else:
        affected, others = [], all_rows

    report.section("ECS instances read with DescribeInstances (RegionId=%s)" % args.region_id,
                   [format_instance_row(row) for row in (affected + others)[:MAX_LISTED_ITEMS]]
                   or ["no instance returned"])

    four_state = []
    if args.zone_id:
        if affected:
            four_state.append("%s | ECS instance | %d instance(s) in %s: %s" % (
                AZ_STATE_AFFECTED, len(affected), args.zone_id,
                ", ".join(str(row.get("instance_id")) for row in affected[:20])))
        elif ok:
            four_state.append("%s | ECS instance | no instance in %s in this region" % (
                AZ_STATE_NOT_AFFECTED, args.zone_id))
        else:
            four_state.append("%s | ECS instance | the zone query did not complete" %
                              AZ_STATE_NEEDS_CONFIRMATION)
        for row in others:
            four_state.append("%s | ECS instance | %s is in %s" % (
                AZ_STATE_NOT_AFFECTED, row.get("instance_id"), row.get("zone_id")))
    else:
        zones = sorted(set((row.get("zone_id") or "unknown") for row in all_rows))
        four_state.append("Zone distribution without a target zone: %s" %
                          (", ".join("%s=%d" % (zone, sum(
                              1 for row in all_rows if (row.get("zone_id") or "unknown") == zone))
                                     for zone in zones) or "no instances"))

    for product, placement, method in AZ_PRODUCT_ROWS:
        if product == "ECS instance":
            continue
        state = AZ_STATE_REGION_LEVEL if placement == "region-level" \
            else AZ_STATE_NEEDS_CONFIRMATION
        four_state.append("%s | %s (%s) | %s" % (state, product, placement, method))

    report.section("Four-state impact list", four_state)
    report.section("Customer console self-check", [
        "vSwitch inventory for the region, per the region-scoped console listing page for "
        "vSwitches; check whether any vSwitch is in %s." % (args.zone_id or "the target zone"),
        "For every non-ECS product above, the placement is read from that product's own console; "
        "this tier declares no query API for them.",
        "A closure notice is authoritative for anything not established by evidence; quote the "
        "notice, not an assumption.",
    ])
    report.limitation("Only ECS-side facts are visible to this skill. A full-estate, cross-product "
                      "inventory is out of reach: the rest is customer paste-back or a hand-off.")
    if args.instance_type:
        report.section("Stock read-back for %s" % args.instance_type,
                       _capacity_lines(args.region_id, "InstanceType", args.zone_id,
                                       args.instance_type, report))
    report.next("customer: confirm the NEEDS_CUSTOMER_CONFIRMATION rows from each product console "
                "and paste back the placement; procurement stays with the commercial tier")
    return report.render()


def cmd_run_state(args):
    report = Report("run-state")
    report.section("Invocation parameters", parameters_section(args, {}))
    if not args.region_id:
        report.fail("--region-id is required.")
        report.next("agent: re-run with --region-id")
        return report.render()
    statuses = describe_instance_status(args.region_id, report, zone_id=args.zone_id,
                                        instance_ids=split_csv(args.instance_ids))
    if statuses is None:
        report.next("customer: read the instance state from the console and paste it back")
        return report.render()
    lines = ["%s %s" % (item.get("InstanceId"), item.get("Status")) for item in statuses]
    report.section("Instance run state (DescribeInstanceStatus)",
                   lines[:MAX_LISTED_ITEMS] or ["no instance status returned"])
    report.section("Interpretation", [
        "This is the read-back used after a customer-side change: it confirms the power state the "
        "customer reports, nothing more.",
        "A run state is not an application health state; anything needing in-guest readings is a "
        "hand-off to the in-guest tier.",
    ])
    report.next("customer: compare against the expected state and re-run the failing orchestration")
    return report.render()


def _capacity_lines(region_id, destination_resource, zone_id, instance_type, report,
                    charge_type=None):
    params = [("RegionId", region_id), ("DestinationResource", destination_resource)]
    if zone_id:
        params.append(("ZoneId", zone_id))
    if instance_type:
        params.append(("InstanceType", instance_type))
    if charge_type:
        params.append(("InstanceChargeType", charge_type))
    try:
        payload = _cli.call_ecs("DescribeAvailableResource", params)
    except CliError as exc:
        _cli.warn("DescribeAvailableResource failed (%s)" % exc.code)
        report.degrade("DescribeAvailableResource was unavailable (error code %s). If the denial "
                       "says NoPermission for this action, the grant is missing for the identity "
                       "this skill runs as; if it is a parameter error, DestinationResource=%s "
                       "must be re-checked." % (exc.code, destination_resource))
        return ["stock read-back unavailable"]
    zones = dig(payload, ["AvailableZones", "AvailableZone"], []) or []
    lines = []
    for zone in zones[:MAX_LISTED_ITEMS]:
        zone_value = zone.get("ZoneId")
        lines.append("zone=%s status=%s category=%s" % (zone_value, zone.get("Status"),
                                                        zone.get("StatusCategory")))
        for resource in dig(zone, ["AvailableResources", "AvailableResource"], []) or []:
            for item in dig(resource, ["SupportedResources", "SupportedResource"], []) or []:
                lines.append("  %s=%s status=%s category=%s" % (
                    resource.get("Type"), item.get("Value"), item.get("Status"),
                    item.get("StatusCategory")))
    return lines or ["the API returned no availability entry for these parameters"]


def cmd_capacity(args):
    report = Report("capacity")
    defaults = {"destination_resource": "InstanceType"}
    report.section("Invocation parameters", parameters_section(args, defaults))
    if not args.region_id:
        report.fail("--region-id is required.")
        report.next("agent: re-run with --region-id")
        return report.render()
    if args.destination_resource not in C.DESTINATION_RESOURCES:
        report.fail("DestinationResource must be one of %s." % ", ".join(C.DESTINATION_RESOURCES))
        report.next("agent: re-run with a valid --destination-resource")
        return report.render()

    lines = _capacity_lines(args.region_id, args.destination_resource, args.zone_id,
                            args.instance_type, report, args.instance_charge_type)
    report.section("Availability read-back (DescribeAvailableResource)", lines)
    report.section("Interpretation", [
        "An instance type that is absent from the returned list is a stock or sales-availability "
        "answer for that region/zone, not an API fault - this is the usual reason a type cannot be "
        "found in the console during a change.",
        C.SECOND_VIRTUALIZATION_NOTE,
        "Purchase, reservation and stock coordination are handed to the commercial tier; this "
        "skill stops at the read-only answer.",
    ])
    report.next("customer: pick a listed zone/type combination, or accept the commercial hand-off "
                "for a type that is not listed; then re-run the orchestration and paste the output")
    return report.render()


def cmd_handoff(args):
    report = Report("handoff")
    report.section("Invocation parameters", parameters_section(args, {}))
    text = read_text(args.symptom_text, args.symptom_file, "symptom description", report)
    if not text:
        report.fail("No symptom text was supplied; the classification needs the customer's own "
                    "wording.")
        report.next("agent: re-run with --symptom-text")
        return report.render()
    lowered = text.lower()
    matched = [name for name, tokens in C.HANDOFF_RULES if contains_any(lowered, tokens)]
    if not matched:
        report.section("Classification", [
            "No neighbouring-tier signature matched. If the text carries an authorization or "
            "orchestration parameter error, use analyze-authz or verify-network instead."])
        report.next("agent: route to analyze-authz / verify-network / az-impact / capacity")
        return report.render()
    lines = []
    for name in matched:
        lines.append("matched %s -> %s" % (name, C.HANDOFF_TIER_LABELS.get(name, name)))
    report.section("Classification", lines)
    report.section("What this skill may complete first (read-only)", [
        "the effective RAM identity, via preflight",
        "the instance's region, zone, vSwitch, security groups and resource group, via "
        "DescribeInstances when a RegionId is supplied",
    ])
    if args.region_id:
        rows, _ok = describe_instances(args.region_id, report,
                                       instance_ids=split_csv(args.instance_ids))
        report.section("Cloud facts attached (RegionId=%s)" % args.region_id,
                       [format_instance_row(row) for row in rows[:MAX_LISTED_ITEMS]]
                       or ["no instance returned"])
    summary = " ".join((text or "").split())[:400]
    report.section("Paste-ready hand-off summary", [
        "The issue belongs to the %s scope." % ("; ".join(
            C.HANDOFF_TIER_LABELS.get(name, name) for name in matched)),
        "Read-only checks completed in this run: see the sections above; anything not listed there "
        "was not checked, so do not carry it into the ticket as a conclusion.",
        "Customer symptom (verbatim, truncated): %s" % _cli.mask_secret(summary),
        "Please continue with the in-guest or connection-side readings that this tier cannot take.",
    ])
    report.section("Customer-side read-only checks to paste back instead", [
        "For in-guest questions: the customer runs the read-only commands themselves (for example "
        "a memory and disk reading, or a PATH lookup) and pastes the output; this skill never "
        "runs anything inside the instance.",
        "For connection questions: the customer states the client tool and version plus the exact "
        "client-side message.",
    ])
    report.limitation("This tier has no in-instance execution and no write capability, which is "
                      "why these symptoms are routed out rather than diagnosed here.")
    report.next("customer: raise the ticket with the hand-off summary above, or paste the "
                "read-only command output back for further orchestration-layer triage")
    return report.render()


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def build_parser():
    parser = argparse.ArgumentParser(
        prog="iac_orchestration_guide.py",
        description="Read-only triage guide for aliyun CLI / Terraform / ROS orchestration "
                    "problems on Alibaba Cloud ECS.")
    sub = parser.add_subparsers(dest="command")
    sub.required = True

    def add_region(target):
        target.add_argument("--region-id", help="RegionId for the read-only calls (required "
                                                "wherever cloud facts are read)")

    def add_filters(target):
        target.add_argument("--instance-ids", help="comma-separated ECS instance ids")
        target.add_argument("--zone-id", help="ZoneId filter")

    pre = sub.add_parser("preflight", help="verify the default credential chain and print the "
                                           "effective identity")
    pre.set_defaults(func=cmd_preflight)

    authz = sub.add_parser("analyze-authz", help="attribute a pasted CLI/OpenAPI authorization "
                                                 "failure to a RAM layer")
    authz.add_argument("--error-text", help="the error body exactly as the customer pasted it")
    authz.add_argument("--error-file", help="path to a customer-provided file holding that body")
    authz.add_argument("--policy-text", help="the customer's RAM policy document JSON, pasted")
    authz.add_argument("--policy-file", help="path to a customer-provided policy JSON")
    add_region(authz)
    add_filters(authz)
    authz.set_defaults(func=cmd_analyze_authz)

    net = sub.add_parser("verify-network", help="reconcile a Terraform parameter error against "
                                                "cloud facts (private IP versus vSwitch CIDR, "
                                                "account threshold)")
    net.add_argument("--error-text", help="the Terraform or API error text as pasted")
    net.add_argument("--error-file")
    net.add_argument("--private-ip", help="private IP the configuration asks for")
    net.add_argument("--vswitch-cidr", help="CIDR the customer read from the console for that "
                                            "vSwitch")
    net.add_argument("--vswitch-id")
    add_region(net)
    add_filters(net)
    net.set_defaults(func=cmd_verify_network)

    az = sub.add_parser("az-impact", help="build the four-state zone impact list for the "
                                          "account's ECS resources")
    add_region(az)
    add_filters(az)
    az.add_argument("--instance-type", help="optionally read stock for this type after the "
                                            "instance inventory")
    az.set_defaults(func=cmd_az_impact)

    state = sub.add_parser("run-state", help="read-only run-state read-back after a "
                                             "customer-side change")
    add_region(state)
    add_filters(state)
    state.set_defaults(func=cmd_run_state)

    cap = sub.add_parser("capacity", help="read zone / instance-type availability")
    add_region(cap)
    cap.add_argument("--destination-resource", default="InstanceType",
                     help="one of: %s" % ", ".join(C.DESTINATION_RESOURCES))
    cap.add_argument("--zone-id")
    cap.add_argument("--instance-type")
    cap.add_argument("--instance-charge-type", help="e.g. PostPaid or PrePaid")
    cap.set_defaults(func=cmd_capacity)

    hand = sub.add_parser("handoff", help="recognise a neighbouring-tier symptom and build the "
                                          "hand-off note")
    hand.add_argument("--symptom-text", help="the customer's own wording")
    hand.add_argument("--symptom-file")
    add_region(hand)
    add_filters(hand)
    hand.set_defaults(func=cmd_handoff)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output = args.func(args)
    except CliError as exc:
        sys.stderr.write(_cli.mask_secret("[WARN] unhandled CLI error: %s" % exc) + "\n")
        output = "\n".join([
            "=== %s ===" % args.command,
            "Session-Id: %s" % _cli.session_id(),
            "User-Agent: %s" % _cli.user_agent(),
            "",
            "STATUS: FAIL",
            "NEXT_ACTION: report the error code to the customer, do not retry blindly, and never "
            "attempt a write or in-instance call from this skill",
        ])
    sys.stdout.write(output + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
