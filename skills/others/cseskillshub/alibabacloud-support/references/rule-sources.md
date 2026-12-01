# Bundled Rules and Integrity

Ticket rules tell the client which products and issue types exist, which keywords identify
them, which category hints to search, and which fields to suggest collecting. Rules are data,
never code: nothing in this package is executed from a fetched source and no customer content
is uploaded anywhere.

## Single source

The only rule source is `references/products-*.json` inside the installed skill package.
There is no rule download, no remote snapshot, no cache directory and no state file: adding
one would mean this skill fetched executable-adjacent content at runtime, which is prohibited.
Rules change only when the customer installs a newer skill package.

`ALIBABACLOUD_SUPPORT_HOME` holds confirmation tokens and nothing else, and does not affect
rule loading. Configuration precedence for every setting is the command-line flag, then
`ALIBABACLOUD_SUPPORT_*`, then the read-only legacy `ALIYUN_SUPPORT_*`, then the built-in
default; `doctor.legacyConfiguration` reports which legacy values are still in use.

## Manifest: the only trusted index

`references/rules-manifest.json` has exactly the four top-level fields `schemaVersion`
(integer `1`), `skillVersion` (must equal the script `VERSION` constant,
`references/manifest.json` and this file's frontmatter `version`), `contentDigest` (64-char
lowercase hex) and `files`.

- every key of `files` matches `products-[a-z0-9][a-z0-9_-]*.json`;
- every value is an object with only `size` (decimal integer) and `sha256` (64-char lowercase
  hex);
- `contentDigest` is recomputed at every load as
  `SHA-256(Σ (path + "\0" + decimal-size + "\0" + lowercase-sha256 + "\n"))` over entries
  sorted by their UTF-8 path bytes. A subset is never used to regenerate the digest.

If the manifest is missing, carries duplicate JSON keys, contains an unknown field, declares an
unsupported `schemaVersion` or `skillVersion`, cannot reproduce its own digest, or
`references` itself is a symlink, the whole rule set is invalid: `rules status` returns
`manifestError: manifest_invalid` and `match` / `draft` run on the generic template.

When the manifest is valid, each listed file is verified in isolation as a direct regular file
matching `size`, `sha256`, UTF-8 encoding, absence of duplicate JSON keys, supported schema and
content safety, so one damaged file isolates only itself. After the per-file checks, cross-file
product-name and alias conflicts are detected using NFKC + casefold + whitespace-removal
normalisation, and every participating file of a conflict is isolated together — never
"first one wins". A JSON file present on disk but absent from the manifest is not loaded and is
reported with `reasonCode: unlisted_rule`. ABSOLUTE PROHIBITION on relaxing any of these checks
at the customer site.

## Rule schema that the client accepts

| Level | Allowed keys |
|---|---|
| product | `product`, `aliases`, `issueTypes` |
| issue type | `name`, `keywords`, `categoryKeywords`, `categoryHints`, `collect` |
| collection field | `field`, `label`, `required`, `type`, `description`, `example`, `enum`, `maxLength` |

Any other key, a URL, a shell command, a script, SQL, a regular expression, execution
instructions, or credential-like content is rejected at load. Collection fields may never ask
for the raw value of a password, private key, cookie, Authorization header or AccessKey secret;
only the five non-secret credential metadata fields `authorizationStatus`,
`authorizationScope`, `tokenUsage`, `apiKeyPrefix` and `apiKeyType` are allowed, their labels
must match that meaning, and they carry no example value.

## `fallbackReason` values

A fallback always reports `ruleMatched: false` plus one `fallbackReason`, and must never be
presented as a rule hit. The complete set is:

| Value | Meaning |
|---|---|
| `manifest_invalid` | the index failed its own checks, so no specific rule can be trusted |
| `size_mismatch` | a listed file's byte length differs from the manifest |
| `sha256_mismatch` | a listed file's content hash differs from the manifest |
| `duplicate_json_key` | a rule file repeats a key, so its meaning is ambiguous |
| `schema_rejected` | a rule file uses an unknown field or unsupported structure |
| `utf8_invalid` | a rule file is not valid UTF-8 |
| `file_too_large` | a rule file exceeds the allowed byte limit |
| `unsafe_file_type` | a rule path is a symlink, a non-regular file or outside the layout |
| `io_error` | the file could not be read at all |
| `missing_file` | a file the manifest lists is not present |
| `unlisted_rule` | a JSON file exists on disk but is not in the manifest |
| `product_alias_conflict` | two rule files claim the same product name or alias |
| `category_missing` | no real category was supplied to `draft`, so no rule could be sought |
| `category_not_found` | the product matched a rule file but its category id is not one of that product's issues |
| `product_not_found` | the product name matched no rule file at all |
| `category_rule_ambiguous` | more than one rule could apply, so none is chosen |
| `local_only` | the deliberate offline branch of `match --local-only`, which consults no rule file |

`draft` reuses the same loader and reports the same reason, keeping the OpenAPI-verified
`category` unchanged while switching the collection template to the generic one.

## Built-in generic template

When no rule matches, `match` and `draft` use the compiled-in generic issue template
(`DEFAULT_ISSUE`), which suggests occurrence time, issue description and impact scope, plus
region, resource identifier, error code, error message, request identifier and runtime
environment as optional fields. `match --local-only` reports `local_only` inside its `fallback`
object - that is the only place this reason appears - while `draft` in the same situation reports
`category_missing` at the top level. Both are honest fallbacks and neither may be presented as a
rule hit.

## Separate integrity model for the self-service catalog

`references/selfservice-skills.json` is not a rule file and is not covered by this manifest: it
carries its own pinned-commit and per-file hash model, described in
`references/selfservice-skills.md`, and is checked by `advisor verify`.
