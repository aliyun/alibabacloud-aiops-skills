# Diagnosis flow templates (CDN)

Standard per-area flow (code-first: the diagnosis entry point runs reads+rules; these templates govern the composed/fallback answer and the self-check order):
- access-diagnosis: symptom+URL/domain → DNS/CNAME check → edge status-code & cache headers → origin-direct test (Host header) → TLS/probe if https → responsibility split (origin/CDN/backend) → conclusion+action.
- domain-cert-config: domain ownership/status → CNAME propagation → cert SAN match & expiry & CDN-side deploy → auth/referer/IP ACL → conclusion+action.
- billing-quota: balance/arrears → resource-package instances (region/type/effective) → bill by region/item → quota read → conclusion (account-scoped)+action.
- consult-compliance-log: identify product (CDN vs DCDN/ESA) → filing/compliance status → log/monitor feature config → official anchor answer or handoff.
Each flow: read-only self-checks run automatically; only non-self-checkable decisive info is asked (ONE question); verified facts yield definite conclusion; unverified → clarify/handoff.
