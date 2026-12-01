# Self-service skill catalog

Data specification for `references/selfservice-skills.json`, the packaged list
of published read-only diagnosis skills that the advisor can recommend and,
after an explicit customer choice, install.

Single source: the script reads this file once per run and validates the whole
document. There is no fetch, no cache, no merge, and no partial load: an
invalid file yields an empty catalog, the run reports `routed=false` and the
ticket flow continues untouched. A `[WARN]` line on stderr records the cause;
stdout stays one JSON document.

## 1. Entry fields

| Field | Required | Description |
|---|---|---|
| `slug` | yes | Published skill identifier; dedup key, display key and the `advisor resolve` lookup key |
| `title` / `titleEn` | yes | Skill name for the recommendation card, in the customer's language. One of the two is always rendered; neither is an internal code |
| `summary` / `summaryEn` | yes | One-line capability statement in customer language. No internal terms, no promise of outcome |
| `scenes` | yes | Scene words matched as substrings after normalisation. These are what matching sees, so synonyms belong here |
| `excludes` | no | Veto words. Any hit removes the entry from consideration entirely |
| `doc_fallback` | no | Exactly one entry may set this to `true`: the documentation exit. It never competes with a diagnosis entry and is offered only when none matched and the customer used documentation phrasing of its own |
| `weight` | no | Ranking weight used on equal scores, default 1 |
| `mode` | yes | Must be `read-only`. Any other value rejects the whole document. This is an internal admission gate only: the card never repeats it, because another package's behaviour is not this skill's to promise |
| `product` / `suite` | no | Reporting labels; `suite` is echoed as `suiteHint` |
| `version` | targets | Baseline version of the published skill, taken from the package itself (`SKILL.md` frontmatter, else `references/manifest.json`). `advisor resolve` keeps a local copy only when its version is comparable and at least this value; empty means "no pinned release". Two entries (`alibabacloud-tls-cert-diagnosis`, `alibabacloud-website-malware-check`) publish no version source anywhere in the package, so 32/34 are version-comparable and those two resolve as `local_unversioned`: their local copy is always kept and never re-fetched |
| `install` | yes | Coordinates for the customer-facing entry points: `clawhub` (`sdk-team/<slug>`), `github_path` (`skills/others/cseskillshub/<slug>`) and `command_or_url` (public skills.sh command). `github_path` and `command_or_url` are mandatory. The fetch path needs no platform coordinate: the archive URL is built from the slug, and the three sources are tried in the order the flow document fixes |
| `integrity` | yes | Pinned-source block, see section 3 |

## 2. Matching rules as implemented

1. Normalisation: NFKC (full width to half width) then lower-case then
   whitespace squeeze, applied to both the input and every scene word;
2. `excludes` veto runs before scoring and is absolute - evidence cannot
   outvote a veto;
3. **A product-name word is a gate, not evidence.** Words that name the product
   or the package - `product_terms`, the `product` label and the tokens of the
   slug, e.g. `cdn`, `oss`, `help`, `doc` - weigh zero for that entry, so a
   question about an unspent CDN request pack scores nothing on a refresh skill.
   They are dropped from `matchedScenes` too, which means the reason shown on
   the card is always a symptom the customer wrote;
4. Evidence weight is the rarity of the remaining scene words across the
   catalog: a word declared by at most 3 entries weighs 1.0, by at most 6 0.6,
   more 0.3 (`RARITY_EXCLUSIVE_MAX`, `RARITY_COMMON_MAX`). Repeated words in the
   file are collapsed at load, so one phrase can never count twice;
5. Threshold depends on whether the ticket's own product family matched:
   `EVIDENCE_MIN_IN_FAMILY` (1.0) inside it, `EVIDENCE_MIN_CROSS_FAMILY` (2.0)
   outside, because a recommendation for another product is the mistake the
   customer feels. A `product_gated` entry is considered only inside its family.
   `confidence=high` at `EVIDENCE_HIGH_CONFIDENCE` (2.0) or more, else `medium`;
6. Ranking: evidence desc, family first, then `weight` desc, then fewer scene
   words, then slug. **An exact tie with the leader abstains**: `routed=false`,
   `reason=ambiguous_tie`, and the tied entries are returned as `candidates` for
   the internal log only. A card has to say why this skill, and a tie has no
   answer, so guessing is worse than silence;
7. **The documentation exit is decided here, not by the model.** When no
   diagnosis entry qualified, the single `doc_fallback` entry is offered if -
   and only if - its own documentation cues reach `DOC_EVIDENCE_MIN` (1.0),
   reported as `confidence=doc`, `reason=knowledge_consult_default`. Handing
   this choice to a model was measured and rejected: given a candidate pool that
   contains the documentation skill, it picked documentation for 25 of 29
   questions whose real problem was a broken resource nobody covers. Cues are
   lookup phrasing - where to read something, how to configure something, what
   an error code means; a bare symptom word equivalent to "it errors" is
   deliberately not a cue, or every failed login would come back as a
   documentation recommendation;
8. `alternatives` holds at most 2 entries above the threshold. `--candidates N`
   (N up to 5) additionally returns the ranked above-threshold set, which is the
   measured recall ceiling of the vocabulary.

## 3. Integrity model

Each entry pins the exact published content it is allowed to install:

| Key | Meaning |
|---|---|
| `commitSha` | Full 40-hex commit of `repo` that the tree and every file are fetched at. Branch names are never used |
| `repo` | `owner/name`, resolved from the catalog itself, never guessed |
| `prefix` | Directory inside the repository holding the skill |
| `files[]` | Every file: repository-relative `path`, `size`, `blobSha` (git blob hash of the published bytes) |
| `packageDigest` | SHA-256 over `path\0size\0blobSha\n` for all files sorted by path |

`advisor verify` recomputes each entry's digest from its own file list, so a
hand-edited catalog with swapped hashes is rejected before any download is
attempted. Validation rejects a document that lists no `SKILL.md`, a duplicate
path, a traversal path, an absolute path, more than 200 files, more than 20 MB
total, or any file over 5 MB.

During install, whichever source answers is compared with the catalog list file
by file before a byte is written: an extra file the catalog does not describe, a
missing file, a changed hash or a changed size all abort that source, leave
nothing behind and move to the next one. Hub metadata (`_meta.json`,
`skill-card.md`) and version-control placeholders (`.gitkeep`, `.gitignore`) may
be present in a published package and are discarded rather than installed, so
they are not part of the pinned list either. After the bytes land, each file is
re-hashed and the whole package re-digested before it is renamed into place.

### Re-pinning procedure

A target skill's own release changes its content, so the catalog has to be
refreshed in the same change that declares the new `version`:

1. Fetch the published package and take every file it carries with its size and
   git blob hash, dropping hub metadata and placeholders;
2. Refuse to rewrite an entry whose served hashes do not equal what the catalog
   already pinned - re-pinning copies hashes that were verified against the
   reviewed commit, never hashes that a source happens to serve today;
3. Rewrite that entry's `files`, `fileCount`, `totalBytes` and `packageDigest`,
   and set `version` from the package's own `SKILL.md` frontmatter or
   `references/manifest.json`;
4. Run `advisor verify` - any entry that does not recompute fails the whole
   file, which is the intended behaviour;
5. Never widen `prefix` or change `repo` without re-reviewing the file list.

Until a skill is re-pinned, an archive whose content changed fails the hash
check, and the install falls back to the pinned commit - the reviewed version is
always reachable, which is why the GitHub source stays last in the chain. That
is deliberate: an unreviewed new file cannot reach a customer through the
automatic path.

## 4. Maintenance discipline

- **Every entry must already be published** on the platform; never add an
  unpublished slug;
- **Scene words come from real ticket phrasing.** Prefer the words a customer
  actually writes (a delete-and-recover request, an expiring certificate, a
  failing health check) over the bare product name: a product entity fires on
  every ticket of that product, including billing and quota questions, and
  floods the recommendation;
- **`product_terms` holds product-name aliases only.** A symptom word living
  there (mining, host, vulnerability, documentation) is invisible to scoring,
  because the gate zeroes it - those words belong in `scenes`. The module
  self-test pins this by routing a symptom-only sentence and asserting the
  symptom, not the product name, is what counted;
- **Compound product names are product names too.** The certificate entry
  kept two spellings of its own product name in `scenes` - the acronym joined to
  the Chinese word for "certificate", with and without a space - and they
  carried every certificate ticket, including refund, review-status and
  edition-choice questions, because the gate zeroed only the separate words. They moved to `product_terms`; the certificate entry
  then went from 62 cards to 15 on the 2,605-question replay and every remaining
  route is an expiry, chain, mismatch or deployment problem, which is what the
  entry's published scope actually diagnoses. A product's own name, in any
  spelling, is never evidence that its problem is the one this skill diagnoses;
- **No generic symptom word may stand alone as a scene word** when it is really
  the entry's object: the bare billing, invoice and cost-efficiency words were
  removed from the database cost skill, because they turned "how is cross-region
  backup billed" and "what is the best-value storage plan for 500 GB" into
  diagnosis cards;
- **Exclude words guard competing contexts**, not symptoms: a database or NAS
  recovery request, an ESA or DTS cross-account migration, a function-compute
  throttle, and a hypothetical or plan-consultation tone ("would this affect…",
  "is it possible to…", resize/spec/purchase wording) that asks about a rule
  rather than reporting a bill. Adding one requires confirming it never vetoes a
  correct entry;
- **Any change to the thresholds** requires re-running `--self-test` plus corpus
  replay evidence for both routing rate and false positives;
- `advisor verify` and the module self-test are the regression gate for this
  file; a catalog edit that cannot pass them is not shippable.
