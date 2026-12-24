# Access and invocation

## Scope

Read this page when the host first installs or connects this Skill. Verify cloud access, self-checks, and public material separately.

## Steps

- Script invocation paths (how `scripts/starops.py` relates to the Skill installation directory) are defined once in [SKILL.md](../../SKILL.md). Group documents do not repeat them.
  Resolve attachments and paths such as `--current-file`, `--changes-file`, `--credentials-file`, and `--token-file` from the current working directory.
  The state directory `~/.starops/manage` (sessions, cache, credential exports, artifacts) and official satellited directories `~/.satellited` and `/var/lib/satellited` follow service rules. See [Credentials and state directories](credentials.md).
- The host must read references on demand, execute Python commands, and create files for non-sensitive request data. This project needs Python 3.9 or later and the standard library only; cloud operations also need Alibaba Cloud CLI version >= 3.3.3 (check with `aliyun version`; if older, upgrade with `aliyun upgrade` or reinstall using the official setup script https://aliyuncli.alicdn.com/setup.sh) and the STAROps/CMS and STS plugins.
- Check initial setup in order, using the script path rules in SKILL.md: run `starops.py --help` to verify script access;
  then use `knowledge fetch --query '<KEYWORD>'` to verify public material retrieval (no account required);
  for cloud access, run `check --group resources` (scope can use the resolution chain in [Scope](scope.md)). After it passes and [scope confirmation](scope.md) is obtained, query a known employee.
  Verify public knowledge, cloud operations, and background waiting separately. Passing one does not verify the others.
- The platform supplies the distribution package. Preserve the relative locations of SKILL.md, scripts, and references when extracting, then run the self-checks above. tests and docs are excluded from distribution and runtime links.
- If other STAROps conversation or knowledge Skills are installed, follow the user's choice. Use this Skill for console resources and combined scenarios; avoid having two Skills modify the same object at once.

## Preflight checks

Before cloud operations (conversations, missions, resources, notifications, satellited install/bind), run one independent check: `python3 scripts/starops.py check --group <G>` (`--profile`/`--region` may be omitted and resolved through the chain).
Local satellited operations check only the local client and require no profile/region.
See [checks.md](../checks.md) for result interpretation and recheck rules.
Knowledge and best practices need no checks.
Business calls do not repeat the full preflight check automatically;
help and public material retrieval are not blocked by authentication or plugin checks.

## Results

Record actual results separately for script access, public material retrieval, cloud checks, and the specified object query.

## Limits and failure handling

If a self-check fails, follow that entry point's help. See [Scope](scope.md) for cloud confirmation requirements.
