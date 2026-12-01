# Symptom map -- customer wording to cause, action and handoff

Customers report *symptoms* and console wording, not root causes. Match on the
left column, run the checks in the middle, and hand off on the right. Console
strings below are what the customer sees; do not treat them as OpenAPI error
codes.

| Customer symptom / console wording | Likely cause | Skill action (read-only queries) | Hand off if... |
|---|---|---|---|
| "Can't find the Replace Operating System / Change OS entry" | Console region selector is on a different region than the instance | `DescribeInstances` to get the REAL region and report the direct console path; instance + entry both "disappear" under the wrong region | the instance genuinely exists in the reported region and the entry is still absent -> re-check OS-type policy (row below) |
| "It only lists the same kind of OS / cannot switch Windows<->Linux" | Cross OS-type replacement not allowed for existing instances (low confidence, see `replace-constraints.md` #1) | report current `OSType` vs target and state the policy WITH its source | customer wants a definitive product ruling -> confirm against the official replace-OS doc |
| "All the images have no desktop / can't find the graphical edition" | Instance memory < 2 GiB hides graphical Windows images | `DescribeInstances` memory vs 2048 MiB; `DescribeImages` name recognition | memory is fine but the image still absent -> wrong region / spec gating |
| "The shared image I received is not selectable" | Shared image lives in a different region | `DescribeImages` (`ImageOwnerAlias`, region) | confirmed cross-region -> guide image copy (manual, `copy-an-image` doc) |
| "GPU image / nvidia-smi fails after switching" | Driver x spec x OS incompatibility | flag as spec/OS compatibility (low confidence, do not enumerate a matrix) | deep driver work -> human / product channel |
| "It says the instance must be stopped / greyed out" | Replacement needs the Stopped state | report authoritative status via `DescribeInstanceStatus` | - (stopping is a manual customer action; never stop here) |
| "I don't get the SMS verification code" | Account-security channel, unrelated to the instance | state it is account-side; offer the OpenAPI-portal self-service path as guidance only | phone re-binding / channel repair -> account-security human channel; never collect credentials |
| "After replacing, the instance shows 'cannot be operated'" | Console state lag after replacement | `DescribeInstances` + `DescribeInstanceStatus`; trust the API and refresh | it stays in Starting/Stopping a long time -> `alibabacloud-ecs-instance-state-diagnosis` |
| "After the change I cannot connect (SSH/RDP)" | Security group / firewall / remote service / arrears | first-screen chain: is it Running? public IP + bandwidth? bound security group 22/3389? | security-group / OS firewall / RDP service specifics -> connectivity diagnosis or human channel; guest firewalls/services are outside the manual read-only inventory |
| "Renewal price jumped after switching OS / upgrade" | Campaign-price eligibility re-checked | disclose the campaign-price risk factually | actual price appeal / refund / unsubscription -> commercial human channel |
| "Will I lose my IP / ICP filing?" | Misunderstanding | clarify: OS replacement does not change the public IP | customer wants to CHANGE the IP -> EIP conversion (irreversible, financial risk) -> human channel, out of scope |
| "Reinstalled but still slow / laggy / unreachable" (no replacement intent) | Root cause is outside replacement | do not re-run replacement checks; route by symptom | disk expand -> `alibabacloud-ecs-disk-expand-diagnosis`; IO/hang -> `alibabacloud-ecs-disk-io-diagnosis`; state -> `alibabacloud-ecs-instance-state-diagnosis` |
| Cloud desktop / lightweight-application-server "change image" | Different product | state the ECS scope boundary | -> the respective product's support channel |

## Determination order in the entry script
1. Locate the instance (`DescribeInstances`, region sweep if not supplied).
2. Read the authoritative status (`DescribeInstanceStatus`).
3. If a target image/OS is named, check its visibility in that region/spec
   (`DescribeImages`).
4. Get a feasibility signal (`DescribeAvailableResource`) -- supports, never
   alone asserts, a denial.
5. Assemble verdict + risk checklist + manual steps; this skill performs no
   write at all, so a mutating operation is never offered here -- only the
   customer's own console steps.

## Permission-denied wording
On a denied query, name the missing action and cite `ram-policies.md`. Use only
`NoPermission` / `ImplicitDeny` in text; never echo a raw upstream denial token.
