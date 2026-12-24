#!/usr/bin/env python3
"""Find the last author for a line range or file to build a static owner map. Read-only.

Both Git blame and log use the repository's .mailmap to resolve author aliases.

Target formats:
  path                 Whole file: blame all lines with --by line, or use file history with --by file
  path:LINE            One line
  path:START-END       Line range (prefer the lines defining the SQL)

Exit codes: 0 all owners found; 1 Git failed; 2 invalid arguments;
3 one or more owners were not found (see note).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ZERO_SHA = "0" * 40
HEADER_RE = re.compile(r"^([0-9a-f]{40}) \d+ \d+")
TARGET_RE = re.compile(r"^(.*?)(?::(\d+)(?:-(\d+))?)?$")


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"Git command failed: git {' '.join(args)}")
    return result.stdout


def parse_target(raw: str) -> tuple[str, int | None, int | None]:
    m = TARGET_RE.match(raw.strip())
    path, start, end = m.group(1), m.group(2), m.group(3)
    if start is None:
        return path, None, None
    s = int(start)
    e = int(end) if end else s
    if s < 1 or e < s:
        raise ValueError(f"Invalid line range: {raw}")
    return path, s, e


def blame_commits(repo: Path, path: str, start: int | None, end: int | None, ignore_revs: str | None) -> dict:
    args = ["blame", "--porcelain", "-w", "-M"]
    if ignore_revs:
        args += ["--ignore-revs-file", ignore_revs]
    if start is not None:
        args += ["-L", f"{start},{end}"]
    commits: dict[str, dict] = {}
    current = None
    for line in git(repo, *args, "--", path).splitlines():
        m = HEADER_RE.match(line)
        if m:
            current = commits.setdefault(m.group(1), {"lines": 0})
            current["lines"] += 1
        elif current is not None and not line.startswith("\t"):
            key, _, value = line.partition(" ")
            if key in ("author", "author-mail", "author-time", "summary"):
                current.setdefault(key, value)
    for sha, info in commits.items():
        info["sha"] = sha
    return commits


def log_commits(repo: Path, path: str) -> list[dict]:
    out = git(repo, "log", "--follow", "-n", "200", "--format=%H%x09%aN%x09%aE%x09%at%x09%s", "--", path)
    commits = []
    for line in out.splitlines():
        sha, author, mail, ts, summary = (line.split("\t", 4) + [""] * 5)[:5]
        commits.append({"sha": sha, "author": author, "author-mail": f"<{mail}>", "author-time": ts, "summary": summary})
    return commits


def pick(commits: list[dict], exclude: re.Pattern | None) -> tuple[dict | None, str]:
    committed = [c for c in commits if c["sha"] != ZERO_SHA]
    if not committed:
        return None, "The range contains only uncommitted changes" if commits else "No commits found"
    allowed = [c for c in committed if not (exclude and exclude.search(f"{c.get('author', '')} {c.get('author-mail', '')}"))]
    if not allowed:
        return None, "All recent changes are by excluded authors; use --ignore-revs-file to skip them or set the owner manually"
    note = "Some uncommitted lines were ignored" if len(committed) < len(commits) else ""
    return max(allowed, key=lambda c: int(c.get("author-time") or 0)), note


def resolve(repo: Path, raw: str, by: str, ignore_revs: str | None, exclude: re.Pattern | None) -> dict:
    path, start, end = parse_target(raw)
    row = {"target": raw, "file": path, "start": start, "end": end,
           "author": None, "email": None, "time": None, "commit": None, "summary": None, "note": ""}
    try:
        if by == "line":
            commits = list(blame_commits(repo, path, start, end, ignore_revs).values())
        else:
            commits = log_commits(repo, path)
    except RuntimeError as exc:
        row["note"] = f"Git failed: {exc}"
        return row
    chosen, note = pick(commits, exclude)
    row["note"] = note
    if chosen:
        ts = int(chosen.get("author-time") or 0)
        row.update(
            author=chosen.get("author"),
            email=(chosen.get("author-mail") or "").strip("<>") or None,
            time=datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None,
            commit=chosen["sha"][:12],
            summary=chosen.get("summary"),
        )
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Find the last author for a line range or file (read-only).",
        epilog="Example: python3 git_owner.py --repo . src/dao/order.py:120-138 mapper/OrderMapper.xml:40-52",
    )
    parser.add_argument("targets", nargs="*", help="path, path:LINE, or path:START-END (paths relative to --repo)")
    parser.add_argument("--targets-file", help="Read targets from a file, one per line")
    parser.add_argument("--repo", default=".", help="Any directory inside the Git repository (default: current directory)")
    parser.add_argument("--by", choices=("line", "file"), default="line", help="line: use Git blame (default); file: use the most recent file commit")
    parser.add_argument("--ignore-revs-file", help="Ignore revisions such as bulk formatting commits (default: root .git-blame-ignore-revs if present)")
    parser.add_argument("--exclude-author", help="Regex to exclude authors by name and email, such as bot accounts")
    parser.add_argument("--format", choices=("json", "tsv"), default="json")
    args = parser.parse_args(argv)

    targets = list(args.targets)
    if args.targets_file:
        targets += [t for t in Path(args.targets_file).read_text(encoding="utf-8").splitlines() if t.strip()]
    if not targets:
        parser.error("At least one target is required")
    try:
        for t in targets:
            parse_target(t)
        exclude = re.compile(args.exclude_author) if args.exclude_author else None
    except (ValueError, re.error) as exc:
        print(f"Invalid arguments: {exc}", file=sys.stderr)
        return 2

    try:
        top = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").strip())
    except (RuntimeError, OSError) as exc:
        print(f"Not a usable Git repository: {exc}", file=sys.stderr)
        return 1
    ignore_revs = args.ignore_revs_file
    if ignore_revs is None and (top / ".git-blame-ignore-revs").is_file():
        ignore_revs = str(top / ".git-blame-ignore-revs")
    if args.by == "file":
        ignore_revs = None

    repo = Path(args.repo).resolve()
    rows = [resolve(repo, t, args.by, ignore_revs, exclude) for t in targets]
    if args.format == "json":
        print(json.dumps({"ignore_revs_file": ignore_revs, "results": rows}, ensure_ascii=False, indent=2))
    else:
        print("target\tauthor\temail\ttime\tcommit\tnote")
        for r in rows:
            print("\t".join(str(r[k] or "") for k in ("target", "author", "email", "time", "commit", "note")))
    return 0 if all(r["author"] for r in rows) else 3


if __name__ == "__main__":
    sys.exit(main())
