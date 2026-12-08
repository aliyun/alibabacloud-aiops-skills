# Tunnel file transfers

Use bounded `data sample` for previews and `data download` for an output file. Tunnel transfers target existing tables and supported primitive types. Verify table, column order, types, and full partition spec first.

## Validate and upload

Use `data upload` with the input `--file` and `--dry-run` for validation. Pass the full `--partition` for a partitioned table. Report `rows_found`, `rows_written`, and errors. Stop after validation when that is the requested outcome. CSV input has a header by default. Use `--has-header` or `--no-header` as appropriate and check delimiter, column mapping, and null marker for TSV or round-trips.

Upload only the confirmed input to the confirmed target and mode. Append is the default. `--overwrite` replaces the table or partition. `--create-partition` is a separate metadata write and a later transfer failure can leave an empty partition. If `remote_commit_state=unknown` or `UPLOAD_COMMIT_OUTCOME_UNKNOWN` is returned, inspect the target before trying again. Preserve row and column positions in errors and redact sensitive values.

## Download to a file

Use `data download` with `--output` and scope the read using `--partition`, `--columns`, and `--limit` as needed. For an existing path, use an authorized overwrite or a confirmed new path. Verify the file, `data.output_path`, `rows_written`, and `truncated`. Report the location, count, and truncation and show contents only as requested.
