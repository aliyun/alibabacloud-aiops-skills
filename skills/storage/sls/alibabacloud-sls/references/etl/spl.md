# SPL for data transformation

## ETL inputs and limits

Start with `*` for the source Logstore's raw records in the configured
receipt-time window. ETL reads records independently of source indexes. Use
`where` inside the pipeline to filter records. Field names are case-sensitive.
Index search prefixes, `__line__`, `stats`, `sort` and `limit` are query features.

An empty script or `*` alone copies the raw logs in the configured receipt-time
window without filtering or transforming them. Select `__UNNAMED__` in the
destination's `datasets`. See [Logstore replication](https://help.aliyun.com/zh/sls/simple-replication-logstore-new-version).

Ordinary source fields start as `VARCHAR`. Convert values before numeric
comparison or calculation. To change the destination event time, set
`__time__` with `extend` and an `INTEGER` or `BIGINT` value in Unix seconds.
ETL scripts have a 10 KB size limit and a 16-stage pipeline limit. The SPL
runtime limits are 1 GB of memory and 5 seconds. See
[SPL limits and input modes](https://help.aliyun.com/zh/sls/basic-spl-syntax),
[instruction availability](https://help.aliyun.com/zh/sls/spl-instructions-and-functions), and
[time fields](https://help.aliyun.com/zh/sls/spl-general-reference).

For shared syntax, see [field and parsing commands](../query/spl/README.md#high-frequency-commands)
and [functions](../query/spl/README.md#high-frequency-functions).

## Output datasets

`.let` defines a named dataset for reuse. A standalone `$name;` emits that
dataset by name. A standalone pipeline emits `__UNNAMED__`. Each destination
selects the emitted datasets to write in its `datasets` array.

```spl
.let errors = * | where level = 'ERROR' | project level, message;
$errors;
* | where level = 'WARN' | project level, message;
```

| Sample source fields | Emitted dataset | Example destination and `datasets` |
| --- | --- | --- |
| `level=ERROR`, `message=database unavailable` | `errors` | `app-errors`, `["errors"]` |
| `level=WARN`, `message=retrying` | `__UNNAMED__` | `app-warnings`, `["__UNNAMED__"]` |
| `level=INFO`, `message=ready` | None | No output |

For dynamic routing, SPL can set `"__tag__:__sls_etl_output_project__"` or
`"__tag__:__sls_etl_output_logstore__"` with `extend`. Grant the write role
access to the resolved destinations and ensure none resolve to the source.
To route writes within a Logstore by HashKey, see the
[output configuration reference](https://help.aliyun.com/zh/sls/processing-result-output-configuration).

## Array expansion and masking

- `expand-values items` emits one record per selected element in a JSON array
  stored in `items`. Use `parse-json` to extract object keys into fields on a
  single record. [Field operations](https://help.aliyun.com/zh/sls/field-operation-instructions)
- `extend content = mask(content, '[{"mode":"keyword","keys":["token"]}]')`
  masks matched `token` values in `content` in place.
  [Mask rules and regional availability](https://help.aliyun.com/zh/sls/data-masking-with-the-mask-function)

## Preview a rule

Test the rule with an SPL scan query on a short source Logstore window. Start with the most recent minute. [Preview an ETL rule](preview.md)
