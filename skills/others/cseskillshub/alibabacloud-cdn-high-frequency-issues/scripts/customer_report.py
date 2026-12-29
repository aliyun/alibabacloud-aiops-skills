#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一对客「诊断结果 + 诊断报告 + 下一步」渲染辅助（纯格式化，零执行）。

所有对客卡片文本由本模块拼装为固定版式（顶级行全部顶格、左对齐、无项目符号）：

    诊断结果：<一句话对客结论>

    诊断报告：

    已核查内容：<实际核查内容；无则省略>

    诊断链路：<只读核查顺序；逐条编号，无则省略>

    发现与依据：<关键发现 + 证据→结论推理；无则省略>

    原因解释：<对客解释；无则省略>

    动作与验证说明：<对客可执行步骤/入口/风险/验证；逐条独立行；无则省略>

    限制说明：<仅客户需知道的边界；无则省略>

    下一步：请您……<客户动作>
    <可选结尾礼貌追问，不加标题>

    诊断详情：（整卡之后，空行分隔；空则省略）

    核查明细：<逐项独立行；失败项写「未能核查 + 原因类别」>

    关键观测：<白名单脱敏观测，逐条独立行；无则省略>

    依据：<证据→结论推理句>

    局限与补充材料：<具体局限 + 建议补充材料，逐句独立行>

输出格式 v3：
- 上限：卡 ≤500 字；链路 ≤160 字且 ≤4 个非空步骤行；详情 ≤600 字且 ≤12 个非空行
  （含「诊断详情：」标题，空行不计）；合计 ≤1400；单行 ≤160（含行尾空格）。
- 小标题前各留一个空行独立成段；链路步骤 / 核查明细 / 关键观测 / 动作步骤逐条独立行。
- 核查明细、关键观测、动作与验证说明的非末条行尾加两个半角空格（Markdown 硬换行）；
  诊断链路保持「1. 2. …」编号列表，不加行尾硬换行空格。
- 压缩顺序：先删详情局限重复 → 压次要观测（保留前 PRIMARY_OBSERVATIONS 条）
  → 缩原因解释（整行删除）→ 保留结论 / 链路 / 发现与依据 / 下一步；仍超 → None。
- 关键观测白名单（脱敏，不含域名/CNAME/账号/凭证/原始错误码）：证书到期/剩余天数/
  是否部署；核查窗口 5xx/403/404 计数占比；配额剩余/上限；解析类型与分配值一致/不一致
  （不写具体值）、公共 DNS 可否解析；域名在线/停用/未添加；资源包余量百分比/欠费。

边界：只做字符串格式化与最小规范化（下一步保证以「请您」开头）；
不读文件、不联网、不调用云 API、不读凭证、不改任何诊断判定或信封字段。
Python 3.9 标准库，无外部依赖。
"""
import re

SUBHEADINGS = (
    ('checked', '已核查内容'),
    ('finding', '发现与依据'),
    ('reason', '原因解释'),
    ('action_verify', '动作与验证说明'),
    ('limits', '限制说明'),
)


def _text(value):
    """str -> strip；list/tuple -> 非空字符串用「、」连接；其余/空 -> ''。"""
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        parts = [item.strip() for item in value
                 if isinstance(item, str) and item.strip()]
        return '、'.join(parts)
    return ''


def _sentences(value):
    """完整句列表 -> 直接拼接（各句自带句号）；str -> strip；用于发现/限制。"""
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return ''.join(item.strip() for item in value
                       if isinstance(item, str) and item.strip())
    return ''


def next_step_text(value):
    """规范化下一步：保证以「请您」开头；空 -> ''。"""
    text = _text(value)
    if not text:
        return ''
    if text.startswith('请您'):
        return text
    if text.startswith('请'):
        return '请您' + text[1:]
    return '请您' + text


def join_steps(steps):
    """多条客户动作合并为一句下一步：去掉句首「请/请您」，用「；」连接，句末「。」。"""
    parts = []
    for step in steps or []:
        text = _text(step)
        if not text:
            continue
        if text.startswith('请您'):
            text = text[2:]
        elif text.startswith('请'):
            text = text[1:]
        parts.append(text.rstrip('。；;'))
    if not parts:
        return ''
    return '请您' + '；'.join(parts) + '。'


# 旧内部措辞 -> 对客措辞（仅固定短语替换，不改判定、事实与链接）。
# 顺序即优先级：先删内部元话语整句，再替换长短语，最后统一「你→您」。
_DROP_SENTENCES = (
    '这里未读取你的日志。',
    '这里未读取您的日志。',
)
_POLISH = (
    ('当前凭证账号', '当前账号'),
    ('只读核查被拒绝', '核查请求被拒绝'),
    ('只读核查未运行', '核查未能进行'),
    ('只读核查', '核查'),
    ('只读查询', '查询'),
    ('只读消歧', '进一步核对'),
    ('已实测', '已查询'),
    ('实测', '实际测试'),
    ('回读', '重新查询确认'),
    ('切割源站vs CDN', '区分问题出在源站还是 CDN'),
    ('切割责任面', '区分问题出在源站还是 CDN'),
    ('切责任面', '区分问题环节'),
    ('责任面', '问题环节'),
    ('绑源站IP直测', '绕过 CDN 直接访问源站测试'),
    ('绑源站直测', '绕过 CDN 直接访问源站测试'),
    ('源站直测', '直接访问源站测试'),
    ('提CDN支持入口附节点IP/EagleID/时间', '通过控制台支持入口提交节点 IP、响应头 EagleID 与发生时间，以便进一步核实'),
    ('提CDN支持入口附节点IP/EagleID', '通过控制台支持入口提交节点 IP 与响应头 EagleID，以便进一步核实'),
    ('索EagleID+用户IP,转后端核实', '记录响应头 EagleID 与客户端 IP，通过控制台支持入口提交以便进一步核实'),
    ('转人工/客户经理:索取联系方式+记录反馈+明确回复时限', '通过人工客服或客户经理渠道反馈，附上已核实的情况与所需材料，并约定回复时限'),
    ('转人工/客户经理:索取联系方式+记录反馈+回复时限', '通过人工客服或客户经理渠道反馈，附上已核实的情况与所需材料，并约定回复时限'),
    ('附已核实事实+所需材料;不硬答技术根因', '反馈时附上已核实的情况与所需材料'),
    ('加急诉求走人工/客户经理渠道并附已核实事实', '加急诉求请通过人工客服或客户经理渠道反馈，并附上已核实的情况'),
    (';不硬答技术根因', ''),
    ('不硬答技术根因', ''),
    ('仅给指引不代做', '需要您自行操作'),
    ('仅指引不代执行', '需要您自行操作'),
    ('退订不可逆仅指引', '退订不可逆，需要您自行操作'),
    ('不代执行', '需要您自行操作'),
    ('API频次固定不承诺单用户调整', '接口调用频次为平台固定值，无法按单个账号调整'),
    ('不承诺单用户调整', '无法按单个账号调整'),
    ('平台固定不可单用户调', '为平台固定值，无法按单个账号调整'),
    ('不支持单用户解除', '无法按单个账号解除'),
    (',不承诺单用户调整', '，无法按单个账号调整'),
    ('凭证终端自配,本技能不索取AK', '凭证请您在本地终端自行配置；请勿在对话中发送密钥'),
    ('本技能不索取AK', '请勿在对话中发送密钥'),
    ('不承诺补发历史数据', '无法补发历史数据'),
    ('已开启则按指定的HTTP/HTTPS/跟随执行', '开启后则按指定的HTTP/HTTPS/跟随执行'),
    ('确认报表已开启且账号有权限', '确认报表功能处于开启状态且账号有权限'),
    ('域名已完成ICP备案', '域名已办理ICP备案'),
    ('套件不会明文读取、保存或外传你的 AK', '我们不会明文读取、保存或外传您的密钥'),
    ('域名状态online', '域名状态为运行中'),
    ('状态online', '状态为运行中'),
    ('本轮不确认实际状态', '目前无法确认实际状态'),
    ('本轮', '本次'),
    ('本套件', '我们'),
    ('你', '您'),
)


def polish(text):
    """对客化固定短语：删除内部元话语整句、替换内部术语、统一敬语。

    只做确定性字符串替换；不改变事实、结论、链接与数字。空/非 str -> ''。
    """
    if not isinstance(text, str):
        return ''
    out = text.strip()
    for sentence in _DROP_SENTENCES:
        out = out.replace(sentence, '')
    for old, new in _POLISH:
        out = out.replace(old, new)
    return out.strip()


# --------------------------------------------- 输出增强：诊断链路 / 诊断详情与字数上限
# 上限常量集中定义：前卡 / 链路 / 详情 / 合计 / 单行。output_gate 复用同一组常量。
# v3 上限常量；tests 断言一律引用本组常量，不硬编码。
MAX_CARD_CHARS = 500        # 前卡（含链路、不含详情）字数上限
MAX_CHAIN_CHARS = 160       # 诊断链路字数上限（全部步骤行合计，不含小标题）
MAX_CHAIN_LINES = 4         # 诊断链路非空步骤行数上限（不含「诊断链路：」小标题行）
MAX_DETAILS_CHARS = 600     # 诊断详情（含「诊断详情：」标题）字数上限
MAX_DETAILS_LINES = 12      # 诊断详情非空行数上限（含标题，空行不计）
MAX_TOTAL_CHARS = 1400      # 全文（前卡 + 详情）字数上限
MAX_LINE_CHARS = 160        # 单行字符上限
PRIMARY_OBSERVATIONS = 2    # 压缩「次要观测」时保留的关键观测条数（前 N 条为主要）
# guide-only / 无读取路径的固定链路（客户语言，无内部标识）。
GUIDE_ONLY_CHAIN = '未读取账号数据，仅整理控制台操作指引'
# 校验拒绝时回退的固定安全模板（无根因 / 无执行断言 / 无内部词，统一对客格式）。
SAFE_FALLBACK = ('诊断结果：目前无法给出可确认的结论。\n'
                 '\n'
                 '诊断报告：\n'
                 '\n'
                 '原因解释：现有信息不足以确认原因，需要进一步核对后才能给您准确答复。\n'
                 '\n'
                 '下一步：请您补充一项关键信息（如完整加速域名、异常现象或报错截图）后重新发起，我们再为您核查。')

# evidence reads 的 api / source_type -> 客户短语（链路与详情共用；只读核查项）。
# 同时登记完整 api_ref 与短名，便于 v1（短名）与 v2/scenario（api_ref）两种入口复用。
CHAIN_PHRASES = {
    'cdn:DescribeCdnDomainDetail': '域名状态',
    'describe-cdn-domain-detail': '域名状态',
    'cdn:DescribeCdnDomainConfigs': '功能配置',
    'describe-cdn-domain-configs': '功能配置',
    'cdn:DescribeDomainHttpCodeData': '状态码统计',
    'describe-domain-http-code-data': '状态码统计',
    'cdn:DescribeDomainBpsData': '带宽数据',
    'describe-domain-bps-data': '带宽数据',
    'cdn:DescribeCdnUserQuota': '刷新预热配额',
    'describe-cdn-user-quota': '刷新预热配额',
    'cdn:DescribeUserDomains': '域名列表',
    'describe-user-domains': '域名列表',
    'dcdn:DescribeDcdnUserDomains': '全站加速域名列表',
    'describe-dcdn-user-domains': '全站加速域名列表',
    'cdn:DescribeDomainCertificateInfo': '证书信息',
    'describe-domain-certificate-info': '证书信息',
    'bssopenapi:QueryAccountBalance': '账户余额',
    'query-account-balance': '账户余额',
    'bssopenapi:QueryResourcePackageInstances': '资源包',
    'query-resource-package-instances': '资源包',
    'bssopenapi:QueryBill': '账单',
    'query-bill': '账单',
    'alidns:DescribeDomains': '云解析域名',
    'describe-domains': '云解析域名',
    'alidns:DescribeDomainRecords': '解析记录',
    'describe-domain-records': '解析记录',
    'dns_public': '公共 DNS 复核',
}

# 哨兵：区分未传参；所有路径统一走 v3 字数校验与确定性压缩（不再有 no-details 豁免）。
_DEFAULT = object()


def _chars(text):
    """块字数：除换行符外的字符数（空格/标点计入字数）。"""
    return len((text or '').replace('\n', ''))


_DETAIL_HEADS = ('核查明细：', '关键观测：', '依据：', '局限与补充材料：')


def _nonempty_lines(text):
    """非空行列表：空行/空白行不计；行尾硬换行空格不影响非空判断。"""
    return [line for line in (text or '').split('\n') if line.strip()]


def _hard_break_lines(items):
    """列表条目：非末条行尾加两个半角空格（Markdown 硬换行）。"""
    items = list(items)
    return [item + ('  ' if pos < len(items) - 1 else '')
            for pos, item in enumerate(items)]


def _without_hard_break(line):
    """去掉行尾 Markdown 硬换行空格（用于裁剪列表后重排末条）。"""
    return line[:-2] if line.endswith('  ') else line


def _blank_line_before_detail_heads(text):
    """详情小标题前补一个空行（幂等），使其在 Markdown 宿主中独立成段。"""
    out = []
    for line in (text or '').split('\n'):
        if line.startswith(_DETAIL_HEADS) and out and out[-1] != '':
            out.append('')
        out.append(line)
    return '\n'.join(out)


def _hard_break_detail_blocks(text):
    """核查明细/关键观测块：非末条行尾统一为两个半角空格（幂等）。"""
    lines = (text or '').split('\n')
    out = []
    pos = 0
    while pos < len(lines):
        line = lines[pos]
        out.append(line)
        pos += 1
        if line not in ('核查明细：', '关键观测：'):
            continue
        end = pos
        while end < len(lines) and lines[end].strip() \
                and not lines[end].startswith(_DETAIL_HEADS):
            end += 1
        entries = [_without_hard_break(item) for item in lines[pos:end]]
        out.extend(_hard_break_lines(entries))
        pos = end
    return '\n'.join(out)


def _details_body(blocks):
    """[(kind, 块文本)] -> 详情正文；小标题前保留空行（不含「诊断详情：」标题）。"""
    parts = []
    for _, text in blocks:
        stripped = (text or '').strip('\n')
        if stripped:
            parts.append(_hard_break_detail_blocks(stripped))
    return _blank_line_before_detail_heads('\n\n'.join(parts))


def _reason_category(error_code):
    """读取失败错误码 -> 客户原因类别（只输出类别，不回显内部错误码）。"""
    ec = str(error_code or '')
    if re.search(r'NoPermission|Forbidden|Denied|ImplicitDeny', ec, re.I):
        return '权限不足'
    if re.search(r'NotFound|NotExist|not belong', ec, re.I):
        return '对象不存在'
    if re.search(r'timeout|timed out|ServerUnreachable|HttpError', ec, re.I):
        return '网络超时'
    if re.search(r'InvalidAccessKeyId|SignatureDoesNotMatch|NoCredential'
                 r'|SecurityToken|MissingAccessKeyId', ec, re.I):
        return '凭证问题'
    if re.search(r'Throttling|QuotaExceed', ec, re.I):
        return '请求受限'
    return '读取失败'


def _record_phrase(rec):
    if not isinstance(rec, dict):
        return None
    key = rec.get('source_type') or rec.get('api_ref')
    return CHAIN_PHRASES.get(key)


def _record_means(rec):
    """核查手段类别（客户语言）：公共 DNS / 只读 API。"""
    if isinstance(rec, dict) and rec.get('source_type') == 'dns_public':
        return '公共 DNS'
    return '只读 API'


def derive_chain(records):
    """核查顺序 + 手段 -> 诊断链路步骤列表（v3 逐条独立行）；无记录 -> None。

    每步一行「序号. 核查对象（手段类别）」；确定性收缩（逐个去掉中间短语）
    保证步骤 ≤MAX_CHAIN_LINES 行、合计 ≤MAX_CHAIN_CHARS 字。
    """
    entries = []
    seen = set()
    for rec in records or []:
        phrase = _record_phrase(rec)
        if not phrase or phrase in seen:
            continue
        seen.add(phrase)
        means = _record_means(rec)
        step = phrase if means in phrase else phrase + '（' + means + '）'
        entries.append(step)
    if not entries:
        return None

    def numbered(items):
        return ['%d. %s' % (pos, text) for pos, text in enumerate(items, 1)]

    steps = numbered(entries)
    while (len(steps) > MAX_CHAIN_LINES
           or _chars('\n'.join(steps)) > MAX_CHAIN_CHARS) and len(entries) > 1:
        entries.pop(len(entries) // 2)
        steps = numbered(entries)
    return steps


# 卡内小标题行首集合：链路块扫描的停止边界（含下一步与详情标题）。
_CARD_HEADS = tuple(title + '：' for _, title in SUBHEADINGS) + (
    '诊断链路：', '下一步：', '诊断报告：', '诊断详情：')


def chain_steps(card_text):
    """从已渲染卡文本中提取诊断链路步骤行（供字数校验复用）。

    逐行版式：「诊断链路：」小标题独占一行，其后连续非小标题行为步骤；
    单行版式（固定 guide-only 句 / legacy 调用方）：「诊断链路：<内容>」一行。
    无链路 -> []。
    """
    lines = (card_text or '').split('\n')
    for pos, line in enumerate(lines):
        if line == '诊断链路：':
            steps = []
            for nxt in lines[pos + 1:]:
                if not nxt.strip() or nxt.startswith(_CARD_HEADS):
                    break
                steps.append(nxt)
            return steps
        if line.startswith('诊断链路：'):
            return [line[len('诊断链路：'):]]
    return []


# --------------------------------------------------------------- 关键观测（v3 白名单派生）
# 只从证据记录 fields / 运行时 facts 中按白名单字段派生脱敏观测；值缺失/形态不符
# 一律不产出（fail-closed，不猜测）；绝不回显域名、CNAME 记录值、账号、凭证、
# 原始错误码或 API 名。剩余天数只认显式字段，不做 wall-clock 推算（保持确定性）。

_DATE_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})(?:[T ].*)?$')


def _obs_num(value):
    """数值规范化：int/float/纯数字字符串 -> 数值；bool/其余 -> None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip().replace(',', '')
        try:
            return int(text)
        except ValueError:
            try:
                return float(text)
            except ValueError:
                return None
    return None


def _obs_pick(sources, *names):
    """按别名顺序在多个字段 dict 中取第一个非 None 值。"""
    for source in sources:
        if not isinstance(source, dict):
            continue
        for name in names:
            if name in source and source[name] is not None:
                return source[name]
    return None


def _obs_pct(part, whole):
    """占比百分数（1 位小数）；分母非正/缺失 -> None。"""
    part_num, whole_num = _obs_num(part), _obs_num(whole)
    if part_num is None or whole_num is None or whole_num <= 0:
        return None
    return round(part_num / whole_num * 100, 1)


def _obs_ratio_pct(value):
    """0..1 占比 -> 百分数字符串；越界/非数值 -> None。"""
    num = _obs_num(value)
    if num is None or num < 0 or num > 1:
        return None
    return '%.1f%%' % round(num * 100, 1)


# 场景/area -> 相关关键观测类别（v3 白名单内的类别名）。无关观测不进入该场景详情：
# CNAME 详情不得混入“证书当前未部署”；跨场景通用观测（域名在线/停用）只在
# 直接相关的 cname / domain_state 场景保留。
# 说明：任务口径的“回源配置”(origin) 与“ACL 配置”(access) 如后续进入 v3 白名单，
# 仅各自场景保留；当前白名单不派生这两类观测，既有 v3 观测白名单不变。
AREA_OBSERVATION_CATEGORIES = {
    'cname': frozenset({'域名状态', '解析'}),
    'cert': frozenset({'证书'}),
    'origin': frozenset({'状态码', '回源配置'}),
    'billing': frozenset({'计费'}),
    'quota': frozenset({'配额'}),
    'access': frozenset({'状态码', 'ACL 配置'}),
    'domain_state': frozenset({'域名状态', '解析'}),
}
# evidence.collect 的 area 别名；domain-cert-config 同时承载证书/域名状态，
# 不能只凭 area 名判定，交由证据构成推断（无法判定则保持全量口径）。
_OBSERVATION_AREA_ALIASES = {
    'access-diagnosis': 'access',
    'billing-quota': 'billing',
    'cdn-quota': 'quota',
}


def _api_key(value):
    """api_ref / source_type -> 归一化短键（去产品前缀与分隔符，小写）。"""
    text = value.strip().lower()
    if ':' in text:
        text = text.rsplit(':', 1)[1]
    return re.sub(r'[^a-z0-9]', '', text)


def _observation_area(records, facts=None, area=None):
    """观测相关性 area（cname/cert/origin/billing/quota/access/domain_state）。

    优先级：显式 area -> facts['area'] -> 记录携带的 area（v2 场景派发）
    -> 证据/事实构成推断。无法判定返回 None（保持既有全量观测口径）。
    """
    def norm(value):
        if not isinstance(value, str):
            return None
        text = value.strip()
        text = _OBSERVATION_AREA_ALIASES.get(text, text)
        return text if text in AREA_OBSERVATION_CATEGORIES else None

    explicit = norm(area)
    if explicit:
        return explicit
    if isinstance(facts, dict):
        explicit = norm(facts.get('area'))
        if explicit:
            return explicit
    keys = set()
    for rec in records or []:
        if not isinstance(rec, dict):
            continue
        hint = norm(rec.get('area'))
        if hint:
            return hint
        for field in ('api_ref', 'source_type'):
            value = rec.get(field)
            if isinstance(value, str) and value.strip():
                keys.add(_api_key(value))
    if isinstance(facts, dict) and isinstance(facts.get('reads'), dict):
        for key in facts.get('reads') or {}:
            if isinstance(key, str) and key.strip():
                keys.add(_api_key(key))
    if not keys:
        return None
    if 'dnspublic' in keys:
        return 'cname'
    if 'describedomaincertificateinfo' in keys:
        # 证书详情 + 云解析归属读（domain-cert-config）并存时无法区分
        # cert 与 domain_state，不过度过滤（避免丢域名状态观测）。
        dns_keys = {'describedomains', 'describedomainrecords'}
        return None if keys & dns_keys else 'cert'
    if keys & {'queryresourcepackageinstances', 'queryaccountbalance', 'querybill'}:
        return 'billing'
    if 'describecdnuserquota' in keys:
        return 'quota'
    if keys & {'describedomains', 'describedomainrecords'}:
        return 'cname'
    if keys & {'describecdndomainconfigs', 'describedomainhttpcodedata'}:
        return 'access'
    return None


def _observations(records, facts=None, area=None):
    """白名单观测派生 -> (逐条观测行列表, 类别列表)。无可用观测 -> ([], [])。

    按场景/area 相关性过滤观测类别：无关观测不进入该场景详情；
    area 无法判定时保持既有全量口径。
    """
    sources = [facts if isinstance(facts, dict) else {}]
    for rec in records or []:
        if isinstance(rec, dict) and rec.get('status') == 'ok' \
                and isinstance(rec.get('fields'), dict):
            sources.append(rec['fields'])
    relevant = AREA_OBSERVATION_CATEGORIES.get(
        _observation_area(records, facts, area))
    lines = []
    cats = []

    def add(cat, text):
        if relevant is not None and cat not in relevant:
            return
        if text and len(text) <= MAX_LINE_CHARS:
            if cat not in cats:
                cats.append(cat)
            lines.append(text)

    # 1) 证书：是否部署 / 到期日 / 剩余天数（显式字段）/ 过期与临期标记。
    cert_status = _obs_pick(sources, 'cert_status', 'ServerCertificateStatus')
    if isinstance(cert_status, str):
        if cert_status.strip().lower() == 'on':
            add('证书', '证书当前处于部署状态。')
        elif cert_status.strip().lower() == 'off':
            add('证书', '证书当前未部署。')
    expire = _obs_pick(sources, 'cert_expire_time', 'CertExpireTime')
    if isinstance(expire, str):
        match = _DATE_RE.match(expire.strip())
        if match:
            add('证书', '证书到期日为 %s。' % match.group(1))
    days = _obs_num(_obs_pick(sources, 'cert_expire_days', 'CertExpireDays'))
    if days is not None and days >= 0 and int(days) == days:
        add('证书', '证书剩余有效期 %d 天。' % int(days))
    if _obs_pick(sources, 'cert_expired') is True:
        add('证书', '证书已过期。')
    elif _obs_pick(sources, 'cert_expiring') is True:
        add('证书', '证书将在 30 天内到期。')

    # 2) 域名状态：在线 / 停用 / 未添加（显式标记）。
    domain_status = _obs_pick(sources, 'domain_status', 'cdn_status', 'DomainStatus')
    if isinstance(domain_status, str):
        status = domain_status.strip().lower()
        if status == 'online':
            add('域名状态', '加速域名当前在线（运行中）。')
        elif status in ('offline', 'stopped', 'deleted', 'locked'):
            add('域名状态', '加速域名当前处于停用状态。')
    if _obs_pick(sources, 'cdn_not_found', 'DomainNotAdded') is True:
        add('域名状态', '该域名在当前账号下未找到，可能未添加或不属于当前账号。')

    # 3) 状态码：核查窗口 5xx / 403 / 404 计数与占比（窗口仅在证据显式声明时写 24h）。
    window = '本次核查窗口内'
    if _obs_num(_obs_pick(sources, 'http_window_hours', 'HttpWindowHours')) == 24:
        window = '近 24 小时'
    total = _obs_pick(sources, 'http_total_count', 'HttpTotalCount')
    for label, count_names, ratio_names in (
            ('5xx', ('http_5xx_count', 'Http5xxCount'),
             ('http_5xx_ratio', 'Http5xxRatio')),
            ('403', ('http_403_count', 'Http403Count'),
             ('http_403_ratio', 'Http403Ratio')),
            ('404', ('http_404_count', 'Http404Count'),
             ('http_404_ratio', 'Http404Ratio'))):
        count = _obs_num(_obs_pick(sources, *count_names))
        if count is None or count < 0 or int(count) != count:
            continue
        pct = _obs_pct(count, total)
        if pct is None:
            pct_text = _obs_ratio_pct(_obs_pick(sources, *ratio_names))
        else:
            pct_text = '%.1f%%' % pct
        if pct_text:
            add('状态码', '%s %s 共 %d 次，占比 %s。'
                % (window, label, int(count), pct_text))
        else:
            add('状态码', '%s %s 共 %d 次。' % (window, label, int(count)))

    # 4) 配额：刷新 / 预热 / 目录刷新剩余与上限。
    for label, remain_names, quota_names in (
            ('URL 刷新', ('refresh_url_remain', 'RefreshUrlRemain'),
             ('refresh_url_quota', 'RefreshUrlQuota')),
            ('URL 预热', ('preload_remain', 'PreloadRemain'),
             ('preload_quota', 'PreloadQuota')),
            ('目录刷新', ('dir_remain', 'RefreshDirRemain'),
             ('dir_quota', 'RefreshDirQuota'))):
        remain = _obs_num(_obs_pick(sources, *remain_names))
        if remain is None or remain < 0 or int(remain) != remain:
            continue
        quota = _obs_num(_obs_pick(sources, *quota_names))
        if quota is not None and quota >= 0 and int(quota) == quota:
            add('配额', '%s配额剩余 %d 条（上限 %d 条）。'
                % (label, int(remain), int(quota)))
        else:
            add('配额', '%s配额剩余 %d 条。' % (label, int(remain)))

    # 5) 解析：记录类型 / 记录值与 CDN 分配值一致性（布尔，不写具体值）/ 公共 DNS 可否解析。
    record_type = _obs_pick(sources, 'RecordType')
    if isinstance(record_type, str) and record_type.strip():
        add('解析', '云解析记录类型为 %s。' % record_type.strip().upper())
    type_cname = _obs_pick(sources, 'record_type_cname')
    if type_cname is True:
        add('解析', '云解析记录类型为 CNAME。')
    elif type_cname is False:
        add('解析', '云解析记录类型不是 CNAME。')
    value_match = _obs_pick(sources, 'value_match', 'RecordValueMatch', 'CnameValueMatch')
    if value_match is True:
        add('解析', '解析记录值与 CDN 分配值一致。')
    elif value_match is False:
        add('解析', '解析记录值与 CDN 分配值不一致。')
    public_present = _obs_pick(sources, 'public_present', 'CnamePresent')
    if public_present is True:
        add('解析', '公共 DNS 可解析到 CNAME 记录。')
    elif public_present is False:
        add('解析', '公共 DNS 未能解析到 CNAME 记录。')
    public_match = _obs_pick(sources, 'public_match', 'ChainMatches')
    if public_match is True:
        add('解析', '公共 DNS 解析链与 CDN 分配值一致。')
    elif public_match is False:
        add('解析', '公共 DNS 解析链与 CDN 分配值不一致。')

    # 6) 计费：资源包余量百分比（按已读取实例合计）/ 欠费标记。
    percent = _obs_num(_obs_pick(sources, 'package_remaining_percent',
                                 'ResourcePackageRemainingPercent'))
    if percent is None:
        packages = _obs_pick(sources, 'cdn_packages', 'packages')
        if isinstance(packages, list) and packages:
            total_sum, remain_sum = 0, 0
            for item in packages:
                if not isinstance(item, dict):
                    continue
                item_total = _obs_num(item.get('total', item.get('TotalAmount')))
                item_remain = _obs_num(item.get('remaining', item.get('RemainingAmount')))
                if item_total is not None and item_remain is not None \
                        and item_total > 0 and item_remain >= 0:
                    total_sum += item_total
                    remain_sum += item_remain
            percent = _obs_pct(remain_sum, total_sum)
    if percent is not None and 0 <= percent <= 100:
        add('计费', 'CDN 资源包剩余容量约 %.1f%%（按已读取实例合计）。' % percent)
    arrears = _obs_pick(sources, 'AvailableAmountNonpositive')
    if arrears is None:
        available = _obs_num(_obs_pick(sources, 'available_num', 'AvailableAmountNum'))
        if available is not None:
            arrears = available <= 0
    if arrears is True:
        add('计费', '账户当前存在欠费（可用额度非正）。')
    elif arrears is False:
        add('计费', '账户当前未见欠费（可用额度为正）。')
    return lines, cats


def derive_details(records, facts=None, area=None):
    """核查明细 / 关键观测 / 依据 / 局限与补充材料 -> 详情块 dict；无记录 -> None。

    v3：核查明细与关键观测逐条独立行（小标题独占一行）；依据为证据→结论推理句；
    失败项如实写「未能核查 + 原因类别」；不回填原始观测值、内部错误码或 API 名。
    facts 为可选运行时事实 dict（facts.extract 产物），与证据 fields 同走白名单。
    area 为可选场景/观测相关性过滤（缺省按证据与 facts 推断）。
    """
    items = []
    seen = set()
    failed = []
    ok_count = 0
    for rec in records or []:
        phrase = _record_phrase(rec)
        if not phrase or phrase in seen:
            continue
        seen.add(phrase)
        status = rec.get('status') if isinstance(rec, dict) else None
        if status == 'ok':
            ok_count += 1
            items.append(phrase + '（已核查）。')
        elif status is not None:
            failed.append(phrase)
            items.append(phrase + '（未能核查：'
                         + _reason_category(rec.get('error_code')) + '）。')
        else:
            items.append(phrase + '。')
    if not items:
        return None
    obs_lines, obs_cats = _observations(records, facts, area=area)
    if obs_cats:
        basis = ('依据：' + '、'.join(obs_cats)
                 + '等关键观测与已核查项的当前结果相互印证，故得出上述诊断结论。')
    elif ok_count and not failed:
        basis = '依据：上述核查项均读取成功，其当前结果共同支持诊断结论。'
    else:
        basis = ('依据：已成功核查项的当前结果支持诊断结论；未能核查项不构成否定证据，'
                 '其影响见局限与补充材料。')
    limit_lines = ['本结果仅反映核查时点的状态，不覆盖后续变化，也不覆盖未核查的其他环节。']
    if failed:
        names = list(failed[:3])
        suffix = '等' if len(failed) > 3 else ''
        line = ('未能核查的环节（' + '、'.join(names) + suffix
                + '）需补充相应权限或材料后复核。')
        while len(line) > MAX_LINE_CHARS and len(names) > 1:
            names.pop()
            suffix = '等'
            line = ('未能核查的环节（' + '、'.join(names) + suffix
                    + '）需补充相应权限或材料后复核。')
        if len(line) > MAX_LINE_CHARS:
            line = '部分未能核查的环节需补充相应权限或材料后复核。'
        limit_lines.append(line)
    limit_lines.append('如需进一步确认，请补充与未能核查环节相关的权限、配置截图或发生时间等材料。')
    blocks = {'checks': '核查明细：\n' + '\n'.join(_hard_break_lines(items))}
    if obs_lines:
        blocks['observations'] = '关键观测：\n' + '\n'.join(
            _hard_break_lines(obs_lines))
    blocks['basis'] = basis
    blocks['limits'] = '局限与补充材料：\n' + '\n'.join(limit_lines)
    return blocks


def _block_text(value):
    """详情块值规范化：str -> strip（保留内部换行）；list -> 逐条换行连接。"""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return '\n'.join(item.strip() for item in value
                         if isinstance(item, str) and item.strip())
    return ''


def _details_blocks(details):
    """details -> 有序 [(kind, 块文本)]；kind ∈ checks/observations/basis/limits/other。

    v3 块顺序：核查明细 -> 关键观测 -> 依据 -> 局限与补充材料；块内逐条独立行。
    """
    if details is None:
        return []
    if isinstance(details, dict):
        blocks = []
        for kind in ('checks', 'observations', 'basis', 'limits'):
            text = _block_text(details.get(kind))
            if text:
                blocks.append((kind, text))
        return blocks
    if isinstance(details, str):
        text = details.strip()
        return [('other', text)] if text else []
    if isinstance(details, (list, tuple)):
        blocks = []
        for item in details:
            text = _block_text(item)
            if text:
                blocks.append(('other', text))
        return blocks
    return []


def _trim_observations(blocks):
    """压缩「次要观测」：关键观测块只保留前 PRIMARY_OBSERVATIONS 条（含小标题行）。"""
    trimmed = []
    for kind, text in blocks:
        if kind == 'observations':
            lines = text.split('\n')
            if len(lines) > 1 + PRIMARY_OBSERVATIONS:
                entries = [_without_hard_break(line)
                           for line in lines[1:1 + PRIMARY_OBSERVATIONS]]
                text = '\n'.join([lines[0]] + _hard_break_lines(entries))
        trimmed.append((kind, text))
    return trimmed


def _fit(card_text, blocks):
    """字数校验 + 确定性压缩；仍超限 -> None（校验拒绝，调用方回退安全模板）。

    v3 压缩顺序：先删详情「局限与补充材料」块 -> 再压次要观测
    （保留前 PRIMARY_OBSERVATIONS 条）-> 再缩原因解释（整行删除）-> 保留
    结论 / 链路 / 发现与依据 / 下一步。卡核心超 MAX_CARD_CHARS 字、链路超
    MAX_CHAIN_CHARS 字或 MAX_CHAIN_LINES 个非空步骤行、任一行（含行尾硬换行空格）
    超 MAX_LINE_CHARS 字符 likewise 拒绝；详情行数只计非空行。
    """
    steps = chain_steps(card_text)
    if len(steps) > MAX_CHAIN_LINES \
            or _chars('\n'.join(steps)) > MAX_CHAIN_CHARS:
        return None

    def assemble(blks):
        body = _details_body(blks)
        if not body:
            return ''
        return '诊断详情：\n\n' + body

    def drop_card_subheading(lines, prefix):
        out = []
        for line in lines:
            if line.startswith(prefix):
                if out and out[-1] == '':
                    out.pop()
                continue
            out.append(line)
        return '\n'.join(out)

    no_limits = [(k, t) for k, t in blocks if k != 'limits']
    trimmed = _trim_observations(no_limits)
    card_lines = card_text.split('\n')
    card_no_reason = drop_card_subheading(card_lines, '原因解释：')
    candidates = [(card_text, blocks), (card_text, no_limits),
                  (card_text, trimmed), (card_no_reason, trimmed)]
    seen = set()
    for card, blks in candidates:
        marker = (card, tuple(blks))
        if marker in seen:
            continue
        seen.add(marker)
        # 行宽/前卡上限必须对每个压缩候选生效：允许先删「原因解释」后落到
        # ≤500 的候选，只有全部候选仍超限才拒绝。
        if any(len(line) > MAX_LINE_CHARS for line in card.split('\n')):
            continue
        if _chars(card) > MAX_CARD_CHARS:
            continue
        section = assemble(blks)
        if section:
            section_lines = section.split('\n')
            if any(len(line) > MAX_LINE_CHARS for line in section_lines):
                continue
            if len(_nonempty_lines(section)) > MAX_DETAILS_LINES \
                    or _chars(section) > MAX_DETAILS_CHARS:
                continue
            full = card + '\n\n' + section
            if _chars(full) > MAX_TOTAL_CHARS:
                continue
            return full
        if _chars(card) > MAX_TOTAL_CHARS:
            continue
        return card
    return None


def build(result, checked=None, finding=None, reason=None, action_verify=None,
          limits=None, next_step=None, followup=None, notices=None,
          chain=_DEFAULT, details=_DEFAULT):
    """拼装统一对客文本。result/next_step 缺失 -> None（不输出半份卡片）。

    checked/finding/reason/limits：str 或 str 列表（列表用「、」连接成一行）。
    action_verify：str 一行；list 时小标题独占一行、每条步骤顶格一行；非末条行尾加
    Markdown 硬换行（两个空格）。
    followup：可选结尾礼貌追问（无标题，恒为最后一行）。
    notices：可选固定告知句（逐行追加在下一步之后、追问之前）。
    chain：诊断链路，插入卡内「已核查内容」之后；空省略。str 单行 ->
        「诊断链路：<内容>」一行（固定 guide-only 句 / legacy 调用方）；
        list 或含换行的 str -> 「诊断链路：」小标题独占一行，每步顶格一行（v3）。
    details：诊断详情，置于整卡（含下一步/追问）之后，空行 + 「诊断详情：」；空省略。

    未传 details 时按空详情处理；所有路径统一启用 v3 字数校验与确定性压缩，
    仍超限返回 None。无读取（无 checked）卡自动补固定 guide-only 链路。
    """
    result_text = _text(result)
    next_text = next_step_text(next_step)
    if not result_text or not next_text:
        return None
    if chain is _DEFAULT:
        chain = GUIDE_ONLY_CHAIN if not _text(checked) else None
    chain_items = []
    if isinstance(chain, (list, tuple)):
        chain_items = [item.strip() for item in chain
                       if isinstance(item, str) and item.strip()]
    elif isinstance(chain, str) and '\n' in chain:
        chain_items = [part.strip() for part in chain.split('\n') if part.strip()]
    chain_text = '' if chain_items else _text(chain)
    values = {'checked': checked, 'finding': finding, 'reason': reason,
              'action_verify': action_verify, 'limits': limits}
    report_blocks = []
    for key, title in SUBHEADINGS:
        value = values[key]
        block = []
        if key == 'action_verify' and isinstance(value, (list, tuple)):
            items = [item.strip() for item in value
                     if isinstance(item, str) and item.strip()]
            if items:
                block = [title + '：'] + _hard_break_lines(items)
        else:
            text = _sentences(value) if key in ('finding', 'limits') else _text(value)
            if text:
                block = [title + '：' + text]
        if block:
            report_blocks.append(block)
        if key == 'checked':
            if chain_items:
                report_blocks.append(['诊断链路：'] + chain_items)
            elif chain_text:
                report_blocks.append(['诊断链路：' + chain_text])
    lines = ['诊断结果：' + result_text]
    if report_blocks:
        lines.append('')
        lines.append('诊断报告：')
        for block in report_blocks:
            lines.append('')
            lines.extend(block)
    lines.append('')
    lines.append('下一步：' + next_text)
    for notice in notices or []:
        text = _text(notice)
        if text:
            lines.append(text)
    followup_text = _text(followup)
    if followup_text:
        lines.append(followup_text)
    card_text = '\n'.join(lines)
    return _fit(card_text, _details_blocks(details))
