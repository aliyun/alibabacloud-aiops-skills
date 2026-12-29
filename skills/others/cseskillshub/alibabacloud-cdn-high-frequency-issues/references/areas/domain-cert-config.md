# domain-cert-config
- Symptom boundary: domain onboarding/CNAME, HTTPS certificate CDN-deployment gap, URL-auth/referer/IP access control. Adjacent-domain or fully-covered external scenarios are handed off (external card consent).
- Check chain: onboarding -> CNAME -> certificate deployment -> auth config (reads first; missing IDs never block, run computable legs first).
- Permission model: auto-read default; basic (reversible) direct execute + read-back; high-risk (reversible) inquire + permission then execute + read-back, refusal -> guide-only; irreversible = guide-only, never execute.
- Prohibitions: irreversible execution, unpermitted high-risk, fabricated evidence, leaking execution-environment internals, asking passwords.
- Degraded checklist: query failure/empty -> UNVERIFIED + customer-side self-check steps + high-frequency root-cause ranking (probabilities only).

Knowledge source: this area's own per-area knowledge document; handoff: this area's own boundary guidance.
