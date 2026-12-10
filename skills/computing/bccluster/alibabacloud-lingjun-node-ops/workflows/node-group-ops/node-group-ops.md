# F8: Node Group Update (node-group-update)

## Trigger
The user requests modifying the default configuration of a node group (default image / password / user data, etc.).

> [BLOCK] Boundary: moving a node between groups (change-node-group) is a **different concept** and does not belong to this skill; route it to `alibabacloud-lingjun-cluster-scaling`.

## Workflow steps

### Update a node group (update-node-group)
1. **Pre-check**: `describe-node-group` for the target region/group to inspect the current configuration
2. **Confirm the modifications**: confirm with the user which fields to change
3. **Execute the change**:
   ```bash
   safe_mutate_oneshot update-node-group --intent "<user's original words>" \
     aliyun eflo-controller update-node-group \
     --region <region> --node-group-id <group-id> \
     --node-group-name '<new-name>'
   ```
4. **Result confirmation**: output the modification result

## Constraints
- update-node-group: modifiable fields include name / image / password / ssh-keypair / ram-role / init-script

## Schema reference
See `references/mutating-schemas/update-node-group.yaml`
