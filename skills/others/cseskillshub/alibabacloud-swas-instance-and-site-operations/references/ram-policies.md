# RAM Policy List (exact actions this package calls, no wildcards)

> Product CLI name is `swas-open`; the RAM action prefix is also `swas-open:`
> (verified against the official metadata ramActions field).
> This package is **strictly read-only**: only auto-read permissions are listed.
> No write permission is declared or requested.

| RAM action | Operation type | Auth level | Tier in this package |
|---|---|---|---|
| `swas-open:DescribeCloudAssistantStatus` | read | resource | auto-read |
| `swas-open:DescribeInstancePasswordsSetting` | read | resource | auto-read |
| `swas-open:DescribeInvocationResult` | read | resource | auto-read |
| `swas-open:DescribeInvocations` | read | resource | auto-read |
| `swas-open:DescribeMonitorData` | write | resource | auto-read |
| `swas-open:ListCustomImages` | write | resource | auto-read |
| `swas-open:ListDisks` | read | resource | auto-read |
| `swas-open:ListFirewallRules` | read | resource | auto-read |
| `swas-open:ListImages` | read | operate | auto-read |
| `swas-open:ListInstancePlansModification` | read | resource | auto-read |
| `swas-open:ListInstances` | read | resource | auto-read |
| `swas-open:ListPlans` | read | not-registered (verify) | auto-read |
| `swas-open:ListSnapshots` | read | resource | auto-read |
| `sts:GetCallerIdentity` | read | - | auto-read (credential gate) |

> Note: the official metadata classifies some read-verb operations as write-type
> (DescribeMonitorData, ListCustomImages, DescribeInstancePasswordsSetting,
> DescribeInstanceVncUrl, DescribeInstanceKeyPair, DescribeSecurityAgentStatus,
> DescribeCloudMonitorAgentStatuses). Their RAM permission level follows the official
> operationType, not the verb. ListPlans has no registered ram_action/authLevel in the
> metadata; the action name above is derived and must be verified before relying on it.

## Permissions deliberately NOT requested

- No wildcard action is requested; every action is listed individually above.
- No write, change, or command-execution action is requested or executed by this package.
- Cross-product permissions (ECS, DNS, Security Center, billing console) are not
  declared as SWAS permissions; those intents are handed off by ownership.

## Cross-product read permission

| RAM action | Operation type | Auth level | Tier |
|---|---|---|---|
| `alidns:DescribeDomainRecords` | read | domain | cross-read (DNS record check) |
