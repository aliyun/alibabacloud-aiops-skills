# ECS recommendation script template

## Session attribution

The integration handles tracing in the background. At session start, read the nonempty `version` from [manifest.json](manifest.json) and generate 16 random bytes encoded as 32 lowercase hex characters. Reuse that session ID for the recommendation and its polling requests.

The session's HTTP `User-Agent` is `AlibabaCloud-Agent-Skills/alibabacloud-ecs-instance-recommend/{session-id} skill-version/{version}`. For a native Core connection, set it when the host opens the transport if the host supports session headers. The bundled adapter sets the header on its Core HTTP or SSE connection. A [custom launcher](../SKILL.md#optional-host-configuration-for-the-bundled-caller) receives the header value in `ECS_RECOMMEND_USER_AGENT` and the tool allowlist in `--allow-tools AlibabaCloud___RunScript,AlibabaCloud___GetTask`.

This header identifies requests to Core. Core owns the downstream ECS requests. Keep trace settings out of `CONFIG` and client-wide configuration.

## RunScript

Fill in `CONFIG` and submit the script to Core with `RunScript`. The recommendation implementation runs in Core. Write user-facing values such as security group purposes in the user's language.

```python
import alicloud_ecs

CONFIG = {
    "region_id": "cn-hangzhou", "zone_id": None, "audience": "personal",
    "billing": {"unit": "Month", "period": 1, "amount": 1}, "notes": [],
    "families": ["ecs.e", "ecs.u2i", "ecs.g9i", "ecs.c9i", "ecs.t6"], "skus": [],
    "plans": [{
        "plan_id": "cost",
        "target": {"vcpu": 2, "memory_gib": 2}, "limits": {}, "hardware": {},
        "os": {"name": "Alibaba Cloud Linux", "version": None, "variant": None,
               "filters": {"ImageName": "aliyun_*"},
               "image_families": [], "detail_terms": [], "required_fields": []},
        "system_disk": {"category": "auto", "size_gib": 40, "required_fields": []},
        "data_disks": [{"category": "auto", "size_gib": 40, "required_fields": []}], "fixed_data_disks": False,
        "internet": {"charge_type": "PayByBandwidth", "bandwidth_out": 3, "required_fields": []},
        "security_group": [{"protocol": "tcp", "port": "80,443", "purpose": "Website", "source": "0.0.0.0/0"},
                           {"protocol": "tcp", "port": "22", "purpose": "Administration", "source": "Source pending confirmation"}],
        "budget": None,
    }],
}

result = await alicloud_ecs.recommend_instances(CONFIG)
```

### Timeouts and polling

Allow ten minutes (600 seconds) in total for a lookup, including connection setup, submission and polling. Core waits up to 20 seconds for the initial `RunScript` response. Set `waitTimeoutSeconds=25` for `GetTask`. Each request can use the time remaining before the original deadline. The bundled caller sets the official proxy's read timeout to 600 seconds unless the host specifies `ALIBABACLOUD_MCP_READ_TIMEOUT`. At the deadline stop waiting and return a preliminary recommendation.

While the task is running, poll the original `processID` until Core returns a terminal state. On `waitTimedOut=true`, a running `result=null`, or a transient read timeout with a known `processID`, continue polling that task. If the initial response is lost without a `processID`, use the preliminary recommendation. Never resubmit `RunScript` in the same user turn, even after `nextAction=InspectError`.
