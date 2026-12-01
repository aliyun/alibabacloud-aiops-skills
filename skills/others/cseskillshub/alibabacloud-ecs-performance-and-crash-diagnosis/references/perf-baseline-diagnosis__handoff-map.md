# Adjacency map -- recognize, do not treat; hand off with wording

This skill ONLY handles the axis "nominal spec or plan promise vs measured
/ stress-tested reading" (caliber comparison and below-spec judgement).
Everything adjacent must be recognized from the customer's own wording and
handed off with a fixed sentence (never pretended to be closed here). The
neighboring tier names below match the batch tier-list draft and are
pending final alignment with the platform tier registry.

| Customer wording (recognition cue) | Actual axis | Fixed handling |
|---|---|---|
| "which process eats my CPU", "load is 30", "OOM killed" | process-level resource bottleneck | route to the resource-bottleneck diagnosis skill; this skill stays on the spec-vs-measured caliber comparison only |
| "packets lost", "latency high", "mobile/ISP route is bad", "overseas access slow" | link quality | route to the network-quality / bandwidth-saturation or cross-border skill; here only the "sold peak != committed rate" caliber is explained |
| "IOPS not reaching spec", "change the disk PL", "tune fio" | disk IO tuning | route to the disk-performance skill; here the storage ceiling from `ecs DescribeInstanceTypes` is used ONLY to answer "below spec or not", no tuning plans |
| "GPU driver won't install", "nvidia-smi fails", "training still on CPU" | GPU / heterogeneous instance + driver | route to the GPU skill; driver state evidence = customer Device Manager screenshot (Windows) with stated low confidence |
| "stuck in fsck", "cannot boot", "VNC error", fix-by-config requests | fault recovery (write operations) | route to fault-recovery tiers; this skill executes no repair, ever |
| "expand the disk", "growpart/resize2fs", "reinstall the OS", "change the public IP", "migrate", "order/refund/billing", "how do I deploy X" | lifecycle / commercial / general guidance | route out; here only recognition + transfer, with the note that these write flows exist in the ticket base and this skill deliberately does not copy them |
| host-layer suspicion that survives the three-source comparison | host contention / scheduling jitter | backend expert ticket with the completed package from [evidence-package-template.md](evidence-package-template.md) -- the same exit human support uses |

## Why handoffs are first-class output, not failure

In this tier's ticket sample a large share of cases ends as transfer or
"not closed online" -- single-core ns-level gaps, host contention and
cross-border links are invisible to read-only cloud APIs for everyone,
agent included. The skill's advantage over the queue is therefore: instant
caliber answers, unified wording, evidence completeness, and an honest
boundary sentence. Closing a handoff case with a fabricated root cause is
a hard violation of this skill's rules (see the no-fabrication absolute
rule in SKILL.md).
