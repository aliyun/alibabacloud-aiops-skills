# Degraded output playbook (CDN)

When reads return empty/NotFound/Forbidden under the current credential, or a probe cannot run:
1. In customer language, state plainly what is currently unconfirmed (for example "currently unable to confirm ...", phrased in the customer's language), and never fabricate.
2. Deliver a customer-runnable layered self-check checklist (console paths + official anchors), ordered by the area's investigation chain.
3. Give high-frequency root-cause directions as possibilities only (for example "possible directions include ..." or "expected to need checking ...", phrased in the customer's language), never as a confirmed cause.
4. Name escalation conditions and the customer-visible channel (human/backend/business) for invisible factors (risk-control/quota-approval/node-offline/filing-access); neither confirm nor exclude them.
5. Responsibility separation: for ICP/403/504, instruct origin-direct test (bind origin IP / Host-header node test) to separate origin vs CDN vs backend before concluding.
6. When more information is needed, ask only ONE key follow-up question; do not turn the answer into an interrogation.
7. Keep the whole message customer-only; no internal mechanics, no script names, no internal state labels, and no operation-record block.
