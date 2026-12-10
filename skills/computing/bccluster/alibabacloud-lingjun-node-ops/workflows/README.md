# Workflows

Business-workflow index for the Lingjun node-ops Skill. Each workflow contains a spec document the Agent must read, plus strongly-constrained schemas.

## Directory layout convention

```
workflows/<biz>/
  |---- <biz>.md       # Agent must-read spec (workflow steps + constraints + examples)
  `---- schema.yaml    # mutating-schemas reference (parameter definitions + validation rules)
```

## Workflow list

| # | Directory | Scenario | Key API |
|---|------|------|---------|
| F1 | `stop-nodes/` | node halt | stop-nodes |
| F2 | `reboot-nodes/` | node reboot | reboot-nodes |
| F3 | `reimage-nodes/` | node reimage | reimage-nodes |
| F4 | `renew-instance/` | node renewal | bssopenapi renew-instance |
| F5 | `change-node-types/` | spec change | change-node-types |
| F6 | `report-node-status/` | node repair reporting | report-node-status + approve-operation |
| F7 | `run-command/` | run command | run-command |
| F8 | `node-group-ops/` | node-group update | update-node-group |
| F9 | `tag-resource-group/` | tag / resource group | tag-resources / untag-resources / change-resource-group |
| -- | `inventory-query/` | read-only query | list-* / describe-* |

## Agent usage rules

1. **Before executing any change, `read_file` the corresponding `<biz>.md`**
2. **Parameter construction must follow `schema.yaml`** (strong-constraint reference)
3. **All mutating operations go through `safe_mutate_oneshot`**
4. **After an async task returns a TaskId, `poll_task` must be called**
