# STAROps plans and capabilities

## Scope

Use this page to determine whether to upgrade a plan, add employee quota, or inspect employee/subscription state. Capabilities and quotas follow [official documentation](https://help.aliyun.com/zh/starops/product-overview/subscription-plan-description). Public material does not prove account subscription.

STAROps offers Free, Professional, Advanced, and Flagship plans. Unsubscribed accounts default to Free, with Ops Agent providing conversations, missions, modeling, notifications, and credit usage management. Advanced and Flagship support multiple accounts, cross-cloud access, and data analysis, differing mainly in initial employee count, monthly credits, and price. Professional supports one account.

## Steps

1. Determine the required plan from the capability table.
2. Inspect error.error_code, error.kind, error.status_code, and safe messages to distinguish subscription, quota, permissions, and missing objects.
3. If employees disappear or capabilities become unavailable, list employees and check subscription state. This project has no subscription-query API; ask the user to confirm in the console when needed.
4. Suggest upgrading, adding quota, cleanup, or permission changes based on evidence. After explicit denial, resolve prerequisites before retrying the same request.

### Capabilities and plans

| Resource managed by this Skill | Minimum plan | Description |
| --- | --- | --- |
| New custom digital employee | Professional | Free cannot create one; accounts with employees predating plans follow existing-employee rules below |
| Employee custom Skill | Professional | Built-in Skill groups and account Skill center are outside scope |
| Employee MCP service | Professional | MCP services require a subscription |
| Environment agent Satellite | Advanced | Free and Professional do not support Satellites |
| Agent extensions and machine binding | Advanced | Depend on Satellite support |
| Employee conversations | Follows employee | Free supports system-employee conversations and missions; custom employees follow their access requirements |

### Existing employees

Accounts with custom employees created before plans launched follow these rules:

- Without a subscription, existing employees remain usable on a pay-as-you-go basis. Custom employees incur standby service fees; system employees and employees within valid subscriptions do not. Credits follow Free monthly allowance and excess usage rules.
- On subscription, total employee quota including add-ons must cover existing custom employees. Inventory them before buying or upgrading.
- Accounts without pre-existing custom employees follow Free rules; creating custom employees requires a subscription.

Existing employees do not prove subscription. Check eligibility for existing-employee rules and current subscription separately.

## Results

- SubscriptionFeatureNotSupported or DigitalEmployeeQuotaExceeded in error.error_code is explicit subscription/quota denial. HTTP 403 subscription denial may appear as error.kind=permission; inspect both error and status codes.
- DigitalEmployeeNotExist means only that the coordinate cannot currently be queried. Expiry can also make custom employees disappear. Check employee inventory and subscription before attributing the cause to name, scope, or plan.
- An empty list only says the query found no objects. Free accounts or unsupported capabilities may also return empty lists; this does not identify the plan.
- Existing accounts can read conversations, Skills, MCP, and Satellites. System-employee agent APIs may return ParameterInvalid; some gateway operations may return InvalidMethod. Use safe error messages; these codes alone do not prove subscription state.

## Limits and failure handling

- Subscription activation and cross-product billing have no script entry points here. Use the relevant console or separately authorized tools. This page explains prerequisites and handling.
- If a plan lacks the capability, state the required plan and link [Purchase and manage subscriptions](https://help.aliyun.com/zh/starops/product-overview/purchase-and-manage-subscriptions). Check existing-employee rules first.
- For insufficient employee quota, count existing and planned employees, then choose add-ons or cleanup. Existing accounts must cover current employees when subscribing.
- Treat errors such as Forbidden or AccessDenied as RAM issues only when codes do not indicate subscription/quota. State the evidence used.
- Credits affect conversations and missions, not resource management commands. Exhaustion does not interrupt service; excess usage is billed. See [Billing queries](https://help.aliyun.com/zh/starops/product-overview/bill-inquiry) and [Quota management](https://help.aliyun.com/zh/starops/product-overview/quota-management) for usage and limits.
- Subscription expiry may not return a specific plan code. If only a missing object is observed, leave the cause unconfirmed until checking account state.

### Official material

- [Plans](https://help.aliyun.com/zh/starops/product-overview/subscription-plan-description): editions, capabilities, employee counts, monthly credits.
- [Billing](https://help.aliyun.com/zh/starops/product-overview/billing-information): subscription, usage billing, existing-account rules, credit consumption order.
- [Purchase and manage subscriptions](https://help.aliyun.com/zh/starops/product-overview/purchase-and-manage-subscriptions): purchase, add-ons, plan changes.
- [Pay-as-you-go](https://help.aliyun.com/zh/starops/product-overview/pay-as-you-go-instructions): credits and employee standby service fees.
- [Billing queries](https://help.aliyun.com/zh/starops/product-overview/bill-inquiry): account and employee usage.
- [Quota management](https://help.aliyun.com/zh/starops/product-overview/quota-management): monthly limits and usage controls.
