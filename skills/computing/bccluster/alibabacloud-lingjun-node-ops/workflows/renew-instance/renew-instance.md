# F4: Node Renewal (renew-instance)

## Trigger
The user requests renewing a Lingjun node (extending the subscription expiry).

## Workflow steps

1. **Pre-check**: `describe-node` for the target region/node to confirm the node is PrePaid and read its expiry time
2. **[WARN] Risk confirmation (single step)**: renewal involves payment; the danger notice (renew period, estimated cost) + parameter confirmation table are shown in one single message; execution only proceeds after the user replies the confirmation word (see `render.confirm_word` in `lib/core/i18n.sh`)
3. **Execute renewal**:
   ```bash
   safe_mutate_oneshot renew-instance --intent "<user's original words>" \
     aliyun bssopenapi renew-instance \
     --endpoint business.aliyuncs.com \
     --instance-id <instance-id> --product-code bccluster \
     --renew-period <period> --product-type bccluster_eflocomputing_public_cn \
     --client-token <uuid>
   ```
   Endpoint order: first `business.aliyuncs.com` (paired with `..._cn`); on failure (network error, or a site-mismatch business error such as `Product code is invalid`) fall back to `business.ap-southeast-1.aliyuncs.com` (paired with `..._intl`), keeping the same ClientToken.
4. **Query the order**: verify the renewal order status
5. **Result confirmation**: output the renewal result and the new expiry time

## Constraints
- Only applies to PrePaid (subscription) nodes
- `--renew-period` valid values: 1..9, 12, 24, 36 (months)
- the bssopenapi namespace bypasses the guard (pass-through)
- synchronous response; no poll_task needed

## Schema reference
See `references/mutating-schemas/renew-instance.yaml`
