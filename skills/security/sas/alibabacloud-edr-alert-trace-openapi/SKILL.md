---
name: alibabacloud-edr-alert-trace-openapi
description: Query an Alibaba Cloud Security Center EDR alert trace graph by EventId through the Sas QueryAlertTraceGraph OpenAPI. Decode QueryResult, connect returned nodes and edges, and explain evidence and query limits. Use for alert graph queries and response interpretation, not for endpoint response actions.
---

# Query an EDR alert trace graph

This skill reads the real-time graph associated with one Cloud Security Center EDR alert. It can also interpret a response file supplied by the user without making a cloud request. It performs no alert handling or endpoint response action.

## Choose the input

- If the user provides an OpenAPI response file, parse that file directly.
- If the user requests a live query, obtain the alert `EventId`, target region, service endpoint, and an already configured caller profile. `EventId` is a positive int64 alert ID. Preserve it as decimal text; it is not a graph vertex ID or incident group ID.
- Do not guess the account, region, endpoint, or alert ID. Do not request or print an AccessKey Secret. Confirm that the caller is entitled to the alert graph API and has an active EDR purchase or trial. The alert must belong to the calling account.

## Prerequisites

- The bundled offline parser uses Python 3 and only its standard library; it has no third-party package dependencies.
- A live query needs a configured Alibaba Cloud CLI profile and Python 3.10+ with the packages in [requirements.txt](scripts/requirements.txt). Install missing dependencies in a virtual environment with `python3 -m pip install -r scripts/requirements.txt`. No credential is needed to parse a supplied response file.
- Read the Skill version from [the manifest](references/manifest.json) before a live query. The versioned User-Agent described below is required for every cloud API call made with this Skill.

## Workflow

1. Decide whether to query the live API or parse a supplied response file. For a live query, collect the EventId, region, endpoint, and configured caller profile.
2. For a live query, generate a fresh session ID, set the versioned User-Agent, send the signed POP request described below, and save the complete JSON response. For a supplied file, keep the file as provided.
3. Decode `QueryResult` with the bundled parser and connect nodes and edges by their keys.
4. Explain the returned relationships with their evidence and limits. Report errors with the outer RequestId instead of treating them as empty graphs.

## Call the OpenAPI

For every live query use [query_alert_trace.py](scripts/query_alert_trace.py) from this Skill directory. Use a fresh private output directory. Substitute only the confirmed profile, region, endpoint and EventId. Region IDs must be 1–63 lowercase ASCII letters, digits or internal hyphens. Profile names must be 1–128 ASCII letters, digits, underscores, dots, @ signs or hyphens and start with a letter, digit or underscore. If a name is unsupported, stop and ask for a valid configured profile. Never silently switch identities.

```bash
python3 scripts/query_alert_trace.py --profile "$PROFILE" --region "$REGION" --endpoint "$SAS_ENDPOINT" --event-id "$EVENT_ID" --output response.json
```

The helper handles the session ID, official ACS3 signing and a single HTTPS POST. It uses system trust roots plus certifi, with hostname verification. For managed networks set SSL_CERT_FILE to an administrator-provided CA bundle before invocation. On TLS errors stop, report the verification failure and request a trusted CA update. Never disable verification, switch clients or retry automatically. If only RequestId was returned, report missing QueryResult and stop before decoding.

Use product `Sas`, API version `2018-12-03`, action `QueryAlertTraceGraph`, HTTPS POST, and the sole business parameter `EventId`. The caller's identity and request signature come from the configured client; do not send an `AliUid` business parameter. The minimum RAM action is `yundun-sas:QueryAlertTraceGraph`; see [RAM policy](references/ram-policies.md).

Set the signed POP client's endpoint to the service provider's hostname, with no scheme or path in the endpoint field. Select the configured caller profile and region, set the custom action and version above, and pass EventId as a decimal string. Save the complete JSON response as `response.json`. Do not suppress errors or retry authorization and parameter failures automatically.

For each Skill session, generate a new random 32-character lowercase hexadecimal session ID, for example with Python `secrets.token_hex(16)`. Read the non-empty `version` and `userAgent` declaration from `references/manifest.json`. Set the signed POP client's `User-Agent` header for **every** cloud API call to the manifest template `AlibabaCloud-Agent-Skills/alibabacloud-edr-alert-trace-openapi/0.1.0/{session-id}`, substituting the freshly generated session ID. Keep the version in the template equal to the manifest version when updating the Skill. Preserve the SDK's existing User-Agent tokens if it requires appending rather than replacing them. Do not reuse a session ID from a previous Skill session. Offline parsing makes no cloud call and needs no User-Agent.

The Alibaba Cloud CLI 3.3.18 plugin catalog does not include this action, so a plugin-mode command cannot currently be supplied. Use the bundled live helper. A response file can be decoded without a CLI or cloud credentials.

## Decode the response

1. Check that the request succeeded and that `QueryResult` exists. Retain the outer `RequestId` for diagnosis. An error or absent `QueryResult` is not an empty graph.
2. `QueryResult` is normally a JSON-encoded string. Decode the outer response once, then decode that field once. If the caller's SDK has already decoded it to an object, use the object as supplied. Do not strip backslashes with string replacement.
3. Require a graph object with `nodes` and `edges` arrays. An empty pair of arrays means this query returned no graph data; it says nothing by itself about the alert's risk.
4. Index nodes by their `key`. Connect edges by `source` → `target`, falling back to `from.key` → `to.key` when necessary. Do not join entities by PID, display name, array position, or a reconstructed key. Keep edges whose endpoint details were not returned.
5. Read current node and edge business attributes directly at the element's top level, such as `node.cmdline` or `edge.count`. Older saved responses may have a `properties` wrapper; follow the structure of the actual file instead of treating both shapes as current.

Use the bundled offline parser from this skill directory:

```bash
python3 scripts/read_response.py response.json
python3 scripts/read_response.py response.json --graph > graph.json
```

The default output summarizes `RequestId`, schema version, counts, node types, missing endpoint keys, and `queryCapabilities`. `--graph` emits the complete decoded graph; keep customer data in a controlled location and redact it before sharing.

For a minimal Python integration:

```python
import json

outer = json.loads(response_text)
if outer.get("Success") is False or "QueryResult" not in outer:
    raise ValueError((outer.get("Code"), outer.get("RequestId")))
value = outer["QueryResult"]
graph = json.loads(value) if isinstance(value, str) else value
if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not isinstance(graph.get("edges"), list):
    raise ValueError("Invalid graph response")
nodes = {node["key"]: node for node in graph["nodes"]}
for edge in graph["edges"]:
    source_key = edge.get("source") or (edge.get("from") or {}).get("key")
    target_key = edge.get("target") or (edge.get("to") or {}).get("key")
    source, target = nodes.get(source_key), nodes.get(target_key)
    # Missing endpoint details are a response boundary, not proof that the edge is false.
```

## Explain what the graph proves

- Start from `alertKey`. Cite the actual node keys and edge types for each important relationship. Treat `name` as a display value, not an identity key.
- Report missing endpoint details, `traceFanout`, and `queryCapabilities` when present. `total > shown` means the result omitted branches; `capped: false` does not prove the graph is complete. If edge time-window or ordering support is false, do not claim that returned edges were filtered or sorted by alert time.
- A command line containing an IP address does not prove a network connection. Separate returned edges and attributes from inferences.
- Return a concise result with EventId, outer RequestId, success or failure, node and edge counts, key relationships, direct evidence, and limits. If no EventId accompanied a response file, state that it was not provided.

## Handle failures

`InvalidParameter` calls for checking the EventId and request form. `AccessDenied` calls for checking caller authorization, API access, EDR entitlement, and account ownership. `EventNotFound` does not distinguish a nonexistent alert from an alert outside the caller's account. For timeout or service errors, retain RequestId, region, time, and EventId for support; do not report an empty graph.

Legacy action `QeuryAlertTraceGraph` remains a separate compatibility path. New integrations use `QueryAlertTraceGraph` and its matching RAM action. Verify current target-environment API availability before a live call.
