# RAM permissions for DataAgent chat

Grant only the permissions the selected workflow needs. `<account-id>` is the resource owner's account UID, not a RAM user ID.

## DataAgent chat

| Entry point | API | RAM action | Resource scope |
| --- | --- | --- | --- |
| `aliyun sls list-data-agents` | [ListDataAgents](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-listdataagents) | `log:ListDataAgents` | `*` |
| `chat.py send` when creating a thread | [CreateThread](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-createthread) | `log:CreateThread` | `*` |
| `aliyun sls get-thread-data` | [GetThreadData](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-getthreaddata) | `log:GetThreadData` | Thread ARN |
| `chat.py send/respond/reconnect`, `aliyun sls create-chat --action stop` | [CreateChat](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-createchat) | Not published separately | See the conversation policy below |

Thread ARN: `acs:log:<chat-region>:<account-id>:dataagent/<agent-name>/thread/<thread-id>`. Use `*` for `<thread-id>` when access to several threads under the selected DataAgent is needed.

For CreateChat, follow the ordinary-user policy in [Configure SLS DataAgent permissions](https://help.aliyun.com/zh/sls/configure-sls-dataagent-permissions); do not infer `log:CreateChat` from the API name. The scenario policy and the individual API references use different resource scopes, so the table above is not a validated complete least-privilege chat policy.

The caller's conversation permissions and the DataAgent's bound role authorize conversation access and underlying data access separately.

### Default DataAgent

The default DataAgent (`system-default`) uses the same `CreateThread`, `GetThreadData` and `CreateChat` entry points with `--name system-default`; `list-data-agents` is not used. Resolving a Context Model name to its UUID with `aliyun sls context-model list` needs `log:ListContextModels` on `*`.

The Thread ARN scope for `system-default` has not been validated; if a permission error is returned, use the reported action and resource.

## Permission errors

Use the failing operation and the reported action, resource and requestId, when available, to check the actual caller identity and grants. See [profile configuration](../profile-configuration.md) for CLI authentication.

- Chat data access fails: check the DataAgent's bound role.
- Distinguish invalid or expired credentials, unavailable services and missing resources from authorization failures. Do not switch identities or broaden grants to bypass an error.
