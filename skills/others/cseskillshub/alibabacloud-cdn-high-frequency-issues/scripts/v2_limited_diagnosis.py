#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B 类证据受限子场景的固定诊断提示（证据未覆盖 -> unverified，不猜根因）。

职责（只做固定提示，不做诊断、不采证据）：
- 只读加载并整份校验 references/v2-limited-diagnosis.json：schema、恰好 10 条、
  sub_scenario 集合与 goal 映射精确、id 唯一且形态合法、字段封闭且非空、
  next_steps 1-4 条、limits 1-2 条；任何一项非法 -> None（fail-closed，不猜测、不降级）。
- route(question)：复用 references/scenario-rules.json + _trigger_route.rank_sub
  确定性命中子场景；仅当首位命中属于这 10 个 B 类子场景时返回条目（不猜、不改写排名）。
- is_limited_goal(goal)：是否为 5 个 limited goal 且模板绑定合法。
- conclusion(goal)：固定提示结论（status 恒 unverified、card_kind=limited_diagnosis），
  渲染统一「诊断结果 + 诊断报告 + 下一步：请您…… + 结尾礼貌追问」格式，不暴露模板 id。

边界：
- 不联网、不写文件、不读凭证、不调用 collector、不查询后台日志与云监控、不做探测；
- 不 import 离线库（capability / evidence_engine / output_gate 等），保持运行时隔离；
  对客文本安全由模板内容与测试（output_gate.scan_output_text）保证，本模块不调用输出校验；
- 不声称“已确认 / 已定位根因 / 已查询日志 / 已解封 / 已生效”等执行断言；
- 输出确定性：同输入多次运行字节级一致，无时变字段、无随机、无 wall-clock。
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

TEMPLATES_REL = 'references/v2-limited-diagnosis.json'
RULES_REL = 'references/scenario-rules.json'

SCHEMA = 'cdn-v2-limited-diagnosis/1'
CARD_KIND = 'limited_diagnosis'
STATUS = 'unverified'
ACTION_CLASS = 'guide-only'

TOP_KEYS = {'schema', 'templates'}
TEMPLATE_KEYS = {'id', 'sub_scenario', 'goal', 'title', 'answer',
                 'next_steps', 'limits', 'result', 'followup'}
ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,63}$')

# 固定的 10 个 B 类子场景 -> goal（v2-card-routing.json 中 card_id=null 的 B 类）。
# 顺序即文件顺序，也是同一 goal 下多条模板的确定性选择顺序。
SUB_GOALS = (
    ('日志监控API', 'log_monitor_diagnosis'),
    ('离线日志缺段', 'log_monitor_diagnosis'),
    ('盗刷异常流量', 'traffic_abuse_diagnosis'),
    ('刷新未生效', 'cache_refresh_diagnosis'),
    ('旧内容缓存Key', 'cache_refresh_diagnosis'),
    ('预热失败Range', 'cache_refresh_diagnosis'),
    ('上传链路波动', 'access_probe_diagnosis'),
    ('通用访问待探针', 'access_probe_diagnosis'),
    ('缓存命中率慢', 'access_slow_diagnosis'),
    ('跨境区域慢', 'access_slow_diagnosis'),
)
SUB_GOAL_MAP = dict(SUB_GOALS)
TEMPLATE_COUNT = len(SUB_GOALS)
# 5 个 limited goal 的命名空间（快速过滤；权威判定仍是模板绑定）。
LIMITED_GOALS = tuple(dict.fromkeys(goal for _name, goal in SUB_GOALS))

MAX_STEPS = 4
MAX_LIMITS = 2

# rank_sub 完全未命中时的 B 类自然问法补充判据。
# “通用访问待探针怎么排查？”这类问法不含 打不开/无法访问 等症状词，
# scenario-rules 的 patterns/requires 全部落空；这里按子场景名与
# “待探针/通用访问/怎么排查”词形做确定性命中。仅在 ranked 为空时启用：
# 任何已有 rank_sub 命中（B 类或更明确诊断）都保持原行为，不抢占。
LIMITED_SUPPLEMENT = (
    ('通用访问待探针', re.compile(
        r'通用访问待探针|(?:通用访问|访问).{0,8}待探针|'
        r'待探针.{0,10}(?:怎么|如何|排查)|'
        r'通用访问.{0,10}(?:怎么排查|如何排查|排查|探针)')),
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


def _nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_list(value, upper):
    return (isinstance(value, list) and 1 <= len(value) <= upper
            and all(_nonempty_str(item) for item in value))


def validate_templates(doc):
    """整份校验，返回错误码列表（空 = 合法）。封闭契约：缺字段/多字段/非法值一律拒绝。"""
    if not isinstance(doc, dict):
        return ['not-object']
    errors = []
    if set(doc) != TOP_KEYS:
        errors.append('top-level-keys')
    if doc.get('schema') != SCHEMA:
        errors.append('schema')
    items = doc.get('templates')
    if not isinstance(items, list) or len(items) != TEMPLATE_COUNT:
        errors.append('template-count')
        return errors
    seen_ids = set()
    seen_subs = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != TEMPLATE_KEYS:
            errors.append('template-keys')
            continue
        tid = item['id']
        if not isinstance(tid, str) or not ID_RE.match(tid) or tid in seen_ids:
            errors.append('template-id')
        else:
            seen_ids.add(tid)
        name = item['sub_scenario']
        if not isinstance(name, str) or name not in SUB_GOAL_MAP or name in seen_subs:
            errors.append('sub-scenario')
        else:
            seen_subs.add(name)
            if item['goal'] != SUB_GOAL_MAP[name]:
                errors.append('goal-mapping')
        if not _nonempty_str(item['title']):
            errors.append('title')
        if not _nonempty_str(item['result']):
            errors.append('result')
        if not _nonempty_str(item['answer']):
            errors.append('answer')
        if not _nonempty_str(item['followup']):
            errors.append('followup')
        if not _valid_list(item['next_steps'], MAX_STEPS):
            errors.append('next-steps')
        if not _valid_list(item['limits'], MAX_LIMITS):
            errors.append('limits')
    if seen_subs != set(SUB_GOAL_MAP):
        errors.append('sub-scenario-set')
    return errors


def _bundle(root):
    doc = _read_json(os.path.join(root, *TEMPLATES_REL.split('/')))
    if validate_templates(doc):
        return None
    templates = {}
    by_sub = {}
    by_goal = {}
    for item in doc['templates']:
        templates[item['id']] = item
        by_sub[item['sub_scenario']] = item
        by_goal.setdefault(item['goal'], []).append(item)
    return {'templates': templates, 'by_sub': by_sub, 'by_goal': by_goal}


def load(root=None):
    """读取并整份校验；合法 -> {id: template}，不可读/非法 -> None（fail-closed）。"""
    bundle = load_bundle(root)
    return None if bundle is None else bundle['templates']


def load_bundle(root=None):
    """只读缓存的整份校验结果；非法 -> None。"""
    base = REPO_ROOT if root is None else root
    if base not in _CACHE:
        _CACHE[base] = _bundle(base)
    return _CACHE[base]


def route(question, root=None):
    """问题 -> B 类固定提示条目（确定性，无 LLM）；未命中或数据非法 -> None。

    只取 rank_sub 首位命中，且该子场景必须属于这 10 个 B 类子场景；
    不抢占 active 诊断卡与 C/D 卡：调用方（diagnose.route_goal）保持既有优先级。
    """
    if not isinstance(question, str) or not question.strip():
        return None
    bundle = load_bundle(root)
    if bundle is None:
        return None
    import _trigger_route as TR
    import _guardrails as G
    # rank_sub 以 sdir/../references/scenario-rules.json 取 patterns；
    # 传入 root 时用同一份数据目录，保证路由与校验口径一致。
    sdir = SDIR if root is None else os.path.join(root, 'scripts')
    ranked = TR.rank_sub(question, sdir, slots=G.detect_known_slots(question))
    if not ranked:
        # rank_sub 未命中任何子场景时，按 B 类自然问法补充判据命中。
        for name, pattern in LIMITED_SUPPLEMENT:
            template = bundle['by_sub'].get(name)
            if template is not None and pattern.search(question):
                return dict(template)
        return None
    template = bundle['by_sub'].get(ranked[0][1])
    return dict(template) if template is not None else None


def is_limited_goal(goal, root=None):
    """goal 是否为已登记且模板绑定合法的 limited goal（未登记一律 False）。"""
    if not isinstance(goal, str) or goal not in LIMITED_GOALS:
        return False
    bundle = load_bundle(root)
    return bundle is not None and bool(bundle['by_goal'].get(goal))


def template_for_sub_scenario(name, root=None):
    """子场景名 -> 固定模板；未登记/数据非法 -> None。"""
    if not isinstance(name, str):
        return None
    bundle = load_bundle(root)
    return None if bundle is None else bundle['by_sub'].get(name)


def _template_for_goal(goal, question, root):
    """goal -> 模板：问题命中同一 goal 的子场景时用它，否则取文件顺序首条。"""
    bundle = load_bundle(root)
    if bundle is None:
        return None
    pool = bundle['by_goal'].get(goal)
    if not pool:
        return None
    if isinstance(question, str) and question.strip():
        entry = route(question, root)
        if entry is not None and entry['goal'] == goal:
            return bundle['templates'][entry['id']]
    return pool[0]


def render(template):
    """固定渲染：统一「诊断结果 + 诊断报告 + 下一步 + 追问」格式；非法 -> None。"""
    if not isinstance(template, dict) or set(template) != TEMPLATE_KEYS:
        return None
    name = template.get('sub_scenario')
    if not isinstance(name, str) or SUB_GOAL_MAP.get(name) != template.get('goal'):
        return None
    tid = template.get('id')
    if not isinstance(tid, str) or not ID_RE.match(tid):
        return None
    if not _nonempty_str(template.get('title')) or not _nonempty_str(template.get('answer')):
        return None
    if not _nonempty_str(template.get('result')) or not _nonempty_str(template.get('followup')):
        return None
    if not _valid_list(template.get('next_steps'), MAX_STEPS) \
            or not _valid_list(template.get('limits'), MAX_LIMITS):
        return None
    return customer_report.build(
        result=template['result'],
        reason=template['answer'],
        limits=template['limits'],
        next_step=customer_report.join_steps(template['next_steps']),
        followup=template['followup'],
        chain=customer_report.GUIDE_ONLY_CHAIN)


def conclusion(goal, question=None, root=None):
    """goal -> 固定提示结论；未登记/数据非法 -> None。

    status 恒 unverified：证据未覆盖，不声称确定根因、不伪造日志与后台证据。
    question 可选：命中同一 goal 的 B 类子场景时选对应模板，否则取文件顺序首条。
    conclusion_id 只作内部标识，不进入对客文本。
    """
    if not isinstance(goal, str) or goal not in LIMITED_GOALS:
        return None
    template = _template_for_goal(goal, question, root)
    if template is None:
        return None
    answer = render(template)
    if not answer:
        return None
    return {'conclusion_id': template['id'].upper().replace('-', '_'),
            'status': STATUS, 'answer': answer, 'card_kind': CARD_KIND,
            'sub_scenario': template['sub_scenario']}
