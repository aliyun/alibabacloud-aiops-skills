#!/usr/bin/env python3
"""结构化输出校验与对客文本渲染（离线 / 零执行 / Python 3.9 标准库 / fail-closed）。

把“对客文本只能由结构化对象渲染”固化为可执行代码：模型不得自由补结论、补文案、
补执行状态。本模块把能力匹配、证据/假设、动作决策、告知码合并为
一个确定性输出，任何一环无法证明即拒绝或降级，绝不猜测。

边界：
- 由 pipeline_v2 受控接入并作为对客输出校验，也供离线渲染/校验消费方复用；不联网、
  不调用 aliyun 或任何云 API、不执行任何动作、不读取凭证、不写任何文件；
  `scan_output_text` 供离线渲染与 diagnose runbook 出口扫描复用，不承担云端执行；
- 只读 references/output-template.json、references/api-registry.json（经证据模型）、
  references/customer-notices.json、references/external-skills.json（经客户告知）
  与 references/doc-anchors.json（已核验 help/console URL 白名单）；
- 不写真实业务文案：模板只含固定结构与 7 个占位符，全部对客措辞是代码常量。

输入文档 cdn-gate-input/1（封闭，未登记字段一律拒绝）：
    {"schema": "cdn-gate-input/1",
     "verdict": "confirmed|probable|unverified|guide-only|declined|blocked",
     "capability": {"matched": bool, "cards": [{"id","version"}], "reason"?: str},
     "evidence": [证据记录...],
     "hypothesis": {"id","state","evidence_ids","missing_checks"} | null,
     "action": null,
     "notices": [{"code","params"}]}

输出 cdn-gate-output/1（封闭，恰 6 键）：
    {"schema","verdict","sections","text","evidence_ids","notice_codes"}

渲染口径（统一对客「诊断结果 + 诊断报告 + 下一步」格式，无旧标题/内部状态词）：
- 结论一致性：confirmed 需 hypothesis.state=confirmed + evidence_ids 非空且全部存在
  + 全部被引证据采集成功且分页完整；probable 需 hypothesis.state=probable 且至少 1 条
  被引证据可用；能力未匹配时 verdict 只能是 unverified/guide-only/declined。
  结构/引用不一致 = 拒绝；引用成立但证据不可用 = 降级 unverified 并写明缺失项。
- 动作：本套件已取消全部代客操作，输入 action 必须为 null；任何写动作决策一律拒绝，输出动作项恒为 0。
- 对客文本只输出诊断结果/诊断报告（已核查内容、诊断链路、原因解释、限制说明）/下一步；不输出内部
  missing codes、动作计数、验证状态等内部字段；证据不足只用客户语言表达。
- 告知：NoticeRenderer 校验 code/参数量/slug 白名单，message 原文作为补充句进入输出，不改写。
- 敏感与内部信息：AK/STS/PEM/邮箱/手机号/长数字/绝对路径/内部模块名一律拒绝；
  URL 只允许已登记官方下载 URL（已登记 slug）与 doc-anchors verified help/console
  链接，其余一律拒绝。credential_guidance 渲染器（标识 `credential_guidance` /
  等价写法 `credential-guidance`，由调用方显式传入或由渲染结果的 `renderer` 标记
  给出）只放行登记过的受控词汇（仅凭证录入指引），其余输出不得复用该例外。
- 执行前口径：输出不得出现“已执行/已提交/已完成/已生效”等断言动作已发生的措辞，
  即使它来自已登记告知模板（action_submitted_unverified / partial_completion 因此被拒）。
- 确定性：无时变字段、无随机、无 wall-clock；同输入字节级一致；证据 id 与告知码排序稳定。

用法：
    python3 -B scripts/output_gate.py --render FILE [--json]
    python3 -B scripts/output_gate.py --validate FILE [--json]
退出码：0 = 通过；1 = 输入非法或校验拒绝（固定原因码）；2 = 用法错误。
"""
import argparse
import json
import os
import re
import sys
import urllib.parse

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import _notices as _notices_module
import evidence_engine as _evidence_engine
import customer_report as _customer_report
from _output_tokens import ALLOWED_SETUP_COMMAND, INTERNAL_TOKENS, find_internal_hits

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_REL = 'references/output-template.json'
DOC_ANCHORS_REL = 'references/doc-anchors.json'
CREDENTIAL_GUIDANCE_RENDERER = 'credential_guidance'
# 等价渲染器标识（`credential-guidance` 与下划线写法等价）。
CREDENTIAL_GUIDANCE_RENDERER_ALIASES = frozenset({
    'credential_guidance', 'credential-guidance'})

INPUT_SCHEMA = 'cdn-gate-input/1'
OUTPUT_SCHEMA = 'cdn-gate-output/1'
TEMPLATE_SCHEMA = 'cdn-output-template/1'
DECISION_SCHEMA = 'cdn-action-decision/1'

# 模板 section key 唯一且顺序固定；占位符封闭（多一个、少一个、重复都拒绝）。
# 统一对客格式：诊断结果 + 诊断报告（已核查内容/诊断链路/原因解释/限制）+ 下一步 + 诊断详情。
SECTION_ORDER = ('result', 'checked', 'chain', 'reason', 'limits', 'next_step', 'details')
PLACEHOLDER_KEYS = ('headline', 'checked', 'chain', 'reason', 'limits', 'next_step', 'details')
# 诊断报告内的小标题 section（checked/chain 无内容时整行省略）；details 置于整卡之后。
REPORT_SECTION_KEYS = ('checked', 'chain', 'reason', 'limits')
TEMPLATE_KEYS = {'schema', 'sections'}
SECTION_FIELDS = {'key', 'title', 'line'}

VERDICTS = ('confirmed', 'probable', 'unverified', 'guide-only', 'declined', 'blocked')
# 能力未匹配时只允许这三种 verdict（fail-closed：不猜根因、不宣称阻塞了某个动作）。
UNMATCHED_VERDICTS = ('unverified', 'guide-only', 'declined')
HYP_STATES = ('confirmed', 'probable', 'refuted', 'unverified')
# 对客结论句/原因解释/限制/下一步：只由 verdict 决定，全部为代码常量，不接受输入文本。
# 措辞面向客户：不出现内部状态词、旧标题、只读/未执行等内部声明与执行断言。
HEADLINES = {
    'confirmed': '当前结论已得到本次核查信息的支持。',
    'probable': '当前判断为可能方向，仍需进一步核对确认。',
    'unverified': '目前信息不足，暂无法确认具体原因。',
    'guide-only': '该事项需要您在控制台自行操作，我们为您整理了操作指引。',
    'declined': '已按您的选择停止该操作，配置保持原样。',
    'blocked': '所需的前置条件尚未就绪，请先完成准备工作。',
}
REASONS = {
    'confirmed': '本次查询到的配置与解析信息相互一致，能够支持上述结论。',
    'probable': '现有信息指向该方向，但还缺少部分关键核对，暂不能完全确认。',
    'unverified': '当前可用的信息还不足以确认原因，需要补充核对后才能进一步判断。',
    'guide-only': '该操作涉及您的业务配置，需要您结合实际情况在控制台确认并执行。',
    'declined': '我们尊重您的选择，相关操作不再继续。',
    'blocked': '该操作依赖的前置步骤还没有就绪，需要先补齐后才能继续。',
}
LIMITS = {
    'confirmed': '本结果基于当前时刻的核查信息，无法覆盖后续变化或其他环节。',
    'probable': '该方向仍需补充关键信息后才能确认，请留意核对结果。',
    'unverified': '当前信息有限，需您补充材料或进一步核对后才能确认。',
    'guide-only': '实际生效时间与结果以控制台显示为准。',
    'declined': '如后续仍需处理，可随时重新发起。',
    'blocked': '前置条件就绪前，相关操作无法继续。',
}
NEXT_STEPS = {
    'confirmed': '请您结合上述结论复核业务表现；如仍有异常，请补充最新的发生时间和现象。',
    'probable': '请您按上述方向先行核对相关配置，并保留核对结果。',
    'unverified': '请您补充问题发生时间、完整请求地址、状态码与响应头后再次发起排查。',
    'guide-only': '请您参照指引在控制台完成操作，并复测确认结果。',
    'declined': '请您后续如需继续处理，随时告知我们即可。',
    'blocked': '请您先完成前置准备（如凭证录入或权限确认），再重新发起该请求。',
}
FOLLOWUPS = {
    'probable': '为便于进一步确认，请问您能否提供问题发生时间、完整请求地址与响应状态码？',
    'unverified': '为便于进一步判断，请问您能否提供上述补充信息？',
}

INPUT_KEYS = {'schema', 'verdict', 'capability', 'evidence', 'hypothesis',
              'action', 'notices'}
CAPABILITY_KEYS = {'matched', 'cards', 'reason'}
CAPABILITY_REQUIRED = {'matched', 'cards'}
CARD_KEYS = {'id', 'version'}
HYPOTHESIS_KEYS = {'id', 'state', 'evidence_ids', 'missing_checks'}
MISSING_CHECK_KEYS = {'condition', 'group', 'evidence', 'reason'}
MISSING_CHECK_GROUPS = ('support', 'refute', 'unknown')
NOTICE_KEYS = {'code', 'params'}

ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,63}$')
VERSION_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$')
CODE_RE = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
PLACEHOLDER_RE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')
URL_RE = re.compile(r'https?://[^\s]+')
SKILL_PORTAL_HOST = 'skills.aliyun.com'
OFFICIAL_URL_RE = re.compile(
    r'^https://' + re.escape(SKILL_PORTAL_HOST) + r'/api/public/skills/([a-z0-9-]+)/download$')

MAX_EVIDENCE = 100
MAX_NOTICES = 20
MAX_STEPS = 200
MAX_CARDS = 50
MAX_STRING_LEN = 2000

# 输出敏感形态（与 evidence_engine / action_engine / _notices 口径一致）。
# 命中即拒绝整份输出；issue 只给类别码，绝不回显命中的值。
OUTPUT_PATTERNS = (
    ('output/suspected-access-key', re.compile(r'LTAI[A-Za-z0-9]{4,}')),
    ('output/suspected-sts-token', re.compile(r'STS\.[A-Za-z0-9]{16,}')),
    ('output/pem-block', re.compile(r'-----BEGIN [A-Z0-9 ]*-----')),
    ('output/suspected-secret-assignment',
     re.compile(r'(?i)(?:access[_-]?key[_-]?secret|secret[_-]?access[_-]?key|private[_-]?key)\s*[:=]\s*[A-Za-z0-9/+=]{8,}')),
    ('output/suspected-email',
     re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')),
    ('output/suspected-mobile', re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('output/suspected-phone', re.compile(r'\+\d{8,15}(?!\d)')),
    ('output/suspected-ticket-number', re.compile(
        r'(?<!\d)\d{10,}(?!\d)|(?<![A-Za-z0-9])000[A-Z0-9]{7}(?![A-Za-z0-9])')),
    ('output/suspected-ip', re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b')),
    ('output/absolute-path',
     re.compile(r'(?:^|[\s"\'(（])(?:[A-Za-z]:)?[/~][^\s"\'）)]*')),
)
# 内部机制词：模块名 / 目录 / 内部结论头。对客文本一律不得出现。
# 词表与 API 名正则集中由 _output_tokens 提供；唯一允许的凭证录入命令仍由
# ALLOWED_SETUP_COMMAND 逐字放行，其余 scripts/ 与 .py 一律拒绝。
# 输出校验是执行前校验（executed 恒 false、writes 恒 0）：任何断言“动作已经发生”的措辞
# 都不得出现在对客文本里，即使它来自已登记的告知模板。命中即整份拒绝。
# 这是短语口径（确定性、与注册表无关），不是语义判定；后续版本应改为按告知码登记
# “执行前/执行后”分类（需修改告知注册表，属既有文件改动授权）。
EXECUTION_CLAIMS = ('已执行', '已提交', '已完成', '已生效', '已部署',
                    '已退订', '已停用', '已开启', '已恢复')

# credential_guidance 受控例外（F-10；登记见 references/customer-output-rules.md
# 「受控凭证录入指引例外」）：只允许该渲染器输出的动态 skill_root 单行
# `cd "<root>"`、固定单命令行 `python3 -B scripts/credential_setup.py
# --socket-dir ~/.cdn-cred --auto-broker`、`~/.cdn-cred`、`已完成` 确认语与
# `未读取账号数据` 固定句。例外只在调用方显式传入 credential_guidance 渲染器标识
# （下划线/连字符等价）时生效，不改变默认输出校验的严格口径。
_CREDENTIAL_CD_LINE_RE = re.compile(
    r'^cd "(?:[A-Za-z]:[\\/]|/)[^"\n]+"\s*$')
_CREDENTIAL_SETUP_CMD_LINE_RE = re.compile(
    r'^python3 -B scripts/credential_setup\.py'
    r' --socket-dir ~/\.cdn-cred --auto-broker\s*$')
# v3：对客小标题白名单。卡内「诊断链路：」（v3 逐行步骤）与卡后「诊断详情：」，
# 详情内小标题「核查明细：/关键观测：/依据：/局限与补充材料：」（v3 逐条换行）。
# v3 卡内小标题统一为「发现与依据：/动作与验证说明：/限制说明：」；旧小标题保留
# 兼容既有固定指引卡。白名单与 customer_report 的统一版式一致。
ALLOWED_HEADINGS = frozenset({
    '诊断结果：', '诊断报告：', '已核查内容：', '发现：', '原因解释：',
    '动作/验证说明：', '限制：', '下一步：', '诊断链路：', '诊断详情：',
    '核查明细：', '依据：', '发现与依据：', '动作与验证说明：', '限制说明：',
    '关键观测：', '局限与补充材料：',
})
# 旧对客标签：仅在前卡（诊断详情之前）禁用；详情内的「依据：/限制：」属白名单小标题。
LEGACY_HEADINGS = ('结论：', '判断：', '依据：', '动作：', '验证：', '说明：',
                   '缺失：', '告知：', '指引：', '诊断提示：', '转交指引：',
                   '操作：', '入口：', '操作步骤：', '风险与影响：', '需要补充：',
                   '处置:', '参考:')
# 模板比输出更严：不得含 URL / 路径 / 客户可识别形态（域名、邮箱、长数字等）。
TEMPLATE_FORBIDDEN_CHARS = '/\\@~'
TEMPLATE_DOMAIN_RE = re.compile(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.[a-z]{2,}', re.I)


def iss(code, field, message):
    return {'code': code, 'field': field, 'message': message}


# --------------------------------------------------------------- 离线库复用

# 证据/告知引擎同为离线骨架，不被运行时导入；本模块通过普通 import 复用其权威校验器。
# 隔离由 tests 中“运行时入口不得导入离线库”的守卫保证。


def load_template(path=None):
    with open(path or os.path.join(REPO_ROOT, *TEMPLATE_REL.split('/')),
              encoding='utf-8') as handle:
        return json.load(handle)


# --------------------------------------------------------------- 文本扫描

def _brace_safe(text):
    stripped = PLACEHOLDER_RE.sub('', text)
    return '{' not in stripped and '}' not in stripped


def _pattern_hits(text):
    return [code for code, pattern in OUTPUT_PATTERNS if pattern.search(text)]


def _internal_hits(text):
    return find_internal_hits(text)


def _official_help_or_console_url(url):
    """doc-anchors 可进入对客 URL 白名单的官方 help/console 链接。"""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if (parsed.scheme or '').lower() != 'https':
        return False
    host = (parsed.hostname or '').lower().rstrip('.')
    if host == 'help.aliyun.com':
        return True
    if host == 'www.alibabacloud.com' and parsed.path.startswith('/help/'):
        return True
    return host.endswith('.console.aliyun.com')


def load_verified_doc_urls(path=None):
    """读取 doc-anchors verified help/console URL；不可读/非法 -> 空集（fail-closed）。"""
    target = path or os.path.join(REPO_ROOT, *DOC_ANCHORS_REL.split('/'))
    try:
        with open(target, encoding='utf-8') as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return frozenset()
    if not isinstance(doc, dict) or doc.get('schema') != 'doc-anchors/1':
        return frozenset()
    urls = set()
    for anchor in doc.get('anchors') or []:
        if isinstance(anchor, dict) and anchor.get('status') == 'verified' \
                and isinstance(anchor.get('url'), str) \
                and _official_help_or_console_url(anchor['url']):
            urls.add(anchor['url'])
    for citation in doc.get('verified_citations') or []:
        if isinstance(citation, dict) and citation.get('verified') \
                and isinstance(citation.get('url'), str) \
                and _official_help_or_console_url(citation['url']):
            urls.add(citation['url'])
    return frozenset(urls)


def is_credential_guidance_renderer(renderer):
    """渲染器标识是否明确声明为 credential_guidance 受控例外来源。

    只接受字符串标识（`credential_guidance` 或等价写法 `credential-guidance`）；
    None、其他渲染器名、渲染器对象一律返回 False，保持默认严格扫描。
    """
    return (isinstance(renderer, str)
            and renderer.strip().lower() in CREDENTIAL_GUIDANCE_RENDERER_ALIASES)


class RendererSlugs(frozenset):
    """已登记官方下载 URL 的 slug 集合；携带产生它的渲染器标识。

    `renderer_slugs('credential-guidance')` 返回的集合带 `renderer` 属性，供
    `scan_output_text` 在该路径（未另传 renderer）识别同一受控例外；
    `renderer_slugs(None)` 与 NoticeRenderer 对象产出的集合不带标识，保持严格扫描。
    """

    def __new__(cls, slugs=(), renderer=None):
        obj = super().__new__(cls, slugs)
        obj.renderer = renderer
        return obj


def _strip_credential_guidance_sanctioned(text):
    """移除受控凭证录入指引的封闭词汇，供后续常规扫描继续检查其余内容。

    封闭集合：动态 skill_root 的 `cd "<root>"` 行、固定单命令行
    `python3 -B scripts/credential_setup.py --socket-dir ~/.cdn-cred --auto-broker`、
    `~/.cdn-cred`、`已完成`、`未读取账号数据`；其余路径/命令/断言照常被拒。
    """
    lines = [line for line in text.split('\n')
             if not _CREDENTIAL_CD_LINE_RE.match(line)
             and not _CREDENTIAL_SETUP_CMD_LINE_RE.match(line)]
    rest = '\n'.join(lines)
    rest = re.sub(r'(?<!\S)~/\.cdn-cred(?!\S)', '', rest)
    rest = rest.replace('已完成', '')
    rest = rest.replace('未读取账号数据', '')
    return rest


def _length_issues(text):
    """v3 字数校验：接 customer_report 集中常量（卡 500/链路 160 字 4 个非空步骤行/
    详情 600 字 12 个非空行/合计 1400/单行 160）。全文/单行/链路/详情/前卡上限恒查；
    无 details 的固定卡也受前卡 ≤500 约束。链路按步骤块计字计行（v3 逐行版式）；
    行数只计非空行，空行不计；单行宽度含行尾硬换行空格。
    只给类别码，不回显原文。"""
    cr = _customer_report
    issues = []
    lines = text.split('\n')
    if cr._chars(text) > cr.MAX_TOTAL_CHARS:
        issues.append(iss('output/total-too-long', 'text', '全文字数超过上限'))
    if any(len(line) > cr.MAX_LINE_CHARS for line in lines):
        issues.append(iss('output/line-too-long', 'text', '单行字符超过上限'))
    steps = cr.chain_steps(text)
    if steps:
        if cr._chars('\n'.join(steps)) > cr.MAX_CHAIN_CHARS:
            issues.append(iss('output/chain-too-long', 'text', '诊断链路字数超过上限'))
        if len(steps) > cr.MAX_CHAIN_LINES:
            issues.append(iss('output/chain-too-many-lines', 'text', '诊断链路行数超过上限'))
    card, sep, body = text.partition('\n\n诊断详情：')
    if cr._chars(card) > cr.MAX_CARD_CHARS:
        issues.append(iss('output/card-too-long', 'text', '前卡字数超过上限'))
    if sep:
        details = '诊断详情：' + body
        if len(cr._nonempty_lines(details)) > cr.MAX_DETAILS_LINES:
            issues.append(iss('output/details-too-many-lines', 'text', '诊断详情行数超过上限'))
        if cr._chars(details) > cr.MAX_DETAILS_CHARS:
            issues.append(iss('output/details-too-long', 'text', '诊断详情字数超过上限'))
    return issues


def _legacy_heading_issues(text):
    """旧标签校验：前卡内出现 LEGACY_HEADINGS 行首标签即拒（详情内小标题不受此限）。"""
    card = text.split('\n\n诊断详情：', 1)[0]
    if any(line.startswith(head) for line in card.split('\n')
           for head in LEGACY_HEADINGS):
        return [iss('output/legacy-heading', 'text', '输出含旧对客标签')]
    return []


def scan_output_text(text, registered_slugs, renderer=None):
    """输出文本扫描。返回 issue 列表（只给类别码，不回显命中值）。

    URL 口径：只允许已登记官方下载 URL（slug 必须已登记）与 doc-anchors 中
    status=verified 的 anchors 及已验证 verified_citations 的官方 help/console 链接；
    先把白名单 URL 从文本中剔除再做形态扫描（与 _notices._template_pii_safe 同型），
    其余任何 URL 一律拒绝。

    renderer 为 credential_guidance 渲染器标识（`credential_guidance` 或等价写法
    `credential-guidance`，通常取自渲染结果的 ``renderer`` 标记）时仅放行该渲染器的
    受控词汇；也可由 `renderer_slugs('credential-guidance')` 返回的 RendererSlugs
    承载同一标识。默认 None、`renderer_slugs(None)` 或其他渲染器标识一律保持严格扫描。
    """
    issues = []
    rest = text
    if renderer is None:
        renderer = getattr(registered_slugs, 'renderer', None)
    doc_urls = load_verified_doc_urls()
    for url in URL_RE.findall(text):
        match = OFFICIAL_URL_RE.match(url)
        if (match and match.group(1) in registered_slugs) or url in doc_urls:
            rest = rest.replace(url, '')
        else:
            issues.append(iss('output/unsafe-url', 'text', '输出含非白名单 URL'))
    if '://' in rest:
        issues.append(iss('output/unsafe-url', 'text', '输出含非白名单 URL'))
    # 凭证录入命令是客户必须执行的唯一内部命令；逐字放行后其余内部词照常扫描。
    # 受控例外须先于逐字放行执行：整行固定单命令只在 credential_guidance 渲染器
    # 下移除，其余渲染器仍把 `~/.cdn-cred` 等判为 absolute-path。
    if is_credential_guidance_renderer(renderer):
        rest = _strip_credential_guidance_sanctioned(rest)
    rest = rest.replace(ALLOWED_SETUP_COMMAND, '')
    for code in _pattern_hits(rest):
        issues.append(iss(code, 'text', '输出命中敏感形态（类别见 code，不回显原值）'))
    if _internal_hits(rest):
        issues.append(iss('output/internal-token', 'text', '输出含内部机制词'))
    if any(claim in rest for claim in EXECUTION_CLAIMS):
        issues.append(iss('output/execution-claim', 'text',
                          '执行前校验不得输出“动作已发生”的措辞'))
    issues.extend(_length_issues(text))
    issues.extend(_legacy_heading_issues(text))
    return issues


def scan_template_text(text, field):
    issues = []
    if any(char in text for char in TEMPLATE_FORBIDDEN_CHARS):
        issues.append(iss('template/unsafe-text', field, '模板不得含 URL/路径字符'))
    if '://' in text:
        issues.append(iss('template/unsafe-text', field, '模板不得含 URL'))
    if TEMPLATE_DOMAIN_RE.search(text):
        issues.append(iss('template/unsafe-text', field, '模板不得含域名等客户可识别形态'))
    for code in _pattern_hits(text):
        issues.append(iss('template/unsafe-text', field,
                          '模板命中敏感形态（类别 %s）' % code))
    if _internal_hits(text):
        issues.append(iss('template/internal-token', field, '模板含内部机制词'))
    return issues


# --------------------------------------------------------------- 模板校验

def validate_template(data):
    """封闭结构校验。返回 issue 列表（空 = 合法）。任何一项不合法 = 整份模板拒绝。"""
    if not isinstance(data, dict):
        return [iss('template/not-object', '(root)', '模板必须是 JSON 对象')]
    issues = []
    for key in sorted(set(data) - TEMPLATE_KEYS):
        issues.append(iss('template/unknown-field', key, '未登记字段（封闭契约）'))
    for key in sorted(TEMPLATE_KEYS - set(data)):
        issues.append(iss('template/missing-field', key, '缺少必填字段'))
    if issues:
        return issues
    if data['schema'] != TEMPLATE_SCHEMA:
        issues.append(iss('template/schema', 'schema', '必须是 %s' % TEMPLATE_SCHEMA))
    sections = data['sections']
    if not isinstance(sections, list):
        issues.append(iss('template/sections-not-list', 'sections', '必须是数组'))
        return issues
    keys = []
    used = []
    for pos, section in enumerate(sections):
        field = 'sections[%d]' % pos
        if not isinstance(section, dict):
            issues.append(iss('template/section-not-object', field, '必须是 JSON 对象'))
            continue
        for key in sorted(set(section) - SECTION_FIELDS):
            issues.append(iss('template/unknown-field', field + '.' + key,
                              '未登记字段（封闭契约）'))
        for key in sorted(SECTION_FIELDS - set(section)):
            issues.append(iss('template/missing-field', field + '.' + key,
                              '缺少必填字段'))
        if set(section) != SECTION_FIELDS:
            continue
        key = section['key']
        if not isinstance(key, str) or key not in SECTION_ORDER:
            issues.append(iss('template/unknown-key', field + '.key',
                              '必须是 %s 之一' % '/'.join(SECTION_ORDER)))
        else:
            keys.append(key)
        for name in ('title', 'line'):
            value = section[name]
            if not isinstance(value, str) or not value.strip():
                issues.append(iss('template/empty-text', field + '.' + name,
                                  '必须是非空字符串'))
                continue
            if len(value) > MAX_STRING_LEN or any(ord(c) < 32 for c in value):
                issues.append(iss('template/unsafe-text', field + '.' + name,
                                  '超长或含控制字符'))
            if not _brace_safe(value):
                issues.append(iss('template/unknown-placeholder', field + '.' + name,
                                  '花括号只允许封闭占位符'))
            placeholders = PLACEHOLDER_RE.findall(value)
            for placeholder in placeholders:
                if placeholder not in PLACEHOLDER_KEYS:
                    issues.append(iss('template/unknown-placeholder',
                                      field + '.' + name,
                                      '未登记占位符（封闭契约）'))
            used.extend(placeholders)
            issues.extend(scan_template_text(value, field + '.' + name))
    if len(set(keys)) != len(keys):
        issues.append(iss('template/duplicate-key', 'sections', 'section key 重复'))
    if tuple(keys) != SECTION_ORDER:
        issues.append(iss('template/section-order', 'sections',
                          'section 顺序必须恰为 %s' % '/'.join(SECTION_ORDER)))
    if sorted(used) != sorted(PLACEHOLDER_KEYS):
        issues.append(iss('template/placeholder-coverage', 'sections',
                          '7 个占位符必须各出现恰好一次'))
    return issues


# --------------------------------------------------------------- 输入校验

def _closed_keys(obj, allowed, required, field):
    issues = []
    for key in sorted(set(obj) - allowed):
        issues.append(iss('input/unknown-field', field + '.' + key,
                          '未登记字段（封闭契约）'))
    for key in sorted(required - set(obj)):
        issues.append(iss('input/missing-field', field + '.' + key, '缺少必填字段'))
    return issues


def _str_list_errors(value, field):
    if not isinstance(value, list):
        return [iss('input/bad-type', field, '必须是字符串数组')]
    issues = []
    for pos, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            issues.append(iss('input/bad-item', '%s[%d]' % (field, pos),
                              '元素必须是非空字符串'))
    return issues


def _validate_capability(cap):
    if not isinstance(cap, dict):
        return [iss('capability/not-object', 'capability', '必须是 JSON 对象')]
    issues = _closed_keys(cap, CAPABILITY_KEYS, CAPABILITY_REQUIRED, 'capability')
    if issues:
        return issues
    matched = cap['matched']
    if not isinstance(matched, bool):
        issues.append(iss('capability/bad-matched', 'capability.matched', '必须是布尔'))
    cards = cap['cards']
    if not isinstance(cards, list):
        issues.append(iss('capability/bad-cards', 'capability.cards', '必须是数组'))
        cards = []
    if len(cards) > MAX_CARDS:
        issues.append(iss('capability/too-many-cards', 'capability.cards', '超出上限'))
    for pos, card in enumerate(cards):
        field = 'capability.cards[%d]' % pos
        if not isinstance(card, dict):
            issues.append(iss('capability/card-not-object', field, '必须是 JSON 对象'))
            continue
        issues.extend(_closed_keys(card, CARD_KEYS, CARD_KEYS, field))
        if set(card) != CARD_KEYS:
            continue
        if not isinstance(card['id'], str) or not ID_RE.match(card['id']):
            issues.append(iss('capability/bad-card-id', field + '.id', 'id 形态非法'))
        if not isinstance(card['version'], str) or not VERSION_RE.match(card['version']):
            issues.append(iss('capability/bad-card-version', field + '.version',
                              'version 形态非法'))
    if isinstance(matched, bool):
        if matched and not cards:
            issues.append(iss('capability/cards-empty', 'capability.cards',
                              'matched=true 必须给出卡片（fail-closed）'))
        if not matched and cards:
            issues.append(iss('capability/cards-unexpected', 'capability.cards',
                              'matched=false 不得携带卡片'))
    if 'reason' in cap:
        reason = cap['reason']
        if not isinstance(reason, str) or not CODE_RE.match(reason):
            issues.append(iss('capability/bad-reason', 'capability.reason',
                              '必须是原因码（小写字母/数字/下划线），不接受自由文本'))
    return issues


def _validate_hypothesis(hyp, evidence_ids):
    if hyp is None:
        return []
    if not isinstance(hyp, dict):
        return [iss('hypothesis/not-object', 'hypothesis', '必须是 JSON 对象或 null')]
    issues = _closed_keys(hyp, HYPOTHESIS_KEYS, HYPOTHESIS_KEYS, 'hypothesis')
    if issues:
        return issues
    if not isinstance(hyp['id'], str) or not ID_RE.match(hyp['id']):
        issues.append(iss('hypothesis/bad-id', 'hypothesis.id', 'id 形态非法'))
    if hyp['state'] not in HYP_STATES:
        issues.append(iss('hypothesis/bad-state', 'hypothesis.state',
                          '必须是 %s 之一' % '/'.join(HYP_STATES)))
    refs = hyp['evidence_ids']
    issues.extend(_str_list_errors(refs, 'hypothesis.evidence_ids'))
    if isinstance(refs, list):
        for pos, ref in enumerate(refs):
            if isinstance(ref, str) and ref not in evidence_ids:
                issues.append(iss('hypothesis/unknown-evidence-ref',
                                  'hypothesis.evidence_ids[%d]' % pos,
                                  '引用了输入中不存在的证据'))
    checks = hyp['missing_checks']
    if not isinstance(checks, list):
        issues.append(iss('hypothesis/bad-missing-checks', 'hypothesis.missing_checks',
                          '必须是数组'))
        checks = []
    for pos, check in enumerate(checks):
        field = 'hypothesis.missing_checks[%d]' % pos
        if not isinstance(check, dict):
            issues.append(iss('hypothesis/check-not-object', field, '必须是 JSON 对象'))
            continue
        issues.extend(_closed_keys(check, MISSING_CHECK_KEYS, MISSING_CHECK_KEYS, field))
        if set(check) != MISSING_CHECK_KEYS:
            continue
        for key in ('condition', 'evidence'):
            value = check[key]
            if value is not None and (not isinstance(value, str) or not value.strip()):
                issues.append(iss('hypothesis/bad-check-field', field + '.' + key,
                                  '必须是非空字符串或 null'))
        if check['group'] not in MISSING_CHECK_GROUPS:
            issues.append(iss('hypothesis/bad-check-group', field + '.group',
                              '必须是 support/refute/unknown'))
        if not isinstance(check['reason'], str) or not check['reason'].strip():
            issues.append(iss('hypothesis/bad-check-reason', field + '.reason',
                              '必须是非空字符串'))
    return issues


def _validate_action(action):
    if action is None:
        return []
    return [iss('action/write-actions-disabled', 'action',
                '本套件已取消全部代客操作，action 必须为 null（不得携带任何动作/写决策）')]


def _validate_notices(notices):
    if not isinstance(notices, list):
        return [iss('notices/not-list', 'notices', '必须是数组')]
    issues = []
    if len(notices) > MAX_NOTICES:
        issues.append(iss('notices/too-many', 'notices', '超出上限'))
    for pos, notice in enumerate(notices):
        field = 'notices[%d]' % pos
        if not isinstance(notice, dict):
            issues.append(iss('notices/not-object', field, '必须是 JSON 对象'))
            continue
        issues.extend(_closed_keys(notice, NOTICE_KEYS, NOTICE_KEYS, field))
        if set(notice) != NOTICE_KEYS:
            continue
        if not isinstance(notice['code'], str) or not CODE_RE.match(notice['code']):
            issues.append(iss('notices/bad-code', field + '.code', 'code 形态非法'))
        params = notice['params']
        if not isinstance(params, dict):
            issues.append(iss('notices/bad-params', field + '.params', '必须是 JSON 对象'))
            continue
        for key in sorted(params):
            if key != 'slug':
                issues.append(iss('notices/unregistered-param', field + '.params.' + key,
                                  '输出校验只允许 slug 参数'))
            elif not isinstance(params[key], str):
                issues.append(iss('notices/bad-param-value', field + '.params.slug',
                                  '必须是字符串'))
    return issues


def validate_input(doc, registry=None):
    """封闭契约校验（结构 + 证据 + 引用）。返回 issue 列表（空 = 合法）。"""
    if not isinstance(doc, dict):
        return [iss('input/not-object', '(root)', '输入必须是 JSON 对象')]
    issues = []
    for key in sorted(set(doc) - INPUT_KEYS):
        issues.append(iss('input/unknown-field', key, '未登记字段（封闭契约）'))
    for key in sorted(INPUT_KEYS - set(doc)):
        issues.append(iss('input/missing-field', key, '缺少必填字段'))
    if issues:
        return issues
    if doc['schema'] != INPUT_SCHEMA:
        issues.append(iss('input/schema', 'schema', '必须是 %s' % INPUT_SCHEMA))
    if doc['verdict'] not in VERDICTS:
        issues.append(iss('input/bad-verdict', 'verdict',
                          '必须是 %s 之一' % '/'.join(VERDICTS)))
    issues.extend(_validate_capability(doc['capability']))
    evidence = doc['evidence']
    evidence_ids = set()
    if not isinstance(evidence, list):
        issues.append(iss('evidence/not-list', 'evidence', '必须是数组'))
        evidence = []
    if len(evidence) > MAX_EVIDENCE:
        issues.append(iss('evidence/too-many', 'evidence', '超出上限'))
    engine = _evidence_engine
    if registry is None:
        registry = engine.load_registry()
    if not registry.get('ok'):
        issues.append(iss('registry/unreadable', 'evidence',
                          'API 注册表不可读，证据无法核验（fail-closed）'))
    for pos, record in enumerate(evidence):
        field = 'evidence[%d]' % pos
        for item in engine.validate_evidence(record, registry):
            issues.append(iss(item['code'], field + '.' + item['field'], item['message']))
        if isinstance(record, dict) and isinstance(record.get('id'), str):
            if record['id'] in evidence_ids:
                issues.append(iss('evidence/duplicate-id', field + '.id', '证据 id 重复'))
            evidence_ids.add(record['id'])
    issues.extend(_validate_hypothesis(doc['hypothesis'], evidence_ids))
    issues.extend(_validate_action(doc['action']))
    issues.extend(_validate_notices(doc['notices']))
    return issues


# --------------------------------------------------------------- 结论一致性

def _source_type(record):
    return record.get('source_type') or ('api' if record.get('api_ref') else 'unknown')


def _intrinsically_usable(record):
    """时间无关的可用性下限：采集成功 + 分页完整。

    输出校验输入不含 now/target/account_binding，因此不做时效与归属判定（由上层流程负责）；
    这里只拒绝“采集未成功/部分读取”的证据支撑确定结论。
    """
    return record['status'] == 'ok' and record['pagination']['complete'] is True


def resolve_verdict(doc):
    """返回 (verdict, issues, missing_codes)。

    结构/状态/引用不一致 -> issues（整份拒绝）；
    引用成立但证据不可用 -> 降级 unverified + missing_codes（fail-closed，不猜测）。
    """
    verdict = doc['verdict']
    capability = doc['capability']
    hypothesis = doc['hypothesis']
    by_id = {record['id']: record for record in doc['evidence']}
    issues = []
    missing = []
    if not capability['matched']:
        missing.append('capability_unmatched')
        if verdict not in UNMATCHED_VERDICTS:
            issues.append(iss('verdict/capability-unmatched', 'verdict',
                              '能力未匹配时 verdict 只能是 %s'
                              % '/'.join(UNMATCHED_VERDICTS)))
    if verdict in ('confirmed', 'probable'):
        if hypothesis is None:
            issues.append(iss('verdict/hypothesis-missing', 'hypothesis',
                              '%s 必须给出假设评估' % verdict))
        elif hypothesis['state'] != verdict:
            issues.append(iss('verdict/hypothesis-state-mismatch', 'hypothesis.state',
                              'verdict=%s 要求 hypothesis.state=%s' % (verdict, verdict)))
        elif not hypothesis['evidence_ids']:
            issues.append(iss('verdict/evidence-ids-empty', 'hypothesis.evidence_ids',
                              '%s 必须引用至少 1 条输入证据' % verdict))
        else:
            refs = sorted(set(hypothesis['evidence_ids']))
            unknown = [ref for ref in refs if ref not in by_id]
            if unknown:
                issues.append(iss('verdict/unknown-evidence-ref',
                                  'hypothesis.evidence_ids',
                                  '引用了输入中不存在的证据'))
            else:
                usable_refs = [ref for ref in refs if _intrinsically_usable(by_id[ref])]
                if verdict == 'confirmed' and len(usable_refs) != len(refs):
                    verdict = 'unverified'
                    missing.append('evidence_unusable')
                elif verdict == 'probable' and not usable_refs:
                    verdict = 'unverified'
                    missing.append('no_usable_support')
                authoritative = [ref for ref in refs
                                 if _source_type(by_id[ref]) in ('api', 'dns_provider')
                                 and by_id[ref].get('provenance') == 'observed']
                non_api = [ref for ref in refs
                           if _source_type(by_id[ref]) not in
                           ('api', 'dns_provider', 'dns_public')
                           or by_id[ref].get('provenance') != 'observed']
                if verdict == 'confirmed' and not authoritative:
                    # 非 API 证据（含单独公共 DNS）不能支撑 confirmed。
                    verdict = 'probable'
                    hypothesis['state'] = 'probable'
                    missing.append('no_authoritative_evidence')
                elif verdict == 'confirmed' and non_api:
                    # 截图/控制台等非 API 证据不能支撑 confirmed；降级 probable。
                    verdict = 'probable'
                    hypothesis['state'] = 'probable'
                    missing.append('non_api_evidence')
                elif verdict == 'probable' and non_api:
                    missing.append('non_api_evidence')
    if not doc['evidence']:
        missing.append('no_evidence')
    if hypothesis is None:
        missing.append('no_hypothesis')
    else:
        if hypothesis['state'] == 'refuted':
            missing.append('hypothesis_refuted')
        elif hypothesis['state'] == 'unverified':
            missing.append('hypothesis_unverified')
        if hypothesis['missing_checks']:
            missing.append('missing_checks')
    if doc['action'] is None:
        missing.append('no_action')
    return verdict, issues, missing


# --------------------------------------------------------------- 告知渲染

def render_notices(notices, renderer):
    """返回 (messages, codes, issues)。message 原文保留、不改写；同 (code, params) 去重一次。"""
    issues = []
    rendered = {}
    notice_error = _notices_module.NoticeError
    for pos, notice in enumerate(notices):
        code = notice['code']
        params = notice['params']
        blob = json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        try:
            out = renderer.render(code, **params)
        except notice_error as exc:  # 固定原因码；不回显参数值
            reason = getattr(exc, 'reason', 'notice_render_failed')
            issues.append(iss('notice/' + reason, 'notices[%d]' % pos,
                              '告知渲染被拒绝（原因码见 code）'))
            continue
        rendered[(code, blob)] = out['message']
    ordered = sorted(rendered)
    messages = [rendered[key] for key in ordered]
    codes = sorted({key[0] for key in ordered})
    return messages, codes, issues


# --------------------------------------------------------------- 渲染

def _evidence_labels(doc):
    """对客只展示证据类别标签，不展示内部 evidence id 或 API 名。"""
    labels = []
    for record in doc.get('evidence', []):
        api_ref = record.get('api_ref') if isinstance(record, dict) else None
        source_type = record.get('source_type') if isinstance(record, dict) else None
        label = {
            'cdn:DescribeCdnDomainDetail': 'CDN 加速域名状态与分配 CNAME',
            'alidns:DescribeDomains': '云解析域名列表',
            'alidns:DescribeDomainRecords': '云解析解析记录',
            'dns_public': '公共 DNS 解析',
        }.get(source_type or api_ref, '只读配置证据')
        if label not in labels:
            labels.append(label)
    return labels


def build_output(doc, verdict, missing, template, messages, notice_codes):
    """只由结构化对象与代码常量渲染；占位符值全部来自代码，不接受输入文本。"""
    evidence_ids = sorted({record['id'] for record in doc['evidence']})
    labels = _evidence_labels(doc)
    # 链路与详情从证据确定性派生（api -> 客户短语）；无读取 -> 固定 guide-only 链路。
    evidence = doc.get('evidence') or []
    chain_val = _customer_report.derive_chain(evidence) if evidence \
        else _customer_report.GUIDE_ONLY_CHAIN
    chain_numbered = isinstance(chain_val, (list, tuple))
    if chain_numbered:
        chain_val = '\n'.join(chain_val)
    details_blocks = _customer_report.derive_details(evidence) if evidence else None
    details_val = _customer_report._details_body(
        [(k, details_blocks[k]) for k in ('checks', 'observations', 'basis', 'limits')
         if details_blocks.get(k)]) if details_blocks else ''
    values = {
        'headline': HEADLINES[verdict],
        'checked': '、'.join(labels),
        'chain': chain_val or '',
        'reason': REASONS[verdict],
        'limits': LIMITS[verdict],
        'next_step': NEXT_STEPS[verdict],
        'details': details_val,
    }
    sections = []
    for spec in template['sections']:
        line = PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], spec['line'])
        sections.append({'key': spec['key'], 'title': spec['title'],
                         'line': line, 'items': []})
    # 统一对客版式：诊断结果 + 诊断报告（小标题）+ 下一步 + 告知补充句 + 可选追问 + 诊断详情。
    lines = []
    for section in sections:
        key = section['key']
        if key == 'result':
            lines.append('%s：%s' % (section['title'], section['line']))
            lines.append('')
            lines.append('诊断报告：')
        elif key in REPORT_SECTION_KEYS:
            if key in ('checked', 'chain') and not section['line']:
                continue
            lines.append('')
            if key == 'chain' and (chain_numbered or '\n' in section['line']):
                # v3 逐行链路：小标题独占一行，每步顶格一行（与 customer_report 一致）。
                lines.append('%s：' % section['title'])
                lines.extend(section['line'].split('\n'))
            else:
                lines.append('%s：%s' % (section['title'], section['line']))
        elif key == 'next_step':
            lines.append('')
            lines.append('%s：%s' % (section['title'], section['line']))
        # details 不在卡内渲染，置于整卡（含告知/追问）之后。
    lines.extend(messages)
    followup = FOLLOWUPS.get(verdict)
    if followup:
        lines.append(followup)
    if values['details']:
        lines.append('')
        lines.append('诊断详情：')
        lines.append('')
        lines.extend(values['details'].split('\n'))
    return {'schema': OUTPUT_SCHEMA, 'verdict': verdict, 'sections': sections,
            'text': '\n'.join(lines), 'evidence_ids': evidence_ids,
            'notice_codes': notice_codes}


def renderer_slugs(renderer, notices_module=None):
    """URL 白名单用的已登记 slug 集合：优先取渲染器构造时冻结的集合。

    渲染器未暴露该集合时回退到专项目录读取（fail-closed：读取异常即空集，
    任何官方下载 URL 都会被拒）。传入字符串渲染器标识（如 `credential-guidance`）
    时同一集合以 RendererSlugs 返回并携带该标识，供 scan_output_text 识别
    credential_guidance 受控例外；None 或 NoticeRenderer 对象不携带标识，保持严格扫描。
    """
    slugs = getattr(renderer, '_slugs', None)
    module = notices_module or _notices_module
    if slugs is None:
        slugs = module.load_registered_slugs()
    return RendererSlugs(slugs, renderer if isinstance(renderer, str) else None)


def render(doc, template=None, registry=None, renderer=None):
    """总入口。返回 {'ok','issues','output','downgraded','missing'}。

    任何一环不合法即 ok=False、output=None（fail-closed，绝不输出半份结论）。
    """
    engine = _evidence_engine
    notices_module = _notices_module
    if registry is None:
        registry = engine.load_registry()
    if template is None:
        template = load_template()
    template_issues = validate_template(template)
    if template_issues:
        return {'ok': False, 'issues': template_issues, 'output': None,
                'downgraded': False, 'missing': []}
    issues = validate_input(doc, registry)
    if issues:
        return {'ok': False, 'issues': issues, 'output': None,
                'downgraded': False, 'missing': []}
    verdict, verdict_issues, missing = resolve_verdict(doc)
    if verdict_issues:
        return {'ok': False, 'issues': verdict_issues, 'output': None,
                'downgraded': False, 'missing': missing}
    if renderer is None:
        renderer = notices_module.NoticeRenderer(notices_module.load_notices(),
                                                 notices_module.load_registered_slugs())
    messages, notice_codes, notice_issues = render_notices(doc['notices'], renderer)
    if notice_issues:
        return {'ok': False, 'issues': notice_issues, 'output': None,
                'downgraded': False, 'missing': missing}
    output = build_output(doc, verdict, missing, template, messages, notice_codes)
    text_issues = scan_output_text(output['text'], renderer_slugs(renderer, notices_module))
    if text_issues:
        return {'ok': False, 'issues': text_issues, 'output': None,
                'downgraded': False, 'missing': missing}
    return {'ok': True, 'issues': [], 'output': output,
            'downgraded': verdict != doc['verdict'], 'missing': missing}


# -------------------------------------------------------------------- CLI

def _read_input(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle), None
    except OSError as exc:
        return None, iss('input/unreadable', 'input', '输入文件读取失败: %s' % exc)
    except ValueError:
        return None, iss('input/not-json', 'input', '输入不是合法 JSON')


def _print_json(payload):
    print(json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2))


def _emit_fail(issues, as_json):
    if as_json:
        _print_json({'schema': OUTPUT_SCHEMA, 'ok': False, 'issues': issues})
    else:
        print('output gate: FAIL')
        for item in issues:
            print('  - %s: %s: %s' % (item['code'], item['field'], item['message']))
    return 1


def cmd_render(path, as_json):
    doc, err = _read_input(path)
    if err is not None:
        return _emit_fail([err], as_json)
    result = render(doc)
    if not result['ok']:
        return _emit_fail(result['issues'], as_json)
    if as_json:
        _print_json(result['output'])
    else:
        print(result['output']['text'])
    return 0


def cmd_validate(path, as_json):
    doc, err = _read_input(path)
    if err is not None:
        return _emit_fail([err], as_json)
    result = render(doc)
    if not result['ok']:
        return _emit_fail(result['issues'], as_json)
    if as_json:
        _print_json({'schema': OUTPUT_SCHEMA, 'ok': True,
                     'verdict': result['output']['verdict'],
                     'downgraded': result['downgraded'],
                     'evidence_ids': result['output']['evidence_ids'],
                     'notice_codes': result['output']['notice_codes'], 'issues': []})
    else:
        print('output gate: PASS (verdict %s%s)'
              % (result['output']['verdict'],
                 ', downgraded' if result['downgraded'] else ''))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='结构化输出校验（离线 / 零执行 / fail-closed）')
    parser.add_argument('--render', metavar='FILE', help='渲染对客文本（默认纯文本）')
    parser.add_argument('--validate', metavar='FILE', help='只校验，退出码表示结果')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)
    commands = [args.render is not None, args.validate is not None]
    if sum(commands) != 1:
        parser.print_help(sys.stderr)
        return 2
    if args.render is not None:
        return cmd_render(args.render, args.json)
    return cmd_validate(args.validate, args.json)


if __name__ == '__main__':
    sys.exit(main())
