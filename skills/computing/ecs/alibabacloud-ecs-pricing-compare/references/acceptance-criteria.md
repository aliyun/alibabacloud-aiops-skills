# Acceptance Criteria: alibabacloud-ecs-pricing-compare

**Scenario**: ECS price query and cost comparison (pay-as-you-go, subscription, spot,
reserved instance, savings plan)
**Purpose**: Skill testing acceptance criteria — the correct and incorrect patterns a
reviewer or an evaluation run must check.

All CLI facts below were verified on 2026-10-22 against Alibaba Cloud CLI 3.4.11 and its
live API metadata.

## Contents

- [Correct CLI Command Patterns](#correct-cli-command-patterns)
- [Correct Script Patterns](#correct-script-patterns)
- [Correct Answer Patterns](#correct-answer-patterns)
- [Packaging and Structure Criteria](#packaging-and-structure-criteria)
- [Evaluation Coverage Requirement](#evaluation-coverage-requirement)

---

# Correct CLI Command Patterns

## 1. Product — verify the product name exists

#### ✅ CORRECT

```bash
aliyun ecs --help
aliyun bssopenapi --help
```

`ecs` and `bssopenapi` are both listed by `aliyun --help`. The ECS pricing APIs live
under `ecs` and need no explicit endpoint; the savings plan discount API lives under
`bssopenapi`, whose API version is `2017-12-14` and whose endpoint follows the **caller
account's site** — `business.aliyuncs.com` for a China-site account,
`business.ap-southeast-1.aliyuncs.com` for an International-site account — paired with
`CommodityCode` `ecs` and `ecs_intl` respectively.

#### ❌ INCORRECT

```bash
aliyun bss --help          # no such product code
aliyun bssapi --help       # bssapi is the RAM policy prefix, not a CLI product code
aliyun ecsprice --help     # invented product
```

**Why**: `bssapi` is the identifier used in RAM policy statements (`bssapi:QuerySavingsPlansDiscount`),
while the CLI product code is `bssopenapi`. Mixing the two produces a "product not found"
error that looks like a permission problem.

## 2. Command — verify the action exists under the product

All seven actions used by this Skill exist and were each matched exactly once in the
product help output. The third column is what the CLI is actually invoked with: this
Skill uses plugin form, so the command name is kebab-case and comes from the product
plugin rather than from the base CLI metadata.

#### ✅ CORRECT

| Product | Action (RAM policy identifier) | Plugin command |
|---|---|---|
| `ecs` | `DescribePrice` | `describe-price` |
| `ecs` | `DescribeSpotPriceHistory` | `describe-spot-price-history` |
| `ecs` | `DescribeRegions` | `describe-regions` |
| `ecs` | `DescribeZones` | `describe-zones` |
| `ecs` | `DescribeInstanceTypes` | `describe-instance-types` |
| `ecs` | `DescribeAvailableResource` | `describe-available-resource` |
| `bssopenapi` | `QuerySavingsPlansDiscount` | `query-savings-plans-discount` |

#### ❌ INCORRECT

```
DescribeEcsPrice            # invented
DescribeReservedInstances   # that is a resource-listing API, not a quotation API
DescribeSavingsPlans        # savings plan discount is a BssOpenApi action
```

**Why**: a wrong action name returns a metadata error before any request is sent, and is
easy to mistake for an entitlement problem. So is the second way of getting this wrong:
writing the action and its parameters in PascalCase invokes the CLI's API form, which
this Skill does not use. Plugin form is required, and the two product plugins it needs
are verified read-only by the pre-check in section 2 of `SKILL.md`; installing or upgrading
them belongs to the host agent or the user, never to this Skill.

**Hard rule**: no order-creating action may appear anywhere in this Skill. Reserved
instance purchase and savings plan creation produce real orders and are never called, not
even to "verify" a price. Every amount this Skill reports is either a quote a pricing query
returned or a figure calculated from the discount rate a discount query returned, and the
answer says which; none of them comes from placing an order.

## 3. Parameters — verify each parameter name exists for the command

#### ✅ CORRECT

```bash
aliyun ecs describe-price --biz-region-id cn-hangzhou --resource-type instance \
  --instance-type ecs.g8i.large --price-unit Hour --period 1
```

#### ❌ INCORRECT

```bash
aliyun ecs describe-price --region-id cn-hangzhou        # the ecs plugin flag is
                                                         # --biz-region-id
aliyun ecs describe-price --biz-region cn-hangzhou       # that is bssopenapi's flag
aliyun ecs describe-price --spot-price-limit 0.2         # no such parameter exists
aliyun ecs describe-price --instance-types ecs.g8i.large # unknown flag; the CLI even
                                                         # suggests --instance-type
```

**Why**: a flag is the kebab-case form of the API parameter name, with two exceptions —
`RegionId` becomes `--biz-region-id` on `ecs` and `Region` becomes `--biz-region` on
`bssopenapi`, because the global `--region` is already taken by endpoint selection.
A RepeatList parameter becomes one flag with space-separated values, not `Key.1` and
`Key.2`. An unrecognized flag is a hard error, so a wrong name fails loudly. The full
mapping and the two traps are in the command reference, section 4.

The `--spot-price-limit` case is a documented specification error, not a typo — the
public `DescribePrice` has no such parameter, so a spot price cap can only be echoed as a
display field and never influences the returned price.

Parameter traps that are correct-looking but wrong, all field-verified:

| Trap | Reality |
|---|---|
| `ResourceType=instance` works for an RI quote | It does not. The RI channel is selected by the **value** `reservedinstance`, which is absent from the CLI metadata enum and does not appear in `--help`. Case is *not* the distinction: `instance` and `Instance` were measured equivalent on 2026-10-22 (both `TradePrice=0.60725 CNY`, components bandwidth 0.0 / image 0.0 / systemDisk 0.084 / instanceType 0.52325) |
| `Platform=Windows` prices Windows | On the instance channel it does not: without `ImageId` the image component reports `ImageOs=linux` regardless. The RI channel needs no `ImageId` at all — measured 2026-12-11, `Platform=linux` and `Platform=windows` both quoted with no image id and returned identical prices on that combination (`references/api-params.md` section 2) |
| `Platform=linux` on the normal instance channel | The normal channel takes `Linux`/`Windows`; the RI channel takes lowercase `linux`; `DescribeSpotPriceHistory` takes `OSType=linux`. Three literal sets, one concept |
| Omitting `StartTime` on `DescribeSpotPriceHistory` gives 24 hours | It gives `EndTime - 3 hours`. Always pass `StartTime` explicitly |
| `NetworkType` is optional on `DescribeSpotPriceHistory` | It is required (`vpc` or `classic`) |
| `CommodityCode` is optional on `QuerySavingsPlansDiscount` | It is required, and it is paired with the endpoint (`ecs` on the China site, `ecs_intl` on the International site). Omitting it silently widens the result set, and pairing it with the wrong endpoint silently empties it — both are false negatives, not errors |
| `SystemDisk.*` can be left to the default | The server adds a 20 GiB ESSD PL0 automatically. Both sides of a comparison must pass identical disk parameters explicitly, otherwise the component sets differ and the comparison is `not_comparable` |
| Omitting `SystemDisk.PerformanceLevel` prices PL0 | It prices whatever level the server picks — measured PL1 for 40 GiB `cloud_essd` at 0.084 CNY/h, twice the PL0 rate of 0.00105 CNY per GiB per hour. The chosen level appears only in the response attributes, echoed as `assumptions.system_disk_priced` |
| An overseas region quotes in a foreign currency | The currency follows the **account site**, not the region. On the same `ap-southeast-1` / `ecs.g8i.large` query a China-site account returned `Currency=CNY` (TradePrice 0.7309, measured 2026-10-26 and again 2026-11-10) on the pay-as-you-go baseline and the `Month/1` subscription alike, while an International-site account returned `USD` (0.10524). The differing-currency branch is therefore exercised live on an International-site account; the offline fixtures in `selftest` still cover it where only a China-site account is available. That same currency is what selects the savings-plan endpoint and commodity code |
| Response prices are under `PriceInfo.Order` | The public OpenAPI returns `PriceInfo.Price`. `Order` is the shape of an internal channel |

---

# Correct Script Patterns

## 1. Invocation

#### ✅ CORRECT

```bash
cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py price \
  --region cn-hangzhou --instance-type ecs.g8i.large \
  --charge-types pay_as_you_go --hours-convention 360day --out /tmp/p.json
```

#### ❌ INCORRECT

```bash
python3 /Users/someone/.qoder/skills/ecs-price-comparison/scripts/ecs_price_cli.py price ...
# a personal absolute path; the Skill root must be resolved at runtime

python3 scripts/ecs_price_cli.py price --region cn-hangzhou --instance-type ecs.g8i.large
# no --out: a multi-zone or multi-type response is tens of kilobytes and will exhaust the
# caller's context window

python3 scripts/ecs_price_cli.py price ... --hours-convention doc
# 720/8760 makes month and year not 12:1; this Skill's basis is 360day (720/8640)
```

## 2. Authentication — the CLI resolves credentials, the script never sees them

#### ✅ CORRECT

```python
subprocess.run(["aliyun", product, command, "--biz-region-id", region, ...],
               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=...)
```

An `argv` list, no shell, no credential argument. `command` is the kebab-case plugin
command name, not the PascalCase action; the region business parameter goes in as
`--biz-region-id` and the global `--region` is appended separately to select the
endpoint. The CLI reads the active profile or the
`ALIBABA_CLOUD_ACCESS_KEY_ID` / `ALIBABA_CLOUD_ACCESS_KEY_SECRET` environment variables.

#### ❌ INCORRECT

```python
subprocess.run(["zsh", "-ic", script_string])       # shell interpolation: an injection
                                                    # surface, and it depends on one
                                                    # author's shell profile
cmd = 'aliyun ecs describe-price --access-key-id "%s"' % ak   # hardcoded or forwarded
                                                              # credential
print(os.environ["ALIBABA_CLOUD_ACCESS_KEY_SECRET"])          # never read, echo or log
```

Checking whether a credential exists is allowed and must not read the value:

```python
"ALIBABA_CLOUD_ACCESS_KEY_ID" in os.environ
os.path.isfile(os.path.expanduser("~/.aliyun/config.json"))
```

## 3. Error text must be redacted before it reaches any output

The CLI prints the whole request URL when a transport-level failure occurs, and in API
form that URL carries `AccessKeyId` and `Signature` in its query string. Plugin form
signs with V3 and keeps the credential in the `Authorization` header, which removes that
particular leak — but a server message can still echo an access key id on its own, since
an invalid-key error quotes the key it was given. Redaction therefore stays on every
path.

#### ✅ CORRECT

```python
text = redact(stderr + "\n" + stdout)     # AccessKeyId=, AccessKeySecret=,
                                          # SecurityToken=, Signature= and bare
                                          # LTAI… tokens become <redacted>
```

#### ❌ INCORRECT

```python
missing_items.append({"message": stderr})   # publishes the credential identifier into
                                            # the JSON deliverable, where the model will
                                            # repeat it verbatim
```

Verify with this grep over every JSON file a run wrote: no match, and a non-zero grep
exit, is a pass.

```bash
grep -E 'LTAI[0-9A-Za-z]{12,}|AccessKeyId=|AccessKeySecret|SecurityToken=|Signature=' <each run-output JSON file>
```

## 4. Arithmetic is Decimal, never float

#### ✅ CORRECT

```python
from decimal import Decimal as D
hourly = D(str(trade_price))
effective = total / D(hours)                     # hours from the stated convention
```

#### ❌ INCORRECT

```python
effective = float(total) / 8760                  # binary float on money
rounded = round(float(x), 4)                     # banker's rounding on a displayed price
annual = monthly * 12.0                          # mixes bases silently
```

**Why**: every published amount is a 6-decimal string, and the identities checked by
`selftest` (component sum equals total, monthly and annual attribution, savings rate)
only hold under exact decimal arithmetic. The agent must never recompute these values —
it reports what the script produced.

## 5. Observability — every cloud call carries the User-Agent

#### ✅ CORRECT

```
--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-pricing-compare/{session-id} skill-version/{skill-version}"
```

`{skill-version}` is read from the version manifest at the references root; `{session-id}` is a fresh
random 32-character lowercase hexadecimal value per skill per conversation, or the
`SKILL_SESSION_ID` environment variable when it is well formed.

The CLI appends this value to its own `User-Agent` header instead of replacing it, so
what reaches the wire is the CLI and plugin identification followed by the string above
(measured against a local listener on 2026-10-26). The Skill's own value is still present
verbatim and is what makes the call attributable.

#### ❌ INCORRECT

```
--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-pricing-compare/{session-id} skill-version/1.0.0"
# a guessed version instead of the manifest value

--user-agent AlibabaCloud-Agent-Skills/...        # unquoted: the value contains a space
export ALIBABA_CLOUD_USER_AGENT=...               # deprecated, and environment variables
                                                  # do not survive across separate shells
aliyun configure ai-mode enable                   # deprecated: mutates global CLI config
                                                  # and leaks into later human usage
```

**Hard gate**: when the version manifest at the references root is missing, unparseable, or has no
top-level non-empty string `version`, the script must stop with `status=failed` and a
message naming the manifest. It must not call any API with an invented version.

---

# Correct Answer Patterns

Answer wording has one authority: `references/reporting-rules.md` section 1 (the verbatim
echo list, the semantic-lock wording table, the ban list) and section 2 (the column
contracts). Review an answer against that file, not against a paraphrase here — a second
copy drifts, and an example that composes its own sentence teaches the one thing the
contract forbids. The measured evidence behind those rules (the no-upfront RI
`PRICE.PRICING_PLAN_RESULT_NOT_FOUND` / HTTP 500, the worst-case module-rate spread) is in
`references/api-params.md`.

The only answer-level criterion this file adds is the one a reviewer checks mechanically:
every number and every customer-facing sentence in the answer appears character for
character in the script's `report` block. Anything else in the answer is a defect.

---

# Packaging and Structure Criteria

| Criterion | Pass condition |
|---|---|
| Directory name | Equals the frontmatter `name`: `alibabacloud-ecs-pricing-compare` |
| `name` pattern | Matches `^alibabacloud-[a-z0-9]+(-[a-z0-9]+)*$`, at most 64 characters |
| Top-level layout | `SKILL.md`, `related_apis.yaml` and only the standard directories `references/`, `scripts/`. Non-standard directories such as `schemas/` or `docs/` are filtered out of the published package, so schemas live in `references/`. Host-agent and scan-harness config directories (`.claude/`, `.qoder/`, `.agents/`) are gitignored and never ship; any plugin config found inside them belongs to the host or the scan harness, not to this Skill |
| Frontmatter fields | Only `name`, `description`, `compatibility`, `metadata` (plus optional `license`, `allowed-tools`). Bilingual aliases, argument hints and version numbers are not standard top-level fields |
| `compatibility` | Free text, at most 500 characters, declaring the CLI, the two product plugins it needs, the Python requirement and the credential mechanism |
| `metadata` | Carries `domain: aiops`, `owner`, `contact` |
| `SKILL.md` length | Fewer than 500 lines; oversized detail lives in `references/` |
| File references | Relative paths from the Skill root. A reference file may point at another reference file when it is handing off to that file's single authority instead of restating it |
| the RAM policy list at the references root | One `{product}:{Action}` per line, no wildcards, no write permission, and order-creating actions are not written in `{product}:{Action}` form even when disclaiming them |
| `related_apis.yaml` | Lists all seven APIs with `gatewayType: pop`, the correct `popCode`, `popVersion` and `apiName` |
| the version manifest at the references root | Present, with a top-level non-empty string `version` |
| Third-party dependencies | None beyond the platform-sanctioned CLI: Python standard library only, plus the `aliyun` CLI and its `aliyun-cli-ecs` and `aliyun-cli-bssopenapi` plugins |
| Timeouts | Every CLI call sets a read timeout, a connect timeout and `--retry-count 0`, with retries and exponential backoff handled in the script so a retryable code is not amplified twice |

---

# Evaluation Coverage Requirement

Test cases must cover **every** action declared in the RAM policy list at the references root, all main
scenarios and the boundary cases, run repeatedly with the results averaged. The combined
success rate must reach at least 95%.

Minimum matrix:

- One case per subcommand (`price`, `types`, `ri`, `sp-discount`, `discount-compare`,
  `subscription-sp`, `spot`, `spot-history`, `merge`) on the China site.
- `price` across at least two regions and two instance types, and across all three charge
  types in one run.
- RI on both sites: with an International-site profile, assert either a quote or a clean
  combination-level `no_quote` — not a crash, and not a site-level "not supported" claim.
- SP discounts on both sites: with an International-site profile, assert the endpoint and
  `CommodityCode` switch together and that the compute and AutoPL disk modules are still matched,
  so the savings-plan total is not silently carried at pay-as-you-go prices.
- Windows with an explicit `--image-id`, and Windows with only `--platform` to assert the
  warning is produced and honoured.
- A spot history window longer than 30 days, asserting `invalid_time_range` rather than
  silent truncation.
- An ambiguous region name, asserting that candidates are returned instead of a guess.
- A credential-absent run, asserting `permission_denied` with the configuration guidance
  and no guessed access key.
- A manifest-corruption run, asserting the observability hard gate.
- A run with a transport error, asserting the redaction grep finds nothing.
- `selftest` with `checks_failed=0`.
