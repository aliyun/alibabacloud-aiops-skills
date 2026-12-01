# M4 - Lifecycle Hooks and Graceful Join / Leave

Use this module when the customer wants a wait before a new instance receives
traffic, or before an instance is released - typically: "the instance was
added to the load balancer before my service had started", or "the instance
was released immediately instead of waiting for my drain script".

> **Evidence status of this module.** The mechanism described here (hook
> transition types, the wait window, and the existence of a second timeout
> layer when the hook dispatches work to another service) is standard Auto
> Scaling behaviour. The **specific** identifiers and numeric timeout values
> that appeared in ticket summaries for this tier were not confirmed against a
> primary source during this build and are therefore marked **to verify**
> below. Relay the mechanism; never quote an unverified identifier or number
> as fact.

## 1. What a lifecycle hook does

A lifecycle hook pauses a scaling transition so the customer's own logic can
run before the transition completes.

| Hook transition type | Fires when | Typical customer goal |
|---|---|---|
| Scale-out (join) | The group is adding a newly launched instance | Warm the application, wait until the service really listens, only then let traffic arrive |
| Scale-in (leave) | The group is removing an instance | Stop accepting new work, drain in-flight connections, then allow the release |

When the wait window ends - by the customer's own completion signal or by
timeout - the transition continues. A timeout is therefore not a neutral
event: on scale-in it means "release anyway".

## 2. The two timeout layers (the most-missed point)

When a hook only waits, one timeout matters. When a hook **dispatches work** to
another service (a task template that runs the customer's script), a second,
independent timeout appears:

| Layer | Belongs to | What happens when it expires |
|---|---|---|
| Hook wait window | The lifecycle hook on the scaling group | The transition continues; on scale-in the instance is released |
| Dispatched task timeout | The task the hook triggered in the other service | The task is stopped, so the hook never receives the completion it was waiting for, and the hook then times out too |

**The failure pattern seen on this tier:** the customer raised the hook wait
window but left the dispatched task's own timeout at its default, which was
shorter than the script's wait. The task was cut short, the hook saw no
successful completion, and the instance was released while it was still
draining - which looks identical to "my hook does not work".

Rule to give the customer: **both layers must cover the script's own wait plus
a margin.** Set them together, in this order:

1. Measure the script's real wait (for example a drain sleep of several
   minutes) - not the intended wait.
2. Set the dispatched task timeout above that, with margin.
3. Set the hook wait window above the task timeout, with margin.

The exact default values and the exact template or task identifier to look for
in the console are **to verify** in this build: instruct the customer to read
both timeout fields in their own console and report the numbers back, instead
of quoting values from memory.

## 3. Configuration guidance (customer-executed)

All hook creation and editing happens in the customer's console under the
customer's own credential. This skill never performs it and never claims to.

Deliver each step with the three mandatory parts (impact / rollback /
re-verification):

1. **Where:** Auto Scaling console, the target scaling group, lifecycle hooks.
2. **What to set:** the transition type (scale-out join or scale-in leave),
   the wait window, the action on timeout (continue versus abandon), and - if
   the hook dispatches work - the task template plus its own timeout.
3. **Impact:** a wrong transition type protects the wrong direction; too short
   a window releases instances before the application stops accepting work;
   too long a window stalls scaling and can leave instances waiting during a
   real scale-out.
4. **Rollback:** the hook can be edited back or removed; the instance-side
   effect of a completed transition cannot be undone, so test on a group with
   spare capacity first.
5. **Re-verification:** section 4.

## 4. Re-verification (timing-based, the only honest test)

1. Trigger exactly one scale-in activity on the group.
2. Note the time the activity started and the time the instance actually
   disappeared from the group's instance list.
3. Compare the elapsed time against `hook wait window` and against the
   dispatched task timeout.
4. Expected: the elapsed time is at least the script's own wait. If it is
   close to the shorter of the two timeouts, that layer is still cutting the
   drain short.
5. For scale-out, the equivalent test is: does the instance appear in the load
   balancer's backend list only **after** the service is listening? See
   [slb-and-scaling.md](slb-and-scaling.md).

## 5. Interaction with health checks

A hook wait does not suspend health checking by itself. If the application is
not yet listening while the instance is warming up, a health check can judge
it unhealthy and the group can recycle it - which the customer experiences as
"the instance was released during my wait". Check the group's health-check
configuration when a scale-out instance disappears before the wait ends, and
preserve the scene as described in
[unhealthy-instance.md](unhealthy-instance.md) before reproducing.

## 6. Limits to declare

- Whether the application really stopped accepting new work is provable only
  inside the guest: customer self-check evidence, never a skill finding.
- Hook objects are **not** read by this build. Ask the customer to read the
  hook's transition type, wait window and timeout action in their console and
  report the values; label them as customer-supplied.
- The other service that executes the dispatched task is a separate product.
  This skill states that its own timeout must be checked; it does not
  configure, diagnose or document that product.
- No hook, task, script or timeout is created, edited or executed by this
  skill.
