#!/usr/bin/env python3
"""场景卡片编译器（离线 / 只读 / Python 3.9 标准库 / 空库 fail-closed）。

把历史排查经验约束成可校验、可审计的场景卡片。本模块只做
schema 校验、目录校验、状态统计与 goal 解析，不写任何真实业务内容，
由 pipeline_v2 受控导入并接入运行时，也支持离线校验/消费方直接使用；
diagnose.py 不直接 import 本模块。

边界：
- 不调用 aliyun 或任何云 API，不联网，不读取凭证，不写任何文件；
- 只读解析 references/api-registry.json、references/doc-anchors.json 与卡片目录内的 *.json；
- 空库（默认目录 references/capabilities/ 不存在）视为合法空库：
  --validate 通过，--status 返回 mode=fail-closed，--resolve-goal 返回
  {"matched": false, "reason": "no_active_capability"}，绝不猜测或生成根因。

用法：
    python3 -B scripts/capability.py --validate [--cards DIR] [--json]
    python3 -B scripts/capability.py --status [--json]
    python3 -B scripts/capability.py --resolve-goal <goal-id> [--json]
退出码：0 = 通过 / 正常返回；1 = 校验有错误；2 = 用法错误。
--status 与 --resolve-goal 的“未匹配”是正常结果，退出码 0（fail-closed
不是错误，是明确拒绝猜测）；只有 --validate 用 1 表示存在校验错误。

说明性 schema 见 references/capability-card.schema.json；本校验器是权威，
不依赖 jsonschema。所有输出确定性排序，重复运行字节级一致。
"""
import argparse
import datetime
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS_REL = 'references/capabilities'
REGISTRY_REL = 'references/api-registry.json'
ANCHORS_REL = 'references/doc-anchors.json'

STATUSES = ('draft', 'reviewed', 'active', 'retired')
CONFIDENCES = ('verified', 'inferred', 'unknown')
SOURCE_TYPES = ('official', 'case', 'handling')
OFFICIAL_PREFIXES = ('https://help.aliyun.com/', 'https://api.aliyun.com/')
# 已取消的写接口仍明确拒绝，给出比“未登记”更清晰的失败原因。
RETIRED_WRITE_APIS = frozenset({
    'cdn:SetCdnDomainSSLCertificate', 'cdn:BatchSetCdnDomainConfig',
    'cdn:ModifyCdnDomain', 'cdn:StopCdnDomain', 'cdn:StartCdnDomain',
    'quotas:CreateQuotaApplication', 'quotas:GetQuotaApplication',
})

CARD_KEYS = {
    'id', 'version', 'status', 'product',
    'object_types', 'supported_goals', 'request_kinds',
    'positive_patterns', 'negative_patterns', 'required_slots',
    'evidence_plan', 'hypotheses', 'exclusion_checks', 'action_refs',
    'verification', 'boundaries', 'source_refs',
    'confidence', 'label_audit', 'valid_from', 'valid_to', 'noise_flags',
}
STEP_KEYS = {'id', 'purpose', 'api_ref', 'source_type', 'when', 'collects'}
EVIDENCE_SOURCE_TYPES = ('dns_provider', 'dns_public', 'console_observed',
                         'log_observed', 'screenshot', 'text')
HYP_KEYS = {'id', 'claim', 'support_conditions', 'refute_conditions',
            'unknown_conditions', 'next_checks'}
SOURCE_KEYS = {'type', 'ref'}
VERIFICATION_KEYS = {'config_check', 'symptom_check', 'cannot_verify_path'}
AUDIT_KEYS = {'sample_size', 'note'}

ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,63}$')
CASE_REF_RE = re.compile(r'^case:[a-z0-9][a-z0-9-]{7,}$')
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

# 疑似敏感信息启发式。命中即拒绝，错误只给字段路径，
# 绝不回显命中的值。这是形态启发式，不是真实性判定，也不能保证覆盖
# 所有变体（如混合字母数字的 secret）——语义脱敏由人工审核兜底。
PII_PATTERNS = (
    ('pii/suspected-mobile', '疑似手机号',
     re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('pii/suspected-phone', '疑似国际电话号码',
     re.compile(r'\+\d{8,15}(?!\d)')),
    ('pii/suspected-email', '疑似邮箱',
     re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')),
    ('pii/suspected-access-key', '疑似 AccessKey ID',
     re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{12,30}(?![A-Za-z0-9])')),
    ('pii/suspected-sts-token', '疑似 STS 令牌',
     re.compile(r'(?<![A-Za-z0-9])STS\.[A-Za-z0-9]{16,}')),
    ('pii/suspected-ticket-number', '疑似真实长编号/长数字标识',
     re.compile(r'(?<!\d)\d{10,}(?!\d)')),
)
PLACEHOLDERS = {'todo', 'tbd', 'n/a', 'na', 'none', 'null', '无', '待补', '-', '...'}


def iss(code, field, message, file=None):
    return {'file': file, 'code': code, 'field': field, 'message': message}


def _read_json(root, rel):
    with open(os.path.join(root, *rel.split('/')), encoding='utf-8') as handle:
        return json.load(handle)


def parse_date(value):
    """ISO YYYY-MM-DD -> datetime.date；非法返回 None。"""
    if not isinstance(value, str) or not DATE_RE.match(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


# --------------------------------------------------------------- context

def load_context(root=REPO_ROOT):
    """读取只读 API 注册表与已核验文档 URL。任一不可读 -> ok=False，
    下游校验 fail-closed（引用无法核验即拒绝）。"""
    ctx = {'ok': True, 'errors': [], 'api_kind': {}, 'api_op': {},
           'verified_urls': set()}
    try:
        registry = _read_json(root, REGISTRY_REL)
        for entry in registry.get('apis', []):
            if isinstance(entry, dict) and isinstance(entry.get('id'), str):
                ctx['api_kind'][entry['id']] = entry.get('kind')
                ctx['api_op'][entry['id']] = entry.get('cli_op')
    except (OSError, ValueError, AttributeError) as exc:
        ctx['ok'] = False
        ctx['errors'].append(iss('context/registry-unreadable', REGISTRY_REL,
                                 'api-registry.json 读取/解析失败: %s' % exc))
    try:
        anchors = _read_json(root, ANCHORS_REL)
        for anchor in anchors.get('anchors', []):
            if isinstance(anchor, dict) and anchor.get('status') == 'verified' \
                    and isinstance(anchor.get('url'), str):
                ctx['verified_urls'].add(anchor['url'])
        for citation in anchors.get('verified_citations', []):
            if isinstance(citation, dict) and isinstance(citation.get('url'), str):
                ctx['verified_urls'].add(citation['url'])
    except (OSError, ValueError, AttributeError) as exc:
        ctx['ok'] = False
        ctx['errors'].append(iss('context/doc-anchors-unreadable', ANCHORS_REL,
                                 'doc-anchors.json 读取/解析失败: %s' % exc))
    return ctx


# ------------------------------------------------------------------- PII

def scan_pii(value, path=''):
    """递归扫描所有字符串值；只报字段路径与类别，不回显值。"""
    out = []
    if isinstance(value, dict):
        for key in sorted(value):
            child = '%s.%s' % (path, key) if path else str(key)
            out.extend(scan_pii(value[key], child))
    elif isinstance(value, list):
        for pos, item in enumerate(value):
            out.extend(scan_pii(item, '%s[%d]' % (path, pos)))
    elif isinstance(value, str):
        for code, label, pattern in PII_PATTERNS:
            if pattern.search(value):
                out.append(iss(code, path or '(root)',
                                 '%s：命中即拒绝，值不回显' % label))
    return out


# ---------------------------------------------------------- card checks

def _str_list_errors(value, field, min_items=0):
    """字符串数组通用检查：类型、元素非空、最小条数。"""
    errors = []
    if not isinstance(value, list):
        return [iss('schema/bad-type', field, '必须是字符串数组')]
    for pos, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(iss('schema/bad-item', '%s[%d]' % (field, pos),
                              '元素必须是非空字符串'))
    if len(value) < min_items:
        errors.append(iss('schema/too-few-items', field,
                          '至少需要 %d 条，实际 %d 条' % (min_items, len(value))))
    return errors


def _closed_keys_errors(obj, allowed, field):
    errors = []
    for key in sorted(set(obj) - allowed):
        errors.append(iss('schema/unknown-field', '%s.%s' % (field, key),
                          '未登记字段（封闭契约）'))
    for key in sorted(allowed - set(obj)):
        errors.append(iss('schema/missing-field', '%s.%s' % (field, key),
                          '缺少必填字段'))
    return errors


def _closed_keys_errors_required(obj, allowed, required, field):
    errors = []
    for key in sorted(set(obj) - allowed):
        errors.append(iss('schema/unknown-field', '%s.%s' % (field, key),
                          '未登记字段（封闭契约）'))
    for key in sorted(required - set(obj)):
        errors.append(iss('schema/missing-field', '%s.%s' % (field, key),
                          '缺少必填字段'))
    return errors


def _nonempty_str_errors(value, field):
    if not isinstance(value, str):
        return [iss('schema/bad-type', field, '必须是字符串')]
    if not value.strip():
        return [iss('schema/empty-value', field, '不得为空')]
    return []


def validate_card(card, ctx, today=None):
    """单卡校验，返回错误列表（file 由调用方填充）。today 可注入以便测试。"""
    if today is None:
        today = datetime.date.today()
    if not isinstance(card, dict):
        return [iss('card/not-object', '(root)', '卡片顶层必须是 JSON 对象')]
    errors = []
    errors.extend(_closed_keys_errors(card, CARD_KEYS, '(root)'))
    errors.extend(scan_pii(card))

    status = card.get('status') if card.get('status') in STATUSES else None
    is_active = status == 'active'

    # 1. 标识 / 版本 / 状态 / 产品
    card_id = card.get('id')
    errors.extend(_nonempty_str_errors(card_id, 'id'))
    if isinstance(card_id, str) and card_id.strip() and not ID_RE.match(card_id):
        errors.append(iss('schema/bad-id', 'id',
                          'id 必须匹配 ^[a-z0-9][a-z0-9-]{2,63}$'))
    errors.extend(_nonempty_str_errors(card.get('version'), 'version'))
    if 'status' in card and status is None:
        errors.append(iss('schema/bad-enum', 'status',
                          'status 必须是 draft/reviewed/active/retired'))
    errors.extend(_nonempty_str_errors(card.get('product'), 'product'))

    # 适用对象 / 所求结果 / 请求 kinds / 模式 / 槽位
    for field in ('object_types', 'supported_goals', 'request_kinds',
                  'positive_patterns'):
        if field in card:
            errors.extend(_str_list_errors(card[field], field, min_items=1))
    if 'negative_patterns' in card:
        errors.extend(_str_list_errors(
            card['negative_patterns'], 'negative_patterns',
            min_items=2 if is_active else 0))
    for field in ('required_slots', 'exclusion_checks', 'boundaries', 'noise_flags'):
        if field in card:
            errors.extend(_str_list_errors(card[field], field))

    # 3. 证据计划：api_ref 必须在 API 注册表且为只读接口
    plan = card.get('evidence_plan')
    if 'evidence_plan' in card:
        if not isinstance(plan, list) or not plan:
            errors.append(iss('schema/too-few-items', 'evidence_plan',
                              '证据计划必须是非空数组'))
        else:
            seen_steps = set()
            for pos, step in enumerate(plan):
                tag = 'evidence_plan[%d]' % pos
                if not isinstance(step, dict):
                    errors.append(iss('schema/bad-type', tag, '步骤必须是对象'))
                    continue
                errors.extend(_closed_keys_errors_required(
                    step, STEP_KEYS, {'id', 'purpose', 'when', 'collects'}, tag))
                sid = step.get('id')
                errors.extend(_nonempty_str_errors(sid, tag + '.id'))
                if isinstance(sid, str) and sid.strip():
                    if sid in seen_steps:
                        errors.append(iss('card/duplicate-step-id', tag + '.id',
                                          '证据步骤 id 卡内重复'))
                    seen_steps.add(sid)
                errors.extend(_nonempty_str_errors(step.get('purpose'), tag + '.purpose'))
                errors.extend(_nonempty_str_errors(step.get('when'), tag + '.when'))
                if 'collects' in step:
                    errors.extend(_str_list_errors(step['collects'], tag + '.collects',
                                                   min_items=1))
                api_ref = step.get('api_ref')
                source_type = step.get('source_type')
                if ('api_ref' in step) == ('source_type' in step):
                    errors.append(iss('schema/source-ambiguous', tag,
                                      'api_ref 与 source_type 必须且只能有一个'))
                elif source_type is not None:
                    if source_type not in EVIDENCE_SOURCE_TYPES:
                        errors.append(iss('schema/bad-source-type',
                                          tag + '.source_type',
                                          'source_type 必须是登记的非 API 来源'))
                else:
                    errors.extend(_nonempty_str_errors(api_ref, tag + '.api_ref'))
                    if isinstance(api_ref, str) and api_ref.strip():
                        if api_ref in RETIRED_WRITE_APIS:
                            errors.append(iss('ref/evidence-write-api', tag + '.api_ref',
                                              '证据步骤是只读步骤，不得引用已取消的写接口'))
                        elif api_ref not in ctx['api_kind']:
                            errors.append(iss('ref/api-unknown', tag + '.api_ref',
                                              'api_ref 未在 API 注册表登记'))
                        elif ctx['api_kind'][api_ref] != 'read':
                            errors.append(iss('ref/evidence-write-api', tag + '.api_ref',
                                              '证据步骤是只读步骤，不得引用写接口'))

    # 5. 候选根因：support/refute/unknown 三组均非空
    hypotheses = card.get('hypotheses')
    if 'hypotheses' in card:
        if not isinstance(hypotheses, list) or not hypotheses:
            errors.append(iss('schema/too-few-items', 'hypotheses',
                              '候选根因必须是非空数组'))
        else:
            seen_hyp = set()
            for pos, hyp in enumerate(hypotheses):
                tag = 'hypotheses[%d]' % pos
                if not isinstance(hyp, dict):
                    errors.append(iss('schema/bad-type', tag, '假设必须是对象'))
                    continue
                errors.extend(_closed_keys_errors(hyp, HYP_KEYS, tag))
                hid = hyp.get('id')
                errors.extend(_nonempty_str_errors(hid, tag + '.id'))
                if isinstance(hid, str) and hid.strip():
                    if hid in seen_hyp:
                        errors.append(iss('card/duplicate-hypothesis-id', tag + '.id',
                                          '假设 id 卡内重复'))
                    seen_hyp.add(hid)
                errors.extend(_nonempty_str_errors(hyp.get('claim'), tag + '.claim'))
                for group in ('support_conditions', 'refute_conditions',
                              'unknown_conditions'):
                    if group in hyp:
                        errs = _str_list_errors(hyp[group], '%s.%s' % (tag, group),
                                                min_items=1)
                        for err in errs:
                            if err['code'] == 'schema/too-few-items':
                                err['code'] = 'card/unconditional-hypothesis'
                                err['message'] = '三组条件都必须非空，禁止无条件根因'
                        errors.extend(errs)
                if 'next_checks' in hyp:
                    errors.extend(_str_list_errors(hyp['next_checks'], tag + '.next_checks'))

    # 4. 本套件已取消全部代客操作：action_refs 必须为空数组
    if 'action_refs' in card:
        refs = card['action_refs']
        errors.extend(_str_list_errors(refs, 'action_refs'))
        if isinstance(refs, list) and refs:
            errors.append(iss('ref/actions-disabled', 'action_refs',
                              '本套件已取消代客操作，action_refs 必须为空数组'))

    # 6. 验证方式三项必填
    verification = card.get('verification')
    if 'verification' in card:
        if not isinstance(verification, dict):
            errors.append(iss('schema/bad-type', 'verification', '必须是对象'))
        else:
            errors.extend(_closed_keys_errors(verification, VERIFICATION_KEYS,
                                              'verification'))
            for field in sorted(VERIFICATION_KEYS):
                errors.extend(_nonempty_str_errors(verification.get(field),
                                                   'verification.%s' % field))
            cvp = verification.get('cannot_verify_path')
            if isinstance(cvp, str) and cvp.strip().lower() in PLACEHOLDERS:
                errors.append(iss('card/cannot-verify-placeholder',
                                  'verification.cannot_verify_path',
                                  '必须说明无法验证时如何如实告知，不得用占位符'))

    # 8. 出处
    sources = card.get('source_refs')
    if 'source_refs' in card:
        if not isinstance(sources, list) or not sources:
            errors.append(iss('schema/too-few-items', 'source_refs',
                              '出处至少 1 条'))
        else:
            for pos, source in enumerate(sources):
                tag = 'source_refs[%d]' % pos
                if not isinstance(source, dict):
                    errors.append(iss('schema/bad-type', tag, '出处必须是对象'))
                    continue
                errors.extend(_closed_keys_errors(source, SOURCE_KEYS, tag))
                stype = source.get('type')
                if stype not in SOURCE_TYPES:
                    errors.append(iss('schema/bad-enum', tag + '.type',
                                      'type 必须是 official/case/handling'))
                ref = source.get('ref')
                errors.extend(_nonempty_str_errors(ref, tag + '.ref'))
                if not isinstance(ref, str) or not ref.strip():
                    continue
                if stype == 'case' and not CASE_REF_RE.match(ref):
                    errors.append(iss('ref/case-format', tag + '.ref',
                                      'case 引用必须匹配 case:[a-z0-9][a-z0-9-]{7,}'))
                elif stype == 'official':
                    if not ref.startswith(OFFICIAL_PREFIXES):
                        errors.append(iss('ref/official-host', tag + '.ref',
                                          'official 引用必须是 help.aliyun.com 或 api.aliyun.com'))
                    elif ref not in ctx['verified_urls']:
                        errors.append(iss('ref/official-unverified', tag + '.ref',
                                          'official 引用未命中 doc-anchors.json 已核验集合'))

    # 5/7. confidence 与标注审核
    confidence = card.get('confidence')
    if 'confidence' in card and confidence not in CONFIDENCES:
        errors.append(iss('schema/bad-enum', 'confidence',
                          'confidence 必须是 verified/inferred/unknown'))
    if is_active and confidence == 'unknown':
        errors.append(iss('card/active-confidence-unknown', 'confidence',
                          'active 卡 confidence 不得为 unknown'))
    audit = card.get('label_audit')
    if 'label_audit' in card:
        if not isinstance(audit, dict):
            errors.append(iss('schema/bad-type', 'label_audit', '必须是对象'))
        else:
            errors.extend(_closed_keys_errors_required(
                audit, AUDIT_KEYS, {'sample_size'}, 'label_audit'))
            sample = audit.get('sample_size')
            if not isinstance(sample, int) or isinstance(sample, bool):
                errors.append(iss('schema/bad-type', 'label_audit.sample_size',
                                  '必须是整数'))
            elif sample < 0:
                errors.append(iss('schema/bad-value', 'label_audit.sample_size',
                                  '不得为负'))
            elif is_active and sample < 30:
                errors.append(iss('audit/sample-size-too-small',
                                  'label_audit.sample_size',
                                  'active 卡样本量必须 >= 30'))
            note = audit.get('note')
            if note is not None:
                errors.extend(_nonempty_str_errors(note, 'label_audit.note'))

    # 9. 有效期
    valid_from = parse_date(card.get('valid_from'))
    if 'valid_from' in card and valid_from is None:
        errors.append(iss('schema/bad-date', 'valid_from',
                          '必须是真实日期 YYYY-MM-DD'))
    valid_to_raw = card.get('valid_to')
    valid_to = None
    if 'valid_to' in card and valid_to_raw is not None:
        valid_to = parse_date(valid_to_raw)
        if valid_to is None:
            errors.append(iss('schema/bad-date', 'valid_to',
                              '必须是真实日期 YYYY-MM-DD 或 null'))
    if valid_from is not None and valid_to is not None and valid_from > valid_to:
        errors.append(iss('card/date-range-invalid', 'valid_to',
                          'valid_from 必须 <= valid_to'))
    if status in ('draft', 'reviewed', 'active') and valid_to is not None \
            and valid_to < today:
        errors.append(iss('card/expired', 'valid_to',
                          '非 retired 卡已过期（valid_to 早于今天）'))
    if is_active and valid_from is not None and valid_from > today:
        errors.append(iss('card/not-yet-valid', 'valid_from',
                          'active 卡必须已生效（valid_from 不得晚于今天）'))
    return errors


# ------------------------------------------------------------- directory

def list_card_files(cards_dir):
    if not os.path.isdir(cards_dir):
        return []
    return sorted(name for name in os.listdir(cards_dir)
                  if name.endswith('.json')
                  and os.path.isfile(os.path.join(cards_dir, name)))


def validate_directory(cards_dir, ctx, today=None):
    """校验目录内全部 *.json（每文件一张卡）。目录不存在 = 空库，通过。"""
    if today is None:
        today = datetime.date.today()
    cards_dir = os.path.abspath(cards_dir)
    errors = [dict(err, file='(context)') for err in ctx['errors']]
    files = []
    if os.path.exists(cards_dir) and not os.path.isdir(cards_dir):
        errors.append(iss('cards/not-a-directory', '(dir)',
                          '卡片路径不是目录: %s' % cards_dir, file='(dir)'))
    seen_ids = {}
    for name in list_card_files(cards_dir):
        path = os.path.join(cards_dir, name)
        card = None
        file_errors = []
        try:
            with open(path, encoding='utf-8') as handle:
                card = json.load(handle)
        except OSError as exc:
            file_errors.append(iss('card/unreadable', '(file)',
                                   '文件读取失败: %s' % (exc.strerror or '未知错误')))
        except ValueError as exc:
            file_errors.append(iss('card/invalid-json', '(file)',
                                   'JSON 解析失败: %s (line %s)'
                                   % (getattr(exc, 'msg', 'bad json'),
                                      getattr(exc, 'lineno', '?'))))
        if card is not None:
            file_errors.extend(validate_card(card, ctx, today))
            card_id = card.get('id') if isinstance(card, dict) else None
            if isinstance(card_id, str) and card_id.strip():
                if card_id in seen_ids:
                    file_errors.append(iss('card/duplicate-id', 'id',
                                           'id 与文件 %s 重复' % seen_ids[card_id]))
                else:
                    seen_ids[card_id] = name
        file_errors = [dict(err, file=name) for err in file_errors]
        errors.extend(file_errors)
        files.append({'file': name, 'card': card, 'errors': file_errors,
                      'valid': not file_errors and ctx['ok']})
    errors.sort(key=lambda err: (err['file'] or '', err['code'],
                                 err['field'], err['message']))
    return {'ok': not errors, 'cards_dir': cards_dir, 'files': files,
            'errors': errors}


def _in_window(card, today):
    valid_from = parse_date(card.get('valid_from'))
    valid_to = parse_date(card.get('valid_to'))
    if valid_from is not None and valid_from > today:
        return False
    if valid_to is not None and valid_to < today:
        return False
    return True


def usable_active_cards(result, today):
    """fail-closed：只有整体校验通过、status=active 且在有效期内的卡才算数。"""
    out = []
    for item in result['files']:
        card = item['card']
        if item['valid'] and isinstance(card, dict) \
                and card.get('status') == 'active' and _in_window(card, today):
            out.append(card)
    return out


def status(cards_dir, ctx, today=None):
    if today is None:
        today = datetime.date.today()
    result = validate_directory(cards_dir, ctx, today)
    active = usable_active_cards(result, today)
    draft = sum(1 for item in result['files']
                if item['valid'] and isinstance(item['card'], dict)
                and item['card'].get('status') == 'draft')
    return {'cards': len(result['files']), 'active': len(active),
            'draft': draft, 'mode': 'fail-closed' if not active else 'normal'}


def resolve_goal(goal_id, cards_dir, ctx, today=None):
    """只返回 active 卡；没有可用 active 卡 -> no_active_capability。
    绝不猜测或生成根因；有 active 卡但 goal 未登记 -> goal_not_supported。"""
    if today is None:
        today = datetime.date.today()
    result = validate_directory(cards_dir, ctx, today)
    active = usable_active_cards(result, today)
    if not active:
        return {'matched': False, 'reason': 'no_active_capability'}
    hits = [card for card in active if goal_id in card.get('supported_goals', [])]
    if not hits:
        return {'matched': False, 'reason': 'goal_not_supported'}
    hits.sort(key=lambda card: card['id'])
    return {'matched': True, 'goal': goal_id,
            'cards': [{'id': card['id'], 'version': card['version'],
                       'product': card['product']} for card in hits]}


# ------------------------------------------------------------------- CLI

def print_validate_text(result):
    print('capability validate: %s' % ('PASS' if result['ok'] else 'FAIL'))
    print('cards dir: %s' % result['cards_dir'])
    print('cards: %d errors: %d' % (len(result['files']), len(result['errors'])))
    for err in result['errors']:
        print('  - %s %s [%s]: %s'
              % (err['file'], err['code'], err['field'], err['message']))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='场景卡片编译器（离线只读，空库 fail-closed）')
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--validate', action='store_true',
                         help='校验卡片目录内全部 *.json')
    command.add_argument('--status', action='store_true',
                         help='输出 {cards, active, draft, mode}')
    command.add_argument('--resolve-goal', metavar='GOAL_ID',
                         help='只解析 active 卡的 supported_goals')
    parser.add_argument('--cards', metavar='DIR',
                        help='卡片目录（仅 --validate；默认 references/capabilities/）')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)
    if args.cards is not None and not args.validate:
        parser.error('--cards 只能与 --validate 同用')
    if args.resolve_goal is not None and not args.resolve_goal.strip():
        parser.error('--resolve-goal 需要非空 goal id')

    cards_dir = args.cards if args.cards is not None \
        else os.path.join(REPO_ROOT, *CARDS_REL.split('/'))
    ctx = load_context()
    today = datetime.date.today()

    if args.validate:
        result = validate_directory(cards_dir, ctx, today)
        if args.json:
            print(json.dumps({'ok': result['ok'], 'cards_dir': result['cards_dir'],
                              'card_count': len(result['files']),
                              'error_count': len(result['errors']),
                              'errors': result['errors']},
                             ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print_validate_text(result)
        return 0 if result['ok'] else 1
    if args.status:
        report = status(cards_dir, ctx, today)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print('cards: %d active: %d draft: %d mode: %s'
                  % (report['cards'], report['active'], report['draft'],
                     report['mode']))
        return 0
    answer = resolve_goal(args.resolve_goal, cards_dir, ctx, today)
    if args.json:
        print(json.dumps(answer, ensure_ascii=False, indent=2, sort_keys=True))
    elif answer['matched']:
        print('matched: true goal: %s' % answer['goal'])
        for card in answer['cards']:
            print('card: %s (version %s, product %s)'
                  % (card['id'], card['version'], card['product']))
    else:
        print('matched: false reason: %s' % answer['reason'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
