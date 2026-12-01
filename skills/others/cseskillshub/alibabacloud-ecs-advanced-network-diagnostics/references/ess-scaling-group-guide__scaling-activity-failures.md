# M2 - Scaling Activity Failures: Why a Group Created Nothing

Use this module when the customer says the scaling group is enabled but no
instance appeared, when a scaling activity is marked failed, or when an
activity id was returned and the customer does not know what happened next.

## 1. The two-state rule (state this first, every time)

An OpenAPI request or a console action being **accepted** is not the same as a
scaling activity **succeeding**. Two independent states exist:

| State | What it proves | Where the customer reads it |
|---|---|---|
| Request accepted | The platform took the request and created an activity record; an activity id was returned | The API response, or the moment the console stops showing an error |
| Activity result | Whether instances were actually launched, added or removed, and if not, why | The scaling group's activity list in the Auto Scaling console, and the activity detail page for one activity id |

Customers routinely stop at the first state. Always ask for (or point them to)
the second. The activity detail is where the produced or removed instance ids
and the failure reason appear; this skill does **not** read activity objects,
so the customer reads that page and reports it back.

## 2. Failure classification

Read the activity's error text **verbatim** and classify it. Never complete a
partial code from memory and never translate it into a different code.

| Class | Typical signal in the activity | First check | Fix owner |
|---|---|---|---|
| Capacity | `NoStock` (see section 3) | Capacity snapshot per zone for the configured type | Customer: change type, add zones |
| Image / type / zone compatibility | Image reported as not existing, or type rejected for the image | Is the image published in this region? Does the image support this instance type? | Customer: pick a published image or a supported type |
| Disk sizing | `InvalidSystemDiskSize.LessThanImageSize` (see section 3) | System disk size in the scaling configuration versus the image size | Customer: raise the system disk size |
| Quota | Quota-exceeded text naming a resource | Account quota for instances, vCPUs, security groups, elastic IPs | Customer: raise the quota or shrink the desired count |
| Parameter rejection | A validation message naming one field | That field in the scaling configuration | Customer: correct the field |
| Instance came up then went away | Activity succeeded, instance later missing | [unhealthy-instance.md](unhealthy-instance.md) - health check recycling | Customer: preserve the scene, then investigate |

## 3. Error literals with evidence (the only ones interpreted here)

### `NoStock`

- **Meaning:** the requested instance type has no sellable capacity in the
  target zone at that moment.
- **Read it back:** run the capacity mode of the entry script and compare
  zones and types:

  ```bash
  python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> --stock-check \
      --instance-type <type> [--zone <zone>] [--charge-type PostPaid|PrePaid]
  ```

  The script prints one verdict per zone plus the raw `Status` and
  `StatusCategory` values it read. Relay the raw values next to the verdict;
  if the script could not map them, say so and echo the fields instead of
  inventing a meaning.
- **Customer-executed fixes:** list more instance types in the scaling
  configuration, list more zones (multi-zone balancing), or switch to a type
  family with capacity. All are configuration edits the customer performs.
- **Exact code string:** whether the full literal carries a prefix is carried
  by the activity's own error text. Read it from there; do not assert a
  prefixed form that this build did not verify.

### `InvalidSystemDiskSize.LessThanImageSize`

- **Meaning:** the requested system disk is smaller than the image requires.
- **Context caveat to state out loud:** this literal was observed on an
  instance-creation request rather than on a scaling activity record. Confirm
  with the customer which call actually produced it before attributing it to
  the scaling group.
- **Customer-executed fix:** raise the system disk size in the scaling
  configuration to at least the image size, then trigger one new activity and
  re-read the result.

### Auth failures

Report `NoPermission` or `ImplicitDeny` exactly as returned, name the missing
action, and point to [ram-policies.md](ram-policies.md). Never replace the
returned literal with another word.

### Anything else

Relay the returned text verbatim and classify it by section 2. This build has
no verified literal for hook timeouts, health-check recycling or activity
sub-codes, so none is asserted here.

## 4. Image and instance-type compatibility

Two independent facts cause "the image does not exist" style failures:

1. **Regional publication.** A public image is published per region. An image
   id that resolves in one region can be reported as nonexistent in another.
   Confirm the image id belongs to the region the scaling group creates in.
2. **Image-to-type support.** Images and instance types have a support
   relation; not every image supports every type. The customer can query which
   types an image supports in the OpenAPI portal (ECS product, image support
   query) before changing the scaling configuration.

What this skill can read for the customer: the image id actually attached to
existing instances (`--instance-facts --instances ...`), and whether all
members of the group share one image (`--image-id <m-...>`). Comparing a
healthy sibling against a broken one is the fastest way to isolate an image
problem from a group problem.

## 5. Adding existing instances to a group (customer-executed)

Auto Scaling provides an add-existing-instances call and the console has the
same action. Two facts to state when the customer asks about it:

- This skill never invokes it; it is a customer action under the customer's
  own credential.
- That call has **no** dry-run parameter, so parameter correctness cannot be
  pre-validated by the call itself. Validate by reading back: after the call,
  the activity list shows whether the instances were really added.

Subscription (prepaid) instances can be added to a scaling group; they do not
have to be converted to pay-as-you-go first. See
[scaling-config-effectiveness.md](scaling-config-effectiveness.md) for how
health checks and billing form interact once the instance is a member.

## 6. Re-verification (always end with this)

1. The customer applies one configuration change.
2. The customer triggers exactly one new activity (manually, or by adjusting
   the desired count).
3. Re-read the activity result for that activity id.
4. Re-run the same entry-script command on the produced instance ids:

   ```bash
   python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> --instance-facts \
       --instances <new-ids>
   ```

5. Compare against the previous run. Identical failure means the changed field
   was not the cause; say so instead of proposing a new guess.

## 7. Limits to declare in the report

- Capacity readings are a **snapshot at query time**; they do not promise
  availability at the moment a later activity executes.
- Which instance type is cheaper, and whether a private pool or capacity
  reservation is worth buying, are purchasing decisions: state the boundary
  and give the console entry, never a recommendation with a price.
- Activity objects, hook configuration and in-group health status are **not**
  read by this build; present them as customer-read console values and label
  them as such.
- An empty capacity result is not proof of a block: echo the raw response
  before concluding.
