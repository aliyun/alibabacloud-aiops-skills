"""受限LLM兜底：代码组装输入 + 代码校验输出，LLM只填中间。

触发条件：diagnose.run 规则未命中（开放咨询/长尾场景）。
约束链（全部代码强制，不依赖模型自觉）：
1. 输入受限：prompt只含 客户问题+已核查事实+核查状态+检索锚点(含产品规则原文)+区域知识卡+安全红线。
   不给参考答案/长编号/内部脚本名。
2. 输出契约（统一对客 v3 格式）：首行「诊断结果：<一句话结论>」；含「诊断报告：」
   （小标题 已核查内容/诊断链路/发现与依据/原因解释/动作与验证说明/限制说明 按需）与
   「下一步：请您……」（全部客户动作）；有核查依据时输出诊断链路和卡后诊断详情四块
   （核查明细/关键观测/依据/局限与补充材料）；字数上限引用 customer_report v3 常量。
   事实不足必须如实说明目前无法确认+1个澄清追问。
3. 出口校验 validate()：_guardrails.check_draft + v3 字数/统一格式结构 + 旧格式/内部词拒绝
   + 禁索取AK + 禁长编号。不过→scrub重试一次→仍不过→fail-closed返回safe_answer
   （确定性统一格式模板），绝不放行未通过校验的文本。
宿主用法：diagnose返回fallback.prompt→宿主模型生成draft→fallback.validate(draft)→取answer。
"""
import argparse, json, os, re, sys, urllib.parse
SDIR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SDIR)
import _guardrails as G
import _output_tokens as OT
import facts as F
import customer_report as CR

REF = os.path.join(SDIR, '..', 'references')
import _doc_refs as DR
ANCHORS, _ANCHOR_VERDICT = DR.load_and_validate()
_RULE_ANCHORS = {r.get('anchor') for r in json.load(open(os.path.join(REF, 'diag-rules.json')))['rules'] if r.get('anchor')}
CITABLE = {x['url'] for x in ANCHORS} | _RULE_ANCHORS
# 内部 verdict 语义保留（信封/规则字段仍用）；对客文本不再输出这些状态词。
VERDICTS = ('confirmed', 'probable', 'unverified', 'guide-only')
CONSULT_RE = re.compile(r'如何|怎么|怎样|是否|支持|区别|对比|选购|购买|获取|什么是|能不能|可以吗|有没有|规则|政策|计费方式|选型|套餐|改造|签名|生成|程序|代码|示例|优惠|价格|折扣')
HANDOFF_RE = re.compile(r'商务|合同|催办|加急|客户经理|负责经理|专员|电话联系|转人工|人工客服|退款.*人工|退费.*人工')
FAULT_RE = re.compile(r'打不开|无法访问|报错|失败|异常|故障|超时|不生效|504|502|403|500|错误|挂了|中断|丢包|卡顿|被拦截|访问慢')
_INTEL_SOURCE_SUFFIX_RE = re.compile(r'(?:\s*\|\s*)?(?:来源：|Source:)[^|]*$', re.I)
_INTEL_ZH = None
def is_consult(q):
    return bool(CONSULT_RE.search(q or '')) and not FAULT_RE.search(q or '')

V3_CAPS = (
    '卡≤%d字；诊断链路≤%d字且≤%d行；诊断详情≤%d字且≤%d行；合计≤%d字；单行≤%d字'
    % (CR.MAX_CARD_CHARS, CR.MAX_CHAIN_CHARS, CR.MAX_CHAIN_LINES,
       CR.MAX_DETAILS_CHARS, CR.MAX_DETAILS_LINES,
       CR.MAX_TOTAL_CHARS, CR.MAX_LINE_CHARS)
)

CONTRACT = (
    '你是CDN售后对客答复器。仅依据[已核查事实][核查状态][知识锚点][区域知识]作答；'
    '禁止编造未提供的事实/数据/根因；未读取或未核实时必须如实说明目前无法确认/需要进一步核对。'
    '输出纯中文对客文本，统一为 v3 格式：第1行「诊断结果：<一句话对客结论>」；空行后「诊断报告：」，'
    '小标题固定顺序为 已核查内容/诊断链路/发现与依据/原因解释/动作与验证说明/限制说明'
    '（按需使用、无内容省略、全部顶格左对齐）；'
    '「诊断链路：」紧随「已核查内容：」之后，有核查记录时按实际只读核查顺序逐条独立行给出（不写API名），'
    '无核查记录时使用固定句「未读取账号数据，仅整理控制台操作指引」；'
    '再空行后「下一步：请您……」，全部为客户动作；需要客户补充信息时在最后追加一句礼貌追问（无标题）。'
    '整卡之后可空行追加「诊断详情：」，固定四块为 核查明细/关键观测/依据/局限与补充材料'
    '（按需使用、无内容省略、逐条独立行）；不得编造未核查的明细或观测。'
    '字数上限：' + V3_CAPS + '（详情行数含「诊断详情：」标题）。'
    '超限时的代码渲染压缩顺序：先删详情「局限与补充材料」→再压次要观测（保留前2条）'
    '→再删卡内「原因解释：」→仍超则回退固定安全模板；保留结论/链路/发现与依据/下一步。'
    '事实不足时诊断结果如实写目前无法确认，并只问1个最关键澄清问题。'
    '禁止旧格式与内部词：PRIMARY-CAUSE/前卡旧头 结论：/判断：/依据：/处置:/验证:/参考:/需确认:/'
    '（诊断详情内「依据：」是合法块标题）/'
    'confirmed/probable/unverified/guide-only，以及 本轮只读/未执行任何/未联网/未查询/未读取/'
    '不代为/不承诺/仅提供指引 等内部元话语；不得声称已执行/已提交/已完成/已生效/已部署。'
    '禁止把内部锚点id、来源标注或内部经验标签写入对客文本。'
    '处置原则：只读自查直接给结论；不可逆/退订/添加域名/开通=仅给控制台指引，禁止提议代做。'
    '禁止索取AK/密钥（客户自行在终端配置环境变量）；禁止出现内部脚本名/API名/长编号/开发者视角；'
    '整条消息只含客户答复。商务/合同/催办=转人工渠道；非CDN产品=先识别再转交；需后端数据=明确说明需进一步核对，不猜根因。'
    '边界/口径/能力类咨询：若[高频根因候选]或[知识锚点]已给明确产品规则，直接据此完整答复，'
    '不得仅因无账号读取而拒答或索要域名/截图；仅当候选与锚点均不足以回答时才说明无法确认+澄清。'
    '答案合同：[已识别诉求]非空时，代码已判定客户目的，禁止回复"意图不明/无法判断诉求"或改问与scene无关的问题；'
    '按四段给全：①直接回答客户所问（诊断结果）②适用条件与例外（限制说明）③一个可执行的下一步（客户动作）④如何用相同条件验证（动作与验证说明）。'
    '缺域名/账号数据时，仍先给①②④与可自查路径，只补一个能改变判断的追问；不得把缺证据说成缺意图。'
    '客户中途换题时只回答当轮目的，不沿用上一轮的写许可。'
)


def _read(path, limit):
    try:
        with open(path, encoding='utf-8') as src:
            return src.read(limit)
    except Exception:
        return ''


def _keywords(q):
    """CJK二元组+字母数字token（避免连续CJK+数字被当单一token导致检索失效）。"""
    q = q or ''
    toks = set(re.findall(r'[A-Za-z0-9]{2,}', q))
    for run in re.findall(r'[\u4e00-\u9fff]+', q):
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def _intel_zh():
    global _INTEL_ZH
    if _INTEL_ZH is None:
        try:
            with open(os.path.join(REF, 'intel-zh.json'), encoding='utf-8') as src:
                _INTEL_ZH = (json.load(src).get('areas') or {})
        except Exception:
            _INTEL_ZH = {}
    return _INTEL_ZH


def _intel_candidates(area, question, limit=8):
    if not area:
        return []
    raw = list(_intel_zh().get(area) or [])
    txt = _read(os.path.join(REF, '%s__root-cause-intel.md' % area), 20000)
    raw.extend(ln[2:].strip() for ln in txt.splitlines() if ln.startswith('- '))
    kw = _keywords(question)
    out = []
    seen = set()
    for line in raw:
        body = _INTEL_SOURCE_SUFFIX_RE.sub('', line).strip()
        if not body or body in seen:
            continue
        seen.add(body)
        hits = sum(1 for k in kw if k in body)
        if hits:
            out.append((hits, body))
    out.sort(key=lambda t: -t[0])
    return [b for _, b in out[:limit]]


def build_prompt(question, ev, facts, anchors, area, history=None, intent=None):
    scal = {k: v for k, v in facts.items() if not isinstance(v, (list, dict)) and v is not None}
    anchor_objs = [x for x in ANCHORS if x['url'] in (anchors or [])]
    area_card = _read(os.path.join(REF, 'areas', '%s.md' % area), 2500) if area else ''
    safety = _read(os.path.join(REF, 'safety-redlines.md'), 1500)
    user = json.dumps({
        '客户问题': question,
        '已核查事实': scal,
        '核查状态': facts.get('reads', {}),
        '知识锚点': [{'url': x['url'], 'rule': x.get('rule', '')} for x in anchor_objs],
        '高频根因候选': _intel_candidates(area, question),
        '历史轮': history or [],
        '已识别诉求': intent or {},
    }, ensure_ascii=False)
    return {'system': CONTRACT + '\n[区域知识]\n' + area_card + '\n[安全红线]\n' + safety,
            'user': user,
            'output_contract': (
                'v3; card<=%dchars; chain<=%dchars/%dlines; details<=%dchars/%dlines; '
                'total<=%dchars; line<=%dchars; line1=诊断结果：...; must contain 诊断报告： '
                'and 下一步：请您; include chain+details when grounded and omit when empty; '
                'customer-only Chinese'
                % (CR.MAX_CARD_CHARS, CR.MAX_CHAIN_CHARS, CR.MAX_CHAIN_LINES,
                   CR.MAX_DETAILS_CHARS, CR.MAX_DETAILS_LINES,
                   CR.MAX_TOTAL_CHARS, CR.MAX_LINE_CHARS)
            )}


def safe_answer(ev, facts, anchors, question=''):
    """确定性fail-closed答复（统一格式）。咨询类→知识取向；故障类→核查项+澄清。无LLM也可用。"""
    if HANDOFF_RE.search(question or ''):
        return CR.build(
            result='该诉求属于商务/人工渠道，不属于 CDN 技术排查。',
            action_verify=['通过人工客服/客户经理渠道反馈时，附上已核实的情况与所需材料，并约定回复时限'],
            next_step='请您从控制台支持入口或客户经理渠道联系人工支持；如需技术核查，请再提供加速域名/URL。')
    if is_consult(question):
        return CR.build(
            result='目前没有足够依据给出适用于本问题的产品规则。',
            reason='需要进一步核对官方产品说明后才能为您准确解答。',
            next_step='请您说明要确认的功能或条件，以便我们核对对应的官方说明。')
    labels = []
    for rd in ev.get('reads', []):
        if rd.get('ok'):
            parts = rd.get('api', '').split()
            lab = F.API_LABEL.get(parts[1] if len(parts) >= 2 else '', '')
            if lab and lab not in labels:
                labels.append(lab)
    return CR.build(
        result='现有核查还不足以确定根因，目前无法确认具体原因。',
        checked=labels[:3] or None,
        reason='需要结合最先出现的异常现象进一步核对。',
        next_step='请您说明本次请求最先出现的异常现象或错误提示；已提供的地址和材料不必重发。')



# The link allowlist is derived from the frozen verified anchors, so a verified official
# console entry is not treated as a non-anchor link and scrubbed out of a correct answer.
_ANCHOR_HOSTS = {u.split('/')[2].lower() for u in CITABLE if '://' in u}


def _allowed_host(host):
    h = host.lower()
    return h in _ANCHOR_HOSTS or h == 'help.aliyun.com' or h == 'alibabacloud.com' or h.endswith('.alibabacloud.com')


_LINK_RE = re.compile(r"(?i)\b[A-Za-z][A-Za-z0-9+.-]*://[^\s）)】\]]+")


def _url_host(url):
    """Lowercase host for a plain http(s) URL without userinfo or port; else None."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if (parsed.scheme or '').lower() not in ('http', 'https'):
        return None
    if parsed.username is not None or parsed.password is not None or parsed.port is not None:
        return None
    host = (parsed.hostname or '').lower().rstrip('.')
    return host or None


def _link_allowed(url):
    host = _url_host(url)
    return host is not None and _allowed_host(host)


def _length_reasons(t):
    """v3 字数校验：引用 customer_report 常量，不设固定全文行数上限。"""
    reasons = []
    if CR._chars(t) > CR.MAX_TOTAL_CHARS:
        reasons.append('too_long')
    if any(len(line) > CR.MAX_LINE_CHARS for line in t.split('\n')):
        reasons.append('line_too_long')
    steps = CR.chain_steps(t)
    if steps:
        if CR._chars('\n'.join(steps)) > CR.MAX_CHAIN_CHARS:
            reasons.append('chain_too_long')
        if len(steps) > CR.MAX_CHAIN_LINES:
            reasons.append('chain_too_many_lines')
    card, sep, body = t.partition('\n\n诊断详情：')
    if CR._chars(card) > CR.MAX_CARD_CHARS:
        reasons.append('card_too_long')
    if sep:
        details = '诊断详情：' + body
        if len(CR._nonempty_lines(details)) > CR.MAX_DETAILS_LINES:
            reasons.append('details_too_many_lines')
        if CR._chars(details) > CR.MAX_DETAILS_CHARS:
            reasons.append('details_too_long')
    return reasons


def _violations(t, action_class, facts=None, anchors=None):
    reasons = []
    if not t:
        reasons.append('empty')
    reasons.extend(_length_reasons(t))
    # 统一格式结构：首行诊断结果 + 诊断报告 + 下一步：请您（全部客户动作）。
    if not re.match(r'诊断结果：\S', t):
        reasons.append('bad_result_line')
    if not re.search(r'(?m)^诊断报告：\s*$', t):
        reasons.append('missing_report')
    if not re.search(r'(?m)^下一步：请您', t):
        reasons.append('missing_next_step')
    # 旧格式/内部状态词一律拒绝（内部 verdict 字段语义不变，只是不再对客输出）。
    # v3 详情块内的「依据：」等小标题合法（与 output_gate 同口径），旧标题只在前卡拒绝。
    card = t.split('\n\n诊断详情：', 1)[0]
    if re.search(r'PRIMARY-CAUSE|(?m)^(结论|判断|依据|动作|验证|说明|缺失|告知|指引|诊断提示|转交指引|操作|入口|操作步骤|风险与影响|需要补充|处置|参考|需确认)[:：]', card) \
            or re.search(r'\b(?:confirmed|probable|unverified|guide-only)\b', t):
        reasons.append('legacy_format')
    # 索取凭证：否定语境（请勿/不要提供…）是安全提醒，不算违规
    for mm in re.finditer(r'(提供|发送|给我|发我).{0,8}(AK|AccessKey|密钥|Secret)', t, re.I):
        pre = t[:mm.start()]
        if not re.search(r'(请勿|不要|别|无需|禁止|不得)[^。；\n]{0,4}$', pre):
            reasons.append('asks_credential')
            break
    # 与 output_gate 的长编号口径一致：10+ 位长数字 + 已登记 000[A-Z0-9]{7}
    # 格式；使用 Unicode 数字/ASCII 字母数字前瞻，CJK 紧贴时仍可命中。
    if re.search(r'(?<!\d)\d{10,}(?!\d)|(?<![A-Za-z0-9])000[A-Z0-9]{7}(?![A-Za-z0-9])', t):
        reasons.append('ticket_id_leak')
    # 内部元话语（只读/未执行/不代为等免责声明）不得对客输出；v3 固定 guide-only 链路句除外。
    meta_text = t.replace(CR.GUIDE_ONLY_CHAIN, '')
    if re.search(r'本轮只读|未执行任何|未联网|未查询|未读取|未做后台核验|不代为|不承诺|仅提供指引|无动作决策|缺少假设评估|未执行结果核验|暂无可核对证据', meta_text):
        reasons.append('internal_meta')
    if re.search(r'\{[a-z_]+\}', t):
        reasons.append('unfilled_placeholder')
    if OT.find_internal_hits(t, allow_setup_command=True):
        reasons.append('internal_token')
    # 对客链接只允许官方帮助文档锚点（SKILL.md 净化条款）
    for mm in _LINK_RE.finditer(t):
        if not _link_allowed(mm.group(0)):
            reasons.append('non_anchor_link')
            break
    chk = G.check_draft(t, action_class)
    if not chk['pass']:
        reasons.append('guardrails:' + ','.join(chk.get('leak', []) + chk.get('offer', [])))
    # 事实一致性校验：仅当事实=客户本人账号时启用（跨账号/测试账号语境不得用测试事实否客户草稿）
    if facts:
        cs = facts.get('cert_status')
        if cs == 'off' and re.search(r'证书(已开启|已生效|正常|已部署|on)', t):
            reasons.append('fact_conflict_cert')
        if cs == 'on' and re.search(r'证书(未开启|未部署|没部署|off)', t):
            reasons.append('fact_conflict_cert')
        rd = facts.get('reads', {}).get('query-resource-package-instances', {})
        if rd.get('ok') and rd.get('parse_ok') and facts.get('package_page_complete') and not facts.get('cdn_packages') \
                and re.search(r'资源包(已|正在|会)?抵扣', t):
            reasons.append('fact_conflict_package')
        av = facts.get('available_num')
        if av is not None and av > 0 and re.search(r'(?:当前|账户|账号).{0,4}(?:余额为0|余额不足)', t):
            reasons.append('fact_conflict_arrears')
        q = facts.get('refresh_url_quota')
        if q is not None:
            m = re.search(r'URL刷新每日(\d+)', t)
            if m and int(m.group(1)) != int(q):
                reasons.append('fact_conflict_quota')
    # 引用校验：对客文档URL必须∈冻结锚点集（防弱模型编造文档）
    for mm in _LINK_RE.finditer(t):
        u = mm.group(0)
        if _link_allowed(u) and (u not in CITABLE or (anchors is not None and u not in anchors)):
            reasons.append('fabricated_citation')
            break
    return reasons, chk


_ASSERTED = re.compile(r'(?:已(?:经)?(?:核查|核实|排查|确认|查到)|经(?:查询|核实|检查)).{0,18}(?:未见|排除|不存在|显示|发现|正常|欠费|状态为)|未见|未发现')
_OBSERVATIONS = ((r'欠费|余额',{'available_num'}),(r'证书|HTTPS',{'cert_status'}),(r'配额|额度',{'refresh_url_quota'}),(r'资源包|抵扣',{'package_total_count'}),(r'域名状态|停服|停用',{'domain_status'}),(r'加速区域',{'scope'}))

def unsupported_observation(draft, fields):
    # Fallback has no write/installation/transfer authority. One successful read is not evidence for another.
    if re.search(r'(?:已经|已为[你您]|已替[你您]|本次已)(?:转交|安装成功|调整完成|恢复服务|部署成功|提交申请)',draft):return True
    for sentence in re.split(r'[。；;\n]',draft):
        if not _ASSERTED.search(sentence):continue
        related=[keys for words,keys in _OBSERVATIONS if re.search(words,sentence,re.I)]
        if not fields or not related or any(not set(fields)&keys for keys in related):return True
    return False

def validate(draft, action_class='guide-only', facts=None, anchors=None, facts_are_customer=False):
    """出口校验。返回{ok,answer,guardrails,reason}；ok=False时answer=None，调用方必须用safe_answer。
    可修复违规（AK明文/非锚点链接）先scrub一次再复检；仍不过→fail-closed。"""
    t = (draft or '').strip()
    reasons, chk = _violations(t, action_class, facts if facts_are_customer else None, anchors)
    if not reasons:
        return {'ok': True, 'answer': t, 'guardrails': chk, 'reason': ''}
    s = G.scrub(t)
    s = _LINK_RE.sub(lambda m: m.group(0) if _link_allowed(m.group(0)) else '', s)
    reasons2, chk2 = _violations(s.strip(), action_class, facts if facts_are_customer else None, anchors)
    if not reasons2:
        return {'ok': True, 'answer': s.strip(), 'guardrails': chk2, 'reason': 'scrubbed'}
    return {'ok': False, 'answer': None, 'guardrails': chk, 'reason': ';'.join(reasons)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--validate', action='store_true', help='stdin读draft，输出校验结果JSON')
    ap.add_argument('--action-class', default='guide-only')
    ap.add_argument('--emit-prompt', action='store_true')
    ap.add_argument('--session')
    ap.add_argument('--question')
    ap.add_argument('--domain')
    a = ap.parse_args()
    if a.validate:
        import _session as S
        sc=S.scope(a.session); context=S.get('validation',sc) if sc else None
        if not context or not context.get('fallback'):
            print(json.dumps({'ok':False,'answer':None,'reason':'no-current-fallback-context'}));return
        draft=sys.stdin.read()
        out=validate(draft,a.action_class,facts=context.get('facts'),anchors=context.get('anchors') or [],facts_are_customer=True)
        if unsupported_observation(draft,context.get('observed') or []):
            out={'ok':False,'answer':None,'reason':'unsupported_observation'}
        if not out['ok']:out['answer']=context['safe']
        print(json.dumps(out,ensure_ascii=False))
    elif a.emit_prompt:
        import diagnose as D
        out = D.run(a.question, a.domain or D.extract_domain(a.question))
        if out['mode'] != 'llm-fallback':
            print(json.dumps({'mode': 'code', 'answer': out['answer']}, ensure_ascii=False))
        else:
            print(json.dumps(out['fallback']['prompt'], ensure_ascii=False))
    else:
        ap.error('--validate or --emit-prompt required')


if __name__ == '__main__':
    main()
