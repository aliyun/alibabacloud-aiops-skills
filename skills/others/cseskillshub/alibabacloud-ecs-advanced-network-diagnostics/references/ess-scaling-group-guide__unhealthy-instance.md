# M3 - Instance Launched by a Group but Unusable, or Released Again

Use this module when the customer says an instance the scaling group created
never became usable (no metrics, no login, no processes, stuck for many
minutes), or when the instance disappeared again on its own.

## 1. The layered order (mandatory, never reordered)

| Layer | Question | Read by |
|---|---|---|
| 1 - existence | Does the instance id exist in the region, account and resource-group view of the credential in use? | This skill (`--instance-facts`) |
| 2 - management plane | Is the instance `Running`? This is the platform's policy state, **not** proof the guest operating system booted | This skill (`--instance-facts`, cross-checked with the status read) |
| 3 - activity result | Did the scaling activity that produced it actually succeed? | Customer reads the activity list; see [scaling-activity-failures.md](scaling-activity-failures.md) |
| 4 - guest reality | Did the operating system boot? Are agents running? What did the initialization script do? What is the real hostname? | **Nobody in this skill.** Customer self-check, or a named handoff |

### Why the order is fixed

Real tickets on this tier produced two contradictory human conclusions about
the same instance. One concluded that the monitoring agent and the assistant
agent were simply not installed; the other established that the operating
system never booted, which made "agent offline" and "cannot log in" downstream
symptoms rather than causes. The second reading is the correct order of
evidence: an agent cannot report from an operating system that is not running.

So: report layers 1 and 2 first, always. Only when both are clean may layer-4
hypotheses be mentioned, and then only as customer self-check items - never as
a conclusion of this skill.

## 2. Degradation rules (fixed behaviour)

1. **Layer 1 or 2 already explains it** (instance missing, or non-`Running`,
   or the activity failed): give the cloud-side conclusion plus the
   re-verification path. Do **not** ask the customer for any guest self-check;
   it cannot add information.
2. **Layers 1 and 2 are clean but the symptom lives inside the guest:** this
   skill stops concluding. Output the customer self-check list (section 4)
   plus the named handoff (section 6), and label the report: *"guest facts
   were not obtained by this skill; every guest statement below is
   customer-reported or a candidate to verify."*
3. **A group or configuration id cannot be found in the current view:** never
   infer that it was deleted. Ask the customer to confirm the region, the
   account and the resource-group view, and state that all reads are limited
   to that view.

## 3. Scene preservation comes before investigation

An instance the group considers unhealthy can be recycled automatically, which
destroys the evidence mid-investigation. When the branch is "reproduce and
find out why", give this step **first**, before any diagnostic instruction.

**Customer-executed console action (write-nature, reversible):** in the Auto
Scaling console open the scaling group, go to the instance-management page,
and set the affected instance to the **Standby** state.

Deliver it in three parts, always:

- **Impact:** while in Standby the instance no longer serves business traffic,
  and health checks no longer recycle it. Both effects must be stated - the
  customer needs to know the instance is out of rotation as well as safe from
  release.
- **Rollback:** set it back to In Service when the investigation ends, or
  remove it from the group deliberately if it is broken beyond repair.
- **Re-verification:** the instance state on the group's instance list changes
  to Standby, and it stays present across the next health-check cycle.

This skill never performs the state change and never claims it happened.

Reproduction guidance: launch additional instances from the same image and
same configuration. If some come up healthy and others do not, compare their
ids side by side with one `--instance-facts` call - a split result inside one
image points at the image or at the host the image was made from, not at the
group's configuration.

## 4. Customer self-check list (layer 4; the customer runs these)

Issue this list only when layers 1 and 2 are clean. State plainly that the
customer connects through the console VNC session themselves - this skill has
no in-guest channel and never connects for anyone.

1. **Boot sanity:** `uptime`, `systemctl is-system-running`, and the tail of
   the kernel message buffer (`dmesg | tail -n 100`), looking for filesystem
   or bootloader errors.
2. **Agent reality:** the monitoring agent's service status inside the guest,
   and the assistant agent's status page in the ECS console. An agent showing
   offline is frequently a downstream effect of the operating system not being
   up - which is exactly why layer 2 was checked first.
3. **Hostname actual value:** `hostname` and `hostnamectl`, compared against
   the hostname field of the scaling configuration (see
   [scaling-config-effectiveness.md](scaling-config-effectiveness.md)).
4. **Initialization script evidence:** a user-data script only leaves evidence
   if it wrote its output somewhere. Check the log path the customer's own
   script redirected to; if there is none, add an explicit redirect for future
   launches, because absence of a log is not evidence of absence of execution.
5. **Paste the outputs back** before any deeper conclusion is drawn.

## 5. Source-image suspicion

When instances launched from one image differ from each other, or when boot
never completes, the source image becomes a candidate: an image made from a
machine that was not shut down cleanly can produce instances that never boot.
This is a **candidate**, not a finding of this skill - proving it requires
guest-level and image-provenance evidence the skill does not collect.

What this skill can contribute: the image id actually attached to each
instance, and whether healthy and broken members share it.

Handoff for the boot-level cause: the boot / filesystem repair scenario, and
the custom-image creation scenario for the image provenance question.

## 6. Handoff targets from this module

| Established fact | Hand off to |
|---|---|
| Instance exists but the operating system never booted (bootloader / filesystem) | Boot and filesystem repair scenario |
| Instance is `Running` but login fails at the credential or protocol layer | Login diagnosis scenario, and the credential / key-pair repair scenario |
| Assistant agent offline while the guest is up | Cloud assistant agent scenario |
| Monitoring shows no data while the guest is up | Monitoring metric and alarm configuration scenario |
| The image itself is suspect | Custom image creation and usage scenario |
| A single instance is hot on CPU or memory while siblings are idle | Resource bottleneck diagnosis scenario |

Use the four-part handoff sentence in
[handoff-boundaries.md](handoff-boundaries.md).

## 7. What this skill cannot prove (declare it)

- Whether the monitoring agent or the assistant agent is actually installed or
  running inside the guest.
- Whether processes exist, what the load is, or whether the application
  started.
- Why a login attempt failed at the credential, protocol or firewall layer.
- Whether the initialization script ran, or what it printed.
- The real hostname value inside the guest.
- Whether the source machine of an image was shut down cleanly.
- Whether an application really stopped accepting work before an instance was
  released (see [lifecycle-hooks.md](lifecycle-hooks.md)).

Every one of these is a customer self-check item or a handoff, and must be
labelled as such in the report.

## 8. Run order

```bash
# 1. Layered facts for the affected instances (and a healthy sibling if any)
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> --instance-facts \
    --instances <i-broken,i-healthy> [--image-id <m-...>]

# 2. Embedded guidance for this scenario
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --guidance --symptom instance-unavailable
```

Then: layered findings, scene preservation (if reproduction is needed), the
customer self-check list (only if layers 1 and 2 are clean), the handoff
target, and the re-verification read.
