#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""固定模板卡片层：指南类与转交类模板。

职责（只做固定模板，不做诊断）：
- 读取并整份校验 references/v2-card-routing.json + v2-guides.json + v2-handoffs.json；
  校验 schema、数量（50 路由 / 12 指南 / 3 转交）、子场景集合与 scenario-rules.json 一致、
  模板引用存在、诊断卡引用存在且 goal 与卡的 supported_goals 一致；
  任何一项非法 -> None（fail-closed，不猜测、不降级成诊断）。
- 按问题命中 C/D 子场景：复用 _trigger_route.rank_sub（scenario-rules.json 的
  patterns/requires/excludes + 槽位），不做 LLM 判断；
  D 类明确意图（退订退款 / 违规整改 / 商务转交）优先于诊断 goal。
- 渲染固定对客文本（result + answer + next_steps + limits + 可选 followup），由调用方做输出校验。
- 对客文本统一为「诊断结果 + 诊断报告 + 下一步：请您……」格式（customer_report 渲染），
  不出现旧标题与内部状态词；status=guide-only 等信封语义不变。

边界：
- 不采集账号证据、不读取凭证、不联网、不执行动作、不写文件、不产生 hypotheses；
- 不 import 离线库（capability / evidence_engine / output_gate），保持运行时隔离；
- 输出文本不含卡名、模板 id、API 名、证据 id、内部字段。
"""
import json
import os
import re
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import customer_report  # noqa: E402

REPO_ROOT = os.path.dirname(SDIR)

ROUTING_REL = 'references/v2-card-routing.json'
GUIDES_REL = 'references/v2-guides.json'
HANDOFFS_REL = 'references/v2-handoffs.json'
RULES_REL = 'references/scenario-rules.json'
CARDS_REL = 'references/capabilities'

ROUTING_SCHEMA = 'cdn-v2-card-routing/1'
GUIDES_SCHEMA = 'cdn-v2-guides/1'
HANDOFFS_SCHEMA = 'cdn-v2-handoffs/1'

CARD_KINDS = ('diagnosis', 'guide', 'handoff')
NON_DIAGNOSIS_KINDS = ('guide', 'handoff')
ROUTE_KEYS = {'sub_scenario', 'card_kind', 'card_id', 'template_id', 'goal'}
TEMPLATE_KEYS = {'id', 'sub_scenario', 'card_kind', 'title', 'answer',
                 'next_steps', 'limits', 'action_class'}
# 统一对客格式新增：result（诊断结果句，必填）；followup（结尾礼貌追问，可选）。
TEMPLATE_RESULT_KEYS = TEMPLATE_KEYS | {'result'}
TEMPLATE_OPTIONAL_KEYS = {'followup'}
ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,63}$')
ACTION_CLASS = 'guide-only'

ROUTE_COUNT = 50
GUIDE_COUNT = 12
HANDOFF_COUNT = 3
KIND_COUNTS = {'diagnosis': 35, 'guide': GUIDE_COUNT, 'handoff': HANDOFF_COUNT}

# guide/handoff 的 goal 命名空间（仅作快速过滤；权威判定仍是路由表）。
GUIDE_GOAL_PREFIX = 'guide_'
HANDOFF_GOAL_PREFIX = 'handoff_'

# D 类明确意图：确定性短语，命中即转交（优先于诊断 goal）。
# 只取无歧义的商务/合规/退款词；"加急/购买/优惠"等可与诊断场景共现的词不在此列，
# 避免抢占配额/计费等既有诊断卡的明确问题。
HANDOFF_INTENT = (
    ('退订退款', re.compile(r'退订|退款|退费')),
    ('违规整改与内容合规', re.compile(r'违规|整改|内容合规')),
    ('商务转交', re.compile(r'商务|合同|客户经理|报价|采购|催办')),
)

# guide 子场景确定性消歧（不修改 scenario-rules.json）。
# rank_sub 的「拦截/防护/封禁」lead 规则会把 访问控制能力咨询 排到
# 攻击防护产品边界 / 备案接入拦截 前面；这里只在「首位命中本身是 guide/handoff」
# 且「竞争双方都在候选里」时做确定性改判，诊断子场景首位命中时行为完全不变。
ICP_HINT_RE = re.compile(r'备案|ICP|接入备案|取消接入|阻断', re.I)
ATTACK_HINT_RE = re.compile(r'攻击|WAF|盗刷|边缘安全|DDoS', re.I)
ACCESS_CONTROL_HINT_RE = re.compile(r'访问控制|访问频率|频率限制|频次|统一防护', re.I)
RELATIONSHIP_HINT_RE = re.compile(
    r'关系|存放|源站形态|同一台|相同的?服务器|同一服务器|'
    r'上传.{0,14}(?:文件|资源)|解析到.{0,16}(?:网盘|第三方|其他|别的)')
SELECTION_HINT_RE = re.compile(r'怎么选|如何选|选型|适合|区别|对比|比较|选择')

# (优先子场景, 竞争子场景, 优先判据, 竞争判据)：双方均为 guide 候选且首位是其一，
# 优先判据命中 -> 优先子场景；否则竞争判据命中 -> 竞争子场景；都不命中 -> 保持首位。
GUIDE_PAIR_RULES = (
    ('备案接入拦截', '访问控制能力咨询', ICP_HINT_RE, None),
    ('攻击防护产品边界', '访问控制能力咨询', ATTACK_HINT_RE, ACCESS_CONTROL_HINT_RE),
    ('产品关系与源站形态', '产品选型ESA', RELATIONSHIP_HINT_RE, SELECTION_HINT_RE),
)

# rank_sub 完全未命中时的 guide 咨询补充判据（自然问法，如
# “CDN 访问控制支持哪些能力？”不满足 scenario-rules 的 requires 前缀）。
# 仅在 ranked 为空时启用，不抢占任何已有命中；只覆盖咨询词形，不含诊断症状。
GUIDE_SUPPLEMENT = (
    ('访问控制能力咨询', re.compile(
        r'访问控制.{0,16}(?:支持|能力|有哪些|功能|范围)|'
        r'(?:支持哪些|有没有|是否支持|能不能).{0,16}访问控制|'
        r'访问频率.{0,16}(?:能力|支持|限制|设置)', re.I)),
)

_CACHE = {}


def reset_cache():
    """清空只读缓存（测试用；生产路径不需要）。"""
    _CACHE.clear()


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _active_cards(root):
    """active 卡 id -> supported_goals；目录不可读或任一卡非法 -> None（fail-closed）。"""
    directory = os.path.join(root, *CARDS_REL.split('/'))
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return None
    cards = {}
    for name in names:
        if not name.endswith('.json'):
            continue
        doc = _read_json(os.path.join(directory, name))
        if not isinstance(doc, dict):
            return None
        if doc.get('status') != 'active':
            continue
        card_id = doc.get('id')
        goals = doc.get('supported_goals')
        if not isinstance(card_id, str) or not card_id:
            return None
        if not isinstance(goals, list) or any(not isinstance(g, str) for g in goals):
            return None
        cards[card_id] = tuple(goals)
    return cards


def _templates(doc, key, kind, count, sub_scenarios):
    """校验一份模板文件；非法 -> None。返回 id -> template。"""
    if not isinstance(doc, dict) or doc.get('schema') != (
            GUIDES_SCHEMA if kind == 'guide' else HANDOFFS_SCHEMA):
        return None
    items = doc.get(key)
    if not isinstance(items, list) or len(items) != count:
        return None
    out = {}
    seen_sub = set()
    for item in items:
        if not isinstance(item, dict):
            return None
        keys = set(item)
        if keys != TEMPLATE_RESULT_KEYS and keys != TEMPLATE_RESULT_KEYS | TEMPLATE_OPTIONAL_KEYS:
            return None
        if item['card_kind'] != kind or item['action_class'] != ACTION_CLASS:
            return None
        tid = item['id']
        if not isinstance(tid, str) or not ID_RE.match(tid) or tid in out:
            return None
        name = item['sub_scenario']
        if not isinstance(name, str) or name not in sub_scenarios or name in seen_sub:
            return None
        for field in ('title', 'result', 'answer'):
            if not isinstance(item[field], str) or not item[field].strip():
                return None
        if 'followup' in item and (not isinstance(item['followup'], str)
                                   or not item['followup'].strip()):
            return None
        for field in ('next_steps', 'limits'):
            values = item[field]
            if not isinstance(values, list) or not values:
                return None
            if any(not isinstance(v, str) or not v.strip() for v in values):
                return None
        out[tid] = item
        seen_sub.add(name)
    return out


def load_bundle(root=None):
    """读取并整份校验三卡目录；任何非法 -> None（fail-closed）。"""
    root = root or REPO_ROOT
    if root in _CACHE:
        return _CACHE[root]
    bundle = _load_bundle(root)
    _CACHE[root] = bundle
    return bundle


def _load_bundle(root):
    routing = _read_json(os.path.join(root, *ROUTING_REL.split('/')))
    guides_doc = _read_json(os.path.join(root, *GUIDES_REL.split('/')))
    handoffs_doc = _read_json(os.path.join(root, *HANDOFFS_REL.split('/')))
    rules = _read_json(os.path.join(root, *RULES_REL.split('/')))
    if not isinstance(routing, dict) or routing.get('schema') != ROUTING_SCHEMA:
        return None
    if not isinstance(rules, dict):
        return None
    sub_scenarios = rules.get('sub_scenarios')
    if not isinstance(sub_scenarios, dict) or len(sub_scenarios) != ROUTE_COUNT:
        return None
    guides = _templates(guides_doc, 'guides', 'guide', GUIDE_COUNT, sub_scenarios)
    handoffs = _templates(handoffs_doc, 'handoffs', 'handoff', HANDOFF_COUNT,
                          sub_scenarios)
    if guides is None or handoffs is None:
        return None
    templates = dict(guides)
    templates.update(handoffs)
    cards = _active_cards(root)
    if cards is None:
        return None
    active_goals = {goal for goals in cards.values() for goal in goals}
    routes = routing.get('routes')
    if not isinstance(routes, list) or len(routes) != ROUTE_COUNT:
        return None
    by_sub = {}
    non_diagnosis = {}
    kinds = {kind: 0 for kind in CARD_KINDS}
    for route in routes:
        if not isinstance(route, dict) or set(route) != ROUTE_KEYS:
            return None
        name = route['sub_scenario']
        kind = route['card_kind']
        goal = route['goal']
        card_id = route['card_id']
        template_id = route['template_id']
        if not isinstance(name, str) or name not in sub_scenarios or name in by_sub:
            return None
        if kind not in CARD_KINDS:
            return None
        if not isinstance(goal, str) or not goal.strip():
            return None
        if kind == 'diagnosis':
            if template_id is not None:
                return None
            if card_id is None:
                # 暂未建独立卡（B 类）：必须有场景族 goal，且该 goal 不能被现有 active 卡覆盖。
                if goal in active_goals:
                    return None
            else:
                if not isinstance(card_id, str) or card_id not in cards:
                    return None
                if goal not in cards[card_id]:
                    return None
        else:
            if card_id is not None:
                return None
            if not isinstance(template_id, str) or template_id not in templates:
                return None
            template = templates[template_id]
            if template['sub_scenario'] != name or template['card_kind'] != kind:
                return None
            if goal in non_diagnosis:
                return None
            non_diagnosis[goal] = route
        by_sub[name] = route
        kinds[kind] += 1
    if set(by_sub) != set(sub_scenarios) or kinds != KIND_COUNTS:
        return None
    referenced = {route['template_id'] for route in routes
                  if route['card_kind'] in NON_DIAGNOSIS_KINDS}
    if referenced != set(templates):
        return None
    return {'routes': routes, 'by_sub': by_sub, 'non_diagnosis': non_diagnosis,
            'templates': templates}


def route(question, root=None):
    """问题 -> C/D 路由（确定性，无 LLM）；未命中或数据非法 -> None。

    优先级：D 类明确意图（退订退款/违规整改/商务转交）> rank_sub 首位命中。
    诊断卡的问题不在此处抢占：调用方（diagnose.route_goal）保持 SCENARIO_ROUTES 优先。
    """
    if not isinstance(question, str) or not question.strip():
        return None
    bundle = load_bundle(root)
    if bundle is None:
        return None
    for name, pattern in HANDOFF_INTENT:
        entry = bundle['by_sub'].get(name)
        if entry is not None and entry['card_kind'] == 'handoff' \
                and pattern.search(question):
            return dict(entry)
    import _trigger_route as TR
    import _guardrails as G
    # rank_sub 以 sdir/../references/scenario-rules.json 取 patterns；
    # 传入 root 时用同一份数据目录，保证路由与校验口径一致。
    sdir = SDIR if root is None else os.path.join(root, 'scripts')
    ranked = TR.rank_sub(question, sdir, slots=G.detect_known_slots(question))
    if not ranked:
        # rank_sub 未命中任何子场景时，按咨询补充判据确定性命中 guide。
        for name, pattern in GUIDE_SUPPLEMENT:
            entry = bundle['by_sub'].get(name)
            if entry is not None and entry['card_kind'] == 'guide' \
                    and pattern.search(question):
                return dict(entry)
        return None
    entry = bundle['by_sub'].get(ranked[0][1])
    if entry is None or entry['card_kind'] not in NON_DIAGNOSIS_KINDS:
        return None
    if entry['card_kind'] == 'handoff':
        return dict(entry)
    # 首位是 guide 时，在 guide 候选内做确定性消歧（攻击防护 vs 访问控制、
    # 备案 vs 访问控制、产品关系 vs 产品选型）；无规则命中保持 rank_sub 首位。
    guide_names = {name for _n, name, _owner in ranked
                   if name in bundle['by_sub']
                   and bundle['by_sub'][name]['card_kind'] == 'guide'}
    for preferred, competing, prefer_re, compete_re in GUIDE_PAIR_RULES:
        if ranked[0][1] not in (preferred, competing):
            continue
        if preferred not in guide_names or competing not in guide_names:
            continue
        if prefer_re.search(question):
            return dict(bundle['by_sub'][preferred])
        if compete_re is not None and compete_re.search(question):
            return dict(bundle['by_sub'][competing])
    return dict(entry)


def is_non_diagnosis_goal(goal, root=None):
    """goal 是否为已登记的 guide/handoff goal（未登记一律 False）。"""
    if not isinstance(goal, str):
        return False
    if not goal.startswith((GUIDE_GOAL_PREFIX, HANDOFF_GOAL_PREFIX)):
        return False
    bundle = load_bundle(root)
    return bundle is not None and goal in bundle['non_diagnosis']


def route_for_sub_scenario(name, root=None):
    """子场景名 -> C/D 路由条目；诊断子场景/未登记/数据非法 -> None。"""
    if not isinstance(name, str):
        return None
    bundle = load_bundle(root)
    if bundle is None:
        return None
    entry = bundle['by_sub'].get(name)
    if entry is not None and entry['card_kind'] in NON_DIAGNOSIS_KINDS:
        return dict(entry)
    return None


def template_for_sub_scenario(name, root=None):
    """子场景名 -> 固定模板；诊断子场景/未登记/数据非法 -> None。"""
    entry = route_for_sub_scenario(name, root)
    if entry is None:
        return None
    bundle = load_bundle(root)
    return bundle['templates'].get(entry['template_id'])


def template_for_goal(goal, root=None):
    """goal -> 固定模板；未登记或数据非法 -> None。"""
    if not is_non_diagnosis_goal(goal, root):
        return None
    bundle = load_bundle(root)
    entry = bundle['non_diagnosis'][goal]
    return bundle['templates'].get(entry['template_id'])


def render(template):
    """固定模板渲染：统一「诊断结果 + 诊断报告 + 下一步」格式；非法模板 -> None。"""
    if not isinstance(template, dict):
        return None
    keys = set(template)
    if keys != TEMPLATE_RESULT_KEYS and keys != TEMPLATE_RESULT_KEYS | TEMPLATE_OPTIONAL_KEYS:
        return None
    kind = template.get('card_kind')
    if kind not in NON_DIAGNOSIS_KINDS:
        return None
    for field in ('result', 'answer'):
        value = template.get(field)
        if not isinstance(value, str) or not value.strip():
            return None
    for field in ('next_steps', 'limits'):
        values = template.get(field)
        if not isinstance(values, list) or not values:
            return None
        if any(not isinstance(v, str) or not v.strip() for v in values):
            return None
    return customer_report.build(
        result=template['result'],
        reason=template['answer'],
        limits=template['limits'],
        next_step=customer_report.join_steps(template['next_steps']),
        followup=template.get('followup'),
        chain=customer_report.GUIDE_ONLY_CHAIN)


def conclusion(goal, root=None):
    """goal -> 固定模板结论（conclusion_id/status/answer）；未命中 -> None。

    status 恒为 guide-only：不输出 confirmed/probable/unverified 诊断状态。
    """
    template = template_for_goal(goal, root)
    if template is None:
        return None
    answer = render(template)
    if not answer:
        return None
    return {'conclusion_id': template['id'].upper().replace('-', '_'),
            'status': ACTION_CLASS, 'answer': answer,
            'card_kind': template['card_kind'],
            'sub_scenario': template['sub_scenario']}
