# Write MaxCompute SQL

Define the result grain and time window before writing SQL. Use verified column names, types, join keys, and partition keys. Reuse sufficient supplied schema. When verification is needed, retrieve scoped metadata and partitions. Sample only when the metadata leaves a necessary value or meaning unresolved and the request allows it. [Metadata](command-patterns.md) [Partition selection](partition-guide.md)

- For metrics, specify numerator, denominator, and deduplication. Check join cardinality and aggregate or deduplicate before a join that would inflate results. To select the latest row, include a deterministic tie-breaker in the window order. Use `LIMIT` to cap rows returned and use partition predicates to control scanning.
- Use the dialect and data types supported by the execution project. Check environment settings for Hive or Spark migrations, dates, complex types, and registered functions. [Registered functions](command-patterns.md#registered-functions)
- For unfamiliar MaxCompute syntax, function signatures, or partition constraints, use `kb search` to find relevant passages or `kb ask` to get a cited explanation. Verify the source and applicability before using the guidance in SQL. [Knowledge base usage](knowledge-and-mcp.md#look-up-product-guidance)
- Constrain scans with actual partition fields. Preserve confirmed `SET` statements and execution semantics such as `odps.sql.type.system.odps2` when needed. Set execution mode, type system, and schema for the query's scope.
- For drafting, deliver the SQL and assumptions that change its results. For cost or explanation, use the same SQL, project, and preceding `SET` statements. For execution, check the submission and result. [Queries and jobs](query-jobs.md)

For compilation errors such as `ODPS-0130071`, use the reported line and column to locate the field, type, aggregation, or signature. For full-scan rejection, add the actual partition predicate. Fix the specific failure using the project settings and the relevant SQL contract. [MaxCompute SELECT syntax](https://help.aliyun.com/zh/maxcompute/select-syntax)
