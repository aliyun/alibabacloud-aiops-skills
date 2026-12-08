# Select actual partitions

Reuse the full partition spec when the user supplied it. Use `meta latest-partition` to find the highest partition and `meta partitions` to list candidates. A partition preview in `meta describe` is only a sample.

- To assess freshness or expected delivery, combine `meta freshness` with the business window. The highest partition establishes ordering only.
- Keep all verified keys and values of a multi-level spec and pass it unchanged to `--partition`. In SQL, filter actual partition columns using equality or a range. Verify encoding and bounds when physical partition values differ from the requested date window.
- Partition values can have gaps. Enumerate existing entries before selecting the most recent set. For date filters, use the requested time window. Discover partitions through metadata to avoid a full table scan.
- When `--partition` is missing, identify the required keys and an applicable discovery command. For static diagnosis, give conditional guidance. For a multi-partition read, estimate the covered scope and scan cost.
