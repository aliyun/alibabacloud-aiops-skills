#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for GPU Driver Diagnosis
==============================================================
SECURITY: This skill is strictly READ-ONLY at the cloud-API level. It never
reads, writes, caches or logs any AccessKey ID / Secret / token;
authentication is resolved exclusively by the aliyun CLI default credential
chain. No credential handling anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
ALL static reference data (GPU instance-family patterns, customer-visible
error signatures, the guest self-check command checklist, FAQ knowledge
distilled from real support tickets, official documentation URLs, handoff
routing) is embedded here as Python constants. There are NO data files.

Provenance discipline (anti-hallucination): every fact below is either
(a) returned by a whitelisted read-only OpenAPI at runtime, (b) distilled
from real support-ticket dialogues of this tier, or (c) taken from an
official help.aliyun.com page listed in DOC_REFS. Where the ticket evidence
was inconsistent (two bandwidth figures given in one ticket), BOTH values
are recorded verbatim with the inconsistency flagged -- never smoothed over.
"""

# ---------------------------------------------------------------------------
# Skill identity / API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis: gpu-driver-diagnosis"

# API versions (informational; the aliyun CLI carries its own metadata).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# Default region used ONLY when the caller omitted --region AND the value was
# auto-filled from the credential context; the entry script instead requires
# an explicit region for instance/type queries and declares every auto-fill.
DEFAULT_REGION = "cn-hangzhou"

# Per-call timeout in seconds (platform rule 7.6.1: every subprocess call
# must carry an explicit timeout).
DEFAULT_TIMEOUT = 60

# Hard caps.
MAX_INSTANCE_IDS = 20      # instance ids accepted in one --instance-id list
MAX_PAGE_SIZE = 100        # PageSize for single-shot DescribeInstances calls

# ---------------------------------------------------------------------------
# GPU / heterogeneous instance-family detection
# ---------------------------------------------------------------------------
# Source of the naming rule: official ECS instance naming & classification
# doc (see DOC_REFS["instance-naming"]): families starting with gn / ebmgn /
# vgn / sgn are GPU-accelerated (compute / bare-metal GPU / vGPU / shared
# GPU); everything else (e.g. u1, g*, c*, r*) has no GPU.

GPU_FAMILY_PATTERNS = [
    ("ecs.gn", "GPU compute-optimized (virtualized passthrough, e.g. gn5/gn6i/gn6v/gn7i)"),
    ("ecs.ebmgn", "bare-metal GPU (e.g. ebmgn6v/ebmgn7/ebmgn8is)"),
    ("ecs.vgn", "vGPU-accelerated (GRID virtualized GPU, e.g. vgn6i-vws)"),
    ("ecs.sgn", "shared GPU (GRID virtualized GPU, e.g. sgn7i-vws)"),
]

# Families that carry an NVIDIA GRID (virtual GPU) driver requirement rather
# than a data-center passthrough driver. GRID vWS driver install applies to
# these; passthrough families take the standard Tesla/data-center driver.
GRID_FAMILIES = ("ecs.vgn", "ecs.sgn")

# ---------------------------------------------------------------------------
# Customer-visible error signatures (driving the triage decision tree)
# ---------------------------------------------------------------------------
# Each entry: substring patterns (lowercased match), verdict key, meaning,
# manual remediation pointers. Strings are what a customer can literally see
# in their terminal or console error dialog; verdicts drive report branches.

ERROR_SIGNATURES = [
    {
        "id": "driver-missing-binary",
        "patterns": ["nvidia-smi: command not found", "nvidia-smi not recognized",
                     "command not found: nvidia-smi"],
        "verdict": "DRIVER_NOT_INSTALLED",
        "meaning": ("The nvidia-smi tool is absent, which on a GPU-family "
                    "instance almost always means no NVIDIA driver is "
                    "installed (Alibaba Cloud GPU instances do NOT ship with "
                    "a pre-installed driver by default)."),
        "remediation": [
            "Confirm the cloud side first: run this script with "
            "--instance-id (or --instance-type) to prove the instance type "
            "is GPU-family at all.",
            "Install the driver from the official GPU-instance driver "
            "documentation path (see references/gpu-driver-faq.md, topic "
            "driver-not-preinstalled). The install itself is a customer-"
            "side action; this skill only guides it.",
            "Create a snapshot of the system disk BEFORE any driver install "
            "attempt so a failed install can be rolled back.",
        ],
    },
    {
        "id": "smi-no-driver-comm",
        "patterns": ["couldn't communicate with the nvidia driver",
                     "could not communicate with the nvidia driver",
                     "failed to initialize nvidia: nvidia-smi was unable to"
                     " connect"],
        "verdict": "DRIVER_NOT_LOADED",
        "meaning": ("nvidia-smi exists but cannot talk to the kernel driver: "
                    "driver installed but not loaded (module not loaded, "
                    "kernel upgraded after install, Secure Boot / DKMS "
                    "mismatch, or a broken leftover from a previous failed "
                    "install)."),
        "remediation": [
            "Check module presence with the read-only self-check commands "
            "(lsmod / dmesg / /proc/driver/nvidia/version) via --self-check-list "
            "and have the customer paste the output back.",
            "If a kernel was upgraded after the driver install, a DKMS "
            "rebuild or driver reinstall is the usual manual fix.",
            "If a previous install FAILED midway (ticket pattern: a "
            "PowerShell-authored script run under Bash left the environment "
            "broken), follow the residue-cleanup topic in "
            "references/gpu-driver-faq.md; deep environment resets are "
            "destructive and human-only.",
        ],
    },
    {
        "id": "no-devices-found",
        "patterns": ["no devices were found"],
        "verdict": "DRIVER_OK_DEVICE_INVISIBLE",
        "meaning": ("The driver responds but sees no GPU: the instance is "
                    "most likely NOT a GPU-family instance, the GPU device "
                    "is not visible to the OS, or a vGPU licensing/GRID "
                    "activation issue is at play."),
        "remediation": [
            "Prove the cloud side: run this script with --instance-id; a "
            "non-GPU family (e.g. ecs.u1 / g / c / r) explains the empty "
            "device list immediately.",
            "For GPU-family instances, compare lspci device presence "
            "against the cloud-side GPUAmount from this script.",
        ],
    },
    {
        "id": "cuda-insufficient",
        "patterns": ["cuda driver version is insufficient",
                     "cuda initialization error"],
        "verdict": "DRIVER_CUDA_MISMATCH",
        "meaning": ("The CUDA runtime (framework image) needs a newer "
                    "driver than the one installed: the CUDA Version shown "
                    "in the nvidia-smi header is the MAXIMUM CUDA runtime "
                    "the installed driver supports, not the installed CUDA "
                    "toolkit."),
        "remediation": [
            "Compare the customer's required CUDA version against the "
            "nvidia-smi header value pasted back from --self-check-list.",
            "Upgrading the NVIDIA driver (customer-side manual action, "
            "snapshot first) is the usual fix; the CUDA toolkit itself "
            "does not need reinstalling for this error.",
        ],
    },
    {
        "id": "script-env-mismatch",
        "patterns": ["select-string: command not found", "syntax error near unexpected token",
                     "=: command not found", "unexpected end of file"],
        "verdict": "INSTALL_SCRIPT_ENVIRONMENT_MISMATCH",
        "meaning": ("A PowerShell-authored helper script (Select-String, "
                    "'=' spacing, missing 'fi') was executed under Linux "
                    "Bash, or the script itself is malformed: a real "
                    "ticket-observed failure mode of driver-install "
                    "automation."),
        "remediation": [
            "Re-check the script header/authoring language: Windows "
            "PowerShell scripts must never run in Linux Bash.",
            "Use the official Linux driver-install path instead of "
            "adapting a Windows script.",
            "A half-finished install can leave residue: snapshot the "
            "system disk before retrying.",
        ],
    },
    {
        "id": "no-stock",
        "patterns": ["operationdenied.nostock", "out of stock", "sold out"],
        "verdict": "CAPACITY_OR_VISIBILITY",
        "meaning": ("The requested GPU instance type is currently sold out "
                    "in the target region/zone (public ECS OpenAPI error "
                    "code OperationDenied.NoStock), or the family is "
                    "whitelist-gated for the account."),
        "remediation": [
            "Run this script with --check-stock to get a per-region "
            "availability verdict from DescribeAvailableResource.",
            "Stock cannot be manufactured by any API; whitelist/"
            "visibility approval is a human process (see "
            "references/whitelist-and-confirm.md).",
        ],
    },
]

# ---------------------------------------------------------------------------
# Guest read-only self-check command checklist
# ---------------------------------------------------------------------------
# IMPORTANT (whitelist constraint): NONE of these guest-internal commands is
# currently on the platform-approved low-risk execution whitelist for this
# tier, so this skill MUST NOT auto-dispatch them into the instance (no
# RunCommand channel is enabled). The entry script only PRINTS this checklist
# for the customer to run manually and paste the output back. Every command
# is read-only (queries device/driver state, writes nothing).

GUEST_CHECK_COMMANDS = {
    "linux": [
        ("nvidia-smi",
         "driver loaded + GPU list + CUDA max version header"),
        ("lspci | grep -i nvidia",
         "is a GPU physically visible to the OS PCI bus"),
        ("lsmod | grep nvidia",
         "is the kernel module loaded"),
        ("cat /proc/driver/nvidia/version",
         "exact installed driver version (N/A when driver absent)"),
        ("dkms status",
         "DKMS build state against the running kernel"),
        ("dmesg | grep -iE 'nvidia|nvrm' | tail -n 20",
         "recent kernel-side driver load messages"),
    ],
    "windows": [
        ("nvidia-smi",
         "driver + GPU list (present when a data-center driver is installed)"),
        ("Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion",
         "display adapter name and driver version (PowerShell, read-only)"),
        ("driverquery /v | findstr -i nvidia",
         "loaded NVIDIA driver entries (cmd, read-only)"),
    ],
}

# ---------------------------------------------------------------------------
# FAQ knowledge (root causes / official positions distilled from real
# support tickets of this tier; readable version:
# references/gpu-driver-faq.md)
# ---------------------------------------------------------------------------

FAQ_TOPICS = {
    "driver-not-preinstalled": {
        "question": ("Is the graphics driver pre-installed on an Alibaba "
                     "Cloud GPU instance? Do I have to install it myself?"),
        "answer": ("Alibaba Cloud GPU instances do NOT ship with a "
                   "pre-installed NVIDIA driver by default. Supported "
                   "paths: (1) tick the automatic driver/CUDA installation "
                   "option when creating the instance, or (2) install the "
                   "driver manually afterwards following the official "
                   "GPU-instance documentation. vGPU / shared-GPU families "
                   "(vgn*/sgn*, GRID vWS) need the matching GRID driver, "
                   "not the bare-card data-center driver. The install "
                   "itself always runs on the customer side; this skill "
                   "only identifies the state and guides."),
    },
    "install-residue-breaks-env": {
        "question": ("My driver install failed halfway and now nvidia-smi "
                     "cannot communicate with the driver. What happened?"),
        "answer": ("A failed or half-finished install commonly leaves "
                   "kernel-module residue that breaks later attempts "
                   "(observed directly in tickets of this tier). Manual "
                   "order that worked in practice: (1) create a snapshot "
                   "of the system disk first, (2) purge the leftover "
                   "driver per the official reinstall steps, (3) reinstall "
                   "matching the OS version and GPU family, (4) reboot and "
                   "re-verify with nvidia-smi. Resetting the whole system "
                   "(re-initialize system disk / change OS) is destructive "
                   "and is guided manually, never automated."),
    },
    "script-environment-mismatch": {
        "question": ("The install script the support engineer sent failed "
                     "with strange errors (Select-String not found, "
                     "syntax error near 'fi')."),
        "answer": ("Real ticket pattern: the helper script was authored "
                   "for Windows PowerShell but executed in Linux Bash, "
                   "and additionally contained shell-syntax defects (spaces "
                   "around '=', missing 'fi'). Fix: never run a "
                   "PowerShell-authored script under Bash; use the "
                   "official Linux install path for the exact GPU family "
                   "and OS, and snapshot the disk before retrying so a "
                   "second failure leaves a clean rollback point."),
    },
    "cuda-vs-driver": {
        "question": ("What is the relationship between the CUDA version and "
                     "the NVIDIA driver? Which CUDA do I need to install?"),
        "answer": ("The CUDA toolkit version and the kernel driver are "
                   "separate: the driver bounds which CUDA runtimes can be "
                   "used (a newer CUDA framework needs a newer-or-equal "
                   "driver). The 'CUDA Version' printed in the nvidia-smi "
                   "header is the MAXIMUM CUDA runtime version the "
                   "installed driver supports -- it is not an installed "
                   "toolkit. 'CUDA driver version is insufficient for "
                   "CUDA runtime version' means: upgrade the driver, not "
                   "downgrade the workload. NVIDIA publishes the driver / "
                   "CUDA compatibility matrix; confirm against it before "
                   "promising a combination."),
    },
    "cpu-to-gpu-change": {
        "question": ("Can I change my existing CPU instance into a GPU "
                     "instance type?"),
        "answer": ("No. General-purpose compute families (u1, g*, c*, r* "
                   "etc.) cannot be changed into GPU instance families "
                   "(gn*/ebmgn*/vgn*/sgn*): the underlying hardware and "
                   "the billing model differ, so cross-family CPU-to-GPU "
                   "instance-type change is architecturally unsupported. "
                   "The supported route is to purchase a GPU instance and "
                   "migrate the workload/image (an image copy can carry "
                   "the system disk). Within the SAME GPU family, an "
                   "instance-type change IS supported when the target has "
                   "stock -- verify with --check-stock. Purchase, pricing "
                   "and quota remain customer/commercial-side processes."),
    },
    "gpu-or-not": {
        "question": "How do I find out whether my ECS instance has a GPU?",
        "answer": ("Two layers, both covered by this skill: (1) the cloud "
                   "side -- DescribeInstances + DescribeInstanceTypes give "
                   "the instance type family and its GPU amount/spec "
                   "(run with --instance-id); (2) the guest side -- whether "
                   "a driver sees the device at all, via the read-only "
                   "self-check checklist (--self-check-list) the customer "
                   "runs manually. A GPU-family instance with no driver is "
                   "the most common 'no GPU found' confusion."),
    },
    "nested-virtualization": {
        "question": ("Can I run a Linux virtual machine inside my ECS "
                     "instance (e.g. to run another OS / hypervisor)?"),
        "answer": ("No. Ordinary Alibaba Cloud ECS instances (including "
                   "GPU instances) do not support nested virtualization "
                   "-- running a hypervisor/VM-in-VM inside the guest is "
                   "unsupported. For lightweight second-hand use of an AI "
                   "coding/LLM API no GPU is needed at all: API calls run "
                   "server-side. Self-hosting a model is what requires a "
                   "GPU instance sized to the model."),
    },
    "gpu-vs-lightweight": {
        "question": ("Should I use an ECS GPU instance or a Simple "
                     "Application Server / local PC?"),
        "answer": ("Positioning per official docs: GPU ECS targets "
                   "training/inference, graphics and HPC workloads needing "
                   "dedicated accelerator cards and full instance control; "
                   "Simple Application Server targets low-cost, "
                   "packaged, low-maintenance web/app hosting and has no "
                   "GPU class. A model API integration needs no GPU on the "
                   "caller side. Detailed sizing/quotation is a "
                   "pre-sales/commercial process -- hand it off, while "
                   "spec parameters can be looked up here instantly."),
    },
    "stock-and-visibility": {
        "question": ("The GPU instance type shows no stock, or is not "
                     "visible in the console at all. Is it on sale?"),
        "answer": ("Two distinct states: (1) on sale but SOLD OUT in the "
                   "target region/zone (buy attempts return "
                   "OperationDenied.NoStock) -- availability is per region "
                   "and zone and can be checked read-only here with "
                   "--check-stock; try another zone/region or wait for "
                   "replenishment; (2) the family is gated per account "
                   "(some newer GPU families, e.g. certain ebmgn*, are "
                   "hidden until the account is allowlisted). "
                   "Allowlisting/whitelisting is an approval process "
                   "handled by humans, not by any API this skill can "
                   "call -- file the request through the console ticket "
                   "channel."),
    },
    "model-not-in-catalog": {
        "question": ("What are the exact specs of <some GPU model I heard "
                     "of>? The docs do not list it."),
        "answer": ("If a model name is not present in the public instance-"
                   "family specification tables and DescribeInstanceTypes "
                   "returns nothing for it, the only honest verdict is "
                   "'not found in the public catalog': it may be an "
                   "internal codename, an unreleased family, or a naming "
                   "confusion. Do NOT guess card counts, memory or "
                   "bandwidth for it. Route the final answer to a human "
                   "offline ticket -- matching what support engineers "
                   "actually did in tickets of this tier."),
    },
    "nvlink-vs-pcie": {
        "question": ("How do GPUs inside one instance talk to each other, "
                     "and what is the inter-instance network bandwidth?"),
        "answer": ("Three different numbers must never be mixed: (1) "
                   "intra-GPU memory bandwidth (e.g. V100 16GB HBM2, 900 "
                   "GB/s), (2) inter-GPU fabric inside one instance (e.g. "
                   "gn6v: 8x V100 over NVLink 2.0, 6 links, 300 GB/s total "
                   "per GPU; PCIe Gen3 x16 is ~32 GB/s bidirectional as a "
                   "fallback path), (3) inter-instance network (e.g. up to "
                   "~32-35 Gbit/s for gn6v-class -- the official family "
                   "table is authoritative; see "
                   "references/gpu-spec-lookup.md for the recorded ticket "
                   "inconsistency). MPI/NCCL tuning depends mainly on (2) "
                   "and (3). For stricter requirements look at RDMA-"
                   "capable super-computing cluster products."),
    },
    "boot-stuck-handoff": {
        "question": ("My GPU instance is stuck in 'Operating system "
                     "starting' for a long time. Is that a driver issue?"),
        "answer": ("An instance that never reaches the OS cannot have its "
                   "driver verified -- the boot problem is on a different "
                   "diagnosis axis: use instance-state-diagnosis in "
                   "alibabacloud-ecs-high-frequency-issues for the startup "
                   "issue itself. "
                   "The GPU relevance here is only contextual: an "
                   "OS/image that cannot load on the GPU hardware (and "
                   "errors such as 'bad swap file entry') are OS/boot-"
                   "layer symptoms; after the system is back, come back "
                   "to this skill to verify driver presence with the "
                   "self-check checklist. Force stop, system-disk "
                   "re-initialization and OS swap are destructive, "
                   "human-only steps (snapshot first)."),
    },
}

# ---------------------------------------------------------------------------
# Official documentation references (real URLs; collected from help-search
# hits and links actually quoted in this tier's tickets)
# ---------------------------------------------------------------------------

DOC_REFS = {
    "instance-families": (
        "ECS instance family selection (incl. GPU families)",
        "https://help.aliyun.com/zh/ecs/user-guide/overview-of-instance-families.md",
    ),
    "instance-naming": (
        "ECS instance specification naming and classification "
        "(x86 / ARM / GPU / bare metal)",
        "https://help.aliyun.com/zh/ecs/user-guide/instance-specification-naming-and-classification.md",
    ),
    "gpu-compute-vgpu": (
        "GPU compute-optimized and vGPU-accelerated instance families "
        "(gn6v V100 / NVLink parameters live here)",
        "https://help.aliyun.com/zh/ecs/user-guide/gpu-accelerated-compute-optimized-and-vgpu-accelerated-instance-families-1",
    ),
    "egs-gpu-compute": (
        "GPU cloud server - GPU compute-optimized instance families",
        "https://help.aliyun.com/zh/egs/gpu-accelerated-compute-optimized-instance-families",
    ),
    "why-gpu": (
        "GPU cloud server - why choose GPU servers",
        "https://help.aliyun.com/document_detail/163791.html",
    ),
    "egs-connect": (
        "GPU cloud server - connection methods overview",
        "https://help.aliyun.com/zh/egs/overview",
    ),
    "ecs-overview": (
        "Elastic Compute Service overview",
        "https://help.aliyun.com/zh/ecs/user-guide/what-is-ecs.md",
    ),
    "ecs-limitations": (
        "ECS limits and quotas",
        "https://help.aliyun.com/zh/ecs/user-guide/limitations.md",
    ),
    "snapshot-create": (
        "Create a snapshot",
        "https://help.aliyun.com/document_detail/25455.html",
    ),
    "snapshot-billing": (
        "Snapshot billing",
        "https://help.aliyun.com/document_detail/56159.html",
    ),
    "snapshot-delete": (
        "Delete a snapshot",
        "https://help.aliyun.com/document_detail/128131.html",
    ),
    "reinit-system-disk": (
        "Re-initialize a system disk (reset the operating system)",
        "https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-system-disk",
    ),
}

# ---------------------------------------------------------------------------
# Handoff routing (recognize-and-route, never diagnose here)
# ---------------------------------------------------------------------------

HANDOFF_ROUTING = [
    {
        "patterns": ["stuck", "operating system starting", "boot",
                     "cannot start", "starting for", "bad swap file entry"],
        "skill": "alibabacloud-ecs-high-frequency-issues: instance-state-diagnosis",
        "note": ("Instance lifecycle / boot axis. Keep only the GPU/OS "
                 "compatibility explanation and the post-recovery driver "
                 "check in this skill."),
    },
    {
        "patterns": ["disk expand", "partition not", "resize", "extend the "
                     "partition", "enlarge disk"],
        "skill": "alibabacloud-ecs-high-frequency-issues: disk-expand-diagnosis",
        "note": ("Disk expansion / partition axis; a GPU-typed instance id "
                 "does NOT make it a GPU symptom (literal-substring tier "
                 "pollution was proven by ticket 00057REAEC)."),
    },
    {
        "patterns": ["disk io", "io slow", "iops", "throughput slow"],
        "skill": "alibabacloud-ecs-disk-io-and-data-protection: disk-io-diagnosis",
        "note": "Disk performance axis.",
    },
    {
        "patterns": ["health inspection", "full check", "overall status"],
        "skill": "alibabacloud-ecs-health-inspection",
        "note": ("Broad instance health inspection overlaps with this tier; "
                 "keep GPU-specific driver/attribute/stock/parameter "
                 "symptoms here, general health there."),
    },
]

# Destructive-operation manual guidance (category D): these are NEVER
# executed or scripted by this skill -- only official docs + risk notice.
DESTRUCTIVE_MANUAL_NOTES = [
    ("Force stop / stop the instance", "console operation; unsaved data "
     "in RAM is lost; billing state changes."),
    ("Re-initialize the system disk / change the operating system",
     "WIPES the system disk. Official steps: "
     + DOC_REFS["reinit-system-disk"][1]
     + " . MUST snapshot the system disk (and data disks) first: "
     + DOC_REFS["snapshot-create"][1]
     + " ; snapshots bill: " + DOC_REFS["snapshot-billing"][1]
     + " ; delete them when done: " + DOC_REFS["snapshot-delete"][1]
     + " . Exception observed in tickets: a freshly created instance with "
     "no data written can skip the snapshot."),
    ("Driver install / reinstall / purge", "mutates the guest "
     "environment; snapshot first; always from the official doc for the "
     "exact family + OS; this skill never runs it."),
    ("Deleting instances, disks or snapshots", "irreversible unless a "
     "snapshot exists; human console action."),
]
