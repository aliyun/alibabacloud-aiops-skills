import json,os,re
from _turn_input import interpret
def load_lexicon(sdir):
    with open(os.path.join(sdir,'..','references','trigger-lexicon.json'),encoding='utf-8') as stream: return json.load(stream)['areas']
def _clean(q):
    return interpret(q)[0]
def rank_areas(q,lx):
    q=_clean(q); u=q.upper()
    out=[]
    for a,rows in lx.items():
        ws=[]; mt=[]
        for r in rows:
            t=r['term']
            hit=re.search(r'(?<![A-Z0-9_])'+re.escape(t.upper())+r'(?![A-Z0-9_])',u) if t.isascii() else (t in q)
            if hit: ws.append(r['correct_share']*len(t)); mt.append(t)
        if ws:
            ws.sort(reverse=True)
            out.append((a, ws[0]+0.1*sum(ws[:3]), sum(len(t) for t in mt), mt))
    return sorted(out,key=lambda x:-x[1])
EXTERNAL=[('EXTERNAL-refresh',r'刷新|预热'),('EXTERNAL-traffic',r'盗刷|被刷|流量异常|流量突增|异常流量'),('EXTERNAL-transfer',r'转人工|人工客服|售后电话|客服电话|人工在吗')]
# 预热/刷新提额意图→billing配额代提,不交接external;纯刷新预热操作→external-refresh
QUOTA_RAISE=r'提额|提升配额|提高配额|配额不足|配额不够|配额.*提升|配额.*提高|提升.*配额|提高.*配额|怎么提升|如何提升|限额|条/次|一次\s*\d+\s*条|\d+\s*条.*太|太慢.*条|预热\s*\d+\s*万|刷新\s*\d+\s*万|需要.*\d+\s*万\s*条|\d+\s*万\s*条'
def external_signal(q):
    import re as _re
    q=_clean(q)
    out=[]
    for e,p in EXTERNAL:
        if _re.search(p,q):
            if e=='EXTERNAL-refresh' and (_re.search(QUOTA_RAISE,q) or _re.search(r'刷新.{0,9}(?:校验|验证|解析|配置状态)|(?:校验|验证|CNAME).{0,7}状态.{0,6}刷新',q,_re.I)): continue
            out.append(e)
    return out
PRI=[('billing-quota',r'资源包|流量包|抵扣|账单|扣费|计费|配额|退订|退款|费用|价格|续费|封顶|resource package|deduct|billing|quota|refund|bill|提额|提升配额|提高配额|限额|条/次|预热.*万|刷新.*万'),
 ('domain-cert-config',r'证书|SSL|HTTPS|占用|绑定|解绑|接入|添加域名|CNAME|鉴权|防盗链|referer|certificate|cert|already taken|domain.*bound|黑名单|白名单|(?<![没未不])停用|(?<![没未不])启用|地域|区域|只允许|仅允许|访问控制|只.*访问'),
 ('consult-compliance-log',r'备案|违规|封禁|解封|日志|监控|API|真实IP|真实.*IP|客户端.*IP|获取.*IP|选型|区别|ESA|DCDN|ICP|filing|log|real.*IP|websocket'),
 ('access-diagnosis',r'打不开|无法访问|访问不了|403|404|502|504|5xx|回源|源站|慢|卡顿|超时|状态码|跳转|unreachable|not reachable|slow|origin')]
def priority_route(q):
    import re as _re
    q=_clean(q)
    for a,p in PRI:
        if _re.search(p,q,_re.I): return a
    return None


GREET_TOKENS={'人工','转人工','人工客服','人工服务','客服','你好','您好','在吗','hi','hello','投诉','还在吗','请问','有人吗'}
def is_greeting(q):
    """无效首句(问候/纯转人工,含标点语气词组合)判定;取有效真实提问作路由输入。"""
    import re as _r
    x=_r.sub(r'[\s，。！？!?~～、,.：:]+','',(q or '').strip().lower())
    if not x: return True
    if x in GREET_TOKENS: return True
    if _r.fullmatch(r'(你好|您好|hi|hello)(还在吗|在吗|请问|有人吗)*', x): return True
    return False


def load_scenario_rules(sdir):
    import json, os
    with open(os.path.join(sdir,'..','references','scenario-rules.json'),encoding='utf-8') as stream: _d=json.load(stream)
    return _d.get('sub_scenarios') or _d.get('scenarios')


def rank_scenario(q, sdir):
    import re
    q=_clean(q)
    sc = load_scenario_rules(sdir)
    best = None; bestn = 0
    for name, d in sc.items():
        n = sum(1 for p in d.get('patterns', []) if re.search(p, q or '', re.I))
        if n > bestn:
            bestn = n; best = name
    return best


def load_sub(sdir):
    import json, os
    return load_scenario_rules(sdir)


ASK_SIGNAL=r'如何|怎么|怎样|是否|能不能|可以吗|有没有|什么|哪|为何|为什么|区别|对比|了解|咨询|请问|步骤|方法|支持|规则|意思|吗|呢|？|\?|帮我|我要|我想|需要|查|看|获取|下载|导出|设置|配置|修改|开启|关闭|添加|删除|绑定|解绑|迁移|换|购买|开通|提额|申请|限制|禁止|屏蔽|放行|允许'
INCIDENT_SIGNAL=r'打不开|无法|不能|失败|异常|报错|错误|超时|慢|卡|延迟|迟缓|缓慢|耗时|丢包|抖动|中断|挂了|不通|被拒|拒绝|告警|报警|超限|超额|耗尽|用完|不足|不生效|未生效|没生效|待配置|待验证|不一致|不一样|差异|对不上|缺失|缺段|少了|空文件|未生成|没有了|不见|找不到|灰色|变回|还原|回滚|恢复原|被停|下线|盗刷|被刷|滥用|恶意|攻击|突增|过期|到期|不匹配|白屏|占用|已被|冲突|封禁|拦截|违规|整改|timeout|latency|slow|error|failed|miss|\b[345]\d\d\b'
CONSULT_PARENTS={'使用咨询','商务与合同'}
def _eligible(d,q,nmatch=0):
    """A topic noun alone is not an intent: require an object anchor plus a real ask or symptom.

    Two distinct signals also qualify, so symptom phrasing variants (例如"一直没有生效")
    are not rejected just because a hand-listed synonym is missing.
    A consultation scene additionally requires an ask: an incident-only report is a fault,
    not a question about product capability.
    """
    import re
    q=q or ''
    for p in d.get('excludes') or []:
        if re.search(p,q,re.I):return False
    req=d.get('requires')
    if req and not any(re.search(p,q,re.I) for p in req):return False
    ask=bool(re.search(ASK_SIGNAL,q,re.I))
    if d.get('parent') in CONSULT_PARENTS and not ask:return False
    if nmatch>=2:return True
    return ask or bool(re.search(INCIDENT_SIGNAL,q,re.I))
def rank_sub(q, sdir, slots=None):
    """多信号意图路由: 子场景模式+槽位+错误码加权; 消歧决策树。"""
    import re
    q=_clean(q)
    subs = load_sub(sdir)
    slots = slots or {}
    scores = []
    for name, d in subs.items():
        # Object anchors are signals too; deduplicated so an anchor is never counted twice.
        pats = list(dict.fromkeys(list(d['patterns']) + list(d.get('requires') or [])))
        matched = sum(1 for p in pats if re.search(p, q or '', re.I))
        if not _eligible(d, q, matched): continue
        n = 2 * matched
        if slots.get('status_code') and re.search(r'504|502|522', q or '') and name in ('源站不可达5xx',):
            n += 3
        if slots.get('status_code') and re.search(r'403', q or '') and name in ('备案接入拦截', 'Referer防盗链', 'IPACL区域封禁', 'URL鉴权签名'):
            n += 2
        if n:
            scores.append((n, name, d['owner']))
    scores.sort(key=lambda t: (-t[0], 0 if t[2].startswith('core:') else 1))
    if re.search(r'打不开|无法访问|访问不了|不能正常访问|无法显示|无法打开|无法使用|不可用', q or '', re.I) and not re.search(r'(?:回源|源站).{0,12}(?:配置|协议|端口|Host|设置|修改|怎么配|如何配)', q or '', re.I):
        lead = [x for x in scores if x[1] == '通用访问待探针']
        if lead: scores = lead + [x for x in scores if x[1] != '通用访问待探针']
    if re.search(r'拦截|防护|封禁|(?:怎么|如何|能不能|可以).{0,12}(?:限制|禁止).{0,10}(?:访问|国外|境外|海外)', q or '', re.I):
        lead = [x for x in scores if x[1] in ('访问控制能力咨询', 'IPACL区域封禁')]
        if lead: scores = lead + [x for x in scores if x[1] not in ('访问控制能力咨询', 'IPACL区域封禁')]
    # The requested outcome outranks a constraint the customer mentions while asking for it.
    if re.search(r'(?:如何|怎么|怎样|能不能|可以|帮我|我要|我想|让他|让它).{0,26}(?:跳转|重定向)|(?:跳转|重定向).{0,12}(?:到|至|www)', q or '', re.I):
        lead = [x for x in scores if x[1] == '域名跳转与重定向']
        if lead: scores = lead + [x for x in scores if x[1] != '域名跳转与重定向']
    # 消歧决策树: 刷新/预热词优先external交接; 状态码5xx优先回源; 403按鉴权/备案分支
    if re.search(r'刷新|预热|purge|preload', q or '', re.I) and not re.search(r'配额|提额|次数|账单|扣费|抵扣', q or '', re.I):
        for n, name, ow in scores:
            if ow.startswith('external:alibabacloud-cdn-refresh'):
                return [(n, name, ow)] + [x for x in scores if x[1] != name]
    return scores
