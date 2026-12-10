# Slow Migration Diagnosis Card

Load only for Stage 6 `diagnosis_kind:performance`. Return the diagnosis to Stage 6; this card
never repairs, schedules, or changes a migration checkpoint.

## Evidence rules

Use current or Registry `test_run_performance`:

- compare Iperf and disk throughput only as a relative signal;
- use total data and report-derived expected duration;
- compare live elapsed time and progress when available;
- IOPS alone never proves the bottleneck;
- Iperf is a benchmark, not observed formal-migration speed.

## Code-owned performance output

`prepare_diagnosis(diagnosis_kind:"performance")` selects the newest test-run performance evidence,
falls back to the exact Registry record when needed, and renders the complete localized `message`.
It owns JobId, status, progress, data volume, network/disk/IOPS evidence, estimated and elapsed time,
relative bottleneck signal, missing values, assessment, recommendation, and next boundary.

Render `message` verbatim and stop. Do not calculate ratios, select a bottleneck, fill a missing
field, or rewrite the recommendation in model prose. The code preserves the evidence limits above:
Iperf is not actual formal-migration throughput and IOPS alone does not prove a bottleneck.
