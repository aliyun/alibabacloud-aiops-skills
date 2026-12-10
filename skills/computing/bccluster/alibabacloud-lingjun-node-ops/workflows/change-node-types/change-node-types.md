# F5: Node Spec Change (change-node-types)

## Trigger
The user requests upgrading / changing the spec of a Lingjun node.

## Workflow steps

1. **Pre-check**: `describe-node` for the target region/node to confirm the node exists and read the current spec
2. **Confirm the target spec**: confirm the target machine-type with the user
3. **Execute the change**:
   ```bash
   safe_mutate_oneshot change-node-types --intent "<user's original words>" \
     aliyun eflo-controller change-node-types \
     --region <region> --node-id '["<node-id>"]' \
     --target-machine-type <target-type>
   ```
4. **Poll the task**: extract the TaskId from the response and call `poll_task <region> <task-id>`
5. **Result confirmation**: output the spec-change result

## Constraints
- `--node-id` is a JSON-array format
- `--target-machine-type` is required
- the node is unavailable during the change
- async task; must be tracked via poll_task

## Schema reference
See `references/mutating-schemas/change-node-types.yaml`
