# Spec calibers -- why "measured" differs from "nominal", and what each
# published figure actually promises

Every verdict this skill issues is one of: **caliber difference** (the two
numbers measure different things), **cap reached** (real bottleneck, by
design), **await customer reading**, or **handoff** (host-layer / link /
application causes are invisible to read-only cloud APIs). This file is the
embedded knowledge behind those labels. Quote it; do not improvise numbers.

## 1. Memory: purchased spec vs OS-visible total

The memory figure in an instance spec is the instance's total usable memory
**including** what BIOS reservation, the running kernel and the Hypervisor
consume. What `free -h` shows inside the guest is therefore smaller than
the purchased number -- for example a 2 GiB instance presenting a ~1.6 GiB
OS-visible total. The reserved ratio differs between instance families and
generations because their technology stacks differ. Direction matters:
spec >= OS-visible is the normal reservation pattern; OS-visible > spec is
inconsistent data (wrong instance, wrong reading) and must be re-checked,
never explained away.

Cross-checks the CUSTOMER runs (this skill never executes them):
`free -h`, then `dmidecode -t memory | grep Size: | grep -v "No Module
Installed"` to see the physical presentation. Verdict wording must state
the confidence honestly: the exact reserved percentage for a specific
family is documentation-dependent, and the official per-family reservation
table was NOT verified in the ticket record -- say "typical reservation,
consistent with the documented caliber", never a promised percentage.

## 2. Public bandwidth: peak figure vs committed figure; Mbps vs KB/s

- Sold bandwidth expressed as a peak (typical of Simple Application Server
  plans; also pay-by-traffic ECS caps) is an upper bound, NOT a business
  commitment; peak-hour dynamic limiting that later recovers is documented
  product behavior. Customers needing a committed rate are pointed at ECS
  fixed public bandwidth (pay-by-bandwidth) -- a purchasing guidance, not
  a change this skill performs.
- Unit caliber: 1 Mbps ~= 128 KB/s theoretical download. A "few tens of
  KB/s feels broken" complaint on a 1--3 Mbps line is usually arithmetic;
  the entry script does this conversion explicitly.
- Leg order: (a) sold cap from the instance record
  (`InternetMaxBandwidthOut`, Mbit/s), (b) spec-class ceilings from
  `ecs DescribeInstanceTypes` (fields reported in Kbit/s), (c) actual
  usage shape from CloudMonitor `InternetOutRate` (bit/s). CloudMonitor
  proves "the cap was reached in the window" -- it can never prove the
  customer's instantaneous client experience; client-side tests are run by
  the customer, never by this skill.
- If server-side caps show no saturation yet downloads crawl, the
  bottleneck is elsewhere: application limits, security-group port
  exposure, the remote endpoint, or the access link -> see
  [handoff-map.md](handoff-map.md) for the network-quality handoff.

## 3. Connections / "concurrency" figures in specs

A published connection-count number (for example 250000) is the instance
spec's network-stack connection-tracking upper bound -- the maximum
concurrent TCP/UDP connections the underlying stack maintains. It is NOT
"how many business users can visit at once": real user capacity depends on
request size, keep-alive, application threads, and backend limits. For
specs that publish no such figure, no guarantee is given and load testing
is the documented path (PTS entry: console https://pts.console.aliyun.com/
, quick start https://help.aliyun.com/document_detail/184723.html). Human
agents in tickets have contradicted themselves on this wording; the skill
exists to keep it stable -- always the same two sentences: tracking upper
bound, not business users; verify with a load test.

## 4. CPU: series-level disclosure, no cross-environment conversion

- The platform discloses processor family at series level (for example
  "Intel Xeon Platinum") via fields such as `PhysicalProcessorModel`; a
  more specific retail model number does not exist in any public field.
  Answer "no more specific model is published" -- never guess one.
- Local-machine measurements (a desktop CPU at 50% load, WSL2 timings, a
  bare-metal ns-per-tick benchmark) CANNOT be converted or extrapolated to
  cloud CPU utilization or cloud single-core timing: virtualization
  overhead, host scheduling and shared-vs-dedicated series make the
  calibers incomparable. State this as the standing caliber.
- Shared / burstable families (for example the U-series and T-series,
  entry-level families) carry baseline-plus-jitter semantics; dedicated
  families carry the instance's full cores. The entry script labels the
  series heuristically from the type prefix and tells the reader to
  confirm against the family overview; the label alone never closes a
  diagnosis.
- Where eliminating virtualization overhead matters, bare-metal (ebm)
  families are the documented spec-selection option -- a pointer, not a
  migration plan.

## 5. Minute-granularity monitoring vs second-level stalls

CloudMonitor ECS metrics are period averages (typically 1-minute). A
seconds-long freeze can sit entirely between samples: "monitoring showed
nothing" neither proves nor disproves a transient stall, and process-level
attribution of that moment requires continuously recorded in-guest history
(for example atop, installed by the customer from the official guide --
this skill gives the steps, never runs the install, and re-verifies
read-only afterwards). Host-layer contention remains invisible to both
cloud APIs and guest tools: the honest terminal state is "needs backend
host verification" with the evidence package attached.

## 6. CloudMonitor metric caliber used here

- Namespace: `acs_ecs_dashboard` (ECS dashboard metrics).
- Default metrics pulled: `CPUUtilization` (percent), `InternetOutRate`
  (bit/s). Names and units follow the CloudMonitor metric reference; this
  skill does not invent metric names. If a metric returns no datapoints,
  ask the customer to confirm the metric in the console (OS memory metrics
  require the installed CloudMonitor agent and are not part of the
  defaults) and re-run -- empty data is recorded as a degradation, never
  read as "no usage".

## 7. Windows-side caliber notes

- Device/driver state is a GUI surface (Device Manager) with no read-only
  CLI equivalent in this tier's whitelist: evidence = customer screenshot,
  confidence stated as low-to-medium.
- NTFS has no inode concept: `df -i`-style wording must not be translated
  literally to Windows; use `Get-Volume` / `Get-PSDrive` free-space
  calibers and say why.
- GPU driver installation and device faults belong to the GPU skill (see
  [handoff-map.md](handoff-map.md)) -- recognize, hand off, and never mix
  platforms in the guidance.

## 8. Documentation index (citation hygiene)

URLs below appeared verbatim in the real tickets of this tier. Before
quoting any of them to a customer, re-open it to confirm the page still
says what is cited (ticket-cited links were NOT all re-verified at the
time of writing); a link that no longer resolves gets dropped from the
answer, not "fixed" from memory. One ticket link was corrupted during
anonymization and is deliberately NOT reproduced here.

| Topic | Link (as cited) | Used for |
|---|---|---|
| Instance family overview (published ceilings) | https://help.aliyun.com/zh/ecs/user-guide/overview-of-instance-families | connections/IOPS/bandwidth figures meaning (axis 3, axis 2) |
| Modify bandwidth configuration | https://help.aliyun.com/zh/ecs/user-guide/modify-the-bandwidth-configurations | cap-reached exit: manual upgrade guidance only |
| Simple Application Server limits | https://help.aliyun.com/zh/simple-application-server/product-overview/limits | peak bandwidth is not a commitment (axis 2) |
| atop install & replay guide | https://help.aliyun.com/document_detail/101877.html | transient-stall history: customer-side install steps + risk note (axis 5) |
| PTS quick start | https://help.aliyun.com/document_detail/184723.html | load-test validation path (axis 3) |
| Global Accelerator product overview | https://help.aliyun.com/zh/ga/product-overview/what-is-global-accelerator/ | cross-border handoff wording only (see handoff-map.md) |
| Premium EIP overview | https://help.aliyun.com/document_detail/171278.html | cross-border handoff wording only; regional availability must follow the doc, never a verbal promise (a human agent once mis-stated it and had to retract) |

Help-search hits embedded in the tier material but NOT yet body-verified
(listed with the exact returned form; treat as pending before citation):
general-work-force, enhanced-instance-families, elastic-bare-metal-server
overview pages under `https://help.aliyun.com/zh/ecs/user-guide/` with a
trailing `.md` in the injected form. The U-series and enhancement pages
back axes 1/4 wording; the ebm page backs axis 4's selection pointer.
