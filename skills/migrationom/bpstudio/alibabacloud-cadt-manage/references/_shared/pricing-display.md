# Pricing Display (Three-Column Rule)

BPStudio returns a per-resource price array. The field names are
**PascalCase in the real CLI response** (not snake_case). Any pricing
table shown to the user must render the three price columns defined
below.

## Response shape (from `get-application` after Valuate succeeds)

The array lives at `.Data.PriceList[]` (NOT `.Data.Prices`). Each entry
has these fields (observed in real runs):

| Field | Type | Meaning |
|---|---|---|
| `ResourceCode` | string | e.g. `ecs`, `vpc`, `vswitch`, `slb` |
| `InstanceName` | string | Node name in the template |
| `Specification` | string | Spec / CIDR / etc. |
| `Region` | string | Resolved region |
| `ChargeType` | enum | `PayAsYouGo` / `PrePaid` / `Subscription` / `Free` |
| `Count` | int | Quantity |
| `Period` | int | Billing period (months for PrePaid; usually 1) |
| `OnePrice` | number | Unit price for ONE instance (`-1` ⇒ not priced / free) |
| `Price` | number | Total discounted price (all instances; `-1` ⇒ free) |
| `OriginalPrice` | number | Total original price (may be **absent** for free resources; treat missing as equal to `Price`) |
| `PriceUnit` | string | e.g. CNY/hour, CNY/month (may be empty for Free) |
| `Lifecycle` | string | `Create` / `Modify` / `Release` (filter on `Create` for new-deploy quotes) |

## Column mapping for display

| Field | Display column |
|---|---|
| `OnePrice`       | Unit price |
| `OriginalPrice`  | Original price |
| `Price`          | Discounted price |

## Hard rules

- **`OnePrice` ≠ `Price`.** Do not collapse them. Showing only `Price`
  hides whether the bill is per-instance or per-count.
- If `Price == -1` OR `OnePrice == -1` OR `ChargeType == "Free"` → the
  service marks the resource as **Free**. Display it as free and leave the
  unit column as `—`.
- `OriginalPrice` may be absent on free / placeholder entries. If missing,
  display the same value as `Price` (no discount to show).
- Sum only entries whose `Price > 0` when computing table totals.
- Map `ChargeType` to a display label:

  | Raw | Display |
  |---|---|
  | `PayAsYouGo`              | Pay-As-You-Go |
  | `PrePaid` / `Subscription` | Subscription |
  | `Free`                    | Free |

## Minimum display template

```markdown
| Resource | Spec | Region | Charge | Qty | Unit Price (OnePrice) | Original Price (OriginalPrice) | Discounted Price (Price) | Unit |
|---|---|---|---|---|---:|---:|---:|---|
| ecs-1 | ecs.g7.large | cn-hangzhou | Pay-As-You-Go | 1 | 0.52 | 0.52 | 0.47 | CNY/hour |
| vpc   | 192.168.0.0/16 | cn-beijing | Free | 1 | — | — | — | — |
| **Total** |       |             |         |   |      | 0.52 | 0.47 |     |
```

## Source of the fields

Populated by:
- `get-application` output (`.Data.PriceList[]` after Valuate completes).
- `valuate-template` (template-level quote; same PascalCase field names).
- `get-result-4-query-instance-price-4-modify` (spec-change quote).
