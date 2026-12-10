# F2: Node Reboot (reboot-nodes)

## Trigger
The user requests rebooting a Lingjun node.

## Workflow steps

1. **Pre-check**: `describe-node` for the target region/node to confirm the node exists
2. **Build parameters**: construct the reboot-nodes request per `schema.yaml`
3. **Execute the change**:
   ```bash
   safe_mutate_oneshot reboot-nodes --intent "<user's original words>" \
     aliyun eflo-controller reboot-nodes \
     --region <region> --node-id '["<node-id-1>"]'
   ```
4. **Poll the task**: extract the TaskId from the response and call `poll_task <region> <task-id>`
5. **Result confirmation**: output the reboot result

## Constraints
- `--node-id` is a JSON-array format
- a stopped node can be rebooted (equivalent to powering on)
- async task; must be tracked via poll_task

## Schema reference
See `references/mutating-schemas/reboot-nodes.yaml`
