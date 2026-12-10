# F7: Run Command (run-command)

## Trigger
The user requests executing a command on a Lingjun node.

> [BLOCK] Boundary: file delivery (send-file) is out of scope for this skill.

## Workflow steps

### Run a command
1. **Pre-check**: `describe-node` for the target region/node to confirm the node is online
2. **Build parameters**: construct the run-command request per `schema.yaml`
3. **Execute**:
   ```bash
   safe_mutate_oneshot run-command --intent "<user's original words>" \
     aliyun eflo-controller run-command \
     --region <region> --node-id '["<node-id>"]' \
     --command-content '<base64-encoded-command>' \
     --command-type RunShellScript --timeout 600
   ```
4. **Query the execution result**: `describe-invocations` with the invoke-id
5. **Result confirmation**: output the command execution result

### Stop an execution
```bash
safe_mutate_oneshot stop-invocation --intent "<user's original words>" \
  aliyun eflo-controller stop-invocation \
  --region <region> --invoke-id <invoke-id>
```

## Constraints
- `--node-id` is a JSON-array format
- `--command-content` must be Base64-encoded
- `--command-type` valid values: RunShellScript / RunPythonScript
- `--timeout` in seconds, default 600
- execution results are queried via describe-invocations

## Schema reference
See `references/mutating-schemas/run-command.yaml`
