#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Guest OS channel policy for this read-only package: channel A only.

Command execution is not shipped in this read-only delivery. Cloud Assistant status
remains a read-only check; any guest inspection command is handed to the customer to
run and paste back (channel A). Output decoding/polling helpers are kept for parsing
pasted results and never call any execution API.
"""
import json
import base64
import binascii
import os
import re
import time

OUTPUT_CAP_BYTES = 24 * 1024
def channel_b_enabled():
    """Command execution channel is permanently disabled in the read-only package."""
    return False


def assistant_status(client, instance_id, region=None):
    d = client.run("DescribeCloudAssistantStatus", {"InstanceIds": json.dumps([instance_id])}, region=region)
    if d.get("_error"):
        return {"available": False, "reason": d["_error"], "degraded": True}
    rows = d.get("CloudAssistantStatus") or []
    for r in rows:
        if r.get("InstanceId") == instance_id:
            st = r.get("Status")
            return {"available": st is True, "status_raw": st,
                    "reason": "" if st is True else "cloud assistant not running"}
    return {"available": False, "reason": "instance not present in status response"}


def run_readonly(client, instance_id, command, region=None, name="swas-skill-diag",
                 timeout=60, os_type="linux"):
    """Read-only package: never execute commands; always guide the customer (channel A)."""
    return {"executed": False, "channel": "A",
            "reason": "command execution is not available in the read-only package; customer self-executes",
            "customer_instruction": command}


TERMINAL = ("Success", "Failed", "Timeout", "Error", "Aborted", "Cancelled", "Terminated", "Stopped")
B64_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")


CRED_LINE = re.compile(r"(username|password|passwd|pwd|用户名|密码|口令|账号)", re.I)


def filter_panel_info(text):
    """bt 14 / bt default output includes panel username/password. Keep only address/port/entry
    lines; credential lines are dropped before storage rather than masked after the fact."""
    keep, dropped = [], 0
    for ln in (text or "").splitlines():
        if CRED_LINE.search(ln):
            dropped += 1
            continue
        keep.append(ln)
    return "\n".join(keep), dropped


def decode_output(raw):
    """Official metadata says Output is UTF-8 plaintext, but a live sample returned Base64.
    Decode only when the candidate is valid Base64 yielding printable UTF-8; otherwise keep raw."""
    if not raw:
        return "", "empty"
    cand = raw.strip()
    if B64_RE.match(cand) and len(cand) % 4 == 0:
        try:
            dec = base64.b64decode(cand, validate=True)
            txt = dec.decode("utf-8")
            if txt.isprintable() or "\n" in txt or "\t" in txt:
                return txt, "base64"
        except (binascii.Error, UnicodeDecodeError, ValueError):
            pass
    return raw, "plaintext"


def fetch_result(client, instance_id, invoke_id, region=None, wait_s=45, interval=3):
    """Read-only result polling helper retained for parsing existing invocations."""
    deadline = time.time() + wait_s
    d = {}
    while True:
        d = client.run("DescribeInvocationResult", {"InstanceId": instance_id, "InvokeId": invoke_id},
                       region=region)
        if d.get("_error"):
            return {"ok": False, "reason": d["_error"]}
        r = d.get("InvocationResult") or {}
        if r.get("InvocationStatus") in TERMINAL or time.time() >= deadline:
            break
        time.sleep(interval)
    r = d.get("InvocationResult") or {}
    raw = r.get("Output") or ""
    out, form = decode_output(raw)
    nbytes = len(out.encode("utf-8", "replace"))
    status = r.get("InvocationStatus")
    exit_code = r.get("ExitCode")
    truncated = nbytes >= OUTPUT_CAP_BYTES
    complete = (status == "Success" and exit_code == 0 and not truncated)
    return {"ok": status == "Success", "status": status, "exit_code": exit_code,
            "output": out, "output_encoding": form, "output_bytes": nbytes, "truncated": truncated,
            "waited": True,
            "evidence_complete": complete,
            "error_code": r.get("ErrorCode"), "error_info": r.get("ErrorInfo"),
            "note": ("输出达 24KB 上限，超出部分已被丢弃；Success/ExitCode=0 不代表证据完整"
                     if truncated else "")}


def selfcheck():
    assert channel_b_enabled() is False
    class _NoCall:
        def run(self, *a, **k):
            raise AssertionError("read-only package must not execute guest commands")
    r = run_readonly(_NoCall(), "x" * 32, "df -h")
    assert r["executed"] is False and r["channel"] == "A"
    assert OUTPUT_CAP_BYTES == 24 * 1024
    assert decode_output("ODg4OAo=") == ("8888\n", "base64")
    assert decode_output("df -h 显示 40G")[1] == "plaintext"
    assert decode_output("") == ("", "empty")
    assert "Success" in TERMINAL and "Running" not in TERMINAL
    txt, n = filter_panel_info("外网面板地址: http://example.com:8888/abc\nusername: admin\npassword: Sup3rSecret")
    assert n == 2 and "Sup3rSecret" not in txt and "8888/abc" in txt
    print("[selfcheck] _cloudassistant OK")


if __name__ == "__main__":
    selfcheck()
