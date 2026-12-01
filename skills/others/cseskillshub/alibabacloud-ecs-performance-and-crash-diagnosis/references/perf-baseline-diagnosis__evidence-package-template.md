# Evidence package template -- fill ALL lines before any handoff

The tickets in this tier show the same pattern repeatedly: the case ends
"transferred to a backend engineer / technical-expert ticket" and then the
customer is asked, round after round, for the test procedure and results.
A complete package prepared once shortens the queue and the re-test loop.
Fill every line from real data (API output, customer paste-backs, console
screenshots the customer took); a line you cannot fill stays marked
"unavailable + why" -- never guessed.

| # | Field | Source |
|---|---|---|
| 1 | Instance id(s), region, zone -- one column per compared instance | `ecs DescribeInstances` leg |
| 2 | Instance type + series class (dedicated vs shared/burstable) | `ecs DescribeInstanceTypes` leg + family overview doc |
| 3 | Image / OS name and `OSType` (platform of every following step) | inventory leg; Windows evidence = screenshots |
| 4 | OS-visible readings, pasted by the customer: `free -h`, `lscpu`, `dmidecode -t memory`, `top -bn1` | customer paste-back (lowrisk-commands.md group B) |
| 5 | Exact workload/test method: tool, language + runtime version (for example CPython 3.12), workload/data slice, concurrency, repetition count, both machines' full type names | customer description -- ask once, with this list attached |
| 6 | Time window of the discrepancy (UTC+8 start--end) | customer statement |
| 7 | CloudMonitor readings for that window: CPU average/max, public egress max | `cms DescribeMetricLast` leg (attach the numbers the script printed) |
| 8 | Client-side measurements (customer-run only): speedtest / scp / iperf / mtr, with endpoint and time | customer paste-back |
| 9 | What is already EXCLUDED (core count, memory size, PPS, security-group port exposure, app-layer limit) | comparison verdicts |
| 10 | This skill's report (three-source table, per-verdict confidence, Graceful Degradation Log) | entry-script output |

## Handoff message skeleton

> "The question involves [host-layer resource verification / ISP link /
> cross-border egress / disk IO tuning / GPU driver state / boot-fault
> repair], which is outside this tool's read-only diagnostic boundary.
> Please continue via [backend expert ticket / the matching skill]. The
> evidence package (table above) is attached: it already contains the
> spec legs, the monitored window and the customer's in-guest readings,
> so no basic re-collection round is needed."

Every handoff line names what this tool CANNOT conclude. A tool that hands
off with a complete package is honest; a tool that quietly guesses at the
host layer is not.
