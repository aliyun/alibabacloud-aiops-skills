#!/usr/bin/env python3
"""外部专项技能目录 + 官方门户指引卡 + 客户告知（离线 / 只读 / Python 3.9 标准库）。

把“哪些外部 skill、官方门户地址、客户自行下载步骤、安装后是否重启、向客户显示什么”
全部收进代码注册表与渲染器，模型不得临时生成名称、链接、卡片或承诺。

硬性边界：
- 本模块不联网、不下载、不安装、不调用任何云 API；不 import urllib/socket/http；
- 不接入 diagnose.py / _skill_handoff.py 的对客运行时链：本 CLI 是离线目录与回执工具，
  `--json` 输出是内部封装（可含 token/state），不得直接对客；非 JSON 的 `--offer` 文本
  通过 `_offer_text` 输出 v3 模板；
- 只生成“官方门户下载指引”，当前技能绝不自动下载、解压、写入或安装专项技能；
- 只读解析 references/external-skills.json 与 references/customer-notices.json；
- 会话回执复用 _session（sqlite，带 TTL），落在 XDG_STATE_HOME，不写仓库。

用法：
    python3 -B scripts/skill_catalog.py --list [--json]
    python3 -B scripts/skill_catalog.py --url <slug>
    python3 -B scripts/skill_catalog.py --offer <slug> --session <id> [--json]
    python3 -B scripts/skill_catalog.py --consent <slug> --token <T> --answer A --session <id>
    python3 -B scripts/skill_catalog.py --status [--json]
    # 测试可加 --catalog <副本路径> 指向 tempfile 目录里的目录副本。
退出码：0 = 正常返回（含 declined / instruction）；1 = 拒绝/校验失败；2 = 用法错误。
"""
import argparse
import json
import os
import re
import secrets
import sys

import _session as S
import _notices as N
import customer_report as CR

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_REL = 'references/external-skills.json'

SCHEMA_ID = 'cdn-external-skills/1'
TOP_LEVEL_KEYS = {'schema', 'download_url_template', 'allowed_hosts', 'skills'}
ENTRY_KEYS = {'slug', 'title', 'version', 'mode', 'capabilities', 'why',
              'download', 'install', 'integrity', 'status'}
DOWNLOAD_KEYS = {'method'}
INSTALL_KEYS = {'policy', 'requires_restart'}
INTEGRITY_KEYS = {'sha256', 'size_bytes'}

CANONICAL_TEMPLATE = 'https://skills.aliyun.com/api/public/skills/{slug}/download'
ALLOWED_HOSTS = frozenset({'skills.aliyun.com'})
SLUG_RE = re.compile(r'^alibabacloud-[a-z0-9][a-z0-9-]*$')
SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
DOWNLOAD_METHODS = frozenset({'platform'})
INSTALL_POLICIES = frozenset({'portal_instruction'})
STATUSES = frozenset({'approved', 'pending_pin'})
UNPINNED_VERSION = 'reviewed-unpinned'

OFFER_KIND = 'skill_offer'
OFFER_TTL = 300
LOCAL_STATES = ('absent', 'unverified', 'verified')
# 仅检查平台/用户通过 CDN_LOCAL_SKILL_ROOTS 显式传入的目录；不设默认宿主技能目录。
LOCAL_ROOTS_ENV = 'CDN_LOCAL_SKILL_ROOTS'
INSTALL_STEPS = (
    '使用你的 Agent 或浏览器打开 download_url 给出的官方门户地址，自行下载技能包。',
    '按门户页面指引自行安装到本机技能目录。',
    '安装完成后重启对话生效。',
)


def load_catalog(path=None):
    with open(path or os.path.join(REPO_ROOT, *CATALOG_REL.split('/')), encoding='utf-8') as handle:
        return json.load(handle)


def _integrity_full(integrity):
    if not isinstance(integrity, dict) or set(integrity) != INTEGRITY_KEYS:
        return False
    sha = integrity.get('sha256')
    size = integrity.get('size_bytes')
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        return False
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        return False
    return True


def validate_catalog(data):
    """结构校验，返回错误列表（每项 {slug, reason}）。空列表 = 合法。"""
    errors = []

    def err(slug, reason):
        errors.append({'slug': slug, 'reason': reason})

    if not isinstance(data, dict):
        return [{'slug': None, 'reason': 'not_object'}]
    if set(data) != TOP_LEVEL_KEYS:
        err(None, 'top_level_keys')
    if data.get('schema') != SCHEMA_ID:
        err(None, 'schema')
    if data.get('download_url_template') != CANONICAL_TEMPLATE:
        err(None, 'template_tampered')
    hosts = data.get('allowed_hosts')
    if not isinstance(hosts, list) or not hosts or any(not isinstance(h, str) for h in hosts):
        err(None, 'allowed_hosts_type')
    elif any(h not in ALLOWED_HOSTS for h in hosts):
        err(None, 'host_not_allowlisted')
    skills = data.get('skills')
    if not isinstance(skills, list):
        err(None, 'skills_not_list')
        return errors
    seen = set()
    for entry in skills:
        if not isinstance(entry, dict):
            err(None, 'entry_not_object')
            continue
        slug = entry.get('slug')
        label = slug if isinstance(slug, str) else None
        if set(entry) != ENTRY_KEYS:
            err(label, 'entry_keys')
        if not isinstance(slug, str) or not SLUG_RE.match(slug):
            err(label, 'slug_format')
        elif slug in seen:
            err(label, 'duplicate_slug')
        else:
            seen.add(slug)
        for field in ('title', 'version', 'mode', 'why'):
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                err(label, 'field_empty:' + field)
        caps = entry.get('capabilities')
        if not isinstance(caps, list) or not caps \
                or any(not isinstance(c, str) or not c.strip() for c in caps):
            err(label, 'capabilities_invalid')
        elif len(set(caps)) != len(caps):
            err(label, 'capabilities_duplicate')
        download = entry.get('download')
        if not isinstance(download, dict) or set(download) != DOWNLOAD_KEYS:
            err(label, 'download_keys')
        elif download.get('method') not in DOWNLOAD_METHODS:
            err(label, 'download_method')
        install = entry.get('install')
        policy = None
        if not isinstance(install, dict) or set(install) != INSTALL_KEYS:
            err(label, 'install_keys')
        else:
            policy = install.get('policy')
            if policy not in INSTALL_POLICIES:
                err(label, 'install_policy')
            if not isinstance(install.get('requires_restart'), bool):
                err(label, 'requires_restart_type')
            if policy == 'portal_instruction' and install.get('requires_restart') is not True:
                err(label, 'portal_requires_restart')
        integrity = entry.get('integrity')
        version = entry.get('version')
        if policy == 'portal_instruction':
            if integrity is not None:
                err(label, 'portal_integrity_must_be_null')
            if version != UNPINNED_VERSION:
                err(label, 'version_not_unpinned')
        if entry.get('status') not in STATUSES:
            err(label, 'status')
    return errors


def catalog_version(data):
    return S.digest(data)


def get_entry(data, slug):
    for entry in data.get('skills', []):
        if isinstance(entry, dict) and entry.get('slug') == slug:
            return entry
    return None


def download_url(slug):
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise ValueError('skill_not_allowed')
    return CANONICAL_TEMPLATE.format(slug=slug)


def _configured_local_roots(roots=None):
    if roots is not None:
        return [os.path.expanduser(p) for p in roots]
    configured = os.environ.get(LOCAL_ROOTS_ENV, '').strip()
    return [os.path.expanduser(p) for p in configured.split(os.pathsep) if p.strip()]


def local_state(slug, roots=None):
    """只判 absent / unverified；仅读取显式配置的本地根，默认不扫描宿主目录。"""
    for root in _configured_local_roots(roots):
        if os.path.isfile(os.path.join(root, slug, 'SKILL.md')):
            return 'unverified'
    return 'absent'


def build_offer_card(entry, state, url, version):
    """纯函数：确定性卡片内容（不含随机令牌）。state ∈ absent/unverified/verified。"""
    if state not in LOCAL_STATES:
        raise ValueError('invalid_local_state')
    policy = entry['install']['policy']
    requires_restart = bool(entry['install']['requires_restart'])
    state_note = {
        'absent': '本机未检测到该专项技能。',
        'unverified': '本机检测到同名技能目录，但未锁定摘要，无法核验其内容；本流程不会修改、更新或替换它。',
        'verified': '本机已存在该专项技能且摘要核验通过，可直接使用，无需下载。',
    }[state]
    if state == 'verified':
        install_note = '本机已核验该专项，直接使用，无需下载或安装。'
        restart_note = ''
    else:
        install_note = '指引方式：官方门户下载指引。不会代为下载、解压或安装。'
        restart_note = '安装后请重启对话。'
    if state == 'verified':
        a_text = 'A：直接使用本机已核验的专项技能（无需下载）。'
    elif state == 'unverified':
        a_text = 'A：查看官方门户下载指引（不会改动你本机已有的同名目录）。'
    else:
        a_text = 'A：查看该专项的官方门户下载指引（含门户地址与重启提示）。'
    return {
        'card': 'skill_install_offer/1',
        'slug': entry['slug'],
        'title': entry['title'],
        'source': 'skills.aliyun.com（官方技能门户）',
        'version': entry['version'],
        'why': entry['why'],
        'local_state': state,
        'local_state_note': state_note,
        'install_policy': policy,
        'download_url': url,
        'requires_restart': requires_restart,
        'install_note': install_note,
        'restart_note': restart_note,
        'decline_consequence': '拒绝后将继续在当前会话内处理，相关专项能力可能不完整。',
        'options': {'A': a_text, 'B': 'B：拒绝，继续在当前会话内处理（相关能力可能不完整）。'},
        'catalog_version': version,
        'auto_install': False,
    }


def _record_key(session):
    return S.digest([OFFER_KIND, session])


def _binding(session, slug, version):
    return [session, slug, version, 'install']


def _read_record(session):
    with S.db() as conn:
        row = conn.execute('SELECT v FROM records WHERE k=?', (_record_key(session),)).fetchone()
    if not row:
        return None
    try:
        record = json.loads(row[0])
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def _verify(session, slug, version, token):
    """无副作用前置校验。返回固定原因码或 None。"""
    record = _read_record(session)
    if record is None:
        return 'consent_not_found'
    if not secrets.compare_digest(str(record.get('token') or ''), str(token or '')):
        return 'token_mismatch'
    if record.get('binding') != S.digest(_binding(session, slug, version)):
        return 'binding_mismatch'
    return None


def _consume(session, slug, version, token):
    """原子一次性消费：以 DELETE 的 rowcount 判定唯一赢家（不用 _session.redeem，避免竞态）。"""
    key = _record_key(session)
    with S.db() as conn:
        row = conn.execute('SELECT v FROM records WHERE k=?', (key,)).fetchone()
        if not row:
            return 'consent_not_found'
        try:
            record = json.loads(row[0])
        except ValueError:
            return 'consent_not_found'
        if not isinstance(record, dict):
            return 'consent_not_found'
        if not secrets.compare_digest(str(record.get('token') or ''), str(token or '')):
            return 'token_mismatch'
        if record.get('binding') != S.digest(_binding(session, slug, version)):
            return 'binding_mismatch'
        cursor = conn.execute('DELETE FROM records WHERE k=?', (key,))
        return None if cursor.rowcount == 1 else 'consent_not_found'


def _renderer(data):
    return N.NoticeRenderer(N.load_notices(), {e['slug'] for e in data['skills']})


def _load_valid(catalog_path):
    data = load_catalog(catalog_path)
    errors = validate_catalog(data)
    if errors:
        return None, {'result': 'error', 'reason': 'catalog_invalid', 'errors': errors}
    return data, None


def offer(slug, session, catalog_path=None):
    data, error = _load_valid(catalog_path)
    if error:
        return error
    entry = get_entry(data, slug)
    if entry is None:
        return {'result': 'error', 'reason': 'skill_not_allowed'}
    if entry['status'] != 'approved':
        return {'result': 'error', 'reason': 'skill_not_approved'}
    if not isinstance(session, str) or not session.strip():
        return {'result': 'error', 'reason': 'session_required'}
    version = catalog_version(data)
    card = build_offer_card(entry, local_state(slug), download_url(slug), version)
    token = S.prepare(OFFER_KIND, session, _binding(session, slug, version), ttl=OFFER_TTL)
    card.update({'result': 'offer', 'token': token, 'ttl_seconds': OFFER_TTL})
    return card


def consent(slug, session, token, answer, catalog_path=None):
    data, error = _load_valid(catalog_path)
    if error:
        return error
    entry = get_entry(data, slug)
    if entry is None:
        return {'result': 'error', 'reason': 'skill_not_allowed'}
    if entry['status'] != 'approved':
        return {'result': 'error', 'reason': 'skill_not_approved'}
    ans = str(answer or '').strip().lower()
    if ans == 'b':
        try:
            notice = _renderer(data).render('specialist_declined')
        except (N.NoticeError, OSError, ValueError):
            return {'result': 'error', 'reason': 'notices_invalid'}
        return {'result': 'declined', 'slug': slug, 'consumed': False, 'notice': notice}
    if ans != 'a':
        return {'result': 'error', 'reason': 'answer_invalid'}
    version = catalog_version(data)
    reason = _verify(session, slug, version, token)
    if reason:
        return {'result': 'error', 'reason': reason}
    reason = _consume(session, slug, version, token)
    if reason:
        return {'result': 'error', 'reason': reason}
    try:
        notice = _renderer(data).render('specialist_instruction', slug=slug)
    except (N.NoticeError, OSError, ValueError):
        return {'result': 'error', 'reason': 'notices_invalid'}
    return {'result': 'instruction', 'slug': slug, 'consumed': True,
            'install_policy': 'portal_instruction', 'download_url': download_url(slug),
            'requires_restart': bool(entry['install']['requires_restart']),
            'steps': list(INSTALL_STEPS), 'auto_install': False, 'network_used': False,
            'notice': notice}


def list_entries(data):
    return [{'slug': e['slug'], 'title': e['title'], 'status': e['status'],
             'install_policy': e['install']['policy']}
            for e in sorted(data['skills'], key=lambda x: x['slug'])]


def status(data):
    return {'schema': data['schema'], 'catalog_version': catalog_version(data),
            'entries': len(data['skills']),
            'slugs': sorted(e['slug'] for e in data['skills']),
            'unpinned': sum(1 for e in data['skills'] if e['integrity'] is None),
            'auto_install_enabled': False}


def _emit(obj, as_json, text_fn):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(text_fn(obj))


def _offer_text(card):
    """Offline catalogue CLI text fallback: customer-safe v3, never token/internal state."""
    def clean(value):
        return str(value or '').replace('本套件', '当前技能').strip()

    if card.get('result') == 'error':
        text = CR.build(
            result='暂无法生成专项技能指引。',
            reason='目标或目录信息未通过校验。',
            next_step='请您核对目标后重试，或继续在当前会话排查。')
        return text or ('诊断结果：暂无法生成专项技能指引。\n\n'
                        '诊断报告：\n原因解释：目标或目录信息未通过校验。\n\n'
                        '下一步：请您核对目标后重试，或继续在当前会话排查。')
    options = card.get('options') if isinstance(card.get('options'), dict) else {}
    steps = [
        '官方来源：%s。' % clean(card.get('source')),
        '本机状态：%s' % (clean(card.get('local_state_note'))
                          or '请按官方门户指引核对本机安装情况。'),
        clean(card.get('install_note')),
        '官方门户下载地址：%s' % clean(card.get('download_url')),
    ]
    if clean(card.get('restart_note')):
        steps.append(clean(card.get('restart_note')))
    for key in ('A', 'B'):
        if clean(options.get(key)):
            steps.append(clean(options.get(key)))
    text = CR.build(
        result='发现可用的外部专项技能「%s」，请选择是否获取官方门户指引。'
               % clean(card.get('title')),
        reason=clean(card.get('why')),
        action_verify=steps,
        limits=clean(card.get('decline_consequence')),
        next_step='请您回复 A 或 B 告知您的选择。')
    if text:
        return text
    return ('诊断结果：请选择是否获取该专项技能的官方门户指引。\n\n'
            '诊断报告：\n\n诊断链路：未读取账号数据，仅整理控制台操作指引\n\n'
            '下一步：请您回复 A 或 B 告知您的选择。')


def main(argv=None):
    parser = argparse.ArgumentParser(description='外部专项技能目录与门户指引卡（离线只读）')
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--list', action='store_true', help='列出允许的 slug/标题/状态/指引策略')
    command.add_argument('--url', metavar='SLUG', help='输出官方门户下载地址')
    command.add_argument('--offer', metavar='SLUG', help='生成 A/B 官方门户指引卡并登记一次性回执')
    command.add_argument('--consent', metavar='SLUG', help='消费回执（A-only，单次）')
    command.add_argument('--status', action='store_true', help='目录条数/允许 slug/未锁定条数')
    parser.add_argument('--session', help='会话标识（--offer/--consent 必填）')
    parser.add_argument('--token', help='一次性回执令牌（--consent 必填）')
    parser.add_argument('--answer', help='A 或 B（--consent 必填）')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    parser.add_argument('--catalog', metavar='PATH', default=None, help='目录副本路径（测试用）')
    args = parser.parse_args(argv)
    if args.offer is not None and not args.session:
        parser.error('--offer 需要 --session')
    if args.consent is not None and not (args.session and args.token and args.answer is not None):
        parser.error('--consent 需要 --session/--token/--answer')

    if args.list or args.status or args.url is not None:
        data, error = _load_valid(args.catalog)
        if error:
            _emit(error, True, lambda o: o['reason'])
            return 1
        if args.list:
            entries = list_entries(data)
            _emit(entries, args.json,
                  lambda objs: '\n'.join('%s | %s | %s | %s'
                                         % (e['slug'], e['title'], e['status'], e['install_policy'])
                                         for e in objs))
            return 0
        if args.status:
            report = status(data)
            _emit(report, args.json,
                  lambda o: 'entries: %d unpinned: %d auto_install: false\nslugs: %s'
                  % (o['entries'], o['unpinned'], ', '.join(o['slugs'])))
            return 0
        entry = get_entry(data, args.url)
        if entry is None:
            _emit({'result': 'error', 'reason': 'skill_not_allowed'}, args.json, lambda o: o['reason'])
            return 1
        url = download_url(entry['slug'])
        _emit({'result': 'url', 'slug': entry['slug'], 'url': url}, args.json, lambda o: o['url'])
        return 0

    if args.offer is not None:
        card = offer(args.offer, args.session, args.catalog)
        _emit(card, args.json, _offer_text)
        return 1 if card.get('result') == 'error' else 0

    result = consent(args.consent, args.session, args.token, args.answer, args.catalog)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if result.get('result') in ('declined', 'instruction') else 1


if __name__ == '__main__':
    sys.exit(main())
