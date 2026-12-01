# Handoff Matrix: Pseudo-Brute-Force Triage and Where It Actually Belongs

Sampled tickets for this tier show a large share of "cannot log on / under
attack" reports whose real root cause is NOT brute force. This skill detects
those and hands off; it never diagnoses them. Detection of the rows below is
by triage questions plus the read-only signals the entry script already
collects (instance status, health, agent readiness, rule exposure).

| Observed symptom | Real domain | Route to |
|---|---|---|
| Generic "cannot connect / unreachable" with no lockout error and no attack evidence | wide-scope connection diagnosis | alibabacloud-ecs-diagnose |
| Instance stopped / OS crashed / stuck in a starting or intermediate state; "system has recovered from a serious error" notices | instance lifecycle and state machine | alibabacloud-ecs-instance-state-diagnosis |
| Login times out because the OS is frozen by disk IO or memory saturation | resource / IO diagnosis | alibabacloud-ecs-disk-io-diagnosis |
| "Disk full", inode/capacity growth complaints appearing inside a login problem | disk capacity diagnosis (batch sibling tier) | the disk-capacity skill of this batch, no expansion here |
| "Expanded disk but capacity not visible", partition changes not effective | disk expansion diagnosis | alibabacloud-ecs-disk-expand-diagnosis |
| Forgotten password; no lockout error text; no failed-login storm | credential reset flow | console reset-password guide (below); online reset depends on the Cloud Assistant agent — the readiness section already flags this; offline reset requires a reboot: business interruption, unsaved writes lost, encrypted files may become inaccessible, snapshot first |
| Custom-image instance, SSH "permission denied" with correct keys/passwords | guest sshd configuration | sshd logon troubleshooting document (below) — not brute force |
| RAM/console sub-account cannot sign in | account domain, outside ECS guest scope | RAM console channels; explicitly out of this skill |
| Massive high-frequency IP access, website unavailable, "blackhole" mentions | DDoS / CC attack | Cloud Firewall / WAF / Anti-DDoS product path; never ban ranges manually one by one |
| "Is this attacker IP yours? Did the platform scan me?" | attribution limits | references/bruteforce-defense-guide__block-and-exposure.md wording (tenant resource, platform disciplines abusers per rules, no cross-tenant query) |
| Underlying network anomaly reports where the console cannot act further | human offline channel | advise submitting an offline ticket through the console support entry; this skill draws no conclusions beyond the readout |

The account-lockout case itself (customer pasted the lockout error, or
repeated failed logins after an attack) belongs HERE — full flow in
references/bruteforce-defense-guide__unlock-windows-account.md.

## Handoff wording rules

1. State which signal triggered the route ("the instance health readout
   says Impaired", "the error text is an sshd permission-denied, not a
   lockout"), then name the destination path — never silently switch topics.
2. Do not perform the other domain's diagnosis; a short routing statement
   plus the listed document/console entry is the complete deliverable.
3. For DDoS/CC, name the product family, mention it is a paid path, and stop;
   the platform-side takedown process has no customer-facing automation.

## Official documents (only ticket-traced URLs)

- Reset the logon password of an instance:
  https://help.aliyun.com/zh/ecs/user-guide/reset-the-logon-password-of-an-instance#section-4dy-c3t-2qz
- Instance logon credential management:
  https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management
- Linux SSH root login permission denied:
  https://help.aliyun.com/zh/ecs/user-guide/what-do-i-do-if-the-permission-denied-please-try-again-error-message-appears-when-i-log-on-to-a-linux-instance-as-the-root-user-by-using-ssh
- Cloud Firewall to defend against public-network attacks:
  https://help.aliyun.com/zh/ecs/user-guide/use-cloud-firewall-to-defend-against-public-network-attacks.md

Gaps (kept honest per evidence discipline): the tickets also quoted a
"change the Remote Desktop default port" document, a "VNC + group-policy
unlock" document and Security Center login-audit screenshots, but their URLs
were not part of the verified evidence for this skill. Describe those steps
textually (as in references/bruteforce-defense-guide__unlock-windows-account.md and
references/bruteforce-defense-guide__block-and-exposure.md) and never invent a link.
