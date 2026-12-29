#!/usr/bin/env python3
"""证据模型与诊断引擎骨架（离线 / 仅内存 / 零执行 / Python 3.9 标准库）。

把“缺数据不等于否定事实、未验证不等于已解决”固化为可执行代码：
- 证据封闭契约校验（references/evidence-schema.json 为说明性 schema，本模块是权威）；
- 可用性判定：仅 status=ok + pagination.complete=true + 未过期 + 目标/账号精确匹配；
- 三值逻辑 TRUE/FALSE/UNKNOWN：缺证据、证据不可用、字段缺失、类型不符一律 UNKNOWN，绝不当 FALSE；
- 候选根因 Hypothesis：support/refute/unknown 三组条件 -> confirmed/probable/refuted/unverified；
- 验证层级 Verification：declared_grounded < config_verified < symptom_restored，不得跳级，缺证据即拒绝；
- 读取计划 plan_reads：只调度、不执行；when=always 才可判定“已被满足”，其他条件标记 condition_unparsed。

边界：
- 由 pipeline_v2 受控接入，并供 condition_map / output_gate 及离线消费方使用；
  diagnose.py / evidence.py 不直接 import 本模块；本模块也不 import 任何运行时模块；
- 不调用 aliyun 或任何云 API，不联网，不读取凭证，不写任何文件（EvidenceStore 仅内存，不落盘）；
- 只读 references/api-registry.json（API 注册表）做 api_ref 成员 / kind=read / 回读集合校验；
- 不写业务规则：谓词、假设、计划全部是通用结构；测试与示例只用合成值。

契约（封闭，未登记字段一律拒绝）：
- 证据记录：见 references/evidence-schema.json（12 字段）。
- 谓词条件：{id?, evidence, field, op, value?}；op ∈ equals/not_equals/in/gt/lt/exists；
  evidence = 证据 id；field = fields 内点路径；equals/not_equals 需标量 value（字符串/数字/布尔），
  in 需非空标量数组，gt/lt 需有限数字，exists 的 value 可省略（默认 true；false = “不存在”谓词）。
  也接受场景卡片的非空字符串条件：结构合法但语义不解析，恒 UNKNOWN（condition_unparsed）。
- 假设：{id, claim, support_conditions, refute_conditions, unknown_conditions, next_checks}（与场景卡片同名）。
- 验证请求：{level, evidence_ids, retest?}；retest = {baseline, retest}（两个证据 id，symptom_restored 必填）。
- 读取计划：步骤数组，步骤 = {id, purpose, api_ref, when, collects}（与场景卡片 evidence_plan 一致）。

用法：
    python3 -B scripts/evidence_engine.py --status [--json]
    python3 -B scripts/evidence_engine.py --validate-plan FILE [--json]
    python3 -B scripts/evidence_engine.py --eval-hypothesis FILE [--json]

--eval-hypothesis 输入文档（封闭）：
    {"hypothesis": {...}, "evidence": [证据记录...],
     "now": "ISO 时间（可选，缺省当前时间）", "target": "域名|null",
     "account_binding": "字符串|null"}

退出码：0 = 通过 / 正常返回（unverified/refuted 等是正常的评估结果，不是错误）；
1 = 输入非法或校验错误（固定原因码）；2 = 用法错误。
所有 JSON 输出 sort_keys；--status 不含时变字段，重复运行字节级一致。
"""
import argparse
import datetime
import json
import math
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY_REL = 'references/api-registry.json'

ENGINE_ID = 'cdn-evidence-engine/1'
SCHEMA_ID = 'cdn-evidence/1'

TRUE = 'TRUE'
FALSE = 'FALSE'
UNKNOWN = 'UNKNOWN'
TRI_VALUES = (TRUE, FALSE, UNKNOWN)

STATUSES = ('ok', 'denied', 'missing', 'timeout', 'not_found', 'parse_error', 'partial')
PROVENANCES = ('observed', 'user_supplied', 'official_rule')
SOURCE_TYPES = ('api', 'dns_provider', 'dns_public', 'console_observed',
                'log_observed', 'screenshot', 'text')
API_SOURCE_TYPES = ('api',)
NON_API_PROVENANCE = {'dns_provider': 'observed', 'dns_public': 'observed',
                      'console_observed': 'observed', 'log_observed': 'observed',
                      'screenshot': 'user_supplied', 'text': 'user_supplied'}
OPS = ('equals', 'not_equals', 'in', 'gt', 'lt', 'exists', 'eq_other', 'ne_other')
LEVELS = ('declared_grounded', 'config_verified', 'symptom_restored')
HYP_STATES = ('confirmed', 'probable', 'refuted', 'unverified')

EVIDENCE_REQUIRED = {'id', 'api_ref', 'target', 'collected_at', 'valid_until', 'status',
                     'pagination', 'fields', 'provenance', 'request_id', 'error_code',
                     'redactions'}
EVIDENCE_KEYS = EVIDENCE_REQUIRED | {'source_type', 'source_ref'}
TARGET_KEYS = {'domain', 'account_binding'}
PAGINATION_KEYS = {'complete', 'page_count'}
CONDITION_KEYS = {'id', 'evidence', 'field', 'op', 'value',
                  'other_evidence', 'other_field'}
CONDITION_REQUIRED = {'evidence', 'field', 'op'}
HYP_KEYS = {'id', 'claim', 'support_conditions', 'refute_conditions',
            'unknown_conditions', 'next_checks'}
HYP_GROUPS = ('support_conditions', 'refute_conditions', 'unknown_conditions')
STEP_REQUIRED = {'id', 'purpose', 'when', 'collects'}
STEP_KEYS = STEP_REQUIRED | {'api_ref', 'source_type'}
VERIFICATION_KEYS = {'level', 'evidence_ids', 'retest'}
RETEST_KEYS = {'baseline', 'retest'}
EVAL_INPUT_KEYS = {'hypothesis', 'evidence', 'now', 'target', 'account_binding'}

ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,63}$')
SCREENSHOT_REF_RE = re.compile(r'^sha256:[0-9a-f]{64}$')
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
DATETIME_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(?:\.\d{3}|\.\d{6})?(?:Z|[+-]\d{2}:\d{2})?$')

MAX_STRING_LEN = 2000
MAX_FIELD_KEYS = 64
MAX_FIELD_DEPTH = 4
MAX_ARRAY_ITEMS = 100

# 密钥/PII 形态启发式（与 scripts/capability.py 的 PII_PATTERNS 口径一致，另加 PEM/密钥赋值）。
# 命中即拒绝；错误只给字段路径与类别，绝不回显命中的值。这是形态启发式，不是真实性判定，
# 也不能保证覆盖所有变体——语义脱敏由人工审核兜底。
SECRET_PATTERNS = (
    ('secret/suspected-access-key', '疑似 AccessKey ID',
     re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{12,30}(?![A-Za-z0-9])')),
    ('secret/suspected-sts-token', '疑似 STS 令牌',
     re.compile(r'(?<![A-Za-z0-9])STS\.[A-Za-z0-9]{16,}')),
    ('secret/pem-block', '疑似 PEM 块（私钥/证书）',
     re.compile(r'-----BEGIN [A-Z0-9 ]*-----')),
    ('secret/suspected-secret-assignment', '疑似密钥赋值',
     re.compile(r'(?i)(?:access[_-]?key[_-]?secret|secret[_-]?access[_-]?key|private[_-]?key)\s*[:=]\s*[A-Za-z0-9/+=]{8,}')),
    ('pii/suspected-mobile', '疑似手机号',
     re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('pii/suspected-phone', '疑似国际电话号码',
     re.compile(r'\+\d{8,15}(?!\d)')),
    ('pii/suspected-email', '疑似邮箱',
     re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')),
    ('pii/suspected-ticket-number', '疑似真实长编号/长数字标识',
     re.compile(r'(?<!\d)\d{10,}(?!\d)')),
)


def iss(code, field, message):
    return {'code': code, 'field': field, 'message': message}


class EvidenceError(ValueError):
    """校验失败：携带固定原因码列表（issues）。"""

    def __init__(self, issues):
        self.issues = issues
        super().__init__('; '.join('%s: %s' % (i['code'], i['field']) for i in issues))


# ------------------------------------------------------------- timestamps

def parse_ts(value, end_of_day=False):
    """ISO 日期/时间 -> aware datetime（UTC）。非法返回 None。

    日期-only：collected_at 口径取当日 00:00:00；valid_until 口径取当日
    23:59:59.999999（含当日）。无时区时间按 UTC 处理。
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if DATE_RE.match(text):
        try:
            day = datetime.date.fromisoformat(text)
        except ValueError:
            return None
        clock = datetime.time(23, 59, 59, 999999) if end_of_day else datetime.time(0, 0, 0)
        return datetime.datetime.combine(day, clock, tzinfo=datetime.timezone.utc)
    if not DATETIME_RE.match(text):
        return None
    normalized = text[:10] + 'T' + text[11:]
    if normalized.endswith('Z'):
        normalized = normalized[:-1] + '+00:00'
    try:
        moment = datetime.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.astimezone(datetime.timezone.utc)


def normalize_now(now):
    """now 接受 datetime 或 ISO 字符串；naive 按 UTC。非法抛 ValueError。"""
    if isinstance(now, datetime.datetime):
        if now.tzinfo is None:
            return now.replace(tzinfo=datetime.timezone.utc)
        return now.astimezone(datetime.timezone.utc)
    parsed = parse_ts(now)
    if parsed is None:
        raise ValueError('非法 now 时间戳')
    return parsed


# --------------------------------------------------------------- registry

def load_registry(root=REPO_ROOT):
    """读 API 注册表：api_id->kind 与写接口回读集合。不可读 -> ok=False（fail-closed）。"""
    ctx = {'ok': True, 'errors': [], 'api_kind': {}, 'readback_apis': set()}
    path = os.path.join(root, *REGISTRY_REL.split('/'))
    try:
        with open(path, encoding='utf-8') as handle:
            doc = json.load(handle)
        entries = doc.get('apis', []) if isinstance(doc, dict) else []
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get('id'), str):
                ctx['api_kind'][entry['id']] = entry.get('kind')
        for entry in entries:
            if isinstance(entry, dict) and entry.get('kind') == 'write' \
                    and isinstance(entry.get('readback'), str):
                ctx['readback_apis'].add(entry['readback'])
    except (OSError, ValueError, AttributeError) as exc:
        ctx['ok'] = False
        ctx['errors'].append(iss('api/registry-unreadable', REGISTRY_REL,
                                 'api-registry.json 读取/解析失败: %s' % exc))
    return ctx


# ---------------------------------------------------------- secret / size

def _scan_string(text, path):
    issues = []
    if len(text) > MAX_STRING_LEN:
        issues.append(iss('schema/string-too-long', path,
                          '字符串长度超过 %d' % MAX_STRING_LEN))
    for code, label, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            issues.append(iss(code, path, '%s：命中即拒绝，值不回显' % label))
    return issues


def _scan_strings(value, path=''):
    """递归扫描所有字符串（含 dict 键）；只报字段路径与类别，不回显值。"""
    issues = []
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            child = '%s.%s' % (path, key) if path else str(key)
            if isinstance(key, str):
                issues.extend(_scan_string(key, child + '(key)'))
            issues.extend(_scan_strings(value[key], child))
    elif isinstance(value, list):
        for pos, item in enumerate(value):
            issues.extend(_scan_strings(item, '%s[%d]' % (path, pos)))
    elif isinstance(value, str):
        issues.extend(_scan_string(value, path or '(root)'))
    return issues


def _validate_field_value(value, path, depth):
    if depth > MAX_FIELD_DEPTH:
        return [iss('schema/too-deep', path,
                    'fields 嵌套深度超过 %d（fields 自身为第 1 层）' % MAX_FIELD_DEPTH)]
    issues = []
    if isinstance(value, dict):
        if len(value) > MAX_FIELD_KEYS:
            issues.append(iss('schema/too-many-keys', path,
                              '对象键数超过 %d' % MAX_FIELD_KEYS))
        for key in sorted(value, key=str):
            if not isinstance(key, str) or not key.strip():
                issues.append(iss('schema/bad-key', path, '字段名必须是非空字符串'))
            issues.extend(_validate_field_value(value[key], '%s.%s' % (path, key), depth + 1))
    elif isinstance(value, list):
        if len(value) > MAX_ARRAY_ITEMS:
            issues.append(iss('schema/array-too-long', path,
                              '数组长度超过 %d' % MAX_ARRAY_ITEMS))
        for pos, item in enumerate(value):
            issues.extend(_validate_field_value(item, '%s[%d]' % (path, pos), depth + 1))
    elif isinstance(value, float) and not math.isfinite(value):
        issues.append(iss('schema/bad-number', path, '不允许 NaN/Infinity'))
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        issues.append(iss('schema/bad-type', path, '字段值必须是 JSON 标量/对象/数组'))
    return issues


# --------------------------------------------------------------- evidence

def _validate_target(target):
    if not isinstance(target, dict):
        return [iss('schema/bad-type', 'target', 'target 必须是对象')]
    issues = []
    for key in sorted(set(target) - TARGET_KEYS):
        issues.append(iss('schema/unknown-field', 'target.%s' % key,
                          '未登记字段（封闭契约）'))
    for key in sorted(TARGET_KEYS - set(target)):
        issues.append(iss('schema/missing-field', 'target.%s' % key, '缺少必填字段'))
    if issues:
        return issues
    domain = target['domain']
    if domain is not None:
        if not isinstance(domain, str) or not domain.strip() \
                or any(char.isspace() for char in domain):
            issues.append(iss('schema/bad-domain', 'target.domain',
                              '必须是不含空白的非空字符串或 null'))
    binding = target['account_binding']
    if binding is not None and (not isinstance(binding, str) or not binding.strip()):
        issues.append(iss('schema/bad-type', 'target.account_binding',
                          '必须是非空字符串或 null'))
    return issues


def _validate_pagination(pagination):
    if not isinstance(pagination, dict):
        return [iss('schema/bad-type', 'pagination', 'pagination 必须是对象')]
    issues = []
    for key in sorted(set(pagination) - PAGINATION_KEYS):
        issues.append(iss('schema/unknown-field', 'pagination.%s' % key,
                          '未登记字段（封闭契约）'))
    for key in sorted(PAGINATION_KEYS - set(pagination)):
        issues.append(iss('schema/missing-field', 'pagination.%s' % key, '缺少必填字段'))
    if issues:
        return issues
    if not isinstance(pagination['complete'], bool):
        issues.append(iss('schema/bad-type', 'pagination.complete', '必须是布尔'))
    count = pagination['page_count']
    if count is not None and (isinstance(count, bool) or not isinstance(count, int)
                              or count < 0):
        issues.append(iss('schema/bad-page-count', 'pagination.page_count',
                          '必须是 >= 0 的整数或 null'))
    return issues


def validate_evidence(record, registry):
    """封闭契约校验。返回 issue 列表（空 = 合法）。不修改输入。"""
    if not isinstance(record, dict):
        return [iss('schema/not-object', '(root)', '证据必须是 JSON 对象')]
    issues = []
    for key in sorted(set(record) - EVIDENCE_KEYS):
        issues.append(iss('schema/unknown-field', key, '未登记字段（封闭契约）'))
    for key in sorted(EVIDENCE_REQUIRED - set(record)):
        issues.append(iss('schema/missing-field', key, '缺少必填字段'))
    if issues:
        return issues
    if not isinstance(record['id'], str) or not ID_RE.match(record['id']):
        issues.append(iss('schema/bad-id', 'id', '必须匹配 ^[a-z0-9][a-z0-9-]{2,63}$'))
    source_type = record.get('source_type')
    if source_type is None:
        if isinstance(record['api_ref'], str) and record['api_ref'].strip():
            source_type = 'api'
        else:
            issues.append(iss('schema/missing-source-type', 'source_type',
                              '没有 api_ref 时必须声明 source_type'))
    if source_type not in SOURCE_TYPES:
        issues.append(iss('schema/bad-source-type', 'source_type',
                          '必须是 %s 之一' % '/'.join(SOURCE_TYPES)))
    api_ref = record['api_ref']
    if source_type in API_SOURCE_TYPES:
        if not isinstance(api_ref, str) or not api_ref.strip():
            issues.append(iss('schema/bad-type', 'api_ref',
                              '%s 必须是非空 api_ref' % source_type))
        elif not registry.get('ok'):
            issues.append(iss('api/registry-unreadable', 'api_ref',
                              '注册表不可读，无法核验（fail-closed）'))
        elif api_ref not in registry['api_kind']:
            issues.append(iss('api/unregistered', 'api_ref', '未在 API 注册表登记'))
        elif registry['api_kind'][api_ref] != 'read':
            issues.append(iss('api/not-read', 'api_ref', '只有 kind=read 接口可作为证据来源'))
    elif source_type in NON_API_PROVENANCE:
        if api_ref is not None:
            issues.append(iss('schema/api-ref-not-allowed', 'api_ref',
                              '非 API 证据的 api_ref 必须为 null'))
        source_ref = record.get('source_ref')
        if not isinstance(source_ref, str) or not source_ref.strip():
            issues.append(iss('schema/missing-source-ref', 'source_ref',
                              '非 API 证据必须提供 source_ref'))
        elif len(source_ref) > MAX_STRING_LEN:
            issues.append(iss('schema/source-ref-too-long', 'source_ref',
                              'source_ref 超过 %d 字符' % MAX_STRING_LEN))
        elif source_type == 'screenshot' and not SCREENSHOT_REF_RE.match(source_ref):
            issues.append(iss('schema/bad-source-ref', 'source_ref',
                              'screenshot source_ref 必须是 sha256:<64hex>'))
        expected = NON_API_PROVENANCE[source_type]
        if record['provenance'] != expected:
            issues.append(iss('schema/bad-provenance-for-source', 'provenance',
                              '%s 的 provenance 必须是 %s' % (source_type, expected)))
    issues.extend(_validate_target(record['target']))
    collected = parse_ts(record['collected_at'])
    if collected is None:
        issues.append(iss('schema/bad-timestamp', 'collected_at',
                          '必须是 ISO 日期或时间'))
    if record['valid_until'] is not None:
        expiry = parse_ts(record['valid_until'], end_of_day=True)
        if expiry is None:
            issues.append(iss('schema/bad-timestamp', 'valid_until',
                              '必须是 ISO 日期或时间或 null'))
        elif collected is not None and expiry < collected:
            issues.append(iss('schema/expiry-before-collection', 'valid_until',
                              '不得早于 collected_at'))
    if record['status'] not in STATUSES:
        issues.append(iss('schema/bad-enum', 'status',
                          '必须是 %s 之一' % '/'.join(STATUSES)))
    if record['provenance'] not in PROVENANCES:
        issues.append(iss('schema/bad-enum', 'provenance',
                          '必须是 %s 之一' % '/'.join(PROVENANCES)))
    issues.extend(_validate_pagination(record['pagination']))
    fields = record['fields']
    if not isinstance(fields, dict):
        issues.append(iss('schema/bad-type', 'fields', 'fields 必须是 JSON 对象'))
    else:
        issues.extend(_validate_field_value(fields, 'fields', 1))
    for key in ('request_id', 'error_code'):
        value = record[key]
        if value is not None and (not isinstance(value, str) or not value.strip()):
            issues.append(iss('schema/bad-type', key, '必须是非空字符串或 null'))
    redactions = record['redactions']
    if redactions is not None:
        if not isinstance(redactions, list):
            issues.append(iss('schema/bad-type', 'redactions', '必须是字符串数组或 null'))
        else:
            for pos, item in enumerate(redactions):
                if not isinstance(item, str) or not item.strip():
                    issues.append(iss('schema/bad-item', 'redactions[%d]' % pos,
                                      '元素必须是非空字符串'))
    issues.extend(_scan_strings(record))
    return issues


class Evidence:
    """单条已校验证据（内存对象，永不落盘）。构造即校验，非法抛 EvidenceError。"""

    __slots__ = ('record', 'id', 'api_ref', 'source_type', 'source_ref', 'target',
                 'collected_at', 'valid_until', 'status', 'pagination', 'fields',
                 'provenance', 'request_id', 'error_code', 'redactions')

    def __init__(self, record, registry=None):
        registry = registry if registry is not None else load_registry()
        issues = validate_evidence(record, registry)
        if issues:
            raise EvidenceError(issues)
        detached = json.loads(json.dumps(record, allow_nan=False))
        self.record = detached
        self.id = detached['id']
        self.api_ref = detached['api_ref']
        self.source_type = detached.get('source_type') or (
            'api' if detached['api_ref'] else 'unknown')
        self.source_ref = detached.get('source_ref')
        self.target = detached['target']
        self.collected_at = parse_ts(detached['collected_at'])
        self.valid_until = (parse_ts(detached['valid_until'], end_of_day=True)
                            if detached['valid_until'] is not None else None)
        self.status = detached['status']
        self.pagination = detached['pagination']
        self.fields = detached['fields']
        self.provenance = detached['provenance']
        self.request_id = detached['request_id']
        self.error_code = detached['error_code']
        self.redactions = detached['redactions']


class EvidenceStore:
    """仅内存证据库：校验 / 去重（重复 id 拒绝）/ 按 id 与 api_ref 查询。不落盘。"""

    def __init__(self, registry=None):
        self._registry = registry if registry is not None else load_registry()
        self._by_id = {}
        self._order = []

    def add(self, record):
        evidence = record if isinstance(record, Evidence) \
            else Evidence(record, self._registry)
        if evidence.id in self._by_id:
            raise EvidenceError([iss('store/duplicate-id', 'id',
                                     '证据 id 已存在: %s' % evidence.id)])
        self._by_id[evidence.id] = evidence
        self._order.append(evidence.id)
        return evidence

    def get(self, evidence_id):
        return self._by_id.get(evidence_id)

    def by_api(self, api_ref):
        """按插入顺序稳定返回该接口的全部证据。"""
        return [self._by_id[eid] for eid in self._order
                if self._by_id[eid].api_ref == api_ref and api_ref is not None]

    def by_source(self, source_type):
        """按插入顺序稳定返回该来源类型的全部非 API 证据。"""
        return [self._by_id[eid] for eid in self._order
                if self._by_id[eid].source_type == source_type]

    def ids(self):
        return list(self._order)

    def __len__(self):
        return len(self._order)


# -------------------------------------------------------------- usability

def usability(evidence, now, target=None, account_binding=None):
    """可用性判定 + 固定原因。仅 ok + 分页完整 + 未过期 + 非未来采集 +
    目标/账号精确匹配时可用。账号标签 null 只匹配 null（fail-closed）。"""
    moment = normalize_now(now)
    if evidence.status != 'ok':
        return {'usable': False, 'reason': 'status_' + evidence.status}
    if evidence.pagination['complete'] is not True:
        return {'usable': False, 'reason': 'pagination_incomplete'}
    if evidence.collected_at > moment:
        return {'usable': False, 'reason': 'collected_in_future'}
    if evidence.valid_until is not None and moment > evidence.valid_until:
        return {'usable': False, 'reason': 'expired'}
    domain = evidence.target['domain']
    if domain is not None and domain != target:
        return {'usable': False, 'reason': 'target_mismatch'}
    if evidence.target['account_binding'] != account_binding:
        return {'usable': False, 'reason': 'account_mismatch'}
    return {'usable': True, 'reason': 'ok'}


def usable(evidence, now, target=None, account_binding=None):
    return usability(evidence, now, target, account_binding)['usable']


# ------------------------------------------------------------- tri-state

def _is_scalar(value):
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, (str, int, bool))


def _is_number(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, int)


def _json_type(value):
    """JSON 类型族：boolean 与 number 严格区分（Python bool 是 int 子类，须排除）。"""
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, (int, float)):
        return 'number'
    if isinstance(value, str):
        return 'string'
    return 'other'


def _field_path_issues(path, field, code='condition/bad-field'):
    if not isinstance(path, str) or not path:
        return [iss(code, field, '必须是非空点路径')]
    segments = path.split('.')
    if len(segments) > MAX_FIELD_DEPTH or any(not seg.strip() for seg in segments):
        return [iss(code, field, '路径段必须非空且深度 <= %d' % MAX_FIELD_DEPTH)]
    return []


def validate_condition(cond, field='condition'):
    """结构化谓词校验；场景卡片非空字符串条件结构合法（语义不解析，恒 UNKNOWN）。"""
    if isinstance(cond, str):
        if not cond.strip():
            return [iss('condition/empty', field, '字符串条件必须非空')]
        return []
    if not isinstance(cond, dict):
        return [iss('condition/bad-type', field, '条件必须是对象或非空字符串')]
    issues = []
    for key in sorted(set(cond) - CONDITION_KEYS):
        issues.append(iss('condition/unknown-field', '%s.%s' % (field, key),
                          '未登记字段（封闭契约）'))
    for key in sorted(CONDITION_REQUIRED - set(cond)):
        issues.append(iss('condition/missing-field', '%s.%s' % (field, key),
                          '缺少必填字段'))
    if issues:
        return issues
    if 'id' in cond and (not isinstance(cond['id'], str) or not cond['id'].strip()):
        issues.append(iss('condition/bad-id', field + '.id', 'id 必须是非空字符串'))
    if not isinstance(cond['evidence'], str) or not cond['evidence'].strip():
        issues.append(iss('condition/bad-evidence', field + '.evidence',
                          'evidence 必须是非空字符串'))
    issues.extend(_field_path_issues(cond['field'], field + '.field'))
    op = cond['op']
    if op not in OPS:
        issues.append(iss('condition/unknown-op', field + '.op',
                          'op 必须是 %s 之一' % '/'.join(OPS)))
        return issues
    has_value = 'value' in cond
    value = cond.get('value')
    if op in ('eq_other', 'ne_other'):
        if not isinstance(cond.get('other_evidence'), str) or not cond['other_evidence'].strip():
            issues.append(iss('condition/bad-other-evidence', field + '.other_evidence',
                              '跨证据比较需要 other_evidence'))
        if not isinstance(cond.get('other_field'), str) or not cond['other_field'].strip():
            issues.append(iss('condition/bad-other-field', field + '.other_field',
                              '跨证据比较需要 other_field'))
        else:
            issues.extend(_field_path_issues(cond['other_field'], field + '.other_field'))
        if has_value:
            issues.append(iss('condition/unexpected-value', field + '.value',
                              '跨证据比较不接受 value'))
        return issues
    if 'other_evidence' in cond or 'other_field' in cond:
        issues.append(iss('condition/unexpected-other-evidence', field,
                          '只有 eq_other/ne_other 接受 other_evidence/other_field'))
        return issues
    if op in ('equals', 'not_equals'):
        if not has_value or not _is_scalar(value):
            issues.append(iss('condition/bad-value', field + '.value',
                              '%s 需要标量 value（字符串/数字/布尔；null 问题用 exists）' % op))
    elif op == 'in':
        if not has_value or not isinstance(value, list) or not value \
                or not all(_is_scalar(item) for item in value):
            issues.append(iss('condition/bad-value', field + '.value',
                              'in 需要非空标量数组'))
    elif op in ('gt', 'lt'):
        if not has_value or not _is_number(value):
            issues.append(iss('condition/bad-value', field + '.value',
                              '%s 需要有限数字' % op))
    elif op == 'exists':
        if has_value and not isinstance(value, bool):
            issues.append(iss('condition/bad-value', field + '.value',
                              'exists 的 value 必须是布尔（缺省 true；false = 不存在谓词）'))
    return issues


def resolve_field(fields, path):
    """返回 (有值, 值)。键缺失或值为 null 都按『无值』(False, None)。"""
    current = fields
    for segment in path.split('.'):
        if not isinstance(current, dict) or segment not in current:
            return (False, None)
        current = current[segment]
    if current is None:
        return (False, None)
    return (True, current)


def evaluate_condition(cond, store, now, target=None, account_binding=None):
    """单条件三值评估。缺证据/不可用/字段缺失/类型不符 -> UNKNOWN，绝不当 FALSE。

    exists 的确定 TRUE/FALSE 只来自可用证据（ok + 分页完整 + 未过期 + 归属匹配）：
    “不存在”谓词（value=false）在部分读取/权限拒绝下永远 UNKNOWN。
    """
    row = {'condition': None, 'evidence': None, 'field': None, 'op': None,
           'tri': UNKNOWN, 'reason': 'condition_unparsed'}
    if isinstance(cond, str):
        return row
    row.update({'condition': cond.get('id'), 'evidence': cond['evidence'],
                'field': cond['field'], 'op': cond['op']})
    evidence = store.get(cond['evidence'])
    if evidence is None:
        row['reason'] = 'evidence_missing'
        return row
    state = usability(evidence, now, target, account_binding)
    if not state['usable']:
        row['reason'] = 'evidence_unusable'
        row['detail'] = state['reason']
        return row
    present, value = resolve_field(evidence.fields, cond['field'])
    op = cond['op']
    if op in ('eq_other', 'ne_other'):
        other_id = cond.get('other_evidence')
        other = store.get(other_id) if isinstance(other_id, str) else None
        if other is None:
            row['reason'] = 'other_evidence_missing'
            return row
        other_state = usability(other, now, target, account_binding)
        if not other_state['usable']:
            row['reason'] = 'other_evidence_unusable'
            row['detail'] = other_state['reason']
            return row
        other_present, other_value = resolve_field(other.fields, cond.get('other_field', ''))
        if not present or not other_present:
            row['reason'] = 'other_field_missing'
            return row
        if _json_type(value) != _json_type(other_value):
            row['reason'] = 'type_mismatch'
            return row
        equal = value == other_value
        matched = equal if op == 'eq_other' else not equal
        row['tri'] = TRUE if matched else FALSE
        row['reason'] = 'matched' if matched else 'not_matched'
        return row
    if op == 'exists':
        want = cond.get('value', True)
        if present:
            row['tri'] = TRUE if want else FALSE
            row['reason'] = 'field_present'
        else:
            row['tri'] = FALSE if want else TRUE
            row['reason'] = 'field_absent'
        return row
    if not present:
        row['reason'] = 'field_missing'
        return row
    if op in ('equals', 'not_equals'):
        expected = cond['value']
        if _json_type(value) != _json_type(expected):
            row['reason'] = 'type_mismatch'
            return row
        equal = value == expected
        matched = equal if op == 'equals' else not equal
        row['tri'] = TRUE if matched else FALSE
        row['reason'] = 'matched' if matched else 'not_matched'
        return row
    if op == 'in':
        items = cond['value']
        if not any(_json_type(item) == _json_type(value) for item in items):
            row['reason'] = 'type_mismatch'
            return row
        found = any(_json_type(item) == _json_type(value) and item == value
                    for item in items)
        row['tri'] = TRUE if found else FALSE
        row['reason'] = 'matched' if found else 'not_matched'
        return row
    # gt / lt：仅数字；非数字 -> UNKNOWN（类型不符）
    if not _is_number(value):
        row['reason'] = 'type_mismatch'
        return row
    matched = value > cond['value'] if op == 'gt' else value < cond['value']
    row['tri'] = TRUE if matched else FALSE
    row['reason'] = 'matched' if matched else 'not_matched'
    return row


# ------------------------------------------------------------- hypothesis

def validate_hypothesis(doc):
    if not isinstance(doc, dict):
        return [iss('hypothesis/not-object', '(root)', '假设必须是 JSON 对象')]
    issues = []
    for key in sorted(set(doc) - HYP_KEYS):
        issues.append(iss('hypothesis/unknown-field', key, '未登记字段（封闭契约）'))
    for key in sorted(HYP_KEYS - set(doc)):
        issues.append(iss('hypothesis/missing-field', key, '缺少必填字段'))
    if issues:
        return issues
    if not isinstance(doc['id'], str) or not ID_RE.match(doc['id']):
        issues.append(iss('hypothesis/bad-id', 'id', '必须匹配 ^[a-z0-9][a-z0-9-]{2,63}$'))
    if not isinstance(doc['claim'], str) or not doc['claim'].strip():
        issues.append(iss('hypothesis/bad-claim', 'claim', 'claim 必须是非空字符串'))
    for group in HYP_GROUPS:
        conditions = doc[group]
        if not isinstance(conditions, list):
            issues.append(iss('hypothesis/bad-type', group, '必须是条件数组（可空）'))
            continue
        for pos, cond in enumerate(conditions):
            issues.extend(validate_condition(cond, '%s[%d]' % (group, pos)))
    checks = doc['next_checks']
    if not isinstance(checks, list):
        issues.append(iss('hypothesis/bad-type', 'next_checks', '必须是字符串数组（可空）'))
    else:
        for pos, item in enumerate(checks):
            if not isinstance(item, str) or not item.strip():
                issues.append(iss('hypothesis/bad-item', 'next_checks[%d]' % pos,
                                  '元素必须是非空字符串'))
    return issues


class Hypothesis:
    """候选根因（通用结构，不含业务规则）。构造即校验。"""

    def __init__(self, doc):
        issues = validate_hypothesis(doc)
        if issues:
            raise EvidenceError(issues)
        self.record = json.loads(json.dumps(doc, allow_nan=False))
        self.id = self.record['id']
        self.claim = self.record['claim']
        self.support_conditions = self.record['support_conditions']
        self.refute_conditions = self.record['refute_conditions']
        self.unknown_conditions = self.record['unknown_conditions']
        self.next_checks = self.record['next_checks']

    def evaluate(self, store, now, target=None, account_binding=None):
        return evaluate_hypothesis(self, store, now, target, account_binding)


def evaluate_hypothesis(hypothesis, store, now, target=None, account_binding=None):
    """三组条件评估 -> 状态机（优先级 refuted > confirmed > probable > unverified）。

    - 任一 refute TRUE -> refuted；
    - support 非空且全 TRUE、refute 全 FALSE、unknown 全 FALSE -> confirmed；
    - 有 support TRUE 且任一条件 UNKNOWN -> probable；
    - 其余（support 未知/为空/部分 FALSE 等）-> unverified（fail-closed 默认）。
    evidence_ids 只含库内真实存在的被引用证据；缺失检查项单列 missing_checks。
    """
    rows = []
    for group, conditions in (('support', hypothesis.support_conditions),
                              ('refute', hypothesis.refute_conditions),
                              ('unknown', hypothesis.unknown_conditions)):
        for cond in conditions:
            row = evaluate_condition(cond, store, now, target, account_binding)
            row['group'] = group
            rows.append(row)
    support = [r['tri'] for r in rows if r['group'] == 'support']
    refute = [r['tri'] for r in rows if r['group'] == 'refute']
    unknown = [r['tri'] for r in rows if r['group'] == 'unknown']
    all_tris = [r['tri'] for r in rows]
    if TRUE in refute:
        state = 'refuted'
    elif support and all(t == TRUE for t in support) \
            and all(t == FALSE for t in refute) and all(t == FALSE for t in unknown):
        state = 'confirmed'
    elif TRUE in support and UNKNOWN in all_tris:
        state = 'probable'
    else:
        state = 'unverified'
    refs = set()
    for r in rows:
        if r.get('evidence') and store.get(r['evidence']) is not None:
            refs.add(r['evidence'])
        if r.get('other_evidence') and store.get(r['other_evidence']) is not None:
            refs.add(r['other_evidence'])
    evidence_ids = sorted(refs)
    missing_checks = [{'condition': r['condition'], 'group': r['group'],
                       'evidence': r['evidence'], 'reason': r['reason']}
                      for r in rows if r['tri'] == UNKNOWN]
    return {'id': hypothesis.id, 'state': state, 'conditions': rows,
            'evidence_ids': evidence_ids, 'missing_checks': missing_checks,
            'next_checks': list(hypothesis.next_checks)}


# ----------------------------------------------------------- verification

def validate_verification(request):
    if not isinstance(request, dict):
        return [iss('verification/not-object', '(root)', '验证请求必须是 JSON 对象')]
    issues = []
    for key in sorted(set(request) - VERIFICATION_KEYS):
        issues.append(iss('verification/unknown-field', key, '未登记字段（封闭契约）'))
    for key in sorted({'level', 'evidence_ids'} - set(request)):
        issues.append(iss('verification/missing-field', key, '缺少必填字段'))
    if issues:
        return issues
    if request['level'] not in LEVELS:
        issues.append(iss('verification/unknown-level', 'level',
                          'level 必须是 %s 之一' % '/'.join(LEVELS)))
    ids = request['evidence_ids']
    if not isinstance(ids, list) or not ids:
        issues.append(iss('verification/bad-evidence-ids', 'evidence_ids',
                          '必须是非空字符串数组'))
    else:
        for pos, eid in enumerate(ids):
            if not isinstance(eid, str) or not eid.strip():
                issues.append(iss('verification/bad-evidence-ids',
                                  'evidence_ids[%d]' % pos, '元素必须是非空字符串'))
        if len(set(ids)) != len(ids):
            issues.append(iss('verification/duplicate-evidence-id', 'evidence_ids',
                              '证据 id 重复'))
    if 'retest' in request:
        retest = request['retest']
        local = []
        if not isinstance(retest, dict):
            local.append(iss('verification/bad-retest', 'retest', 'retest 必须是对象'))
        else:
            for key in sorted(set(retest) - RETEST_KEYS):
                local.append(iss('verification/unknown-field', 'retest.%s' % key,
                                 '未登记字段（封闭契约）'))
            for key in sorted(RETEST_KEYS - set(retest)):
                local.append(iss('verification/missing-field', 'retest.%s' % key,
                                 '缺少必填字段'))
            if not local:
                for key in sorted(RETEST_KEYS):
                    if not isinstance(retest[key], str) or not retest[key].strip():
                        local.append(iss('verification/bad-retest', 'retest.%s' % key,
                                         '必须是非空字符串'))
                if retest['baseline'] == retest['retest']:
                    local.append(iss('verification/bad-retest', 'retest',
                                     'baseline 与 retest 不得是同一条证据'))
        issues.extend(local)
    return issues


def verify(request, store, now, target=None, account_binding=None, registry=None):
    """验证层级校验（declared_grounded < config_verified < symptom_restored）。

    - 全部被引用证据必须存在且可用，否则拒绝（缺证据即拒绝，不是 UNKNOWN）；
    - config_verified / symptom_restored 必须引用 observed 回读证据
      （api_ref 命中 API 注册表写接口的 readback 集合）——不得跳级；
    - symptom_restored 还必须引用同条件复测对：retest.baseline / retest.retest
      两条 observed 证据，同 api_ref、同 target，且 baseline 早于 retest。
    语义层面的“症状是否真的恢复”不在证据引擎判定（不写业务规则），见报告限制节。
    """
    registry = registry if registry is not None else load_registry()
    issues = validate_verification(request)
    if issues:
        level = request.get('level') if isinstance(request, dict) else None
        return {'accepted': False, 'level': level if level in LEVELS else None,
                'reasons': [i['code'] for i in issues], 'issues': issues,
                'evidence_ids': []}
    level = request['level']
    reasons = []
    referenced = {}
    for eid in request['evidence_ids']:
        evidence = store.get(eid)
        if evidence is None:
            reasons.append('verification/evidence-missing')
            continue
        if not usable(evidence, now, target, account_binding):
            reasons.append('verification/evidence-unusable')
        referenced[eid] = evidence
    if not registry['ok']:
        reasons.append('verification/registry-unreadable')
    if level in ('config_verified', 'symptom_restored'):
        has_readback = any(e.provenance == 'observed'
                           and e.source_type in API_SOURCE_TYPES
                           and e.api_ref in registry['readback_apis']
                           for e in referenced.values())
        if not has_readback:
            reasons.append('verification/no-readback')
    if level == 'symptom_restored':
        retest = request.get('retest')
        if not retest:
            reasons.append('verification/no-retest')
        else:
            baseline = referenced.get(retest['baseline'])
            again = referenced.get(retest['retest'])
            if baseline is None or again is None:
                reasons.append('verification/retest-not-referenced')
            else:
                if baseline.provenance != 'observed' or again.provenance != 'observed':
                    reasons.append('verification/retest-not-observed')
                if baseline.source_type != again.source_type:
                    reasons.append('verification/retest-source-mismatch')
                if baseline.api_ref != again.api_ref:
                    reasons.append('verification/retest-api-mismatch')
                if baseline.target != again.target:
                    reasons.append('verification/retest-target-mismatch')
                if not baseline.collected_at < again.collected_at:
                    reasons.append('verification/retest-order')
    return {'accepted': not reasons, 'level': level,
            'reasons': sorted(set(reasons)),
            'evidence_ids': list(request['evidence_ids'])}


# ------------------------------------------------------------- read plan

def validate_plan(plan, registry):
    if not isinstance(plan, list):
        return [iss('plan/not-a-list', 'plan', '读取计划必须是步骤数组')]
    issues = []
    seen = set()
    for pos, step in enumerate(plan):
        field = 'plan[%d]' % pos
        if not isinstance(step, dict):
            issues.append(iss('plan/bad-type', field, '步骤必须是 JSON 对象'))
            continue
        for key in sorted(set(step) - STEP_KEYS):
            issues.append(iss('plan/unknown-field', '%s.%s' % (field, key),
                              '未登记字段（封闭契约）'))
        for key in sorted(STEP_REQUIRED - set(step)):
            issues.append(iss('plan/missing-field', '%s.%s' % (field, key),
                              '缺少必填字段'))
        if STEP_REQUIRED - set(step):
            continue
        if ('api_ref' in step) == ('source_type' in step):
            issues.append(iss('plan/source-ambiguous', field,
                              'api_ref 与 source_type 必须且只能有一个'))
            continue
        sid = step['id']
        if not isinstance(sid, str) or not sid.strip():
            issues.append(iss('plan/bad-id', field + '.id', 'id 必须是非空字符串'))
        elif sid in seen:
            issues.append(iss('plan/duplicate-step-id', field + '.id',
                              '计划内步骤 id 重复'))
        else:
            seen.add(sid)
        if not isinstance(step['purpose'], str) or not step['purpose'].strip():
            issues.append(iss('plan/bad-purpose', field + '.purpose',
                              'purpose 必须是非空字符串'))
        api_ref = step.get('api_ref')
        source_type = step.get('source_type')
        if source_type is not None:
            if source_type not in SOURCE_TYPES or source_type == 'api':
                issues.append(iss('plan/bad-source-type', field + '.source_type',
                                  'source_type 必须是登记的非 API 来源'))
        else:
            if not isinstance(api_ref, str) or not api_ref.strip():
                issues.append(iss('plan/bad-api-ref', field + '.api_ref',
                                  'api_ref 必须是非空字符串'))
            elif not registry.get('ok'):
                issues.append(iss('api/registry-unreadable', field + '.api_ref',
                                  '注册表不可读，无法核验（fail-closed）'))
            elif api_ref not in registry['api_kind']:
                issues.append(iss('plan/api-unregistered', field + '.api_ref',
                                  '未在 API 注册表登记'))
            elif registry['api_kind'][api_ref] != 'read':
                issues.append(iss('plan/api-not-read', field + '.api_ref',
                                  '读取计划只允许 kind=read 接口'))
        if not isinstance(step['when'], str) or not step['when'].strip():
            issues.append(iss('plan/bad-when', field + '.when',
                              'when 必须是非空字符串'))
        collects = step['collects']
        if not isinstance(collects, list) or not collects:
            issues.append(iss('plan/bad-collects', field + '.collects',
                              'collects 必须是非空数组'))
        else:
            for pos2, name in enumerate(collects):
                issues.extend(_field_path_issues(name, '%s.collects[%d]' % (field, pos2),
                                                 code='plan/bad-collects'))
    return issues


def plan_reads(plan, store, now, target=None, account_binding=None, registry=None):
    """读取计划调度（零执行）：只判定哪些步骤已被完整证据满足，绝不发起任何读取。

    - 结构/注册表违规 -> 整个计划拒绝（ok=False + 固定原因码）；
    - when=always：单条可用证据覆盖全部 collects 才 satisfied（可跳过读取）；
      否则 pending，missing_collects 列出没有任何可用证据提供的字段；
    - when 为其他条件：证据引擎不解析语义，标记 condition_unparsed，不执行、不猜测；
    - 结果按输入顺序稳定输出；executed 恒 0。
    """
    registry = registry if registry is not None else load_registry()
    if not registry['ok']:
        return {'ok': False, 'issues': list(registry['errors']), 'steps': [],
                'executed': 0}
    issues = validate_plan(plan, registry)
    if issues:
        return {'ok': False, 'issues': issues, 'steps': [], 'executed': 0}
    moment = normalize_now(now)
    steps = []
    for step in plan:
        source_type = step.get('source_type')
        row = {'id': step['id'], 'api_ref': step.get('api_ref'),
               'when': step['when'], 'collects': list(step['collects'])}
        if source_type is not None:
            row['source_type'] = source_type
        if step['when'] != 'always':
            row.update({'status': 'condition_unparsed', 'satisfied_by': [],
                        'missing_collects': list(step['collects'])})
        else:
            if source_type is not None:
                candidates = [e for e in store.by_source(source_type)
                              if usable(e, moment, target, account_binding)]
            else:
                candidates = [e for e in store.by_api(step['api_ref'])
                              if usable(e, moment, target, account_binding)]
            cover = None
            for evidence in candidates:
                if all(resolve_field(evidence.fields, name)[0]
                       for name in step['collects']):
                    cover = evidence
                    break
            if cover is not None:
                row.update({'status': 'satisfied', 'satisfied_by': [cover.id],
                            'missing_collects': []})
            else:
                missing = [name for name in step['collects']
                           if not any(resolve_field(e.fields, name)[0]
                                      for e in candidates)]
                row.update({'status': 'pending', 'satisfied_by': [],
                            'missing_collects': missing})
        steps.append(row)
    return {'ok': True, 'issues': [], 'steps': steps, 'executed': 0}


# ------------------------------------------------------------------- CLI

def _read_input(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle), None
    except OSError as exc:
        return None, iss('input/unreadable', 'input', '输入文件读取失败: %s' % exc)
    except ValueError as exc:
        return None, iss('input/bad-json', 'input', '输入不是合法 JSON: %s' % exc)


def _print_json(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True,
                     allow_nan=False))


def _emit_fail(issues, as_json):
    if as_json:
        _print_json({'ok': False, 'issues': issues})
    else:
        print('evidence engine: FAIL (%d issues)' % len(issues))
        for item in issues:
            print('  - %s: %s: %s' % (item['code'], item['field'], item['message']))
    return 1


def validate_eval_input(doc):
    if not isinstance(doc, dict):
        return [iss('input/not-object', '(root)', '输入必须是 JSON 对象')]
    issues = []
    for key in sorted(set(doc) - EVAL_INPUT_KEYS):
        issues.append(iss('input/unknown-field', key, '未登记字段（封闭契约）'))
    if 'hypothesis' not in doc:
        issues.append(iss('input/missing-field', 'hypothesis', '缺少必填字段'))
    if issues:
        return issues
    if 'evidence' in doc and not isinstance(doc['evidence'], list):
        issues.append(iss('input/bad-type', 'evidence', 'evidence 必须是数组'))
    if doc.get('now') is not None and parse_ts(doc['now']) is None:
        issues.append(iss('input/bad-timestamp', 'now', 'now 必须是 ISO 日期或时间'))
    for key in ('target', 'account_binding'):
        value = doc.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            issues.append(iss('input/bad-type', key, '必须是非空字符串或 null'))
    return issues


def cmd_status(as_json):
    registry = load_registry()
    kinds = list(registry['api_kind'].values())
    payload = {
        'engine': ENGINE_ID,
        'schema': SCHEMA_ID,
        'mode': 'offline-library',
        'runtime_integrated': False,
        'store': 'memory-only',
        'execution': 'none',
        'registry': {'ok': registry['ok'], 'apis': len(kinds),
                     'read': kinds.count('read'), 'write': kinds.count('write')},
        'tri_values': list(TRI_VALUES),
        'ops': list(OPS),
        'statuses': list(STATUSES),
        'provenances': list(PROVENANCES),
        'hypothesis_states': list(HYP_STATES),
        'verification_levels': list(LEVELS),
    }
    if as_json:
        _print_json(payload)
    else:
        print('evidence engine: %s (%s)' % (ENGINE_ID, payload['mode']))
        print('registry: ok=%s apis=%d read=%d write=%d'
              % (registry['ok'], payload['registry']['apis'],
                 payload['registry']['read'], payload['registry']['write']))
        print('store: memory-only; execution: none; runtime_integrated: false')
    return 0 if registry['ok'] else 1


def cmd_validate_plan(path, as_json):
    doc, err = _read_input(path)
    if err is not None:
        return _emit_fail([err], as_json)
    plan = doc['steps'] if isinstance(doc, dict) and set(doc) == {'steps'} else doc
    registry = load_registry()
    result = plan_reads(plan, EvidenceStore(registry),
                        datetime.datetime.now(datetime.timezone.utc),
                        None, None, registry)
    if as_json:
        _print_json(result)
    else:
        print('plan validate: %s' % ('PASS' if result['ok'] else 'FAIL'))
        for item in result['issues']:
            print('  - %s: %s: %s' % (item['code'], item['field'], item['message']))
        for row in result['steps']:
            print('[%s] %s %s (missing: %s)'
                  % (row['status'], row['id'], row['api_ref'],
                     ','.join(row['missing_collects']) or '-'))
        print('executed: %d' % result['executed'])
    return 0 if result['ok'] else 1


def cmd_eval_hypothesis(path, as_json):
    doc, err = _read_input(path)
    if err is not None:
        return _emit_fail([err], as_json)
    issues = validate_eval_input(doc)
    if issues:
        return _emit_fail(issues, as_json)
    registry = load_registry()
    if not registry['ok']:
        return _emit_fail(registry['errors'], as_json)
    store = EvidenceStore(registry)
    ev_issues = []
    for pos, record in enumerate(doc.get('evidence', [])):
        try:
            store.add(record)
        except EvidenceError as exc:
            for item in exc.issues:
                ev_issues.append(iss(item['code'],
                                     'evidence[%d].%s' % (pos, item['field']),
                                     item['message']))
    if ev_issues:
        return _emit_fail(ev_issues, as_json)
    try:
        hypothesis = Hypothesis(doc['hypothesis'])
    except EvidenceError as exc:
        return _emit_fail(exc.issues, as_json)
    now = (parse_ts(doc['now']) if doc.get('now') is not None
           else datetime.datetime.now(datetime.timezone.utc))
    result = evaluate_hypothesis(hypothesis, store, now,
                                 doc.get('target'), doc.get('account_binding'))
    if as_json:
        _print_json({'ok': True, 'evaluation': result})
    else:
        print('hypothesis %s: %s' % (result['id'], result['state']))
        print('evidence: %s' % (','.join(result['evidence_ids']) or '-'))
        for item in result['missing_checks']:
            print('  missing-check: %s (%s)' % (item['condition'] or '-', item['reason']))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='证据引擎（离线 / 仅内存 / 零执行）')
    parser.add_argument('--validate-plan', metavar='FILE',
                        help='校验读取计划文件（步骤数组或 {"steps": [...]}）')
    parser.add_argument('--eval-hypothesis', metavar='FILE',
                        help='评估假设文件（{hypothesis, evidence?, now?, target?, account_binding?}）')
    parser.add_argument('--status', action='store_true', help='引擎状态（离线库声明）')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)
    commands = [args.validate_plan is not None, args.eval_hypothesis is not None,
                args.status]
    if sum(commands) != 1:
        parser.print_help(sys.stderr)
        return 2
    if args.status:
        return cmd_status(args.json)
    if args.validate_plan is not None:
        return cmd_validate_plan(args.validate_plan, args.json)
    return cmd_eval_hypothesis(args.eval_hypothesis, args.json)


if __name__ == '__main__':
    sys.exit(main())
