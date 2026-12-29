#!/usr/bin/env python3
"""截图证据请求与响应校验（离线 / 不读图 / 不调用 VLM / 零执行）。

职责：
1. 读取并校验 evidence-sources.json / screenshot-fields.json；
2. 按场景/请求生成固定 EvidenceRequest；
3. 校验 Agent/VLM 返回的结构化字段：缺失、非法值、低置信 -> 重截；
4. 不读取图片、不做 OCR/VLM、不写文件、不联网。
"""
import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES_REL = 'references/evidence-sources.json'
FIELDS_REL = 'references/screenshot-fields.json'

SOURCE_KEYS = {'provenance', 'confidence_cap', 'ttl', 'read_only'}
SOURCE_NAMES = {'api', 'dns_provider', 'dns_public', 'console_observed',
                'log_observed', 'screenshot', 'text'}
PROVENANCE = {'observed', 'user_supplied'}
CONFIDENCE = {'confirmed': 2, 'probable': 1, 'unverified': 0}
REQUEST_KEYS = {'request_id', 'ui_path', 'fields', 'why', 'validation',
                'redaction', 'fallback'}
CONFIDENCE_VALUES = {'high', 'medium', 'low'}
REQUEST_ID_RE = re.compile(r'^[a-z][a-z0-9-]{2,63}$')


class EvidenceRequestError(ValueError):
    def __init__(self, reason, detail=None):
        self.reason = reason
        self.detail = detail or {}
        super().__init__(reason)


def load_json(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise EvidenceRequestError('input/unreadable', {'path': os.path.basename(path)})


def load_sources(path=None):
    doc = load_json(path or os.path.join(BASE, *SOURCES_REL.split('/')))
    validate_sources(doc)
    return doc


def validate_sources(doc):
    if not isinstance(doc, dict) or set(doc) != {'schema', 'sources'}:
        raise EvidenceRequestError('sources/bad-top-level')
    if doc['schema'] != 'cdn-evidence-sources/1':
        raise EvidenceRequestError('sources/bad-schema')
    sources = doc['sources']
    if not isinstance(sources, dict) or set(sources) != SOURCE_NAMES:
        raise EvidenceRequestError('sources/bad-names')
    for name, entry in sources.items():
        if not isinstance(entry, dict) or set(entry) != SOURCE_KEYS:
            raise EvidenceRequestError('sources/bad-entry', {'source': name})
        if entry['provenance'] not in PROVENANCE:
            raise EvidenceRequestError('sources/bad-provenance', {'source': name})
        if entry['confidence_cap'] not in CONFIDENCE:
            raise EvidenceRequestError('sources/bad-confidence', {'source': name})
        if isinstance(entry['ttl'], bool) or not isinstance(entry['ttl'], int) \
                or entry['ttl'] < 0:
            raise EvidenceRequestError('sources/bad-ttl', {'source': name})
        if entry['read_only'] is not True:
            raise EvidenceRequestError('sources/not-read-only', {'source': name})
    if sources['screenshot']['confidence_cap'] == 'confirmed':
        raise EvidenceRequestError('sources/screenshot-too-strong')
    if sources['text']['confidence_cap'] == 'confirmed':
        raise EvidenceRequestError('sources/text-too-strong')
    return doc


def load_fields(path=None):
    doc = load_json(path or os.path.join(BASE, *FIELDS_REL.split('/')))
    validate_fields(doc)
    return doc


def validate_fields(doc):
    if not isinstance(doc, dict) or set(doc) != {'schema', 'scenarios'}:
        raise EvidenceRequestError('fields/bad-top-level')
    if doc['schema'] != 'cdn-screenshot-fields/1':
        raise EvidenceRequestError('fields/bad-schema')
    scenarios = doc['scenarios']
    if not isinstance(scenarios, dict) or not scenarios:
        raise EvidenceRequestError('fields/bad-scenarios')
    for scenario, body in scenarios.items():
        if not isinstance(body, dict) or set(body) != {'status', 'requests'}:
            raise EvidenceRequestError('fields/bad-scenario', {'scenario': scenario})
        if body['status'] not in ('draft', 'reviewed'):
            raise EvidenceRequestError('fields/bad-status', {'scenario': scenario})
        requests = body['requests']
        if not isinstance(requests, list) or not requests:
            raise EvidenceRequestError('fields/bad-requests', {'scenario': scenario})
        seen = set()
        for request in requests:
            if not isinstance(request, dict) or set(request) != REQUEST_KEYS:
                raise EvidenceRequestError('fields/bad-request', {'scenario': scenario})
            rid = request['request_id']
            if not isinstance(rid, str) or not REQUEST_ID_RE.match(rid) or rid in seen:
                raise EvidenceRequestError('fields/bad-request-id', {'request_id': rid})
            seen.add(rid)
            if not isinstance(request['ui_path'], str) or not request['ui_path'].strip():
                raise EvidenceRequestError('fields/bad-ui-path', {'request_id': rid})
            fields = request['fields']
            if not isinstance(fields, list) or not fields or any(
                    not isinstance(item, str) or not item.strip() for item in fields):
                raise EvidenceRequestError('fields/bad-fields', {'request_id': rid})
            if len(set(fields)) != len(fields):
                raise EvidenceRequestError('fields/duplicate-field', {'request_id': rid})
            validation = request['validation']
            if not isinstance(validation, dict) or set(validation) != set(fields):
                raise EvidenceRequestError('fields/bad-validation', {'request_id': rid})
            for field, rule in validation.items():
                if not isinstance(rule, dict) or set(rule) - {'type', 'non_empty', 'values'}:
                    raise EvidenceRequestError('fields/bad-rule', {'request_id': rid, 'field': field})
                if rule.get('type') not in ('string', 'enum'):
                    raise EvidenceRequestError('fields/bad-rule-type', {'request_id': rid, 'field': field})
                if rule.get('type') == 'enum':
                    values = rule.get('values')
                    if not isinstance(values, list) or not values or any(
                            not isinstance(item, str) or not item for item in values):
                        raise EvidenceRequestError('fields/bad-enum', {'request_id': rid, 'field': field})
            redaction = request['redaction']
            if not isinstance(redaction, list) or not redaction:
                raise EvidenceRequestError('fields/bad-redaction', {'request_id': rid})
            fallback = request['fallback']
            if not isinstance(fallback, list) or any(
                    not isinstance(item, str) or not item for item in fallback):
                raise EvidenceRequestError('fields/bad-fallback', {'request_id': rid})
    return doc


def build_request(fields_doc, scenario, request_id, missing_fields):
    validate_fields(fields_doc)
    body = fields_doc['scenarios'].get(scenario)
    if body is None:
        raise EvidenceRequestError('request/unknown-scenario', {'scenario': scenario})
    request = next((item for item in body['requests']
                    if item['request_id'] == request_id), None)
    if request is None:
        raise EvidenceRequestError('request/unknown-request', {'request_id': request_id})
    if not isinstance(missing_fields, list) or any(
            not isinstance(item, str) for item in missing_fields):
        raise EvidenceRequestError('request/bad-missing-fields')
    unknown = sorted(set(missing_fields) - set(request['fields']))
    if unknown:
        raise EvidenceRequestError('request/missing-not-declared', {'fields': unknown})
    out = json.loads(json.dumps(request, ensure_ascii=False))
    out['missing_fields'] = list(missing_fields)
    return out


def _field_value(entry):
    if isinstance(entry, dict):
        if set(entry) - {'value', 'confidence', 'note'}:
            return None, None, 'bad-shape'
        value = entry.get('value')
        confidence = entry.get('confidence', 'high')
        return value, confidence, None
    return entry, 'high', None


def validate_response(request, response):
    if not isinstance(request, dict) or 'request_id' not in request \
            or 'fields' not in request or 'validation' not in request:
        return {'ok': False, 'reason': 'response/bad-request'}
    if not isinstance(response, dict):
        return {'ok': False, 'reason': 'response/not-object'}
    if response.get('request_id') != request['request_id']:
        return {'ok': False, 'reason': 'response/request-id-mismatch'}
    observed = response.get('observed_fields')
    if not isinstance(observed, dict):
        return {'ok': False, 'reason': 'response/bad-observed-fields'}
    if set(observed) - set(request['fields']):
        return {'ok': False, 'reason': 'response/unknown-field',
                'fields': sorted(set(observed) - set(request['fields']))}
    missing = []
    invalid = []
    low = []
    fields = {}
    for field in request['fields']:
        entry = observed.get(field)
        value, confidence, shape_reason = _field_value(entry)
        if shape_reason:
            invalid.append(field)
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
            continue
        rule = request['validation'][field]
        if not isinstance(value, str):
            invalid.append(field)
            continue
        if rule.get('non_empty') and not value.strip():
            invalid.append(field)
            continue
        if rule.get('type') == 'enum' and value not in rule.get('values', []):
            invalid.append(field)
            continue
        if confidence not in CONFIDENCE_VALUES:
            invalid.append(field)
            continue
        if confidence == 'low':
            low.append(field)
        fields[field] = {'value': value, 'confidence': confidence}
    accepted = not missing and not invalid and not low
    return {
        'ok': True,
        'accepted': accepted,
        'request_id': request['request_id'],
        'fields': fields,
        'missing_fields': sorted(missing),
        'invalid_fields': sorted(invalid),
        'low_confidence_fields': sorted(low),
        'needs_recapture': not accepted,
    }
