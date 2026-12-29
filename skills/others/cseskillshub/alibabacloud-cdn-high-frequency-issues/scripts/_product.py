"""Identify which product the customer is actually asking about before any CDN diagnosis.

Deterministic, no I/O and no model. A product name mentioned as context is not the object of
the request; only a product that owns the requested outcome takes this path. CDN keeps its
own flow when it is the object, and a mixed request is split instead of being swallowed.
"""
import re
import customer_report as CR

CDN_OBJECT = r'(?<![a-z])cdn(?![a-z])|加速域名|内容分发|刷新|预热|缓存|回源|防盗链|cname'
OTHER = {
    'ECS': r'(?<![a-z])ecs(?![a-z])|云服务器',
    'RDS': r'(?<![a-z])rds(?![a-z])|云数据库',
    'OSS': r'(?<![a-z])oss(?![a-z])|对象存储|bucket',
    'DNS': r'云解析|(?<![a-z])dns(?![a-z])',
    'ESA': r'(?<![a-z])esa(?![a-z])|边缘安全加速',
    'DCDN': r'(?<![a-z])dcdn(?![a-z])|全站加速',
    'WAF': r'(?<![a-z])waf(?![a-z])|web\s*应用防火墙',
    'CAS': r'证书服务|数字证书管理',
}
# An abbreviation or a bare product name without an object is ambiguous, not a CDN question.
AMBIGUOUS = {
    'es': '你说的 ES 指边缘安全加速 ESA、CDN 边缘脚本 EdgeScript，还是检索服务 Elasticsearch？',
    'dns': '你说的 DNS 用量多，指云解析 DNS 的解析请求量，还是网站/CDN 的访问流量？',
    'oss': '你的 OSS 问题是要核对 OSS 计费与异常流量费用，还是要配置 CDN 加速 OSS？',
}
OWN_ACTION = r'续费|到期|账单|退订|退款|实例|重启|扩容|备案服务码|资源包|工单'
LABEL = {'ECS': '云服务器 ECS', 'RDS': '云数据库 RDS', 'OSS': '对象存储 OSS', 'DNS': '云解析 DNS',
         'ESA': '边缘安全加速 ESA', 'DCDN': '全站加速 DCDN', 'WAF': 'Web 应用防火墙 WAF', 'CAS': '数字证书管理服务'}
NEXT = {
    'ECS': '请在 ECS 控制台核对实例到期时间与续费订单；续费与账单问题由 ECS 侧处理',
    'RDS': '请在 RDS 控制台核对实例状态与账单；该问题由 RDS 侧处理',
    'OSS': '请在 OSS 控制台核对 Bucket 权限、用量与账单计费项；OSS 存储与外网流出费用由 OSS 侧计费',
    'DNS': '请在云解析 DNS 控制台核对解析请求量与解析记录；解析量计费由云解析侧处理',
    'ESA': '请在 ESA 控制台核对该资源包实例、抵扣记录与账单；ESA 资源包规则与 CDN 资源包不同，退订走费用与成本自助退订入口',
    'DCDN': '请在全站加速 DCDN 控制台核对域名与配置；DCDN 与 CDN 是不同产品与控制台入口',
    'WAF': '请在 WAF 控制台核对防护对象与规则；应用层防护由 WAF 侧承载',
    'CAS': '请在数字证书管理服务核对证书实例与有效期；证书签发与续期由证书服务侧处理',
}


def _hits(text):
    return [k for k, p in OTHER.items() if re.search(p, text, re.I)]


def recognize(question):
    """Return (kind, payload). kind in none/ambiguous/other/mixed/dcdn-fault."""
    q = (question or '').strip()
    low = q.lower()
    cdn = bool(re.search(CDN_OBJECT, low))
    others = _hits(q)
    # A bare abbreviation with no product qualifier is ambiguous.
    if not cdn and not others:
        for tok, ask in AMBIGUOUS.items():
            if re.fullmatch(r'(?:请问|咨询一下|我想问)?\s*' + tok + r'(?:实现|做|的)?[^。？?]{0,24}[。？?]?', low.strip()):
                return 'ambiguous', ask
        if re.search(r'(?<![a-z])es(?![a-z])', low) and not re.search(r'(?<![a-z])esa(?![a-z])', low):
            return 'ambiguous', AMBIGUOUS['es']
    # DNS usage wording without a 云解析 qualifier is ambiguous between DNS queries and site traffic.
    if others == ['DNS'] and not cdn and not re.search(r'云解析|解析记录|解析请求', q) and re.search(r'用量|用得多|用的比较多|请求量|是否正常|核查', q):
        return 'ambiguous', AMBIGUOUS['dns']
    if not others:
        return 'none', None
    # A bare product token with no requested outcome is ambiguous; do not assert a boundary.
    if not cdn and len(others) == 1 and re.fullmatch(r'(?:请问|咨询|我想问|了解)?\s*(?:' + OTHER[others[0]] + r')\s*[。？?！!]*', q.strip(), re.I):
        return 'ambiguous', '你要咨询' + LABEL[others[0]] + '的哪一类问题？请说明具体现象或要完成的操作。'
    # An already-registered CDN outcome (例如 DCDN 控制台入口) owns the request; do not override it.
    import _outcomes as O
    if O.recognize(q):
        return 'none', None
    # DCDN owns a fault report of its own acceleration: keep DCDN scope, do not run CDN playbooks.
    if 'DCDN' in others and not cdn and re.search(r'盗刷|被刷|恶意|攻击|滥用|盗用|异常流量|流量异常|安全', q):
        return 'none', None
    if 'DCDN' in others and not cdn and re.search(r'慢|卡顿|延迟|打不开|无法访问|访问不了|报错|排查', q):
        return 'dcdn-fault', None
    if cdn:
        # Only a request that belongs to the other product makes this a mixed request.
        # A product named as the origin, target or desired capability of a CDN action stays in CDN flow.
        own = [k for k in others if re.search(OWN_ACTION, q) and re.search(OTHER[k], q, re.I)]
        return ('mixed', own) if own else ('none', None)
    if len(others) == 1 and re.search(r'相关问题|什么问题|怎么处理|如何处理|怎么办', q) and others[0] in ('OSS', 'DNS', 'ECS', 'RDS'):
        return 'ambiguous', AMBIGUOUS.get(others[0].lower(), NEXT[others[0]])
    return 'other', others


def answer(kind, payload, question):
    if kind == 'ambiguous':
        ask = CR.polish(payload)
        followup = ask.split('？')[0] + '？' if '？' in ask else ask
        return {'mode': 'code', 'rule': 'product-clarify', 'verdict': 'unverified', 'scenario': '需澄清',
                'answer': CR.build(result='需要先确认您要咨询的产品或问题。',
                                   next_step='请您说明具体现象或要完成的操作。',
                                   followup=followup),
                'intent': {'state': 'necessary_clarification', 'goals': []}}
    if kind == 'dcdn-fault':
        return {'mode': 'code', 'rule': 'product-dcdn-scope', 'verdict': 'unverified', 'scenario': '访问慢',
                'answer': CR.build(
                    result='您使用的是全站加速 DCDN，与 CDN 是不同产品，需按 DCDN 口径排查。',
                    reason='两款产品的控制台入口与排查方式不同，按对应产品核查才能定位问题。',
                    action_verify=['在全站加速 DCDN 控制台核对域名状态与缓存配置',
                                   '用同一 URL 在不同地域复测，对比访问表现'],
                    next_step='请您在 DCDN 控制台按上述入口核对并复测。',
                    followup='为便于区分边缘节点、回源、缓存命中与源站响应，请问您能否提供出现慢的完整 URL、发生时间、客户端地域与运营商？'),
                'intent': {'state': 'necessary_clarification', 'goals': []}}
    if kind == 'other':
        names = '、'.join(LABEL[k] for k in payload)
        return {'mode': 'code', 'rule': 'product-boundary', 'verdict': 'guide-only', 'scenario': '使用咨询',
                'answer': CR.build(
                    result='您的诉求对象是' + names + '，不属于 CDN 加速配置，需按对应产品处理。',
                    action_verify=[CR.polish(NEXT[k]) for k in payload],
                    next_step='请您在对应产品控制台按上述入口核对后反馈结果。',
                    followup='如同时涉及 CDN 加速域名，请问您能否补充具体加速域名与现象？'),
                'intent': {'state': 'matched', 'goals': []}}
    if kind == 'mixed':
        names = '、'.join(LABEL[k] for k in payload)
        return {'mode': 'code', 'rule': 'product-mixed', 'verdict': 'guide-only', 'scenario': None,
                'answer': CR.build(
                    result='您的问题包含两部分：' + names + '侧与 CDN 侧，需要分开处理。',
                    action_verify=[CR.polish(NEXT[k]) for k in payload],
                    next_step='请您按对应产品入口分别核对，并补充 CDN 加速域名与具体现象。',
                    followup='请问您能否补充 CDN 加速域名与具体现象，以便我们按 CDN 口径继续核查？'),
                'intent': {'state': 'matched', 'goals': []}}
    return None


def boundary_note(payload):
    """混合诉求追加到 CDN 答复末尾的对客边界句（补充句，无旧「另一产品：」头）。"""
    names = '、'.join(LABEL[k] for k in payload)
    return '您的问题还涉及' + names + '：' + CR.join_steps([NEXT[k] for k in payload])
