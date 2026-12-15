---
domain_id: <identifier-matching-routers>
domain_name: <English domain name>
sub_scenarios: [<sub-scenario>]
version: 1.0.0
---

# <Domain> — Domain Investigation Guide

Responsibility boundary: `SKILL.md` owns parameters, confirmation, phases, and compound issues; domain documents provide interpretation only. Reference `repair.md` for remediation and `cli-conventions.md` / `cli-commands.md` for CLI syntax.

Increment `version` with each file change (`major.minor.patch`): changing `domain_id` or externally referenced numbering increments major; adding sub-scenarios/branches increments minor; wording and corrections increment patch.

## Available Information

Reference the corresponding sections and command IDs in `collect-checklists.md`; do not duplicate the full collection procedure. Do not present internal aggregate structures as original cloud API fields.

| Command | Relevant Fields / Evidence Boundaries |
|------|---------------------|
| L1 | Instance identification; disk exceptions follow SKILL.md |
| <ID> | <Actual returned fields, times, data completeness> |

## Symptom Routing

| Symptom | Branch |
|------|------|
| <Explicit symptom> | A |

Clarify ambiguity first; do not execute unrelated branches. The main file orchestrates newly matched domains.

## Investigation Steps

### A: <Sub-Scenario>

1. Reuse known facts and define the boundaries for normal / abnormal / no data.
2. If guest OS evidence is needed, follow consent and probe rules in `cloud-assistant.md`; ask the user to return evidence if unavailable.
3. For insufficient evidence, follow `common.md`; never invent causes or recovery conclusions.

## Root Causes and Remediation

| Root Cause | Required Evidence | Remediation Source | Risk / Rollback Boundary |
|------|----------|----------|-----------------|
| <Root cause> | <Evidence supporting causality> | `repair.md` <number> | <Risks and limitations> |

## Verification

A fresh snapshot establishes only current facts; the user retests business recovery. State when supplementary checks are allowed and avoid repetitive verification for query-only requests.

## Coverage Gaps

List checks unavailable through external APIs, unauthorized or failed checks, uncovered intervals, and incomplete pagination. Never report unchecked items as normal.
