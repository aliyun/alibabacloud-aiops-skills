# Knowledge index

When to read: STAROps concepts, usage, limits, and API differences. Retrieve official public text as needed. For known operations, read the group directly without fetching everything.

Prerequisites: Python 3.9+ and public-site connectivity. No preflight checks, cloud credentials, CLI, plugins, checks.md, or profile/region.

| Usage | Purpose | When to use |
| --- | --- | --- |
| `fetch` | Compact section overview | Unclear source category |
| `fetch --query <KEYWORD>` | Search titles/descriptions/sections for links | Known topic, choosing text |
| `fetch --url <URL>` | Selected text | Exact official URL known |
| `fetch --full` | Full original index | Compact results insufficient |

For knowledge only, fetch and answer. For multi-step configuration, choose [Scenarios](../scenarios/index.md); use [SKILL group indexes](../../SKILL.md) for operations and [Practices](../practices/index.md) for examples.

## Official entry points

- STAROps index: <https://help.aliyun.com/zh/starops/llms.txt>
- Site index: <https://help.aliyun.com/zh/llms.txt>
- Core concepts: <https://help.aliyun.com/zh/starops/product-overview/core-concept.md>

## Choose material by question

For employee permission configuration or required roles, first read the two permission layers in [RAM permissions](../ram-policies.md): caller management permissions and the employee runtime role. Then use `knowledge fetch --url` to retrieve [Caller permissions](https://help.aliyun.com/zh/starops/user-guide/permission-configuration/) and [Employee permissions](https://help.aliyun.com/zh/starops/user-guide/digital-employee-permission-configuration). Explain the requirements from these public sources without cloud checks or permission changes.

For Mission channels/contactGroup/voice/credits/runImmediately, read [Notification differences](../missions/configuration.md#notification-differences) and fetch official UpdateMission/GetMission fields. User guides alone are insufficient. No cloud checks/business commands.

For recurring/daily/cron/timezone questions, read [Schedule prerequisites](../missions/plan.md#before-configuring-schedules), fetch APIs, and distinguish limits from actual execution.

## fetch

### Scope

Fetch official public material: compact index, keyword filtering, selected text, or full index.

### Steps

1. Use overview/keyword links, or fetch known URLs directly.
2. Retrieve text below, answer from it, and cite URLs.
3. Distinguish official text, account queries, and inference. State missing material.

#### Example

```bash
python3 scripts/starops.py knowledge fetch --query 'digital employee'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--query` | No | String | Nonempty keywords for default STAROps index only |
| `--full` | No | Switch | Full original index; incompatible with query; valueless |
| `--url` | No | HTTPS URL | Custom text URL; incompatible with query/full |
| `--refresh` | No | Switch | Skip valid cache; valueless |
| `--allow-stale` | No | Switch | Use old cache on network failure; state its time |
| `--json` | No | Switch | Emit the same result as JSON; takes no value |

See --help for current options. Public reads need no account and reject cloud scope.

### Results

Default RESULT_JSON or the same object with --json. Success status=ok/0; failure/input error 2. Includes url/content/fetched_at/cache, plus total_matches/shown/truncated for index queries. query shows at most 20 articles; do not claim complete search if truncated.


### Limits and failure handling

Cache: one hour under ~/.starops/manage/documents. Choose allow-stale by freshness needs; retain original timestamps and state age. Empty text, page shells, or oversized content remain failures.

Allowed public HTTPS sites only; never bypass access limits, guess URL suffixes, load the whole site by default, or maintain scheduled mirrors. Retrieval does not prove account capability.
