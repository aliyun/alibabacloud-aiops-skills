# F3: Node Reimage (reimage-nodes)

## Trigger
The user requests reinstalling the OS image of a Lingjun node.

## Workflow steps

1. **Pre-check**: `describe-node` for the target region/node to confirm the node exists
2. **List available images**: `list-images` for the target region, presented for the user to pick
3. **[WARN] Risk confirmation (single step)**: reimage reformats the system disk - system-disk data will be erased, while data disks are left untouched by default (it is FORBIDDEN to write "all data on the node will be wiped"; the zh canonical wording comes from `render.danger_reimage` / `render.danger_reimage_tail` in `lib/core/i18n.sh`); the danger notice + parameter confirmation table are shown in one single message; execution only proceeds after the user replies the confirmation word (see `render.confirm_word` in `lib/core/i18n.sh`)
4. **Build parameters**: construct the reimage-nodes request per `schema.yaml`
5. **Execute the change**:
   ```bash
   safe_mutate_oneshot reimage-nodes --intent "<user's original words>" \
     aliyun eflo-controller reimage-nodes \
     --region <region> --node-id '["<node-id>"]' \
     --image-id <image-id> --login-password '<password>'
   ```
6. **Poll the task**: extract the TaskId from the response and call `poll_task <region> <task-id>`
7. **Result confirmation**: output the reimage result

## Constraints
- `--node-id` is a JSON-array format
- `--image-id` is required
- `--login-password` is required (8-30 chars, must include upper/lowercase letters + digits)
- **System-disk data is irreversible**: reimage reformats the system disk - system-disk data will be erased; data disks are left untouched by default
- async task; must be tracked via poll_task

## Schema reference
See `references/mutating-schemas/reimage-nodes.yaml`
