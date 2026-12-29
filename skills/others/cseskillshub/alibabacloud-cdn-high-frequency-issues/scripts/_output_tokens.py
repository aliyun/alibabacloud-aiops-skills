#!/usr/bin/env python3
"""Shared R4 customer-output tokens and API-name patterns.

Used by the guardrails, fallback validator and structured output gate so the
same internal-word contract is enforced on every customer-text path.
"""
import re


ALLOWED_SETUP_COMMAND = 'python3 -B scripts/credential_setup.py'

INTERNAL_TOKENS = (
    # Paths, file names and reference artefacts.
    'scripts/', 'references/', 'tests/', 'docs/', '.py', '.json', 'SKILL.md',
    'evidence.py', 'ticket-support.py', 'diagnose.py', 'fallback.py',
    'runbook.py', 'facts.py', '_session.py', '_writes.py',
    'routing-table.json', 'doc-anchors.json', 'area-index.json',
    'trigger-lexicon.json', 'action-classes.json', 'scenario-rules.json',
    'runbooks.json', 'diag-rules.json', 'intent-guidance.json',
    'card-copy.json', 'symptom-ownership.json', 'results_machine.json',
    'calls.jsonl', 'staleness-registry', 'scen-meta', 'root-cause-intel',
    '__pycache__',
    # Internal modules and process identifiers.
    '_guardrails', '_trigger_route', '_skill_handoff', '_purpose', '_outcomes',
    '_turn_input', '_handoff', '_intel', '_tables', '_doc_refs', '_action_turn',
    '_notices', '_envelope', '_tasks', '_product', '_decisive', '_cred_client',
    'output_gate', 'evidence_engine', 'action_engine', 'skill_catalog',
    'credential_broker', 'credential_setup', 'orchestrator', 'diagnose',
    'fallback', 'runbook', 'registry', 'capability', 'facts',
    'area:', 'EXTERNAL-', 'route_top3', 'ROUTE-SUGGESTION', 'EXTERNAL-HANDOFF',
    '::browser-complete', '::visualize',
    # Internal jargon and source labels (R4).
    '来源：官方锚点', '来源:官方锚点', '来源：经验判断', '来源:经验判断',
    '小二经验', '抓包', '金标', '管线', '能力卡', 'kunlun', '工单',
    '冲突待裁决', '待裁决', '裁决', '机评', '预评', '准出', '评分器',
    '冻结版本', 'dev-only', '给开发者', '给测试者', '测试者备注',
    '开发者备注', '非客户话术', '非客户答复', '内部视角',
    # Credential / CLI / legacy headings.
    'DescribeCdnDomainDetail', 'SetCdnDomainSSLCertificate',
    'DescribeRefreshQuota', 'DescribeUserDomains', 'GetCallerIdentity',
    '--consent', '--write-api', '--user-agent', 'profile', 'LTAI',
    'PRIMARY-CAUSE',
)

API_NAME_PATTERNS = (
    re.compile(r'Describe[A-Za-z]+'),
    re.compile(r'[a-z]+:[A-Z][A-Za-z]+'),
)


def find_internal_hits(text, allow_setup_command=False):
    """Return internal token/API-name hits (only categories of hits, no redaction)."""
    value = text or ''
    if allow_setup_command:
        value = value.replace(ALLOWED_SETUP_COMMAND, '')
    hits = []
    for token in INTERNAL_TOKENS:
        if token in value and token not in hits:
            hits.append(token)
    for pattern in API_NAME_PATTERNS:
        match = pattern.search(value)
        if match is not None and match.group(0) not in hits:
            hits.append(match.group(0))
    return hits
