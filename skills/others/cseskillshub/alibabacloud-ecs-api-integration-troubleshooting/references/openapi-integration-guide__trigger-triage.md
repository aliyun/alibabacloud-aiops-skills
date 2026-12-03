# Trigger triage: whose interface, which topic, and where the boundary is

This file is read first on every ticket in this tier. Its only job is to stop the
two failure modes the ticket volume actually shows: answering about the wrong
interface, and answering about the wrong product.

## 1. The dominant mis-triage

A majority of tickets that mention "the API" are about **the customer's own
business API**, not an Alibaba Cloud OpenAPI call. The words are identical; the
evidence, the owner and the remedy are not. Settle it with one question before
anything else:

> What host does the failing call address, and is there a `RequestId` in the
> response?

| Signal | Belongs to |
|---|---|
| A well-formed `RequestId` in the response body, or an `aliyuncs.com` host | The cloud OpenAPI side - server-side records exist, and the parameter and endpoint mechanism applies ([openapi-cli-errors.md](openapi-cli-errors.md)) |
| `net::ERR_*`, HTTP status from a web server, a response body that is HTML, a call from a mini program, mobile app, Postman or a business script | The customer's own application - no cloud read can see it, and this skill does not pretend to |
| Both kinds of vocabulary in one report | Unresolved; ask the question above rather than guessing |

`scripts/axes/openapi_integration_guide/openapi_error_triage.py` performs this classification offline and states
its own confidence. A low-confidence verdict is reported as unresolved, never as a
finding.

## 2. What the skill does with a customer-application failure

Attribute, gather, hand off. It does **not** debug application code, does not read a
stack trace to find a bug, and does not name a third-party product as the cause
without headers that show it. The evidence pack the script prints is the deliverable:

- The verbatim error text and HTTP status, plus the response headers of one failing
  request - the `Server` header names the component that answered.
- The same request replayed from a browser, from a command line and from the
  customer's own server. Which of the three fail is the finding.
- The egress address the far side sees, so a counterparty allow-list can be compared
  against it.
- The domain's current resolution and, for a service facing the mainland, its filing
  state.

## 3. Non-cloud causes that repeatedly get attributed to the platform

| Observed | Actual mechanism | How to state it |
|---|---|---|
| Timeouts to or from overseas endpoints, worse at certain hours | Link quality across the border, not a cloud fault | Describe the pattern, collect a timed replay from two vantage points, hand off for a human network-quality assessment |
| A mainland-facing site unreachable from some networks | Filing (ICP) state of the domain, which gates serving rather than hosting | Read the filing status from the console; it is a compliance property of the domain |
| A block page served with a 403 or a challenge | The **target** site's own protection, or the customer's own web-application firewall rules | Only name a protection product when the response headers or the customer's configuration show it |
| An application extension or module the customer does not recognise | A web-server module on their own host, commonly mistaken for a security product that Alibaba Cloud sells | Read the module list from the guest; do not confirm or deny a product from a screenshot |
| A handshake that succeeds for the browser and fails for one client | Certificate chain, revocation checking, or an OCSP/CRL fetch that the failing client cannot complete | Ask which client fails and which succeeds; that pair is the diagnosis |

Every one of these is a statement about where the evidence points, phrased so the
customer can act, and none of them is presented as a root cause this skill proved.

## 4. Hand-off matrix

Recognise these, route them, and carry the facts already collected. This is a list
of *this tier's boundaries*, not a judgement that the customer's problem is smaller
than it looks.

| Symptom in the report | Goes to | Why |
|---|---|---|
| A resized cloud disk whose partition or file system does not show the new size | `alibabacloud-ecs-disk-expand-diagnosis` | Expansion axis; attach region, disk id and partition facts |
| Stuck starting or stopping, does not boot, boot loop, out-of-memory | `alibabacloud-ecs-instance-state-diagnosis` | Instance-state axis; attach state readings and any `RequestId` |
| Inode or file-count exhaustion, cannot create a new file | the disk-capacity diagnosis skill | Capacity axis; this skill keeps only the move-to-object-storage half |
| IOPS, throttling, burst credit, throughput cap | `alibabacloud-ecs-disk-io-diagnosis` | IO performance against specification |
| CLI installation, profile setup, generic command syntax | `alibabacloud-cli-guidance` | That skill's scope; this one keeps the per-product endpoint, parameter-set and error-code view |
| Refund, unsubscribe, invoice, coupon, billing dispute | A human support ticket | Commercial actions are never simulated |
| Format, wipe, restart, delete, clear data | Manual console steps, with a risk statement first | Irreversible; no command is written for a customer to paste into a shell |
| Reachability across the border | Manual network-quality assessment | A link-quality question, not a configuration question |

## 5. Scenario routing

Once the interface and the boundary are settled, one topic remains per ticket. The
scenario key is what `collect_integration_context.py --scenario` takes and which
reference carries the knowledge:

| Key | Customer words that mean it | Reference |
|---|---|---|
| `oss-mount` | bucket, mount, ossfs, object storage, endpoint, upload failed, directory empty | [oss-mount-endpoint.md](oss-mount-endpoint.md) |
| `image-migration` | import a server, migrate from IDC or another cloud, copy an image, share with another account, boot from a disk image | [image-import-export-copy.md](image-import-export-copy.md) |
| `cross-region-rds` | cannot reach the database internal address, another region, same VPC, fixed private address | [cross-region-network.md](cross-region-network.md) |
| `cdn-origin` | acceleration, origin, CNAME, certificate, `www`, cache miss, load balancer TLS | [cdn-oss-ecs-chain.md](cdn-oss-ecs-chain.md) |
| `ak-security` | key leaked, unknown calls, abuse notice, rotate access key, MFA | [ak-security-response.md](ak-security-response.md) |
| `general` | an integration question with no topic named yet | This file, then re-route |

## 6. The two sentences that end a triage

Every run finishes with a status and a next action, printed by the scripts and
reproduced in the answer:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <the single next thing, and who does it>
```

`DEGRADED` is the honest default when a guest reading or a console fact is missing.
`FAIL` means nothing usable was produced, and the next action is the question that
would unblock it - never a guess dressed as a conclusion.
