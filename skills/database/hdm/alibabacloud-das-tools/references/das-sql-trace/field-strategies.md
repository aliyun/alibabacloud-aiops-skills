# Field Strategies

For each selected field, offer only choices backed by evidence from the target project. Show sanitized examples, whether resolution is at runtime or implementation time, the evidence at the SQL exit, and the fallback. Do not use a runtime stack walk to recover source locations. Record an explicit missing-value policy.

## `app`

- Prefer an existing application or service identifier from deployment config, an environment variable, or the telemetry service name. Use the correct identifier for each deployable unit.
- A build artifact or package name is a simple static alternative, but may differ from the deployed name. A fixed label can follow the user's naming convention.
- Shared instrumentation libraries must read the application's identifier at runtime, not hard-code one application.

## `module`

| Choice | Evidence or caveat |
|---|---|
| Entry-point subproject, namespace, package, or directory segment | Identify the mapping during implementation and write the value at the entry point |
| Route prefix or group | Useful when the application groups routes by business area |
| Data-access package or directory | Describes data ownership, not necessarily the originating request |
| User mapping or fixed value | Useful if layout does not match business boundaries, or the application has one module |

Prefer deriving `module` and `action` from the same entry point. Document any split between request identity and data-access identity.

## `action`

- Use the route method and template for HTTP, not the raw URL. Raw URLs carry high-cardinality identifiers and can expose sensitive data. A sanitized label may look like `GET_/orders/_id_`.
- Prefer a stable handler, controller, RPC method, gateway action, OpenAPI `operationId`, or declared operation annotation when that is more useful than a route label.
- For protocols that multiplex operations over one endpoint, use the actual operation: MCP tool name, JSON-RPC method, GraphQL `operationName`, or gRPC method. Do not collapse them into the HTTP route.
- For background work, use the topic, consumer, job name, or CLI subcommand. A DAO method, statement ID, named query, user mapping, or omitted field can be a fallback when entry context is unavailable. The SQL exit must have the selected mapping key.

## `owner`

Options include last relevant Git author, a supplied table-to-owner mapping, repository ownership files such as CODEOWNERS or OWNERS, a module-to-owner mapping, or a confirmed constant.

**Git attribution:** Prefer the line range containing the SQL over whole-file history unless the user chooses otherwise. Confirm whether to use a name, email prefix, or employee ID, how to merge aliases using `.mailmap`, which bot or formatting commits to ignore using `--exclude-author` or `.git-blame-ignore-revs`, and how to handle former maintainers. Sample several paths first. If the choice reduces to one author or mostly reflects unrelated refactors, explain and offer a more reliable rule. Deliver the static mapping with regeneration instructions; ownership can drift. At runtime use a statement ID, DAO method, or another available static key. Do not run Git per query.

**Table ownership:** Confirm the input format and choose the mapped table for joins or writes: first matching table, write target, or primary table. Precompute for static SQL. For dynamic text, only use lightweight identifier extraction after `FROM`, `JOIN`, `INTO`, or `UPDATE` when appropriate, removing schema qualifiers and identifier quotes. If there is no reliable match, apply the confirmed fallback or omit the field.

## `traceId`

- Prefer existing trace or log context, such as OpenTelemetry, SkyWalking, Jaeger, B3, or application log metadata. Otherwise consider the entry-point request ID; generating one at the entry point and adding it to logs needs separate approval.
- If log and tracing IDs differ, compare availability across entry points and deployment environments, which ID appears in searchable logs, and which correlates across services. Use the one that meets the user's diagnostic need.
- Keep the original case so sanitized IDs still match logs. Treat placeholder values such as `unknown` as missing when the project uses them that way. A value with no letters or digits is missing under the baseline policy.
- Propagate across application execution boundaries only as approved. Changes to downstream service protocols are outside scope unless separately agreed.