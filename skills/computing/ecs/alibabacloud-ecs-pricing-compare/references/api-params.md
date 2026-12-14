# Measured and Verified API Parameter Facts

Documented API behavior deviates from real production behavior in several places; this file records the measured results. **The code follows this file.**
Verified on 2026-10-20 against a live cn-hangzhou endpoint.

## Contents

- [1. DescribePrice Response Shape](#1-describeprice-response-shape)
- [2. The RI Pricing Query Channel: resourceType=reservedinstance](#2-the-ri-pricing-query-channel-resourcetypereservedinstance)
- [3. Four Traps in DescribeSpotPriceHistory](#3-four-traps-in-describespotpricehistory)
- [4. DescribePrice has no SpotPriceLimit parameter](#4-describeprice-has-no-spotpricelimit-parameter)
- [5. Three Sets of Platform Literals](#5-three-sets-of-platform-literals)
- [6. QuerySavingsPlansDiscount (BssOpenApi)](#6-querysavingsplansdiscount-bssopenapi)
- [7. Cross-validation: BssOpenApi is an independent channel — list prices match, the one-year trade price does not](#7-cross-validation-bssopenapi-is-an-independent-channel-list-prices-match-the-one-year-trade-price-does-not)

## 1. DescribePrice Response Shape

In the public OpenAPI the price body lives at `PriceInfo.Price`, **not** `PriceInfo.Order`
(`Order` follows the service's internal request ordering, measured from production access logs).

```
PriceInfo.Rules.Rule[]              {RuleId, Description} — the campaign/discount rules this quote applied
PriceInfo.Price.TradePrice          Trade price for one instance over the whole Period (see below)
PriceInfo.Price.OriginalPrice
PriceInfo.Price.DiscountPrice       OriginalPrice − TradePrice
PriceInfo.Price.StandardPrice       price before the rules above
PriceInfo.Price.StandardDiscountPrice
PriceInfo.Price.IsContractPromotion
PriceInfo.Price.RuleIdSet.RuleId[]  rule ids attributed to the order
PriceInfo.Price.Promotions.Promotion[]  {Name, DiscountOff} — see trap 3 below, not the component sum
PriceInfo.Price.Coupons.Coupon[]
PriceInfo.Price.DepreciateInfo      {OriginalStandardPrice, CheapStandardPrice, CheapRate, MonthPrice, IsShow}
PriceInfo.Price.Currency
PriceInfo.Price.DetailInfos.DetailInfo[]
    .Resource   ∈ image | bandwidth | systemDisk | instanceType
    .TradePrice
    .OriginalPrice
    .DiscountPrice
    .StandardPrice / .StandardDiscountPrice
    .IsContractPromotion
    .Promotions.Promotion[]         {RuleId, Name, Type, DiscountOff}
    .DepreciateInfo                 {ListPrice, OriginalStandardPrice, CheapStandardPrice,
                                     CheapRate, DifferentialName, IsShow}
    .Coupons.Coupon[]
    .Attributes.Attribute[]  {Code, Value}
```

`DetailInfo[].Resource` is the data source for `price_components`, which lists every component
the response returned. The set-equality comparison in the response contract is deliberately
narrower: it runs over the components whose `TradePrice` is greater than zero, so that a
zero-contribution component appearing on one side only cannot make two otherwise identical
quotes look incomparable.
Measured: `Σ DetailInfo[].TradePrice == Price.TradePrice` (exactly equal in the 25.63575 CNY case).

**The system disk is a mandatory module**: when no `SystemDisk.*` parameter is passed at all, the server automatically adds 20 GiB ESSD PL0.
Therefore the pay-as-you-go side and the subscription side must **explicitly pass the same `SystemDisk.Category/Size/PerformanceLevel`**;
do not rely on defaults, otherwise the components on the two sides differ and the identity check judges them not_comparable.

### `TradePrice` is the total for the whole `Period`, not a per-month unit price

Measured 2026-11-06, `ecs.g8i.large` / cn-hangzhou / subscription, same configuration,
only `Period` changed:

| `PriceUnit` / `Period` | `TradePrice` (CNY) | per month |
|---|---|---|
| `Month` / `1` | 291.16 | 291.16 |
| `Month` / `3` | 873.48 | 291.16 |

873.48 = 291.16 × 3 exactly. So the amount returned already covers every month requested:
dividing it by the hours of **one** month understates nothing and overstates the hourly
price by the period count. The hours must be multiplied by the period:

- monthly price per hour = `TradePrice ÷ (monthly_period × monthly_hours)`
- yearly price per hour = `TradePrice ÷ (yearly_period × annual_hours)`

At `--monthly-period 3` with the `360day` convention that is `873.48 ÷ (3 × 720)`, not
`873.48 ÷ 720`. The pay-as-you-go leg is unaffected: it has no `Period`, so its
`TradePrice` is already hourly.

### Passing only Category+Size without PerformanceLevel: the server prices at PL1

Measured on 2026-10-22 (`ecs.g8i.large` / cn-hangzhou / `cloud_essd` / 40 GiB, without passing
`SystemDisk.PerformanceLevel`): systemDisk component 0.084 CNY/hour. Compared against the BssOpenApi
ESSD tier price ladder (per GB per hour):

| PerformanceLevel | CNY/GB/hour | ×40 GiB |
|---|---|---|
| PL0 | 0.00105 | 0.042 |
| **PL1** | **0.0021** | **0.084** ← match |
| PL2 | 0.0042 | 0.168 |
| PL3 | 0.0084 | 0.336 |

That is, **the server picks PL1 by itself, which is 2x PL0**. This choice is echoed only in the
response's `DetailInfo[].Attributes` (`SystemDisk.PerformanceLevel: "PL1"`) and is invisible in the
request parameters. So the script copies it into `assumptions.system_disk_priced`, and every price
report must state the tier as well — never just "40G ESSD".

### The image component is always returned and carries the only OS evidence

Measured on 2026-10-30 (`ecs.g8i.large` / cn-hangzhou / `cloud_essd` / 40 GiB,
`PriceUnit=Hour`, `Amount=1`) — China site, Hangzhou:

| Request | image component | `ImageOs` | image `TradePrice` | whole-order `TradePrice` |
|---|---|---|---|---|
| `Platform=Windows`, no `ImageId` | returned | `linux` | 0.0 | 0.60725 |
| `Platform=Linux`, no `ImageId` | returned | `linux` | 0.0 | 0.60725 |
| `Platform=Windows` plus a real Windows `ImageId` | returned | `windows` | 0.0 | 0.60725 |

`Platform` does not reach the price, `ImageId` does. In this measurement the image
component was `0.0` in all three rows and the whole-order total identical — that zero is a
China-site Hangzhou measurement, not a universal rule: an overseas Windows image can carry
a licence price, so never extrapolate it. Two
consequences. `price_components` lists every component the response returned, `image`
included, because filtering on `TradePrice > 0` is exactly what hides `ImageOs`; the
set-equality comparison between two sides still runs over the greater-than-zero subset, so
a zero-contribution component on one side only cannot make two identical quotes look
incomparable. And `ImageOs` is copied into `assumptions.image_priced` for the same reason
the disk tier is copied into `assumptions.system_disk_priced`: the request parameters
cannot show what the server actually priced. The `bandwidth` component behaves the same
way — returned at 0.0 with `InternetMaxBandwidthOut=0` when no bandwidth was requested.

### Campaign and discount fields: three unit and semantics traps

Measured 2026-10-30 on `cn-hangzhou` / `ecs.e-c1m1.large` / 40 GiB `cloud_essd_entry` /
3 Mbit/s `PayByBandwidth` / `Amount=1`. The subscription leg (`PriceUnit=Year Period=1`) hit one
campaign rule. The pay-as-you-go leg (`PriceUnit=Hour`) of the same configuration returned
`Rules.Rule[] = []`, `Promotions.Promotion[] = []` at every level,
`TradePrice == OriginalPrice == StandardPrice == 0.31066`, `StandardDiscountPrice = 0.0`, and
`DepreciateInfo = null` on every component. Campaign eligibility and the campaign window are
decided server-side — the same request in a region the campaign does not cover returns no such
rule — so the script never carries a client-side campaign list.

Subscription leg, order level:

| Field | Value |
|---|---|
| `Rules.Rule[0]` | `RuleId 20906709`, `Description` = one year of cloud server for 99 yuan, limited to one unit |
| `RuleIdSet.RuleId` | `[20906709]` |
| `TradePrice` / `OriginalPrice` / `DiscountPrice` | `99.0` / `1561.73` / `1462.73` |
| `StandardPrice` / `StandardDiscountPrice` | `1009.19` / `910.19` |
| `IsContractPromotion` | `false` |
| `Promotions.Promotion[0]` | `{Name: <same text>, DiscountOff: 91019.0}` |
| `DepreciateInfo` | `{OriginalStandardPrice: 1433.93, CheapStandardPrice: 1009.19, CheapRate: 0.3, MonthPrice: 84.1, IsShow: false}` |

Subscription leg, per component:

| Field | systemDisk | bandwidth | instanceType |
|---|---|---|---|
| `OriginalPrice` | `168.0` | `852.0` | `541.73` |
| `DiscountPrice` | `157.35` | `797.99` | `507.39` |
| `TradePrice` | `10.65` | `54.01` | `34.34` |
| `StandardPrice` / `StandardDiscountPrice` | `100.8` / `90.15` | `724.2` / `670.19` | `184.19` / `149.85` |
| `Promotions.Promotion[0]` | `RuleId 20906709`, `Type "Normal"`, `DiscountOff 15735.0` | id. , `DiscountOff 79799.0` | id. , `DiscountOff 50739.0` |
| `DepreciateInfo.ListPrice` | `16800.0` | `85200.0` | `54173.0` |
| `DepreciateInfo.OriginalStandardPrice` | `16800.0` | `72420.0` | `54173.0` |
| `DepreciateInfo.CheapStandardPrice` | `10080.0` | `72420.0` | `18419.0` |
| `DepreciateInfo.CheapRate` | `0.4` | absent | `0.66` |
| `DepreciateInfo.DifferentialName` | the campaign text | the campaign text | the campaign text |

**Trap 1 — at component level `Promotion[].DiscountOff` and every `DepreciateInfo` money field are
in cents; every other money field is in the currency unit.** `DiscountPrice 157.35` and
`DiscountOff 15735.0` are the same concession, `OriginalPrice 168.0` and
`DepreciateInfo.ListPrice 16800.0` the same list price. `pricing.cents_to_currency()` exists for
this and `parse_describe_price` applies it to `DiscountOff`. Converted, the three component
`DiscountOff` values sum to `1462.73` = `OriginalPrice − TradePrice` = `Price.DiscountPrice`.

**Trap 2 — order-level `DepreciateInfo` is in the currency unit while component-level is in cents.**
`Price.DepreciateInfo.CheapStandardPrice` is `1009.19` and equals `Price.StandardPrice`;
`DetailInfo[systemDisk].DepreciateInfo.CheapStandardPrice` is `10080.0` and is
`StandardPrice 100.8` × 100. One field name, two units, one level apart.

**Trap 3 — order-level `Promotions.Promotion[]` is not the sum of the component ones.** It carries a
single entry with no `RuleId` and no `Type`, and its `DiscountOff` is `91019.0` cents = `910.19` =
`StandardPrice − TradePrice`, a different basis from the components' `OriginalPrice − TradePrice`.
`parse_describe_price` reads the component level plus `Rules.Rule[]` and ignores order-level
`Promotions`; do not add it without first deciding which basis the answer needs.

Nothing in the script reads `DepreciateInfo`. Its `CheapRate` is the markdown of the *standard*
price, not of the trade price — `1 − CheapStandardPrice / OriginalStandardPrice` reproduces `0.4`
and `0.66` on two components and `0.3` at order level, and it is simply omitted on `bandwidth`
where the two are equal — and order-level `OriginalStandardPrice` (`1433.93`) is not
`OriginalPrice` (`1561.73`). `DifferentialName` is a third copy of the campaign text, redundant
with `Rules.Rule[].Description` and `Promotion[].Name`.

`Promotion[].Type` was `"Normal"` in every sample taken. `IsContractPromotion` was `false` at both
levels for this account, so the value a contract promotion produces is unmeasured.

## 2. The RI Pricing Query Channel: resourceType=reservedinstance

RI pricing queries reuse `DescribePrice`; the real dividing line is the **value** `reservedinstance` of
`ResourceType`, which is absent from the `ResourceType` enum in the CLI metadata and invisible in
`--help`. **Case-insensitive**: measured 2026-10-22, `ResourceType=instance` / `Instance` return identical
results (`ecs.g8i.large` in Hangzhou, `TradePrice=0.60725 CNY`, components bandwidth 0.0 / image 0.0 /
systemDisk 0.084 / instanceType 0.52325). The code always sends lowercase, matching the RI channel convention.

Conventions for the remaining parameters of the two channels:

| Parameter | Regular instance channel | RI channel | What CLI --help claims |
|---|---|---|---|
| `ResourceType` | `instance` (case-insensitive) | `reservedinstance` | No RI in the enum |
| `OfferingType` | `PostPaid` (reused as the payment type) | `No Upfront` / `Partial Upfront` / `All Upfront` | Lists only the 3 RI values |
| `Platform` | `Linux` / `Windows`; always sent, never reaches the price (see the image-component measurement above) | `linux` / `windows` (lowercase) | `Windows` / `Linux` |
| `Scope` | not sent | `Region` or `Zone`; `Zone` must carry `ZoneId` | `Region` / `Zone` |
| `Period`+`PriceUnit` | `Month`/`Year` | `Month`(1/2/3/4/5/6/7/8/9) / `Year`(1, 3, 5 — see below) | — |

`OfferingType` → `billing.payment_option` mapping:
`No Upfront`→`zero`, `Partial Upfront`→`half`, `All Upfront`→`total`.

### The RI channel needs no image id; the OS literal did not change the measured price

Measured 2026-12-11 (China site, `cn-hangzhou`, `ecs.g8i.large`, `PriceUnit=Year Period=1`,
`Scope=Region`, `OfferingType=All Upfront`, no `ImageId`): `Platform=linux` and
`Platform=windows` both returned a quote and the two were identical — coupon `0.291717`
per hour, upfront `2555.44`, term total `3291.28`, `DetailInfo` count 0 in both. A Windows
RI quote is therefore never withheld for a missing image id: this channel takes the OS
literal and prices the coupon with no image component. That identity is one combination's
measurement, not a universal rule — never assert a Windows-specific RI rate from it, and
never claim the OS reached the price. The coupon's compute basis still includes `image`
(below), so the answer never says the Windows image licence is excluded from it.

### The RI year terms are 1, 3 and 5 — not a continuous range

Measured 2026-11-10 on both account sites, both RI kinds and all three payment options:
`PriceUnit=Year Period=5` (`--term P5Y`) returns a price. `Period=4` returns HTTP 400
`InvalidPeriod` ("The specified period is not valid.") for **every** offering type, so the year
values are an enumerated set, not a range; a requested term is never rounded to a nearby one.
`Period=2` was not measured.

cn-hangzhou `ecs.g6.large`, ESSD 40 GB, `Scope=Region`, doc hours convention (43800 h), CNY:

| Offering type | Up front | Recurring per hour | Coupon term total |
|---|---|---|---|
| `No Upfront` (`zero`) | 0.00 | 0.160000 | 7008.00 |
| `Partial Upfront` (`half`) | 2736.00 | 0.076000 | 6064.80 |
| `All Upfront` (`total`) | 5472.00 | 0.000000 | 5472.00 |

ap-southeast-1 `ecs.g8i.large` on the international-site account, same disk and scope, USD:

| Offering type | Up front | Recurring per hour | Coupon term total |
|---|---|---|---|
| `No Upfront` (`zero`) | 0.00 | 0.042200 | 1848.36 |
| `Partial Upfront` (`half`) | 723.90 | 0.020100 | 1604.28 |
| `All Upfront` (`total`) | 1447.80 | 0.000000 | 1447.80 |

The term total already contains the up-front part (`2736.00 + 0.076000 × 43800 = 6064.80`), so
adding `upfront_price` on top of `term_total_price` counts it twice. Both tables are coupon-only
figures; the whole-order column adds the non-deducted components back. `Scope=Zone` quotes the
same five-year amount for the same type and zone (cn-hangzhou-j, All Upfront, 5472.00 CNY), which
still does not make the two kinds interchangeable.

Term hours come from the hours convention, not a per-term constant: 43800 h under `doc`
(8760 × 5), 43200 h under `360day` (8640 × 5). With `--compare-sp`, `P5Y` derives `Cycle=5:Year`
so both sides cover the same five years — the `5:Year` rate times one year of hours would
understate the commitment fivefold.

Validation calls (RequestIds masked for publication): cn-hangzhou All Upfront,
international-site All Upfront, zone kind; `Period=4` refusals for All / Partial / No Upfront.

### The two RI kinds behind `Scope`

The purchase console offers a reserved instance as either **with a capacity reservation**
(`Scope=Zone`, zone-level) or **without one** (`Scope=Region`, region-level). `Scope` is
what selects the kind, and the two differ in what the customer gets for the money:

| | `Scope=Zone` | `Scope=Region` |
|---|---|---|
| `ZoneId` on the wire | required | not sent |
| Capacity | reserved in that zone | nothing reserved; no inventory guarantee |
| Deduction scope | pay-as-you-go instances in that zone only | any zone in the region |
| Instance type binding | the quoted instance type | interchangeable inside the instance family |

Measured 2026-11-04, `ecs.g8i.large` / 1 year / All Upfront / cn-hangzhou:

- **`Scope=Zone` without a `ZoneId` still returns a price**, and the same one as
  `Scope=Region` (`TradePrice` 2555.44 CNY, 0.295769 CNY/hour over the 360-day
  convention). The server does not validate the pairing, so a zone-scope quote without a
  zone would be the region price wearing a zone label. The script refuses that combination
  as `invalid_parameter` before any call and never picks a zone itself.
- **`Scope=Region` accepts a `ZoneId` and ignores it for the RI amount.** The script drops
  it, so the request, `results[].subject.zone_id` and `billing.ri_scope` cannot disagree.
- Equal prices do **not** make the kinds interchangeable: only the zone-scope one reserves
  capacity, and it is bound to the exact instance type instead of the family.

Both kinds need sufficient inventory at the moment of purchase or the order fails; buying
one is never proof the other would have been available. The kind mapping is from the
Alibaba Cloud reserved-instance purchase documentation (help.aliyun.com), read 2026-11-04.

The script never picks a kind for the customer. An omitted scope or payment option is
clarified with the customer before running (SKILL.md section 6); the script's own default
when a dimension is still omitted is to quote **both** — a
`Scope=Region` leg with no `ZoneId` and a `Scope=Zone` leg carrying the single `--zone` — each
row labelled in `billing.ri_scope` and `comparison.reserved_instance.ri_scope`, with a warning
that the two are different products and that an equal amount does not make them
interchangeable. `--scope Zone` without a zone is a structured `invalid_parameter` gap raised
before any API call, not a fallback to the region kind.

### What the coupon deducts, and what has to be added back

An RI deducts **compute only**. The system disk and public bandwidth keep being charged at
their pay-as-you-go price, so the coupon's own hourly price is not what the customer pays
per hour for the order.

Measured 2026-12-11 (China site, `cn-hangzhou`, `ecs.g8i.large`, `P1Y`, `Scope=Region`,
`All Upfront`): the coupon price is invariant to system-disk size and public bandwidth —
base / 200 GiB disk / 5 Mbps / both all returned coupon `0.291717` per hour and upfront
`2555.44`, while the whole-order hourly rose by exactly those components' pay-as-you-go
price (`0.375717` / `0.711717` / `0.688217` / `1.024217`). Disk and bandwidth therefore sit
outside the coupon's pricing and deduction scope and are added back at their own
pay-as-you-go price. The decomposition is visible in the whole-order versus instance-spec
hourly columns; a customer-facing sentence restating it is optional, not mandatory.

The coupon's compute basis is the `instanceType` + `image` components of the pay-as-you-go
quote. Measured (section 7): that sum equals `InstanceType` exactly — 0.52325 CNY/hour for
`ecs.g8i.large` in cn-hangzhou — because the image component measured `0.0` there. `image`
is therefore inside the coupon's compute basis and is **not** an add-back item; listing it
as one would contradict the subtraction. The comparison table's `compute_*` columns use a
narrower report basis: the `instanceType` component only. When the image carries a price
the two bases differ, and the RI quote returns no per-component breakdown (`DetailInfo`
count 0, measured on a China-site account), so the RI row's `compute_*` cells are `null`
with an unsplit note — never an estimated split.

Everything else the pay-as-you-go quote priced is added back, from that same quote:

| Field | Basis |
|---|---|
| `discount.baseline_hourly_price`, `prices.*` | the coupon's own compute basis |
| `comparison.pay_as_you_go.compute_unit_hourly_price` | the instanceType component only — the table's instance-spec basis, narrower than the coupon basis when the image is priced |
| `comparison.non_deducted_unit_hourly_price` | system disk + public bandwidth, pay-as-you-go |
| `comparison.reserved_instance.coupon_unit_hourly_price` | the coupon alone |
| `comparison.reserved_instance.unit_hourly_price` | coupon + add-back = the whole order |

`comparison.scope` is `whole_order_components`, the same scope `discount-compare` and
`subscription-sp` use, so the savings-plan side covers the same module list here and
neither side wins on coverage. The add-back is unconditional — it does not need
`--compare-sp`, which only controls whether a savings-plan column is queried at all.

### The real error code of a failed RI pricing query

Measured with `ecs.g8i.large` / 1 year / region:

| OfferingType | Result |
|---|---|
| `All Upfront` | Success, TradePrice 263.72 CNY |
| `No Upfront` | Failure, `code=PRICE.PRICING_PLAN_RESULT_NOT_FOUND`, `httpStatusCode=500` |

No Upfront goes through the `NoUpfrontRIWhiteList` whitelist; **an account that is not on the whitelist gets
500 + pricing plan not found, not a clean "not eligible" error code**. There is no dedicated error code for
"0-prepaid unavailable or account not eligible", so this skill maps it itself:

```
PRICE.PRICING_PLAN_RESULT_NOT_FOUND  →  reason=no_quote
                                          message notes "the account may not have 0-prepaid RI eligibility"
```

### Site routing and combination-level coverage

RI needs no commodity code from the caller: `DescribePrice` with `ResourceType=reservedinstance`
is routed by the account, so the same command serves the China site and the International site
alike. `PRICING_PLAN_RESULT_NOT_FOUND` is a **combination-level** fact (instance type × region ×
term × payment option × OS): that combination has no pricing plan, which does not mean RI is
unavailable for the account or for the site. A China-site account does get RI quotes in overseas
regions. Report the `no_quote` with the API's own code and message; never attribute it to the
site, and never infer the account's site from the region prefix.

## 3. Four Traps in DescribeSpotPriceHistory

1. **`StartTime` defaults to `EndTime - 3 hours`, not 24 hours.**
   A caller asking for the last 24 hours must **always pass StartTime explicitly**, otherwise the "default
   24 hours" actually returns only 3 hours of data and raises no error.
2. **`NetworkType` is Required**, but it is not in the scenario's input list. Values: `vpc` / `classic`.
3. `OSType` takes **lowercase** `linux` / `windows`.
4. **An empty result is usually a zone-level fact, not a failed call.** Measured 2026-10-22 (same 24-hour window,
   `NetworkType=vpc`, `OSType=linux`, `ecs.g8i.large`): `cn-hangzhou-i` returned **0 records**
   (`SpotDuration=0` and `1` both return 0), while `cn-hangzhou-j` and `cn-hangzhou-k` returned **25 records** each.
   ⇒ On `no_history_data`, switch zones first; do not retry as-is, and never conclude "this instance type has no Spot supply".

`SpotDuration` is a real parameter of this API too (Optional, Integer); do not assume only DescribePrice has it.
Paging uses `Offset` / `NextOffset` (not PageNumber/PageSize).

## 4. DescribePrice has no SpotPriceLimit parameter

`SpotPriceLimit` is treated as a mandatory input for a `SpotWithPriceLimit` bid, but measured: it is **not** among
the 50 parameters of `DescribePrice`. It can only be echoed as a client-side display field and takes no part in
the pricing query or discount calculation (the discount rule already assumes this).

So the two cap checks this Skill performs — greater than zero, at most 3 decimals — are **client-side conventions**,
not API constraints: quoted spot prices carry 3 decimals, and whatever limit `RunInstances.SpotPriceLimit` applies
was never measured. Report them as this Skill's rule and name which side refused the value; never write that the
API rejected it.

Spot pricing queries use `SpotStrategy=SpotAsPriceGo|SpotWithPriceLimit` + `SpotDuration=0|1`,
and `SpotStrategy` takes effect only when `PriceUnit=Hour` and `Period=1` (consistent with the discount formula).

## 5. Three Sets of Platform Literals

| API / channel | Parameter name | Values |
|---|---|---|
| DescribePrice regular instance | `Platform` | `Linux` / `Windows` |
| DescribePrice RI | `Platform` | `linux` / `windows` (lowercase) |
| DescribeSpotPriceHistory | `OSType` | `linux` / `windows` (lowercase) |
| Output contract `subject.platform` | — | `Linux` / `Windows` |

No such mapping table is published. Conversion is centralized in the `PLATFORM_*` constants of `pricing.py`.

## 6. QuerySavingsPlansDiscount (BssOpenApi)

- Version `2017-12-14`. This is the only non-ECS API in the skill and the only one whose endpoint
  is **not** composed from the queried region. Every ECS call passes no endpoint at all and lets
  the CLI build `ecs.<region>.aliyuncs.com`, which is what makes overseas regions work.
- **The endpoint is authorized against the caller account's site, not against the region.**
  Measured 2026-11-10 with one China-site account and one International-site account:

| Account | Endpoint | `CommodityCode` | `Region` | Result |
|---|---|---|---|---|
| China | `business.aliyuncs.com` | `ecs` | cn-hangzhou | 19 items |
| China | `business.aliyuncs.com` | `ecs` | ap-southeast-1 | 27 items |
| China | `business.aliyuncs.com` | `ecs_intl` | ap-southeast-1 | **0 items** |
| China | `business.ap-southeast-1.aliyuncs.com` | `ecs` | cn-hangzhou | **400 `NotApplicable`** |
| International | `business.ap-southeast-1.aliyuncs.com` | `ecs_intl` | ap-southeast-1 | 27 items |
| International | `business.ap-southeast-1.aliyuncs.com` | `ecs` | ap-southeast-1 | **0 items** |
| International | `business.aliyuncs.com` | `ecs_intl`, then `ecs` | ap-southeast-1 | **400 `NotApplicable`** both times |

  Both mismatch directions return HTTP 400 `NotApplicable`: "You are not authorized to call the API
  operation. Please check whether the caller site matches the API domain regionId." A China account
  querying ap-southeast-1 through the China endpoint still gets its 27 rows, and an International
  account querying cn-hangzhou through the International endpoint still gets 19. Choosing the
  endpoint from the region prefix would therefore break two cases that work today.
- **`CommodityCode` is Required and is paired with the endpoint**: `ecs` on the China endpoint,
  `ecs_intl` on the International one. The cross combinations return **zero items, not an error**,
  so switching only the endpoint would turn a loud 400 into a silent false negative that reads as
  "this family has no savings-plan discount". Omitting the parameter, or having it silently
  ignored, returns the full set or nothing — the same class of false negative.
- The site is resolved from the account, never from the region. `DescribePrice` already returns the
  account's `Currency` (measured on the same ap-southeast-1 / ecs.g8i.large query: `CNY` for the
  China account with TradePrice 0.7309, `USD` for the International account with 0.10524), so every
  subcommand that has a price in hand passes that currency to the site table in `aliyun_api.py`
  and makes no probe call. `sp-discount` and `discount-compare` query the discount before any price
  call, so they try the China endpoint first and switch **only** on `NotApplicable`; the resolved
  site is cached on the client for the rest of the run. Any other code — a RAM denial, throttling —
  is reported as itself, because retrying it on the other endpoint would relabel a permission
  problem as a site problem.
- `--commodity-code` overrides the site default and has no default of its own. A wrong override
  still returns zero items and still lands in `missing_items`.
- `SpnCommodityCode` is optional and is left unset: it is not needed once the pair above is right.
- Response shape: `Data.Items[]`, **no `TotalCount`** (although `PageNum`/`PageSize` are accepted),
  so truncation is undetectable — you must check yourself whether the number of Items equals PageSize.
- Item fields: `ModuleName` (a display string, **no ModuleCode**), `Spec`, `DiscountRate`,
  `ContractDiscountRate`, `Cycle`, `PayMode`, `SpnType`, `Region` (display name),
  `RegionCode` (the real ID, or the wildcard `ALL_MATCH`).
- The response **does not echo** `CommodityCode` / `SpnCommodityCode`, so you cannot use the response to verify that filtering took effect.

### The discount is per module, not a single number

Measured with `CommodityCode=ecs, Cycle=1:Year, PayMode=total, SpnType=ecs, Region=cn-hangzhou,
Spec=ecs.g8i`: 19 records, 4 modules, **3 distinct discount rates**:

| Module (`ModuleName` is a display string returned verbatim; the literals are keys of `spn-modules.json`) | Shape of the Spec value | DiscountRate |
|---|---|---|
| instance type | `ecs.g8i` (instance family) | 0.430 |
| operating system | `ecs.g8i` (instance family) | 0.430 |
| public bandwidth | `1.00Mbps`…`5.00Mbps`, `-` (wildcard) | 0.425 |
| system disk | disk category **display name**, plus the API codes `cloud_essd_entry` and (International site only) `cloud_auto` | 0.567 or 0.850 |

`Spec=ecs.g8i` filters only the instance type / operating system modules; bandwidth and system disk return the **complete tier list**.

**⇒ "SP price multiplier = the ContractDiscountRate or DiscountRate used" is wrong**:
it assumes one discount rate per instance family. The actual calculation must take a rate per component and then sum.

### Two literals differ between the sites, and one region code is a wildcard

Measured 2026-11-10 on the same `Spec=ecs.g8i, Cycle=1:Year, PayMode=total, SpnType=ecs` query
against both sites, for `Region=ap-southeast-1` (27 items each) and `Region=cn-hangzhou`
(19 items each). The item keys are identical on both sites; only these differ:

| What | China site | International site |
|---|---|---|
| `ModuleName` of the compute module | one display string | a **shorter** display string |
| `Spec` of the `cloud_auto` disk tier | a display name | the API code `cloud_auto` |
| `RegionCode` of 8 of the 19 disk rows in ap-southeast-1 | the requested region | `ALL_MATCH` |

Every other literal — the operating-system, bandwidth and system-disk module names, all the other
disk tier names, the bandwidth `-` wildcard and the `1.00Mbps`…`5.00Mbps` tiers — was byte-identical
on both sites, and the rates for the same region and cycle were identical too. Both spellings of
each differing literal are listed in `spn-modules.json`; the lookup searches all of them and
reports the one the API actually returned, verbatim. Neither site is normalized into the other's
spelling, and no third spelling is guessed.

This is not cosmetic. A lookup that knows only the China literals finds no rate for the compute
module or the AutoPL disk on the International site, and those components are then carried into the
savings-plan total at their own pay-as-you-go price with no reduction. The row still succeeds, so
the total is silently **too high**. Fixing the endpoint without fixing the literals converts one
bug into another.

`ALL_MATCH` means "configured for every region", not "the filter did not take effect": those rows
carry the same rate as the region-specific rows beside them. The region self-check therefore exempts
that one sentinel and still warns on any genuinely different region code.

### The rate is also configured per payment mode: `PayMode` changes the number

Measured 2026-11-04 on the same family, region and `Cycle=1:Year`, `SpnType=ecs`, with one
query per `PayMode` (the wire literals are `zero` / `half` / `total`):

| Module | `zero` | `half` | `total` |
|---|---|---|---|
| instance type | 0.470 | 0.439 | 0.430 |
| operating system | 0.470 | 0.439 | 0.430 |
| public bandwidth | 0.464 | 0.434 | 0.425 |
| system disk | 0.619 / 0.928 | 0.578 / 0.867 | 0.567 / 0.850 |

Every module is cheaper at `total` than at `zero`, so one mode's rate is not a representative
of the family either. This is not cosmetic — the recommendation itself flips. Measured
`ecs.g8i.large` / cn-hangzhou / one year / ESSD PL1 40 GiB, subscription `TradePrice`
2367.05 CNY against the savings-plan cost calculated from those rates for the same commitment,
`--hours-convention 360day` (8640 h in the year, the convention this Skill passes):

| `--sp-pay-mode` | calculated SP total | subscription − SP | lower period cost |
|---|---|---|---|
| `zero` | 2574.06 | -207.01 | subscription |
| `half` | 2404.16 | -37.11 | subscription |
| `total` | 2355.48 | +11.57 | savings plan |

The hour count is part of that verdict, not a footnote: the same query at `--hours-convention doc`
(8760 h) puts the subscription lower in **all three** modes, the `total` SP total becoming
2388.20 CNY against the same 2367.05. A period total must therefore always carry the convention
it was computed under; quoting one table's totals beside another convention's hours is a wrong
number, not a rounding difference.

A query that quietly picked one payment mode could therefore return the opposite advice from
the one the customer would act on. An omitted mode is clarified with the customer before
running (SKILL.md section 6); the script's own default when it is still omitted is to
query all three modes and label every row with `billing.payment_option`; `ri --compare-sp`
does the same and pairs an RI row only with the SP figures of **its own** option, reporting a
`not_comparable` gap for any option the user excluded with `--sp-pay-mode`.

### The rate is also configured per plan type: `SpnType` changes the number

`SpnType=ecs` is the compute-type savings plan, `SpnType=universal` the universal one. They are
two products with separately configured rates, not two views of one. Measured 2026-11-10 with
`CommodityCode=ecs, Cycle=1:Year, Region=cn-hangzhou, Spec=ecs.g8i`, one query per type per mode:

| Module | `SpnType` | `zero` | `half` | `total` |
|---|---|---|---|---|
| instance type | `ecs` | 0.470 | 0.439 | 0.430 |
| instance type | `universal` | 0.767 | 0.717 | 0.703 |
| operating system | `ecs` | 0.470 | 0.439 | 0.430 |
| operating system | `universal` | 0.767 | 0.717 | 0.703 |
| system disk `cloud_essd` PL1 | `ecs` | 0.619 | 0.578 | 0.567 |
| system disk `cloud_essd` PL1 | `universal` | 0.767 | 0.720 | 0.700 |
| system disk `cloud_auto` | `ecs` | 0.619 | 0.578 | 0.567 |
| system disk `cloud_auto` | `universal` | 0.767 | 0.720 | 0.700 |
| public bandwidth | both, identical | 0.464 | 0.434 | 0.425 |

Both queries returned **57 items over the same 19 module/Spec combinations with nothing
missing**, so the universal plan does not cover more modules than the compute one: the
difference is rate depth, not coverage. The older disk tiers (`cloud`, `cloud_efficiency`,
`cloud_ssd`, the local disks) are configured at `1.000` under `universal` against
`0.928 / 0.867 / 0.850` under `ecs`. A rate of `1.000` is a configured rate with no reduction,
not an absent one, and it enters the whole-order total at the pay-as-you-go price like any
other rate — it is not a `spec_unmatched` gap.

The advice flips with the type. Measured the same day with `ri --compare-sp` on `ecs.g8i.large`,
one year, ESSD PL1 40 GiB, Linux, whole order, `--hours-convention doc` (8760 h), both types
queried:

| Region and mode | Currency | Pay-as-you-go /h | RI whole order /h | SP `ecs` /h | SP `universal` /h | Lower whole-order cost |
|---|---|---|---|---|---|---|
| cn-hangzhou, `total` | CNY | 0.607250 | 0.375717 | 0.272626 | 0.426645 | savings plan for `ecs`, reserved instance for `universal` |
| cn-hangzhou, `half` | CNY | 0.607250 | 0.383858 | 0.278259 | 0.435650 | savings plan for `ecs`, reserved instance for `universal` |
| cn-hangzhou, `zero` | CNY | 0.607250 | 0.407000 | 0.297924 | 0.465761 | savings plan for `ecs`, reserved instance for `universal` |
| ap-southeast-1, `total` | USD | 0.106248 | 0.084066 | 0.068234 | 0.102764 | savings plan for `ecs`, reserved instance for `universal` |

A query that quietly picked the compute type would tell this customer to buy a savings plan;
one that picked the universal type would tell them to buy a reserved instance. Neither stands
in for the other. An omitted type is clarified with the customer before running (SKILL.md
section 6); the script's own default when it is still omitted is to query both types, one row
per type per mode, each labelled with
`billing.sp_type`. `ri --compare-sp` pairs an RI row only with the SP figures of its own type
**and** its own payment option. Repeating `--sp-type` narrows the query and is echoed in
`request.sp_types`; a type that returns no items is a `no_quote` gap naming that `SpnType`, and
the other type's rows are unaffected.

### `Cycle` is a contract length, and the rate is configured per cycle as well

Measured 2026-11-10 with `CommodityCode=ecs, PayMode=total, SpnType=ecs, Region=cn-hangzhou,
Spec=ecs.g8i`, one query per `Cycle`:

| Module | `1:Year` | `3:Year` | `5:Year` |
|---|---|---|---|
| instance type | 0.430 | 0.284 | 0.160 |
| system disk (ESSD) | 0.567 | 0.333 | 0.333 |

The server echoes `Cycle` on every item. The disk rate does not deepen from three years to five
while the compute rate does, so one cycle's rate is never obtained by scaling another's.

`Cycle=4:Year` returns **zero items**: a length the product does not sell is answered with an
empty table rather than an error, so it looks exactly like "this family has no discount". The
client therefore offers only `1:Year`, `3:Year` and `5:Year` on `--sp-cycle`, the three lengths
the purchase page lists for both the compute and the universal savings plan
(https://help.aliyun.com/zh/ecs/purchase-savings-plan). That restriction is this skill's
convention: an offered value outside the three is refused by the argument parser, not by the API.

**The contract total must cover that many years of hours.** Both `contract_total_commitment` and
`pay_as_you_go.sp_contract_term_total_price` are the hourly price × the cycle's years × the annual
hour count (8760 documented, 8640 in the 360-day convention). Measured `ecs.g8i.large` /
cn-hangzhou / ESSD PL1 40 GiB / Linux / `total`, whole order, `--hours-convention doc`:

| `Cycle` | calculated hourly | contract hours | contract commitment (CNY) |
|---|---|---|---|
| `1:Year` | 0.272626 | 8760 | 2388.199380 |
| `3:Year` | 0.176575 | 26280 | 4640.391000 |
| `5:Year` | 0.111692 | 43800 | 4892.109600 |

A deeper hourly rate does not mean a smaller commitment: the five-year total is the largest of the
three. Pricing a five-year rate against one year of hours understates the commitment fivefold
while the row still reads `5:Year`, which is why the hours come from the cycle and not from a
default term.

`subscription-sp` has no `--sp-cycle`: its contract length is derived from `--durations`
(`P1M`/`P1Y` → `1:Year`, `P3Y` → `3:Year`) so that both sides cover the same period. Passing the
flag there is refused outright instead of being ignored.

### How large the error is when one rate is applied to the whole order (measured)

Comparison using real `DescribePrice` component prices × the module rates in the table above:

| Configuration | One rate (0.430) vs each component's own rate | Relative error |
|---|---|---|
| g8i.large + 20G default disk | 0.777003 vs 0.779672 | -0.003% |
| g8i.large + 500G ESSD PL1 + 100Mbps | 11.0234 vs 11.0469 | -0.21% |
| g8i.large + 2048G ESSD PL3 (disk is 97% of the total) | 7.6224 vs 9.9792 | **-23.62%** |

The error bound is set by the spread between module rates (worst case about -49% at 0.430 vs 0.850). The direction
is always **underestimating the SP price and overestimating the savings ratio**, i.e. against the customer. The larger the disk/bandwidth share, the worse it gets.

### System disk category → SPN Spec display name mapping

The `Spec` of the system disk module is mostly a Chinese display name returned verbatim by the API, so the mapping
table lives in the SPN module mapping at the references root; its keys are those literals and must never be translated.
**Never guess and never substitute when the mapping misses**: the component keeps `match=spec_unmatched`, stays in
the comparison and is carried into the savings-plan total at its own pay-as-you-go price with no reduction; the list
of Spec values the API did configure travels with the warning that names it, and no rate of another tier is used in
its place. There is no fallback: a rate taken from a different tier would produce a price the customer cannot
actually get.

Each mapping entry also carries a `confidence`. `confident` is used directly. `probable` — the
two local-disk tiers, whose display names were never observed in a returned `Spec` — is still
used, but when a rate is found through it the script emits a warning naming the inferred
mapping, and the answer relays that warning like any other.

## 7. Cross-validation: BssOpenApi is an independent channel — list prices match, the one-year trade price does not

Verified on 2026-10-22 with the configuration `ecs.g8i.large` / cn-hangzhou / `cloud_essd` 40 GiB PL1 / Linux.
The left column is `ecs DescribePrice`, the channel this skill uses; the right column is a completely separate pricing channel, `bssopenapi`.

| Basis | DescribePrice | BssOpenApi | Consistent? |
|---|---|---|---|
| Pay-as-you-go · compute component | 0.52325 CNY/hour | `GetPayAsYouGoPrice` InstanceType = 0.52325 | ✓ exactly equal |
| Pay-as-you-go · system disk | 0.084 | PL1 unit price 0.0021 × 40 = 0.084 | ✓ exactly equal |
| One-month subscription · list price | 291.16 | `GetSubscriptionPrice` Month/1 = 291.16 | ✓ exactly equal |
| One-year subscription · list price | 3493.92 | Same as above, Year/1 `OriginalPrice` = 3493.92 (= 291.16×12) | ✓ exactly equal |
| One-year subscription · trade price | **2367.05** | **3421.92** | ✗ differs by 44.56% |

**The one-year trade price mismatch is not a defect; the two channels use different discount conventions**: DescribePrice
folds the ECS-side one-year discount into the components (instanceType 1959.05/3013.92 = 0.650001, systemDisk 408/480 = 0.85,
whole order 2367.05/3493.92 = 0.677477), whereas `GetSubscriptionPrice` applies 0.85 only to the system disk and returns the
compute part at 12× the monthly list price. ⇒ **For one-year and one-month trade prices only DescribePrice is authoritative**;
using the generic BSS subscription pricing query as the baseline would overstate the one-year price by 44.56%.

The BSS side is used only for validation and is **never called at skill runtime** (it is not declared in the RAM policy list at the references root).
Two traps: `ProductType` is mandatory, but its value for ECS is the **empty string** (passing `ecs` yields `ProductNotFind`);
`ModuleList.n.Config` must contain every `ConfigList` key returned by `DescribePricingModule`, and missing one yields
`PRICE.PRICING_PLAN_RESULT_NOT_FOUND` (the same error code as RI 0-prepaid ineligibility).

Validation calls (RequestIds masked for publication): pay-as-you-go, one-month, one-year.
