# CDN root-cause intel (index)

Probabilistic symptom -> root-cause -> action -> verify. Agent MUST verify via reads or customer steps; never fabricate. Intel-only answers stay probabilistic: the customer card (fixed conclusion + report + next-step sections) must present the cause as a common-cause direction that still needs verification, never as a confirmed root cause. The legacy `PRIMARY-CAUSE: probable` head is retired from customer text (internal `verdict` semantics unchanged).

## Source annotations
- `Source: official anchor <id>`: the claim follows a verified entry in the frozen official-anchor set; use that anchor's wording and numbers.
- `Source: experience judgment (not an official promise)`: front-line experience, not an official promise; numeric claims must be hedged in customer text with phrases such as "may" / "expected" (in the customer's language) and never presented as confirmed official limits.
- Generic troubleshooting entries without an inline source tag default to experience judgment (not an official promise); never promote them to official facts.

Per-area source of truth (this file is an index; each area keeps its own root-cause-intelligence document):
- the access-diagnosis area root-cause-intelligence document
- the domain-cert-config area root-cause-intelligence document
- the billing-quota area root-cause-intelligence document
- the consult-compliance-log area root-cause-intelligence document

Related: per-area handoff-boundary guidance (one document per area) and the built-in fact tables (error-code/deduction/state/threshold tables).
