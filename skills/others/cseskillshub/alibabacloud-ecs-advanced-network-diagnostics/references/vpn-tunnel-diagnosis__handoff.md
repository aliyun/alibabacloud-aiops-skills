# Hand-off: wording and destinations

A hand-off is a complete answer when delivered with the evidence already collected. Say what was
checked, what it excluded, and who owns the rest. Do not leave the customer with "not my scope".

## Phrasing pattern

> "I checked <readings taken> on <resource>; they show <finding>, which rules out <excluded cause>.
> The remaining part of your question is <the actual remaining thing>, which belongs with
> <destination>. Here is the reference they work from: <link>."

## Destinations

| Situation | Destination | Supporting reference |
| --- | --- | --- |
| Path quality, latency or loss on an ordinary public service | `alibabacloud-network-diagnose` | `https://help.aliyun.com/zh/ecs/use-cases/use-mtr-tool-for-network-analysis` |
| Reachability improves with a local tunnel on a domestic service | Same network diagnosis skill, plus placement or acceleration options: premium BGP lines, global acceleration | `https://help.aliyun.com/zh/eip/use-cases/use-bgp-pro-eips-to-access-web-services-with-low-network-latency` and `https://help.aliyun.com/zh/ga/product-overview/scenarios` |
| Windows remote desktop login failure with no tunnel element | ECS remote-connection troubleshooting for the operating system | `https://help.aliyun.com/zh/ecs/solution-to-failure-in-remote-connection-to-windows-instance.md` |
| Instance will not start, or is stuck in a transitional state | `alibabacloud-ecs-instance-state-diagnosis` | Hand over the instance id, region and the recorded state |
| Disk or inode capacity, or a capacity that did not grow | `alibabacloud-ecs-disk-expand-diagnosis` | Hand over the disk id and the readings already taken |
| Disk throughput or latency below the advertised level | `alibabacloud-ecs-disk-io-diagnosis` | Hand over the metric window being questioned |
| Simple Application Server or another product line | That product's own support path | State the product mismatch before anything else |
| Historic connection records for a self-hosted forward service | Product capability answer, then the customer's own logs | `https://help.aliyun.com/zh/ecs/user-guide/log-and-analyze-vpc-traffic.md` |
| Pricing, entitlement, certificates, refunds, moving between regions | The customer's account contact | A commercial decision, not a technical finding |
| Written confirmation of an interception rule or its match details | Human reviewer escalation | Not obtainable through this skill's interfaces; never fabricated |

## Two rules that keep hand-offs from bouncing

1. Check the tunnel element before routing. A port number, a public address or the phrase "cannot
   access" is not a tunnel claim; claiming this skill on that wording produces the double-match and
   round-trip both customers and agents dislike.
2. Deliver an artefact, not just a direction. The readings, exclusions and named gaps from this
   run go with the request so the receiving side does not repeat the work.
