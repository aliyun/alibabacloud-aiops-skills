#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Route-trace OCR/text evidence parser (offline only; no outbound network)."""
import ipaddress
import re

_OCR_RE = re.compile(r"客户附件OCR[：:]([\s\S]+)")
_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_TRACE_RE = re.compile(r"tracetcp|traceroute|tracert|Trace Complete|Request timed|Time Exceeded", re.I)
_RUN_RE = re.compile(r"Request timed|Time Exceeded|Trace Complete|tracetcp_v|\btracetcp\s*\S+:\d+", re.I)
_TIMEOUT_RE = re.compile(r"Request timed|Time Exceeded", re.I)


def is_public_ip(ip):
    try:
        obj = ipaddress.ip_address(str(ip or "").strip())
    except ValueError:
        return False
    return bool(obj.is_global)


def extract_route_evidence(question):
    """Return {has_trace, ocr, tool, public_ips, timeout_count, trace_complete, has_bogon}."""
    q = str(question or "")
    m = _OCR_RE.search(q)
    ocr = bool(m)
    text = m.group(1) if m else q
    if not (_TRACE_RE.search(text) or _RUN_RE.search(text)):
        return {"has_trace": False, "ocr": ocr, "public_ips": []}
    has_trace = bool(_TRACE_RE.search(text))
    has_run = bool(_RUN_RE.search(text))
    if not ((ocr and has_trace) or (has_run and has_trace)):
        return {"has_trace": False, "ocr": ocr, "public_ips": []}
    ips = []
    for hit in _IP_RE.finditer(text):
        ip = hit.group(0)
        if ip not in ips and is_public_ip(ip):
            ips.append(ip)
    tool = ""
    if re.search(r"tracetcp", text, re.I):
        tool = "tracetcp"
    elif re.search(r"tracert", text, re.I):
        tool = "tracert"
    elif re.search(r"traceroute", text, re.I):
        tool = "traceroute"
    return {
        "has_trace": True,
        "ocr": ocr,
        "tool": tool,
        "public_ips": ips,
        "timeout_count": len(_TIMEOUT_RE.findall(text)),
        "trace_complete": bool(re.search(r"Trace Complete", text, re.I)),
        "has_bogon": bool(re.search(r"bogon", text, re.I)),
    }
