# Handoff Matrix (Adjacent Symptoms -> Criteria -> Destination)

This skill only performs crash/downtime log forensics for ECS instances.
When the customer's symptom belongs to an adjacent problem class, the entry
script prints a HANDOFF signal (from `HANDOFF_SIGNALS` embedded in
`scripts/axes/crash_log_forensics/_constants.py`); apply the criteria below, transfer the case WITH
the read-only facts already checked, and stop diagnosing here. A HANDOFF
signal never hard-blocks the read-only checks already running — a crashed
instance may legitimately also show adjacent symptoms.

Destination naming: only `alibabacloud-ecs-performance-and-crash-diagnosis: unexpected-reboot-diagnosis` is a
verified existing skill name (from this tier's online-dedup result). The
other destinations are descriptive category names pending confirmation
against the batch skill list; name the actual target skill when the list is
confirmed.

## Matrix

| Adjacent symptom (customer wording / signals) | Transfer criteria | Destination |
|---|---|---|
| "Why did my instance reboot" with no log/dump forensics angle | Entry-point question about reboot causes; the customer is not asking for log/dump analysis | `alibabacloud-ecs-performance-and-crash-diagnosis: unexpected-reboot-diagnosis` (the general reboot/crash diagnosis entry point) |
| Boot damage / repair: fsck, rescue mode, GRUB recovery, boot loop, root fs stuck read-only and needing repair | The needed action is an in-guest repair (high-risk write), not log interpretation | System boot / filesystem repair flow (customer-executed with snapshot first, or the authorized on-machine support path). This skill keeps only the log-reading part (e.g. `errors=remount-ro`, `Run /init as init process`) |
| Network interruption: cannot ping/reach/connect, health-check timeouts, packet loss, inbound failures while the instance never rebooted | No crash/reboot evidence; the symptom lives at the network layer | Network-quality / VPC connectivity diagnosis skill. Before transfer, run the two verification questions below |
| Public bandwidth saturated during traffic spikes; "database crashed" under high concurrency | Monitoring shows bandwidth/traffic saturation; database instances themselves are healthy | Network bandwidth diagnosis skill (a ticket in this tier traced a reported "database crash" to saturated ECS public bandwidth) |
| Website 404/502/504, bad gateway, site configuration | OS and instance show no crash/reboot evidence; the failure is at the web-application layer | Website inaccessible / slow (layered) diagnosis skill |
| Disk capacity: no space left, disk full, usage suddenly dropped | The symptom is space/cleanup behavior, not a crash | Disk capacity and inode governance skill |
| Intrusion / attack: CC attack, DDoS, malicious IPs, brute force, security-component suspicion | Attribution points to intrusion or security components | Host-intrusion cleanup / cloud security center skill. Note: this skill cannot verify security-component version pushes or kernel-module compatibility — say so honestly and transfer |
| Non-ECS product form: Lightweight Application Server, Web hosting | The verified ECS read-only contract cannot see the instance at all | That product line's own diagnosis channel / support ticket. NEVER apply ECS conclusions to non-ECS products |
| Real-time resource-bottleneck tuning: sustained high CPU/load/IO without a crash | The ask is performance tuning, not post-crash forensics | Resource-bottleneck / disk-IO performance diagnosis skill. This skill keeps only the "was resource exhaustion present in the crash log" reading (OOM, hung task) |

## Two verification questions before a network handoff

From this tier's ticket evidence (periodic inbound failure that turned out to
be the customer's local network): before transferring a network symptom, ask
the customer to check —

1. When the public endpoint is unreachable, does access from a DIFFERENT
   network path (another ISP/region/client) succeed?
2. Do the site/business logs show OTHER visitors accessing normally during
   the same window?

If either is yes, the instance side is likely fine and the symptom is
path-local; include both answers in the handoff together with the read-only
facts (instance visible, running, no reboot evidence provided).

## What to attach to every handoff

- The cloud facts already verified (visibility, running state, OS type) and
  their query scope (credential account + region).
- Any log-text verdicts with their cited evidence lines and confidence
  labels.
- The evidence-gap checklist already given to the customer (so the receiving
  flow does not re-ask).
- The explicit statement that this skill is read-only, changed nothing, and
  executed nothing inside any instance.
