# Windows Conventions

The `python3`, `printf` and heredoc forms in `SKILL.md` apply to macOS, Linux and Git Bash only.
On Windows CMD and PowerShell they must not be copied verbatim.

- Use the single-line `py scripts/aliyun_support.py ...` form; never build a multi-line command
  with a continuation character in CMD.
- Write non-ASCII input to a UTF-8 file first and pass `--input <file>` or
  `--content-file <file>`. `content.txt`, `reply.txt`, `evaluation.txt` and every JSON input must
  be UTF-8 and must never contain credentials.
- Preview, confirmation token and the write itself must reuse identical file bytes; a rewritten
  file invalidates the token.
- Never mix CMD `%USERPROFILE%`, PowerShell `$env:USERPROFILE` and Git Bash `$HOME` syntax inside
  one flow.
- When the current process cannot see `aliyun`, use
  `doctor.setupGuidance.fullPathFallbackByShell` for the matching shell, or let the customer set
  `ALIBABACLOUD_SUPPORT_CLI_PATH`. Do not reinstall the CLI for a PATH problem.
- If the customer cannot accept that ticket content briefly exists as a local file, fall back to
  Git Bash standard input or to the console instead of writing it.
