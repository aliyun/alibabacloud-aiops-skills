# Preview an ETL rule

Run `aliyun sls query` on the ETL job's source Logstore and pass the SPL scan statement in `--query`. Keep the scan window small. Start with the most recent minute (`--time-range last_1m`).

```bash
aliyun sls query --project example-project --logstore app-logs \
  --time-range last_1m \
  --query "* | where level = 'ERROR' | project level, message" \
  --format json
```

If the result is empty, check the same window with `--query '*'`. Scan selects logs by `__time__`. ETL uses receipt time for `fromTime` and `toTime`. For late arrivals, choose a short window around a known sample's `__time__`. Reuse fixed `--from` and `--to` values to compare input and output, and check `meta.progress`. [SPL query syntax](../query/spl/README.md) · [ETL time window](manage-tasks.md#parameters)

## Scan limits and compatibility

SPL Scan ignores field-name case. Use the exact source field names required by ETL. Some ETL instructions, such as `expand-values`, fall outside the SPL Scan command set. Preview compatible stages with SPL Scan and validate the remaining stages in ETL. [SPL Scan limits](../query/spl/README.md#scan-limits) · [SPL commands by execution mode](https://help.aliyun.com/zh/sls/spl-instructions-and-functions)

For scripts with multiple output datasets, preview each compatible pipeline separately, then check the [sink dataset mapping](spl.md#output-datasets).
