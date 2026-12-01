# Scheduled SQL limits

## SQL results

| Limit | Effect |
| --- | --- |
| Result rows | A query returns up to 100 rows by default. Use `LIMIT n` for up to 1,000,000 rows. Scheduled SQL accepts only the single-argument form. |
| Result size | Each query returns at most 20 GB, even with a larger row limit. |

## Query execution

| Setting | Documented limit |
| --- | --- |
| Compute | Dedicated SQL (`resourcePool: enhanced`). |
| Data window | At least 1 minute and at most the smaller of 24 hours or five scheduling intervals. For a 5-minute interval, the maximum window is 25 minutes. |
| SQL runtime | Up to 10 minutes per analysis operation. |
| Scan volume | Up to 200 billion rows per analysis operation. |
| Concurrency | Up to 100 concurrent analysis operations across a Project. |

## Instance execution and writes

An instance can run for up to 30 minutes including retries. The maximum retry count is 100. Either limit can end the instance.

Use separate source and destination stores to prevent results from feeding back into the next query. Writes that exceed the destination Logstore's throughput limit are retried and can fail if throttling persists.

For additional quotas and restrictions, see [Scheduled SQL usage limits](https://help.aliyun.com/zh/sls/limits-46).
