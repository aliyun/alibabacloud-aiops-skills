# Remote semantic packages

`semantic` manages account-scoped, versioned remote semantic packages. `meta semantic` works with local table annotations.

## Find and read a version

Use `semantic list` to discover the exact name and `--page-token` with `nextPageToken` to continue listing. By default the CLI discovers the main-account namespace from the authenticated identity. Check `data.identity.semantic_namespace` from `auth whoami`. If it remains unavailable, use an independently verified main-account ID for `--namespace` or report the missing scope. Use `semantic get` with the desired `--source`. `--revision` applies to `PUBLISHED`. Check downstream access when reading a historical revision.

## Review and publish a draft

Use `semantic export` with `--output` to save the draft locally. Edit `object` and `content` and keep identity, source, revision, and valid table references. Omission preserves a content section. An explicit empty collection clears it. Use the manifest to check the data scope when creating a package.

Use standalone `maxc` for semantic mutations that require `--yes`. Alibaba Cloud CLI 3.4.11 consumes that flag before forwarding arguments to `maxc`. Before switching entry points, verify the same identity, namespace, and approved target in the standalone CLI. [Install standalone MaxC](setup-install.md).

Use `semantic diff` with `--file` to compare the local draft with remote state and retrieve `planDigest`. With authorization for that exact plan, run `semantic apply` using the same file, `--plan-digest`, and `--yes`, then verify the returned draft revision. On conflict, export and diff again. Account metadata and data scope may be updated concurrently.

Before publishing, verify the data scope, metrics, joins, SQL, and trusted query evidence. Obtain authorization for the reviewed draft. Use `semantic publish` with the exact name, `--expected-spec-id`, `--expected-revision`, and `--yes`, then verify the published version. For authorized deletion, supply the original `--expected-spec-id` and `--yes`. After `SEMANTIC_WRITE_UNCERTAIN`, reconcile the object and version history before retrying.
