# Logstore to MetricStore (`log2metric`)

Turn numeric SQL result columns into metric samples. Group by the dimensions you want to retain as labels.

| Field | JSON type | Example value | Meaning |
| --- | --- | --- | --- |
| `configuration.dataFormat` | string | `"log2metric"` | Selects this output mode. |
| `configuration.script` | string | `"* \| SELECT host, count(*) AS requests FROM log GROUP BY host LIMIT 1000"` | Query evaluated for each instance. |
| `configuration.parameters.metricKeys` | string | `"[\"requests\"]"` | Numeric SQL result columns to write as metrics. |
| `configuration.parameters.labelKeys` | string | `"[\"host\"]"` | SQL result columns to use as labels. |
| `configuration.parameters.timeKey` | string | `""` | SQL result column containing Unix seconds. An empty string uses the window start. |
| `configuration.parameters.addLabels` | string | `"{\"app\":\"web\"}"` | Optional static labels added to each sample. |
| `configuration.parameters.hashLabels` | string | `"[\"host\"]"` | Optional result columns used for shard routing. Rows with the same selected values go to the same shard. |

Inside `configuration.parameters`, encode lists and objects as JSON strings.

With the example `metricKeys`, `labelKeys` and `timeKey`, a result row with `host="web-01"` and `requests=27` produces a sample with value 27 at the window start. Query the destination for `requests{host="web-01"}` over that window.

The script allows for 1,000 hosts per window. Size its `LIMIT` for the expected number of groups. See [SQL result limits](limits.md#sql-results).

See [Logstore to MetricStore in Scheduled SQL](https://help.aliyun.com/zh/sls/logstore-import-metricstore).
