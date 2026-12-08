# Metadata, permissions, and local state

When the project and table are known, use `meta describe`. When a keyword is known, use `meta search` and scope it with `--project`.

- Find visible projects with `meta list-projects`, confirm table names with `meta list-tables`, and find columns with `meta search-columns`. Use `meta list-schemas` to determine namespace mode. A successful response with an empty schema list can still indicate three-tier namespaces. Determine the mode from a successful response or a specific namespace error. Use `table` or `project.table` in two-tier projects and the verified `schema.table` within a three-tier project.
- `--metadata-only` reads live column and partition-key definitions only. For an older CLI, use the verified structure or report the available capability. Plain `meta describe` can include other details or use a cached result.
- For partition values, samples, or profiles, confirm the scope and use `data sample` or `data profile` as needed. Client-side column masking is off by default from 0.9.5. Limit retrieval to the task and protect samples. [Partition selection](partition-guide.md)

## Registered functions

Use `meta list-functions` with `--prefix` and `--limit`. To inspect a registration use `meta describe-function` with the bare alias and select the schema with `--schema`. Reuse `next_cursor` and the same project, schema, and prefix for pagination. The registration gives implementation and resource references. Verify signatures, runtime assumptions, and output columns from the function contract or trusted SQL. The function and execution projects can differ.

The two-tier cross-project syntax is `project:function(...)`. The three-tier syntax is `project.schema.function(...)`. Verify namespace mode and required `SET` statements for the execution project. A principal with Function Execute can call a known valid function even if registration Read is restricted. Separate registration visibility, execution grants, and runtime failure when reporting.

## Check a specific permission

Use `auth can-i` with the confirmed `--project`, `--table`, and `--operation`. `status=success` together with `data.authorization.allowed=false` means the probe worked and the grant is absent. For `PERMISSION_DENIED`, verify the original identity, project, object, and operation and have an authorized administrator grant only what is needed. [RAM and project permissions](ram-policies.md)

## Local state

`cache status` and `cache build-status` inspect the cache. `cache build` fetches metadata for the selected project and schema and writes local state. Use `cache clear --dry-run` to verify scope before clearing. Label cached, partial, and live results accurately. Use `meta semantic get` and `meta semantic list-missing` to inspect local annotations. Changes through `set` or `clear` require authorization for the target.
