#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for the ESS scaling-group guide skill
===========================================================================
SECURITY: This skill is strictly READ-ONLY. It never reads, writes, caches or
prints any AccessKey ID / Secret / token. Authentication is resolved
exclusively by the aliyun CLI default credential chain. No credential
handling of any kind lives in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
every table, checklist and guidance text used by the skill is embedded here
as Python constants. There are no data files in scripts/.

Evidence discipline (per the confirmed requirements document for this tier):
  * Only the three read-only ECS actions below were verified for this tier;
    no Auto Scaling (ESS) OpenAPI action is invoked by this skill.
  * Guidance strings that could NOT be confirmed against primary sources are
    explicitly tagged "to verify"; the skill must relay them as candidates,
    never as confirmed facts.
"""

# ---------------------------------------------------------------------------
# Skill identity & observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-ess-scaling-group-guide"

# API versions (informational; the aliyun CLI carries its own metadata).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# Central STS endpoint (region-less).
STS_ENDPOINT = "sts.aliyuncs.com"

DEFAULT_REGION = "cn-hangzhou"
DEFAULT_TIMEOUT = 60          # seconds, per-call timeout for every CLI call
MAX_PAGES = 10                # guardrail on pagination loops
PAGE_SIZE = 100               # MaxResults for DescribeInstances pagination

# ---------------------------------------------------------------------------
# Read-only API whitelist (verified for this tier; nothing else may be run)
# ---------------------------------------------------------------------------

API_WHITELIST = [
    ("ecs", "DescribeInstances"),
    ("ecs", "DescribeInstanceStatus"),
    ("ecs", "DescribeAvailableResource"),
    ("sts", "GetCallerIdentity"),
]

# The ESS (Auto Scaling) group / configuration / activity / hook read APIs are
# NOT part of this build: this skill never calls them. Group-side facts are
# relayed as customer-executed console or OpenAPI reads.
ESS_READ_NOTE = (
    "Scaling-group-side facts (group existence, minimum / maximum / desired "
    "capacity, referenced scaling configuration, bound load balancer, "
    "lifecycle hooks, activity history and instance health status) are NOT "
    "read by this skill in this build. Query them yourself in the Auto "
    "Scaling console or OpenAPI portal; this skill only cross-checks the "
    "ECS-side facts for the instances you name."
)

# ---------------------------------------------------------------------------
# Layered conclusion order (the core diagnostic discipline of this tier)
# ---------------------------------------------------------------------------

LAYERED_ORDER = [
    "Layer 1 - instance existence: does the instance ID exist in the region "
    "and account view of the credential in use?",
    "Layer 2 - management-plane status: is the instance Running per "
    "DescribeInstanceStatus / DescribeInstances (this is the platform's "
    "policy state, not proof that the guest OS booted)?",
    "Layer 3 - scaling-activity result: did the scaling activity itself "
    "succeed (interface call accepted != activity finished)? Read the "
    "activity result yourself in the console activity list or via the "
    "activity-detail OpenAPI.",
    "Layer 4 - guest reality (OS boot, processes, agents, hostname, "
    "user-data script output): NOT observable by this skill. The only "
    "exits are a customer-executed read-only self-check (paste the output "
    "back) or a named handoff to another guide.",
]

LAYERED_ORDER_NOTE = (
    "Real support tickets on this tier show that skipping layers 1-2 and "
    "blaming 'the Cloud Assistant / CloudMonitor agent is not installed' "
    "produced a mis-diagnosis for an instance whose OS never booted. "
    "This skill therefore always reports layers 1-2 first and only then "
    "lists layer-4 hypotheses as customer self-check items."
)

# Degradation rules for interpreting layer results (fixed behaviour).
DEGRADE_RULES = [
    "If layer 1/2 already shows missing / non-Running / a failed activity: "
    "state the cloud-side conclusion plus the re-verification path and do "
    "NOT demand any guest self-check.",
    "If layers 1-2 are clean but the customer symptom lives inside the "
    "guest: this skill stops concluding; it outputs the customer "
    "self-check list plus the named handoff, and the report is labelled "
    "'guest facts not obtained by this skill'.",
    "If a scaling-group or scaling-configuration ID you were given is not "
    "visible in the region / account / resource-group view in use: never "
    "infer it was deleted; ask the customer to confirm the region, account "
    "and resource-group view first.",
]

# ---------------------------------------------------------------------------
# Customer read-only self-check list (guest layer; customer runs these, the
# skill never executes anything inside an instance)
# ---------------------------------------------------------------------------

CUSTOMER_SELF_CHECK = [
    "Connect through the console VNC session (Workbench / VNC) - customers "
    "do this themselves; this skill never connects for them.",
    "Boot sanity: `uptime`, `systemctl is-system-running`, `dmesg | tail "
    "-n 100` (look for filesystem or bootloader errors).",
    "Agent reality: `systemctl status cloudmonitor` (CloudMonitor agent) "
    "and the Cloud Assistant agent status page in the ECS console; an "
    "agent showing 'offline' is often a downstream effect of the OS not "
    "booting, not the root cause.",
    "Hostname actual value: `hostname` and `hostnamectl` (compare against "
    "the scaling configuration field).",
    "User-data script output: the initialization script only leaves "
    "evidence if it wrote its output somewhere; check the log path your "
    "own script redirected to (add an explicit redirect for future "
    "runs).",
    "Paste the outputs back before deeper conclusions are drawn.",
]

# Scene-preservation guidance (customer-executed, reversible console step).
PRESERVE_NOTE = (
    "If a scaling-created instance misbehaves and you need to keep it alive "
    "for investigation: in the Auto Scaling console open the scaling group, "
    "go to the instance-management page and move the instance into the "
    "Standby state, so health checks will not automatically release it "
    "while you investigate. Impact: the instance stops serving business "
    "traffic while Standby and is not auto-recycled; rollback: set it "
    "back to In Service (or remove it from the group) after the "
    "investigation; re-verification: confirm the instance state changed "
    "on the group's instance list. This is a console action the customer "
    "performs; this skill never performs it."
)

# ---------------------------------------------------------------------------
# Error-literal handling table (ONLY literals that have evidence; anything
# else must be read verbatim from the returned error, never guessed)
# ---------------------------------------------------------------------------

ERROR_LITERALS = [
    {
        "literal": "NoStock",
        "meaning": "Requested instance type capacity is unavailable in the "
                   "target zone at query time.",
        "note": "The exact full error-code string is carried in the "
                "activity's ErrorInfo; read it verbatim instead of "
                "assuming a prefixed form.",
        "action": "Run ess_group_check.py --stock-check to compare "
                  "sellable capacity across zones / types, then change "
                  "the instance type or zone list in the scaling "
                  "configuration (customer-executed) and trigger a new "
                  "activity to re-verify.",
    },
    {
        "literal": "InvalidSystemDiskSize.LessThanImageSize",
        "meaning": "Requested system disk size is smaller than the image "
                   "requires.",
        "note": "Observed on an instance-creation (RunInstances) request, "
                "not on a scaling activity itself; confirm the linkage "
                "with the customer.",
        "action": "Raise the system-disk size in the scaling "
                  "configuration to at least the image size "
                  "(customer-executed), then re-run one scaling activity "
                  "to verify.",
    },
]

AUTH_FAILURE_NOTE = (
    "On permission failures report the literal error code returned by the "
    "platform (for example NoPermission or ImplicitDeny), name the missing "
    "action, and point to references/ram-policies.md for the minimal "
    "policy. Never substitute a different auth-failure word than the one "
    "returned."
)

# ---------------------------------------------------------------------------
# Symptom routing keys + embedded guidance (decision-tree leaves)
# ---------------------------------------------------------------------------

SYMPTOM_GUIDANCE = {
    "scale-out-failed": {
        "title": "Scaling group does not create instances / activity failed",
        "read_first": [
            "python3 scripts/ess_group_check.py --region <region> "
            "--stock-check --instance-type <type> [--zone <zone>]",
        ],
        "steps": [
            "Open the scaling group's activity list in the Auto Scaling "
            "console and read the failed activity's ErrorInfo verbatim "
            "(to verify: the exact field layout follows the activity "
            "detail API, which this skill does not call).",
            "Classify the failure: capacity (NoStock-family), "
            "image/instance-type/zone compatibility, disk-size vs image, "
            "quota, or configuration parameter rejection.",
            "An accepted OpenAPI call (HTTP-level success) is NOT a "
            "successful scaling: judge the ACTIVITY result, not the call "
            "result. Re-run the activity-detail read to list which "
            "instance IDs were actually added or removed.",
            "Fix candidates (all customer-executed): switch instance type "
            "or add zones in the scaling configuration; pick an image "
            "published in the target region; raise system disk size to "
            "at least the image size.",
        ],
        "reverify": "Trigger one scale-out (manually or by lowering "
                    "desired capacity), then re-read the activity list and "
                    "re-run --instance-facts on the produced IDs.",
        "limits": "Capacity is a query-time fact; stock at the moment the "
                  "activity executes is not guaranteed. Which type is "
                  "cheaper is a purchasing decision, out of this scope.",
    },
    "instance-unavailable": {
        "title": "Scaling-created instance exists but is unusable "
                 "(no SSH, no metrics, seems stuck)",
        "read_first": [
            "python3 scripts/ess_group_check.py --region <region> "
            "--instance-facts --instances i-a,i-b",
        ],
        "steps": [
            "Apply the layered order: existence -> management status -> "
            "activity result -> only then guest-layer hypotheses.",
            "If status is Pending/Stopping/Stopped or the instance is "
            "missing: the conclusion is cloud-side; an instance stuck "
            "non-Running for tens of minutes is not a plugin problem.",
            "If status is Running but the service inside misbehaves: the "
            "guest layer is not observable by this skill; issue the "
            "customer self-check list and wait for pasted output.",
            "Suspect the source image when sibling instances from the "
            "same image differ or when boot never completes: a dirty "
            "shutdown on the image source machine can produce instances "
            "that never boot; compare IDs side by side.",
            "Scene preservation first (see the Standby note in the "
            "output) before reproducing with more scale-outs, or the "
            "health check may release the evidence.",
        ],
        "reverify": "After the customer self-check: boot OK but agents "
                    "missing -> install agents per the CloudMonitor / "
                    "Cloud Assistant guides or bake them into the image; "
                    "boot broken -> hand off to the boot / filesystem "
                    "repair guide and re-check whether the image is the "
                    "root cause.",
        "limits": "This skill does not connect into instances and cannot "
                  "prove guest facts; anything below layer 3 is "
                  "customer-fed evidence or a handoff.",
    },
    "graceful-change": {
        "title": "Lifecycle hooks: wait before adding to / releasing from "
                 "service",
        "read_first": [
            "Console read: scaling group -> lifecycle hooks (this skill "
            "does not read ESS objects in this build).",
        ],
        "steps": [
            "Confirm a hook exists on the group, its transition type "
            "(scale-out join vs scale-in remove) and its timeout.",
            "A hook timeout alone is not the whole wait budget: when the "
            "hook runs a script through a Server Governance / OOS-style "
            "template, the TASK's own timeout is a second layer that "
            "must cover the script wait (pattern observed in ticket "
            "summaries: hook waited, task timed out early, instance was "
            "released while still draining - exact template identifiers "
            "are to verify before quoting specifics).",
            "Keep one wait only where it is needed: hook timeout ~= "
            "task timeout ~= script wait + margin; mismatched layers "
            "produce early releases or stuck scale-ins.",
            "All hook creation / editing is customer-executed in the "
            "console. Risk statement: a wrong transition type or too "
            "short a timeout can release an instance before the "
            "application stops accepting traffic.",
        ],
        "reverify": "Run one scale-in activity and time when the instance "
                    "actually disappears; compare against hook timeout + "
                    "task timeout.",
        "limits": "Whether the application truly stopped accepting jobs "
                  "is only provable inside the guest (customer evidence).",
    },
    "config-not-applied": {
        "title": "Scaling configuration fields (hostname / instance name / "
                 "bandwidth / user-data) seem not to apply",
        "read_first": [
            "Console read: scaling configuration detail page (field "
            "values as stored).",
        ],
        "steps": [
            "Fixed semantics: a scaling configuration is a launch "
            "template. Editing it affects only instances created by "
            "LATER activities; instances already in the group keep what "
            "they were launched with.",
            "To make a change land on running members, replace them "
            "(scale new ones in, then remove old ones) - customer "
            "executed.",
            "If a scaling-configuration ID (asc-...) is 'not found' from "
            "the customer's view: check region, account and "
            "resource-group visibility scope BEFORE concluding anything "
            "about deletion.",
            "Hostname vs instance name are different fields with "
            "different rules; the exact naming-rule document was not "
            "verified in this build (to verify), so quote the console "
            "input validation rather than a remembered rule.",
            "User-data scripts produce no observable output unless the "
            "script itself writes logs somewhere; ask the customer to "
            "redirect script output to a file for future runs.",
        ],
        "reverify": "Trigger one new scaling activity and inspect the "
                    "newly launched instance only.",
        "limits": "The actual hostname and script execution result live "
                  "in the guest: customer self-check only.",
    },
    "form-misconception": {
        "title": "Form and billing misunderstandings (prepaid joining; "
                 "auto spec upgrade)",
        "read_first": ["No cloud read needed - fixed statements below."],
        "steps": [
            "Auto Scaling scales the NUMBER of instances in a group. It "
            "never upgrades or downgrades the CPU / memory spec of one "
            "running instance; 'my CPU hit 80%, upgrade the machine "
            "automatically' is the instance spec-change scenario - "
            "hand off.",
            "Subscription (prepaid) ECS instances CAN be added into a "
            "scaling group; they do not need converting to "
            "pay-as-you-go first. The add operation itself is "
            "customer-executed (console move-in or the attach-instances "
            "OpenAPI call, which this skill never invokes).",
            "CPU-triggered scale-out maps to a scaling rule bound to a "
            "CloudMonitor alarm on CPU utilisation: instances are added "
            "or removed, the per-instance spec stays what the scaling "
            "configuration says.",
            "Billing-form changes and price optimisation of specific "
            "specs are purchasing decisions - state the boundary, give "
            "the console entry, do not execute or quote.",
        ],
        "reverify": "After adding a prepaid instance, confirm it appears "
                    "in the group's instance list and (if the group "
                    "balances across zones) how health checks treat it.",
        "limits": "Whether adding prepaid instances is the cheaper "
                  "overall shape is commercial guidance, out of scope.",
    },
    "traffic-entry": {
        "title": "Scaled instances receive no traffic (load balancer "
                 "integration)",
        "read_first": [
            "Console read: scaling group detail -> associated load "
            "balancer / listener entries.",
        ],
        "steps": [
            "Auto Scaling only creates instances. Traffic reaches them "
            "only if the group is associated with a load-balancer "
            "listener / server group, and only after the instance "
            "passes health checks on the configured backend port.",
            "Self-hosted Nginx front-ends do NOT auto-learn new backends; "
            "keeping a cloud load balancer in front is what makes "
            "scaling effective without manual backend lists.",
            "Check the application's own config: database / cache "
            "endpoints hard-coded to the loopback address break on "
            "every new instance; use the private intranet address or a "
            "managed endpoint.",
            "Bandwidth fields belong to the scaling configuration and "
            "are inherited only by later-launched instances.",
            "An elastic IP address alone does not distribute traffic "
            "across instances - that is load-balancer functionality.",
        ],
        "reverify": "After associating the listener, run one scale-out "
                    "and check the new instance appears in the backend "
                    "server list with a normal health-check state.",
        "limits": "Health-check failure attribution on the load balancer "
                  "side (ports, protocols, application replies) hands "
                  "off to the load-balancer scenario.",
    },
    "monitoring-agent": {
        "title": "Monitoring / log collection on scaling instances",
        "read_first": [
            "python3 scripts/ess_group_check.py --region <region> "
            "--instance-facts --image-id <m-id>  (compare image IDs of "
            "members)",
        ],
        "steps": [
            "ECS-side fact this skill CAN read: whether the group's "
            "instances share one custom image (agent presence starts "
            "from there).",
            "Agents (CloudMonitor, Cloud Assistant, any log collector) "
            "on a new instance come from either the image or the "
            "scaling configuration's user-data. Neither is guaranteed; "
            "prefer baking agents into the image.",
            "Auto Scaling does not install a log service's collector by "
            "itself, and whether a log-service machine group auto-adapts "
            "to fluctuating members is NOT verified in this build (to "
            "verify) - hand that half to the Log Service documentation "
            "and product channel.",
            "If the agent page shows offline on an instance that never "
            "booted, that is a downstream symptom: run the layered "
            "order first (see instance-unavailable).",
        ],
        "reverify": "Launch one new instance from the updated image or "
                    "user-data and check the agent console entry appears.",
        "limits": "Actual agent state inside the guest is customer "
                  "self-check territory.",
    },
    "compliance-security-group": {
        "title": "Compliance alert on a scaling group's security group "
                 "(e.g. open-to-world rule)",
        "read_first": [
            "python3 scripts/ess_group_check.py --region <region> "
            "--instance-facts --instances i-a  (reads each instance's "
            "bound security group IDs)",
        ],
        "steps": [
            "Chain the alert object to the real bound security group IDs "
            "so the fix targets the right object.",
            "ESS-specific facts: a group-level loose rule that was "
            "inherited may sit on the scaling-group default security "
            "group, and editing the security group referenced by the "
            "scaling configuration only affects later-launched "
            "instances; instances already running keep their current "
            "bindings unless the configuration change is applied to "
            "them.",
            "The rule-level remediation itself (which CIDR / port set to "
            "allow) is the access-control scenario; this skill stops at "
            "naming the referenced-object trap.",
        ],
        "reverify": "After remediation, launch a new scaling instance and "
                    "check its bound security groups.",
        "limits": "Compliance-scan clearance is a platform re-scan "
                  "outcome; this skill cannot self-prove it.",
    },
    "out-of-scope": {
        "title": "Symptom is adjacent, not an ESS scaling-group issue",
        "read_first": ["No cloud read needed - hand off."],
        "steps": [
            "Use the handoff table in references/handoff-boundaries.md: "
            "CPU/load hotspots on one box, single-instance spec change, "
            "SSH credential repair, guest boot repair, Cloud Assistant "
            "agent faults, load-balancer health-check internals, "
            "security-group rule design, bandwidth billing changes, "
            "RDS auto scaling, log-service collection, runtime library "
            "compatibility.",
            "Before handing off, one quick in-axis exclusion is allowed: "
            "--instance-facts to confirm whether a scaling context "
            "really exists for the IDs given.",
            "Deliver the four-part handoff sentence from "
            "references/handoff-boundaries.md.",
        ],
        "reverify": "",
        "limits": "The general OpenAPI-usage questions that stay IN this "
                  "skill are the scaling-activity observability ones "
                  "(activity result, produced instance IDs, endpoint "
                  "choice, no dry-run on the add-to-group call); every "
                  "other generic API question is the API-usage guide.",
    },
}

# ---------------------------------------------------------------------------
# Miscellaneous fixed notes
# ---------------------------------------------------------------------------

VISIBILITY_NOTE = (
    "All reads see only what the current credential's account and the "
    "given RegionId view. Empty results mean 'not visible in this view', "
    "never 'deleted' or 'nonexistent'."
)

STOCK_TIMING_NOTE = (
    "Capacity results are a snapshot at query time; they do not promise "
    "availability at the moment a scaling activity later executes."
)

GUEST_LAYER_DISCLAIMER = (
    "This skill obtained no guest-level facts: any guest statement below "
    "is customer-reported or a candidate for the customer to verify."
)
