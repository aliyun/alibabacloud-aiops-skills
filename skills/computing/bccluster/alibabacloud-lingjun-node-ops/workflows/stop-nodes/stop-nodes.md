# F1: Node Halt (stop-nodes)

## Trigger
The user requests stopping / shutting down a Lingjun node.

## Workflow steps

1. **Pre-check**: `describe-node` for the target region/node to confirm the node exists and its state is Running
2. **Build parameters**: construct the stop-nodes request per `schema.yaml`
3. **Execute the change**:
   ```bash
   safe_mutate_oneshot stop-nodes --intent "<user's original words>" \
     aliyun eflo-controller stop-nodes \
     --region <region> --node-id '["<node-id-1>","<node-id-2>"]'
   ```
4. **Poll the task**: extract the TaskId from the response and call `poll_task <region> <task-id>`
5. **Result confirmation**: output the halt result

## Constraints
- `--node-id` is a JSON-array format
- stopping an already-stopped node does not error (idempotent)
- async task; must be tracked via poll_task

## Schema reference
See `references/mutating-schemas/stop-nodes.yaml`
