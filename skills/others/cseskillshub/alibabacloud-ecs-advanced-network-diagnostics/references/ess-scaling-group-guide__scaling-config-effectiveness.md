# M5 - Scaling Configuration Field Effectiveness

Use this module when the customer edited a scaling configuration and the change
"did not apply": hostname, instance name, bandwidth, user-data /
initialization script, image, instance type, security group or disk size.

## 1. The one rule that explains most of these tickets

**A scaling configuration is a launch template.** Editing it changes what
future launches look like. It does not touch instances that already exist.

Consequences to state explicitly:

- Instances already in the group keep every value they were launched with.
- A change becomes visible only on an instance created by a **later**
  activity.
- The only way to land a change on current members is to replace them - scale
  new ones in, then remove the old ones. That is a customer-executed change
  with a capacity impact, and must be delivered with impact, rollback and
  re-verification.
- If several configurations exist for one group, only the **active** one is
  used by later activities. An edit to an inactive configuration changes
  nothing at all - check which one is active before anything else.

## 2. Field matrix

| Field | Applies to later launches only | What this skill can read | What only the customer can read |
|---|---|---|---|
| Hostname | Yes | Nothing - the value lives in the configuration and in the guest | The real hostname inside the guest (`hostname`, `hostnamectl`); the stored field in the console |
| Instance name | Yes | The instance name of existing members via `--instance-facts` | The stored field in the console |
| Image id | Yes | The image id actually attached to each member | Whether that image is published in the region and supports the type (see [scaling-activity-failures.md](scaling-activity-failures.md)) |
| Instance type | Yes | The type of each existing member | The stored field; capacity per zone via `--stock-check` |
| Bandwidth / billing method for bandwidth | Yes | Nothing | The stored field; the per-instance value on the instance detail page |
| Security groups | Yes | The security group ids actually bound to each member | Which security group the configuration references, and which one the group uses by default |
| System disk category and size | Yes | Nothing | The stored field; the image's minimum size |
| User-data / initialization script | Yes | Nothing | Whether the script ran and what it printed - only if the script itself wrote a log |

Two fields behave differently from each other and are often confused:
**instance name** and **hostname**. They are separate fields with separate
rules, and it is entirely possible for one to take effect while the other does
not. When a customer reports "the name changed but the hostname did not",
treat them as two independent questions, not as one bug.

**Naming rules (to verify).** The authoritative naming-rule constraints for the
hostname field were not confirmed against a primary document during this
build. Do not recite a remembered rule. Instead, point the customer at the
input validation the console shows while editing the field, and at the
auto-generated values on instances the group already launched, and compare the
two. Label any statement about the rule as unverified.

## 3. "The configuration cannot be found"

When a configuration id (or a group id) supplied by the customer cannot be
located, the honest reading is a **visibility-scope question**, not a deletion:

1. Confirm the region - configurations and groups are regional objects, and a
   search in the wrong region returns nothing.
2. Confirm the account - the credential in use sees only its own account (or
   the assumed-role target account).
3. Confirm the resource-group / console view filter - a filtered view hides
   objects that exist.
4. Ask the customer to open the object in their own console and report the id
   shown there, plus one instance id the group launched.

Never state or imply that the object was deleted, and never infer a naming-rule
violation as the cause without evidence. This build has no verified read for
configuration objects, so the skill cannot settle the question itself - it can
only narrow it and say what it did check.

## 4. User-data observability

An initialization script leaves no trace unless the script creates one.

- Instruct the customer to redirect script output to a file inside the script
  itself (standard output and standard error both), so a later launch produces
  evidence.
- Until that exists, "the script did not run" and "the script ran and produced
  nothing" are indistinguishable - say so rather than choosing one.
- Reading that file requires going into the guest: customer self-check only
  (see [unhealthy-instance.md](unhealthy-instance.md) section 4). This skill
  has no in-guest channel.
- If the script itself installs agents or collectors, that is the mechanism by
  which a scaled-out instance gets them; if the image already contains them,
  the script is redundant. Compare the image id of members with
  `--instance-facts --image-id <m-...>` to see whether the group is even
  launching from one image.

## 5. Re-verification

1. Confirm which configuration is active for the group (customer console read).
2. Trigger exactly one new activity.
3. Inspect **only the newly launched instance** - existing members prove
   nothing about the edit.
4. Re-run the fact read on the new id and compare with a pre-edit member:

   ```bash
   python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> --instance-facts \
       --instances <new-id>,<old-id>
   ```

5. For guest-visible fields (hostname, script effects), the customer pastes
   the self-check output back; until then the conclusion stays open and is
   labelled as such.

## 6. Limits to declare

- Configuration objects and their stored field values are **not** read by this
  build; they are customer-supplied console values.
- The real hostname, the real bandwidth value in force, and any script output
  are guest facts: customer self-check or handoff, never a skill finding.
- Whether replacing members is safe for the workload (capacity during
  replacement, connection draining) is the customer's decision; give the
  impact, rollback and re-verification, not a promise.
