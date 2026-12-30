# Unbuilt Domains: Honest Boundaries and Directions

Several domains are recognized but not yet covered by a dedicated sub-scene runner. For those requests the entry still identifies the main intent semantically and converges to the domain, then gives **a direction, clarification questions and a convergence path**. It must **never silently ignore, never guess an answer, never pretend the issue is resolved, and never emit a bare failure report**.

Intake check: the main intent must still be identified correctly; an unbuilt sub-scene is dispositioned as "queued" or "honest hand-off" with a reason.

## threat (threat alerts)

First separate false positives from real intrusion. `DescribeSuspEvents` **must be queried for both `Dealed=N` and `Dealed=Y`** (querying only N can misreport no alerts; query both `Dealed=N` and `Dealed=Y`). The alert view region must match the instance region; a single-region sweep can miss alerts in another region.

Hand-off boundaries: mining family -> `alibabacloud-mining-attack-diagnosis`; AK-leak investigation -> `alibabacloud-ak-leak-incident-response`. **Generic virus/trojan/ransomware/webshell removal and quarantine entry points belong to this domain** (the mining skill covers only the mining family). Abnormal-logon alert verdicts, GeoIP misjudgement, PAM egress IP and security-group exposure belong here; analysing attacks from access logs is handed off. Removal, quarantine and whitelisting are write operations: guidance only.

## access (agent and authorization)

Check authorized cores and edition via `DescribeVersionConfig`, then instance region and OS via `ecs DescribeInstances`. An offline agent must be split into three causes: not installed / process blocked by third-party antivirus / network unreachable. Installation and uninstallation are write operations: guidance only.

<!-- self-check: allow-next PERSIST-CRON product limitation text quoting RHCOS docs; the skill performs no persistence -->
**RHCOS does not support the standard DaemonSet or install script** (no crontab/wget, immutable infrastructure managed by MCO). **Anolis RHCK is not RHCOS — do not conflate them**.

## dataprotect (anti-ransomware / backup / logs)

Confirm capacity and billing nature first (anti-ransomware capacity is pay-as-you-go and must be disclosed).
**Logs can only be cleared in full; selective cleanup by time range or condition is unsupported.**
Backup restoration is a write operation: snapshot precondition and rollback boundary must be stated first.
**Security reports cannot target a single asset directly; server groups are required, and report data has a T+1 delay which is normal mechanism, not a fault.**

## compliance (classified protection / baselines / configuration checks)

Check items and groups via `DescribeCheckWarningSummary`. **Issuing assessment reports and compliance certificates is a human-only case; never promise it.** Container/image scanning requires the asset to be onboarded first. Subscription enterprise edition does not support binding container assets.

## triage (permissions / console / API errors, and the global fallback)

Separate **credential failure** (fail closed, exit code 3) from **permission denial** (record the missing action and continue, exit code 4). **The SAS RAM action prefix is unverified** (`yundun-aegis:` vs `sas:`); an `eventSource` of `sas.*` does not imply the RAM prefix, so do not infer it.

When nothing converges to a known domain: give an initial direction, clarification questions (UID / symptom and error text / affected assets / desired outcome) and a convergence path — **do not answer with a bare refusal; provide a direction while keeping refusal/hand-off boundaries for prohibited or out-of-scope actions**. When the customer asks deictically and the text has no concrete object noun, **clarify first; never guess a domain**.

## Cross-product and human-only boundaries (all domains)

Cross-product (WAF / Cloud Firewall / DDoS blackhole / Content Moderation / Data Security Center / Xianzhi / SSL certificates / Simple Application Server itself / ECS itself): hand off honestly to the owning product. **Handling is not resolving; never hallucinate a solution for an out-of-scope problem.**

Human-only cases (refund eligibility and voucher applications / feature launch-date promises / legal disclosure and lawyer investigation orders / reporting other accounts / penetration-test reports and compliance certificates): hand off to a human with a reason and **never promise an outcome**.

**AK-leak secondary billing**: this skill handles the fee part while the intrusion investigation is handed off — one ticket, two domains, each carried separately, never split into two skills.
