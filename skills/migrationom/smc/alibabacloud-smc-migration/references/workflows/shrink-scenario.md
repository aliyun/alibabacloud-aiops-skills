### Disk Shrink Policy

**Goal**: Validate smaller target disks during Guided Migration without creating a second migration
flow. This bounded subflow runs inside Stage 2, contributes validated disk parameters, and returns
to the mainline. It never owns task creation, formal migration, monitoring, or completion handling.

## Table of Contents

- [Trigger and evidence authority](#trigger-and-evidence-authority)
- [Controlled evaluator](#controlled-evaluator)
- [Code-owned output](#code-owned-output)
- [Mainline return contract](#mainline-return-contract)

## Trigger and evidence authority

Enter this policy when either condition is true:

- target system disk size is smaller than the source system disk capacity;
- any target data disk size is smaller than the corresponding source data disk capacity.

Source capacities come from `get_source_detail`. Actual usage must come from the successful
controlled `analyze_source` result persisted in the same Migration Registry record. Partition
capacity (`SizeBytes`) is not actual usage and must not be used as a substitute.

**Safe automatic reuse**: when explicit usage fields are omitted later, the controlled operation
loads the persisted analysis for the same `source_id`. A missing, stale, mismatched, or unsynced
analysis fails closed and returns to Stage 2 analysis; the Agent must not estimate usage.

The canonical data-disk usage shape is the object
`actual_data_used_gb` with canonical object shape `{"1":35,"2":60}`. A scalar value is invalid.
System-disk usage uses `actual_system_used_gb`.

## Controlled evaluator

`prepare_migration_plan` calls the shared code evaluator after loading the exact source detail and
Migration Registry `source_analysis`. The evaluator matches every source and target data disk by
its canonical Index, checks exact usage and representable partition evidence, computes each minimum
target, prepares any partition override, and returns one stable `shrink_plan_fingerprint`.
The Stage 3 creation operation reruns the same evaluator before any cloud write and requires the
recomputed fingerprint to match the Stage 2 cost gate.

The Agent does not repeat these checks, calculate partition bytes, reorder data disks, or decide
whether a warning is sufficient. It provides only the user's target sizes and follows the structured
result:

- `status:"not_required"` — continue the ordinary Stage 2 cost gate;
- `status:"eligible"` — code forces `"test_run": "only_test"`, includes the assessment fingerprint
  in the existing cost gate, and continues Stage 2;
- `status:"blocked"` — remain in Stage 2 and request only the fields returned in `required_input`.

The Stage 3 decision requires `"test_run": "only_test"` for this disk-shrink workflow. Shrink never qualifies for `auto_running`.

Keep the four disk handoff fields at the top level of the mainline parameter set. Never wrap them in `target_disk_size`; that compatibility wrapper is not the preferred workflow schema.

## Code-owned output

The command renders the localized `### Disk Shrink Assessment` heading from `locked_language` and
returns the same per-disk facts in `shrink_assessment.disks`. Render its `message` verbatim. Do not
recalculate, translate, omit failed disks, or turn a blocked result into a warning. Missing evidence is represented by a stable `reason_code` and `required_input`, never by a zero default.

## Mainline return contract

- Eligible assessment → return to Guided Migration Stage 2 with the code-normalized disk plan,
  `only_test`, and fingerprint already bound to the dynamic cost estimate. Stage 2 still owns
  explicit confirmation and its checkpoint.
- Blocked assessment → remain in Stage 2 and collect only its `required_input`; no cost gate or Job
  is created.
- Registry or analysis evidence is unavailable → remain in Stage 2 and repair or repeat the
  controlled analysis before presenting a shrink conclusion.

This file ends at the Stage 2/3 boundary. Every later transition follows the single Guided
Migration mainline.
