#!/usr/bin/env python3
"""条件映射器（离线库 / 仅内存 / 零执行 / Python 3.9 标准库）。

把场景卡片里的“条件字符串”翻译成证据引擎可评估的结构化谓词：

    条件字符串 -> 受控条件注册表（人工 review）-> {id, evidence, field, op, value}
               -> evidence_engine 三值评估 -> TRUE / FALSE / UNKNOWN

公开函数（全部 fail-closed，不抛裸异常到宿主）：
    load_registry(path=None) -> {'ok', 'schema', 'conditions', 'issues'}
    map_condition(cond, store, registry, now, target, account_binding) -> (cond, issue|None)
    map_hypothesis(hypothesis, store, registry, now, target, account_binding) -> dict
    map_when(when, store, registry, now, target, account_binding) -> (when, issue|None)
    resolve_plan(plan_steps, store, registry, now, target, account_binding) -> dict

条件注册表 cdn-condition-registry/1（封闭，顶层只允许 schema/conditions）：
    {"schema": "cdn-condition-registry/1",
     "conditions": {"<condition_id>": {"status": "reviewed|draft",
                                       "api_ref": "<API 注册表 kind=read 接口>",
                                       "field": "<fields 内点路径>",
                                       "op": "equals|not_equals|in|gt|lt|exists",
                                       "value": <按证据谓词规则，exists 可省略>}}}
    - condition_id 必须匹配 ^[a-z][a-z0-9_]{2,63}$，不得重复（JSON 重复键即拒绝）；
    - 只有 status=reviewed 的条件才能支撑 confirmed；draft 一律保持未解析（UNKNOWN）；
    - 任一条目非法 / api_ref 未登记或为写接口 / 命中密钥形态 / 超长 -> 整份注册表拒绝加载；
    - 生产注册表 references/condition-registry.json 只收录人工 review 通过的真实
      条件，且与 active 卡片引用条件一致；synthetic_* 与测试占位条件只允许出现在
      tempfile 测试注册表里。

映射口径：
    - 未登记 id -> 保留原字符串 + condition/unregistered；
    - status != reviewed -> 保留原字符串 + condition/unreviewed；
    - 注册表不可读/非法 -> 保留原字符串 + condition/registry-unavailable；
    - reviewed 且登记 -> 取该 api_ref 下 usable() 为真、target/account 精确匹配的最新证据
      （collected_at 降序，同刻按 id 升序），生成结构化谓词；
    - 找不到可用证据 -> 生成 evidence='missing-<slug>' 占位谓词 + condition/evidence-missing；
      引擎对缺失证据恒 UNKNOWN，绝不猜 FALSE；
    - 已是对象的条件 -> 原样交引擎校验；不合法记 condition/bad-condition，不中断其他条件。

边界：
    - 不联网、不调用云 API、不读凭证、不写任何文件、不起子进程、不执行任何读取；
    - 只读 references/condition-registry.json 与（经 evidence_engine）references/api-registry.json；
    - 普通 import evidence_engine（离线消费方白名单已登记），不用 importlib/sys.modules 绕过守卫；
    - 不 import 任何运行时模块（diagnose / evidence / capability / pipeline_v2 等）；
    - 不写业务规则：谓词全部来自注册表，本模块只做受控翻译与证据选择。
"""
import copy
import json
import os
import re
import sys

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import evidence_engine

REPO_ROOT = os.path.dirname(_SDIR)
REGISTRY_REL = 'references/condition-registry.json'

SCHEMA_ID = 'cdn-condition-registry/1'
TOP_KEYS = {'schema', 'conditions'}
ENTRY_KEYS = {'status', 'api_ref', 'source_type', 'field', 'op', 'value',
              'other_api_ref', 'other_source_type', 'other_field'}
ENTRY_REQUIRED = {'status', 'field', 'op'}
STATUSES = ('reviewed', 'draft')
GROUPS = ('support_conditions', 'refute_conditions', 'unknown_conditions')

CONDITION_ID_RE = re.compile(r'^[a-z][a-z0-9_.]{2,63}$')
MAX_FIELD_LEN = 128
MAX_LABEL_LEN = 64
MISSING_PREFIX = 'missing-'
PROBE_EVIDENCE_ID = 'ev-registry-probe'

# 固定原因码（封闭集合；issue 只带码与字段路径，绝不回显原始值）。
REGISTRY_CODES = (
    'registry/unreadable', 'registry/bad-json', 'registry/not-object',
    'registry/unknown-field', 'registry/missing-field', 'registry/bad-schema',
    'registry/bad-type', 'registry/bad-id', 'registry/duplicate-id',
    'registry/bad-status', 'registry/bad-api-ref', 'registry/api-unregistered',
    'registry/api-not-read', 'registry/api-registry-unreadable',
    'registry/bad-field', 'registry/bad-op', 'registry/bad-value',
    'registry/bad-predicate', 'registry/array-too-long',
    'registry/string-too-long', 'registry/sensitive-shape',
)
CONDITION_CODES = (
    'condition/registry-unavailable', 'condition/unregistered',
    'condition/unreviewed', 'condition/evidence-missing',
    'condition/bad-condition', 'condition/bad-hypothesis',
    'condition/bad-when', 'condition/bad-input', 'condition/when-unknown',
)
PLAN_CODES = ('plan/bad-input', 'plan/bad-step', 'plan/step-skipped')

# 宿主安全网：任何输入非法都收敛成固定 issue，不抛裸异常。
_SAFE_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError,
                RecursionError, evidence_engine.EvidenceError)


def iss(code, field, message):
    return {'code': code, 'field': field, 'message': message}


def _issue(code, condition=None):
    return {'code': code, 'condition': condition}


def _plan_issue(code, step=None):
    return {'code': code, 'step': step}


def _label(value):
    """issue 里的条件/步骤标签：只接受短、无空白/控制字符的字符串，否则 None。"""
    if not isinstance(value, str) or not value or len(value) > MAX_LABEL_LEN:
        return None
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    return value


def _cond_label(cond):
    if isinstance(cond, dict):
        return _label(cond.get('id'))
    return _label(cond)


def _step_id(step):
    return _label(step.get('id')) if isinstance(step, dict) else None


def _normalize_now(now):
    try:
        return evidence_engine.normalize_now(now), None
    except (ValueError, TypeError):
        return None, iss('condition/bad-input', 'now',
                         'now 必须是 datetime 或 ISO 时间戳')


def _registry_ok(registry):
    return isinstance(registry, dict) and registry.get('ok') is True \
        and isinstance(registry.get('conditions'), dict)


def _store_ok(store):
    return store is not None and hasattr(store, 'by_api') and hasattr(store, 'get')


# --------------------------------------------------------------- registry

def _scan_text(text, path, issues):
    if len(text) > evidence_engine.MAX_STRING_LEN:
        issues.append(iss('registry/string-too-long', path,
                          '字符串长度超过 %d' % evidence_engine.MAX_STRING_LEN))
    for _code, label, pattern in evidence_engine.SECRET_PATTERNS:
        if pattern.search(text):
            issues.append(iss('registry/sensitive-shape', path,
                              '%s：命中即拒绝，值不回显' % label))


def _scan_strings(value, path, issues):
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            child = '%s.%s' % (path, key)
            if isinstance(key, str):
                _scan_text(key, child + '(key)', issues)
            _scan_strings(value[key], child, issues)
    elif isinstance(value, list):
        for pos, item in enumerate(value):
            _scan_strings(item, '%s[%d]' % (path, pos), issues)
    elif isinstance(value, str):
        _scan_text(value, path, issues)


def _field_errors(field, path):
    if not isinstance(field, str) or not field:
        return [iss('registry/bad-field', path, 'field 必须是非空字符串')]
    if len(field) > MAX_FIELD_LEN:
        return [iss('registry/bad-field', path,
                    'field 长度超过 %d' % MAX_FIELD_LEN)]
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in field):
        return [iss('registry/bad-field', path, 'field 不得含空白或控制字符')]
    return []


def _predicate_errors(entry, path):
    """value/op/field 规则与证据谓词完全一致：直接复用引擎校验器。"""
    probe = {'evidence': PROBE_EVIDENCE_ID, 'field': entry.get('field'),
             'op': entry.get('op')}
    if 'value' in entry:
        probe['value'] = entry['value']
    if 'other_field' in entry:
        probe['other_evidence'] = PROBE_EVIDENCE_ID
        probe['other_field'] = entry['other_field']
    mapping = {'condition/bad-value': 'registry/bad-value',
               'condition/bad-field': 'registry/bad-field',
               'condition/unknown-op': 'registry/bad-op'}
    issues = []
    for item in evidence_engine.validate_condition(probe, path):
        issues.append(iss(mapping.get(item['code'], 'registry/bad-predicate'),
                          item['field'], item['message']))
    value = entry.get('value')
    if entry.get('op') == 'in' and isinstance(value, list) \
            and len(value) > evidence_engine.MAX_ARRAY_ITEMS:
        issues.append(iss('registry/array-too-long', path + '.value',
                          '数组长度超过 %d' % evidence_engine.MAX_ARRAY_ITEMS))
    return issues


def _entry_errors(cid, entry, api_registry, path):
    issues = []
    if not CONDITION_ID_RE.match(cid):
        issues.append(iss('registry/bad-id', path,
                          '条件 id 必须匹配 ^[a-z][a-z0-9_]{2,63}$'))
    if not isinstance(entry, dict):
        issues.append(iss('registry/bad-type', path, '条件条目必须是 JSON 对象'))
        return issues
    for key in sorted(set(entry) - ENTRY_KEYS):
        issues.append(iss('registry/unknown-field', '%s.%s' % (path, key),
                          '未登记字段（封闭契约）'))
    for key in sorted(ENTRY_REQUIRED - set(entry)):
        issues.append(iss('registry/missing-field', '%s.%s' % (path, key),
                          '缺少必填字段'))
    if issues:
        return issues
    if entry['status'] not in STATUSES:
        issues.append(iss('registry/bad-status', path + '.status',
                          'status 必须是 %s 之一' % '/'.join(STATUSES)))
    api_ref = entry.get('api_ref')
    source_type = entry.get('source_type')
    if not api_ref and not source_type:
        issues.append(iss('registry/missing-source', path,
                          '必须提供 api_ref 或 source_type'))
    if api_ref:
        if not isinstance(api_ref, str) or not api_ref.strip():
            issues.append(iss('registry/bad-api-ref', path + '.api_ref',
                              'api_ref 必须是非空字符串'))
        elif not api_registry.get('ok'):
            issues.append(iss('registry/api-registry-unreadable', path + '.api_ref',
                              'API 注册表不可读，无法核验（fail-closed）'))
        elif api_ref not in api_registry['api_kind']:
            issues.append(iss('registry/api-unregistered', path + '.api_ref',
                              '未在 API 注册表登记'))
        elif api_registry['api_kind'][api_ref] != 'read':
            issues.append(iss('registry/api-not-read', path + '.api_ref',
                              '条件只能引用 kind=read 接口'))
    if source_type and source_type not in evidence_engine.SOURCE_TYPES:
        issues.append(iss('registry/bad-source-type', path + '.source_type',
                          'source_type 未登记'))
    if entry.get('op') in ('eq_other', 'ne_other'):
        if not entry.get('other_field'):
            issues.append(iss('registry/missing-other-field', path,
                              '跨证据比较需要 other_field'))
        if not entry.get('other_api_ref') and not entry.get('other_source_type'):
            issues.append(iss('registry/missing-other-source', path,
                              '跨证据比较需要 other_api_ref 或 other_source_type'))
    elif 'other_field' in entry or 'other_api_ref' in entry or 'other_source_type' in entry:
        issues.append(iss('registry/unexpected-other', path,
                          '只有 eq_other/ne_other 接受 other_* 字段'))
    other_api = entry.get('other_api_ref')
    if other_api:
        if other_api not in api_registry.get('api_kind', {}):
            issues.append(iss('registry/other-api-unregistered', path + '.other_api_ref',
                              'other_api_ref 未登记'))
        elif api_registry['api_kind'][other_api] != 'read':
            issues.append(iss('registry/other-api-not-read', path + '.other_api_ref',
                              'other_api_ref 必须是只读接口'))
    other_source = entry.get('other_source_type')
    if other_source and other_source not in evidence_engine.SOURCE_TYPES:
        issues.append(iss('registry/bad-other-source-type', path + '.other_source_type',
                          'other_source_type 未登记'))
    if 'other_field' in entry:
        issues.extend(_field_errors(entry['other_field'], path + '.other_field'))
    issues.extend(_field_errors(entry['field'], path + '.field'))
    if entry['op'] not in evidence_engine.OPS:
        issues.append(iss('registry/bad-op', path + '.op',
                          'op 必须是 %s 之一' % '/'.join(evidence_engine.OPS)))
    else:
        issues.extend(_predicate_errors(entry, path))
    _scan_strings(entry, path, issues)
    return issues


def load_registry(path=None):
    """读条件注册表。不可读 / 非法 -> ok=False + conditions={}（fail-closed）。

    返回 {'ok', 'schema', 'conditions', 'issues'}；conditions 为脱离输入的副本。
    任一条目非法即整份拒绝（不做“部分可用”的猜测）。
    """
    ctx = {'ok': False, 'schema': SCHEMA_ID, 'conditions': {}, 'issues': []}
    target = path if path is not None \
        else os.path.join(REPO_ROOT, *REGISTRY_REL.split('/'))
    api_registry = evidence_engine.load_registry()
    duplicates = []

    def pairs_hook(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                duplicates.append(key)
            out[key] = value
        return out

    try:
        with open(target, encoding='utf-8') as handle:
            doc = json.load(handle, object_pairs_hook=pairs_hook)
    except OSError:
        ctx['issues'].append(iss('registry/unreadable', REGISTRY_REL,
                                 '条件注册表读取失败（fail-closed）'))
        return ctx
    except (ValueError, RecursionError):
        ctx['issues'].append(iss('registry/bad-json', REGISTRY_REL,
                                 '条件注册表不是合法 JSON（fail-closed）'))
        return ctx
    if duplicates:
        ctx['issues'].append(iss('registry/duplicate-id', 'conditions',
                                 'JSON 对象存在重复键（条件 id 不得重复）'))
        return ctx
    if not isinstance(doc, dict):
        ctx['issues'].append(iss('registry/not-object', '(root)',
                                 '条件注册表顶层必须是 JSON 对象'))
        return ctx
    for key in sorted(set(doc) - TOP_KEYS):
        ctx['issues'].append(iss('registry/unknown-field', key,
                                 '未登记字段（封闭契约）'))
    for key in sorted(TOP_KEYS - set(doc)):
        ctx['issues'].append(iss('registry/missing-field', key, '缺少必填字段'))
    if ctx['issues']:
        return ctx
    if doc['schema'] != SCHEMA_ID:
        ctx['issues'].append(iss('registry/bad-schema', 'schema',
                                 'schema 必须精确等于 %s' % SCHEMA_ID))
        return ctx
    conditions = doc['conditions']
    if not isinstance(conditions, dict):
        ctx['issues'].append(iss('registry/bad-type', 'conditions',
                                 'conditions 必须是 JSON 对象'))
        return ctx
    issues = []
    for cid in sorted(conditions):
        issues.extend(_entry_errors(cid, conditions[cid], api_registry,
                                    'conditions.%s' % cid))
    if issues:
        ctx['issues'] = issues
        return ctx
    ctx['ok'] = True
    ctx['conditions'] = copy.deepcopy(conditions)
    return ctx


# -------------------------------------------------------------- condition

def _slug(api_ref):
    return re.sub(r'[^a-z0-9]+', '-', api_ref.lower()).strip('-') or 'api'


def _missing_evidence_id(store, api_ref):
    """缺证据占位 id：必须库内不存在，否则引擎会评估到真实证据（绝不猜测）。"""
    base = MISSING_PREFIX + _slug(api_ref)
    candidate = base
    suffix = 2
    while store.get(candidate) is not None and suffix <= 999:
        candidate = '%s-%d' % (base, suffix)
        suffix += 1
    return None if store.get(candidate) is not None else candidate


def _select_evidence(store, api_ref, moment, target, account_binding):
    """同 api_ref 下可用证据的最新一条：collected_at 降序，同刻按 id 升序。"""
    candidates = [item for item in store.by_api(api_ref)
                  if evidence_engine.usable(item, moment, target, account_binding)]
    if not candidates:
        return None
    ordered = sorted(candidates, key=lambda item: item.id)
    return max(ordered, key=lambda item: item.collected_at)


def _select_by_source(store, source_type, moment, target, account_binding):
    candidates = []
    for eid in store.ids():
        item = store.get(eid)
        if item is not None and getattr(item, 'source_type', None) == source_type \
                and evidence_engine.usable(item, moment, target, account_binding):
            candidates.append(item)
    if not candidates:
        return None
    ordered = sorted(candidates, key=lambda item: item.id)
    return max(ordered, key=lambda item: item.collected_at)


def _predicate(cid, entry, evidence_id, other_evidence_id=None):
    out = {'id': cid, 'evidence': evidence_id,
           'field': entry['field'], 'op': entry['op']}
    if 'value' in entry:
        out['value'] = copy.deepcopy(entry['value'])
    if other_evidence_id is not None:
        out['other_evidence'] = other_evidence_id
        out['other_field'] = entry['other_field']
    return out


def _map_condition(cond, store, registry, now, target, account_binding):
    moment, err = _normalize_now(now)
    if err is not None:
        return cond, err
    if isinstance(cond, dict):
        # 已是结构化谓词：原样交引擎校验；不合法只记 issue，不中断其他条件。
        issues = evidence_engine.validate_condition(cond)
        if issues:
            return cond, iss('condition/bad-condition', 'condition',
                             '对象条件不满足证据谓词契约（原因码见引擎校验）')
        return cond, None
    if not isinstance(cond, str) or not cond.strip():
        return cond, iss('condition/bad-condition', 'condition',
                         '条件必须是非空字符串或结构化谓词对象')
    if not _registry_ok(registry):
        return cond, iss('condition/registry-unavailable', 'condition',
                         '条件注册表不可读或非法，字符串条件保持未解析')
    if not _store_ok(store):
        return cond, iss('condition/bad-input', 'store',
                         'store 必须是 EvidenceStore（仅内存证据库）')
    entry = registry['conditions'].get(cond)
    if entry is None:
        return cond, iss('condition/unregistered', 'condition',
                         '条件 id 未在受控注册表登记')
    if entry.get('status') != 'reviewed':
        return cond, iss('condition/unreviewed', 'condition',
                         '条件未通过人工 review，不得支撑确定结论')
    selector = entry.get('api_ref') or entry.get('source_type')
    if entry.get('api_ref'):
        evidence = _select_evidence(store, entry['api_ref'], moment, target,
                                    account_binding)
    else:
        evidence = _select_by_source(store, entry['source_type'], moment, target,
                                     account_binding)
    other_id = None
    if entry.get('op') in ('eq_other', 'ne_other'):
        other_api = entry.get('other_api_ref')
        if other_api:
            other = _select_evidence(store, other_api, moment, target, account_binding)
        else:
            other = _select_by_source(store, entry.get('other_source_type'), moment,
                                      target, account_binding)
        if other is not None:
            other_id = other.id
        else:
            other_id = _missing_evidence_id(store, entry.get('other_api_ref') or
                                            entry.get('other_source_type') or 'other')
    if evidence is not None:
        return _predicate(cond, entry, evidence.id, other_id), None
    placeholder = _missing_evidence_id(store, selector)
    if placeholder is None:
        return cond, iss('condition/evidence-missing', 'condition',
                         '无可用证据且占位 id 冲突，保持未解析')
    return _predicate(cond, entry, placeholder, other_id), \
        iss('condition/evidence-missing', 'condition',
            '该条件引用的接口没有可用证据（引擎恒 UNKNOWN，不猜 FALSE）')


def map_condition(cond, store, registry, now, target=None, account_binding=None):
    """单条件映射。返回 (mapped_cond, issue|None)；不修改输入、不抛裸异常。"""
    try:
        return _map_condition(cond, store, registry, now, target, account_binding)
    except _SAFE_ERRORS:
        return cond, iss('condition/bad-input', 'condition',
                         '条件映射输入非法（固定原因码）')


# ------------------------------------------------------------- hypothesis

def _structural_errors(hypothesis):
    """只校验假设骨架（id/claim/三组数组/next_checks），条件逐条单独映射。"""
    probe = dict(hypothesis)
    for group in GROUPS:
        if isinstance(probe.get(group), list):
            probe[group] = []
    return evidence_engine.validate_hypothesis(probe)


def _map_hypothesis(hypothesis, store, registry, now, target, account_binding):
    out = {'hypothesis': None, 'issues': [], 'reviewed': False, 'mapped_all': False}
    if not isinstance(hypothesis, dict):
        out['issues'].append(_issue('condition/bad-hypothesis'))
        return out
    if _structural_errors(hypothesis):
        out['issues'].append(_issue('condition/bad-hypothesis',
                                    _label(hypothesis.get('id'))))
        return out
    mapped = copy.deepcopy(hypothesis)
    reviewed = True
    mapped_all = True
    for group in GROUPS:
        conditions = []
        for cond in hypothesis[group]:
            mapped_cond, issue = _map_condition(cond, store, registry, now,
                                                target, account_binding)
            conditions.append(mapped_cond)
            structured = isinstance(mapped_cond, dict) and (
                issue is None or issue['code'] == 'condition/evidence-missing')
            if not structured:
                reviewed = False
                mapped_all = False
            if issue is not None:
                out['issues'].append(_issue(issue['code'], _cond_label(cond)))
        mapped[group] = conditions
    out['hypothesis'] = mapped
    out['reviewed'] = reviewed
    out['mapped_all'] = mapped_all
    return out


def map_hypothesis(hypothesis, store, registry, now, target=None,
                   account_binding=None):
    """整条假设映射。返回 {hypothesis, issues, reviewed, mapped_all}。

    reviewed=True 仅当所有字符串条件都命中 reviewed 注册项（无字符串条件时为空真）；
    mapped_all=True 仅当所有条件都成为结构化谓词（含 missing 占位谓词）。
    """
    try:
        return _map_hypothesis(hypothesis, store, registry, now, target,
                               account_binding)
    except _SAFE_ERRORS:
        return {'hypothesis': None,
                'issues': [_issue('condition/bad-input')],
                'reviewed': False, 'mapped_all': False}


# ------------------------------------------------------------------- when

def _map_when(when, store, registry, now, target, account_binding):
    if isinstance(when, str) and when == 'always':
        return 'always', None
    if not isinstance(when, str) or not when.strip():
        return 'unknown', iss('condition/bad-when', 'when',
                              'when 必须是非空字符串条件')
    mapped, issue = _map_condition(when, store, registry, now, target,
                                   account_binding)
    if not isinstance(mapped, dict):
        return 'unknown', issue or iss('condition/bad-when', 'when',
                                       'when 条件无法解析')
    moment, err = _normalize_now(now)
    if err is not None:
        return 'unknown', err
    row = evidence_engine.evaluate_condition(mapped, store, moment, target,
                                             account_binding)
    if row['tri'] == evidence_engine.TRUE:
        return 'always', None
    if row['tri'] == evidence_engine.FALSE:
        return 'skip', None
    return 'unknown', issue or iss('condition/when-unknown', 'when',
                                   'when 条件三值为 UNKNOWN，不执行、不猜测')


def map_when(when, store, registry, now, target=None, account_binding=None):
    """计划步骤 when 解析：always / skip / unknown（+ 固定 issue）。"""
    try:
        return _map_when(when, store, registry, now, target, account_binding)
    except _SAFE_ERRORS:
        return 'unknown', iss('condition/bad-input', 'when',
                              'when 解析输入非法（固定原因码）')


# ------------------------------------------------------------------- plan

def _resolve_plan(plan_steps, store, registry, now, target, account_binding):
    out = {'steps': [], 'issues': [], 'executed': 0}
    if not isinstance(plan_steps, list):
        out['issues'].append(_plan_issue('plan/bad-input'))
        return out
    for step in plan_steps:
        if not isinstance(step, dict) or 'when' not in step:
            # 结构非法：原样保留，交 evidence_engine.plan_reads 拒绝（不猜测）。
            out['steps'].append(copy.deepcopy(step))
            out['issues'].append(_plan_issue('plan/bad-step', _step_id(step)))
            continue
        resolved, issue = _map_when(step['when'], store, registry, now, target,
                                    account_binding)
        if issue is not None:
            out['issues'].append(_plan_issue(issue['code'], _step_id(step)))
        if resolved == 'skip':
            out['issues'].append(_plan_issue('plan/step-skipped', _step_id(step)))
            continue
        kept = copy.deepcopy(step)
        if resolved == 'always':
            kept['when'] = 'always'
        out['steps'].append(kept)
    return out


def resolve_plan(plan_steps, store, registry, now, target=None,
                 account_binding=None):
    """解析单张卡的 evidence_plan：skip 丢弃、always 保留、unknown 保留原 when。

    不执行读取、不改变 store；executed 恒 0。结构校验由 evidence_engine.plan_reads 负责。
    """
    try:
        return _resolve_plan(plan_steps, store, registry, now, target,
                             account_binding)
    except _SAFE_ERRORS:
        return {'steps': [], 'issues': [_plan_issue('plan/bad-input')],
                'executed': 0}
