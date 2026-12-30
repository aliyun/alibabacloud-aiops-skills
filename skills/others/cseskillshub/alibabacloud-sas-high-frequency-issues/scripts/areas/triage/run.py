#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""triage 兜底轴：无法归入已知域时给方向＋澄清＋收敛路径，禁直接拒答。"""
from areas._stub import run as _run


def run(customer_text, lookups=None, underspecified=False, domain_scores=None):
    return _run("triage", customer_text, lookups, underspecified, domain_scores)