# ETL troubleshooting

## Status and runtime logs

For job status, consumption lag, runtime errors and the service Logstore lookup, see [Runtime diagnosis](runtime-diagnosis.md).

For console SPL preview output in the job's Project, see
[`internal-etl-log`](../sls-insights/etl-logs.md#when-to-use-it).

## Common symptoms

| Symptom | What to check |
| --- | --- |
| CLI rejects the operation | For a permission error, identify the [caller action or job role](ram-policies.md) involved. For an update during `STARTING`, `STOPPING` or `RESTARTING`, wait for the state to settle before retrying. |
| Reads increase but writes do not | Check whether the sample passes the SPL filter and emits the dataset selected by the sink. For write errors, check the resolved destination, region endpoint and write role. |
| Cross-region transfers fail or stall | Set `sinks[].endpoint` to the destination region's public SLS endpoint. If the connection is unstable, enable transfer acceleration on the destination Project and use `log-global.aliyuncs.com` as the endpoint. [Transfer acceleration](https://help.aliyun.com/zh/sls/manage-a-project/#37a0b2e104zi8) |
| Writes appear successful but queries miss results | Query the destination around the output `__time__`, especially after a backfill. Check the destination index, when indexing started, and whether retention has removed records. |
| Multiple copies of the same record appear | ETL allows duplicate writes. Check whether the job was run again from the configured start or another job writes the same records to the destination. |

See [common troubleshooting](../troubleshooting.md#environment-and-access) for
CLI, authentication or endpoint errors and the
[new-version ETL FAQ](https://help.aliyun.com/zh/sls/data-transformation-new-version-faq)
for other runtime symptoms.
