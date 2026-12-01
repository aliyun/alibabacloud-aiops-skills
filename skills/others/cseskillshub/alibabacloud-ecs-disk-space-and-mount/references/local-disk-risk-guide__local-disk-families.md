# Instance Families & Special Storage Types (M2)

What local-storage hardware a given ECS instance family carries, and what
this skill may and may not assert about it. The authoritative disk-class
verdict always comes from `DescribeDisks` (`--inspect` / `--check-disk`);
this table only frames expectations.

## Family <-> local storage type (support-cited wording)

An official-style risk notice read out in a support conversation stated the
mapping in these terms (`EXPERIENCE-PENDING` — confirm against the
instance-family specification pages before upgrading):

| Local storage type | Families named in the cited notice | Typical use |
|---|---|---|
| Local SSD disks | `i1`, `i2`, `gn5`, `ga1`, `f1` | IO-intensive single-node workloads; GPU/FPGA compute families that carry local SSD |
| Local HDD (throughput-intensive) disks | `d1`, `d1ne` | Big-data / storage-intensive families |

Prefix behaviour of the script's hint layer (LOW CONFIDENCE, never a
verdict): a family starting with `i` yields a "local-SSD-style" hint, a
family starting with `d` yields a "big-data local-HDD" hint; everything
else yields no hint. The report line always says the hint is not a
conclusion.

## Persistent-memory instances

The tier also covers persistent-memory-type local storage instances: their
storage/memory devices live on the host, so the same asymmetry applies —
contents are local to the host and are NOT protected by cloud-disk
redundancy, and reinitialization events (redeploy, R3) clear them. Exact
per-family behaviour: pending official documentation (`EXPERIENCE-PENDING`);
answer with the general local-storage rule and route model-specific
questions to the specification pages.

## Known capacity datapoint (type wording only)

| Instance type | Local disk | Evidence |
|---|---|---|
| `ecs.d1.2xlarge` | throughput-intensive SATA HDD local disk, 5500 GiB | support ticket summary, `EXPERIENCE-PENDING` — re-verify against the spec page before quoting |

## Performance numbers: refusal policy

The customers who land here ask things like "what IOPS/throughput does the
5500 GiB local disk of d1.2xlarge have — the console and docs do not show
it". This skill's answer is fixed:

1. It classifies the disk TYPE (table above) from verified family/disk
   facts.
2. It REFUSES per-family IOPS/throughput NUMBERS: no whitelisted query
   returns them and no verified doc is cited in this build. Direct the
   customer to the official instance-family specification pages, and note
   that real measured numbers require running a benchmark inside the
   instance — which the customer does; this skill never executes
   anything in-guest.
3. IO attribution ("my copy is slow, where is the bottleneck") belongs to
   the disk-performance tier — see `handoff-map.md`.

## Elastic ephemeral disks (and other attach questions)

Rule R10 (see `local-disk-rules.md`) splits the question:

| Sub-question | Verifiable here? | How |
|---|---|---|
| Does the disk exist in this region/account? | Yes | `--check-disk` (DescribeDisks) |
| Which instance is it attached to? | Yes | `--check-disk` attachment rows |
| Disk zone vs instance zone consistent? | Yes | `--check-disk` zone compare |
| Does this instance family support the elastic ephemeral disk category? | NO | official docs / console purchase page — never from memory; the script prints the pointer instead |
| Why the OS still does not show an attached, zone-consistent disk | NO | guest-side readback (`guest-selfcheck-guide.md`) or the mount/identify + volume tiers (`handoff-map.md`) |

Real tickets show BOTH root causes hitting one customer (disk bought in
the wrong availability zone AND the family unsupported), so the report
answers the verifiable half and routes the other half explicitly.

## Category classification policy (script-embedded, mirrored here)

- `Category` starting with `local` (e.g. `local_ssd_pro`,
  `local_hdd_pro`) or the legacy `ephemeral` / `ephemeral_ssd` values ->
  LOCAL.
- `Category` starting with `cloud` -> CLOUD.
- Anything else -> UNKNOWN: the skill states it is inconclusive and asks
  for a console disk-type readback. It never guesses a class from size,
  name, or "it must be the data disk".
