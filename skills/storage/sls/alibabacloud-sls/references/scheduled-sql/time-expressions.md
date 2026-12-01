# SQL window time expressions

`configuration.fromTimeExpr` sets the inclusive start of the SQL data window. `configuration.toTimeExpr` sets its exclusive end. Both expressions start from the instance's scheduled time, even if execution is delayed.

Use `h` for hours, `m` for minutes and `s` for seconds. Apply operations from left to right:

- `-` subtracts time and `+` adds time. An omitted number means one, so `-h` means `-1h`.
- `@` rounds down to a unit boundary. At 12:10:30, `@m` gives 12:10:00 and `@h` gives 12:00:00.

## Common windows

For an instance scheduled at **12:10:30**:

| Data to read | `fromTimeExpr` | `toTimeExpr` | Window |
| --- | --- | --- | --- |
| Last five complete minutes | `@m-5m` | `@m` | [12:05:00, 12:10:00) |
| Five complete minutes with one minute of allowance for late data | `@m-6m` | `@m-1m` | [12:04:00, 12:09:00) |
| Previous full hour | `@h-1h` | `@h` | [11:00:00, 12:00:00) |

See [Scheduled SQL time expression syntax](https://help.aliyun.com/zh/sls/time-expression-syntax).
