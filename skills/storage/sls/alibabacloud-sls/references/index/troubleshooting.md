# Troubleshooting

For CLI, authentication, permission, region or connection issues, see
[common troubleshooting](../troubleshooting.md).

## Index operations

| Symptom | What to check | Details |
| --- | --- | --- |
| `IndexConfigNotExist` | An absent index, distinct from a missing Logstore. Creating one is a separate configuration change. | [Index inspection](manage-index-config.md#read-an-index) |
| `IndexAlreadyExist` | Current configuration before preparing an update. | [Read the index](manage-index-config.md#read-an-index) |
| `LogStoreNotExist` | Logstore name, owning Project, and service location. | [Region and endpoint configuration](../regions.md) |
| Command parameters or request construction fail | The target and JSON input shape. | [Index operations](manage-index-config.md#changes) |
| `field token is of error format` | A `text` or `json` field index is missing its `token` array. | [Missing field token delimiters](#missing-field-token-delimiters) |
| `IndexInfoInvalid`, `ParameterInvalid` or configuration rejected | Reported field, type, value and applicable setting. | [Index parameters](index-configuration.md#top-level-parameters) |
| No query results after creating or updating an index | Whether the logs were written before the index configuration took effect. | [Query historical logs after an index change](#query-historical-logs-after-an-index-change) |
| A bundled script cannot run | Python runtime and the absolute script/input paths. | [Index validator](entry.md#index-validator) |

An index read against the requested target can help distinguish access failures
from an absent configuration.

### Missing field token delimiters

When index creation or update fails with `IndexInfoInvalid` and the message
`field token is of error format`, check each `text` or `json` field under `keys`.
Set its `token` to a JSON array of delimiter strings such as `[" ", ",", ":"]`.
Use `"token": []` when the field needs no delimiters. For a `json` field, set
`token` on the parent field entry under `keys`.

For an update, merge the fix into the [complete index configuration](manage-index-config.md#changes)
before retrying.

### Query historical logs after an index change

A new or updated index configuration applies only to logs written after it takes effect.
Logs already stored keep their previous indexing state.

- Reindex the affected time range to apply the current index configuration to historical logs.
  [Reindex data](https://help.aliyun.com/en/sls/reindex-logs-for-a-logstore)
- Use SCAN to read raw fields from historical logs. Start the query with `*` and put the
  filter on the raw field after the first pipe. For example, `* | where status = '500'`
  filters on the raw `status` field. See [SPL](../query/spl/README.md#basic-syntax) for filtering
  and [SQL SCAN](../query/sql/sql-scan.md#basic-syntax) for SQL analysis.
