# Handoff map (S4)

Half of the value of a narrow skill is declining the wrong question quickly and
leaving the evidence trail intact. The wording below is what the report prints;
the classifier behind it is `HANDOFF_MAP` in `../scripts/_constants.py`, and it
matches **customer symptom wording**, never a technical root cause.

## Rules

1. **Recognize, report, release.** Name the mismatch, say where it belongs, and
   hand over what was already read. Never diagnose another tier's symptom.
2. **Carry the evidence.** The report already contains the instance inventory,
   the EIP inventory and any Cloud Assistant history. Quote it in the handoff so
   the next stop does not repeat the same read-only queries.
3. **Overlap is allowed.** A sentence can describe both a NAT path and, say, a
   disk problem. Both are reported: the in-scope chain is still walked, and the
   other symptom is listed as a handoff candidate. Nothing is dropped just
   because part of the request went elsewhere.
4. **Never migrate by accident.** "Cannot access the internet" alone is not
   enough to stay in this tier if the wording also shows the instance is not
   running -- a stopped instance is an instance-state question first.

## Targets

| Customer wording that triggers it | Why it is not this tier | Where it goes |
|---|---|---|
| "no space left on device", "disk full", "inode", "cannot create", "unable to create new file", "not enough space" | capacity exhaustion is a filesystem question, not a NAT path | the ECS disk-capacity diagnosis skill (same batch) |
| "expand disk", "resize disk", "extended disk", "partition not" applied after growth | the volume grew but the partition or filesystem did not follow | `alibabacloud-ecs-disk-expand-diagnosis` |
| "cannot start", "can not start", "stuck starting", "stuck stopping", "cannot boot", "does not come up" | no network path exists to review while the instance is not running | `alibabacloud-ecs-instance-state-diagnosis` |
| "slow disk", "io hang", "iops", "disk latency" | storage performance, unrelated to egress or port mapping | `alibabacloud-ecs-disk-io-diagnosis` |
| "refund", "unsubscribe", plan downgrade, "buy more bandwidth" | a commercial process that no read-only skill can carry out | human support |

## Not a handoff, but still not executable

These stay inside this tier as **guidance**, because they are part of a correct
NAT answer even though the skill will never perform them:

- security group INBOUND or OUTBOUND rule changes -- the skill reads which
  groups an instance is in and states which port must be allowed; a human
  applies it in the console;
- NAT gateway, SNAT entry and DNAT forwarding entry changes -- the skill names
  the missing or mismatched scope; a human configures it;
- EIP attachment changes and fixed-public-IP conversion -- the skill reports
  what is attached where; a human performs the change and accepts the risk of
  the public address changing;
- guest firewall, routing and service changes -- the skill asks for read-only
  output first, then describes the change and its blast radius.

If asked to do any of these, answer in one breath: this skill is read-only, it
will not emit a runnable change, here is the exact console page and the risk,
and here is the evidence already gathered.

## Handoff wording template

The report renders this sentence for each matched target, with the evidence
summary above it kept in the same message:

> This looks like `<reason>`. It is outside the NAT / SNAT / DNAT port-mapping
> review scope; route it to `<target>`. Evidence already gathered here
> (instance inventory, EIP bindings, Cloud Assistant history) is summarized
> above -- do not re-run the same queries there.

## Related

- [troubleshooting-flow.md](troubleshooting-flow.md) -- what stays in scope and
  in which order it is checked.
- [guest-commands.md](guest-commands.md) -- the read-only commands that support
  the in-scope part of the answer.
