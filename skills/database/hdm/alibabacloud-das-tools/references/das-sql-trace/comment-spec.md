# DAS SQL Comment Contract

Implement this contract in the target application's language. The marker is `/*das+{JSON}+das*/` in either position. Emit compact JSON, only the selected fields, and only string values, in key order `app, module, action, owner, traceId`. Confirm start or end placement before implementation. Never truncate the SQL that will execute.

- **Start:** write the comment followed by a space and the unchanged SQL. This can preserve the whole marker when a log keeps only a sufficiently long prefix.
- **End:** append the comment to the unchanged SQL, after any final semicolon. If the last line contains `--` or `#`, insert a newline first so the new comment is not swallowed. A truncated log can lose the marker. A conservative newline for a PostgreSQL `#` operator is harmless.
- Leave SQL unchanged when it already contains a DAS start marker and a subsequent end marker, regardless of position. Do not strip or move other comments.

## Value Sanitization

Allow only `A-Z a-z 0-9 . _ - /` by default. Trim each value, replace other characters with `_`, and limit the result to 128 characters. Treat an absent value or a result without letters or digits as missing. Omit missing values by default; emit an empty string only under the approved missing-value policy. Skip the comment when there are no fields to emit.

| Excluded characters | Reason |
|---|---|
| `*` | The pair `*/` can terminate the SQL comment early |
| Quotes, backticks, backslash, and newlines | JSON and driver quoting or escaping rules |
| `?`, `%`, `:`, `$`, `@` | Can be interpreted as bind placeholders, including `%s`, `:name`, and `$1` |
| Braces, `#`, whitespace, and control characters | Driver escapes, line comments, or inconsistent SQL parsing |
| Non-ASCII characters | A connection character set mismatch can corrupt metadata |

The fixed JSON punctuation is part of the contract; verify compatibility with the actual driver. If the user explicitly needs non-ASCII labels, confirm a compatible connection encoding such as `utf8mb4` and allow only approved Unicode letters in addition to the baseline characters. Never remove the restriction on SQL comment delimiters or placeholder characters.

## Pseudocode

```text
ORDER = [app, module, action, owner, traceId]  # Keep selected fields only.
START = "/*das+"
END = "+das*/"
TARGET = SELECT INSERT UPDATE DELETE REPLACE MERGE WITH  # Confirm scope first.

sanitize(value):
    if value is null: return null
    clean = replace characters outside the allowlist in trim(toString(value)) with "_"
    clean = first 128 characters of clean
    return clean if it contains a letter or digit, otherwise null

buildComment(context):
    fields = empty ordered map
    for each selected key in ORDER:
        clean = sanitize(context[key])
        if clean is not null: fields[key] = clean
        else if the confirmed policy uses empty strings: fields[key] = ""
    if fields is empty: return null
    return START + compact JSON string of fields in order + END

addTrace(sql):
    try:
        if tracing is off or sql is empty or blank: return sql
        if sql contains START followed by END: return sql
        key = first uppercase keyword after leading whitespace, opening parentheses, and block comments
        if sql after that prefix starts with "{": return sql  # Driver escape calls.
        if key is outside confirmed TARGET: return sql
        if key is SELECT and no standalone FROM exists and skip-no-FROM is enabled: return sql
        comment = buildComment(runtime context and static mappings)
        if comment is null: return sql
        if position is start: return comment + " " + sql
        if position is not end: return sql
        suffix = newline if the final line contains "--" or "#", otherwise empty
        return sql + suffix + comment
    on failure:
        return sql
```

Use a one-time warning on failure. Keep the hot path to string operations and cached reads. For a structured query, rewrite only its SQL text field and keep bindings and all other fields intact. Pass through unknown shapes. For multi-statement text, put one comment on the whole text, do not split it, and report that individual statement logs might not carry the marker.

## Carriers and Other Instrumentation

- Instrument the SQL before encoding it in a subprocess argument, JSON body, or HTTP request. Use an argument vector or standard serializers rather than hand-built quoting. If a shell is required, use the language's standard escaping utilities.
- Respect command or gateway validation: use an approved point that accepts the final comment. Preserve the original text for exact-match recording and replay, or document the limitation. Verify that proxies and gateways accept and preserve the comment in an authorized test.
- Leave APM, ORM, and proxy comments intact. Verify the final order at the database. Move the hook closer to the driver or obtain acceptance if another component changes the requested placement.

## Edge Cases to Verify

Tests for both positions should establish the following:

| Input or condition | Expected result |
|---|---|
| `SELECT id FROM t WHERE id = ?` | Original SQL and bind slots unchanged; one comment at the selected position |
| SQL ending in `;` | Leading case prepends; trailing case appends after the semicolon |
| Final line contains `-- note` or `# note` | Trailing case inserts a newline before the DAS comment |
| An existing DAS marker at either end; two interceptors; placement changes | Return the already tagged text byte-for-byte; no duplicate or move |
| Value contains an SQL comment terminator, placeholder characters, quotes, backslashes, or newlines | Disallowed characters become `_`; the value cannot terminate the comment and JSON remains valid |
| Value contains only disallowed non-ASCII characters, ASCII policy selected | Treat as missing |
| A 300-character value | Limit to 128 characters |
| No output fields | Return the original SQL, not an empty JSON comment |
| `COMMIT`, `SET NAMES utf8mb4`, or `{call p(?)}` | Return original text under the recommended statement policy |
| `SELECT 1` or a session function with no FROM | Return original text when skip-no-FROM is enabled |
| Multiline SELECT with FROM on the next line | Instrument normally |
| Leading whitespace, existing hints, parenthesized SQL, or a supported `WITH` statement | Preserve original text, adding only the DAS marker |
| Failure reading context or tracing is off | Return original text |
| Log copy keeps only the first 1,000 characters of a statement longer than 10,000 characters | A fully contained leading marker survives; trailing marker is lost; executed SQL is untruncated |
| Foreign comment | Preserve it in both positions |
| Multiple statements in one SQL text | One comment on the whole text; no splitting |