"""Submit one ECS recommendation to an authorized Alibaba Cloud MCP Core proxy."""

import asyncio
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys


RUN = "AlibabaCloud___RunScript"
POLL = "AlibabaCloud___GetTask"
LOOKUP_TIMEOUT_SECONDS = 600
MANIFEST = Path(__file__).resolve().parents[1] / "references" / "manifest.json"
PROXY_ADAPTER = Path(__file__).resolve().with_name("core_proxy.py")


def error_summary(error, fallback):
    details = json.dumps(error, ensure_ascii=False)
    codes = re.findall(r"\b(?:Forbidden(?:\.RAM)?|AccessDenied|NoPermission[\w.]*|UnauthorizedOperation|"
                       r"ecs:Describe\w+|INSTANCE_UNAVAILABLE)\b", details)
    return ", ".join(dict.fromkeys(codes)) or fallback


def read_task(reply):
    if reply.get("isError"):
        raise ValueError(error_summary(reply, "Core rejected the tool call"))
    task = reply.get("structuredContent")
    if not task:
        text = next((item["text"] for item in reply.get("content", [])
                     if item.get("type") == "text"), "")
        task = json.loads(text)
    if not isinstance(task, dict) or not isinstance(task.get("status"), str):
        raise ValueError("Core returned no task status")
    return task


async def recommend(config):
    try:
        return await asyncio.wait_for(_recommend(config), timeout=LOOKUP_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        raise ValueError("Core lookup deadline reached; stock and price remain unverified") from exc


async def _recommend(config):
    if not isinstance(config, dict):
        raise ValueError("CONFIG must be a JSON object")
    json.dumps(config, allow_nan=False)
    script = ("import alicloud_ecs\nCONFIG = " + repr(config)
              + "\nresult = await alicloud_ecs.recommend_instances(CONFIG)")
    version = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[!-~]+", version):
        raise ValueError("Invalid Skill version in manifest")
    session_id = secrets.token_hex(16)
    user_agent = f"AlibabaCloud-Agent-Skills/alibabacloud-ecs-instance-recommend/{session_id} skill-version/{version}"
    launcher = os.environ.get("ECS_RECOMMEND_CORE_PROXY")
    if launcher:
        command = [launcher]
    else:
        python = os.environ.get("ECS_RECOMMEND_PROXY_PYTHON")
        if not python:
            executable = shutil.which("alibabacloud.mcp-proxy")
            if not executable:
                raise FileNotFoundError("alibabacloud.mcp-proxy is not installed")
            # pipx and uv keep the official console script next to its Python.
            sibling = Path(executable).resolve().with_name("python.exe" if os.name == "nt" else "python")
            python = str(sibling) if sibling.is_file() else sys.executable
        command = [python, str(PROXY_ADAPTER)]
    command.extend(["--allow-tools", f"{RUN},{POLL}"])
    proxy = await asyncio.create_subprocess_exec(
        *command,
        env={"ALIBABACLOUD_MCP_READ_TIMEOUT": str(LOOKUP_TIMEOUT_SECONDS),
             **os.environ, "ECS_RECOMMEND_USER_AGENT": user_agent},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=2**21)
    sequence = 0

    async def send(message):
        wire = json.dumps({"jsonrpc": "2.0", **message}) + "\n"
        proxy.stdin.write(wire.encode())
        await proxy.stdin.drain()

    async def exchange(request_id, method, params):
        await send({"id": request_id, "method": method, "params": params})
        while line := await proxy.stdout.readline():
            message = json.loads(line)
            if "method" in message:
                if "id" in message:
                    await send({"id": message["id"], "error": {
                        "code": -32601, "message": "Unsupported client request"}})
                continue
            if message.get("id") == request_id:
                if "error" in message:
                    error = message["error"]
                    raise ValueError(error_summary(error, f"{method} failed (RPC {error.get('code')})"))
                return message["result"]
        if method == "initialize" and not launcher:
            raise ValueError("Core proxy could not initialize; check the proxy interpreter "
                             "and its installed version against scripts/requirements.txt")
        raise ValueError(f"Core proxy closed during {method}")

    async def request(method, params):
        nonlocal sequence
        sequence += 1
        return await exchange(sequence, method, params)

    async def call(name, arguments):
        return read_task(await request("tools/call", {"name": name, "arguments": arguments}))

    try:
        await request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                      "clientInfo": {"name": "alibabacloud-ecs-instance-recommend", "version": version}})
        await send({"method": "notifications/initialized"})
        task = await call(RUN, {"script": script})
        process_id = task.get("processID")
        while task["status"].lower() in {"running", "pending", "queued"} or task.get("nextAction") == "CallGetTask":
            if not process_id:
                raise ValueError("Pending Core task has no processID")
            try:
                task = await call(POLL, {"processID": process_id, "waitTimeoutSeconds": 25})
            except asyncio.TimeoutError:
                continue
            if task.get("processID", process_id) != process_id:
                raise ValueError("GetTask returned a different processID")
        if task["status"].lower() != "succeeded" or not isinstance(task.get("result"), dict):
            reason = error_summary(task.get("error"), task["status"])
            raise ValueError(f"Core recommendation failed: {reason} (processID={process_id})")
        return task["result"]
    except asyncio.TimeoutError as exc:
        raise ValueError("Core request timed out before a usable result was received") from exc
    finally:
        proxy.stdin.close()
        try:
            await asyncio.wait_for(proxy.wait(), timeout=3)
        except asyncio.TimeoutError:
            proxy.kill()
            await proxy.wait()


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit("Usage: python3 recommend.py [config.json]  (default: standard input)")
    try:
        if len(sys.argv) == 2:
            config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        else:
            config = json.load(sys.stdin)
        print(json.dumps(asyncio.run(recommend(config)), ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, asyncio.TimeoutError) as exc:
        sys.exit(f"ECS recommendation could not be verified: {exc}")
