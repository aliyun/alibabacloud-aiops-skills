# Success Verification Method

How to tell that a run actually succeeded. Every criterion below is a **structural**
assertion on the response JSON, not a price value: prices change with promotions,
contract discounts, inventory and time, so a hardcoded number would make this document
wrong the day after it was written.

## Contents

- [0. Verify without calling any API](#0-verify-without-calling-any-api)
- [1. Criteria common to every subcommand](#1-criteria-common-to-every-subcommand)
- [2. Per-subcommand criteria](#2-per-subcommand-criteria)
- [3. Verifying the observability contract](#3-verifying-the-observability-contract)
- [4. Verifying that no credential leaked](#4-verifying-that-no-credential-leaked)
- [5. Reading the result back](#5-reading-the-result-back)
- [6. Verifying that the numbers are right, not just well-formed](#6-verifying-that-the-numbers-are-right-not-just-well-formed)
- [7. Verifying the evaluation case set](#7-verifying-the-evaluation-case-set)

---

## 0. Verify without calling any API

Always run this first after any change to `scripts/`. It is offline, free and covers the
formulas, rounding, time zones, the scenario-eight identities, the response schemas, the
User-Agent contract and credential redaction.

```bash
cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py selftest
```

**Success** = `status` is `success` and `checks_failed` is `0`. Any entry in `failures`
names the assertion that broke; do not ship with a non-empty `failures` list.

## 1. Criteria common to every subcommand

Read the JSON written by `--out` and check all of the following.

| # | Check | Success condition |
|---|---|---|
| 1 | `status` | `success`, or `partial_success` when some legs legitimately have no quote. `failed` means nothing was returned — read `missing_items[0].reason`. |
| 2 | `results` vs `missing_items` | At least one of them is non-empty. Both must be reported. |
| 3 | `schema_version` | Matches the `const` in the response schema at the references root. |
| 4 | `warnings` | Read every entry. A warning is not a failure, but an unrelayed warning is. |
| 5 | `data_sources` / `request_ids` | Non-empty for any cloud-calling subcommand. Each entry carries an `api`, a `version`, a `queried_at` and a `request_id` — this is the audit trail. |
| 6 | `observability.api_errors` | `0` on a clean run. Non-zero with a `success` status means a leg failed and was retried or skipped: find it in `observability.call_log`. |
| 7 | Money fields | Strings matching `^-?(0|[1-9][0-9]*)(\.[0-9]+)?$`, i.e. decimal strings, never floats and never `NaN`. |
| 8 | Currency | `currency` is present and consistent; mixed currencies are presented per currency, never compared. |

A response that satisfies 1–8 but carries `results[].notes` is still a success — the
notes explain a basis adjustment (for example that the RI baseline excluded the system
disk) and must be relayed.

## 2. Per-subcommand criteria

### `price`

```bash
cd ${SKILL_ROOT} && python3 scripts/ecs_price_cli.py price \
  --region cn-hangzhou --instance-type ecs.g8i.large \
  --charge-types pay_as_you_go,monthly,yearly \
  --hours-convention 360day --out /tmp/v-price.json
```

Success when, for each requested charge type, one `results[]` entry exists with:

- `billing.charge_type` equal to the requested value and `billing.provider_period`
  showing what the API was actually asked for (`Hour:1`, `Month:1`, `Year:1`);
- `prices.trade_price` a non-null decimal string;
- `prices.unit_hourly_price` non-null — this is the normalization baseline;
- `prices.provider_price_unit` set, and `prices.unit_verified` **true**;
- `price_components` containing `instanceType` **and** `systemDisk`. A system disk is
  always priced; if it is absent, the two sides of a comparison are not comparable.
  It also lists the components whose contribution to the total is zero — `image` (image
  licensing is not priced by `DescribePrice`) and `bandwidth` at 0 Mbps — because they
  were returned in the same `DetailInfos` and their attributes carry the priced basis;
- `availability` equal to `available`, or another value that is reported as such rather
  than silently treated as purchasable;
- `assumptions.system_disk_default` echoing the disk that was used when the caller did
  not specify one.

Cross-region or cross-instance-type runs: the number of `results` plus `missing_items`
equals the number of requested combinations. Nothing may be dropped silently.

### `ri`

Success when each requested `(term, scope, payment option)` combination is either in
`results` or in `missing_items` with an explanatory `reason`:

- `billing.term_hours` and `billing.payment_option` populated;
- `prices.upfront_price` and `prices.recurring_hourly_price` consistent with the payment
  option: all-upfront has a zero recurring price, no-upfront has a zero upfront price;
- `discount.baseline_hourly_price` is the **compute-component** pay-as-you-go hourly price
  (`instanceType` + `image`), while `comparison.pay_as_you_go.unit_hourly_price` is the
  **whole order** and carries `compute_unit_hourly_price` beside it. The two are different
  bases on purpose: `prices`/`discount` stay on the coupon's own basis and only `comparison`
  is widened. `warnings` says the components the coupon cannot deduct are added back at
  their pay-as-you-go price, naming them;
- the add-back is visible and adds up: `reserved_instance.coupon_unit_hourly_price` +
  `non_deducted_unit_hourly_price` = `reserved_instance.unit_hourly_price`, and the same
  decomposition holds for `coupon_term_total_price` → `term_total_price`. A whole-order
  figure with no coupon figure beside it hides what the coupon itself cost;
- `reason=no_quote` for `No Upfront` is an expected outcome on an account without the
  no-upfront RI entitlement — it is not a bug and must be reported as "no quote, possibly
  not entitled", never as a zero price.
- a `missing_items[].subject` names the cell it is missing: `ri_scope`, `payment_option`
  and `term` beside the region and instance type. Without them the three payment options
  of one kind produce identical `no_quote` rows, so "which option has no quote" cannot be
  answered and the combination count above cannot be checked. Measured 2026-11-06 for
  cn-hangzhou `ecs.g8i.large` `--term P1M`: only `All Upfront` quotes, and the other four
  cells are four distinguishable gaps. `results[].subject` stays the closed five-field set
  and does not carry them.
- `--scope Zone` without a zone is refused as `reason=invalid_parameter` with
  `observability.api_calls=0` and an empty `results`. The server does price a `Scope=Zone`
  request that carries no `ZoneId`, so accepting one would publish the region amount under a
  zone label and imply capacity was reserved. Never choose a zone on the user's behalf.
- the RI leg's wire parameters agree with `results[].subject`: `Scope=Zone` always carries
  that `ZoneId`, `Scope=Region` never carries one — a `--zone` passed with `--scope Region`
  is dropped and says so in `warnings` instead of being sent.
- `warnings` states which kind was quoted: the capacity-reserving kind for `Zone`, the kind
  that reserves no capacity for `Region`. The two can quote the identical amount (measured
  equal for cn-hangzhou `ecs.g8i.large` P1Y All Upfront on 2026-11-04), so an equal price
  never makes them interchangeable — only the zone-scope one holds capacity in a zone.
- without `--scope`, every payment option is quoted for **both** kinds: `results` covers
  `payment_options × scopes`, each row labelled `billing.ri_scope`, and `warnings` says the
  two are different products. A single row where the user asked for "an RI price" means one
  kind was silently picked — that is a failure of the answer.

Without `--compare-sp` no `QuerySavingsPlansDiscount` call is made, `comparison` has only
`pay_as_you_go` and `reserved_instance`, and `data_sources` must not list the SP Action.
The rows are then **not** duplicated per plan type either: `billing.sp_type` is `null` and
`results` still covers `payment_options × scopes`, because a plan type that was never
queried is not a variant of this answer.
When `--compare-sp` is given, `comparison.savings_plan` is present
with `basis=modeled_from_catalog_discount_floored_at_pay_as_you_go`, a `cycle` derived
from `--term` (`P3Y` → `3:Year`, `P5Y` → `5:Year`, otherwise `1:Year`, overridable with `--sp-cycle`), a
`module_breakdown` carrying `catalog_rate` and `contract_rate` per module, and
`lower_whole_order_hourly_cost_option`. Success additionally requires:

- the discount query is run once per plan type per payment mode, and each row's SP column is
  **its own** type and mode: `comparison.savings_plan.pay_mode` equals that row's
  `billing.payment_option` and `comparison.savings_plan.sp_type` equals its `billing.sp_type`,
  and the `module_breakdown[].rate` matches that cell's own `catalog_rate` (`ecs.g8i` instance
  type, measured 2026-11-10: `ecs` `zero` 0.470 / `half` 0.439 / `total` 0.430, `universal`
  0.767 / 0.717 / 0.703). A row pairing an all-upfront RI with a half-upfront SP rate, or a
  compute-type RI comparison with a universal rate, is a wrong comparison, not a formatting slip;
- without `--sp-type` both types are queried, so `results` covers
  `payment_options × scopes × sp_types` (12 rows for the default three options and two kinds),
  each labelled `billing.sp_type`, and `warnings` says the two are different products whose
  rates are configured separately. The verdict can flip between them — measured 2026-11-10 for
  cn-hangzhou `ecs.g8i.large` P1Y, `ecs` puts the savings plan lower in all three modes while
  `universal` puts the RI lower in all three — so one row where the user asked for "RI versus
  SP" means one product was silently picked;
- `observability.api_calls` grows with the cells actually needed: narrowing
  `--payment-options total` queries one mode per type, narrowing `--sp-type universal` queries
  one type, and `request.sp_pay_modes` / `request.sp_types` echo exactly what was queried
  rather than the defaults;
- an explicit `--sp-pay-mode` that excludes one of the quoted RI options produces a
  `not_comparable` entry whose subject carries `ri_payment_options` — the column is absent
  because it was never queried, and the answer must not present it as "no SP for this
  instance";
- a plan type whose discount query returned 0 items produces a `no_quote` entry whose subject
  carries `sp_type` and whose message names that `SpnType`. Its rows keep the RI quote and carry
  no SP column and no verdict; the other type's rows are unchanged. Narrowing `--sp-type`
  yourself produces no such gap, because every row is then labelled and none is missing a column;

- `comparison.scope` is `whole_order_components` and the SP `module_breakdown` lists the
  same module set as `discount-compare` does for that family — the RI side was widened to
  the whole order, so neither side wins on coverage and a shorter module list here is a
  lost module, not a same-scope rule;
- every `capped_by_pay_as_you_go=true` row agrees with the aggregated warning that the
  deduction there takes the pay-as-you-go price;
- a component with no usable rate does not fail the SP leg: it is carried at its own
  pay-as-you-go price and named in a warning, and `rate` is `null` with
  `component_sp_price` equal to `component_price`;
- an SP leg that fails is a `missing_items` entry (`no_quote` when the discount query returned
  0 items, `not_comparable` when the pay-as-you-go baseline is not a positive price) and the RI
  quotes are still in `results`;
- `contract_total_commitment` is the SP hourly price × the cycle's own years × the annual hour
  count, while `term_total_price` stays on the RI term: a `5:Year` SP column beside a `P3Y` RI row
  carries two different period totals. A five-year commitment priced on one year of hours is a
  fivefold understatement, not a rounding difference, and the hourly price alone cannot reveal it;
- `--term P1M` produces no `lower_whole_order_hourly_cost_option` and carries the note that the
  one-month RI and the SP contract named by `cycle` do not cover the same period.

`ri --term P1M` returns no `recommendation_allowed` and no `commitment_equivalent`, so
the semantic lock on those two fields never fires on it. The no-verdict rule for a
one-month period still applies: report the numbers and state that no purchase verdict is
given for a one-month term.

RI pricing is routed by the account, not by the region, so an International-site account uses the
same command. A `no_quote` there is combination-level coverage, not a site restriction.

### `sp-discount`

Success when `results[].discount.module_breakdown` is non-empty and lists **several**
modules with **different** rates. A single rate for the whole family means the module
dimension was lost — that is a failure of the answer, not of the call.

Without `--sp-pay-mode` and `--sp-type` all three modes and both plan types are queried, so
`results` covers `modules × payment modes × plan types` (measured 2026-11-10: 19 detail rows
per cell for `ecs.g8i` in cn-hangzhou, 114 in total), each row labelled
`billing.payment_option` and `billing.sp_type` and carrying that cell's own rates, with a
warning that no mode and no type is a representative of the others. Fewer rows means a cell
was dropped; identical rates across modes or across types means one response was reused.
The two types cover the **same** module set, so a shorter list under `universal` is a lost
module, not a narrower product.

Also check `discount.source_field`, which states whether `ContractDiscountRate` or
`DiscountRate` was used, and `discount.applied_price_multiplier`, which must be described
as calculated from each component's own rate rather than read from one API rate.

### `discount-compare`

Success when every compared leg carries `discount.official_price_multiplier`,
`discount.applied_price_multiplier` and `discount.savings_rate`, and the family
`distribution` block is present with `available_count` and `intersection_count`. When
`intersection_count` is `0` the comparison has no common basis and `comparable` must be
`false`.

Each queried instance type produces one row per SP plan type per payment mode, each labelled
`billing.payment_option` and `billing.sp_type` with `comparison.sp.pay_mode` and
`comparison.sp.sp_type` beside them. The pay-as-you-go, monthly and yearly columns are
identical across those rows — only the SP side depends on the type and the mode — and the SP
multipliers differ (measured `ecs.g8i.large` with `--sp-type ecs`: 0.490611 / 0.458228 /
0.448951 for `zero` / `half` / `total`; the universal rows are higher because their rates are
shallower). One row per instance type means a mode or a type was dropped.

### `subscription-sp`

The strictest scenario. Success when, for each requested duration:

- `subscription_sp_comparison` is non-null and passed its identity checks — a row that
  failed lands in `missing_items` with `reason=failed_validation` and must not be
  reported as a number;
- `price_nature` is present. `modeled_from_discount` means the savings-plan side was
  calculated from a discount rate, not returned as a price;
- `recommendation_allowed` and `commitment_equivalent` are present. For a `P1M`
  period `commitment_equivalent` is necessarily `false`, so the answer
  reports numbers only and shows the one-year SP total commitment;
- `savings_plan.unit_upfront_cash_obligation` is `null` unless the payment mode is
  all-upfront;
- the component sets of the two sides are equal. Unequal sets make the row
  `not_comparable`, and that is a correct outcome, not an error;
- each duration produces one row per SP plan type per payment mode (`billing.payment_option`,
  `billing.sp_type`, `savings_plan.pay_mode`, `savings_plan.sp_type`), with the same
  subscription column and a different SP total. The verdict is per row and flips on three
  axes — mode, type **and** hour count — so every period total must carry the convention it
  was computed under. Measured for `ecs.g8i.large` over one year against a subscription of
  2367.05 CNY, at `--hours-convention 360day` (8640 h, the convention this Skill passes):
  `ecs` puts the subscription lower at `zero` and `half` (by 207.01 and 37.11 CNY) and the SP
  lower at `total` (by 11.57 CNY), while `universal` puts the subscription lower in all three
  modes. The same query at `doc` (8760 h) puts the subscription lower in **all six** rows —
  the `ecs` `total` SP total becomes 2388.20 CNY — so neither convention's totals may be
  quoted beside the other's hours. Reporting one mode or one type as "the" answer, or
  averaging them, is a failure.

### `spot`

Success when `prices.spot_price` is non-null, `billing.spot_strategy` and
`billing.spot_duration` echo the request, and — when the spot price equals the
pay-as-you-go price — `availability` explains whether that is a real quote or a
no-supply fallback. A fallback must never be presented as "spot costs the same as
pay-as-you-go".

`spot_price_limit` is a display field only: `DescribePrice` has no such parameter, so it
never affects the returned price.

A cap failing the greater-than-zero or the 3-decimal check is refused as
`reason=invalid_parameter` with no pricing call made — the region and zone resolution still
runs, so `api_calls` is not zero (measured: 2). Attribute that limit to this Skill: neither
check was measured against `DescribePrice`, and the order-side limit was never measured.

### `spot-history`

Success when:

- `spot_history` carries the requested window in UTC and the display time zone label;
- `unit_verified` is stated. When `false`, values are presented in their original unit
  and are **not** labelled "/hour";
- the record count respects `--max-records` / `--summarize-records`, and pagination
  actually terminated (`observability.call_log` shows the paged calls);
- an empty series yields `reason=no_history_data` naming the exact dimension
  combination, with the reminder that empty does not mean "no spot supply".

The window is capped at 30 days. A longer request must produce
`reason=invalid_time_range` asking the user to narrow it — never a silently truncated
series.

## 3. Verifying the observability contract

```bash
cd ${SKILL_ROOT} && python3 - <<'PY'
import json, re, subprocess, os
out = "/tmp/v-obs.json"
env = dict(os.environ, SKILL_SESSION_ID="a" * 32)
subprocess.run(["python3", "scripts/ecs_price_cli.py", "price",
                "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                "--charge-types", "pay_as_you_go", "--hours-convention", "360day",
                "--out", out], env=env, check=False)
o = json.load(open(out))["observability"]
manifest = json.load(open("references/manifest.json"))["version"]
checks = {
    "skill_name": o["skill_name"] == "alibabacloud-ecs-pricing-compare",
    "skill_version matches manifest": o["skill_version"] == manifest,
    "session id honoured": o["session_id"] == "a" * 32,
    "session id shape": re.fullmatch(r"[0-9a-f]{32}", o["session_id"]) is not None,
    "api calls recorded": o["api_calls"] == len(o["call_log"]) > 0,
}
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
PY
```

All lines must print `PASS`. Then confirm the flag really reaches the wire: the User-Agent
of an outgoing request must end with
`AlibabaCloud-Agent-Skills/alibabacloud-ecs-pricing-compare/{session-id} skill-version/{skill-version}`,
appended after the CLI's own base agent string. `selftest` asserts the flag is present in
the constructed `argv` exactly once and with the correct value.

Also verify the hard gate: temporarily point the script at a directory whose version
manifest is missing, empty, or has a non-string `version`, and confirm it exits with
`status=failed` and a message naming the manifest, instead of calling the API with a
guessed version.

## 4. Verifying that no credential leaked

After any run, especially a run that produced errors:

```bash
grep -E 'LTAI[0-9A-Za-z]{12,}|AccessKeyId=|AccessKeySecret|SecurityToken=|Signature=' /tmp/v-*.json
```

**Success = no match, and `grep` exits non-zero.** The CLI prints the full request URL —
including `AccessKeyId` and `Signature` — on a transport-level failure, so this is a real
leak path, not a theoretical one. The script redacts it before the text can reach
`missing_items[].message`, and `selftest` asserts that redaction on the exact captured
error shape. If this grep ever matches, treat it as a security defect: do not deliver the
file, and fix the redaction first.

The same check applies to anything pasted into an answer, a ticket or a document.

## 5. Reading the result back

Always read the file written by `--out` instead of printing it to stdout. A compact way
to pull just the assertion-relevant fields:

```bash
python3 - <<'PY'
import json
d = json.load(open("/tmp/v-price.json"))
print("status:", d["status"], "| results:", len(d["results"]),
      "| missing:", len(d["missing_items"]), "| warnings:", len(d["warnings"]))
for r in d["results"]:
    p = r["prices"]
    print(r["subject"]["region_id"], r["subject"]["instance_type"],
          r["billing"]["charge_type"], "trade=", p["trade_price"],
          "unit_verified=", p["unit_verified"], "components=", r["price_components"])
for m in d["missing_items"]:
    print("MISSING", m["reason"], m["message"][:120])
PY
```

For reference only, not as an assertion: on 2026-10-22 with CLI 3.4.11 in `cn-hangzhou`
for `ecs.g8i.large` pay-as-you-go with a resolved system disk, the run returned
`status=success`, `trade_price=0.607250` CNY per hour, `unit_verified=true` and
`price_components=[bandwidth, image, instanceType, systemDisk]`. Those values move; the structure above does
not.

---

## 6. Verifying that the numbers are right, not just well-formed

Every criterion above is structural, so a wrong-but-well-formed price passes all of them.
Three checks catch that, and all three run locally.

1. **Identities** — the runtime already enforces these (`failed_validation` when they
   break), but re-read them in the output: Σ of the priced components equals
   `prices.trade_price`; the monthly price per hour equals
   `trade_price ÷ (monthly_period × 720)` under `--hours-convention 360day`; the yearly one
   equals `trade_price ÷ (yearly_period × 8640)`; `discount.applied_price_multiplier`
   equals the quoted price divided by its own baseline; `savings_rate` equals
   `1 − multiplier`.
2. **An independent pricing channel** — the same configuration priced through BssOpenApi
   instead of `ecs DescribePrice`. The recorded comparison, including the one place where
   the two channels legitimately differ (the annual subscription discount), is in
   section 7 of the parameter reference. This is a development-time check only: those
   actions are deliberately **not** declared in the RAM policy list at the references root, so the skill
   never calls them at runtime.
3. **Basis traceability** — every presented number must be readable back to the parameters
   that produced it: `source.params` for what was sent,
   `assumptions.system_disk_priced` for the disk category/size/performance level the server
   actually priced, `assumptions.image_priced` for the operating system it priced, and
   `price_components` for what is included in the total — zero-contribution components
   included, because their attributes are what the basis is read from. `unit_verified`
   for spot history. A price whose basis cannot be read back is not verified, however
   plausible it looks.

---

## 7. Verifying the evaluation case set

The case files under `evals/scenarios/userDefined` and `evals/scenarios/autoGenerated` are
what the platform harness scores. Their shape and coverage are verifiable locally and
offline:

```bash
cd ${SKILL_ROOT} && python3 scripts/check_eval_coverage.py
```

Expect `"status": "success"` and `"checks_failed": 0`. The report also prints the coverage
evidence: the case counts, the assertion coverage, the declared Actions, the subcommand
groups, the error types and the cases that carry an injected failure.

It fails when a case carries a schema error the platform would reject — a dangling `after`
or `mock_id` reference, a `${params.x}` that the case does not declare, a `command_pattern`
or a `--key` parameter that names something this Skill never sends, a mock missing a
required field or a recovery assertion, a `mock_action` carrying no `id`, a `cli`
verification check that is not read-only —
or when the set develops a hole: a declared Action no case exercises, a subcommand with no
representative case, a missing error type or input-completeness category, a red line no
case forbids, a capability clause of the `SKILL.md` description with no trigger case, or an
assertion coverage below 80%. Run it after editing a case file, the RAM policy list at the
references root, the subcommand list or the `SKILL.md` description, and after adding a
parameter to the scripts, which is what the flag table in the gate is derived from.

What the gate does **not** prove: that the answers are good. Scoring needs a model in the
loop and belongs to the harness, which runs each case several times and averages them to
reach the composite rate that must be at least 95%. Locally there is no way to produce
that number, so never report one from this repository.
