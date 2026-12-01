# Evidence report template

The report is the deliverable of this skill. A customer-facing sentence that is not backed by a line
in it is out of contract. Both renderers, text and JSON, are produced by
`render_text` and `render_json` in `../scripts/ecs_os_basic_config_check.py`; this file documents the
blocks, the rules each block obeys, and the two contract lines at the end. Do not hand-write a report
in this shape and do not reorder the blocks.

## Block order

```
ECS OS basic configuration check
skill: <skill-name>
user agent: AlibabaCloud-Agent-Skills/<skill-name>/<session-id>
region: <region-id>   axis: <axes>   account tag: uid-<account-id>

Instance facts
Captured readings (N)
Findings
Handoffs                      (present only when a handoff matched)
Missing readings              (present only when something is missing)
Notes                         (present only when there is a note)
Summary
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <one concrete action>
```

The header repeats the session id inside the user agent line, so a report and the API calls behind it
can be matched after the fact.

## Instance facts

One row per instance: instance id, running status, zone, image os name and type, instance type,
network type, charge type, image id, and the attached security group ids.

- Values come from `DescribeInstances` and `DescribeInstanceStatus` responses only.
- `status` prefers `DescribeInstanceStatus`, which is what settles a "the machine is down" claim.
- An empty security group list is printed as `none returned`, not as a claim that the instance has no
  group. Those are different statements and only the second one would need an API this skill does not
  call.

## Captured readings

```
  [<command-id>] <composed command> on <instance-id> status=<invocation status> exit=<exit code>
      | <first lines of output, masked>
```

This is the evidence block. Every finding cites a reading from here, or says that it could not.

- The command line is the one the customer confirmed, verbatim, including the resolved parameter.
- Output is truncated to the first twelve lines per reading and passed through the masking function.
- `status=Running` with a non-zero `exit=` is still a captured reading: a failed `cat` is evidence
  that a file does not exist, which is a real answer.
- A reading that was never permitted does not appear here at all; it appears in `Missing readings`.

## Findings

```
  F-01 [CONFIG] the repository in use is the internal mirror (confidence high)
      evidence: repo-file :: baseurl=http://mirrors.cloud.aliyuncs.com/...
      guidance: Have the customer run the procedure; this skill applies no change.
```

- `F-NN` is sequential and stable within one report, so `NEXT_ACTION` and a human conversation can
  point at it.
- `class` is one of `OBSERVED`, `CONFIG`, `CLOUD-GATE`, `UPSTREAM`, `PLATFORM-POLICY`,
  `OUT-OF-SCOPE`, `UNDETERMINED`; the meanings are the `## Classification meanings` section of
  `../SKILL.md`, and each reference file names the classes it can produce.
- Every `evidence:` line is `<source> :: <verbatim excerpt>`; a finding with no evidence line is a
  bug, not a style choice. If nothing supports it, it does not become a finding.
- `confidence` is `medium` where the conclusion depends on a single reading or on wording the customer
  wrote, and `high` where a captured field states it. Never raise a confidence after the fact.
- `guidance` is always a procedure the customer or a human runs. No guidance line may describe an
  action this skill performs beyond reading and reporting.

## Handoffs

```
  boot-failure -> alibabacloud-ecs-instance-state-diagnosis (matched text: cannot boot after reboot)
```

The matched text is the customer's or the output's own wording, so the routing decision is auditable
and the next owner sees what triggered it. See `handoff-matrix.md`.

## Missing readings

```
  timezone reading: no timedatectl or date reading was captured
      how: allow --allow-guest-cmd timedate-status, or paste the output of timedatectl status
```

Three fields, always all three: what is missing, why, and how to provide it. This block is what makes
`DEGRADED` honest. A report that says "some checks could not be completed" without listing the items
fails the confirmation gate rule, because the customer cannot tell what they were being asked to
approve.

## Notes

Capability limits and incidental observations that are not findings: that security group rule
contents are outside the callable API set, that a known error string matched a known signal, the
Windows service state as captured. Notes carry no class because they assert nothing about cause.

## Summary

Counts of findings per class, the documentation keys used, the link that must be verified before
being quoted, and the console entry point where a customer-run change begins.

## Masking

Every printed line passes through `mask` in `../scripts/_cli.py`. Access key id and secret, security
token, signature, and password shapes are replaced, including values that arrive inside command
output. A report is never pasted anywhere with an unmasked credential in it, and the skill does not
ask for one in order to fix that.

## STATUS

Determined by the report state, not by how the run felt:

- `OK` — no missing item. The axes the customer asked for were checked with the readings obtained.
- `DEGRADED` — at least one `Missing readings` item: a command was refused, an invocation failed, a
  call was rejected, or a parameter could not be resolved from evidence.
- `FAIL` — no useful conclusion is possible: scope was invalid or too wide, or every call failed.

A `DEGRADED` run still delivers what it found. The status qualifies the report; it does not cancel
it.

## NEXT_ACTION

Exactly one line, chosen in this precedence order, so the same report always gives the same next
step:

1. `FAIL` — repair the scope: a valid region and instance id, and a profile that can call
   `ecs:DescribeInstances`.
2. A handoff exists — hand off to the first target and send the captured evidence with it.
3. A `CLOUD-GATE` finding exists — ask the customer to compare the attached security group ids in
   this report with the group they edited, in the console.
4. A planned command was not permitted — show the confirmation text of each and rerun with one
   `--allow-guest-cmd` token per agreed command.
5. Any other missing item — ask the customer to paste the specific missing readings, then rerun.
6. Nothing outstanding — give the customer each finding with its class and manual procedure.

Step 3 outranks step 4 deliberately: the most common dead end in this tier is a customer editing the
rules of a group their instance is not attached to, and that costs them minutes to check.
