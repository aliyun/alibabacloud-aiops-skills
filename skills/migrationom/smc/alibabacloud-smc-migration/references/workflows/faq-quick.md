## Workflow: FAQ Quick Answer

Trigger phrases: product overview / pricing / fees / domain / port / status explanation / resumable transfer / incremental migration / filter files / exclude directories / transit instance / bring your own license / BYOL

This file is a routing index only and contains no authoritative FAQ answers. For a general
Server/job_type=0 fact, read the exact `answer_smc_faq` command card and call it once with only the
user’s natural-language `question` and the existing literal `locked_language`. Render its complete
`message` verbatim and stop.

Matching is code-owned and exact-first. When exact and containment matching find no route, the
resolver may normalize common question wrappers and score character n-grams only against reviewed
Bundle aliases and typed scope boundaries. It accepts a fuzzy result only above the fixed confidence
threshold with a sufficient margin from every different evidence target; otherwise it fails closed
as insufficient or ambiguous. It never searches answer bodies, source documents, or model memory.

For a new request, `prepare_smc_request` performs that delegation directly; do not read this file or
the command card before the entry call. This router applies only after a typed workflow boundary.

Routing boundaries:

- Current task state or progress uses the existing status-query workflow.
- Requests for the actual amount billed use the `actual_bill` scope boundary. An unmatched question renders the localized equivalent of “No Verified SMC FAQ Answer Found”.
- An exact reviewed general question about migration duration or speed remains FAQ consultation.
- Explicit current-task failure, stuck/slow progress, exact error, or log evidence enters Stage 6 diagnosis.
- A request to change migration parameters, licensing, or resources returns to the existing staged
  migration workflow and its original confirmation boundary.
- OS migration is `OS/job_type=1`, outside this Server/job_type=0 capability. Obey the command's
  typed scope boundary; do not load OS knowledge into the Server answer.

Never pass an intent key, `knowledge_id`, or an invented internal number. Never read the packaged
JSON or the legacy shadow FAQ file to compose an answer, translate a fact, merge causes, or fill an
evidence gap from model memory.
