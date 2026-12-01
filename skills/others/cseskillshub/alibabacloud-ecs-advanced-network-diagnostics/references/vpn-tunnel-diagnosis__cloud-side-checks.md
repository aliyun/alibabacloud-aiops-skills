# The cloud-side aggregation pass

One run of the entry point performs three queries per instance and prints them as a single body
of evidence. The point is to answer the questions a human would otherwise ask one at a time, and
to be explicit about which questions the cloud cannot answer.

## Query order and why

| Step | Action | What it settles | What it cannot settle |
| --- | --- | --- | --- |
| 1 | `DescribeInstances` | Running or not, addresses actually bound, network class, elastic address present, security group identifiers, operating system type, outbound bandwidth allowance | Whether any rule admits the tunnel port, whether the tunnel daemon runs, whether the guest firewall forwards it |
| 2 | `DescribeInstancesFullStatus` | Health status, scheduled system events pending against the instance | Anything about a user-space tunnel process |
| 3 | `DescribeCloudAssistantStatus` | Whether the in-guest channel is reachable, so whether a state reading can be obtained at all | Whether the tunnel itself is healthy |

Region scope is whatever `--region-id` says; it is never inferred from the instance id. If an id
does not match, the honest reading is a scope mismatch (wrong region, wrong account, or a resource
that is not an ECS instance), and the report says exactly that.

## How each reading is used

- **Not running** ends the tunnel investigation for that instance: no endpoint is serving. Report
  the state, do not proceed to guest readings, and do not raise or restart anything.
- **No public or elastic address** while the peer is on the public internet means the client is
  reaching for something the instance does not have. Report the addresses that are present.
- **Scheduled event pending** gives a concrete maintenance window for the interruption; quote the
  event type and the not-before time as returned, and hand over if the window needs changing.
- **Security group identifiers** are reported as identifiers only. Rule contents are a named gap,
  so the guidance is always "confirm that the tunnel port and protocol are admitted from the
  peer's real source address", never a claimed rule match.
- **Agent unreachable** means in-guest readings must come from the customer or the handling
  engineer as pasted output. The report degrades and names the missing reading.
- **Everything normal on all three** excludes the cloud-side causes listed in the report's
  exclusions section. It does not close the case, and the report states that in plain words.

## Known field-shape tolerance

The parser walks the response structures defensively: single-element wrappers may arrive as an
object or as a list, and a missing key yields "unknown" rather than a guessed value. Fields that
cannot be read are reported as absent. A successful call is never treated as a matched record, and
an empty record set is reported as an empty set rather than as "no problem".

## Output

Findings, exclusions, gaps, and a `STATUS` of `OK`, `DEGRADED` or `BLOCKED` with a single
`NEXT_ACTION`. See the Output contract section of `../SKILL.md`.
