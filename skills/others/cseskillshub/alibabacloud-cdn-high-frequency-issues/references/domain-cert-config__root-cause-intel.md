# domain-cert-config root-cause intel (per-area source of truth)

> Source annotations: `Source: official anchor <id>` means the frozen official anchor is authoritative; `Source: experience judgment (not an official promise)` means front-line experience, where numbers in customer answers must be hedged with words such as "may" / "expected" (in the customer's language); generic troubleshooting entries without an explicit source tag default to experience judgment (not an official promise).

- wildcard cert not matching subdomain => cert domain mismatch | upload/issue cert covering the domain and deploy | verify cert domain list
- cert expired/expiring/renew => cert renewal/redeploy | issue new cert + deploy on CDN + read-back | verify certificate info | Source: official anchor cdn-https-cert
- domain occupied/bound to other account => onboarding: domain occupied | verify ownership / request unbind via human/specialist channel | verify ownership | Source: official anchor cdn-domain-occupied
- CNAME pending/not resolved => onboarding: CNAME not effective | set CNAME to Alibaba kunlun and dig-verify | verify dig CNAME | Source: official anchor cdn-cname
- add-domain/onboarding error => onboarding: filing/ownership/format | check filing + ownership + domain format | verify add-domain precheck
- hotlink/referer/IP false positive => access-control misconfig | adjust referer/IP whitelist | verify access-control config
- time-based CDN routing => product limit: not supported | use scheduled DNS switch (self-written, propagation not guaranteed) | verify DNS switch
- wildcard cert / DCV / single-domain cert => cert domain-validation | fix wildcard DCV / reissue single-domain cert and deploy | verify cert validation
- eu.org/free second-level-domain blocklist => onboarding: domain-suffix/historical-violation blocklist | explain the suffix restriction and suggest an owned domain | verify
- unbind/domain handling => onboarding: unbind/occupied | clarify intent, guide DNS switch-back or deletion | verify
- wildcard cert not taking effect / scheduling domain => backend: scheduling domains do not support dynamic certificates | escalate backend switch; do not guess customer configuration | verify backend
- occupied account UID/certificate expiry can be self-checked | self-check with read-only domain-list API / read-only certificate API; do not ask the customer first | verify read-only
- domain occupied by another account: check ownership/occupation first and give an unbind/ownership-verification path | domain-occupation query API / read-only domain-list API | verify occupation | Source: official anchor cdn-domain-occupied
- migration TXT must propagate globally (TTL may be 10 minutes to hours, experience value; actual resolution prevails) before clicking confirm migration | wait for propagation and retry | verify dig TXT | Source: experience judgment (not an official promise)
- DCDN already added under the same account so CDN reports occupied: identify DCDN ownership | read-only DCDN domain-list API | verify
- wildcard cert assigned to a scheduling domain that does not support dynamic certificates | backend must switch the scheduling domain manually; escalate | verify backend
- adopt occupation-check conclusions + third-party platform (Wanxiaozhi) cached old binding | adopt the check + clarify the cache | verify
- DCDN occupation entry https://dcdn.console.aliyun.com/#/domain/list ; CDN domain list https://cdn.console.aliyun.com/domain/list to locate the owning account | give concrete URLs | verify | Source: official anchor dcdn-console (DCDN entry)
- occupation-release main path: check CNAME target (*.w.alikunlun.com) + ownership verification + deletion/migration in the original account | main steps | verify | Source: official anchor cdn-domain-occupied
- national-secret SM2 certificates require manual backend-engineer configuration: request the domain + national-secret files | hand off to backend + materials list | verify
- when a wildcard domain is already on CDN, subdomains can be created under the same account; cross-account requires migrating the wildcard domain or separate configuration | ownership determination | verify
- DCDN region blocking is charged; whitelist allows only listed regions; blacklist and whitelist are mutually exclusive (one at a time) | boundary | verify
- domain is actually on CDN not DCDN: guide to the CDN console + confirm activation | product identification | verify | Source: official anchor dcdn-console
- UA black/white list supports only a single match rule; cannot bind different rule-engine rules per UA; migrate to ESA WAF custom rules | alternative | verify
- new-domain configuration steps = add domain in console → basic info/origin → review → CNAME; origin IP/domain/overseas-only/resource-package sharing | steps | verify | Source: official anchor cdn-add-domain
- DCDN custom-upload certificate steps; DCDN file upload may have 300M/413 boundaries (experience value; the DCDN console's actual prompt prevails; do not apply the CDN official 300MB origin-upload limit) | steps + boundary | verify | Source: experience judgment (not an official promise)
- cross-account occupation release = ownership verification/unbind application/specialist handoff; never force-delete in this account | handoff path | verify | Source: official anchor cdn-domain-occupied
- static HTTPS requests have a free allowance; unused allowance incurs no charge and is not deductible | rule | verify
- HTTPS back-to-origin host/SNI configuration root cause; confirm certificate expiry/replacement | root cause | verify | Source: official anchor cdn-https-cert
- SSL certificate expiry causes HTTPS failure: check OSS/CDN certificate binding validity | root cause | verify | Source: official anchor cdn-https-cert
- certificate configuration: enter @/* and pick the domain from the dropdown; one certificate at a time; apply/deploy subdomain and root domain separately | steps | verify | Source: official anchor cdn-https-cert
- CNAME value differs from the CDN-assigned value (typo): change the DNS CNAME to the correct value | remediation | verify | Source: official anchor cdn-cname
- correct the TXT verification record (host record verification / record value verify_*) and re-verify | remediation | verify
- wildcard domain must be under the same account as exact domains; cross-account requires verification/migration | boundary | verify | Source: official anchor cdn-domain-occupied
- occupation verification via Wanxiaozhi/Cloud Enterprise Network/third-party cloud: contact the corresponding team or go through the matching product-category human/specialist channel | handoff | verify
