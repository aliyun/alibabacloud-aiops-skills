# Customer-facing output rules

The only customer-visible text is the skill's `answer` field. Send it verbatim.

## Never show

- Session/thread ids, conversation ids
- `v1` / `v2` / pipeline / capability-card names
- `mode` / `rule` / `area` / `verdict` fields
- Evidence ids (`ev-v2-*`)
- API names (`cdn:DescribeCdnDomainDetail`, `alidns:DescribeDomains`)
- Credential state, CLI/profile names, RAM/account ids
- Provider payloads, raw CNAME values, raw record values
- An "evidence chain" table or API-level debugging table

## Bad example

```text
(session cdn-example, using the v2 capability-card pipeline)
evidence chain (4 independent evidence items):
1. .cn authoritative name server ...
2. cdn:DescribeCdnDomainDetail ...
3. alidns:DescribeDomains ...
credential_state: ok (using the default CLI credential chain)
```

## Good example

The literal section headings are fixed Chinese strings declared in the output-template registry and rendered by code; the example below uses English glosses in angle brackets for readability.

```text
<fixed conclusion heading>: CNAME resolution chain checked; no onboarding fault found.

<fixed report heading>:

<checked-items subheading>: domain state, CNAME assignment, DNS record, public DNS.

<diagnosis-chain subheading>:
1. Domain state and CNAME assignment (read-only API)
2. DNS record comparison (read-only API)
3. Public DNS recheck (public DNS)

<findings-and-basis subheading>: configuration matches public DNS resolution; the onboarding path is healthy. The DNS record value matches the CDN-assigned value and public DNS resolves to that CNAME, so the onboarding path is judged healthy.

<cause-explanation subheading>: configuration and public resolution corroborate each other, which indicates no problem in the CNAME onboarding path.

<limits subheading>: this result reflects configuration and resolution at the current moment and cannot cover later changes or other layers such as origin, certificate and cache.

<fixed next-step heading>: Please retest with the same domain; if the symptom persists, continue checking origin, certificate or cache.

<diagnosis-details heading>:

<check-details subheading>:
Domain state and CNAME assignment (checked).
DNS record comparison (checked).
Public DNS recheck (checked).

<key-observations subheading>:
Accelerated domain is currently online (running).
DNS record type is CNAME.
DNS record value matches the CDN-assigned value.
Public DNS resolves to the CNAME record.

<basis subheading>: key observations such as domain state, record type and match, and public DNS corroborate the checked items, so the diagnosis conclusion above follows.

<limits-and-supplementary-materials subheading>:
This result reflects only the state at check time and covers neither later changes nor origin, certificate or cache layers.
For further confirmation, provide permissions, configuration screenshots or occurrence times related to the layers that could not be checked.
```

(For readability, the example omits trailing spaces; in actual rendering, every non-final item line under check details / key observations ends with two ASCII spaces, a Markdown hard line break. The diagnosis chain keeps the numbered-list `1.`, `2.` form without trailing hard-break spaces.)

## Unified format (mandatory)

- Top-level lines are flush-left, no bullets: fixed conclusion heading + one-sentence conclusion, blank line, fixed report heading (optional subheadings in fixed order), blank line, fixed next-step heading addressed to the customer.
- Optional report subheadings (v3, in fixed order): checked items / diagnosis chain / findings and basis / cause explanation / actions and verification / limits.
  Omit any subheading with no content; never print an empty heading. Every card and detail
  subheading is an independent paragraph preceded by a blank line (`\n\n`), not directly
  adjacent to the previous section.
- The checked-items subheading lists only actually checked evidence labels; omit it for guides/limited
  cards that read no account data.
- The diagnosis-chain subheading sits right after the checked-items subheading and gives the
  read-only check order + means in customer language (API → customer phrase; public DNS → the fixed
  public-DNS-recheck phrase). v3 renders each step on its own numbered line under that heading
  (≤4 step lines, ≤160 chars total). For guide-only / no-reads cards it is the fixed single
  sentence stating that no account data was read and only console operation guidance was assembled.
- Every list-like block is one item per line (v3): chain steps, check-detail items,
  key-observation items and actions-and-verification steps each occupy an independent flush-left line.
  For those three subheadings, every non-final item line ends with
  two ASCII spaces (Markdown hard line break). Chain steps stay a numbered list (`1.`, `2.`,
  …) and do not get trailing hard-break spaces.
- An optional diagnosis-details block follows the whole card (after next-step / closing question)
  with a blank line, expanding check details (one check per line) / key observations (whitelisted
  redacted observations, one per line) / basis (evidence→conclusion inference sentence) /
  limits and supplementary materials (specific limits + materials to request); failed checks are stated
  honestly as a not-checked label + reason category. Each detail subheading also has a blank line before it.
  Omit the block when empty.
- Observation whitelist (redacted; no domain/CNAME/account/credential/raw error codes):
  certificate expiry date / remaining days / deployment state; 5xx/403/404 counts and
  ratios within the check window (say the fixed "last 24 hours" wording only when the evidence declares a 24h
  window); refresh/preload quota remaining/limit; DNS record type and match/mismatch
  against the CDN-assigned value (never the raw value), public DNS resolvability; domain
  online/stopped/not-added; resource-package remaining percentage and arrears flag.
- Length caps (v3): card ≤500 chars, chain ≤160 chars and ≤4 non-empty step lines, details
  ≤600 chars and ≤12 non-empty lines, total ≤1400, single line ≤160 (including trailing
  hard-break spaces). Blank lines are not counted toward line caps; character caps are
  unchanged. Over-limit text is deterministically
  compressed (drop the details limits-and-supplementary-materials block first, then trim secondary
  observations keeping the first 2, then drop the card cause-explanation line; keep conclusion /
  chain / findings-and-basis / next-step) or rejected to a safe template.
- The fixed next-step line must start with the fixed polite customer-address phrase (the Chinese
  word for "please") and contain only customer actions.
- When customer input is needed, append one polite closing question (e.g.
  "To help narrow this down, could you provide ...?" in the customer's language) as the last line,
  without a follow-up heading.
- The limits subheading carries only customer-relevant boundaries (coverage, uncertainty, what still
  needs checking). Never internal read-only / not-executed / no-promise disclaimers.

## Banned legacy headings and internal wording

Never emit these legacy headings or internal status/meta words in customer text:
the legacy top-level heads for conclusion / judgment / basis / action / verification / explanation /
missing / notice / guidance / diagnosis hint / handoff guidance / operation / entry / operation steps /
risk and impact / needs supplement / guidance-only / disposition / reference; `PRIMARY-CAUSE`;
status words `confirmed` / `probable` / `unverified` / `guide-only` (and their Chinese equivalents as
verdict labels); internal meta phrases stating that this round was read-only, that no write was
executed, that nothing was queried or read, that no proxy action is taken or promised, that guidance
only is provided, zero action decisions, no result verification, or missing assumption assessment.
Also never claim execution (executed / submitted / completed / took effect / deployed).

Exceptions for the enriched format (v3): check-details / key-observations / basis /
limits-and-supplementary-materials are allowed as subheadings INSIDE the diagnosis-details block (the
basis heading is still banned as a card top-level head). Legacy fixed cards may still use the legacy
findings / actions-and-verification / limits headings; new code-rendered cards use the v3 names. The
fixed guide-only chain sentence stating that no account data was read and only console operation
guidance was assembled is a sanctioned customer-facing process description, not an internal
"not read" meta disclaimer. The diagnosis-chain and diagnosis-details headings are whitelisted; they
must still contain no API names, internal ids, paths, credential words or raw record values.

### Controlled credential-input guidance exception (F-10)

**Scope (only the `credential_guidance` renderer).** When
`output_gate.scan_output_text` is invoked with
`renderer='credential_guidance'` (equivalently `renderer='credential-guidance'`, or
the `renderer` source marker that `credential_guidance.render` returns), the fixed
credential-setup guidance may contain exactly these sanctioned forms and nothing
else:

- the dynamic single line `cd "<skill-root>"` (the resolved skill root);
- the single setup command `python3 -B scripts/credential_setup.py --socket-dir ~/.cdn-cred --auto-broker`;
- the fixed directory `~/.cdn-cred`;
- the fixed completion cue (the Chinese word for "completed");
- the fixed no-account-data-read phrase (the Chinese sentence stating that no account data was read).

**Reason.** The credential-setup guidance is a deterministic render of the
validated credential-guidance registry, and the customer must run
the terminal command in the skill directory with the fixed socket directory: the
absolute skill root, the command and the completion cue are unavoidable for the
customer to finish the setup. No other customer text (diagnosis cards, fallback,
runbook, screenshot guide, operation guide, notices) needs any absolute path,
internal command or completion cue, so the exception must stay sealed to this
renderer.

**Counter-example boundary.** The same words stay rejected outside the exception:
the identical guidance text scanned with `renderer=None` (or `renderer_slugs(None)`)
still yields `output/absolute-path` and `output/execution-claim`; the same text
claimed under any other renderer identifier is still rejected; inside the
credential guidance renderer any other absolute path (`/Users/...`, `/opt/...`), any
other script command, any other `--socket-dir` value, any URL, credential value or
customer-identifying form is still rejected; the completion cue (and the other execution
claims) stays rejected in every other customer text.

If the answer is insufficient, ask only the question returned by the skill. Do not invent an evidence chain, API table, or conclusion.
