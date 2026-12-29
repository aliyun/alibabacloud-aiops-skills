#!/usr/bin/env python3
"""文档步骤渲染（离线 / 只读 / 零执行）。

- 步骤来自 references/guide-steps.json；
- verified 步骤必须精确命中 references/doc-anchors.json 的已验证 URL；
- draft 步骤可渲染但标记 draft=true，不得进入生产指引；
- 只渲染固定模板，不执行点击/写，不联网。

本模块是离线文档步骤渲染器，输出的是步骤片段（不含完整对客首行），不得直接作为
最终对客 answer 发送；步骤文案已改用 v3「动作与验证说明」项，不再使用旧标签。
"""
import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS_REL = 'references/guide-steps.json'
ANCHORS_REL = 'references/doc-anchors.json'
STEP_KEYS = {'step_id', 'title', 'ui_path', 'fields', 'expected',
             'rollback', 'doc_ref', 'status', 'last_verified'}
STATUSES = ('draft', 'verified')
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
PLACEHOLDER_RE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')


class GuideError(ValueError):
    def __init__(self, reason, detail=None):
        self.reason = reason
        self.detail = detail or {}
        super().__init__(reason)


def _load(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        raise GuideError('guide/unreadable', {'path': os.path.basename(path)})


def load_steps(path=None):
    doc = _load(path or os.path.join(BASE, *STEPS_REL.split('/')))
    validate_steps(doc)
    return doc


def load_anchors(path=None):
    doc = _load(path or os.path.join(BASE, *ANCHORS_REL.split('/')))
    if not isinstance(doc, dict) or doc.get('schema') != 'doc-anchors/1':
        raise GuideError('guide/bad-anchors')
    return doc


def validate_steps(doc):
    if not isinstance(doc, dict) or set(doc) != {'schema', 'steps'}:
        raise GuideError('guide/bad-top-level')
    if doc['schema'] != 'cdn-guide-steps/1':
        raise GuideError('guide/bad-schema')
    steps = doc['steps']
    if not isinstance(steps, list) or not steps:
        raise GuideError('guide/bad-steps')
    seen = set()
    for step in steps:
        if not isinstance(step, dict) or set(step) != STEP_KEYS:
            raise GuideError('guide/bad-step')
        sid = step['step_id']
        if not isinstance(sid, str) or not sid or sid in seen:
            raise GuideError('guide/bad-step-id')
        seen.add(sid)
        if step['status'] not in STATUSES:
            raise GuideError('guide/bad-status', {'step_id': sid})
        for key in ('title', 'ui_path', 'expected', 'rollback'):
            if not isinstance(step[key], str) or not step[key].strip():
                raise GuideError('guide/bad-text', {'step_id': sid, 'field': key})
        fields = step['fields']
        if not isinstance(fields, list) or not fields or any(
                not isinstance(item, str) or not item.strip() for item in fields):
            raise GuideError('guide/bad-fields', {'step_id': sid})
        ref = step['doc_ref']
        if ref is not None and (not isinstance(ref, str) or not ref.startswith('https://')):
            raise GuideError('guide/bad-doc-ref', {'step_id': sid})
        if not isinstance(step['last_verified'], str) or not DATE_RE.match(step['last_verified']):
            raise GuideError('guide/bad-date', {'step_id': sid})
    return doc


def _verified_urls(anchors_doc):
    urls = set()
    anchors = anchors_doc.get('anchors') if isinstance(anchors_doc, dict) else None
    if isinstance(anchors, list):
        for item in anchors:
            if isinstance(item, dict) and item.get('status') == 'verified' \
                    and isinstance(item.get('url'), str):
                urls.add(item['url'])
    citations = anchors_doc.get('verified_citations') if isinstance(anchors_doc, dict) else None
    if isinstance(citations, list):
        for item in citations:
            if isinstance(item, dict) and isinstance(item.get('url'), str):
                urls.add(item['url'])
    return urls


def _render(text, facts, step_id):
    try:
        return text.format_map(facts)
    except KeyError as exc:
        raise GuideError('guide/missing-fact',
                         {'step_id': step_id, 'fact': str(exc).strip("'")})


def render_steps(step_ids, facts, steps_doc=None, anchors_doc=None):
    if not isinstance(step_ids, list) or not step_ids or any(
            not isinstance(item, str) or not item for item in step_ids):
        raise GuideError('guide/bad-step-ids')
    if not isinstance(facts, dict):
        raise GuideError('guide/bad-facts')
    steps_doc = steps_doc if steps_doc is not None else load_steps()
    anchors_doc = anchors_doc if anchors_doc is not None else load_anchors()
    validate_steps(steps_doc)
    verified_urls = _verified_urls(anchors_doc)
    by_id = {step['step_id']: step for step in steps_doc['steps']}
    rendered = []
    has_draft = False
    for sid in step_ids:
        step = by_id.get(sid)
        if step is None:
            raise GuideError('guide/unknown-step', {'step_id': sid})
        if step['status'] == 'verified':
            if not step['doc_ref'] or step['doc_ref'] not in verified_urls:
                raise GuideError('guide/unverified-doc-ref', {'step_id': sid})
        else:
            has_draft = True
        lines = [
            _render(step['title'], facts, sid),
            '动作与验证说明：',
            '在' + _render(step['ui_path'], facts, sid) + '填写/核对：'
            + '、'.join(_render(item, facts, sid) for item in step['fields']),
            '完成后核对：' + _render(step['expected'], facts, sid),
            '如需回退：' + _render(step['rollback'], facts, sid),
        ]
        if step['doc_ref']:
            lines.append('参考文档：' + step['doc_ref'])
        rendered.append({
            'step_id': sid,
            'text': '\n'.join(lines),
            'status': step['status'],
            'draft': step['status'] == 'draft',
            'doc_ref': step['doc_ref'],
        })
    return {'ok': True, 'steps': rendered, 'draft': has_draft, 'executed': False}
