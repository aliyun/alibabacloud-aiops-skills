# Resize an ECS cloud disk

Increase the specified disk to the agreed total capacity in the Alibaba Cloud control plane and verify the new size. [ResizeDisk API](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-resizedisk)

## Expansion decisions

Apply these decisions once per expansion, including guest-only growth.

- Identify the instance, disk ID, disk name if available, workload path or drive letter when applicable, and current and target sizes. If you inferred the target disk, include it in the change confirmation before writing.
- Check for an existing recoverable snapshot or equivalent backup and explain what it covers. For a volume spanning disks, check that the recovery point covers them consistently.
- If protection is missing or incomplete, recommend a snapshot and explain the storage charge. Let the user choose whether to create one first or expand directly. Explain what data could be lost without a current backup. Proceed without that protection only if the user explicitly accepts the risk for this target.
- Create a snapshot only with approval and verify completion before changing the disk. Respect an existing decision while scope and risk remain unchanged. Skipping a snapshot grants no permission to purchase capacity or reboot.
- For a successful expansion, identify the instance and disk. Compare only the capacities that changed in human-readable units. For guest growth, include the original path or drive letter, filesystem size and available space before and after.

## Procedure

1. **Verify the disk.** In the target account and region, use `aliyun ecs describe-disks` to inspect the disk ID, attached instance, disk category, status, billing method and current size. If the user provides a directory or drive letter, [identify the disk by serial number](identify-disk-by-serial.md) first. Confirm the final total capacity. For example, adding 20 GiB to 80 GiB means requesting 100 GiB. If the disk has reached the target size, report its measured capacity and skip the purchase.
2. **Confirm the conditions for the change.** Check the limits of the disk category and partition format. Wait for any snapshot in progress. Apply the [expansion decisions](#expansion-decisions). Explain the additional capacity, ongoing charges and inability to shrink the disk in place. Submit only when the authorization covers these changes. Use online resize where supported. If only offline resize is available, confirm a maintenance window for starting or rebooting the instance.
3. **Submit the resize.** Generate and save a unique idempotency token for the change. For online resize, use `aliyun ecs resize-disk --region "$region" --disk-id "$disk_id" --new-size "$total_gib" --type online --client-token "$token"`. The size is the final total. Specify `offline` explicitly for offline resizing. Retain the request ID and any order ID. For orders requiring payment, pay according to the confirmed charges.
4. **Verify the result.** Poll the same disk with `aliyun ecs describe-disks` until it reaches the target capacity. If the wait times out, inspect the original request and order. Reuse the original token and parameters if the same request must be retried. If a later guest operation fails after the resize succeeds, preserve the purchased capacity and report the current state. A snapshot can restore data but cannot reverse the resize charges.
