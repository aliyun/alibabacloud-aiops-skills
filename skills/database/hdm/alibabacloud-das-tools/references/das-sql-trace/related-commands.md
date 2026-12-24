# SQL Tracing Commands

Set `SKILL_DIR` to the absolute path of the installed package root. Bind application variables to the user-confirmed values; never infer or broaden the target scope. The helpers are read-only and do not use Alibaba Cloud APIs.

| Operation | Command |
|---|---|
| Show scanner options | `python3 "$SKILL_DIR/scripts/das-sql-trace/scan_project.py" --help` |
| Scan the application | `python3 "$SKILL_DIR/scripts/das-sql-trace/scan_project.py" "$APP_SCOPE" --format md` |
| Show Git ownership options | `python3 "$SKILL_DIR/scripts/das-sql-trace/git_owner.py" --help` |
| Look up line ownership | `python3 "$SKILL_DIR/scripts/das-sql-trace/git_owner.py" --repo "$APP_REPO" --by line "$TARGET"` |
| Look up file ownership | `python3 "$SKILL_DIR/scripts/das-sql-trace/git_owner.py" --repo "$APP_REPO" --by file "$TARGET"` |
| Verify the helper scripts | `python3 -B -m unittest discover -s "$SKILL_DIR/tests/das-sql-trace" -v` |

- The scanner supports `--format json` for structured output. Its limits, exclusions, and test scanning options are listed by `--help`.
- For Git line lookup, `TARGET` is a path relative to the application Git root followed by `:LINE` or `:START-END`. For file lookup, pass the relative path alone. Use `--targets-file` for a list of inputs. The owner helper outputs JSON by default or TSV with `--format tsv`.