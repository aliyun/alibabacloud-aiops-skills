# Reporting Rules

How to turn a response JSON into an answer. `SKILL.md` section 8 keeps the
non-negotiable red lines; this file holds the full presentation contract, the evidence
behind the four traps, and the wording for each abnormal `reason`.

---

## 1. Reporting order

A successful answer has exactly three parts: **one-sentence conclusion, the table, the
table-footer reminder**. The conclusion part scales with the number of legs (user ruling
2026-12-07): a single-leg quote gets its one price sentence; a **two-leg price-only quote** gets
one sentence giving each leg its own price and its own unit — no ranking, and no hourly
normalization of a term total, since the hour counts are no longer disclosed; a **price-only
quote with three or more legs** has no conclusion part at all and opens with the baseline
sentence, letting the table answer. The comparison layouts keep their opening line. There is no data-provenance section, no missing-items section,
no standalone Basis or Risks section, and no meta narrative written by this Skill about its own answer; this Skill's customer content is limited to the block plus one gap/failure sentence. The
after-table note area is a **closed set**: only the sentences the template
(`scripts/report_render.py`) emits, one sentence each, never expanded and never merged
into paragraphs; self-added paragraphs, paragraph headings, record/tier counts, "nothing is missing / every
combination returned" assertions, query timestamps and interface-behaviour explanations are
all banned; dialogue-mechanics echoes ("no further question asked", "not re-asked") are
banned too, while naming a parameter as the user's confirmation stays allowed under the
question-history rule — the template's clause names the dimension **and its actual value**
(`操作系统 Linux 来自你的确认`), falls back to the dimension alone when the payload carries no
value, and never prints an internal field name. The echoed value obeys the same localization as
the table: a Chinese clause writes the region's local name and the zone letter (`地域 杭州、可用区 H`),
and a term as plain words (`期限 一年`) — the internal codes `P1M`/`P1Y` never reach the customer
anywhere, confirmation clause included; an English clause keeps the ids and writes `one year`.
The closed set governs this Skill's own after-table note area; a blocking gap is stated once in the
stopping path, and any other text is not this Skill's customer content.
The spot dimensions are named in Chinese (`抢占式策略`, `抢占式限价`), the wire enum staying verbatim. The before-table
configuration disclosure is closed the same way: the configuration baseline appears once in
the baseline sentence before the table; standalone "parameters you confirmed / parameter
source / this run's parameters" paragraphs and any recital of the dialogue process (script error text, clarification
provenance, self-corrections) are banned.
Query time, API names, RequestIds, trace ids, exit codes and retry counts are reported
only for **failed legs**, with the section 3 wording — a successful quote does not list
them. On `status=partial_success` the failures are as reportable as the successes: each
failed leg is stated where it happened (at query time or in the conclusion), with its
reason, never saved up into a closing section.

1. **Conclusion — one sentence, direct result first.** The sentence carries the instance
   specification, the region, the billing method and the price. The quotation configuration
   (which system disk / data disk / bandwidth / image basis the numbers include) is **not**
   part of it: that disclosure lives only in the baseline sentence before the table (emitted
   by the template). Answer only what was asked: billing methods the
   user did not ask about enter neither the table nor the conclusion — the sole exception is
   the pay-as-you-go baseline row of the comparison table (the basis of the two discount
   columns). For a comparison
   question the direct result comes first and the comparison is at most one subordinate
   clause after it — never a second enumeration of the table's numbers, never a formula.
   Multiple specifications or regions never get a per-row recital. In the **quote layout** a
   price-only question with three or more legs gets no opening line at all — the table is the
   answer — and with exactly two legs it gets one sentence carrying each leg's own price and
   unit; with a comparison
   ask (`--compare-intent`; the customer's `比一下` / `对比` counts as asking) the opening names the
   lowest leg first, and when the ranking gate refuses (cross-family, or only one comparable leg)
   it states the lowest and the highest as facts instead. In the **comparison and merged layouts**
   the same gate decides between lowest-first and the extremes fact sentence, and a price-only
   question there keeps the extremes sentence. A quote narrowed to the methods the customer named
   carries only those methods: no pay-as-you-go row and no pay-as-you-go leg in its ranking — the
   normalization baseline belongs to the comparison layouts alone. Every named leg carries two prices — the whole
   order and the instance-spec module — because a whole-order tie is not an instance-spec tie.
   An hourly opening never mixes a term total into it: a term leg contributes its hourly price
   there, and its term total stays in the table. A one-month (P1M) leg never enters the lowest-price candidate set, and a
   longer-term conclusion is never generalized to every period. Never say "X is cheaper" detached from a term.
   When something could not be quoted, its reason is stated in plain words where the template
   puts it: in the conclusion, or in that leg's after-table note (a no-price note carries the
   reason, plus the error code and RequestId when the payload has them). When no leg produced a price at all, the template's conclusion
   points at the after-table notes it emits itself — copy that pointer with the block, and never
   compose a reason or a pointer of your own.
   The "lowest" must be attributable: with one specification the opening names the spec and
   the region; with several, the spec name goes inside the winning item ("… is yearly (1 year)
   for ecs.c9i.large"). When two legs tie, say "tied" and list the tied items — never name
   only one of them, and the tie is judged on the raw values, never on the truncated display
   strings. **A ranking appears only when the customer asked to compare options or which is cheaper**
   (`--compare-intent`, the same gate on the quote, comparison and merged sides); a price-only
   quote gets the table with no opening line, and a price-only comparison gets the extremes fact
   sentence — neither picks for the customer.

   The one-sentence conclusion is required for **same-resource comparisons across billing
   methods**. Two shapes are exempt: a cross-family ranking (families with different
   CPU:memory ratios serve different workloads, so "cheapest family" is not a selection
   criterion — the extremes fact sentence carries the figures with no ranking verdict) and a pure rate
   query (`sp-discount`), whose answer is the rate table itself with no conclusion sentence.

   A one-month period gets no purchase verdict, and no "recommend X" appears unless the
   user actually asked for a commitment decision. When two amounts are equal at display
   precision, say "equal within display precision", never "no difference".
   **Never point at your own reply** — no "see the table below for details" written by the model
   as a substitute for answering; a composed conclusion must stand on its own. The template's own
   no-price conclusion is the one exception: it points at the notes the template also emits, and is
   copied verbatim (item 1 above).
2. **The table** — exactly three fixed layouts, no others: the quote table for a direct
   price query, the eleven-column comparison table for the comparison scenarios (`spot`
   included only when the customer sets it side by side with another billing method; when
   several instance families are compared, one sub-table per family is allowed with
   verbatim-identical headers and the region and sellable-status columns on every table —
   this does not violate the "one table" hard rule, which targets only the rate table), the
   rate table of section 2.2 for `sp-discount` (layouts in section 1.2). The column headers,
   the row order and the literal in every cell are emitted by the template; the model never
   invents a column, a row category or a second table chapter. **Every cell must appear literally in the JSON**:
   never regroup values into a category the JSON does not use, never restate a figure from
   memory, never supply a number the script did not return. Amounts, prices and ratios are
   6-decimal strings in the JSON; the top-level `display` mirrors them along the same paths
   into truncated presentation strings (money and hourly prices 4 decimals, discounts 2,
   `savings_rate` as a percent number to 2 decimals without the % sign; multipliers get no
   display string). When presenting, **copy the display strings verbatim**: money and unit
   prices 4 decimals, percentages 2 decimals, and the Chinese `折数` exactly 2 decimals
   (`5.80 折`, never `5.8 折`); a discount may only be copied from `display` (or by
   truncating `chinese_discount`) — recomputing it from values already shown in the table
   and then rounding is banned. Never derive another number from a presented
   value — re-run with different arguments instead. **Currency and unit live inside every
   money cell** (`results[].currency`); a standalone `金额单位：CNY` line is banned — the
   cells already carry it.
3. **Load-bearing statements travel with the table** — in the column that carries them or in a
   template sentence next to the table, never as a separate section and never dropped:
   - the reserved-instance add-back decomposition, carried by the whole-order and the
     instance-only columns (section 2.3);
   - the leg and region each campaign rule hit (the campaigns column is template-emitted);
   - campaign expiry and the purchase-limit constraint: one template after-table sentence,
     emitted whenever any leg hit a campaign and omitted when none did (section 2.4);
   - the spot instance-spec-only disclosure (template-emitted).
   The template emits no data-disk disclosure: the rate table has no data-disk row, and no
   sentence about data-disk coverage may be added beside it (section 2.2).
   A **block-level gap** — a specification the customer named cannot be quoted, a region
   that does not support it — is explained at clarification or query time, in the
   conclusion, or in the template's after-table note; a named sold-out specification gets its row in the quote table's sellable
   status column. **Non-block gaps** (sold-out specifications incidentally met while
   scanning a whole family) are not rendered at all. The script's `missing_items` block
   is still emitted in the JSON either way; only the report layer changed.
4. **Table-footer reminder — one sentence, not a section.** The footer names the billing
   kinds actually present in the table — pay-as-you-go, spot, subscription, reserved
   instance, savings plan — and never a kind this run did not query (an answer with only
   pay-as-you-go and monthly rows never mentions savings plans).
   **The wording splits by the nature of the number**: the kinds the pricing query returned
   (pay-as-you-go, spot, subscription, reserved instance) are called realtime quotes, while
   savings-plan amounts are stated as calculated from this account's own discount rates and
   not a transaction price returned by the pricing query — a rate-derived amount is never
   folded into "realtime quotes". Both halves stay one sentence and end with the same caveat:
   the actual transaction price may differ because of campaigns, contract agreements or
   inventory changes. The two load-bearing
   items stay: the latest spot quote is the market price of that moment, not a locked
   price, and history is not a forecast; and a quotation is not a transaction price or an
   entitlement to buy (section 4). The footer carries no campaign clause: each applied rule's
   description — the only place its purchase-limit text exists — is echoed verbatim in the campaign
   column, and the expiry/purchase-limit constraint is carried by the template's one after-table
   sentence (item 3), never by a sentence of your own.

`warnings` fall into two kinds with different destinations:

- The ones that change the **basis, the comparability, the price's nature or the
  commitment** are carried by the template, so copying the finished block relays them:
  the meaning of a 10.00 rate, the term conversion hours (in the baseline sentence), and
  the RequestId of each failed leg or no-price gap. Sellable status, campaign names and the
  SP share versus whole commitment are carried by table
  columns; the campaign expiry and purchase-limit constraint is carried by the template's one
  after-table sentence. No other after-table sentence restates them.
- The **plumbing and internal-basis** ones — retry counts, page counts, the region-name
  resolution echo, instance-type normalization, the default disk tier not verified as
  sellable, the combination-count note, the hours used for the schema check — stay in the
  JSON and never enter the customer answer. They fire on almost every run, and relaying
  each one would bury the answer (user ruling 2026-11-25: fewer sentences wins).

The template is the boundary: never add a sentence it does not carry, and never paste a raw
English warning string into an answer written in another language. `results[].notes` works
the same way — copy the ones the template selected, never compose a relay for the rest.

**The after-table notes and the footer are all emitted by the template**: the after-table
sentences of the comparison table, the quote table, the rate table and a merge, the `- ` bullet
layout, the footer composed from the billing kinds in the table, and the shape of the conclusion sentence (including not
pinning one region in a cross-region opening, no conclusion sentence for a merge across
instance types, and no conclusion sentence for a price-only quote of three or more legs or a
price-only quote merge)
are all decided by `scripts/report_render.py`; the model copies `report`
character for character and never adds a sentence the template does not carry, neither as a
bullet nor as prose. Banned by name: the campaign-asymmetry sentence, the unknown-leg sentence,
the sold-out recap, the SP share sentence, the by-zone breakdown, the default-disk-unchecked sentence, the rate source, the taken rate
column, unconfigured combinations, the meaning of a 10.00 rate, the data-disk scope, disk-tier
breakdowns, the payable-whether-used commitment reminder, deduction-takes-the-smaller,
no-stacking and never-above-pay-as-you-go (deleted by user ruling 2026-11-21). This is the only
copy of the list; `SKILL.md` item 2 points here instead of restating it.

### 1.1 Values that are echoed verbatim

A display name is never a substitute for an identifier. Every value below appears in the
answer exactly as the API or the user wrote it, in addition to any human-readable name:

| Value | Echo it as | Never as |
|---|---|---|
| Region | English `cn-hangzhou`; Chinese the localized name alone (`杭州`) | a Chinese `杭州（cn-hangzhou）`, or an English answer with only the display name |
| Zone | English `cn-hangzhou zone J`; Chinese `杭州 可用区J` | a Chinese `可用区J（cn-hangzhou-j）` |
| Instance type / family | `ecs.g8i.large`, `ecs.g8i` | a bare `g8i.large`, or a marketing name |
| SP terms | `ecs`, `universal`, `3:Year`, `half` | only their translated wording |
| A campaign rule the quote applied | `campaigns.applied_rules[].description`, character for character | a paraphrase such as "a one-year promotion", which drops the purchase limit written inside that string |
| A parameter the script rejected | `0.12345` — the exact string the user gave | a rounded `0.123` |

Region and zone are the one exception (user ruling 2026-12-07): a Chinese answer writes the
localized name alone and the id stays in the JSON, because the parenthetical id made every
cell bilingual; an English answer keeps the id. Every other identifier below may appear in
both forms side by side but may not be dropped, because it is the only form a reader can
paste into a console or a ticket. **The sellable-status cell is the exception**: it states what the
service found about local stock, it is not a value a reader pastes anywhere, so a Chinese
answer writes only `可售`/`已售罄`/`已关闭`/`未确认` and an English answer writes only the
API token — the raw code stays verbatim in the JSON.
**The reserved-instance and savings-plan rows carry `—` in the status cell**: those two products
are not judged by instance-type sellability and the script does not query it, so the cell answers
nothing; the pay-as-you-go, monthly, yearly and spot rows in the same table still carry the status
actually queried, or `未确认` when it was never queried.
**The campaign column follows the same rule**: a savings-plan row carries `—` (its amount is calculated
from a rate, no campaign query ran, so it must not claim "queried and nothing matched"); a reserved-instance
row carries the campaigns the API actually returned. **The zero-price image sentence** follows the returned
`image_os` and names the image ID when one was priced — never a hardcoded Linux. The campaign row differs in kind: it is a sentence, not a code, and
its qualifying clause — a purchase limit, a term — is part of that sentence. The last row
is the strictest: a rejected value is echoed character
for character, since rounding it hides the reason it was rejected — and the accepted
precision is stated next to it (spot prices carry 3 decimals).

That precision ceiling belongs to this Skill, not to the API: `DescribePrice` takes no
`SpotPriceLimit`, so a bid ceiling never reaches a pricing query, and whatever limit the
order side applies was never measured. Name which side refused the value; never write that
the API rejected it.

**The term-conversion hours stay in the JSON** (user ruling 2026-12-07, reversing the 0.0.64
baseline clause). The mandated `360day` convention (720 hours per month, 8640 per year) is this
Skill's own basis, not a number the customer asked for: the baseline carries no hour counts, and
neither does a conclusion, a term-total cell or a discount explanation. `assumptions.monthly_hours`
and `assumptions.annual_hours` keep the values for anyone reconciling the hourly figures.
The one exception is a customer who explicitly asks about the convention (for example "we count
a year as 365 days, recompute"): the run then uses that basis and the template states it
("term conversion uses 720 hours per month and 8760 hours per year, not 12:1"), because that
sentence answers what he asked. Emitted by the template and copied verbatim; never composed.

### 1.2 The three fixed table layouts

There are only three layouts: a direct quotation (`price`) is answered with the **quote
table**; the three comparison scenarios (`discount-compare`, `ri --compare-sp`,
`subscription-sp`) with the **comparison table**; `sp-discount` with the **rate table** of
section 2.2. `spot` is one of two, depending on how the customer asked: asked beside another
billing method ("how much cheaper than pay-as-you-go") it goes into the comparison table;
asked for the spot price or the spot discount alone ("what is the Spot price now") it goes
into the quote table, where a pay-as-you-go row is never added for the baseline - the
pay-as-you-go hourly price is only a normalization baseline, named once in the conclusion.

**The baseline sentence before the table, the column headers, the row order, the literal in
every cell, the skipping of zero-price components, the `whole-order total` row, the campaign
column, the availability wording, the after-table notes and the footer are all emitted by the
template** - see `QUOTE_HEADER` / `COMPARE_HEADER` and the render functions in
`scripts/report_render.py`. The model copies `report` character for character and invents no
column, row category or second table section; this file no longer restates the column specs.
For a multi-unit request the vendor quotes one unit (`Amount=1`): the unit price and the total
are two separate numbers and are never merged into one.

What the template does not cover stays with the model:

- **The finished `spot-history` answer is emitted by the template as well**
  (`render_spot_history`): copy verbatim the conclusion, the per-zone query-condition baseline
  (region, zone, instance spec, network type, OS type, protection period, the UTC window and the
  display time zone — a Chinese answer writes the zone as `可用区B`, the region already being named
  in that leg's baseline, while an English answer keeps `cn-hangzhou-b`), the statistics table (records, latest, minimum, maximum, arithmetic mean,
  median, plus P90, standard deviation and price changes when `--extended-stats` was asked for),
  the record table (local time, UTC timestamp, zone, spot price, pay-as-you-go origin price,
  discount vs pay-as-you-go, record status), the after-table sentences (the mean is the arithmetic
  mean of the returned records, not a time-weighted one and not a settlement price; the series
  covers compute only so it cannot be subtracted from a realtime quote; every point is the market
  price at that moment, not a locked price and not a prediction; whether the unit was verified;
  pagination that did not end normally is partial success; past 50 records the total and the number
  listed are both named) and the footer. **A zone that returned 0 records keeps the empty-result
  caveat even when other zones did return records**, naming those zones: 0 records is not evidence
  that the zone has no spot supply. Values are never labelled per hour when the unit is
  unverified - the template already branches on that, so the model adds no unit of its own, and the
  display time zone is written beside the window instead of a bare ISO string.
- **Two RI scopes quoting the same amount are never "either is the same"**:
  `billing.ri_scope=Zone` (the capacity-reserving kind) reserves stock in the zone named by
  `subject.zone_id`, deducts only pay-as-you-go instances in that zone and is bound to that
  instance type; `Region` (the non-reserving kind) reserves no stock, deducts across every zone
  in the region and is usable inside the family.
- **The bandwidth disclosure is emitted by the template** (in the quote layout only): configured
  as `PayByTraffic` it emits `公网带宽 X Mbps 按流量计费（PayByTraffic），流量费按实际用量另计，
  不含在上方小时价中`, and the whole-order row's label becomes `整单合计（不含流量费）` so the
  label cannot be read as a whole order that includes bandwidth; confirmed by the customer but never configured it emits
  `未配置公网带宽，本报价不含带宽费用`; never mentioned by the customer it emits nothing and
  writes no bandwidth row at all. In the model's own prose the vague `未计公网带宽费用` stays
  banned - it cannot be told apart from "we forgot to price it".

### 1.3 Words the customer already uses

**Never coin a term.** No invented product name, price category or abbreviation — not a
coined label for a calculated price, not "modeled price" as if it were a thing Alibaba
Cloud sells, not a compound built out of two field names. If a concept has no name the
customer already uses, describe it in a sentence. The product names are the customer's
own: pay-as-you-go, subscription, savings plan, reserved instance, spot. This holds in
every language the answer is written in: translate the sentence in the middle column,
never shorten it into a new label. **A Chinese answer writes the product name in Chinese**
— `节省计划`, never the English "Savings Plan" mixed into Chinese prose ( likewise `按量付费`,
`包年包月`, `预留实例券`, `抢占式实例`); only returned field literals and value codes
(`DiscountRate`, `ContractDiscountRate`, `ecs`, `universal`, `half`) stay verbatim.
**A Chinese answer never writes 「腿」 for a queried billing method** — name the product
directly (`按量付费本次查询失败`) or use 「这一项」; "leg" is internal shorthand, not a customer word.
**The spot charge cell reads `抢占式·随市场价` or `抢占式·限价`** — no `（Spot）` gloss in a
Chinese cell; the wire enum `SpotAsPriceGo` / `SpotWithPriceLimit` is named once in the
baseline sentence (`抢占式策略 SpotAsPriceGo`) and never repeated per cell.
Every customer-facing sentence stays in a single language: a Chinese answer is entirely
Chinese, an English answer entirely English — no English verb or phrase mixed into a
Chinese sentence ("跑一遍 DescribePrice"-style writing is banned); the field literals and
value codes kept verbatim above are the only exception.

**Internal field names are JSON-only.** Customer prose carries Chinese names only; raw
field names are banned even as parenthetical glosses (e.g. `实例规格（instanceType）`) —
they belong to the JSON alone. `status`, `missing_items`, `campaigns`,
`component_prices`, `compute_*`, `price_nature`, `recommendation_allowed`,
`commitment_equivalent`, `price_components_equivalent`, `comparable`, `unit_verified`,
`capped_by_pay_as_you_go`, `scope` and `match` are read and acted on, never printed as
tokens in the answer. Narrate the state in plain words — the query succeeded, nothing is
missing, no campaign rule matched — and print the returned **values** verbatim beside the
customer-facing wording (section 1.1). Banning field names never means translating the
values away: `cloud_essd`, `PL1`, `ecs`, `universal`, `half`
stay exactly as returned; only the surrounding sentence is translated. Region and zone ids
follow section 1.1: verbatim in an English answer, localized name alone in a Chinese one.

| Field or internal phrase | Say this | Never this |
|---|---|---|
| `price_nature=modeled_from_discount` | "calculated from the discount rate the discount query returned, because there is no savings-plan price query" | "modeled price" used as a product or a price kind |
| `price_nature=quoted_trade_price` | "the price the pricing query returned" | "the transaction price" — a quote is not a settled bill |
| `basis=modeled_from_catalog_discount_floored_at_pay_as_you_go` | "calculated from the discount rate the query returned for your account, and never above your pay-as-you-go price" | a coined compound, or "the discounted price" with no source |
| `price_multiplier` | an internal computation input; the customer-facing figure is the single form of the `chinese_discount` / `savings_rate` row below | printing the multiplier as an extra form beside the `折数` or the percentage |
| `chinese_discount` / `savings_rate` | **one form per report language**: a Chinese report writes the `折数` literally as `6.80 折` — exactly two decimals, never `6.8 折` (the `chinese_discount` value + `折`, meaning **paying** 68% of the pay-as-you-go price); an English report writes one percentage from `savings_rate` — the template emits the `52.72% less` form in the two discount columns and in the rate table, and prose may read "32% less than pay-as-you-go over the same period". The two are complementary dress of the same number — never stack them, and never add the multiplier as a third form | reading `6.80 折` as "68% off"; a one-decimal `折数` such as `5.8 折`; "save X%" with the baseline left implicit; the same value printed as multiplier + `折数` + percentage together |
| `billing.payment_option` / `pay_mode` | fixed translations, only the wording is fixed — which tiers are queried stays the customer's choice: `zero` = `0预付` / no upfront, `half` = `半预付` / partial upfront, `total` = `全预付` / full upfront, with the wire literal beside it. The API's `OfferingType` literals (`No Upfront` / `Partial Upfront` / `All Upfront`, parameter reference section 2) are wire values, not the customer-facing label | `免预付` or any other self-invented tier name; dropping the literal; `All Upfront` as the English label of a `total` row |
| `billing.sp_type` | `ecs` = `ECS计算型` / ECS compute type, `universal` = `通用型` / general purpose, literal beside the name | a bare `ecs` / `universal` with no customer-facing name |
| `component_prices[].resource` | `instanceType` = `实例规格` / instance specification, `systemDisk` = `系统盘` / system disk, `bandwidth` = `公网带宽` / public bandwidth, `image` = `镜像` / image — each named with the configuration that row actually prices (type id, disk category + size + level, Mbps) | the raw resource code as the row label; regrouping disk tiers into "other disks" / `其他云盘` |
| `unit_hourly_price`, `effective_hourly_cost` | the `整单小时价` column: for pay-as-you-go/spot the hourly quote itself, for a term product the term total over the hours of the term; the hour convention behind it is never stated | an invented unit name; the old label `折合每小时`, which reads as a conversion the customer cannot place |
| `term_total_price` | "total over the term"; the term is named once by the `Term` column (comparison layout) or the `Billing method` column (quote layout) and **is not repeated in the amount cell**, which carries only `（活动价）` when a campaign concession applies — `87.5200 CNY（活动价）`, `728.6400 CNY` | repeating in the amount cell a term the term column already states; the whole-contract commitment in the term-total column without saying so; `P1M` / `P1Y` in the customer answer at all — plain words only, the codes are internal |
| `contract_total_commitment` | "the total committed for the whole savings-plan contract" | putting it in the term-total column as if it were the cost of the period asked about |
| `unit_observation_period_allocated_total` | "the share of the contract cost attributed to this period" | "window" or "allocated amount" as a modifier; "a one-month savings plan" — no such product exists |
| `upfront_cash_obligation=null` | "not applicable to this payment mode" | "none" / "no up-front payment", which reads as free |
| `reserved_instance.upfront_price=null` | "the query did not provide an upfront/recurring split" | `0` |
| `capped_by_pay_as_you_go=true` | "the savings plan adds no reduction on this component; your pay-as-you-go price is already at or below the discounted one" | "the discount failed" |
| the reserved-instance add-back | "a reserved instance deducts compute only; the system disk and bandwidth keep being charged at their pay-as-you-go price and are added back, so the hourly figure is the whole order" | an "RI price" that is really the whole order, with no decomposition |
| `scope=whole_order_components` | "every side covers the same components: compute, system disk, image, bandwidth" | an untranslated internal label |
| "price component", "module" | "a part of your order — the instance, the system disk, the image, the public bandwidth", naming the parts that row actually prices | "module" as if the customer bought modules |
| `recommendation_allowed=false`, `commitment_equivalent=false` | the numbers, and no verdict | "worth it", "a good deal", "cheaper in all three periods" |
| `comparable=false` | "these two cannot be compared", with both sides raw | a difference of 0, or a ranking |
| `unit_verified=false` | "the unit of the historical series could not be confirmed" | labelling it "/hour" |
| availability on component and whole-order rows | write `—`: this run only queried the instance type's sellable status (`DestinationResource=InstanceType`); disk, bandwidth, image and whole-order rows were not queried | pasting the instance type's status onto rows that were never queried, as if confirmed |
| `availability=unknown` | the status cell says `未确认`; the three causes (no sellable record returned / status query failed / not queried) stay in `availability_reason` and the warnings in the JSON, with no after-table sentence | "not sellable", and equally "available"; writing the cause as after-table prose |
| `match=spec_unmatched`, `module_absent` | "the discount query has no rate configured for this component, so it is carried at its own pay-as-you-go price with no reduction", with the specs it did configure | a rate borrowed from another disk tier or payment mode; or dropping the whole comparison as incomparable |
| `assumptions.tax_mode` | nothing — leave it out of the answer. It is always `unknown` because the pricing APIs expose no tax basis, so it tells the customer nothing | "tax basis: unknown", or any coined tax term, anywhere in the answer |
| `assumptions.system_disk_default` | per field, in the baseline sentence: a field the customer gave is written as given, a field they did not give is marked `采用默认配置` — e.g. `系统盘 40GiB（客户指定），盘型 cloud_essd 与 PL1 采用默认配置`; nothing given keeps `系统盘未指定，采用默认配置 …` (the rate table writes `按默认档 … 渲染`), and a fully specified disk carries no default wording at all | `自动解析` or "automatically parsed", which invents a step the customer never asked for; calling the whole disk customer-specified when only one field was given |
| a successful leg's query mechanics | nothing — a successful quote carries no narration of how it was obtained | `被脚本漏掉`, `补查`, retry stories, zone-enumeration mechanics; plumbing words belong to failed legs only |
| `status=partial_success` | what succeeded **and** what failed, each with its reason | reporting only the successes |

---

## 2. The four traps, with evidence

### 2.1 `--platform Windows` alone does not price Windows

`Platform` does not reach the price, `ImageId` does. The measured table — including the
China-site Hangzhou image zero and why it must never be extrapolated to an overseas
Windows image — is in `references/api-params.md` section 1. What the answer does with it:
quote `assumptions.image_priced[].image_os` as the image basis, keep the image component in
`price_components` even at zero, and never read that zero as "the licence is free". When
the image component does carry a price, the licence fee rides in the whole-order total,
not in the instance-spec column.

To price Windows, pass a public Windows image id. Its shape is
`win<version>_<build>_x64_dtc_<lang>_40G_alibase_<yyyymmdd>.vhd`, where the trailing date
is the build date: ids copied out of an older document may already be withdrawn, in which
case `DescribePrice` returns `InvalidImageId.NotFound`. Report that as a rejected
parameter and ask for a current id — do not fall back to a Linux-basis quote and do not
pick an id yourself, because `DescribeImages` is not in this Skill's declared Action set.
When only `--platform Windows` was supplied, the script emits a warning carrying the
RequestId of that leg. After that warning, never present the number as a Windows price.

**The OS is never a must-ask** (user ruling 2026-12-07): with no Windows word from the
customer the run prices `Linux` and the baseline names it as a default
(`操作系统 Linux（默认）`). The template emits that clause only when the payload carries OS
evidence (`request.platform` or `assumptions.image_priced[].image_os`) — never a hardcoded
Linux. Windows is priced only on the customer's explicit word, and then the image id is asked
for any query that prices an image component. The RI channel is the exception: it takes the OS
literal and prices the coupon with no image component, so a Windows RI quote runs without an image
id and is never withheld for one (`references/api-params.md` section 2 measured it identical to
Linux on one combination — never assert a Windows-specific RI rate from that). RI still deducts
compute only — system disk and bandwidth are added back — and the coupon's compute basis is
`instanceType` + `image`, so the answer never claims the Windows image licence is excluded from it.

**The answer always states which image basis the numbers have**, quoting
`assumptions.image_priced[].image_os`. Either the request
carried no image id, in which case the answer says that `Platform` had no effect and the
image component came back `ImageOs=linux`, so these are Linux-basis quotes; or an image id
was used, in which case the answer names that id and says the user confirmed it. An image
id the agent picked on its own is not a confirmed one — ask first, then price. The
customer-facing note is emitted by the template (`镜像按 Linux 基准计价，价格为 0`):
no licence sermon, and no mention of Windows when the customer asked about Linux. For a
spot query the instance-spec-only disclosure is emitted by the template; never claim the quote
"does not distinguish operating systems".

Neither "Windows costs more" nor "Windows is free" is a safe assumption — read the returned
components, never the OS name (measured table in `references/api-params.md` section 1).

### 2.2 An SP discount is not one number

`QuerySavingsPlansDiscount` returns a rate **per module and per payment mode**, not per
instance family. The wire `PayMode` literals are `zero` / `half` / `total`; the measured
per-module rate table is in `references/api-params.md` section 6.

Any statement of the form "this family gets 43% off with SP" is wrong. The
`price_multiplier` emitted by `discount-compare` and `subscription-sp` is
calculated from each component's own rate for the specific configuration queried; the
per-component detail is in `discount.module_breakdown`. Report the combined figure (in
the single form of section 1.3) together with the per-component rates, and say which
configuration the figure was calculated for.

**Rate table layout (`sp-discount`) — one single table.** A baseline sentence above the
table: all discounts below are relative to pay-as-you-go, with the contract term named.
`QuerySavingsPlansDiscount` takes no OS parameter, so the baseline never prints an OS; the
pricing subcommands run at the `Linux` default without asking (section 2.1).
**Every clarification goes through the host's question mechanism (popup) with the candidates
listed** — a prose-only question that ends the turn is not a clarification, because the customer
has nowhere to answer; for a family-only request the popup lists the family's sellable sizes so
the user picks the scale. When the candidates outnumber the popup's per-question option capacity,
keep the top N by sellable size count (N = the host's option limit) and disclose the total plus the
fact that any other family or size can be typed in directly — never truncate silently.
**Clarify first**: an omitted plan type or payment mode is asked before running (2 types ×
3 modes = 6 candidates plus "all"), only the missing dimension is asked, and every
combination is queried only on an explicit "all". The gate is procedural: the script itself
expands an omitted type/mode to all combinations and defaults the cycle to 1:Year without
refusing, so asking first is the model's job. **Do not clarify the system-disk tier**:
the rate is configured per disk tier, but the tier has a default (`cloud_essd` 40GiB `PL1`),
so query at the default and disclose it once in the baseline sentence **field by field**: what the
customer gave is written as given, what they did not give is marked as the default configuration
(section 1.3). When the customer names a
tier themselves (`--system-disk-category`), render that tier's rate only — never pass another
tier's rate off as theirs. Enumerating every tier unasked buries the answer; all tiers appear
only when the customer explicitly asks for all of them.

The row-label column is the template's own module column (`RATE_HEADER_LABEL`) — never a
coined variant such as `订单组成部分`. Rows, in this fixed order: `实例规格` → `操作系统`
(its own row — it has its own rate, which can differ from the instance rate) → `系统盘` →
`公网带宽`. Columns render **only the chosen type and mode combinations**, each headed with
the fixed translations of section 1.3 and the wire literals beside them (plan type · payment
mode); the full six-column layout (both types × all three modes) appears only when the
customer explicitly asked for all. One table, never
one table per plan type and never a second chapter restating the rates. Rates appear in
one form only (section 1.3); a rate of `1.000` means "configured, no reduction", not "not
covered". **A row label is the bare customer-facing module name and nothing else** — the
template emits no configuration in it. Which system-disk tier was priced (the default
`cloud_essd` 40GiB `PL1` when the customer named none, otherwise the tier they named, with
disk type and performance level) is stated once in the baseline sentence before the table,
field by field — customer-given fields as given, the rest marked as defaults;
row labels neither repeat nor expand it. Interface-returned module names, `Spec` literals,
cross-row references ("same as the row above") and clarification provenance ("the tier you
chose") never enter a label either. A render-configuration
parameter with a default (system-disk tier defaults to cloud_essd 40GiB PL1) is **not
clarified**: query with the default and disclose it per field in the baseline sentence. The SP type,
prepayment mode and contract cycle are different products at different prices: they are
never defaulted and stay on the section 1 must-ask list. Only parameters outside these two
groups that have no default stop the run for a question.

**Data-disk coverage — not rendered.** Per the official savings-plan deduction rules, the
general-purpose plan supports data-disk capacity fees and the ECS compute plan does not.
This Skill's discount query is scoped to the ECS commodity (`CommodityCode=ecs`), which
does not include the data-disk module, so the rate table has no data-disk row and the
template emits no data-disk sentence; the model adds none either — the data-disk scope is on
the section 1 ban list. In a comparison leg, a data disk present in the quotation
configuration is carried into the savings-plan total at its pay-as-you-go price, with no row
and no sentence of its own; a configuration without a data disk simply has no row, which
answers only what was asked. Only when the customer explicitly asks about data-disk coverage
does the model answer, as a follow-up explanation outside the standard block: this query's
scope does not cover the data-disk rate, and the console's savings-plan discount detail page
carries it — never invent a rate, and never blame the API for "not returning" it.

**Discount source.** The two-rate-column min-rule (`DiscountRate` standard tier /
`ContractDiscountRate` contract tier) happens inside the script only; a rate-table answer
carries no source sentence, no named taken column, no 10.00-fold explanation, no
unconfigured-combination list and no data-disk scope note. Both columns are **this account's own savings-plan
discount configuration**, `DiscountRate` its standard tier and `ContractDiscountRate` its
contract tier. Never describe either column as "not your rate", as a public price list,
or as a catalog belonging to somebody else. What the rate is not is the realized deduction
on a particular bill — that takes the smaller of the discounted prices and the account's
pay-as-you-go price. When no component had a usable rate, `discount.source_field` is
`null` and the answer says no rate was returned instead of naming a column.

**Name the payment mode on every row, and never merge modes.** The mode is not a footnote:
the cheaper side flips between subscription and savings plan across `zero` / `half` /
`total`, and flips again between the `360day` and `doc` hour conventions, so a period total
is only meaningful with the convention it was computed under (measured totals in
`references/api-params.md` section 6). Quoting one mode without
saying so can hand the customer the opposite recommendation. An omitted payment mode is
clarified before running (candidates plus "all"); `sp-discount`,
`discount-compare` and `subscription-sp` answer with one row set per chosen mode, and every
mode runs only on an explicit "all", each labelled `billing.payment_option`; `ri --compare-sp` pairs an RI row only
with the SP figures of the same option, and an option the user excluded is reported as a
`not_comparable` gap rather than left as a blank column. The three RI payment options and
the two RI kinds are separate quotes for the same reason (section 1.2), and an omitted RI
scope or payment option is clarified before running like the SP dimensions; measured table in
`references/api-params.md` section 2.

**Name the plan type on every row, and never merge types.** The type is a product choice, not
a footnote: which side is cheaper against a reserved instance flips between the compute-type
and the universal plan, on both sites and in both currencies (measured table in
`references/api-params.md` section 6). An omitted
plan type is clarified before running (candidates plus "all"); all comparison-table scenarios
query one row per chosen type per mode, and both types run only on an explicit "all",
each labelled `billing.sp_type`; `ri --compare-sp` pairs an RI row only with the SP figures of
the same type **and** the same option. A type that returned no items is a `no_quote` gap naming
that `SpnType`, and it never drags down the other type's rows or the RI quote itself. Both
types cover the same modules, so a rate of `1.000` on a disk tier means "configured, no
reduction", not "not covered"; see the measured tables in `references/api-params.md` section 6.

**Discount direction: state the floor, never a bigger saving.** `QuerySavingsPlansDiscount`
returns this account's own savings-plan discount configuration: `catalog_rate` is its standard
tier and `contract_rate` its contract tier, each multiplied by that module's list price. Real
deduction takes the **smaller** of the standard-tier price, the contract-tier price and the
account's existing pay-as-you-go price — discounts never stack. The script applies that floor
per module, so the savings-plan unit price calculated this way is never above pay-as-you-go and
equal at worst.

- Show each module's `catalog_rate` (and `contract_rate` when present) as its own column. The
  customer can run the same query, so hiding the rate behind one combined number invites "where did
  43% come from" and makes the row unverifiable.
- When the pay-as-you-go price is already at or below the discounted price, say so: the
  savings plan adds no reduction on that component (`capped_by_pay_as_you_go` is `true` for it, and
  the script emits a matching warning). An account with a deeper pay-as-you-go discount gets
  nothing extra from the plan on that component; that is a real answer, not a rounding artifact.
- Never present the combined `price_multiplier` or `savings_rate` as the rate the customer will be
  billed at, and **never say the saving may be larger than calculated**. Both rate columns are
  already in the calculation and the pay-as-you-go floor is already applied, so the realized
  saving is the calculated one or **smaller**: usage that does not fill the committed amount is
  still paid for. The direction that may be stated plainly is the other one — the unit price is
  never above pay-as-you-go.
- If a component has no catalog price in the response (`component_original_price` is `null`), its
  SP figure could not be capped at pay-as-you-go and is a stacked-discount estimate; relay the warning instead of
  quoting that figure as a price.
- If a module's `Spec` cannot be matched (`match` is `spec_unmatched`, `module_absent` or
  `unknown_resource`), that component has **no usable rate**. It stays in the comparison and is
  carried into the savings-plan total at its own pay-as-you-go price with no reduction — the same
  outcome the customer gets when a configured rate is not deeper than pay-as-you-go — and the
  script names it in a warning. The row is **not** `not_comparable`. There is no substitute rate:
  relay the gap together with the `available_specs` the API did configure, say that the saving
  shown includes no reduction on that component, and never fill the module in from another tier,
  another payment mode or a marketing page.
- A rate outside (0,1] is not a discount. The script rejects it at the shared lookup, so it never
  enters a calculation; relay the raw columns as returned plus the rejection reason, and do not
  repair or clamp the number. A rejected rate leaves the component with no usable rate, so it is
  carried at pay-as-you-go exactly like an unconfigured one, and the reason must say "rejected",
  not "not configured".

The SPN module mapping at the references root holds the module-to-price-component
mapping, and section 6 of the parameter reference holds the raw measurements plus the
magnitude of the error produced by applying one rate to the whole order.

### 2.3 Spot history and spot realtime prices are not subtractable

Historical `SpotPrice` / `OriginPrice` from `DescribeSpotPriceHistory` cover **compute
only** and carry 3 decimals. The realtime `TradePrice` from `DescribePrice` also
includes the mandatory system disk. Subtracting or ratioing them mixes two different
scopes.

The same scope question decides the reserved-instance comparison, and this Skill answers
it by **widening the reserved instance, not by narrowing the savings plan**. An RI deducts
compute only: the system disk and public bandwidth keep being charged. Those
components are added back at their pay-as-you-go price **from the same quote**, so
`comparison.reserved_instance.unit_hourly_price` is what the customer actually pays per
hour for the whole order, and `comparison.scope` is `whole_order_components` — the same
scope `discount-compare` and `subscription-sp` use. The savings plan therefore covers the
same module list here as it does there; neither side wins on coverage.

The add-back has to be visible, because a whole-order figure alone hides what the coupon
itself cost. The comparison table carries it in its own columns — column 6 is the whole-order
hourly price, column 8 the instance-spec-only one, and the gap between them is what
`non_deducted_components` keeps at the pay-as-you-go price — so no sentence after the table
restates it. The numbers behind those columns are `coupon_unit_hourly_price` +
`non_deducted_unit_hourly_price` = `reserved_instance.unit_hourly_price`, and the same
decomposition holds for the term totals (`coupon_term_total_price` → `term_total_price`);
they are already written in `results[].notes`. The add-back is not an estimate and not
another disk tier's price: it is the component price the pay-as-you-go leg of this very run
returned.

`prices` and `discount` stay on the coupon's **own compute basis** — instanceType and image
together (`discount.baseline_hourly_price`), which equals the column-8 figure only when the
image is unpriced (with a priced image the RI row's column 8 is `—`). Never present those two fields as the whole-order cost, and never present the whole-order
cost as the coupon's price. Only `comparison` carries the comparison-table columns the template renders.

Without `--compare-sp` no savings-plan query runs, so there is no SP column and the SP
side is not discussed at all. With it, each RI row is paired only with the SP figures of
the same payment option, and the row labels carry that alignment themselves — every row
states its own payment option — so no sentence after the table restates it. When `--term P1M` the SP contract is one year while the RI covers
one month: `savings_plan.term_total_price` is the share of that contract attributed to the
month, `contract_total_commitment` is the whole contract, and no ranking is produced —
the period mismatch is reported instead, and a one-month period gets no purchase verdict.
No after-table share sentence is emitted (user ruling 2026-11-25): a month-only answer carries
the share via the term-total column's `（本合同成本归因到本次对比的份额）` marker; when both month
and year are asked, dedup keeps the commitment row and that cell carries both figures as
`… CNY（承诺总额）／… CNY（摊到本月）`.

When `unit_verified=false` the unit of the historical series could not be confirmed
against a realtime quote, so the values are presented in their original unit and are
never labelled "/hour". The two may still be compared as a ratio, which carries no unit.

### 2.4 A discounted price may be a campaign price

`DescribePrice` reports the promotions it applied, both per order and per price component.
The measured campaign quote and the three unit traps are in `references/api-params.md`
section 1. Three consequences for the answer.

**`DiscountOff` is in cents, every other money field is in the currency unit.** The script
converts and the converted values reconcile with `OriginalPrice − TradePrice`; quoting
`DiscountOff` raw inflates every campaign discount a hundredfold.

**The `Description` is the only place the purchase-limit text exists.** "limited to one unit"
is not a separate field, and the `Description` above is a translation — what the answer
carries is the returned string itself (section 1.1). Paraphrasing the rule as "a one-year
promotion" turns a one-off single-unit price into what reads like a standing discount for
the instance family. The constraint itself is not left without a carrier: whenever any leg hit
a campaign the template emits one after-table sentence stating that campaign prices expire when
the campaign ends and are bound by the purchase-limit conditions written in that description.
Copy it — it is the load-bearing sentence, and it never restates the limit text itself.

**Campaigns reach the subscription side and not the pay-as-you-go side.** The same
configuration quoted with `PriceUnit=Hour` returned `TradePrice == OriginalPrice ==
0.31066` and an empty `Rules.Rule[]`. A ratio built from the two therefore divides a
campaign price by a campaign-free one: here
`99 / (0.31066 × 8640)` = `0.368838`, under four percent of list. That figure is true on
the day it was measured and is not a property of the instance type. The script still records a
note whenever one side carries a campaign and the baseline carries none; the campaign column
carries the names and limit text verbatim, the template's one after-table sentence carries the
expiry and purchase-limit constraint, and no after-table asymmetry sentence is emitted
(user ruling 2026-11-25).

Eligibility and the campaign window are decided server-side — the same request returns no
such rule for a region the campaign does not cover. An absent `campaigns` block therefore
means the pricing engine applied nothing to this account in this region. Never substitute
a campaign list of your own for it, and never assume one applied because one is rumoured
to be running.

---

## 3. Wording for each abnormal reason

| `reason` | What to say |
|---|---|
| `invalid_parameter` | Give the normalized suggestion the script returned (e.g. `g8i.large` → `ecs.g8i.large`), and the candidate list when a region name was ambiguous. Ask, do not pick — and never fill the gap yourself: no invented spot ceiling, no image id chosen from a search, no instance type picked out of a family, no availability zone picked for a zone-scope RI (the capacity-reserving kind is quoted per zone), no rounded version of a value the script rejected. A missing parameter is reported as missing, with the parameter name. **When the user dismissed or declined the clarification that would have filled it, record that as a fact** — "you cancelled the zone selection, so this leg was not quoted", with the candidates you offered. "Not confirmed" on its own reads as though nobody ever asked, and contradicts a request the user already approved. State it; do not turn it into a closing question or an offer to re-query. |
| `unavailable` | Say "not sellable in this zone/instance-type combination". Never present it as a zero price. This reason is only emitted when the sellable status was actually queried and came back not sellable: a row whose status was never queried (`--skip-availability`, or a failed status query) is still priced and carries `availability=unknown` — say the status was not confirmed, never "not sellable" and never "available". When the status query succeeded but returned no sellable record for this instance type in the region, the status cell still says `未确认` and the cause stays in the JSON — no sellable record is not a confirmed not-sellable status, and no after-table sentence is emitted. |
| `no_quote` | Keep that leg's own RequestId in the answer (the template emits one sentence per leg); the request parameters stay in `missing_items[].message` in the JSON and are not copied into the customer answer. Never pass `OriginalPrice` off as a transaction price. |
| `no_history_data` | Say exactly which dimension combination returned empty, and remind that empty does not mean "no spot supply" — it may be a window, zone or instance-type artifact. |
| `invalid_time_range` | Ask the user to narrow the window. Never truncate silently (spot history is capped at 30 days), and never clamp an end time that lies in the future down to "now" — the window is rejected as given, and the final answer itself says so: the original window as given, the rejection (`invalid_time_range`) and the replacement window the user confirmed. A report file carrying that history alone does not count. |
| `timeout` / `api_error` | This leg's call failed; it is not an empty result. Say the call failed, include the `client_trace_id`, the CLI `exit_code` and the retry count from `observability.call_log`, and relay the message. `SDK.LocalError` means the CLI exited without an answer on either stream, so there is no RequestId to give — say that instead of inventing one. Never render a failed call as "no data" or "query failed, no data": that is `no_quote`'s wording and tells the customer the product has no price. Retrying is the script's job and has already happened; state the count, do not offer to run it again. |
| `permission_denied` | Follow the Permission Failure Handling process in `SKILL.md` section 5. Do not retry a leg this run already saw fail, and never guess a credential. A retry that happens to succeed does not undo the violation: the process is to stop and wait for the user, so a `Forbidden.RAM` leg is reported as a permission failure and the run pauses there. When the permission error is only something the user reports — this run has not seen one — the requested query is still made once, and zero retries then applies from that first failure. |
| `failed_validation` | State that the row failed an internal identity check and give **no conclusion** for it. This is the script refusing to publish a number it could not reconcile. |
| `not_comparable` | Present both sides raw. No difference, no saving ratio, no ranking. When the subject carries `ri_payment_options`, the RI row has no SP column because that payment mode was never queried (the user narrowed `--sp-pay-mode`): name the modes queried, say the excluded option was not queried rather than unavailable, and that `--sp-pay-mode` has to cover the same options as `--payment-options`. |

---

## 4. A quotation is not an entitlement to buy

`DescribePrice` does not check purchase whitelists or account eligibility. A price can
be returned for an offering the account cannot actually order — whitelist enforcement
happens at order time, not at quotation time. Never phrase a returned price as "you can
buy this"; say what was quoted, for which configuration, and that ordering is subject
to eligibility and inventory at order time.
