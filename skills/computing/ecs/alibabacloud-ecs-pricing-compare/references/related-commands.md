# Related Commands

Every command this Skill uses, in two layers: the script invocations the agent runs, and
the Alibaba Cloud CLI calls the script makes internally.

## Contents

- [1. Local utility commands](#1-local-utility-commands)
- [2. Script invocations](#2-script-invocations)
- [3. Cloud APIs called by the script](#3-cloud-apis-called-by-the-script)
- [4. Plugin form: command names and flag mapping](#4-plugin-form-command-names-and-flag-mapping)

---

## 1. Local utility commands

These call no cloud API, take no credentials and therefore carry no `--user-agent`.

```bash
aliyun version                                   # must be >= 3.3.3
aliyun configure list                            # credential status only
aliyun plugin list                               # read-only: installed plugins and their versions
python3 --version                                # must be >= 3.8
```

This Skill is read-only on the local toolchain too: it never runs `aliyun upgrade`,
`aliyun plugin update`, `aliyun plugin install` or `aliyun configure set --auto-plugin-install`.
`aliyun upgrade` downloads and replaces the CLI binary every later cloud call runs through, so
it is never this Skill's instruction; upgrading belongs to the user or the host agent. A missing
or too-old plugin is reported as it stands (name and version from `aliyun plugin list`) and the
run stops there; installing or upgrading it belongs to the user, outside the session.

## 2. Script invocations

Run from the Skill root. Flags below are the complete set accepted by each subcommand,
extracted from the argument parser; `--help` on any subcommand prints them with their
help text.

Common to all cloud-calling subcommands:

```
--region (repeatable)        --zone (repeatable)         --platform
--quantity                   --image-id                  --system-disk-category
--system-disk-size           --system-disk-pl            --internet-charge-type
--bandwidth-mbps             --skip-availability         --max-parallel
--max-retries                --hours-convention          --monthly-hours
--annual-hours               --tax-mode                  --user-confirmed
--out
```

`--user-confirmed` takes the comma-separated parameter names settled in clarification; the
baseline sentence then names them as the customer's confirmation **with their actual values**
(`操作系统 Linux 来自你的确认` / `OS Linux comes from your confirmation`), falling back to the
dimension alone when the payload carries no value. The names are also written into
`request.user_confirmed` in the payload, so a later `merge` re-render keeps the attribution
without repeating the flag. Omitting it loses that attribution. An OS the customer never
confirmed is not attributed: the baseline prints `操作系统 Linux（默认）` / `OS Linux (default)`
instead, and only when the payload carries OS evidence. Only dimensions the renderer
has a customer-facing label for are named (`CONFIRM_LABEL` in `scripts/report_render.py`):
region, zone, instance type, instance family, sample types, charge types, SP type, SP payment
mode, SP cycle, system disk (category, size, performance level), public bandwidth, bandwidth
billing, OS, spot strategy, spot price limit, spot duration (protection period), RI scope,
RI term, RI payment option, image id, quantity, and the term aliases `durations`,
`monthly-period` and `yearly-period` (all labelled "term"). The aliases `family`, `disk`,
`system-disk`, `bandwidth`, `scopes` and `term` map to the same labels, and dimensions sharing
one label are named once. A name with no label — `hours-convention`, `network-type`,
`compare-intent`, the spot history window flags and every other flag outside that map — is
dropped silently and never printed as a flag name; the rate table additionally drops OS, whose
parameter its API never took.

`--region` is repeatable for `price`, `spot` and `subscription-sp`; the other subcommands
quote one region per run and reject extra regions as `invalid_parameter`.

| Subcommand | Purpose | Subcommand-specific flags |
|---|---|---|
| `price` | Pay-as-you-go / monthly / yearly price, single or cross-region and cross-instance-type. `--charge-types` omitted means all three | `--instance-type` (repeatable) `--charge-types` `--monthly-period` `--yearly-period` `--compare-intent` (pass when the customer asks to compare options or which is cheaper; without it a multi-spec answer lists prices with no ranking) |
| `ri` | Reserved instance price by term, scope and payment option — all three are must-ask, so clarify the missing dimension before running. Omitting `--scope` (or passing `Both`) quotes **both kinds** — `Scope=Region` (reserves no capacity, never carries a zone) and `Scope=Zone` (the capacity-reserving kind, requires exactly one `--zone`; without it the query is refused as `invalid_parameter` and no API call runs). The CLI itself falls back to `--term P1Y` and to all three payment options, so an unasked run picks for the customer. `--compare-sp` additionally queries `QuerySavingsPlansDiscount` for every `--sp-pay-mode` and every `--sp-type` (both types when omitted) and puts a whole-order SP column beside each RI row, of the same payment option **and** the same plan type; the RI row is its coupon price plus the components a coupon cannot deduct, added back at their pay-as-you-go price, so both columns cover the whole order | `--instance-type` `--term` `--scope` `--zone` `--payment-options` `--ri-instance-amount` `--compare-sp` `--sp-type` `--sp-cycle` `--sp-pay-mode` `--commodity-code` `--compare-intent` |
| `sp-discount` | Savings plan discount rates of an instance family, per module, per payment mode and per plan type. Type and mode are must-ask: the script expands an omitted one to every combination (`all` is the explicit value for that), so clarify first and query all combinations only on an explicit "all" | `--instance-family` `--sp-type` `--sp-cycle` `--sp-pay-mode` `--commodity-code` |
| `discount-compare` | SP / monthly / yearly discount versus the pay-as-you-go baseline, one row per SP plan type per payment mode, plus a family distribution. `--charge-types` omitted means all three; pay-as-you-go is always queried as the normalization baseline | `--instance-family` `--sample-instance-types` `--charge-types` `--sp-type` `--sp-cycle` `--sp-pay-mode` `--commodity-code` `--monthly-period` `--yearly-period` `--compare-intent` |
| `subscription-sp` | Subscription versus savings plan for one instance type over 1 month / 1 year / 3 years, one row per SP plan type per payment mode. The SP contract length is derived from `--durations` (`P1M`/`P1Y` → `1:Year`, `P3Y` → `3:Year`) so both sides cover the same period; there is no `--sp-cycle` here and passing it is refused | `--instance-type` `--durations` `--sp-type` `--sp-pay-mode` `--commodity-code` `--compare-intent` |
| `spot` | Spot realtime price, single or cross-region | `--instance-type` `--spot-strategy` `--spot-duration` `--spot-price-limit` `--compare-intent` |
| `spot-history` | Spot price history and volatility | `--instance-type` `--spot-start-time` `--spot-end-time` `--spot-duration` `--network-type` `--extended-stats` `--verify-unit` `--max-records` `--summarize-records` `--display-utc-offset` `--display-time-zone-label` |
| `types` | Read-only clarification candidates: a family's instance types with sellable status, or the region's sellable families when no family is given, ranked by sellable size count. No pricing, no customer answer block. When the candidates outnumber the host popup's option capacity, take the top N by that count and disclose the total plus the fact that the rest can be typed in directly (`SKILL.md` section 6) | `--instance-family` (repeatable, optional) |
| `merge` | Offline: combine saved query payloads into one templated answer. Calls no API. The clarification attribution survives the merge: `request.user_confirmed` is unioned across the payloads (order preserved, duplicates dropped), so a dimension confirmed in any one call is still named in the merged baseline | `--files` (comma-separated payload paths) `--out` `--user-confirmed` (adds to that union) |
| `selftest` | Offline formula, schema, User-Agent and redaction verification. Calls no API | none (`--out` only) |

A second script, `scripts/check_eval_coverage.py`, takes no arguments and calls no API.
It is the pre-flight gate for the case files under `evals/scenarios/`: it fails on a
schema error the platform would reject, and when the case set no longer covers every
Action declared in the RAM policy list at the references root, every subcommand above,
every error type, or every red line. It also carries the table of plugin flags each
subcommand really receives, derived from section 4 below, so a case cannot assert a flag
that never reaches the wire; adding a parameter to the scripts means adding it there too.
See `evals/README.md`.

Representative invocations:

```bash
cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py price \
  --region cn-hangzhou --instance-type ecs.g8i.large \
  --charge-types pay_as_you_go,monthly,yearly \
  --hours-convention 360day --out /tmp/price.json

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py ri \
  --region cn-hangzhou --instance-type ecs.g8i.large --zone cn-hangzhou-k \
  --term P1Y --scope Zone --payment-options zero,half,total \
  --hours-convention 360day --out /tmp/ri.json
# term, scope and payment options come from the clarification, never from the CLI defaults.
# --scope Both (or an omitted --scope) quotes both kinds, and an omitted --payment-options
# queries all three: the script expands silently, so run that only on an explicit "all"

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py ri \
  --region cn-hangzhou --instance-type ecs.g8i.large --zone cn-hangzhou-k \
  --term P1Y --scope Zone --payment-options total --compare-sp \
  --sp-type ecs --sp-pay-mode total --hours-convention 360day --out /tmp/ri-sp.json
# the SP column must be the same plan type and payment option as the RI row it sits beside

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py sp-discount \
  --region cn-hangzhou --instance-family ecs.g8i \
  --sp-type ecs --sp-cycle 1:Year --sp-pay-mode total \
  --hours-convention 360day --out /tmp/sp.json
# an omitted --sp-type/--sp-pay-mode (or the value all) queries both types and all three
# modes, each row labelled in billing.sp_type and billing.payment_option — only an explicit
# "all" from the customer justifies that; otherwise clarify first and pass their choice

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py discount-compare \
  --region cn-hangzhou --instance-family ecs.g8i \
  --sample-instance-types ecs.g8i.large --sp-type ecs --sp-pay-mode total \
  --hours-convention 360day --out /tmp/compare.json
# family-only input is clarified first: list the family's sellable sizes, let the customer
# pick, then pass the picked types here; omitting --sample-instance-types sweeps the whole
# family, which only an explicit whole-family request justifies

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py subscription-sp \
  --region cn-hangzhou --instance-type ecs.g8i.large \
  --durations P1M,P1Y,P3Y --quantity 1 --sp-type ecs --sp-pay-mode total \
  --hours-convention 360day --out /tmp/subsp.json
# SP type and mode are clarified first here too; --durations is the customer's own list

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py spot \
  --region cn-hangzhou --zone cn-hangzhou-j --instance-type ecs.g8i.large \
  --spot-strategy SpotAsPriceGo --spot-duration 0 \
  --hours-convention 360day --out /tmp/spot.json

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py spot-history \
  --region cn-hangzhou --zone cn-hangzhou-j --instance-type ecs.g8i.large \
  --spot-start-time 2026-10-21T10:00:00Z --spot-end-time 2026-10-22T10:00:00Z \
  --network-type vpc --spot-duration 0 --verify-unit --extended-stats \
  --hours-convention 360day --out /tmp/spothist.json

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py merge \
  --files /tmp/spot.json,/tmp/price.json --out /tmp/merged.json
# offline, no API: copy the merged report block as the whole answer. Each payload's
# request.user_confirmed is unioned, so the clarification attribution survives the merge
# without repeating --user-confirmed on this call

cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py selftest

cd ${SKILL_ROOT} && python3 scripts/check_eval_coverage.py
```

With an explicit observability session, as described in `SKILL.md` section 7:

```bash
cd ${SKILL_ROOT} && SKILL_SESSION_ID={session-id} SKILL_VERSION={skill-version} \
  python3 scripts/ecs_price_cli.py price --region cn-hangzhou \
  --instance-type ecs.g8i.large --charge-types pay_as_you_go \
  --hours-convention 360day --out /tmp/price.json
```

## 3. Cloud APIs called by the script

All seven are read-only. The `Action` column holds the API identifier as it appears in
`related_apis.yaml` and in the RAM policy list; the command name the script actually
types is the plugin-form name in section 4, and the `Parameters that matter` column
likewise uses API parameter names, whose flag forms are mapped there. Each API name was
verified to exist in the live CLI metadata on 2026-10-22 with `aliyun ecs --help` and
`aliyun bssopenapi --help` (CLI 3.4.11); each plugin command name was verified against
the plugin binaries on 2026-10-26. Parameter facts, including the places where the
public documentation and the real behaviour diverge, are in the parameter reference.

| Product | Action | Version | Used for | Parameters that matter |
|---|---|---|---|---|
| `ecs` | `DescribePrice` | 2014-05-26 | Pay-as-you-go, subscription, RI and spot quotations | `RegionId` `ResourceType` (`instance` for normal, `reservedinstance` for RI — case is not significant, the *value* selects the channel) `InstanceType` `PriceUnit` `Period` `OfferingType` `Scope` `Platform` `ImageId` `SystemDisk.Category` `SystemDisk.Size` `SystemDisk.PerformanceLevel` `InternetChargeType` `InternetMaxBandwidthOut` `Amount` `SpotStrategy` `SpotDuration` `ZoneId` |
| `ecs` | `DescribeSpotPriceHistory` | 2014-05-26 | Spot price history | `RegionId` `ZoneId` `InstanceType` `NetworkType` (required) `OSType` (lowercase) `SpotDuration` `StartTime` (must always be passed explicitly — the server default is `EndTime - 3h`, not 24h) `EndTime` `Offset` `NextOffset` |
| `ecs` | `DescribeRegions` | 2014-05-26 | Resolve region ids from Chinese or English names | `AcceptLanguage` |
| `ecs` | `DescribeZones` | 2014-05-26 | Resolve and validate zone ids | `RegionId`, plus optional `SpotStrategy` and `InstanceChargeType` (`PostPaid`/`PrePaid`) |
| `ecs` | `DescribeInstanceTypes` | 2014-05-26 | Instance type and family metadata | Either `InstanceTypes.1` (family of one instance type) or `InstanceTypeFamily` + `MaxResults` + `NextToken` (all types of a family, paged) |
| `ecs` | `DescribeAvailableResource` | 2014-05-26 | Sellable system disk categories and instance availability | `RegionId` `DestinationResource` (`InstanceType` or `SystemDisk`) `InstanceType` `InstanceChargeType`, plus optional `ZoneId` and `SpotStrategy` |
| `bssopenapi` | `QuerySavingsPlansDiscount` | 2017-12-14 | SP discount rate per pricing module | `CommodityCode` (required; paired with the endpoint — `ecs` on the China site, `ecs_intl` on the International site) `SpnType` (`ecs` compute / `universal`; one call per type, both when `--sp-type` is omitted, because the rates are configured separately and the cheaper side flips between them) `Cycle` `PayMode` `Region` `Spec` `PageNum` `PageSize` |

ECS calls pass no endpoint at all: the CLI composes `ecs.<region>.aliyuncs.com` from `RegionId`,
which is what makes overseas regions work. `bssopenapi` is the one exception — its endpoint is
authorized against the **caller account's site**, not the queried region, so the script passes it
explicitly (`business.aliyuncs.com` for a China-site account,
`business.ap-southeast-1.aliyuncs.com` for an International-site account) together with the paired
`CommodityCode`. A mismatch returns HTTP 400 `NotApplicable`; the cross-site commodity code returns
zero items rather than an error. See section 6 of `api-params.md` for the measured matrix.
Every one of these calls carries
`--user-agent`, `--read-timeout`, `--connect-timeout 10` and `--retry-count 0`; retries
are handled in the script with exponential backoff so that a retryable code is never
amplified by two layers.

## 4. Plugin form: command names and flag mapping

The script calls the CLI in **plugin form**. Two product plugins are required,
`aliyun-cli-ecs` and `aliyun-cli-bssopenapi`; the read-only `[MUST]` pre-check in section 2 of
`SKILL.md` only verifies that they are present (`aliyun plugin list`) — this Skill never installs
or updates them, and a missing or too-old plugin is reported as it stands. Without the plugin the CLI answers
`'describe-price' is not a valid built-in command`.

Command names verified against the installed plugin binaries on 2026-10-26; plugin
versions drift — defer to the live output of `aliyun plugin list`:

| Product | Action | Plugin command |
|---|---|---|
| `ecs` | `DescribePrice` | `describe-price` |
| `ecs` | `DescribeSpotPriceHistory` | `describe-spot-price-history` |
| `ecs` | `DescribeRegions` | `describe-regions` |
| `ecs` | `DescribeZones` | `describe-zones` |
| `ecs` | `DescribeInstanceTypes` | `describe-instance-types` |
| `ecs` | `DescribeAvailableResource` | `describe-available-resource` |
| `bssopenapi` | `QuerySavingsPlansDiscount` | `query-savings-plans-discount` |

### Flag mapping

A flag is the kebab-case form of the API parameter name, with two naming exceptions and
one structural difference:

| API parameter | Plugin flag | Note |
|---|---|---|
| `RegionId` on `ecs` | `--biz-region-id` | The global `--region` does **not** set it; `--region` only selects the endpoint |
| `Region` on `bssopenapi` | `--biz-region` | Same split, different name per product |
| `SystemDisk.Category` | `--system-disk-category` | A dotted parameter flattens: split on the dot, camel-split each segment, join with hyphens |
| `SystemDisk.Size`, `SystemDisk.PerformanceLevel` | `--system-disk-size`, `--system-disk-performance-level` | Same rule |
| `InstanceTypes.1`, `InstanceTypes.2` | `--instance-types v1 v2` | A RepeatList is **one** flag with space-separated values, not one flag per element. The help text reads `format: --instance-types value1 value2 value3`; the array length is 1 to 10. A dry run of `describe-instance-types --instance-types ecs.g8i.large ecs.g8i.xlarge` confirms the two values are sent as `InstanceTypes.1` and `InstanceTypes.2` |
| everything else | kebab-case of the parameter name | `PriceUnit` → `--price-unit`, `InternetMaxBandwidthOut` → `--internet-max-bandwidth-out` |

Two traps:

- `describe-price` also has an `--instance-type-list` flag. It belongs to an unrelated
  unlimited-elasticity-assurance parameter and has nothing to do with `InstanceTypes.N`.
- An unrecognized flag is a hard error, `Error: unknown flag: --no-such-flag`, so a
  typo fails loudly instead of widening the query.

### What else differs from API form

- **The plugin pins the API version.** There is no `--version` flag. A dry run shows
  `API Version: 2014-05-26` for `ecs` and `2017-12-14` for `bssopenapi`, and
  `bssopenapi` also defaults to `Endpoint: business.aliyuncs.com`, which `--endpoint` overrides —
  measured 2026-11-10, the same query through `business.ap-southeast-1.aliyuncs.com` returned its
  27 items, so the plugin default is not a hard pin.
- **Requests are signed with V3.** The credential travels in the `Authorization` header
  instead of the query string, so a plugin-form transport error cannot leak an
  `AccessKeyId=` / `Signature=` pair through a printed URL. The script still redacts
  error text, because a server message can echo an access key id on its own.
- **`--user-agent` is appended, not replaced.** Measured on 2026-10-26 by pointing a
  call at a local listener: the header that reaches the wire is the CLI's own string
  (`… aliyun-cli-runtime/<ver> aliyun-cli-ecs/<ver> Aliyun-CLI/<ver>`) followed by the
  value this Skill passes. The plugin name and version ride along in the same header,
  which makes a call attributable without extra instrumentation.
- **Reading the plugin help has a known limitation.** `aliyun ecs describe-price --help`
  prints nothing and exits 255. This Skill does not run the plugin binary directly to work
  around it; if the plugin's own help is needed, the user or the host agent inspects it
  themselves under their own authorization.
- **Response bodies are identical.** The difference is on the request side only.

API form still works and returns the same bodies. This Skill does not use it, and the
`--cli-dry-run` flag is the cheapest way to see how a plugin flag was translated back
into an API parameter.
