"""Constants for the ECS service-linked-role guide skill.

All knowledge tables are embedded here as code constants (no data files are
allowed under scripts/). Every entry is sourced from verified ticket evidence
or from official Alibaba Cloud help documents; entries that could not be
verified are marked accordingly and MUST be treated as "pending verification"
by callers -- never state them to customers as confirmed fact.
"""

SKILL_NAME = "alibabacloud-ecs-service-linked-role-guide"

# Observability: User-Agent template (see SKILL.md "Observability" section).
UA_PREFIX = "AlibabaCloud-Agent-Skills"
UA_TEMPLATE = "{prefix}/{skill_name}/{session_id}"

# CLI / API metadata (verified via api-info contract pool).
ALIYUN_BIN = "aliyun"
ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"

# Only these read-only actions may ever be invoked by this skill.
# ABSOLUTE PROHIBITION: any action outside this whitelist is refused.
READ_ONLY_ACTION_WHITELIST = (
    "DescribeInstances",
    "DescribeInstanceStatus",
    "DescribeAvailableResource",
    "GetCallerIdentity",
)

# Timeouts (seconds) per external call -- enforced on every subprocess call.
CLI_TIMEOUT_SECONDS = 60
STS_TIMEOUT_SECONDS = 30
RETRY_MAX_ATTEMPTS = 3
RETRY_BACKOFF_BASE_SECONDS = 1.0
RETRYABLE_MARKERS = (
    "Throttling",
    "ThrottlingException",
    "ServiceUnavailable",
    "InternalError",
    "RequestTimeout",
    "SDK.HttpError",
)

DEFAULT_REGION = "cn-hangzhou"
MAX_INSTANCE_IDS_PER_CALL = 50

# ---------------------------------------------------------------------------
# Error-signature -> classification map.
# "slr"      = service-linked-role / service-role authorization issue (this skill)
# "handoff"  = authorization wording that is NOT an SLR issue (route elsewhere)
# "insufficient" = not enough signal; ask the 4 required questions, no conclusion
# ---------------------------------------------------------------------------
ERROR_SIGNATURES = (
    {
        "pattern": r"EntityNotExist\.Role",
        "class": "slr",
        "meaning": "The service role required by the product does not exist in this account.",
        "source": "Observed verbatim in a customer-pasted error (SWAS domain-add flow).",
    },
    {
        "pattern": r"acs:ram::[0-9]+:role/[A-Za-z0-9._-]+",
        "class": "slr",
        "meaning": "A role ARN in the message identifies the exact missing service role.",
        "source": "Observed in customer-pasted errors; extract the role name after 'role/'.",
    },
    {
        "pattern": r"(?i)service[\s-]*linked[\s-]*role",
        "class": "slr",
        "meaning": "Console prompt says a service-linked role (SLR) must exist first.",
        "source": "Order/purchase flows are blocked until the customer authorizes via the on-page prompt.",
    },
    {
        "pattern": r"(?i)AliyunServiceRoleFor[A-Za-z0-9]+",
        "class": "slr",
        "meaning": "A named service role is referenced; look it up in SLR_ROLE_CATALOG.",
        "source": "Role naming convention for Alibaba Cloud service-linked roles.",
    },
    {
        "pattern": r"(?i)role\s+\S*\s*not\s+exist",
        "class": "slr",
        "meaning": "Role-absent wording from an API/product error.",
        "source": "Ticket wording variants; exact upstream sentence may differ, so match loosely.",
    },
    {
        "pattern": r"(?i)\b(port\s*25|smtp|ptr\s*record|rdns|reverse\s*dns)\b",
        "class": "handoff",
        "meaning": "Mail-port policy / compliance approval wording, not an SLR issue.",
        "source": "Hand off to the security-group / mail-port policy skill.",
    },
    {
        "pattern": r"(?i)\b(security group|inbound rule|outbound rule|jvstack|jvs tower)\b",
        "class": "handoff",
        "meaning": "Port opening under a platform account system, not an SLR issue.",
        "source": "Hand off to the access-port policy skill.",
    },
    {
        "pattern": r"(?i)\b(403|web\s*site|panel|baota|bt\s*cn)\b",
        "class": "handoff",
        "meaning": "The 'authorization needed' text comes from the website/panel itself, not from RAM.",
        "source": "First verify account ownership (resource may live in another account), then hand off.",
    },
    {
        "pattern": r"(?i)\b(snapshot|billing|traffic|charge|fee)\b",
        "class": "handoff",
        "meaning": "Billing explanation or engineer-remote-login 'authorization', not an SLR issue.",
        "source": "Hand off to the billing / remote-connection skills.",
    },
    {
        "pattern": r"(?i)\b(who created|which (sub )?account created|created by)\b",
        "class": "handoff",
        "meaning": "Operation-audit / change-tracing request, not an SLR issue.",
        "source": "Hand off to the action-trail audit skill.",
    },
)

# The four mandatory inputs before any conclusion may be drawn.
REQUIRED_INFO_CHECKLIST = (
    "1. The exact error text as shown, including the error code (or the full text of the screenshot).",
    "2. The RequestId from the error response, if one is shown.",
    "3. Which product and which page/action triggered the prompt (for example: domain binding, order payment, cluster creation, migration task).",
    "4. Whether the operator is the main account or a RAM sub-account.",
)

# ---------------------------------------------------------------------------
# Role catalog: role name (lower-cased key) -> owning service and guidance.
# verified=False means the owning-service mapping or its official document
# still needs human verification (requirements doc section 4.F / 8.1).
# ---------------------------------------------------------------------------
SLR_ROLE_CATALOG = {
    "aliyunserviceroleforswas": {
        "display": "AliyunServiceRoleForSWAS",
        "owning_service": "Simple Application Server (SWAS)",
        "trigger_scenario": "Adding a domain / enabling internal network interconnection in the SWAS console can fail with EntityNotExist.Role when this role has never been created in the account.",
        "official_doc": None,
        "verified": False,
        "note": "Official role-explanation document was not found in this batch of verified references; ask the customer to re-run the product action and confirm the on-page authorization prompt. SWAS product features themselves are outside this skill (handoff).",
    },
    "aliyunserviceroleforecsautoprovisioning": {
        "display": "AliyunServiceRoleForECSAutoProvisioning",
        "owning_service": "ECS Auto Provisioning (elastic supply)",
        "trigger_scenario": "Customers ask whether this is an Alibaba Cloud internal service role and how it is managed.",
        "official_doc": "https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-auto-provisioning.md",
        "verified": True,
        "note": "It is an Alibaba Cloud service role used by the Auto Provisioning feature; view/manage it per the official document. Creation and deletion are performed by the customer in the console, never by this skill.",
    },
    "aliyunserviceroleforecsimagebuilder": {
        "display": "Image Builder service-linked role",
        "owning_service": "ECS Image Builder",
        "trigger_scenario": "Image Builder operations prompt for this SLR to be created before first use.",
        "official_doc": "https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-image-builder.md",
        "verified": True,
        "note": "Follow the official document for viewing, creating, and deleting; deletion requires the customer to act in the console.",
    },
    "aliyunserviceroleforecscloudassistant": {
        "display": "Cloud Assistant service-linked role",
        "owning_service": "ECS Cloud Assistant",
        "trigger_scenario": "Cloud Assistant dependent console features (for example upload/download files on the instance detail page) prompt for authorization on first use.",
        "official_doc": "https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-ecs-cloud-assistant.md",
        "verified": True,
        "note": "This skill never runs commands inside instances; in-guest diagnosis is handed off to the Cloud Assistant / remote-connection tier.",
    },
    "aliyunserviceroleforrdcstandard": {
        "display": "AliyunServiceRoleForRdcStandard",
        "owning_service": "Yunxiao (RDC) Standard edition",
        "trigger_scenario": "Opened as a side effect of activating the product; customers sometimes want it removed after an accidental activation.",
        "official_doc": None,
        "verified": False,
        "note": "Role definition / removal official document was NOT found in this batch of verified references (human follow-up required). Removal must be done by the customer in the RAM console; the platform does not act on the customer's behalf, and real-name verification or other account state can block RAM access (then escalate to manual support).",
    },
    "aliyunooslifecyclehook4csrole": {
        "display": "AliyunOOSLifecycleHook4CSRole",
        "owning_service": "OOS lifecycle hook used by Container Service (ACK) cluster creation",
        "trigger_scenario": "ACK cluster creation fails at the role-authorization step.",
        "official_doc": None,
        "verified": False,
        "note": "Root cause was explicitly recorded as speculation in the source case; official ACK-side document not found in this batch (human follow-up required). This skill only confirms it is a role-authorization signature and gives the generic in-product authorization-prompt path; the ACK cluster-creation flow itself is a handoff.",
    },
}

# Fallback text for unknown AliyunServiceRoleFor* names.
UNKNOWN_ROLE_FALLBACK = (
    "This role name follows the Alibaba Cloud service-role naming convention, so it is very likely a "
    "service-linked role owned by a specific cloud service. Its exact owner and lifecycle document were "
    "not found in this skill's verified knowledge; confirm the owning service on the RAM console role "
    "detail page (trusted service field) before taking any action, and treat downstream product steps as handoff items."
)

# ---------------------------------------------------------------------------
# Guidance blocks (customer-facing, executed BY THE CUSTOMER in the console).
# Ordered: product-page prompt first (verified effective), RAM console second.
# ---------------------------------------------------------------------------
PRIMARY_GUIDANCE = (
    "Preferred path (verified effective on real cases): go back to the exact product page where the error "
    "appeared, re-run the action, and when the on-page authorization prompt for the service role appears, "
    "confirm it (click Authorize / Create). Then retry the original action. Examples: on the purchase/order "
    "page click the SLR authorization link and pay the order again after authorizing; in the product feature "
    "(for example internal network interconnection) click through until the create-role prompt appears and confirm it. "
    "If a prerequisite service (such as RAM service activation) is not enabled, follow the page prompt to enable it first."
)

SECONDARY_GUIDANCE = (
    "Fallback path (only if no on-page prompt appears): create the role manually in the RAM console "
    "(https://ram.console.aliyun.com/roles). Warning verified from real cases: manually creating a role with the "
    "same name does NOT always satisfy the product's authorization logic, and the console options described by "
    "some documents (for example a specific role-type entry) may no longer match the current UI. If the menu items "
    "you see differ from the wording below, paste the actual option names you see so guidance can be adjusted; "
    "otherwise the reliable move is still to re-trigger the action on the product page."
)

DELETE_RISK_NOTICE = (
    "Before you remove any service role, confirm: after deletion, the cloud feature that depends on this role "
    "will fail on its next call and you will have to authorize again (possibly re-creating the role). This skill "
    "does not and cannot delete roles for you; deletion is performed by you in the RAM console, and this skill "
    "only points to the official per-role management document for the exact steps."
)

VERIFICATION_STEPS = (
    "Re-check loop (all performed or observed by you): 1) re-run the original blocked action and verify the same "
    "error code no longer appears; 2) in the RAM console role list, verify the expected role name now exists; "
    "3) if this report included ECS instance reads, use the listed InstanceId/RegionId to confirm you are operating "
    "in the same account and region that own the resource."
)

# Hard limitation text: role existence CANNOT be read by this skill (no RAM
# read API is in the verified contract pool). Reports must state this.
LIMITATION_ROLE_EXISTENCE = (
    "This skill cannot query RAM to confirm whether a role exists in your account: no RAM read API is within "
    "its verified, permitted surface. Role-existence conclusions below rest on (a) the error text you provided "
    "and (b) your own check in the RAM console. Please paste what the RAM console role list actually shows."
)

# Read-side scope limitation: not found != does not exist.
LIMITATION_READ_SCOPE = (
    "ECS read-only queries are scoped to the current credential's account and to the RegionId given. "
    "A missing result does NOT prove the resource does not exist: it may sit in another account or another region."
)

HANDOFF_CLOSE_TEMPLATE = (
    "This prompt is not a service-linked-role issue: the error contains no role name, role ARN, or "
    "EntityNotExist.Role / SLR wording. {reason} Routing this case to: {target}. This skill gives no steps for it."
)

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"
