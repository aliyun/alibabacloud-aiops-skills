---
version: 1.0.0
---

# Common Closure and Root Cause Reference

Use this file only after required checks in matched domains are completed or evidence is explicitly unavailable. It does not replace `routers.md` or restart collection. `SKILL.md` owns workflow and user confirmation.

## Interpreting Available Information

Reuse in the order relevant to the current symptom:

| Evidence | Interpretation Boundary | Next Direction |
|------|----------|----------|
| L1 not running, locked, prepaid expiration | Stopped is not a crash; expiration/overdue-payment advice requires corresponding evidence | Main file adds `instance-status` |
| Access path/security groups | Missing public IP does not mean no connectivity; interpret all security groups together | Main file adds `network-connectivity` |
| S3 system events | State a root cause only with supporting target, time, and evidence; scheduled/canceled is not executed | Status/crash domains |
| M1/CMS/guest OS samples | Missing is not 0; exceeding a threshold does not directly establish why business is slow | Performance/disk domains |
| S4 current health | Current `Ok` does not prove recovery from a past issue | Health domain |
| Completed R1 report | Quote explanations and recommendations verbatim; do not guess diagnostic-item meanings | Supplementary evidence |

Supplement only genuine gaps that could change the conclusion. If the user already has a report ID, retrieve it using `describe-diagnostic-report-attributes`; do not create the same diagnosis again.

## When the Root Cause Cannot Be Identified

1. Summarize checked evidence, ruled-out items, pending verification, and unchecked items relevant to the conclusion. API success with no data or incomplete pagination must not be described as "all normal".
2. If guest OS evidence is still missing, provide the necessary read-only commands for the branch together. Execute under `cloud-assistant.md` consent/probe rules; if declined/unavailable, ask the user to return redacted output. Do not add unrelated monitoring or screenshots.
3. If a new interval or dimension could fill the gap, query only those new conditions. After two consecutive steps yield no new information, close under SKILL.md rather than spending rounds on alternate commands/repeated requests.
4. Once the investigation concludes that the root cause cannot be identified, output the complete Diagnostic Report under SKILL.md in the same chat response. State that the root cause is unconfirmed in Diagnosis Results. Explain the evidence gaps and record any unperformed checks and unverified outcomes in Diagnostic Details.
5. Include supported next steps in the report, such as providing original errors/logs or submitting a support ticket. If other investigation directions remain, offer to continue after the report; do not wait for the user's choice before reporting the conclusion.

## Support Summary

Collect only instance/disk IDs, region, incident time and timezone, symptoms, relevant event/report IDs, RequestId, verified facts, reasons for unchecked items, and change records. Never attach AccessKeys, passwords, private keys, tokens, or unredacted configuration/logs. The user decides whether to submit; this skill does not create support tickets or migrate instances on their behalf.
