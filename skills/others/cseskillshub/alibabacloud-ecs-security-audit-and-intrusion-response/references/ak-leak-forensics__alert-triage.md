# Alert triage: real leak, false positive, or misunderstood alert

Not every "your AccessKey was used abnormally" alert means the key is compromised.
This skill always outputs a judgement, the evidence behind it, a confidence level,
and the items that still need a human to confirm. It never states "definitely stolen"
as an absolute. Real tickets for this tier include confirmed false positives, so
over-claiming is as harmful as under-reacting.

## Triage decision

1. Can the alert be parsed (AK prefix, caller IP, abnormal category, RAM user, time)?
   Use `scripts/axes/ak_leak_forensics/ak_leak_forensics.py parse-alert --alert-text "<pasted alert>"`. All
   values are shown masked.
2. Does the caller IP / operator match your own known business? Ask the customer to
   confirm the IP and the operation type.
3. Cross-check Cloud Assistant history:
   `scripts/axes/ak_leak_forensics/ak_leak_forensics.py invocations --region <region>` and compare the alert
   time window and instances. A leaked key used via RunCommand shows up here.
4. Map to one of the three classes below.

## Class 1 -- probable false positive (legitimate traffic flagged)

Symptom: an overseas or cloud-provider IP performed a "high-risk" call that is in fact
the customer's own normal workload (for example, an authorized automation region
creating an instance). Risk control flagged it and temporarily restricted high-risk
operations.

Response: help the customer confirm the caller is theirs. If it is, the key is not
leaked. Do not push a panic rotation of a working production key. Lifting the
high-risk restriction is a human / phone-channel action; the skill guides the customer
there and does not claim to lift it. Record the evidence so the judgement is reproducible.

Confidence: only as high as the customer's confirmation of the IP and operation.

## Class 2 -- "blocked but still alerting" semantics

Symptom: the customer configured an AccessKey source-IP whitelist, yet still receives
alerts about calls from a non-whitelisted IP and concludes the whitelist "does not
work".

Response: explain the mechanism. The whitelist is working -- a non-whitelisted call is
rejected and fails. The alert only records that an attempt was detected; interception
taking effect does not stop attempt-alerts from firing. So a persistent alert alongside
failed calls is expected, not a whitelist failure. If the customer wants the source
addressed, guide them to report the IP through the reporting center. This skill does
not lift restrictions and does not query IP ownership.

## Class 3 -- caller IP is an Alibaba Cloud IP

Symptom: the abnormal caller IP resolves to Alibaba Cloud space, and the customer
worries "Alibaba Cloud was breached".

Response: an Alibaba Cloud IP does not mean the platform was compromised -- it is very
often another tenant's resource, most likely a host that was itself taken over. The
far more probable explanation is that the customer's own instance is compromised and
leaked the key from the host side. Redirect the investigation to the customer's own
hosts and configuration; host payload cleanup is handed off (see
[handoff-matrix.md](handoff-matrix.md)).

## Common non-leak misreads to disambiguate fast

- A security alert about an account / key is not an instance malfunction; do not let
  the customer conflate "I got a security notice" with "my instance froze".
- "Can I re-enable a disabled key?" -- yes, a disable is reversible; state it to remove
  the fear that blocks containment.
- "Deleting the rogue sub-account is enough?" -- no; the leaked key must also be
  rotated (see the hard rule in [ak-leak-playbook.md](ak-leak-playbook.md)).
- Expiry / overdue-release events can look like a takeover: run
  `scripts/axes/ak_leak_forensics/ak_leak_forensics.py full-status --region <region>` to check scheduled and
  lock events before treating an instance as compromised.

## Output shape

Always emit: judgement (one of the classes, or "needs more evidence"), the evidence
lines actually observed (masked), a confidence level, and the specific items a human
must still confirm. Close with the report STATUS.
