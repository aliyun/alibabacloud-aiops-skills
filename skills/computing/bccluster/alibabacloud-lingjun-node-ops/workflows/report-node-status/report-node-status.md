# F6: Node Repair Reporting (report-node-status)

## Trigger
The user reports a node fault and needs to report it for repair or approve a repair operation.

## Workflow steps

### Report a repair
1. **Pre-check**: `describe-node` for the target region/node to confirm the node exists and its state is `Using`
2. **Build parameters**: construct the report-node-status request per `schema.yaml`; `--description` must come from the user verbatim (`forbidden_inference`)
3. **Submit the report**:
   ```bash
   safe_mutate_oneshot report-node-status --intent "<user's original words>" \
     aliyun eflo-controller report-node-status \
     --region <region> --node-id <node-id> \
     --diagnosis-type COMPREHENSIVE --description '<user-provided fault description>'
   ```
4. **Result confirmation**: echo the returned `ReportId`; verify via `list-fault-reports --status Processing`

### Approve a repair operation
1. **Query pending operations**: inspect the node's pending state via describe-node
2. **Approve**:
   ```bash
   safe_mutate_oneshot approve-operation --intent "<user's original words>" \
     aliyun eflo-controller approve-operation \
     --region <region> --node-id <nid> --operation-type <RepairMachine|RebootMachine|UpgradeMachine>
   ```
3. **Poll the task**: if a TaskId is returned, call `poll_task`

## Constraints
- `--node-id` is a single NodeId (not a list)
- `--diagnosis-type`: `QUICK` / `COMPREHENSIVE` are reserved, but only `COMPREHENSIVE` is accepted today (`QUICK` -> 400 "Only COMPREHENSIVE diagnosis type is supported")
- the node must be in `Using` state; daily quota (default 10% of account machines) applies; duplicate account+node report is rejected
- approve-operation requires `--operation-type` from the closed enum `RepairMachine` / `RebootMachine` / `UpgradeMachine` (see `references/node-repair.md` F6.2); `TerminateWindow` is internal-only
- the legacy PAI-only `report-nodes-status` (ReportNodesStatus) must no longer be used

## Schema reference
See `references/mutating-schemas/report-node-status.yaml` and `references/mutating-schemas/approve-operation.yaml`
