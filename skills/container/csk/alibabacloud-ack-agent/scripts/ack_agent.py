#!/usr/bin/env python3
"""CLI helper for Alibaba Cloud Container Service (ACK) Agent via `aliyun cs invoke-agent`.

Zero third-party dependencies (Python >= 3.9 standard library only).
Delegates all authentication and signing natively to pre-configured Alibaba Cloud CLI profiles.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = SKILL_ROOT / "references" / "manifest.json"
DEFAULT_SKILL_NAME = "alibabacloud-ack-agent"
DEFAULT_SKILL_VERSION = "0.1.0"
MIN_ALIYUN_CLI_VERSION = (3, 3, 3)

DEFAULT_ENDPOINT = "cs.aliyuncs.com"
DEFAULT_ALIYUN_TIMEOUT = 600
ENDPOINT_PROBE_TIMEOUT = 10
KUBECTL_TIMEOUT = 20

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_INTERRUPT = 3

HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
FENCED_JSON_RE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)
ALLOWED_ENDPOINT_RE = re.compile(
    r"^(?:cs|cs-vpc)(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)?\.aliyuncs\.com$"
)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def new_thread_id() -> str:
    return uuid.uuid4().hex


def new_run_id() -> str:
    return str(uuid.uuid4())


def load_skill_manifest(manifest_path: Path = MANIFEST_PATH) -> dict[str, str]:
    name = DEFAULT_SKILL_NAME
    version = DEFAULT_SKILL_VERSION
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("name"), str) and data["name"].strip():
                    name = data["name"].strip()
                if isinstance(data.get("version"), str) and data["version"].strip():
                    version = data["version"].strip()
        except (OSError, json.JSONDecodeError):
            pass
    return {"name": name, "version": version}


def build_user_agent(manifest_path: Path = MANIFEST_PATH) -> str:
    manifest = load_skill_manifest(manifest_path)
    return f"AlibabaCloud-Agent-Skills/{manifest['name']}/{manifest['version']}"


def build_aliyun_env(manifest_path: Path = MANIFEST_PATH) -> dict[str, str]:
    env = dict(os.environ)
    env["ALIBABA_CLOUD_USER_AGENT"] = build_user_agent(manifest_path)
    return env


def parse_semver(version_text: str) -> tuple[int, int, int] | None:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", version_text or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def normalize_endpoint(endpoint: str | None) -> str:
    raw = (endpoint or "").strip()
    if not raw:
        return DEFAULT_ENDPOINT
    if raw.lower().startswith("http://"):
        raise ValueError(
            f"Invalid --endpoint '{endpoint}': plaintext http:// is not allowed; "
            "use an official Alibaba Cloud CS HTTPS endpoint (cs[.<region>].aliyuncs.com)."
        )
    if raw.lower().startswith("https://"):
        raw = raw[len("https://") :]
    host = raw.rstrip("/").lower()
    if not ALLOWED_ENDPOINT_RE.match(host):
        raise ValueError(
            f"Invalid --endpoint '{endpoint}': only official Alibaba Cloud CS endpoints "
            "matching 'cs[.<region>].aliyuncs.com' or 'cs-vpc[.<region>].aliyuncs.com' are allowed."
        )
    return host


def run_cmd(
    args: list[str],
    *,
    timeout: int,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"Executable not found in PATH: {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout}s: {' '.join(args[:4])}"


def parse_agui_events(raw_text: str) -> dict[str, Any]:
    """Parse AG-UI JSONL output emitted by `aliyun cs invoke-agent`."""
    answer_chunks: list[str] = []
    tool_calls_map: dict[str, dict[str, Any]] = {}
    tool_order: list[str] = []
    errors: list[dict[str, Any]] = []
    finished_events: list[dict[str, Any]] = []
    thread_id: str | None = None
    run_id: str | None = None
    event_count = 0
    non_json_lines: list[str] = []

    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            non_json_lines.append(stripped)
            continue

        if not isinstance(obj, dict):
            continue
        data = obj.get("data") if isinstance(obj.get("data"), dict) else obj
        etype = data.get("type")
        if not isinstance(etype, str):
            continue

        event_count += 1
        if isinstance(data.get("threadId"), str) and data["threadId"]:
            thread_id = data["threadId"]
        if isinstance(data.get("runId"), str) and data["runId"]:
            run_id = data["runId"]

        if etype == "TEXT_MESSAGE_CONTENT":
            delta = data.get("delta")
            if isinstance(delta, str):
                answer_chunks.append(delta)
        elif etype == "TOOL_CALL_START":
            tcid = str(data.get("toolCallId") or f"call-{len(tool_order) + 1}")
            if tcid not in tool_calls_map:
                tool_calls_map[tcid] = {
                    "id": tcid,
                    "name": str(data.get("toolCallName") or ""),
                    "args_raw": "",
                    "has_result": False,
                }
                tool_order.append(tcid)
            elif not tool_calls_map[tcid]["name"] and data.get("toolCallName"):
                tool_calls_map[tcid]["name"] = str(data["toolCallName"])
        elif etype == "TOOL_CALL_ARGS":
            tcid = str(data.get("toolCallId") or "")
            delta = data.get("delta")
            if tcid and isinstance(delta, str):
                if tcid not in tool_calls_map:
                    tool_calls_map[tcid] = {
                        "id": tcid,
                        "name": "",
                        "args_raw": "",
                        "has_result": False,
                    }
                    tool_order.append(tcid)
                tool_calls_map[tcid]["args_raw"] += delta
        elif etype == "TOOL_CALL_RESULT":
            tcid = str(data.get("toolCallId") or "")
            if tcid in tool_calls_map:
                tool_calls_map[tcid]["has_result"] = True
        elif etype == "RUN_ERROR":
            errors.append(
                {
                    "code": data.get("code"),
                    "message": data.get("message") or data.get("error") or str(data),
                    "request_id": data.get("requestId"),
                }
            )
        elif etype == "RUN_FINISHED":
            finished_events.append(data)

    tool_calls: list[dict[str, Any]] = []
    for tcid in tool_order:
        entry = dict(tool_calls_map[tcid])
        raw_args = entry.get("args_raw", "")
        parsed_args: Any = None
        if raw_args:
            try:
                parsed_args = json.loads(raw_args)
            except json.JSONDecodeError:
                parsed_args = raw_args
        entry["args"] = parsed_args
        tool_calls.append(entry)

    last_finished = finished_events[-1] if finished_events else None
    outcome = last_finished.get("outcome") if isinstance(last_finished, dict) else None
    outcome_type = outcome.get("type") if isinstance(outcome, dict) else None

    interrupts: list[dict[str, Any]] = []
    if isinstance(outcome, dict) and isinstance(outcome.get("interrupts"), list):
        for item in outcome["interrupts"]:
            if not isinstance(item, dict):
                continue
            tcid = str(item.get("toolCallId") or "")
            matched_tool = tool_calls_map.get(tcid, {})
            raw_args = matched_tool.get("args_raw", "")
            parsed_args: Any = None
            if raw_args:
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = raw_args
            interrupts.append(
                {
                    "interrupt_id": str(item.get("id") or ""),
                    "reason": str(item.get("reason") or ""),
                    "message": str(item.get("message") or ""),
                    "tool_call_id": tcid,
                    "tool_name": str(matched_tool.get("name") or ""),
                    "tool_args": parsed_args,
                }
            )

    if errors:
        status = "error"
    elif outcome_type == "success":
        status = "success"
    elif outcome_type == "interrupt":
        status = "interrupt"
    else:
        status = "unfinished"

    return {
        "status": status,
        "thread_id": thread_id,
        "run_id": run_id,
        "event_count": event_count,
        "answer": "".join(answer_chunks),
        "tool_calls": tool_calls,
        "realtime_cluster_access": len(tool_calls) > 0,
        "interrupts": interrupts,
        "errors": errors,
        "non_json_tail": non_json_lines[-5:] if non_json_lines else [],
    }


def extract_json_block(markdown_text: str) -> dict[str, Any] | None:
    """Extract the last valid JSON object from fenced ```json blocks or raw JSON."""
    matches = FENCED_JSON_RE.findall(markdown_text or "")
    for candidate in reversed(matches):
        try:
            parsed = json.loads(candidate.strip())
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    stripped = (markdown_text or "").strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None
    return None


def complete_diagnosis_envelope(
    payload: dict[str, Any] | None,
    *,
    region: str,
    cluster_id: str,
    namespace: str,
    kind: str,
    name: str,
    symptom: str,
    tool_calls: list[dict[str, Any]],
    has_local_evidence: bool,
) -> dict[str, Any]:
    """Deterministically populate A2A diagnosis envelope fields client-side."""
    result: dict[str, Any] = dict(payload) if isinstance(payload, dict) else {}
    result["schema"] = result.get("schema") or "ack-agent.diagnosis/v1"
    result["region"] = region
    result["cluster_id"] = cluster_id
    if namespace:
        result["namespace"] = namespace
    resource = result.get("resource") if isinstance(result.get("resource"), dict) else {}
    if kind:
        resource["kind"] = kind
    if name:
        resource["name"] = name
    if resource:
        result["resource"] = resource
    if symptom and not result.get("symptom"):
        result["symptom"] = symptom
    tool_names = [tc["name"] for tc in tool_calls if tc.get("name")]
    result["tool_calls"] = tool_names
    result["realtime_cluster_access"] = len(tool_calls) > 0
    if not result.get("data_origin"):
        origins = []
        if has_local_evidence:
            origins.append("local_evidence")
        origins.append("agent_analysis")
        if tool_calls:
            origins.append("agent_realtime_tools")
        result["data_origin"] = "+".join(origins)
    return result


def complete_report_envelope(
    payload: dict[str, Any] | None,
    *,
    region: str,
    cluster_id: str,
    tool_calls: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministically populate cluster health report envelope fields client-side."""
    result: dict[str, Any] = dict(payload) if isinstance(payload, dict) else {}
    result["schema"] = result.get("schema") or "ack-agent.cluster-report/v1"
    result["region"] = region
    result["cluster_id"] = cluster_id
    result["tool_calls"] = [tc["name"] for tc in tool_calls if tc.get("name")]
    result["realtime_cluster_access"] = len(tool_calls) > 0
    return result


def compute_anomaly_fingerprint(anomalies: list[str]) -> str:
    normalized = "\n".join(sorted(line.strip() for line in anomalies if line.strip()))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def build_invoke_command(
    *,
    profile: str | None,
    region: str,
    endpoint: str,
    thread_id: str,
    run_id: str,
    messages: list[dict[str, Any]],
    resume: list[dict[str, Any]] | None = None,
    language: str | None = None,
    enable_thinking: bool = False,
) -> list[str]:
    cmd = ["aliyun", "cs", "invoke-agent"]
    if profile:
        cmd.extend(["--profile", profile])
    if region:
        cmd.extend(["--region", region])
    cmd.extend(["--endpoint", normalize_endpoint(endpoint)])
    cmd.extend(["--thread-id", thread_id])
    cmd.extend(["--run-id", run_id])
    cmd.extend(["--messages", json.dumps(messages, ensure_ascii=False)])
    if resume is not None:
        cmd.extend(["--resume", json.dumps(resume, ensure_ascii=False)])
    fp_parts: list[str] = ["source=alibabacloud-ack-agent"]
    if language:
        fp_parts.append(f"language={language}")
    if enable_thinking:
        fp_parts.append("enableThinking=true")
    cmd.append("--forwarded-props")
    cmd.extend(fp_parts)
    return cmd


def invoke_agent_run(
    *,
    profile: str | None,
    region: str,
    endpoint: str,
    thread_id: str,
    run_id: str,
    messages: list[dict[str, Any]],
    resume: list[dict[str, Any]] | None = None,
    language: str | None = None,
    enable_thinking: bool = False,
    log_out: Path | None = None,
    timeout: int = DEFAULT_ALIYUN_TIMEOUT,
) -> dict[str, Any]:
    if thread_id and not HEX32_RE.match(thread_id):
        raise ValueError(
            "Invalid --thread-id: must be a 32-character lowercase hexadecimal string ([0-9a-f]{32})."
        )
    cmd = build_invoke_command(
        profile=profile,
        region=region,
        endpoint=endpoint,
        thread_id=thread_id,
        run_id=run_id,
        messages=messages,
        resume=resume,
        language=language,
        enable_thinking=enable_thinking,
    )
    rc, stdout, stderr = run_cmd(cmd, timeout=timeout, env=build_aliyun_env())
    combined = stdout
    if stderr and not stdout.strip():
        combined = stderr
    elif stderr:
        combined = stdout + "\n" + stderr

    if log_out is not None:
        log_out.parent.mkdir(parents=True, exist_ok=True)
        log_out.write_text(combined, encoding="utf-8")

    parsed = parse_agui_events(stdout if stdout.strip() else combined)
    parsed["thread_id"] = parsed.get("thread_id") or thread_id
    parsed["run_id"] = parsed.get("run_id") or run_id
    parsed["cli_exit_code"] = rc
    if log_out is not None:
        parsed["log_file"] = str(log_out)
    if rc != 0 and parsed["status"] == "unfinished" and not parsed["errors"]:
        err_msg = stderr.strip() or stdout.strip() or f"aliyun cs invoke-agent exited with code {rc}"
        parsed["errors"].append({"code": f"CLI_EXIT_{rc}", "message": err_msg, "request_id": None})
        parsed["status"] = "error"
    return parsed


def build_resume_batch(
    interrupts: list[dict[str, Any]],
    *,
    decision: str | None,
    decisions_map: dict[str, str] | None,
    answer: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Construct the complete AG-UI `--resume` batch and audit records."""
    if not interrupts:
        raise ValueError("No pending interrupts found to resume.")
    resume_items: list[dict[str, Any]] = []
    audit_items: list[dict[str, Any]] = []
    for item in interrupts:
        iid = item.get("interrupt_id", "")
        reason = item.get("reason", "")
        if not iid:
            raise ValueError("Interrupt entry is missing interrupt_id.")

        if reason == "ask_human":
            if not answer:
                raise ValueError(
                    f"Interrupt {iid} has reason=ask_human and requires --answer '<text>'."
                )
            payload: dict[str, Any] = {"answer": answer}
            recorded_decision = f"answer:{answer}"
        else:
            chosen = (decisions_map or {}).get(iid, decision)
            if chosen not in ("yes", "no"):
                raise ValueError(
                    f"Interrupt {iid} ({item.get('tool_name') or reason}) requires an explicit "
                    "decision ('yes' or 'no') via --decision or --decisions-json."
                )
            payload = {"decision": chosen}
            recorded_decision = chosen

        resume_items.append({"interruptId": iid, "status": "resolved", "payload": payload})
        audit_items.append(
            {
                "ts": now_iso(),
                "interrupt_id": iid,
                "reason": reason,
                "tool_name": item.get("tool_name", ""),
                "tool_args": item.get("tool_args"),
                "decision": recorded_decision,
            }
        )
    return resume_items, audit_items


def check_endpoint_reachable(endpoint: str, timeout: int = ENDPOINT_PROBE_TIMEOUT) -> tuple[bool, str]:
    host = normalize_endpoint(endpoint)
    url = f"https://{host}"
    if shutil.which("curl"):
        rc, out, err = run_cmd(
            [
                "curl",
                "-sS",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code}",
                "--connect-timeout",
                str(timeout),
                "--max-time",
                str(timeout),
                "-A",
                build_user_agent(),
                url,
            ],
            timeout=timeout + 5,
        )
        code_str = out.strip()
        if rc == 0 and code_str.isdigit() and 200 <= int(code_str) < 500:
            return True, f"HTTP {code_str} ({host})"
        detail = err.strip() or f"HTTP {code_str or '000'}"
        return False, f"Unreachable ({host}): {detail}"

    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": build_user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return True, f"HTTP {resp.status} ({host})"
    except urllib.error.HTTPError as exc:
        if 200 <= exc.code < 500:
            return True, f"HTTP {exc.code} ({host})"
        return False, f"HTTP {exc.code} ({host})"
    except urllib.error.URLError as exc:
        return False, f"Unreachable ({host}): {exc.reason}"
    except TimeoutError:
        return False, f"Timed out after {timeout}s ({host})"


def cmd_precheck(args: argparse.Namespace) -> int:
    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    aliyun_path = shutil.which("aliyun")
    add_check("aliyun CLI installed", bool(aliyun_path), aliyun_path or "aliyun not found in PATH")

    if aliyun_path:
        rc, out, err = run_cmd(["aliyun", "version"], timeout=args.timeout, env=build_aliyun_env())
        ver_str = (out or err).strip().splitlines()[0] if (out or err).strip() else ""
        ver_tuple = parse_semver(ver_str)
        ok_ver = rc == 0 and ver_tuple is not None and ver_tuple >= MIN_ALIYUN_CLI_VERSION
        add_check(
            "aliyun CLI version >= 3.3.3",
            ok_ver,
            ver_str or "Failed to read aliyun version; install >= 3.5.4",
        )

        rc_h, _, err_h = run_cmd(
            ["aliyun", "cs", "invoke-agent", "--help"],
            timeout=args.timeout,
            env=build_aliyun_env(),
        )
        add_check(
            "aliyun-cli-cs invoke-agent available",
            rc_h == 0,
            "ok" if rc_h == 0 else (err_h.strip() or "Run: aliyun plugin install --names aliyun-cli-cs"),
        )

        rc_p, out_p, err_p = run_cmd(
            ["aliyun", "configure", "list"],
            timeout=args.timeout,
            env=build_aliyun_env(),
        )
        profile_ok = False
        profile_detail = err_p.strip() or "No valid profile found; run: aliyun configure"
        if rc_p == 0:
            lines = out_p.splitlines()
            if args.profile:
                pat = re.compile(rf"^{re.escape(args.profile)}(?:\s|\*)")
                matched = [ln for ln in lines if pat.search(ln)]
                if matched and "Valid" in matched[0]:
                    profile_ok = True
                    profile_detail = f"profile '{args.profile}' Valid"
                else:
                    profile_detail = f"profile '{args.profile}' not found or invalid in `aliyun configure list`"
            else:
                active = [ln for ln in lines if "*" in ln and "Valid" in ln]
                if active:
                    profile_ok = True
                    profile_detail = "active default profile Valid"
        add_check("CLI profile valid", profile_ok, profile_detail)
    else:
        add_check("aliyun CLI version >= 3.3.3", False, "skipped (aliyun missing)")
        add_check("aliyun-cli-cs invoke-agent available", False, "skipped (aliyun missing)")
        add_check("CLI profile valid", False, "skipped (aliyun missing)")

    ep_ok, ep_detail = check_endpoint_reachable(args.endpoint, timeout=ENDPOINT_PROBE_TIMEOUT)
    add_check("CS endpoint reachable", ep_ok, ep_detail)

    if args.check_kubectl:
        kubectl_path = shutil.which("kubectl")
        add_check("kubectl installed", bool(kubectl_path), kubectl_path or "kubectl not found in PATH")
        if kubectl_path:
            kcmd = ["kubectl"]
            if args.kubeconfig:
                kcmd.extend(["--kubeconfig", args.kubeconfig])
            kcmd.extend(["get", "--raw", "/readyz"])
            rc_k, out_k, err_k = run_cmd(kcmd, timeout=KUBECTL_TIMEOUT)
            add_check(
                "cluster connectivity (kubectl /readyz)",
                rc_k == 0,
                (out_k.strip() or "ok") if rc_k == 0 else (err_k.strip() or "kubectl /readyz failed"),
            )

    if args.with_smoke:
        if not args.region:
            add_check("InvokeAgent smoke test", False, "--region is required for --with-smoke")
        else:
            tid = new_thread_id()
            rid = new_run_id()
            smoke = invoke_agent_run(
                profile=args.profile,
                region=args.region,
                endpoint=args.endpoint,
                thread_id=tid,
                run_id=rid,
                messages=[{"id": rid, "role": "user", "content": "Reply with ok only. Do not call any tools."}],
                timeout=args.timeout,
            )
            smoke_ok = smoke["status"] == "success"
            detail = f"run_id={rid} status={smoke['status']}"
            if not smoke_ok and smoke.get("errors"):
                detail += f" error={smoke['errors'][0].get('message', '')[:120]}"
            add_check("InvokeAgent smoke test (RUN_FINISHED=success)", smoke_ok, detail)

    passed_count = sum(1 for c in checks if c["status"] == "PASS")
    failed_count = len(checks) - passed_count
    result = {
        "timestamp": now_iso(),
        "user_agent": build_user_agent(),
        "profile": args.profile or "(default)",
        "region": args.region or "",
        "endpoint": normalize_endpoint(args.endpoint),
        "passed": passed_count,
        "failed": failed_count,
        "checks": checks,
    }

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        md_lines = [
            "# ACK Agent CLI Precheck Report",
            f"- Timestamp: {result['timestamp']}",
            f"- Profile: {result['profile']}  Region: {result['region'] or 'N/A'}  Endpoint: {result['endpoint']}",
            "",
            "| Check | Result | Detail |",
            "|---|---|---|",
        ]
        for c in checks:
            md_lines.append(f"| {c['name']} | {c['status']} | {c['detail']} |")
        md_lines.append("")
        md_lines.append(f"Summary: PASS={passed_count} FAIL={failed_count}")
        out_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
        result["report_file"] = str(out_path)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return EXIT_OK if failed_count == 0 else EXIT_ERROR


def cmd_clusters(args: argparse.Namespace) -> int:
    cmd = ["aliyun", "cs", "describe-clusters-v1"]
    if args.profile:
        cmd.extend(["--profile", args.profile])
    if args.region:
        cmd.extend(["--region", args.region])
    if args.name:
        cmd.extend(["--name", args.name])
    rc, stdout, stderr = run_cmd(cmd, timeout=args.timeout, env=build_aliyun_env())
    if rc != 0:
        err_payload = {
            "status": "error",
            "message": stderr.strip() or stdout.strip() or f"describe-clusters-v1 failed (exit {rc})",
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        return EXIT_ERROR
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        print(json.dumps({"status": "error", "message": f"Invalid JSON from CLI: {exc}"}, indent=2))
        return EXIT_ERROR

    raw_clusters = data.get("clusters") if isinstance(data, dict) else []
    clusters = []
    if isinstance(raw_clusters, list):
        for c in raw_clusters:
            if not isinstance(c, dict):
                continue
            clusters.append(
                {
                    "cluster_id": c.get("cluster_id"),
                    "name": c.get("name"),
                    "region_id": c.get("region_id"),
                    "state": c.get("state"),
                    "cluster_type": c.get("cluster_type"),
                    "cluster_spec": c.get("cluster_spec"),
                    "current_version": c.get("current_version"),
                }
            )
    print(json.dumps({"status": "success", "count": len(clusters), "clusters": clusters}, ensure_ascii=False, indent=2))
    return EXIT_OK


def status_to_exit_code(status: str) -> int:
    if status == "success":
        return EXIT_OK
    if status == "interrupt":
        return EXIT_INTERRUPT
    return EXIT_ERROR


def cmd_ask(args: argparse.Namespace) -> int:
    if args.message_file:
        text = Path(args.message_file).read_text(encoding="utf-8")
    elif args.message:
        text = args.message
    else:
        print(json.dumps({"status": "error", "message": "Provide --message or --message-file."}), file=sys.stderr)
        return EXIT_USAGE

    if args.cluster_id and args.cluster_id not in text:
        prefix = f"[ACK Context: region={args.region}, cluster_id={args.cluster_id}]\n"
        text = prefix + text

    thread_id = args.thread_id or new_thread_id()
    run_id = new_run_id()
    log_out = Path(args.log_out) if args.log_out else None
    result = invoke_agent_run(
        profile=args.profile,
        region=args.region,
        endpoint=args.endpoint,
        thread_id=thread_id,
        run_id=run_id,
        messages=[{"id": run_id, "role": "user", "content": text}],
        language=args.language,
        enable_thinking=args.enable_thinking,
        log_out=log_out,
        timeout=args.timeout,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status_to_exit_code(result["status"])


def cmd_diagnose(args: argparse.Namespace) -> int:
    evidence_text = ""
    if args.evidence_file:
        evidence_text = Path(args.evidence_file).read_text(encoding="utf-8").strip()

    prompt_lines = [
        "Perform a strictly read-only diagnosis for the following ACK issue. Do not modify any cluster resources and do not read Kubernetes Secrets.",
        f"Region: {args.region}, Cluster ID: {args.cluster_id}, Namespace: {args.namespace or 'N/A'}, Resource: {args.kind}/{args.name or 'N/A'}.",
        f"Observed symptom: {args.symptom}",
    ]
    if evidence_text:
        prompt_lines.extend(
            [
                "The following evidence was collected locally by the client (not read directly by the server):",
                "---",
                evidence_text,
                "---",
            ]
        )
    prompt_lines.extend(
        [
            "Produce two parts:",
            "Part 1 (Markdown Report): Problem overview, evidence chain, ranked root-cause hypotheses, blast radius, read-only remediation commands (do not execute), post-fix verification steps, and caveats.",
            'Part 2 (A2A JSON): Include a ```json code block matching schema {"schema":"ack-agent.diagnosis/v1","cluster_id":"...","namespace":"...","resource":{"kind":"...","name":"..."},"symptom":"...","root_cause":"...","confidence":0.0,"severity":"low|medium|high|critical","evidence":[{"source":"...","fact":"..."}],"recommended_actions":[{"action":"...","command":"...","risk":"..."}],"verification":["..."]}.',
            "Explicitly state any data you could not verify live; never fabricate live cluster reads.",
        ]
    )

    thread_id = args.thread_id or new_thread_id()
    run_id = new_run_id()
    log_out = Path(args.log_out) if args.log_out else None
    result = invoke_agent_run(
        profile=args.profile,
        region=args.region,
        endpoint=args.endpoint,
        thread_id=thread_id,
        run_id=run_id,
        messages=[{"id": run_id, "role": "user", "content": "\n".join(prompt_lines)}],
        language=args.language,
        enable_thinking=args.enable_thinking,
        log_out=log_out,
        timeout=args.timeout,
    )

    if result["status"] == "success":
        if args.md_out:
            md_path = Path(args.md_out)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(result["answer"], encoding="utf-8")
            result["md_out"] = str(md_path)

        extracted = extract_json_block(result["answer"])
        a2a_obj = complete_diagnosis_envelope(
            extracted,
            region=args.region,
            cluster_id=args.cluster_id,
            namespace=args.namespace or "",
            kind=args.kind,
            name=args.name or "",
            symptom=args.symptom,
            tool_calls=result["tool_calls"],
            has_local_evidence=bool(evidence_text),
        )
        result["a2a_diagnosis"] = a2a_obj
        if args.json_out:
            json_path = Path(args.json_out)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(json.dumps(a2a_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            result["json_out"] = str(json_path)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status_to_exit_code(result["status"])


def cmd_report(args: argparse.Namespace) -> int:
    prompt = "\n".join(
        [
            f"Run a strictly read-only health inspection for ACK cluster {args.cluster_id} in region {args.region}, and produce a customer-ready Cluster Health Analysis Report in Markdown.",
            "Include:",
            "1. Cluster overview: Kubernetes version, cluster spec, node count/readiness, node pools and virtual nodes.",
            "2. Workload health: abnormal pods (namespace, name, status, age, key events).",
            "3. Graded risks (high / medium / low) with concrete tool-backed evidence.",
            "4. Capacity and configuration recommendations (image registry, resource requests/limits, QoS).",
            "5. Overall health score (0-100) and executive summary.",
            '6. End with a ```json block: {"schema":"ack-agent.cluster-report/v1","cluster_id":"...","score":0,"summary":"...","risks":[{"level":"high|medium|low","item":"...","evidence":"..."}],"abnormal_pods":[{"namespace":"...","name":"...","status":"..."}]}.',
            "Read-only only: do not modify resources and do not read Secrets. Mark any unverified section explicitly as unavailable.",
        ]
    )

    thread_id = args.thread_id or new_thread_id()
    run_id = new_run_id()
    log_out = Path(args.log_out) if args.log_out else None
    result = invoke_agent_run(
        profile=args.profile,
        region=args.region,
        endpoint=args.endpoint,
        thread_id=thread_id,
        run_id=run_id,
        messages=[{"id": run_id, "role": "user", "content": prompt}],
        language=args.language,
        enable_thinking=args.enable_thinking,
        log_out=log_out,
        timeout=args.timeout,
    )

    if result["status"] == "success":
        if args.md_out:
            md_path = Path(args.md_out)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(result["answer"], encoding="utf-8")
            result["md_out"] = str(md_path)

        extracted = extract_json_block(result["answer"])
        report_obj = complete_report_envelope(
            extracted,
            region=args.region,
            cluster_id=args.cluster_id,
            tool_calls=result["tool_calls"],
        )
        result["cluster_report"] = report_obj
        if args.json_out:
            json_path = Path(args.json_out)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(json.dumps(report_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            result["json_out"] = str(json_path)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status_to_exit_code(result["status"])


def guard_https_endpoint(value: Any) -> tuple[str, int] | None:
    if not isinstance(value, str) or len(value) > 270:
        return None
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    match = re.fullmatch(rf"https://((?:{label}\.)+[a-z]{2,63})(?::([1-9][0-9]{{0,4}}))?/?", value.lower())
    if not match:
        return None
    port = int(match[2] or "443")
    return (match[1], port) if port <= 65535 else None


def verified_guard_kubectl(args: argparse.Namespace) -> list[str]:
    kubectl = ["kubectl"]
    if args.kubeconfig:
        kubectl.extend(["--kubeconfig", args.kubeconfig])
    rc, config_json, _ = run_cmd(kubectl + ["config", "view", "--minify", "-o", "json"], timeout=KUBECTL_TIMEOUT)
    if rc:
        raise ValueError("Cannot inspect the effective kubectl context; check your kubeconfig.")
    try:
        config = json.loads(config_json)
        context = config["current-context"]
        (entry,) = config["clusters"]
        (selected,) = config["contexts"]
        if not isinstance(context, str) or not context or selected["name"] != context:
            raise ValueError
        if selected["context"]["cluster"] != entry["name"] or not isinstance(entry["cluster"], dict):
            raise ValueError
        cluster = entry["cluster"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Cannot identify a single active kubectl context; check your kubeconfig.") from None
    server = guard_https_endpoint(cluster.get("server"))
    if not server or cluster.get("insecure-skip-tls-verify", False) is not False:
        raise ValueError("Guard requires a verifiable ACK HTTPS hostname with TLS verification enabled; check your kubeconfig.")
    host, port = server
    if cluster.get("tls-server-name") not in (None, "", host):
        raise ValueError("The kubeconfig TLS server name does not match its API server hostname.")

    cmd = ["aliyun", "cs", "GET", f"/clusters/{args.cluster_id}", "--region", args.region,
           "--endpoint", normalize_endpoint(args.endpoint)]
    if args.profile:
        cmd.extend(["--profile", args.profile])
    rc, detail_json, _ = run_cmd(cmd, timeout=args.timeout, env=build_aliyun_env())
    if rc:
        raise ValueError("DescribeClusterDetail failed; check the profile, region, cluster ID, and cluster-scoped RAM permission.")
    try:
        detail = json.loads(detail_json)
        if not isinstance(detail, dict):
            raise ValueError
        if detail.get("cluster_id") != args.cluster_id or detail.get("region_id") != args.region:
            raise ValueError
        control_plane = detail.get("control_plane_endpoints_config") or {}
        if not isinstance(control_plane, dict):
            raise ValueError
        internal_dns = control_plane.get("internal_dns_config") or {}
        master_urls = json.loads(detail.get("master_url") or "{}")
        if not isinstance(internal_dns, dict) or not isinstance(master_urls, dict):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("DescribeClusterDetail did not return valid metadata matching the requested cluster and region.") from None
    endpoints = {guard_https_endpoint(master_urls.get("intranet_api_server_endpoint"))}
    if internal_dns.get("enabled") is True:
        endpoints.add((f"apiserver.{args.cluster_id.lower()}.{args.region}.cs.aliyuncs.com", 6443))
    if server not in endpoints:
        raise ValueError("The kubeconfig API server cannot be verified for the requested ACK cluster; check the target and context.")
    return kubectl + [f"--context={context}", f"--server=https://{host}:{port}", f"--tls-server-name={host}",
                      "--insecure-skip-tls-verify=false"]


def collect_pod_anomalies(kubectl: list[str]) -> list[str]:
    rc, stdout, _ = run_cmd(kubectl + ["get", "pods", "-A", "--no-headers"], timeout=KUBECTL_TIMEOUT)
    if rc != 0:
        raise ValueError(f"kubectl could not list pods on the verified cluster (exit {rc}); check connectivity and pod list RBAC.")
    anomalies: list[str] = []
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) < 6:
            continue
        ns, name, status, restarts, age = parts[0], parts[1], parts[3], parts[4], parts[-1]
        if status not in ("Running", "Completed", "Succeeded"):
            anomalies.append(f"{ns}/{name} {status} restarts={restarts} age={age}")
    return sorted(anomalies)


def bind_guard_state(state_dir: Path, target: dict[str, str | None]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    binding = state_dir / "target.json"
    if not binding.exists():
        if any((state_dir / name).exists() for name in ("fingerprint", "thread_id", "last-verdict.md")) or any(
            state_dir.glob("guard-*.jsonl")
        ):
            raise ValueError("Guard state has no verified target binding; use a new --state-dir and keep the old logs.")
        try:
            with binding.open("x", encoding="utf-8") as fh:
                json.dump(target, fh)
            return
        except FileExistsError:
            pass
    try:
        if json.loads(binding.read_text(encoding="utf-8")) == target:
            return
    except ValueError:
        pass
    raise ValueError("Guard state target or source does not match; use a new --state-dir.")


def cmd_guard(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir)
    fp_file = state_dir / "fingerprint"
    thread_file = state_dir / "thread_id"
    verdict_file = state_dir / "last-verdict.md"
    tracking_path = Path(args.tracking_file)
    tracking_path.parent.mkdir(parents=True, exist_ok=True)
    ts = now_iso()
    source = "user_supplied" if args.anomalies_file else "verified_kubectl"
    target = {"profile": args.profile, "region": args.region, "cluster_id": args.cluster_id, "source": source}

    try:
        if args.anomalies_file:
            raw_lines = Path(args.anomalies_file).read_text(encoding="utf-8").splitlines()
            anomalies = sorted(ln.strip() for ln in raw_lines if ln.strip())
        else:
            anomalies = collect_pod_anomalies(verified_guard_kubectl(args))
        bind_guard_state(state_dir, target)
    except ValueError as exc:
        record = {"ts": ts, **target, "status": "check_failed", "reason": str(exc)}
        with tracking_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return EXIT_USAGE

    fp = compute_anomaly_fingerprint(anomalies)
    prev_fp = fp_file.read_text(encoding="utf-8").strip() if fp_file.is_file() else ""
    changed = fp != prev_fp
    should_invoke = changed or args.force

    agent_run_id = ""
    agent_status = "skipped"
    verdict = "skipped (anomaly fingerprint unchanged; reusing previous assessment)"
    thread_id = thread_file.read_text(encoding="utf-8").strip() if thread_file.is_file() else ""
    if not HEX32_RE.match(thread_id):
        thread_id = new_thread_id()

    interrupts: list[dict[str, Any]] = []
    if should_invoke:
        run_id = new_run_id()
        agent_run_id = run_id
        if args.anomalies_file:
            evidence_label = "User-supplied anomaly list (cluster provenance not independently verified)"
            empty_list = "(none reported in the supplied list)"
        else:
            evidence_label = "Current abnormal pods (collected locally from the verified cluster)"
            empty_list = "(no abnormal pods observed)"
        anomaly_block = "\n".join(anomalies) or empty_list
        prompt = (
            f"[Scheduled Guard Check] Cluster {args.cluster_id} ({args.region}).\n"
            f"{evidence_label}:\n{anomaly_block}\n"
            "Provide a concise read-only assessment (<= 200 words): "
            "1) Are prior issues ongoing, recovered, or worsening? "
            "2) Are there any new anomalies? "
            "3) Next read-only verification or recommended human action. Do not modify cluster resources."
        )
        log_out = state_dir / f"guard-{run_id}.jsonl"
        res = invoke_agent_run(
            profile=args.profile,
            region=args.region,
            endpoint=args.endpoint,
            thread_id=thread_id,
            run_id=run_id,
            messages=[{"id": run_id, "role": "user", "content": prompt}],
            log_out=log_out,
            timeout=args.timeout,
        )
        agent_status = res["status"]
        thread_id = res.get("thread_id") or thread_id
        thread_file.write_text(thread_id + "\n", encoding="utf-8")
        if agent_status == "success":
            verdict = res["answer"].strip()
            verdict_file.write_text(verdict + "\n", encoding="utf-8")
        elif agent_status == "interrupt":
            interrupts = res.get("interrupts", [])
            verdict = "paused on server interrupt awaiting human review"
        else:
            verdict = f"agent_run_failed ({agent_status})"

    fp_file.write_text(fp + "\n", encoding="utf-8")
    record = {
        "ts": ts,
        "region": args.region,
        "cluster_id": args.cluster_id,
        "source": source,
        "anomaly_count": len(anomalies),
        "fingerprint": fp,
        "fingerprint_changed": changed,
        "agent_invoked": should_invoke,
        "agent_status": agent_status,
        "thread_id": thread_id,
        "agent_run_id": agent_run_id,
        "anomalies": anomalies,
        "verdict": verdict,
    }
    if interrupts:
        record["interrupts"] = interrupts

    with tracking_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(json.dumps(record, ensure_ascii=False, indent=2))
    if agent_status == "interrupt":
        return EXIT_INTERRUPT
    if agent_status in ("error", "unfinished"):
        return EXIT_USAGE
    return EXIT_OK if len(anomalies) == 0 else EXIT_ERROR


def load_recorded_interrupt_ids(audit_path: Path) -> set[str]:
    """Read previously submitted interrupt IDs from the local JSONL approval ledger."""
    recorded: set[str] = set()
    if not audit_path.is_file():
        return recorded
    try:
        for line in audit_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                entry = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("interrupt_id"), str) and entry["interrupt_id"]:
                recorded.add(entry["interrupt_id"])
    except OSError:
        pass
    return recorded


def compute_resume_idempotency_key(thread_id: str, resume_batch: list[dict[str, Any]]) -> str:
    """Compute a deterministic idempotency key for a resume approval batch."""
    canonical = json.dumps(
        {"thread_id": thread_id, "resume": sorted(resume_batch, key=lambda x: str(x.get("interruptId", "")))},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cmd_resume(args: argparse.Namespace) -> int:
    log_path = Path(args.log_file)
    if not log_path.is_file():
        print(json.dumps({"status": "error", "message": f"Log file not found: {log_path}"}), file=sys.stderr)
        return EXIT_USAGE

    prev = parse_agui_events(log_path.read_text(encoding="utf-8"))
    if prev["status"] != "interrupt":
        print(
            json.dumps(
                {
                    "status": "error",
                    "message": f"Log file status is '{prev['status']}', expected 'interrupt'.",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return EXIT_USAGE

    thread_id = args.thread_id or prev.get("thread_id") or ""
    if not thread_id:
        print(json.dumps({"status": "error", "message": "Unable to determine thread_id; pass --thread-id."}), file=sys.stderr)
        return EXIT_USAGE

    decisions_map: dict[str, str] | None = None
    if args.decisions_json:
        try:
            loaded = json.loads(args.decisions_json)
            if not isinstance(loaded, dict):
                raise ValueError("--decisions-json must be a JSON object mapping interrupt_id to 'yes'|'no'.")
            decisions_map = {str(k): str(v) for k, v in loaded.items()}
        except (json.JSONDecodeError, ValueError) as exc:
            print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
            return EXIT_USAGE

    try:
        resume_batch, audit_items = build_resume_batch(
            prev["interrupts"],
            decision=args.decision,
            decisions_map=decisions_map,
            answer=args.answer,
        )
    except ValueError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
        return EXIT_USAGE

    audit_path = Path(args.audit_file) if args.audit_file else log_path.with_suffix(".approvals.jsonl")
    recorded_ids = load_recorded_interrupt_ids(audit_path)
    duplicate_ids = [item["interruptId"] for item in resume_batch if item["interruptId"] in recorded_ids]
    if duplicate_ids:
        print(
            json.dumps(
                {
                    "status": "error",
                    "code": "DUPLICATE_INTERRUPT_RESUME",
                    "message": (
                        "Refusing to resubmit already-recorded interrupt ID(s). "
                        "Inspect the previous resume output instead of retrying non-idempotent approvals."
                    ),
                    "duplicate_interrupt_ids": duplicate_ids,
                    "audit_file": str(audit_path),
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return EXIT_USAGE

    run_id = new_run_id()
    idempotency_key = compute_resume_idempotency_key(thread_id, resume_batch)

    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as fh:
        for item in audit_items:
            enriched = dict(item)
            enriched["thread_id"] = thread_id
            enriched["run_id"] = run_id
            enriched["idempotency_key"] = idempotency_key
            fh.write(json.dumps(enriched, ensure_ascii=False) + "\n")

    log_out = Path(args.log_out) if args.log_out else None
    result = invoke_agent_run(
        profile=args.profile,
        region=args.region,
        endpoint=args.endpoint,
        thread_id=thread_id,
        run_id=run_id,
        messages=[],
        resume=resume_batch,
        log_out=log_out,
        timeout=args.timeout,
    )
    result["audit_file"] = str(audit_path)
    result["idempotency_key"] = idempotency_key
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status_to_exit_code(result["status"])


def cmd_parse(args: argparse.Namespace) -> int:
    log_path = Path(args.log_file)
    if not log_path.is_file():
        print(json.dumps({"status": "error", "message": f"Log file not found: {log_path}"}), file=sys.stderr)
        return EXIT_USAGE
    parsed = parse_agui_events(log_path.read_text(encoding="utf-8"))
    print(json.dumps(parsed, ensure_ascii=False, indent=2))
    return status_to_exit_code(parsed["status"])


def parse_region(value: str) -> str:
    if len(value) > 64 or not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+", value):
        raise argparse.ArgumentTypeError("expected an Alibaba Cloud region ID (e.g. cn-hangzhou)")
    return value


def parse_cluster_id(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,127}", value):
        raise argparse.ArgumentTypeError("expected an ACK cluster ID (1–128 ASCII letters, digits or hyphens, starting with a letter or digit)")
    return value


def add_common_connection_args(p: argparse.ArgumentParser, *, region_required: bool = True) -> None:
    p.add_argument("--profile", default=None, help="Alibaba Cloud CLI profile name (uses active profile if omitted).")
    p.add_argument("--region", required=region_required, type=parse_region, help="Alibaba Cloud region ID (e.g. cn-hangzhou).")
    p.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help=f"CS service endpoint host (default: {DEFAULT_ENDPOINT}).")
    p.add_argument("--timeout", type=int, default=DEFAULT_ALIYUN_TIMEOUT, help="Timeout per aliyun subprocess in seconds (default: %(default)s).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Official ACK Agent CLI collaboration helper wrapping `aliyun cs invoke-agent`."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pre = sub.add_parser("precheck", help="Verify aliyun CLI, aliyun-cli-cs plugin, profile status, and connectivity.")
    add_common_connection_args(p_pre, region_required=False)
    p_pre.add_argument("--with-smoke", action="store_true", help="Execute a live read-only InvokeAgent smoke check.")
    p_pre.add_argument("--check-kubectl", action="store_true", help="Also verify local kubectl binary and cluster /readyz.")
    p_pre.add_argument("--kubeconfig", default=None, help="Optional kubeconfig path when --check-kubectl is set.")
    p_pre.add_argument("--out", default=None, help="Write Markdown precheck report to this file.")
    p_pre.set_defaults(func=cmd_precheck)

    p_cls = sub.add_parser("clusters", help="List ACK clusters or resolve cluster names via describe-clusters-v1.")
    p_cls.add_argument("--profile", default=None, help="Alibaba Cloud CLI profile name.")
    p_cls.add_argument("--region", type=parse_region, help="Optional region ID filter.")
    p_cls.add_argument("--name", default=None, help="Optional cluster name filter.")
    p_cls.add_argument("--timeout", type=int, default=DEFAULT_ALIYUN_TIMEOUT, help="Timeout per aliyun subprocess in seconds (default: %(default)s).")
    p_cls.set_defaults(func=cmd_clusters)

    p_ask = sub.add_parser("ask", help="Run a single or multi-turn ACK Agent session.")
    add_common_connection_args(p_ask, region_required=True)
    p_ask.add_argument("--thread-id", default=None, help="32-char lowercase hex thread ID to continue a conversation.")
    p_ask.add_argument("--cluster-id", type=parse_cluster_id, help="Optional ACK cluster ID context.")
    p_ask.add_argument("--message", default=None, help="Prompt text.")
    p_ask.add_argument("--message-file", default=None, help="Read prompt text from file.")
    p_ask.add_argument("--language", default=None, help="Optional response language hint (e.g. zh-CN, en-US).")
    p_ask.add_argument("--enable-thinking", action="store_true", help="Enable server-side extended thinking.")
    p_ask.add_argument("--log-out", default=None, help="Save raw AG-UI JSONL event stream to file.")
    p_ask.set_defaults(func=cmd_ask)

    p_diag = sub.add_parser("diagnose", help="Run read-only A2A diagnosis producing Markdown and structured JSON.")
    add_common_connection_args(p_diag, region_required=True)
    p_diag.add_argument("--cluster-id", required=True, type=parse_cluster_id, help="Target ACK cluster ID.")
    p_diag.add_argument("--namespace", default="default", help="Target Kubernetes namespace.")
    p_diag.add_argument("--kind", default="Pod", help="Target Kubernetes resource kind (default: Pod).")
    p_diag.add_argument("--name", default="", help="Target Kubernetes resource name.")
    p_diag.add_argument("--symptom", required=True, help="Observed incident symptom.")
    p_diag.add_argument("--evidence-file", default=None, help="Optional sanitized local evidence file.")
    p_diag.add_argument("--thread-id", default=None, help="Optional existing 32-char hex thread ID.")
    p_diag.add_argument("--language", default=None, help="Optional response language hint.")
    p_diag.add_argument("--enable-thinking", action="store_true", help="Enable server-side extended thinking.")
    p_diag.add_argument("--md-out", default=None, help="Write Markdown diagnosis report to file.")
    p_diag.add_argument("--json-out", default=None, help="Write A2A ack-agent.diagnosis/v1 JSON to file.")
    p_diag.add_argument("--log-out", default=None, help="Save raw AG-UI JSONL event stream to file.")
    p_diag.set_defaults(func=cmd_diagnose)

    p_rep = sub.add_parser("report", help="Generate a read-only graded cluster health report.")
    add_common_connection_args(p_rep, region_required=True)
    p_rep.add_argument("--cluster-id", required=True, type=parse_cluster_id, help="Target ACK cluster ID.")
    p_rep.add_argument("--thread-id", default=None, help="Optional existing 32-char hex thread ID.")
    p_rep.add_argument("--language", default=None, help="Optional response language hint.")
    p_rep.add_argument("--enable-thinking", action="store_true", help="Enable server-side extended thinking.")
    p_rep.add_argument("--md-out", default=None, help="Write Markdown health report to file.")
    p_rep.add_argument("--json-out", default=None, help="Write ack-agent.cluster-report/v1 JSON to file.")
    p_rep.add_argument("--log-out", default=None, help="Save raw AG-UI JSONL event stream to file.")
    p_rep.set_defaults(func=cmd_report)

    p_grd = sub.add_parser("guard", help="Fingerprint-deduplicated continuous issue tracking for cron/guard.")
    add_common_connection_args(p_grd, region_required=True)
    p_grd.add_argument("--cluster-id", required=True, type=parse_cluster_id, help="Target ACK cluster ID.")
    p_grd.add_argument("--state-dir", required=True, help="Directory storing fingerprint and thread_id state.")
    p_grd.add_argument("--tracking-file", required=True, help="JSONL tracking ledger file path.")
    p_grd.add_argument("--kubeconfig", default=None, help="Optional kubeconfig path for kubectl collection.")
    p_grd.add_argument("--anomalies-file", default=None, help="Optional pre-collected anomaly list file (skips kubectl).")
    p_grd.add_argument("--force", action="store_true", help="Invoke ACK Agent even when anomaly fingerprint is unchanged.")
    p_grd.set_defaults(func=cmd_guard)

    p_res = sub.add_parser("resume", help="Resume an interrupted session after human review.")
    add_common_connection_args(p_res, region_required=True)
    p_res.add_argument("--log-file", required=True, help="Previous turn AG-UI JSONL log containing the interrupt.")
    p_res.add_argument("--thread-id", default=None, help="Override thread ID (auto-read from log file by default).")
    p_res.add_argument("--decision", choices=["yes", "no"], default=None, help="Uniform approval decision for tool_call_approve.")
    p_res.add_argument("--decisions-json", default=None, help="Per-interrupt JSON map: '{\"<id>\":\"yes\",\"<id2>\":\"no\"}'.")
    p_res.add_argument("--answer", default=None, help="Human response text for ask_human interrupts.")
    p_res.add_argument("--audit-file", default=None, help="Append approval decisions to JSONL audit log.")
    p_res.add_argument("--log-out", default=None, help="Save resumed turn AG-UI JSONL event stream to file.")
    p_res.set_defaults(func=cmd_resume)

    p_prs = sub.add_parser("parse", help="Parse an existing AG-UI JSONL event log.")
    p_prs.add_argument("--log-file", required=True, help="Path to AG-UI JSONL log file.")
    p_prs.set_defaults(func=cmd_parse)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ValueError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_USAGE
    except OSError as exc:
        print(json.dumps({"status": "error", "message": f"I/O error: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
