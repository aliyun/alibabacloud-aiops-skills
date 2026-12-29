#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用场景结论引擎。

输入：场景事实 + 已校验证据记录 + 场景 spec。
输出：统一对客「诊断结果 + 诊断报告 + 下一步」文本（customer_report 渲染）。
不联网、不执行动作；status/missing 等结构化字段语义不变。
"""
import json
import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import customer_report  # noqa: E402

SPEC_DIR = os.path.join(os.path.dirname(HERE), 'references', 'scenarios')
STATUS_LABELS = {'confirmed': '已确认', 'probable': '较可能', 'unverified': '证据不足'}
STATUSES = tuple(STATUS_LABELS)
OPS = ('eq', 'ne', 'in', 'truthy', 'falsy', 'exists', 'missing')
# 结论可选 report 对象的封闭键集（对客小报告字段；reason 必填，其余按需）。
# v3：basis 为证据→结论推理句，与 finding 合并渲染到卡内「发现与依据」小标题。
REPORT_KEYS = {'finding', 'basis', 'reason', 'limits', 'action_verify', 'followup'}

# 场景引擎只拿到派生事实；原始 facts 与观测 area 通过短生命周期上下文传入，
# 由 render() 交给 derive_details（不改各引擎既有 diagnose(fact, records, domain) 契约）。
_DETAIL_CONTEXT = ContextVar('scenario_detail_context', default=None)


@contextmanager
def detail_context(facts=None, area=None):
    """在当前调用期间绑定原始 facts 与场景观测 area；退出即恢复，不跨调用泄漏。"""
    token = _DETAIL_CONTEXT.set({'facts': facts, 'area': area})
    try:
        yield
    finally:
        _DETAIL_CONTEXT.reset(token)


def load_spec(name):
    with open(os.path.join(SPEC_DIR, name + '.json'), encoding='utf-8') as handle:
        return json.load(handle)


def _scalar(value):
    return isinstance(value, (str, int, float, bool)) or value is None


def validate_spec(spec):
    issues = []
    if not isinstance(spec, dict):
        return ['spec/not-object']
    for key in ('schema', 'id', 'title', 'conclusions'):
        if key not in spec:
            issues.append('spec/missing:' + key)
    if spec.get('schema') != 'cdn-scenario-spec/1':
        issues.append('spec/schema')
    conclusions = spec.get('conclusions')
    if not isinstance(conclusions, list) or not conclusions:
        return issues + ['spec/conclusions']
    seen = set()
    for pos, item in enumerate(conclusions):
        tag = 'conclusions[%d]' % pos
        if not isinstance(item, dict):
            issues.append(tag + '/not-object')
            continue
        for key in ('id', 'priority', 'status', 'when', 'cause', 'next_step'):
            if key not in item:
                issues.append(tag + '/missing:' + key)
        cid = item.get('id')
        if not isinstance(cid, str) or not cid:
            issues.append(tag + '/id')
        elif cid in seen:
            issues.append(tag + '/duplicate')
        seen.add(cid)
        if not isinstance(item.get('priority'), int) or isinstance(item.get('priority'), bool):
            issues.append(tag + '/priority')
        if item.get('status') not in STATUSES:
            issues.append(tag + '/status')
        if not isinstance(item.get('cause'), str) or not item['cause'].strip():
            issues.append(tag + '/cause')
        if not isinstance(item.get('next_step'), str) or not item['next_step'].strip():
            issues.append(tag + '/next-step')
        if 'result' in item:
            if not isinstance(item['result'], str) or not item['result'].strip():
                issues.append(tag + '/result')
        report = item.get('report')
        if report is not None:
            if not isinstance(report, dict):
                issues.append(tag + '/report')
            else:
                if set(report) - REPORT_KEYS:
                    issues.append(tag + '/report-keys')
                if not isinstance(report.get('reason'), str) or not report['reason'].strip():
                    issues.append(tag + '/report-reason')
                for key in ('finding', 'basis', 'limits', 'followup'):
                    if key in report and (not isinstance(report[key], str)
                                          or not report[key].strip()):
                        issues.append(tag + '/report-' + key)
                if 'action_verify' in report:
                    av = report['action_verify']
                    av_ok = (isinstance(av, str) and bool(av.strip())) or (
                        isinstance(av, list) and bool(av)
                        and all(isinstance(x, str) and x.strip() for x in av))
                    if not av_ok:
                        issues.append(tag + '/report-action-verify')
        when = item.get('when')
        if not isinstance(when, dict):
            issues.append(tag + '/when')
            continue
        if set(when) - {'all', 'any'}:
            issues.append(tag + '/when-keys')
        for group in ('all', 'any'):
            for pred in when.get(group, []):
                if not isinstance(pred, dict):
                    issues.append(tag + '/predicate')
                    continue
                if pred.get('op') not in OPS:
                    issues.append(tag + '/op')
                if 'fact' not in pred:
                    issues.append(tag + '/fact')
                if pred.get('op') in ('eq', 'ne', 'in') and 'value' not in pred:
                    issues.append(tag + '/value')
    return issues


def _present(facts, key):
    return key in facts and facts[key] is not None


def matches(pred, facts):
    if not isinstance(pred, dict):
        return False
    fact = pred.get('fact')
    op = pred.get('op')
    present = _present(facts, fact)
    if op == 'exists':
        return present
    if op == 'missing':
        return not present
    if op == 'truthy':
        return present and bool(facts[fact])
    if op == 'falsy':
        return not present or not bool(facts[fact])
    if op == 'eq':
        return present and facts[fact] == pred.get('value')
    if op == 'ne':
        return present and facts[fact] != pred.get('value')
    if op == 'in':
        return present and facts[fact] in pred.get('value', [])
    return False


def matches_when(when, facts):
    if 'all' in when and not all(matches(pred, facts) for pred in when['all']):
        return False
    if 'any' in when and not any(matches(pred, facts) for pred in when['any']):
        return False
    return True


def _labels(records, spec):
    mapping = spec.get('evidence_labels') or {}
    out = []
    for record in records:
        if not isinstance(record, dict):
            continue
        status = record.get('status')
        if status is not None and status != 'ok':
            continue
        key = record.get('source_type') or record.get('api_ref')
        label = mapping.get(key)
        if label and label not in out:
            out.append(label)
    return out


def render(item, records, spec, facts=None, area=None):
    labels = _labels(records, spec)
    report = item.get('report') or {}
    missing = item.get('missing') or []
    followup = report.get('followup')
    if not followup and missing:
        followup = '为便于进一步判断，请问您能否提供' + '、'.join(missing) + '？'
    # v3：链路与详情从证据记录确定性派生（逐行步骤 / 核查明细 / 关键观测白名单）。
    # 原始 facts 与 area 由 detail_context 传入；无记录时 chain/details 均为 None。
    chain = customer_report.derive_chain(records)
    ctx = _DETAIL_CONTEXT.get() or {}
    source_facts = ctx.get('facts')
    if not isinstance(source_facts, dict):
        source_facts = facts
    detail_area = ctx.get('area') or area
    if not detail_area:
        for record in records or []:
            if isinstance(record, dict) and record.get('area'):
                detail_area = record.get('area')
                break
    details = customer_report.derive_details(
        records, facts=source_facts, area=detail_area)
    finding_parts = [report.get('finding'), report.get('basis')]
    finding = [part for part in finding_parts
               if isinstance(part, str) and part.strip()] or None
    answer = customer_report.build(
        result=item.get('result') or item['cause'],
        checked=labels,
        finding=finding,
        reason=report.get('reason'),
        action_verify=report.get('action_verify'),
        limits=report.get('limits'),
        next_step=item['next_step'],
        followup=followup,
        chain=chain,
        details=details)
    # 字数校验拒绝（仍超限）-> 回退固定安全模板，不输出半份/超长结论。
    if answer is None:
        answer = customer_report.SAFE_FALLBACK
    return {'conclusion_id': item['id'], 'status': item['status'],
            'answer': answer, 'evidence_labels': labels,
            'missing': list(missing)}


def diagnose(facts, records, spec):
    issues = validate_spec(spec)
    if issues:
        raise ValueError('invalid scenario spec: ' + ','.join(issues))
    ordered = sorted(spec['conclusions'], key=lambda item: (-item['priority'], item['id']))
    for item in ordered:
        if matches_when(item['when'], facts):
            return render(item, records, spec, facts=facts)
    raise ValueError('scenario spec has no fallback conclusion')
