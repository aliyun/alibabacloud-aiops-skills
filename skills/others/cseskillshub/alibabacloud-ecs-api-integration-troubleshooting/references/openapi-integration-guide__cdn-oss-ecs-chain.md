# The CDN / DNS / certificate / origin chain

Tickets in this cluster describe one request passing through four separately
managed objects - DNS, the acceleration service, the certificate, and the origin
server - and the customer attributes the failure to whichever one they touched
last. Each link has its own evidence, and the links fail independently.

## 1. Origin address: what "back to origin" actually needs

| Origin type | What is configured | The usual miss |
|---|---|---|
| ECS instance | The instance's **public** address plus the business port | A private address cannot be reached from the acceleration network, and an internal-only service is not an origin |
| OSS bucket | The bucket's domain name; a private bucket additionally needs the origin-authorisation setting between the two services | The bucket endpoint host typed into a client field instead ([oss-mount-endpoint.md](oss-mount-endpoint.md)) |
| Any site | A resolvable host that answers on the port the acceleration service is told to use | The origin listens on 443 while the origin port is set to 80, or the reverse |

Two gates sit in front of the origin port, and both have to be open:

1. The **security group** of the instance. This skill prints the exact security
   group ids and the port to check; reading and changing rules is a console action
   in the customer's account ([api-contract-gaps.md](api-contract-gaps.md)).
2. The **firewall inside the guest** - the distribution firewall, and on a hosted
   panel the panel's own firewall page. This is the one most often missed, because
   the customer has already opened the cloud-side rule and believes that is the end
   of it. The guest-side reading comes from one checklist command in
   [guest-evidence-commands.md](guest-evidence-commands.md).

A change on the origin that has to be waited for: the acceleration service caches
content, so "I fixed the site but the CDN still shows the old page" is normally a
cache object, not a broken chain. Purging the cache is a console action the customer
performs.

## 2. DNS: `@` and `www` are two records

The bare domain and the `www` host are two separate onboarding records, each with
its own CNAME assignment. Adding one does not add the other, and the classic report
"the domain works but www does not" (or the reverse) is this, not a propagation
delay. State it as a checklist: for every hostname the customer expects to be
accelerated, there is one onboarding record and one DNS CNAME, and both must exist.

Two related confusions to name out loud:

- A CNAME cannot coexist with other records at the same name; an `A` record left at
  `@` is why the acceleration CNAME appears to "not take".
- The service tells the customer which CNAME value to set, and the value differs per
  accelerated domain. Copying a value from another domain's setup produces a
  resolution that works and serves the wrong site.

## 3. Certificates

- The acceleration service does not issue a certificate for the accelerated domain
  on its own. The certificate is first issued or uploaded in the Digital Certificate
  Management service, and only then selected in the HTTPS configuration of the
  accelerated domain. A customer looking for an "issue for free here" button in the
  acceleration console is looking in the wrong product, which is exactly how these
  tickets are phrased.
- Selecting a certificate that lives in another account, or one whose domain does
  not match the accelerated name, fails at enable time, not at request time. Read
  the domain names on the certificate before blaming the platform.
- **A layer-4 load balancer listener does not carry the certificate.** On a TCP
  listener on port 443, TLS terminates on the backend instance, so the certificate
  belongs to the web server on the backend at port 443. This is a recurring
  misreading: the customer configures the certificate on the origin and expects the
  listener to present it, or the reverse.
- HTTPS back to origin requires the origin to actually complete a TLS handshake on
  the port it is addressed on. A handshake failure has its own row in the triage
  table and is a chain-of-trust or SNI problem, not a cache problem
  ([trigger-triage.md](trigger-triage.md)).

## 4. Which link failed: the shortest decision path

1. **Does the hostname resolve to the acceleration CNAME at all?** If not, the
   problem is section 2 and the origin is irrelevant.
2. **Does the origin answer from outside the chain?** Ask the customer to open the
   origin address and port directly. If the origin fails on its own, nothing down
   the chain can work, and section 1 decides where.
3. **Does the failure carry an `RequestId`?** If it does, it is a cloud API call,
   not an HTTP request through the chain ([openapi-cli-errors.md](openapi-cli-errors.md)).
4. **Is the block page from the counterparty?** A WAF-style block page returned by
   the customer's own origin, or by an intermediate security product, is commonly
   read as "Alibaba Cloud WAF blocked me". Attribution rules for that are in
   [trigger-triage.md](trigger-triage.md); the skill never names a security product
   as the cause without the response headers that show it.

## 5. Symptom to cause, compressed

| Symptom | First cause to test | Read that decides |
|---|---|---|
| Cache MISS on every request | Origin port or protocol mismatch, or a no-cache rule | One request with the cache headers shown |
| `www` fails, bare domain works | The `www` onboarding record and CNAME are missing | The DNS record list for each host |
| HTTPS enabled but certificate error in the browser | Chain incomplete, or the name does not match | The certificate's own subject list |
| Mixed HTTP and HTTPS redirects in a loop | Origin forces HTTPS while the accelerator talks HTTP, or the reverse | The origin's redirect behaviour when addressed directly |
| Intermittent 5xx through the accelerator | A security group or guest firewall gate closed on one of several origins | Both gates, per origin |
| Load balancer serves the wrong certificate | TLS terminates on the backend, not on the listener | Section 3, layer-4 case |

## 6. What stays outside this skill

Domain onboarding, certificate purchase and issuance, DNS record changes, security
group rule changes and cache purges are all console actions in the customer's
account. No CDN, DNS or certificate surface is callable in this release. This skill
attributes the failing link, prints the objects to look at, and stops there.
