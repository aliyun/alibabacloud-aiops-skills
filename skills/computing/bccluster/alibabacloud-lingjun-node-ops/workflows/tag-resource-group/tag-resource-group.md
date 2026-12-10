# F9: Tag / Resource Group (tag-resource-group)

## Trigger
The user requests tagging / untagging Lingjun nodes, or moving a resource group.

## Workflow steps

### Add tags (tag-resources)
1. **Pre-check**: confirm the nodes exist
2. **Execute**:
   ```bash
   safe_mutate_oneshot tag-resources --intent "<user's original words>" \
     aliyun eflo-controller tag-resources \
     --region <region> \
     --resource-id '["<node-id>"]' \
     --resource-type node \
     --tag '[{"Key":"env","Value":"prod"}]'
   ```
3. **Result confirmation**: output the tagging result

### Remove tags (untag-resources)
1. **Execute**:
   ```bash
   safe_mutate_oneshot untag-resources --intent "<user's original words>" \
     aliyun eflo-controller untag-resources \
     --region <region> \
     --resource-id '["<node-id>"]' \
     --resource-type node \
     --tag-key '["env"]'
   ```

### Move resource group (change-resource-group)
1. **Execute**:
   ```bash
   safe_mutate_oneshot change-resource-group --intent "<user's original words>" \
     aliyun eflo-controller change-resource-group \
     --region <region> \
     --resource-id <node-id> \
     --resource-type node \
     --target-resource-group-id <rg-id>
   ```

## Constraints
- tag-resources / untag-resources: `--resource-id` is a JSON array
- `--resource-type` valid values: node / cluster / nodegroup
- `--tag` is a JSON-array format: `[{"Key":"k","Value":"v"}]`
- change-resource-group: a single resource-id (not an array)
- synchronous response; no poll_task needed

## Schema reference
See `references/mutating-schemas/tag-resources.yaml`
