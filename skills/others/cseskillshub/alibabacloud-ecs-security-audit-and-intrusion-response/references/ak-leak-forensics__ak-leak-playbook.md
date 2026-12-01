# AccessKey leak containment playbook

End-to-end human-guided containment for a leaked or abused ECS AccessKey / account
credential. The commands and console paths below are grounded in real support
interactions for this incident tier. This skill only inspects and guides; every
destructive step is performed by the customer in the console.

## Scope: the credential axis

This playbook covers the credential and account dimension: confirming and
triaging a leaked key, the containment checklist, abuse-chain forensics through
Cloud Assistant history, and hardening guidance. Host-side payload cleanup (mining /
webshell / trojan removal, killing processes, one-click isolation, virus scans) is a
separate capability and is handed off -- see
[handoff-matrix.md](handoff-matrix.md).

## Step 0 -- who is calling (automatic)

`scripts/axes/ak_leak_forensics/ak_leak_forensics.py identity` resolves the current credential via
`sts:GetCallerIdentity`. This anchors whether you are looking at the primary account
or a RAM user, which changes the blast radius of a leak. A primary-account key grants
full administrator scope and is the highest-priority case.

## Step 1 -- stop the bleeding on the key (manual, RAM console)

Console path: RAM console -> Identity Management -> Users -> (the user the alert key
belongs to) -> Authentication -> select the AccessKey -> disable or delete.

Two branches (always state both, because customers assume "disable = broken service"):

- Key NOT in use: disable it, then delete it.
- Key still in use: first create a new key, replace the old key in code / config,
  then disable the old key, observe for breakage, then delete it.

A disabled key can be re-enabled, so a disable is reversible -- say this explicitly,
because fear of an unrecoverable disable is a common reason customers delay. When the
key is embedded in application code or a config file, the skill cannot locate it
("we did not write your code, we do not know which file stores your AccessKey"); it
gives grep-style hints (search config, env files, deployment templates) and the
actual code change is the customer's engineer's job.

## Step 2 -- abnormal RAM sub-accounts (manual)

Look for recently created, unrecognized, high-privilege RAM users and delete them.

Hard rule, surfaced every time: deleting the rogue sub-account is NOT containment.
The leaked AccessKey must be rotated in the same pass, or the attacker simply creates
another account. Containment = rotate/disable the key AND remove the rogue sub-account
AND replace the key in the workload.

## Step 3 -- OSS and other touched resources (manual)

List OSS buckets for anything newly created or objects uploaded by an unknown party;
review whether existing buckets were tampered with. This skill has no verified OSS
action, so this is a console checklist item, not an automated query.

## Step 4 -- security-center alert disposition (manual)

Open the alert, verify caller IP / time / operation against your own business, and
use the console "recommended action", or stop / dismiss after you confirm it is not
yours. Alert triage wording (false positive, "blocked but still alerting", IP
attribution) is standardized in [alert-triage.md](alert-triage.md).

## Snapshot before any host remediation

Before cleaning or rolling back a compromised instance, create a snapshot of the
affected disk in the console. This matches how these tickets are actually handled
(snapshot, then authorize, then a specialist inspects). Snapshot creation and rollback
are console actions the customer performs; this skill only reminds and hands off.
Address the "snapshots are too expensive" hesitation with the pay-per-data pricing note.

## What Cloud Assistant history gives you

`scripts/axes/ak_leak_forensics/ak_leak_forensics.py invocations` pulls Cloud Assistant execution records so
you can see which instances a leaked key ran commands on and compare timestamps /
caller IP against the alert window. This is historical evidence only -- it does not
show the current running processes or logs. For guest-side file/timeline evidence, the
skill dispatches one whitelisted inspection command after confirmation; log content
and process lists fall back to the customer pasting readings (see
[ram-policies.md](ram-policies.md)).

## Prevention checklist

- Least-privilege: never ship a primary-account key to an application; use a scoped
  RAM user with only the needed policies.
- Enable AccessKey network (source IP) restrictions.
- Rotate AccessKeys periodically.
- Prefer an ECS instance RAM role or passwordless session connection over embedding a
  key; remove keys from public repositories (a common real leak source is a hardcoded
  key pushed to a public code host).

## Data handling

AccessKey ids, RAM user names, phone numbers, and account ids are shown masked in all
output. Never place a real credential value into a ticket, log, or this skill's
report.

## Reference documents

- AccessKey leak solution (RAM): https://help.aliyun.com/zh/ram/user-guide/solution-to-accesskey-leakage
- AccessKey leak handling and protective limits: https://help.aliyun.com/document_detail/2666522.html
- Monitor AccessKey usage with ActionTrail: https://help.aliyun.com/document_detail/93517.html
- View and handle Security Center alerts: https://help.aliyun.com/document_detail/96403.html
- AccessKey protective restriction note: https://help.aliyun.com/document_detail/2846645.html
- Disable a RAM user AccessKey: https://help.aliyun.com/ram/user-guide/disable-an-accesskey-pair-of-a-ram-user
- Delete a RAM user AccessKey: https://help.aliyun.com/ram/user-guide/delete-an-accesskey-pair-of-a-ram-user
- Rotate RAM user AccessKeys: https://help.aliyun.com/ram/user-guide/rotate-accesskey-pairs-of-ram-users
- Create a disk snapshot: https://help.aliyun.com/document_detail/25455.html
- RAM console: https://ram.console.aliyun.com
- Check your own public IP before restricting a security group: https://cip.cc
