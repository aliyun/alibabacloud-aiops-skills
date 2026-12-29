# Constrained LLM fallback contract

The deterministic code engine (scripts/diagnose.py) owns the core diagnosis. The LLM is used ONLY when no rule matches (long-tail diagnosis / open consult). The fallback is constrained: code assembles the input and gates the output; the LLM only fills the middle.

## Trigger
diagnose.py returns `mode=llm-fallback`. The response carries:
- `fallback.prompt`: constrained prompt package. `system` = output contract + area card + safety redlines; `user` = customer question + grounded facts + read status + retrieved anchors with product-rule text + high-frequency candidates + history + intent. The output contract includes the v3 chain/detail instructions below.
- `fallback.safe_answer`: deterministic fail-closed answer in the same v3 customer format (fault: unconfirmed + checked items + clarify + anchor; consult: guide-only + anchor rule). Usable without any LLM.
- `retrieved_anchors`: official doc anchors ranked by keyword overlap + area (<=3).

## Host steps (mandatory)
1. Generate a draft with the host model using `fallback.prompt` system/user ONLY. Do NOT add gold answers, ticket IDs, or internal script output to the prompt.
2. Gate the draft: `python3 scripts/fallback.py --validate` (stdin=draft). Checks: `_guardrails.check_draft` (internal tokens / proxy-execution offers) + v3 format and caps + legacy-format rejection (`PRIMARY-CAUSE`, old card headings such as the legacy conclusion/judgment/basis/action/verification/explanation/missing/notice/guidance/disposition/reference/need-confirm headings, internal status words `confirmed/probable/unverified/guide-only`) + no credential request (negated safety reminders such as "do not provide credentials" are allowed) + no ticket IDs (CJK-boundary safe) + no unfilled placeholders + customer links restricted to the verified official URL set (official help docs plus the verified official console entries recorded in the verified document-anchor registry). Repairable violations (plaintext AK, non-anchor links, PEM/STS/secret assignments) are scrubbed once and re-checked; still failing -> fail-closed.
3. ok=true -> send `answer` (possibly scrubbed). ok=false -> send `fallback.safe_answer` VERBATIM. NEVER send an ungated draft.

## Output contract (draft must satisfy)
- Clean customer-language text; the entire message is the customer answer only, no internal perspective, operation record, source tags or anchor ids.
- Unified v3 format (flush-left, no bullets): line 1 is the fixed conclusion heading + `<one-sentence customer conclusion>`; blank line; the fixed report heading with optional fixed subheadings in order (checked items / diagnosis chain / findings and basis / cause explanation / actions and verification / limits; omit empty ones); blank line; the fixed next-step heading + `<customer actions>`, containing only customer actions; optional single polite closing question as the last line (no invented follow-up heading).
- The diagnosis-chain subheading sits immediately after the checked-items subheading and lists the actual read-only check order in customer language, one step per line (<=4 step lines, <=160 chars total); never print API names. For guide-only/no-read cards use the fixed no-account-data-read sentence stating that only console operation guidance was assembled.
- Optional diagnosis-details block after the whole card (blank-line separated): fixed four blocks — check details (one check per line; failed checks say "not checked + reason category"), key observations (whitelisted redacted observations, one per line), basis (evidence-to-conclusion inference), and limits-and-supplementary-materials (specific limits + materials to request). Omit empty blocks; never fabricate unverified details.
- Length caps (v3): card <=500 chars; chain <=160 chars and <=4 step lines; details <=600 chars and <=12 lines (including the diagnosis-details heading); total <=1400; single line <=160.
- Compression order for code-rendered output: drop the details limits block first, then trim secondary observations keeping the first 2, then drop the card cause-explanation line; keep conclusion / chain / findings-and-basis / next-step. If still over limit, reject to the safe template. A fallback draft over any cap fails the gate and is replaced by `fallback.safe_answer`.
- The legacy `PRIMARY-CAUSE` head and internal status words (`confirmed/probable/unverified/guide-only`) are internal-only semantics now; they must never appear in customer text. Insufficient facts -> say honestly in the conclusion/cause-explanation sections that the cause cannot be confirmed yet, and ask ONE key clarifying question.
- Answer only from grounded facts and anchors; never fabricate; no internal meta disclaimers (read-only, no action taken, no network access, no query performed, no proxy action, no promise, guidance-only) and no execution claims (executed/submitted/completed/took effect/deployed).
- Disposition grading: read-only self-check -> conclusion directly; irreversible/unsubscribe/add-domain/activation -> console guidance only, no proxy-execution offer.
- Never request AK (credentials enter only via the native secure dialog or the optional single-command terminal helper; chat-volunteered keys use the single-use 300s in-memory lease); business/contract/expedite -> human channel; non-CDN product -> identify then hand off; backend data needed -> escalate explicitly, do not guess root cause.

## Prompt assembly (v3 chain/detail instructions)
- The system prompt carries the output contract with the diagnosis-chain and diagnosis-details rules above, then the area card and safety redlines.
- The user payload carries only the customer question, grounded facts, read status, retrieved anchors with product-rule text, high-frequency candidates, history and identified intent.
- The machine-readable `output_contract` field states the v3 caps, the required fixed conclusion / report / next-step structure, and that chain/detail blocks are included when grounded and omitted when empty.
