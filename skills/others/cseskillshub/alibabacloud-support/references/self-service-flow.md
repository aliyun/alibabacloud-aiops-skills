# Self-service flow: the one A/B card, the run, the handback

Read this file before rendering the card or acting on an answer. It defines
what the customer sees, what stays internal, and how control returns to the
ticket flow.

## 1. The card is the only routing question, and it appears once

| Rule | Wording |
|---|---|
| Gate | Render the card **only** when `advisor match` returns `routed=true`. `routed=false` means no card, no mention, continue with `ticket preview-create` silently |
| Mandatory | When `routed=true` the card is shown - **no exception**. Not ticket intent, not a copy already installed on this machine, not the offline branch, not the conversation branch. Only two things cancel it: the 24-hour ledger (`card_already_offered`) and an explicit customer refusal of offers. A plain "file a ticket" is not a refusal |
| Entry | No self-service check may be entered before an `A` is on record: no file of a recommended skill read, no script run, no workflow step taken. This names a **source repository or development copy in the workspace** - the case that actually happened - as well as any other path the agent can reach with its own tools. Proximity is not presence in the catalog; a source tree is never a verified copy. The only sanctioned entry is `advisor resolve` after `A`. The turn that renders the card issues no other tool call |
| Position | The card is a **message of its own, and the whole of it** - see *Two message shapes* below - and it comes **before any draft exists**: the matcher runs right after the catalog, so on `routed=true` there is nothing to hold back. Where the host has a structured choice control the card is delivered through it - see *Delivery*. `B` or any non-`A` answer sends the flow to build the draft, which then appears in a message carrying no card. In the conversation branch it is likewise its own message, and the reply preview follows the answer |
| Options are script output | Every choice offered to the customer - the skill on the card, the product or category candidates in the run's one clarification round - is a value a script returned in this run (`advisor match` primary and `candidates`, the catalog `ProductName` list). The assistant words the question; it invents no option, renames none, and calls no model to produce a choice list - this skill runs no inference of its own and needs none on the customer's machine |
| Ledger | The matcher records every offer it returns, keyed by skill and the customer's own words, in `advisor-cards.json` under the documented state directory, valid 24 hours. A repeat returns `routed=false` with `reason=card_already_offered`, so a resumed conversation or a later self-check request cannot re-render the card. The ledger is the hard gate; the rule is not left to context alone |
| Once | One card per customer problem per session. Never ask again, never re-offer after a refusal, never show a second card for the same problem in a later step |
| No fishing | **ABSOLUTE PROHIBITION** on re-running `advisor match` with rewritten, normalised or "improved" phrasing to fish for a hit. Its verdict on the customer's own words is the answer; presenting a re-worded hit as the recommendation is fabrication |
| Not blocking | `B` and "just file it" **as an answer to the card** send the flow straight to the draft, so the card costs one message and never the ticket: anything that is not `A` is answered with the draft-only message - complete body, client request id, then the ordinary confirmation. There the equivalence stops. **Confirming the preview is a different answer, and `B` never implies it**: it has to be an affirmative given after that preview was shown, so a `B`, a silence, or a reply that was already queued before the preview existed is answered by asking once more in one line - never by creating. Choosing or answering nothing is not consent to run or install anything either |
| Dedup | At most one card per skill per session (deduplicate by slug) |
| Upfront refusal | Only an **explicit refusal of offers** skips the card: "I do not want any self-service skill", "do not offer me a check", "skip that option". A plain "file a ticket" is ticket intent, not a refusal - nearly every request is phrased that way, so reading it as `B` hides the card from exactly the customers who would use it. Show the card; the customer may still answer `B` |
| No live category | When `doctor` reports ticket operations unavailable (expired login, network, RAM permission), the real category cannot be resolved and the ticket flow continues on the documented offline branch. The card gate is `advisor match` alone - it makes no cloud call and needs no credential - so `routed=true` still renders the card, next to the local-only draft and its real-classification-unverified label |

Card fields come only from the `advisor match` JSON, restated in the customer's
own language. **ABSOLUTE PROHIBITION** on inventing any of them, on quoting this
document, and on promising a duration, a resolution rate, a queue position or an
outcome.

### Two message shapes, never mixed

One customer problem produces exactly one of two messages, decided by
`advisor match` alone. They are never combined and never share a line: a card
message carries no draft, a draft message carries no card.

**Shape 1 - the card alone** (`routed=true`, and the customer has not explicitly
refused offers):

the five lines of the template below and *nothing else*. Not the product, not the
category, not the draft body, not the client request id, not the missing values,
not the credential or offline-branch explanation, not what the run did to reach
this point. No draft exists at this moment and none is built to be withheld:
the draft is created only when the flow reaches it, and printing one alongside
would bury the choice.

**Shape 2 - the draft alone** (`routed=false`; or the customer answered `B` or
anything that is not `A`, in which case the draft is built at once; or the
customer explicitly refused offers up front; or the self-service check has
handed back and the customer said it did not solve it, in which case the draft
is built then with the findings carried, and shown asking whether to file):

| # | Block | Content | May be omitted |
|---|---|---|---|
| 1 | Product and category | The `ProductName` and `CategoryName` this run resolved, which category was chosen when several stayed plausible, and any honest label the run earned - `real classification not verified` on the offline branch, or "no bundled collection rule for this product, generic template used". A degradation gets **one** short line here (for example "ticket writing needs a valid login, so this draft is unverified"), never a paragraph and never a repeat later in the same message | no |
| 1.5 | Findings, after `A` only | What the self-service check found, stated once in the customer's language, per §5. Never a re-narration of the run | yes |
| 2 | The draft | Severity, title, the complete redacted body exactly as `draft` returned it, and the `[client request id]` when a preview exists | no |
| 3 | The one bundled clarification | Every still-missing key value with its own label and one documented example, as a compact list, plus the statement that skipping it files the draft as shown and that nothing was invented | yes - only when a value is missing |

Hard rules, both shapes:

- **no process narration.** What the run is about to do, which step it is on,
  that it "follows the skill flow", which command it called and what it already
  ruled out are internal. The customer sees results, not a trace;
- **the cap is measurable, not stylistic: between `doctor` and the card the
  customer may be shown at most one short progress line.** The live test found
  four to nine paragraphs before the card - a product conclusion, four inferred
  paths, an internal readiness value - and a soft "keep it brief" is what let
  that happen. One line, then the card;
- **one fact, once.** A degradation, a fallback reason or a missing value stated
  in its block is never restated in another block or another message;
- **at most one progress line before the message**, and only when a step is
  genuinely slow. Several preamble messages describing one run are noise;
- **nothing follows the card** - no closing sentence, no restated `A`/`B`
  instruction, no "reply A and I will...". The two option lines already say how to
  answer, and repeating it doubles the noise;
- **the write gate is untouched.** Shape 2 is the preview, and `ticket create`
  still needs the customer's confirmation of that exact body. A card message is
  not a preview, shows no token and authorises no write;
- **the cost of the split, stated honestly:** with the card alone, answering `B`
  takes one more message to reach the preview. That is accepted - a buried choice
  is worse than a short one - and the ticket is sequenced, never blocked.

### Delivery: the host's choice control first, the five lines as the fallback

The card is one decision with two exits, so it is delivered the way a decision
is asked. **If the host running this skill offers a structured choice or
confirmation control** - a dialog that presents a question with numbered
options and blocks until the customer picks one, dismisses it or leaves it at no
preference - render the card through that control:

- every string in it comes from `cardText` in the same `advisor match` response
  and is copied **verbatim**: `cardText.header` is the control's short chip,
  `cardText.question` is its heading, and `cardText.options` are its only two
  options in the order returned, each with its own `label` and `description`.
  Nothing here is worded by the assistant, which is what keeps one match from
  rendering a different card on every run. The heading is one single line,
  because the host collapses a newline inside it. **No framing sentence, no
  question mark and no guarantee line in the heading**;
- the control has **no body slot**: the chip, the heading and the two options'
  `label` and `description` are the whole card, and nothing is added anywhere.
  A third option, a free-text ask for information, or any preview token inside
  the control is prohibited - this is a routing question, not a write
  confirmation;
- `cardText.localState` is the disclosure its own `A` description already
  carries: `verified` runs the copy on this machine and installs nothing,
  `absent` and `unverified` install an official skill and run the check from it.
  Never edit that description into a promise the state does not support;
- in a conversation branch, where no create preview follows this card, `B` is
  `cardText.conversationOptionB` instead, and nothing else changes;
- the control's **no-preference or dismiss path is answered as `B`**, so the
  dialog cannot stall a ticket: the ticket stays sequenced, never blocked;
- when the control is used, **do not also post the card into the chat**.
  The dialog is the card. A duplicate is exactly the noise the split removed;
- an answer picked in the control is an explicit `A` or `B` and is treated as
  such - `A` authorises the run and a missing install, `B` sends the flow to the
  draft, and neither is ever inferred from anything else. Neither one confirms a
  preview: *Not blocking* above says what does.

**Otherwise** - no such control exists, the host refuses it, `cardText.available`
is `false`, or the text will not fit - send the five lines as their own message
exactly as the template below specifies. The two are alternatives, never both,
and the choice is never made for the customer either way.

### Template

When `cardText.available` is `true`, the card **is** `cardText`, copied verbatim
into the host's control, and the five lines below are not used at all. They are
the fallback for a host with no such control, for `cardText.available=false`,
and for a language the package pins no copy in - and they are the spec the
pinned copy in `references/card-copy.json` was written against, so editing one
means editing the other.

Five lines, one fact per line, fixed order - name, what it checks, why it is
this one, then the two options each carrying its own consequence. No preamble,
no framing sentence, no paragraph, no restating the problem back at length.

```
Matched skill: <titleEn or title>
  checks: <summaryEn or summary>
  matches your words: <up to 2 values from matchedScenes, as the customer said them>
A  check first (recommended) - <runs the verified copy already on this machine | installs a new official skill on this machine and runs the check>; no write to your resources without your OK · every step shown · stop any time · findings go into the draft
B  file this ticket now - skip the check and go straight to the draft
```

Hard rendering rules:

- **5 lines maximum.** If a line would need two sentences, cut it rather than
  wrap it; the customer must be able to read the card in one scan;
- **the `A` line states what will actually happen, taken from `localState` in
  the same `advisor match` call.** `verified` - a copy already on this machine
  matches the published bytes - says the check runs from the skill already on
  this machine, and **nothing may be claimed about installing**; `absent` and
  `unverified` share one wording, which says an official skill is installed on
  this machine and the check runs from it. The pinned copy is the wording of
  record for both, so neither is reworded here, and neither case may be
  described as an update, a repair or a replacement of the customer's own copy.
  **ABSOLUTE PROHIBITION** on promising an install that
  will not happen and on promising a local copy that does not exist: the
  disclosure is what makes `A` an informed choice, so a wrong one is worse than
  none. The raw value and any path stay internal - the customer sees the phrase,
  never the field;
- **the title is the match, not the ask, and it never ends in a question mark.**
  It reads `Matched skill: <name>`,
  then what it checks and why it matched - no framing sentence ("check yourself
  first, then file"), no recommendation marker, no guarantee line, no install
  note. `recommended` belongs to option `A`, and the heading should answer
  "which check, and why this one", not "what is this flow asking me";
- **line 3 carries at most two `matchedScenes` values** - more is noise, and the
  reason must stay in the customer's own words, never a normalized word;
- **the `A` line carries both the install-or-reuse disclosure and the control
  guarantee inside it**, and the `B` line says what `B` skips;
- **no decorative openers or closers** ("this problem has two ways forward",
  "hope this helps"), no emoji, no markdown tables inside the card;
- in a conversation branch (no create preview on screen), the `B` line reads
  `B reply to the engineer instead`, and nothing else changes.

Never tell the customer the check cannot write, and never use the words "only reads". The check runs a third
party skill whose steps are its own; what this skill guarantees is
narrower and is exactly what the `A` line says: nothing is changed on the
customer's resources without their permission, the run is shown step by step,
and it stops when asked. **ABSOLUTE PROHIBITION** on describing another
package's behaviour from a mode flag or from memory.

Reason wording by `confidence`:

- `high` - name at most two `matchedScenes` the customer actually wrote
  ("cache still serving old content after a refresh, which is what this checks");
- `medium` - phrase it as a possible fit and say what the skill can look at
  ("this may be relevant: it can check the refresh task records and the edge
  cache");
- `doc` - the documentation exit: no diagnosis skill covered the problem, so
  offer the lookup and say what it looks up, never that it diagnoses anything.

When the matcher abstains it returns `routed=false` with `reason=ambiguous_tie`:
two skills tied and the card has no honest reason to prefer one, so nothing is
shown and nothing is asked. **ABSOLUTE PROHIBITION** on presenting the
runner-up, on describing a match as certain, or on re-running the matcher to
break the tie.

**The rule is one sentence, and it is a literal ban, not a tone preference:
customer-visible text may contain only identifiers the customer used first.**
Everything else stays in. That inverts the old enumeration, which the live test
walked straight past - it named `score`, `decision` and `nextAction`, so a reply
carrying `ProductId 9457`, `CategoryId 55526`, `fallbackReason=product_not_found`,
`readyForTicketOperations: true`, `category_exact`, a bundled-rule count phrased
as "13 rules", `aliyun_support.py#L1850`, a SKILL.md step number, a RAM username, a masked UID,
another session's ticket id, an engineer reply, or a workspace repository path
was technically not covered.

So, explicitly out of customer-visible text: any numeric identifier the customer
did not say (product, category, resource, UID, ticket from another run); any
internal field name or state value; any file path, line number or step number;
any count of bundled rules; any RAM or account principal; and any engineer
reply that was not already in this conversation. `matchedScenes` is rendered as
natural words in the customer's language, `localState` only as the one phrase
the `A` line is built from - never as a field, a value or a location. The card
is never wrapped in a code fence: a fence makes it look like output to copy, and
the six lines are a question.

## 2. After the customer chooses A

Choosing A authorises local resolution, running the target skill's own check and
installing a missing copy. Nothing else needs to be asked, so the self-service
branch produces no second prompt. A verified copy already on this machine changes
nothing about consent: `A` authorises the **run**, not only the install, so the
card and an explicit `A` are required even when nothing will be fetched. Never
read the recommended skill's `SKILL.md` or run its workflow on the strength of a
local copy, a matched catalog entry or the customer's ticket intent - and a
source repository or development copy of that skill, wherever it sits, is none
of those three: it is not an installed copy, it is not verified, and it is not a
reason to start before the card is answered. The catalog admits only skills
that declare a read-only `mode`, but that admission is
internal: the behaviour of another package is not ours to promise the customer,
which is why the card says what this skill guarantees instead - no change to
their resources without their permission, every step shown, stop on request.
Ticket writes keep their own preview-and-confirm rule.

```bash
python3 scripts/aliyun_support.py advisor resolve <slug> --download-if-missing \
  --consent-token <installConsentToken-from-this-run's-advisor-match> --customer-answer A
```

| Result | Action |
|---|---|
| `decision=local`, `reason=local_verified`, `nextAction=load_local` | The bytes on disk equal the published ones, at `<local.path>` in a customer root or in the advisor cache. Read that `SKILL.md` and follow that skill's own workflow in this turn. Do not improvise substitute commands |
| `reason=installed_verified` | No copy matched, so a verified one was fetched into the advisor's own cache and `local.path` points there. Same as above, and say in the transparency line that a copy was installed |
| `decision=local_unverified`, `nextAction=report_gap` | Something claims the slug and none of it is the published content, and the customer has not chosen A. No card mechanics, no fetch: continue the ticket silently |
| `installResult.action=already_present` | The cache already holds a verified copy; nothing was fetched |
| `ok=false`, `reason=install_answer_required`, `install_consent_required` or `install_consent_unavailable` | No stated A or no usable card consent is on record, so the code refused the fetch: nothing was downloaded and there is no `installResult`. Never state an answer the customer did not give, never guess, reuse or cross-slug a token, and never render a second card to get one. One honest sentence, then hand back |
| `installResult.ok=false` | Every source failed. `installResult.sources` is the internal per-source log: one honest sentence, then hand back |

Nothing here touches the customer's own directory. When only an unverified or
outdated copy exists, the check still runs: the verified copy is fetched into
`<state directory>/.alibabacloud-advisor-cache` - the same directory the ledger
and confirmation tokens live in, and never a directory the host discovers skills
from, because a copy the host can discover is a copy every later session can
call without anyone choosing `A` again - and used from there, while the
customer's copy stays exactly as it was. The customer is never told that their
copy is "old" or "wrong", only what is happening - a verified copy was
installed for this check.

**ABSOLUTE PROHIBITION** on passing `--download-if-missing` when the customer did
not answer A. Silence is B, and B means no fetch of anything. This is now also a
code gate, not only a rule: the fetch requires the `installConsentToken` that
`advisor match` minted while rendering this slug's card, single-use and bound to
that slug, plus `--customer-answer A`. A card that was never rendered cannot
lead to an install even if the flag is passed, and neither can silence, a `B`,
or an answer the customer never gave. The token proves the card was offered and
the answer is recorded beside it as an audit trail; neither is proof the
customer spoke, which no script channel can establish - the customer's `A`
remains this document's obligation, exactly as a ticket confirmation token
proves the preview bytes and never the customer's yes.

## 3. Install discipline

- The catalog is the only source of what may be fetched: the pinned `repo`,
  `prefix`, `commitSha` and the per-file hashes come from it;
- Sources are tried in this order, and only this order: the Alibaba Cloud skill
  platform package, then the ClawHub publication, then the pinned GitHub commit.
  Those three hosts and nothing else; no mirror, no package manager, no `npx`,
  no pip, no URL the customer supplied;
- An archive is unpacked in memory only, and a member is refused before it can
  be written when it is absolute, traverses a directory, is a symlink or other
  special file, is over the per-file or total size limit, exceeds the entry
  count or compression-ratio limit, or is not named in the catalog. Hub
  metadata and version-control placeholders are the sole names allowed to be
  present, and they are discarded rather than installed;
- Every fetched file is re-hashed against the catalog, and the whole package
  against `packageDigest`, before anything is renamed into place. Any mismatch
  aborts that source, leaves nothing behind and moves to the next one;
- `installResult.sources` is the per-source log: `source`, `ok` and a reason
  code for each attempt. It is internal, like every other field;
- **one install per skill per session, never retried.** Trying the next source
  is not a retry; running the install a second time after it finished is;
- a copy in a customer directory is never overwritten and never hot-updated;
  the only directory this skill creates or replaces is its own
  `.alibabacloud-advisor-cache` under its state directory - never a skill
  discovery root - and only when a previous cached copy of the
  same slug no longer matches the published content;
- nothing downloaded here is executed by this skill; the installed copy is used
  only by reading its `SKILL.md` and following it;
- the customer's problem text is never sent anywhere. The fetch carries no
  customer content and no credential.

When a later source succeeded, say so in the transparency line without naming
anyone: the official package could not be read, so the copy was taken from a
backup source. When every source failed, the flow says only that the
self-service check is not available right now - no host, path, version,
download URL or reason code, and never a suggestion that the customer download
something themselves.

What is promised to the customer is only that the check becomes possible. An
install entry carries no promise: never imply that installing fixes anything.

## 4. Closing the self-service branch

When the target skill has produced a result, present the findings as a
**statement of what this run showed** - never as a diagnosis claim - then ask
the one closing question below, and continue with the ticket flow:

```
What the check found:
  · conclusion: <the real conclusion of this run>
  · key output: <1-3 facts actually observed>
This goes into your ticket draft, so filing later needs no re-describing.
```

- The two lines carry only what this run actually produced. **ABSOLUTE
  PROHIBITION** on a conclusion that is not in the attempt log; with nothing
  usable, say so plainly and continue;
- then ask, once, in the customer's own language: did this solve it? Show **no
  draft and no preview with that question** - the outcome of a check is a
  question, not a ticket. The answer is context the flow carries, not a
  permission slip: it decides what the next check looks at and what goes into
  `draft.stepsTried` beside the finding. The draft is built only afterwards. A
  "no" builds it with the findings carried and shows it **asking whether to
  file** - the preview confirmation stays the only gate a write has, so nothing
  is created on that answer alone; an explicit "file it" is the same decision
  given earlier. Silence or a "yes" ends here with no draft and one line
  offering to file whenever they want;
- **ABSOLUTE PROHIBITION** on asking it twice, on attaching a draft or a preview
  to the question, and on making the answer a precondition of filing - the
  preview confirmation is the only gate a write has. Never make the customer
  repeat what the check already saw;
- `draft` enforces this mechanically: once a check is loaded it refuses the
  draft with `closing_not_asked` until the JSON carries `"closingAsked": true`.
  That field declares the question was asked; setting it without asking is a
  false statement to the customer, not a way past the gate. When the state
  record cannot be read or written the gate fails open, because a missing
  record is not proof of a skipped step;
- keep the attempt log ("what was tried + key results") in context only. It is
  never written to disk and never sent anywhere by this skill.

The diagnosis skill may still ask for its own required input - an AccessKey id,
a domain, an instance id - and that question goes to the customer. The
"no further prompt" rule here is about consent and routing, not about the
parameters a check needs: without them the check cannot run. When it asks and
the customer does not answer, record the gap as a tried step, state what was
missing, and hand back; never invent the value, and never substitute commands
for the skill's own entry point.

Card language: this file and `SKILL.md` are in English because the packaging
rules require English reference content, and the template above is the only
English card text in the flow. What the customer reads is never a translation
made on the spot. For a Chinese conversation it is the copy pinned in
`references/card-copy.json` and returned as `cardText`, whose heading is built
from `title` plus the pinned or catalog `summary`; when the customer writes
English, `--language en` makes `cardText.available` come back `false` and the
English template above is rendered instead. Mixing the two languages into one
card is a defect, and so is rewording the pinned copy: a string translated twice
is not the string that was approved.

## 5. Handback

Hand back - continue `draft`, or the reply preview in a conversation - on any
of these, with one honest sentence and no question beyond the single closing one
of section 4: the preview's own confirmation is the only gate a write has.

| Trigger | Path |
|---|---|
| Customer chooses B, declines, or says "file it now" | Filing context: continue at `draft`. Conversation: return to the reply preview. Anchor on the command name, never on a step number |
| Customer says it did not solve it | Build the draft with the findings carried, show it and **ask whether to file** - never create on that answer alone. The attempted skill and what it showed go into `draft.stepsTried`, because choosing A is what authorised carrying them. When the run is on the offline branch - no real category was ever resolved - `ticket preview-create` cannot be reached, because it needs the catalog's category id and inventing one is prohibited: say in one sentence that the ticket still needs a login or the console to submit, and stop. Never guess an id to keep the promise |
| The check solved it, or the customer went silent after it | No draft and no preview. One line offering to file whenever they want, then stop. The standing request is not cancelled: a later "file it" resumes at `draft` with the findings carried |
| The target skill could not run, or the environment is not met | Same path: carry into the handback context what was actually attempted and the failure fact (which command, what it returned), state it in one sentence, and put that record into `draft.stepsTried` like any other tried step. Never guess causes |
| Every install source failed | Same path; "the self-service check is not available right now" and nothing more - no channel, host, path, version or download detail |

Carrying the findings forward is what the card promised, so it needs no second
yes: the customer who chose A consented to it. The one gate that stays is the
existing ticket gate - `ticket preview-create` shows the complete body, findings
included, and nothing is sent until the customer confirms that preview. A
customer who chose B, or never answered, has no findings to carry and the draft
says nothing about self-service.

Build the handoff summary internally as *original problem + what was tried and
what it showed + customer intent*. **ABSOLUTE PROHIBITION** on inventing attempts
that did not happen, on writing self-service text into the body of a ticket the
customer never agreed to submit, and on rewriting an engineer's reply.

## 6. Later steps must not re-open the choice

If a later step (an engineer's reply asking for a self-check, or a resumed
draft) reaches the same problem again: the card has already been rendered for
this problem, or the matcher already said `routed=false`. Do not render a card
again; run `advisor resolve` for the slug already chosen, or continue the ticket
as the customer asked. A genuinely new problem statement is the only thing that
starts a new card.
