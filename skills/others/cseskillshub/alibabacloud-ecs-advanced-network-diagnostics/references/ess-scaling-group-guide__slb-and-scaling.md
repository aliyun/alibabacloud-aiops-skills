# M6 - Load Balancer Integration and Traffic Entry

Use this module when the customer says the group did scale out but the new
instances "are not being used", the origin machine is still hot, or traffic
never reaches the new members.

## 1. The mechanism in one paragraph

Auto Scaling creates and removes **instances**. It does not route traffic. A
newly launched instance receives customer traffic only if the scaling group is
associated with a load balancer listener or server group, and only after the
instance passes that listener's health check on the configured backend port.
Until both are true, the group can be scaling perfectly while the workload
still sits on the original machine.

## 2. What to check, in order

| # | Check | Who reads it |
|---|---|---|
| 1 | Is the scaling group associated with a listener / server group at all? | Customer, in the Auto Scaling console (group detail, load balancer association). This build does not read group objects |
| 2 | Do the launched instances actually exist and are they `Running`? | This skill: `--instance-facts --instances <ids>` |
| 3 | Are the new instances present in the listener's backend server list? | Customer, in the load balancer console |
| 4 | Is each backend's health check state normal on the configured backend port? | Customer, in the load balancer console - and a **handoff** when it is not (section 5) |
| 5 | Does the application inside the new instance actually listen on that port? | Customer self-check inside the guest (see [unhealthy-instance.md](unhealthy-instance.md) section 4) |
| 6 | Does the application reach shared state (database, cache) from a new instance? | Customer self-check; see section 4 |

## 3. Self-hosted reverse proxy in front of the group

A self-hosted reverse proxy (for example a hand-maintained Nginx upstream
list) does **not** learn about new backends automatically. Somebody has to add
each new instance address to the upstream configuration and reload it, and
remove it again on scale-in - which is exactly the manual work Auto Scaling is
meant to remove.

State the trade-off without selling anything:

- Keeping a managed load balancer in front of the group is what makes scaling
  effective without a manual backend list, because the association is what
  Auto Scaling adds new instances to.
- Keeping a self-hosted proxy means the customer owns backend-list
  maintenance; automation then requires their own tooling to update and reload
  that list on every scaling event.
- A hybrid (managed load balancer in front, self-hosted proxy behind it) is
  legitimate; the backend-list problem simply moves to the second tier.

Bandwidth fields belong to the **scaling configuration**, so they are set once
there and inherited by later launches only - see
[scaling-config-effectiveness.md](scaling-config-effectiveness.md). Changing
bandwidth on one running instance changes nothing about the next one the group
launches.

## 4. Shared state: the loopback trap

A very common reason "scaling out did not help": the application on each
instance connects to its database or cache through the loopback address, so
every new instance expects its own local copy of the data. Scaling then
produces N independent machines that share nothing, and sessions or writes
appear to be lost.

What to tell the customer (application-side change, theirs to make):

- Point the application at the database or cache by its private network
  address or managed endpoint, not the loopback address.
- Move session state out of instance-local storage, or the next scale-in will
  drop it again.
- Verify from a newly launched instance only - an origin machine that happens
  to host the data will always look correct.

This skill does not touch application configuration and does not verify
connectivity from inside a guest.

## 5. Elastic IP addresses do not distribute traffic

An elastic IP address is a public address attached to one network interface.
It has no health check, no backend list and no distribution algorithm, so
binding several instances to elastic IP addresses does not balance anything
between them, and one elastic IP address cannot be shared by several instances
as a single entry point. Distributing traffic across instances is load
balancer functionality. State this as a capability boundary and hand the design
question to the load balancer scenario.

## 6. Where this module stops (handoff)

Hand off, with the four-part sentence from
[handoff-boundaries.md](handoff-boundaries.md):

- Health check failing, wrong backend port or protocol, listener
  certificate or session-sticky configuration, backend weight tuning: the load
  balancer scenario. For health-check diagnosis the sibling skill
  `alibabacloud-lb-healthcheck` is the named target.
- Uneven request distribution where every backend is healthy and one instance
  is hot on CPU or memory: the resource bottleneck scenario, not a scaling
  problem.
- Migration-related application configuration (an origin still pointing at a
  pre-migration address): the application owner, guided by the load balancer
  scenario.
- Bandwidth value changes, billing method for bandwidth, saturation and
  throttling of a single instance: the bandwidth and billing scenario.

## 7. Re-verification

1. The customer associates the listener (or fixes the backend port).
2. The customer triggers one scale-out.
3. Confirm the new instance appears in the backend server list and reaches a
   normal health-check state.
4. Confirm the origin instance's load actually drops - if it does not, the
   remaining cause is application-side (section 4) or a single hot backend,
   and the next step is a handoff, not another scaling change.
5. Re-read the ECS-side facts with the same command to keep the evidence
   comparable:

   ```bash
   python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> --instance-facts \
       --instances <all-member-ids>
   ```

## 8. Limits to declare

- Group-to-listener association, backend server lists, health-check states and
  weights are **not** read by this build; they are customer-supplied console
  values, and must be labelled as such.
- Whether traffic actually reaches the application is provable only inside the
  guest or on the load balancer side: customer self-check or handoff.
- No listener, backend, weight or health check is created, edited or removed
  by this skill.
