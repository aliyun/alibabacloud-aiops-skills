# Security indicators and the circuit breaker

An unexpected scheduled job is, statistically, a configuration mistake. It is also the most
common persistence mechanism after an intrusion. Those two cases look identical from the
outside, and the advice that is correct for one is harmful for the other: telling someone to
delete files one by one on a compromised production host can destroy the evidence, can break
a service that depends on the file, and can cause a second outage while the entry point is
still open.

So this skill has a hard stop, implemented in `detect_security_indicators()` in
`scripts/axes/cron_task_diagnosis/cron_diagnosis.py` and executed before any cloud read and before any advice. This
page explains the split into two tiers and what happens after a halt.

## Tier 1: hard indicators - the diagnosis stops

Matched against every piece of text in the case: the pasted command output, the process
listing, the job description, and the cron expression itself.

| Pattern | Why it matters |
| --- | --- |
| `/etc/ld.so.preload` | Used to inject a shared object into every process on the host. A legitimate reason to modify it is rare. |
| `/tmp/sh` | An interpreter living in a world-writable directory. |
| `sh -p` | A shell launched preserving privileges, inside a process chain. |
| `/dev/tcp/` | An outbound connection reached without dropping a binary on disk. |
| `base64 -d` | Payload decoding, normally chained to a download. |
| `\| sh` | A download piped straight into a shell. |
| `\| bash` | A download piped straight into a shell. |
| `wget -qO-` | A quiet download whose only sensible destination is an interpreter. |
| `curl -o /tmp` | A binary staged in a world-writable directory. |

A tier-1 match does not mean the host is compromised. It means the question is no longer
answerable by this skill, and continuing would be irresponsible.

## Tier 2: contextual indicators - annotated, never a halt on their own

| Pattern | Why it proves nothing by itself |
| --- | --- |
| `usr/sbin/cron` | Normal for any running cron daemon. Meaningful only when its child process is a script the customer does not recognise. |
| `authorized_keys` | Present on every working host. Worth checking for keys the customer did not add; not evidence. |
| `php-fpm` | A normal web worker. A worker that spawns shells is a common landing point, so the parent-child relationship is the question. |
| `redis-server` | Normal software. An instance exposed without a password is a known entry point. |
| `ldconfig` | Run routinely; also run after a shared object is dropped somewhere. |

The split exists because an early version of this logic treated `curl`, `wget`, `ldconfig`,
`authorized_keys` and the cron daemon path as halt conditions. That halts almost every real
healthy case, which is a failure in the other direction. Tier 2 hits become notes in the
report: "this sign is present, it is not evidence on its own, here is the one question that
would make it relevant".

## What the output contains after a halt

Nothing else. Specifically:

1. Each matched indicator, with the reason it matters.
2. A statement that this skill identifies and does not clean up, on purpose.
3. The route: `Security incident response skill (name pending alignment)` - see the handoff
   matrix; the neighbour skill names in this build are not yet aligned with the batch's
   boundary list.
4. Before any change, the customer takes their own snapshot of every disk. That is billed
   separately, and it is the only way back. Creation and billing references are listed below
   and were copied from ticket evidence, not re-verified in this build:
   - `https://help.aliyun.com/document_detail/25455.html`
   - `https://help.aliyun.com/document_detail/56159.html`
   - `https://help.aliyun.com/knowledge_list/60787.html`
   - `https://help.aliyun.com/zh/security-center/use-cases/best-practices-for-handling-mining-programs`
5. The already-collected context, as data: region, the object identifier, and the indicator
   list. Handing this over is what stops the customer retyping everything to the next
   engineer.
6. Next actions limited to: escalate with the indicators and the customer's own words
   attached, and do not send removal commands. If the customer wants the platform to inspect
   the instance directly, that goes through the ticket authorisation flow, which this skill
   neither requests nor performs.

Exit code is `2`, and the status line reads `DEGRADED`. No root cause is emitted, no
clean-up checklist is emitted, and no removal command is emitted.

## What is deliberately absent from this skill

- No removal, quarantine or reset instructions, even read-only-sounding ones.
- No recommendation to download and run any binary, from anywhere, including vendor
  tooling. A checker binary fetched and executed on a live host is an unreviewed change,
  and it is not what this skill exists for.
- No claim about *how* a host was entered. That is the security channel's conclusion, from
  its own evidence.
- No in-instance execution. The indicators are matched against text the customer already
  pasted.

## Why the gate runs before the cloud read

Because a halt that happens after `DescribeInstances` has already produced an instance
record invites the reader to keep going: "the instance is healthy, so the job is probably
mine". Ordering is the design. The gate is first, and nothing collected afterwards can
soften it.
