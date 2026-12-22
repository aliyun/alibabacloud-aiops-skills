# RAM policy for alert trace graph queries

The live query uses the read-only `yundun-sas:QueryAlertTraceGraph` action. Grant it to the caller only for the intended accounts and resources under the applicable product policy. The offline response parser requires no RAM permission.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["yundun-sas:QueryAlertTraceGraph"],
      "Resource": "*"
    }
  ]
}
```

This example only shows the action needed by the Skill. The caller also needs API access, an active EDR purchase or trial, and ownership of the requested alert. Apply any narrower resource scope supported by the target service.
