# MetricStore to MetricStore (`metric2metric`)

Write a derived series from an existing metric into a separate MetricStore. For one sample per output series per run, use an instant PromQL evaluation.

| Field | JSON type | Example value | Meaning |
| --- | --- | --- | --- |
| `configuration.dataFormat` | string | `"metric2metric"` | Selects this output mode. |
| `configuration.script` | string | `"* \| SELECT promql_query('sum by (service) (rate(http_requests_total[5m]))') FROM metrics"` | Query evaluated for each instance. |
| `configuration.parameters.metricName` | string | `"service_requests_per_second"` | Optional output name applied to every returned metric. Use one name when the results represent one derived metric. |
| `configuration.parameters.addLabels` | string | `"{\"app\":\"web\"}"` | Optional static labels added to each series. |
| `configuration.parameters.hashLabels` | string | `"[\"service\"]"` | Optional output label keys used for shard routing. Series with the same selected values go to the same shard. |

Inside `configuration.parameters`, encode lists and objects as JSON strings.

The script computes the five-minute average request rate per service at one evaluation time. With the example `metricName`, query the destination for `service_requests_per_second{service="checkout"}` to see the sample for the checkout service. A `promql_query_range` expression evaluates multiple times per run and can write many more samples.

See [MetricStore to MetricStore in Scheduled SQL](https://help.aliyun.com/zh/sls/metricstore-import-metricstore).
