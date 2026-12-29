#!/usr/bin/env python3
"""截图证据构造（离线 / 不存原图 / 不调用 VLM / 零执行）。

把已验证的截图字段响应转成证据记录：
- 来源固定 screenshot / user_supplied / confidence_cap=probable；
- 只保留请求声明的字段；
- 不接收原图或 URL，只接收 sha256；
- 命中 AK/PEM/手机号/邮箱形态时拒绝，不回显值；
- 不写文件、不联网、不调用 OCR/VLM。
"""
import json
import os
import re
import sys

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import evidence_request as R

SHA_RE = re.compile(r'^sha256:[0-9a-f]{64}$')
CAPTURED_RE = re.compile(r'^\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?)?$')
SENSITIVE = (
    ('secret/suspected-access-key', re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{6,30}(?![A-Za-z0-9])')),
    ('secret/pem', re.compile(r'-----BEGIN [A-Z0-9 ]*-----')),
    ('pii/mobile', re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('pii/email', re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')),
)


def _sensitive_fields(fields):
    hits = []
    for field, value in sorted(fields.items()):
        if not isinstance(value, str):
            continue
        for _code, pattern in SENSITIVE:
            if pattern.search(value):
                hits.append(field)
                break
    return hits


def sensitive_fields(fields):
    """公开入口：返回命中敏感形态（AK/PEM/手机号/邮箱）的字段名。

    只回字段名、不回显值；供 screenshot_guide 在校验阶段复用同一口径。
    不改变 make_evidence 的既有行为。
    """
    if not isinstance(fields, dict):
        return []
    return _sensitive_fields(fields)


def make_evidence(request, response, screenshot_sha256, captured_at, target=None):
    sources = R.load_sources()
    screenshot_source = sources['sources']['screenshot']
    if screenshot_source['confidence_cap'] != 'probable' \
            or screenshot_source['provenance'] != 'user_supplied':
        return {'ok': False, 'reason': 'evidence/bad-source-policy'}
    if not isinstance(screenshot_sha256, str) or not SHA_RE.match(screenshot_sha256):
        return {'ok': False, 'reason': 'evidence/bad-sha256'}
    if not isinstance(captured_at, str) or not CAPTURED_RE.match(captured_at):
        return {'ok': False, 'reason': 'evidence/bad-captured-at'}
    validated = R.validate_response(request, response)
    if not validated.get('ok'):
        return {'ok': False, 'reason': validated.get('reason', 'evidence/bad-response')}
    if not validated.get('accepted'):
        return {'ok': False, 'reason': 'evidence/response-not-accepted',
                'missing_fields': validated.get('missing_fields', []),
                'invalid_fields': validated.get('invalid_fields', []),
                'low_confidence_fields': validated.get('low_confidence_fields', [])}
    fields = {name: item['value'] for name, item in validated['fields'].items()}
    hits = _sensitive_fields(fields)
    if hits:
        return {'ok': False, 'reason': 'evidence/sensitive-field',
                'fields': sorted(hits)}
    if target is None:
        target = {'domain': None, 'account_binding': None}
    if not isinstance(target, dict) or set(target) - {'domain', 'account_binding'}:
        return {'ok': False, 'reason': 'evidence/bad-target'}
    extraction = response.get('extraction') if isinstance(response.get('extraction'), dict) else {}
    method = extraction.get('method') if extraction.get('method') in ('vlm', 'ocr', 'human') else 'vlm'
    confidences = [item['confidence'] for item in validated['fields'].values()]
    rank = {'low': 0, 'medium': 1, 'high': 2}
    overall = min(confidences, key=lambda value: rank.get(value, 0)) if confidences else 'low'
    return {
        'ok': True,
        'evidence': {
            'schema': 'cdn-screenshot-evidence/1',
            'source_type': 'screenshot',
            'provenance': 'user_supplied',
            'confidence_cap': 'probable',
            'request_id': request['request_id'],
            'target': {'domain': target.get('domain'), 'account_binding': target.get('account_binding')},
            'captured_at': captured_at,
            'screenshot_sha256': screenshot_sha256,
            'fields': fields,
            'extraction': {'method': method, 'overall_confidence': overall},
            'redactions': list(request.get('redaction', [])),
        },
    }


def to_p5a_record(evidence, evidence_id=None):
    """截图证据 -> 证据记录（source_type=screenshot, api_ref=null）。

    只做结构转换，不校验 API 注册表；调用方应再用 evidence_engine.Evidence 校验。
    screenshot evidence 最高 probable，不能支撑 config_verified。
    """
    if not isinstance(evidence, dict) or evidence.get('schema') != 'cdn-screenshot-evidence/1':
        return {'ok': False, 'reason': 'evidence/bad-screenshot-evidence'}
    sha = evidence.get('screenshot_sha256')
    if not isinstance(sha, str) or not SHA_RE.match(sha):
        return {'ok': False, 'reason': 'evidence/bad-sha256'}
    target = evidence.get('target')
    if not isinstance(target, dict):
        return {'ok': False, 'reason': 'evidence/bad-target'}
    raw = sha.split(':', 1)[1][:16]
    eid = evidence_id or ('shot-' + '-'.join(raw[i:i + 4] for i in range(0, 16, 4)))
    record = {
        'id': eid,
        'api_ref': None,
        'source_type': 'screenshot',
        'source_ref': sha,
        'target': {'domain': target.get('domain'),
                   'account_binding': target.get('account_binding')},
        'collected_at': evidence.get('captured_at'),
        'valid_until': None,
        'status': 'ok',
        'pagination': {'complete': True, 'page_count': 1},
        'fields': dict(evidence.get('fields') or {}),
        'provenance': 'user_supplied',
        'request_id': None,
        'error_code': None,
        'redactions': list(evidence.get('redactions') or []),
    }
    return {'ok': True, 'evidence': record}
