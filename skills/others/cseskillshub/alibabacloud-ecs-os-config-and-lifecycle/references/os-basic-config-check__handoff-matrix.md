# Handoff matrix

This tier has exactly two symptom axes: software repository availability, and system time, timezone
and synchronisation. Everything else is identified, evidenced, and handed over. The point of this
file is that a handoff is a *result*, not a failure: the value delivered is "these two axes are
checked, here is the evidence, and the remaining symptom belongs to <X>".

The scan that produces these conclusions is `scan_handoff` in
`../scripts/ecs_os_basic_config_check.py`, driven by `HANDOFF_SIGNATURES` in
`../scripts/_constants.py`. It runs over the customer's own wording plus every captured reading, so a
symptom the customer mentions once is not lost between steps.

## Out of scope, and where it goes

| symptom wording | why it is not this tier | target | what goes with the handoff |
|---|---|---|---|
| Instance will not boot, stuck in GRUB or BIOS, kernel panic, emergency mode, `fstab`, cannot start after reboot | Boot and lifecycle diagnosis, different evidence set and different tools | `alibabacloud-ecs-instance-state-diagnosis` | The instance facts, the kernel version reading, and the note that no repository or clock conclusion applies to a machine that is not up |
| No space left on device, inode exhaustion, disk full, expanded disk not visible, partition did not grow | Capacity and partition growth | disk capacity handling in this batch (see the naming note below) | The repository or clock findings already reached, so the next owner does not repeat them |
| High IOPS or BPS, `iowait`, disk hung, instance slow but responsive, frozen console | Performance and IO latency | `alibabacloud-ecs-disk-io-diagnosis` | The clock and timezone readings: severe IO stall distorts timekeeping and looks like drift |
| `tcpdump`, packet capture, kernel or driver fault, "is this image the origin of the problem" | Deep OS troubleshooting | `alibabacloud-ecs-linux-os-troubleshooting` | The full report, including refused commands, so the next owner knows what was deliberately not run |
| VPC public access, route tables, egress gateway, bandwidth billing | Network product scope | network support path | The attached security group ids from `DescribeInstances`, and the statement that rule contents were not read |
| Website certificate expired, browser security warning, HTTPS warning | Certificate lifecycle, not the guest clock | certificate channel, manually | The clock reading, which is the only reason it looked related |
| ICP filing, beian | Compliance process outside ECS | the filing process at `https://beian.aliyun.com/` | Nothing from this check; do not attach unrelated evidence |
| Refund, order, purchase, an instance type that cannot be bought, invitation-only or FPGA or Vivado access | Commercial and product availability | commercial support | The `DescribeAvailableResource` result only if it was called for a location claim |
| Virus, malware, ransomware, cryptomining | Security incident response | security incident response, manually | The readings as captured, unmodified; incident handling needs the original output |

## Naming note

Only three target skill names are evidenced as existing: `alibabacloud-ecs-instance-state-diagnosis`,
`alibabacloud-ecs-disk-io-diagnosis`, `alibabacloud-ecs-linux-os-troubleshooting`. Any other target
must be described in prose ("disk capacity handling in this batch") rather than by a plausible skill
identifier. An invented name sends the case nowhere and is worse than the prose description.

## Sentence pattern

Use this shape, filled from the report, and stop there:

> Both things I could check on this instance are <result A> and <result B>. The remaining symptom,
> "<customer's own words>", is <domain>, so I am sending it to <target> with the readings attached.
> Nothing on the instance was changed by this check.

Examples:

> The repository in use is the internal mirror and it answers correctly, and the clock is
> synchronised with an offset under one second. The symptom "the machine is unusable for ten seconds
> under load" is disk IO, so I am sending it to the disk IO diagnosis skill with the evidence
> attached. Nothing on the instance was changed by this check.

> I could not confirm the clock state, because no in-guest reading was permitted. The symptom
> "cannot boot after the reboot" is boot diagnosis, so I am sending it to the instance state skill.
> The missing readings are listed so the next owner can ask for them once.

The last example matters: hand off even when this check was `DEGRADED`. Waiting for a perfect report
before routing is what turns one ticket into two.

## Negative samples

Wording that looks like this tier and is not. These are checked in `scan_negative_samples`, because
the trap is the vocabulary, not the intent:

| customer wording | looks like | actually is |
|---|---|---|
| "the browser says the clock is wrong on my site" | time axis | expired or mis-issued certificate; the guest clock is usually fine |
| "clock speed" / "the clock of the instance type" / FPGA or Vivado wording | time axis | processor or instance type availability, i.e. a commercial question |
| "the time to install a package is too long" | repository availability | download speed or IO; ask which of the two before classifying |
| "timezone of my billing / region" | timezone reading | a console, billing or account question; no guest reading applies |
| "NTP" in a DNS discussion | time axis | UDP 53 name resolution; the port is different and so is the owner |

`ntp*.cloud.aliyuncs.com` and `pool.ntp.org` are time servers; `mirrors.cloud.aliyuncs.com` is not,
and a complaint about one is not a complaint about the other. Confusing the two produces a confident
wrong answer, so host names are always classified before any conclusion is drawn.

## Reporting a handoff

A handoff is recorded twice on purpose: once as an `OUT-OF-SCOPE` finding, so the human reader sees
what was recognised and not chased, and once in the `Handoffs` block with the matched text, so the
routing is auditable. `NEXT_ACTION` names the first handoff target when any exists, ahead of every
other pending step.
