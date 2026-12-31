# Error Handling

BPStudio CLI commands return JSON on stdout for success and error cases.

## CLI output contract

- On success: JSON with the API's normal response body.
- On error: JSON with `Code`, `Message`, `HttpStatus`, and optionally
  `Data` / `Errors[]`.

## Error detection

BPStudio CLI returns error info as JSON fields in the response. To detect errors, parse the JSON output and check:
- If `HttpStatus` is present and not `200` → error
- If `Code` is present with a non-empty value (e.g. `InvalidAccessKeyId.NotFound`) → error
- If `Message` is present → error detail

No shell-specific syntax is required — use whatever JSON parser is available on your platform. Below are the key fields to extract:

## Rules

1. **Never truncate** `Code`, `Message`, `HttpStatus`, `resource_errors`,
   `Data`. Pass them through to the user unchanged.
2. **Do not auto-retry** destructive writes on any error or timeout — ask the
   user.
3. Retries for transient read failures (e.g. `ServiceUnavailable` during
   polling) are acceptable — see `polling-guidance.md`.
4. When the polling times out, show the last known status and resume command
   (see `application-states.md`).
5. `Partially_Deployed_Success` is not a pure failure — it means some
   resources failed. Inspect `snapshot.resource_errors[]` and offer branch D
   (recover) to the user.

## Common error codes

| Error code | Branch | Hint |
|---|---|---|
| `InvalidAccessKeyId.NotFound` / `SignatureDoesNotMatch` | all | Check `aliyun configure list` (`credential-flow.md`). |
| `NoPermission` / `Forbidden.RAM` | all | Add the specific missing Action(s) per `ram-policies.md` (user-managed in the RAM console). |
| `InvalidTemplateId.NotFound` | A/B/D | Re-list via branch A. |
| `DuplicateApplicationName` | B | Ask user for another name. |
| `InvalidVariables` | B/D | Keys must be `${}` wrapped. |
| `ApplicationNotReleased` | G | Release/delete are forbidden operations — guide the user to the CADT console to first "Release Application" then "Delete Application" (this skill does not execute them). |
| `InvalidResourceGroupId` | I | Verify RAM resource group id. |
