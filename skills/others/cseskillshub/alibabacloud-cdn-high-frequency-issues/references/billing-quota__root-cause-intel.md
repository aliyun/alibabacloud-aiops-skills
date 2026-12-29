# billing-quota root-cause intel (per-area source of truth)

> Source annotations: `Source: official anchor <id>` means the frozen official anchor is authoritative; `Source: experience judgment (not an official promise)` means front-line experience, where numbers in customer answers must be hedged with words such as "may" / "expected" (in the customer's language); generic troubleshooting entries without an explicit source tag default to experience judgment (not an official promise).

- resource-package refund types = unactivated-subscription refund / full refund when unused / non-full refund; for used packages choose non-full refund (refund = amount paid minus consumed amount); unused within 30 days or before activation may be fully refunded; irreversible, guidance only | rule | verify | Source: official anchor cdn-refund
- resource package not deducting => billing: package type/region/billing-item mismatch, or there may be a 3-4h deduction delay (experience value) | check applicable billing item/region/effective time | verify package instances + bill | Source: experience judgment (not an official promise)
- still charged after purchase => billing: item not covered by plan (e.g. HTTPS request fees) or there may be a 3-4h deduction delay (experience value) | check deduction scope + effective time + bill detail | verify bill detail | Source: experience judgment (not an official promise)
- quota/limit/raise => quota: default quota | submit raise in Quota Center | verify Quota Center
- unsubscribe/refund => business: unsubscribe rules | guide unsubscribe entry (guide-only, never execute) | verify unsubscribe page
- bandwidth upgrade price => business: billing consult | guide price page / billing-mode doc | verify price page
- traffic cap / unblock-restore / bandwidth-peak => billing: traffic-cap mechanism | confirm auto-restore after unblock and cap persists; cap does not change billing mode; pay-by-traffic has no bandwidth-peak fee | verify official doc
- pay-by-traffic single domain whose monthly bandwidth peak exceeds 10Gbps is burst bandwidth and must be reported at least 3 business days in advance => compliance: burst bandwidth reporting | guide reporting + capacity planning | verify | Source: official documentation "CDN basic-service billing methods and rules"
- multiple resource packages roll over automatically; no manual switch needed | tell the customer that quota rolls over when exhausted and they should not switch manually | verify deduction detail
- costs concentrated in specific regions/billing items; once a downlink-traffic package is used up, buy one for the matching region | self-check by aggregating the bill by region/billing item and give a conclusion | verify bill
- sale verification failed / cannot purchase => check account arrears first | self-check with the read-only account-balance query API | verify billing | Source: official anchor cdn-billing-arrears
- multiple resource packages roll over automatically; no manual switch needed | tell the customer not to switch manually | verify deduction
- costs concentrated in specific regions; once a downlink-traffic package is used up, buy one for the matching region | aggregate the bill by region and give a conclusion | verify bill
- costs from multiple regions consolidated into one bill / resource-group tags unlinked leave costs unallocated | explain the cause | verify bill
- resource package takes effect later than exhaustion + there may be a 3-4h billing delay (experience value), so post-purchase usage is still charged | explain the delay | verify effective time | Source: experience judgment (not an official promise)
- quota-application approval result loop | verify whether approved/effective/expedited | close the loop | verify approval
- extra charges = OSS regional public-network traffic / traffic package exhausted and switched to pay-as-you-go while the CDN package was deducted; set OSS private + CDN private-bucket back-to-origin | remediation | verify
- OSS public-network charge check path = Billing Center bill; public-read / bypassing CDN is the root cause | check path | verify
- give a definite conclusion from the order (downlink traffic mainland China / 500GB / one year / valid / only deducts in the matching region) | order verification | verify
- explain plan expiration from domain / monthly usage / deduction record / usage link | plan verification | verify
- legacy CDN WAF is discontinued but not auto-disabled; requests still incur charges. Guide disabling it in the DCDN console to stop loss; if the account has no CDN domains, no further charge is generated | verify account domains + legacy WAF state | verify
- split-bill detail vs billing detail (pre-/post-deduction usage); choose detail as the statistics period; split bills may support the last 18 months (experience value; the console's actual selectable period prevails) | rule explanation | verify | Source: experience judgment (not an official promise)
- data cannot be recovered after overdue release; never infer recoverability from 403 | backend-verified conclusion | verify
- CDN + OSS cost optimization = access through a CDN domain + set OSS private | configuration suggestion | verify
- give a conclusion on the account's main cost domains/billing items, verified against the bill; do not introduce unrelated DNS judgments | conclusion | verify
- distinguish OSS storage package / OSS downlink-traffic package / CDN downlink-traffic package; storage packages do not offset CDN traffic | distinction | verify
- resource packages cannot migrate across accounts; must repurchase in a new account; domains/resource packages cannot be deleted or migrated while arrears are unsettled | boundary | verify
- static HTTPS requests are not offset by downlink or general traffic packages; buy a separate static-HTTPS-request package | rule | verify
- downlink-traffic (mainland China) package offsets only mainland-China downlink; overseas public outflow / static HTTPS is out of scope | rule | verify
- after a resource package is used up the domain remains reachable and is billed pay-as-you-go; non-refundable | rule | verify
- resource package effective later than the bill + hourly billing delay means this period does not show the deduction; later periods deduct automatically | rule | verify
- sub-account needs supplemental AliyunDCDNFullAccess | permission | verify
- usage-statistics export / DCDN usage may only support 30 days (experience value; the page's actual selectable range prevails) / discounts escalate to business | rule | verify | Source: experience judgment (not an official promise)
