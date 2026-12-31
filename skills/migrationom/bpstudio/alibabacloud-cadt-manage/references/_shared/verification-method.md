# Verification Method Per Branch

After each branch step completes (or polls to terminal state), verify with these commands.

| Branch | Stage | Verification command |
|---|---|---|
| A | After list | — (output is the result) |
| A | After template detail | — |
| B | After create | `aliyun bpstudio get-application --application-id <id> --user-agent "..."` |
| B | After validate | Same; check `.Data.Status == "Verified_Success"` |
| B | After valuate | Same; check valuation reaches a successful terminal state; extract `.Data.PriceList[]` |
| B | After deploy | Same; check `.Data.Status == "Deployed_Success"` |
| C | After any query | — (output is the result) |
| D | After ReConfig | `aliyun bpstudio get-application --application-id <id> --user-agent "..."` → follow the branch D target terminal state in `application-states.md` |
| E | After submit | `aliyun bpstudio get-application --application-id <id> --user-agent "..."` → verify the modify submission reaches the expected terminal state |
| E | After price query | `aliyun bpstudio get-result-4-query-instance-price-4-modify --application-id <id> --task-id <tid> --user-agent "..."` |
| F | After sync | — (output includes result) |
| F | After async | `aliyun bpstudio get-execute-operation-result --operation-id <id> --user-agent "..."` |
| G | Release / Delete (FORBIDDEN) | This skill does not execute release/delete, so there is no terminal state to verify. Use only the read-only `aliyun bpstudio get-application --application-id <id> --user-agent "..."` to show impact, then guide the user to complete it by hand in the CADT console at https://bpstudio.console.aliyun.com |
| I | After change | Verify via `aliyun bpstudio get-application --application-id <id> --user-agent "..."` → check resource group field |
| K | After task | `aliyun bpstudio get-task --task-id <id> --user-agent "..."` |

## JSON field extraction (platform-agnostic)

The commands below show which JSON fields to extract. Use your platform's native JSON parser (jq on Linux/macOS, ConvertFrom-Json on PowerShell, etc.). The `| jq` pipe is shown as a reference — adapt to your environment.

```
# Application status — extract field: .Data.Status
aliyun bpstudio get-application --application-id <id> --user-agent "..."

# Price list — extract field: .Data.PriceList[]
aliyun bpstudio get-application --application-id <id> --user-agent "..."
```
