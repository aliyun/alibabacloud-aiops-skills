# Read-only API context, and what this package deliberately excludes

The permission model of this skill is read-only evidence collection plus manual guidance.
This page records the exact cloud-side surface it touches, why the excluded calls are
excluded, and what the skill can therefore legitimately claim.

## What is called

Declared in `related_apis.yaml` and implemented in `scripts/axes/cron_task_diagnosis/_cli.py`:

| Gateway | Product | API version | Action | Purpose |
| --- | --- | --- | --- | --- |
| pop | ecs | 2014-05-26 | `DescribeInstances` | Confirm the object exists in the region asked about; read status, zone, instance type, network addresses |
| pop | ecs | 2014-05-26 | `DescribeInstanceStatus` | Lightweight existence and state check for the given identifiers |
| pop | sts | 2015-04-01 | `GetCallerIdentity` | Preflight only: resolve the caller's own account so the report can name where the reads came from |

Nothing else. Every invocation goes through one function, `AliyunCli.call`, which builds an
argument list (never a shell string), attaches a per-run User-Agent, enforces a timeout on
every subprocess, sends no stdin, and retries only transient failures with exponential
backoff. There is no code path in this package that issues a write request, and no
allow-list to widen.

Note on `GetCallerIdentity`: it is invoked in the CLI's plugin form, which uses the lowercase
hyphenated action name (`aliyun sts get-caller-identity`). `related_apis.yaml` records the
API name as the platform expects it. If the account has no STS permission for it, the
preflight reports the failure and the diagnosis continues without an account label; it never
substitutes a guessed one.

## What is excluded, and why

### The Cloud Assistant command-execution family

Not called, not declared, and not offered as a capability anywhere in this package. Their
action names are deliberately not spelled out here either: a read-only package that lists
execution actions in prose is exactly the ambiguity this boundary avoids.

Running a command inside the customer's instance is the obvious shortcut, and it is the
exact thing this skill exists to avoid. It would require write-side authorisation, it would
act on the customer's production host on the agent's own initiative, and its output would
still be unreviewed by the person who owns the host. Instead, the inspection commands are
printed for the customer to run in their own session, and the pasted output is the evidence.
That is slower, and it is the point: the customer sees what ran, and can check it.

The consequences, stated wherever relevant:

- The skill cannot know the guest's state. It knows what the customer reported.
- Every conclusion that depends on guest-side facts is labelled as resting on customer-
  provided output and downgrades the status to `DEGRADED`.
- Where the answer genuinely requires an engineer logging in, that is the ticket
  authorisation flow, decided by the customer. This skill neither requests it nor performs
  it.

### The resource-catalogue read

`DescribeAvailableResource` is not called. It answers "which instance or disk classes can I
buy here", which is a provisioning question belonging to the block storage route in the
handoff matrix. Including it would widen the permission footprint for a question this tier
does not answer, and its result is easy to misread as a statement about an existing disk's
limits.

### Any API that changes state

No creation, modification, scheduling, deletion, reboot, resize, policy change or cleanup.
Not because the permissions are missing, but because the deliverable of this skill is a
verified explanation plus instructions the customer chooses to follow.

### Automatic remediation of any kind

No snapshot is created on the customer's behalf, no job is removed, no schedule is corrected,
no configuration is reverted. Each of those has a billing or availability consequence that
the owner of the system must weigh. Where a remediation is the obvious next step, the output
says what the step is, who performs it, and what it is billed against - typically a snapshot
taken by the customer first, before anything is changed.

## What may be quoted as fact, from this layer

- The instance's reported status, zone, instance type and addresses, in the region that was
  queried, at the moment of the query.
- That a query in a named region returned nothing for the given identifier.
- That the reads were denied, with the literal error code returned.

## What may not

- Any statement about the instance's state at a *past* moment. A read now is not a record of
  then; an instance `Stopped` now says nothing about the trigger time.
- Any statement about processes, files or services inside the guest. That layer is not
  reachable from here.
- Any statement about whether a platform-managed trigger fired. That is platform-internal;
  the report names it as needing a platform-side check.
- Any error code invented to fit the symptom. No error-code table was supplied for this
  tier, so the only strings this package quotes are the event-type and reason-code values
  that appear in alarm payloads customers actually pasted
  (`StoragePerformanceReachLimit`, `SysDiskIOPS`), listed in
  `references/cron-task-diagnosis__io-performance-events.md`. Everything else is described in the customer's
  own symptom words, and a code that is not in that list is not quoted at all.

## Region scoping

Reads are always scoped to the region the caller supplied. There is no cross-region search,
and a bare IP address cannot be resolved to a region by these read APIs. That is why region
is mandatory input rather than something inferred: silently querying the wrong region
produces an empty result, and an empty result is the kind of fact that gets misread as
"the instance is gone".

Console links emitted by this skill are parameterised for the same reason. A hard-coded
region in a pasted console URL is how a customer ends up looking at the wrong estate and
concluding their task does not exist.
