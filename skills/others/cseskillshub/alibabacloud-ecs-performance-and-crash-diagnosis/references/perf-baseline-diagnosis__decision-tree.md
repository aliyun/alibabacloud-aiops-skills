# Decision tree -- how a performance-baseline dispute is routed

Mandatory order (the entry script enforces the evidence legs in this order;
any unavailable leg degrades with a logged reason -- no step may be
skipped silently to reach a conclusion):

```
Customer wording (symptom, not root cause)
  |
  +-- Step 0. Product line triage
  |     +-- Simple Application Server plan? --> caliber explanation only
  |     |     (peak bandwidth, no bandwidth SLA; console is the only
  |     |     readings source for that product; register the visibility
  |     |     limit -- see spec-calibers.md axis 2 and handoff-map.md)
  |     +-- GPU / driver / device-state wording? --> GPU skill handoff
  |     +-- Boot failure / fsck / repair actions? --> fault-recovery
  |     |     handoff (those need write operations; never done here)
  |     +-- Windows + GUI evidence needed? --> guide screenshot paste-back,
  |           mark confidence; keep ALL guidance on the correct OS platform
  |
  +-- Step 1. Cloud inventory leg: scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py
  |     (ecs DescribeInstances: type, zone, charge, sold bandwidth cap,
  |      OSType; not-found -> region check -> SWAS check)
  |
  +-- Step 2. Spec-ceiling leg: ecs DescribeInstanceTypes
  |     (nominal vCPU / memory / bandwidth / PPS / processor family)
  |
  +-- Step 3. CloudMonitor leg: cms DescribeMetricLast over the customer's
  |     time window (was the cap reached? was usage still flowing?)
  |
  +-- Step 4. Guest/client readings:
  |     +-- in the low-risk whitelist --> customer runs, pastes back
  |     +-- outside the whitelist --> explain the command, customer runs
  |           it themselves and pastes back (never executed by the skill)
  |     +-- customer cannot / agent unavailable --> STATUS: DEGRADED,
  |           name the conclusion the missing reading blocks
  |
  +-- Step 5. Three-source comparison, then branch by symptom axis:
  |     +-- memory below nominal --> spec-calibers.md axis 1:
  |     |     reservation pattern -> CALIBER verdict + dmidecode re-check
  |     |     pattern; inconsistent direction -> re-collect, no verdict
  |     +-- compute/benchmark gap --> axis 4 (+ axis 5 for transient
  |     |     freezes): shared-vs-dedicated, disclosure limits,
  |     |     non-convertibility; single-core or host-layer gaps ->
  |     |     EVIDENCE PACKAGE + backend handoff (support does the same)
  |     +-- bandwidth gap --> axis 2: Mbps<->KB/s conversion, cap
  |     |     reached? product-line caliber? application-layer suspects
  |     |     list; client tests stay customer-run
  |     +-- spec-parameter question (connections/IOPS/users) --> axis 3:
  |           published-field reading + "tracking ceiling, not business
  |           users" + PTS validation pointer
  |
  +-- Step 6. Output contract (every run, no exceptions):
        three-source table + per-verdict confidence + Graceful Degradation
        Log + handoff wording where applicable + "uncovered" footer
```

Cap reached --> the fix is an upgrade/bandwidth change, which is a WRITE
flow: this skill only cites the modify-bandwidth guide and names the
console path; execution is the customer's decision elsewhere.
Cap NOT reached + real performance gap suspected --> backend host
verification handoff with the evidence package; the skill does not close
that axis.
Pure caliber question --> explanation + doc citations + confidence, done.

Never end with an implicit "everything is fine": "no bottleneck visible in
read-only cloud data" is stated together with what read-only cloud data
cannot see (spec-calibers.md axes 5--7).
