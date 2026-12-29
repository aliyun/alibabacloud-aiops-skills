#!/usr/bin/env python3
"""Declared public DNS resolvers and shared read-only dig argv construction."""

PUBLIC_RESOLVERS = ('223.5.5.5', '8.8.8.8')  # self-check: allow INFO-PUBLIC-IP,NET-UNTRUSTED 已在网络目的地章节声明并经需求方授权的公共DNS只读解析用途（登记见 dev-tools/audit-records/self-check-suppressions.md）


def dig_argv(domain, record_type, resolver):
    """Build a short read-only dig invocation pinned to a declared resolver."""
    return ['dig', '+time=2', '+tries=1', '+short', '@' + resolver,
            domain, record_type]
