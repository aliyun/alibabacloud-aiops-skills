# M7 - Handoff Boundaries and Neighbouring Scenarios

This module exists so the skill stops at the right place. Every row gives: the
recognition test (what the customer actually says), how far this skill goes,
and where the rest belongs.

## 1. The four-part handoff sentence (use verbatim in structure)

1. **Boundary:** "This part is not an Auto Scaling scaling-group question; it
   belongs to `<scenario or product>`."
2. **Confirmed facts:** "What I have confirmed from read-only cloud data is:
   `<list, each item with the region and account view it was read in>`."
3. **Destination and inputs:** "Please continue with `<scenario>`; prepare
   `<instance ids / group id / region / time window / error text verbatim>`."
4. **Preservation first:** "Before switching, please `<preserve the scene:
   set the instance to Standby so it is not recycled; keep the failed activity
   id; redirect your script output to a file>`."

Never hand off without part 2 - the customer should not have to re-explain
what was already established, and the receiving scenario should not re-read
what was already read.

## 2. Neighbour table

| Neighbouring scenario | Recognition test | This skill goes up to | Hand off |
|---|---|---|---|
| Resource bottleneck diagnosis (CPU / memory / load) | The complaint is a hot CPU, high load or lag **without** a scaling-group context, or the group demonstrably scaled out and one box is still hot | Confirm whether the group scaled as expected and whether the new instances share the load | Process-level attribution inside the guest |
| Instance spec change and purchase feasibility | The complaint is one instance's spec up or down, an unavailable type, or a stock problem outside a scaling activity | Interpret the capacity (`NoStock` family) and image / type / region facts a scaling activity returned | Single-instance spec change paths, purchase and pricing |
| Monitoring metric and alarm configuration | The complaint is missing monitoring data, an alarm that never fired, or how to clear a compliance alarm | Explain why a scaled-out instance may have no agent (image did not carry it, initialization script did not install it) and read the members' image ids | Agent installation, metric configuration, alarm rules |
| Cloud assistant agent scenario | The complaint is the assistant agent offline, a command that failed, or password-free connection unavailable | List "the assistant agent is not installed or not running" as one **customer self-check** item, never as a diagnosis | Agent diagnosis and repair |
| Login diagnosis / credential and key-pair repair | The complaint is that a login fails, or a password or key does not work | Decide whether the management-plane state alone already explains a certain login failure (instance missing, not `Running`) | Credential, protocol and firewall layers |
| Instance start / stop state anomaly | A launched instance stays non-`Running` or "starting" for a long time | Report the management-plane status and whether the activity succeeded | The instance state machine itself |
| Boot and filesystem repair | Boot never completes (bootloader or filesystem errors) | Give the customer VNC self-check list and ask for the pasted output | The repair |
| Custom image creation and usage | The complaint is about making or using a custom image as a source | Read the image id actually attached to instances and whether members share it | Image creation practice and provenance |
| Access control layering (security group / firewall / web application firewall) | The complaint is which rules to open, or a rule that does not take effect | Identify that a loose rule sits on a security group **referenced by the scaling configuration**, and that editing it affects later launches only | Rule design and the compliance remediation set |
| Bandwidth change and bandwidth billing | The complaint is an instance's bandwidth value, saturation or throttling | Explain that bandwidth lives in the scaling configuration and is inherited by later launches only | Value changes, billing method, saturation diagnosis |
| Cross-product integration and API usage | The complaint is generic OpenAPI or SDK usage, request-id lookup, endpoints | Scaling-activity observability stays **here**: activity result versus request acceptance, produced instance ids, endpoint and region discovery, and the absence of a dry-run on the add-existing-instances call | Everything else about API usage |
| Load balancer health check and backend configuration | Health check failing, backend port or protocol wrong, weight tuning, listener certificates | Confirm the group-to-listener association question and the ECS-side facts of the backends | Health-check attribution. Named sibling skill: `alibabacloud-lb-healthcheck` |
| Public IP and elastic IP management | The customer wants one elastic IP address shared by several instances as an entry point | State the single fact that an elastic IP address does not distribute traffic | Binding and entry-point design |

## 3. Other products' mechanisms that get mistaken for scaling groups

Say the boundary in one sentence and stop; do not diagnose the other product.

| Mistaken belief | One-sentence boundary |
|---|---|
| A database instance should scale on a schedule "like the scaling group does" | Scheduled scaling of a database instance is that database product's own feature and has its own instance-form prerequisites; it is a different mechanism from an ECS scaling group |
| A log service collector should follow the group's members automatically | Agents and collectors on a new instance come from the image or from the scaling configuration's initialization script; whether a log service machine group adapts to fluctuating members is that product's question (**to verify** in this build, so hand it over rather than answering) |
| An elastic IP address can balance traffic across instances | It cannot; that is load balancer functionality |
| Auto Scaling can raise one instance's CPU or memory when a metric crosses a threshold | Auto Scaling changes the **number** of instances in a group. It never changes the spec of a running instance. A metric-triggered rule adds or removes instances; a spec change is a different scenario |
| A subscription (prepaid) instance cannot join a scaling group | It can; no conversion to pay-as-you-go is needed first. Adding it is a customer-executed console or OpenAPI action, and health-check treatment afterwards is what to verify |

## 4. Requests that belong to no ECS scenario (keyword noise)

These reach this tier through keyword overlap only. Recognise them, say so in
one sentence, and do not investigate:

- Application runtime or language-version compatibility errors inside the
  guest (a missing runtime function, a version manager or container producing a
  different runtime than expected).
- Application-level service discovery and port listening problems unrelated to
  scaling (a name that does not resolve across private networks, a service
  port that is not listening while another one is).
- Third-party port-forwarding or tunnel tools dropping connections.

For all three: state that no scaling-group mechanism is involved, list what
this skill confirmed from read-only cloud data (usually just that the instance
exists and is `Running`), and direct the customer to the application owner or
the relevant product channel.

## 5. In-scope clarifications that must NOT be handed off

- The two-state rule: an accepted request is not a successful activity
  ([scaling-activity-failures.md](scaling-activity-failures.md)).
- The layered order for an unusable instance, and scene preservation before
  reproduction ([unhealthy-instance.md](unhealthy-instance.md)).
- The two timeout layers behind a lifecycle hook wait
  ([lifecycle-hooks.md](lifecycle-hooks.md)).
- Template semantics: configuration edits reach later launches only
  ([scaling-config-effectiveness.md](scaling-config-effectiveness.md)).
- The group-to-listener association question, the loopback trap and the elastic
  IP capability boundary
  ([slb-and-scaling.md](slb-and-scaling.md)).

## 6. Commercial and approval topics

Price comparison between instance types, billing-form conversion, order
placement, quota approval, discount, invoice, refund and filing topics: give
the boundary statement, the console entry and the material the customer will
need, then stop. This skill never quotes a price, never places or changes an
order, and never submits anything on the customer's behalf.

## 7. Limits to declare in every handoff

- The receiving scenario will need the region, the account view and the exact
  time window; hand them over explicitly.
- Any fact listed in part 2 of the handoff sentence must come from a value the
  scripts actually returned, with the region and account view stated. Facts the
  customer supplied are labelled customer-supplied.
- This skill obtained no guest-level evidence, so nothing about the operating
  system, processes, agents, scripts or application state may appear in part 2
  as a confirmed fact.
