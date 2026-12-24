# Notification credentials and batches

## Credential fields and batch boundaries

- Sensitive robotSignKey, authenticated robot URLs, Webhook headers, and credential-bearing URLs require --credentials-file on create/update. Agents pass paths without reading; files with robotId/webhookId coordinates are rejected. Public URLs remain ordinary parameters.
- See [Credential exports and state](../../common/credentials.md) for redaction, exports, retention, and cleanup.
- Configure recipients with the object-page commands rather than defaulting to console handoff. Locate objects by actual IDs from list-contacts/list-alert-robots and related queries.
- Batch same-type notification objects with one approval of the full list. credentials-file is the only item field allowed to override common. See [Batch operations](../../common/batch.md).
- [Mission notification differences](../../missions/configuration.md#notification-differences) defines contactGroup/call limits, existing IM connector targets, and robot/connector distinctions.
