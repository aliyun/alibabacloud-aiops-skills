"""Determine the customer's requested outcome, not just the topic they mentioned.

No I/O, model, keyword weights, live account assumptions or customer text persistence.
Only registered distinctions take this path; other questions retain their existing flow.
"""
import re
import unicodedata
from dataclasses import dataclass
import _outcomes as O
import customer_report as CR
from _turn_input import interpret


@dataclass(frozen=True)
class Decision:
    goals: tuple = ()
    family: str = ''
    question: str = ''
    # A clarification can narrow an alternative without guessing it from a previous answer.
    @property
    def status(self):
        return 'necessary_clarification' if self.question else 'matched'


FAMILIES = {
    'data-choice': '你想下载的是每次资源访问的记录、按 URL 汇总的用量，还是费用账单明细？',
    'docs-logs': '你要找调用 CDN 的接口文档，还是要获取某个域名的访问日志？',
    'addresses': '你要查的是源站收到请求时看到的 CDN 回源节点 IP，还是用户访问加速域名时连到的边缘节点 IP？',
    'cache-cost': '你想确认资源有没有被节点缓存，还是想知道访问它会不会产生 CDN 费用？',
}
GOALS = {
    # id: family, parent scenario, area, customer-facing goal, target
    'api-doc': ('docs-logs','使用咨询','consult-compliance-log','寻找调用接口的文档','CDN OpenAPI'),
    'access-log': ('docs-logs','API日志','consult-compliance-log','获取访问日志','加速域名的访问记录'),
    'origin-egress': ('addresses','回源','access-diagnosis','查询回源节点地址','源站看到的 CDN 回源节点'),
    'edge-peer': ('addresses','API日志','consult-compliance-log','查询接入节点地址','用户连接的 CDN 边缘节点'),
    'node-range': ('addresses','API日志','consult-compliance-log','确认加速节点地址范围','指定域名和方向的 CDN 节点集合'),
    'service-owner': ('addresses','域名接入','domain-cert-config','辨认服务提供方','域名接入服务商或 IP 网络运营商'),
    'cache-rule': ('cache-cost','缓存与刷新','access-diagnosis','理解或验证缓存规则','CDN 节点缓存'),
    'cache-cost': ('cache-cost','计费流量','billing-quota','判断缓存设置的计费后果','经 CDN 交付的流量'),
}

GOALS.update(O.GOALS)

def has(pattern, text):
    return re.search(pattern, text, re.I) is not None

API=r'(?<![a-z])api(?![a-z])|openapi|接口'
LOG=r'访问日志|离线日志|实时日志|日志|access logs?|offline logs?'
DOC=r'文档|示例|参考|手册|有哪些接口|接口列表|接口入口|怎么调(?:用)?|如何调用|怎么用|documentation|api reference|api docs?'
READ_LOG=r'(?:查|看|取|找|下载|导出|拉取|检索|推送|获取|download|retrieve|export|fetch).{0,22}(?:日志|logs?)|(?:日志|logs?).{0,20}(?:怎么查|在哪|入口|下载|导出|哪里|获取|download|export)'
IP=r'(?<![a-z])(?:ip(?:v[46])?|vip)(?![a-z])|节点地址|地址段|网段|地址列表|节点的?地址'
ORIGIN=r'回源|源站(?:看到|收到|防火墙|白名单|日志|放行|侧)|origin[- ]facing|origin firewall|requests? (?:to|at) (?:the |my )?origin'
EDGE=r'边缘|加速节点|接入节点|浏览器.{0,12}(?:连接|连到|访问)|客户端.{0,12}(?:连到|连接|访问节点)|edge (?:node|ip|address)|(?:domain|域名).{0,5}vip'
CACHE=r'缓存|cache[ds]?|caching|\bttl\b|\bhit\b|\bmiss\b'
COST=r'计费|扣费|费用|收费|算钱|计入.*流量|收流量费|算.{0,6}流量|(?:还|会|是否|产生).{0,8}(?:下行)?流量|traffic charges?|bill(?:ed|ing)?|charged|cost'
MECH=r'机制|原理|命中|保存|存储|复用|生效|有效期|多久|过期|ttl|缓存规则|怎么缓存|如何缓存|cache hit|stored|how.{0,10}cach'
ASK_ADDR=r'查|取|找|看|哪些|哪[个里些]|什么|哪里|列表|怎么|如何|是[啥什么]|获取|放行|白名单|query|look up|which|what|allowlist|find|list|VIP\s*地址'
CACHE_CONFIG=r'(?:帮我|请你|替我|现在就).{0,10}(?:设置|配置|修改|关闭|开启|添加|删除)'
INCIDENT=r'(?:返回|报错|报|出现)\s*[45]\d\d|无法访问|打不开|大量超时|没生效|不生效|不对|不准确|失败|异常|排查|timeout|failed|error\s*[45]\d\d'

def _active_part(text):
    text=interpret(text)[0].strip().lower()
    # Domain/path names such as logs.example or /api-docs are not requests.
    text=re.sub(r'https?://[^\s，。；！？、]+|(?<![a-z0-9.])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s，。；！？、]*)?', ' [目标] ',text,flags=re.I|re.ASCII)
    text=re.sub(r'(?:我)?(?:不是(?:想|要)?(?:查|问|看|找)?|不(?:想|需要|用)(?:查|问|看|找)).{0,65}?(?:而是|只是想|只想|想问的是|想查的是|我想[问查]|我要[问查]|[,，;；]\s*(?:(?:我)?(?:想|要|请)))', '',text)
    text=re.sub(r'(?:不是(?:想|要)?(?:查|问|看|找)|不(?:想|需要|用)(?:查|问|看|找))[^,，。;；!?！？]*',' ',text)
    text=re.sub(r'(?:不要|不必|别|不)(?:再)?(?:查|问|看|找)(?!到)[^,，。;；!?！？]*', ' ', text)
    return text.strip()

def _doc_requested(s):
    # A mention of an API and a distant example/quoted reference is not a request for documentation.
    for clause in re.split(r'[。！？!?，,；;\n]|但是|然而',s):
        if not has(API,clause):continue
        if has(r'文档|手册|接口列表|接口入口|有哪些接口|documentation|api reference|api docs?',clause):
            if has(r'(?:根据|按照|参照|参考|看过|看了|文档写|文档说|文档显示|according to)',clause) and not has(r'哪里|哪份|请给|求|有没有|哪一份|where',clause):continue
            if has(r'找|哪里|在哪|哪份|哪[些个]|给|发|提供|求|想要|需要|有没有|有.*[吗么]|查看|想看|看看|where|how|show|need|looking for',clause) or len(clause.strip())<=12:return True
        if has(r'(?:给|发|提供|求|想要|有没有|需要).{0,24}(?:接口|api).{0,12}(?:调用|代码|请求|参数)?示例|(?:api|接口).{0,10}(?:如何调用|怎么调用|调用示例在哪)|how (?:do|can) i call.{0,18}api',clause):return True
    return False

def _one(s, prior=''):
    api,logs,doc=has(API,s),has(LOG,s),has(DOC,s)
    cache,charge=has(CACHE,s),has(COST,s)
    origin,edge,ip=has(ORIGIN,s),has(EDGE,s),has(IP,s)
    if prior=='data-choice' and has(r'访问记录|请求记录|访问明细|日志',s):return Decision(('access-records',))
    if prior=='data-choice' and has(r'排名|热门|汇总|报表',s):return Decision(('usage-ranking',))
    if re.fullmatch(r'(?:请|我想|想要|想|麻烦|帮我|需要|怎么|如何|在哪|查一下|下载|导出|看|查|cdn|数据|的|一下|\s)*(?:明细)(?:下载|导出|怎么查|在哪看|呢|[？?。!！ ])*',s,re.I):return Decision(family='data-choice',question=FAMILIES['data-choice'])
    outcome=O.recognize(s)
    if outcome:return Decision((outcome,))
    if has(r'转人工|人工客服|配额|提额|限额|被刷|盗刷|异常流量|源站真实\s*ip',s) or has(CACHE_CONFIG,s):return None
    # A feared exposure or a requested redirect is a constraint/goal, not a request to look up node addresses.
    if has(r'(?:害怕|担心|不想|不要|避免|防止|怕).{0,12}(?:暴露|泄露|公开|被发现).{0,8}(?:ip|地址|源站|真实)',s):return None
    if has(r'跳转|重定向|redirect',s) and not has(r'(?:查|看|哪些|什么|获取).{0,12}(?:ip|地址|节点)',s):return None
    if has(r'(?:本月|上月|昨天|我的账单|我的订单|账单明细|扣费明细|扣了|扣款|多收|重复扣|多少钱|实际用量)',s) and charge and not logs:return None
    # L2 egress, a visitor's peer and a visitor's original address are different objects.
    if has(r'真实客户端|客户[端]?(?:真实|实际)\s*ip|访客(?:真实|实际)\s*ip|real client ip',s):return None
    provider=has(r'服务(?:提供)?商|服务提供方|运营商|carrier|service provider',s)
    if ip and provider and not has(INCIDENT,s):
        address_goal='origin-egress' if origin and not edge else 'edge-peer' if edge and not origin else 'node-range'
        return Decision((address_goal,'service-owner'))
    if ip and (origin or edge or prior=='addresses'):
        if has(r'客户端(?:真实)?\s*ip|访客(?:真实)?\s*ip|真实客户端|client.?s? real ip',s) and not edge:return None
        if has(INCIDENT,s) and not has(r'白名单|放行',s):return None
        if origin and edge:
            if has(r'区别|分别|有什么不同|比较|difference|compare',s):return Decision(('origin-egress','edge-peer'))
            return Decision(family='addresses',question=FAMILIES['addresses'])
        if (origin or edge) and (has(ASK_ADDR,s) or prior=='addresses' or len(s)<22):return Decision(('origin-egress' if origin else 'edge-peer',))
    if prior=='addresses' and len(s)<23:
        if has(r'回源|源站|\bl2\b',s):return Decision(('origin-egress',))
        if has(r'边缘|用户访问|接入节点|\bl1\b',s):return Decision(('edge-peer',))
    if ip and not has(INCIDENT,s) and has(r'节点|cdn|VIP|node',s) and not (origin or edge) and not has(r'屏蔽|黑名单|禁止|鉴权|封禁|劫持|解析失败|占用|归属',s):return Decision(family='addresses',question=FAMILIES['addresses'])
    # The channel (API) does not replace the requested deliverable (the access log).
    if logs and has(r'缺失|缺段|少了|查不到|查询不到|不全|没有生成|未生成|空文件',s):return None
    if logs and (has(READ_LOG,s) or (api and doc) or prior=='docs-logs'):
        if has(INCIDENT,s) and not has(r'下载|导出|获取|拉取|download|export',s):return None
        return Decision(('access-log',))
    if api and _doc_requested(s) and not has(r'源站接口|业务接口|后端接口|我的接口|自家接口',s):return Decision(('api-doc',))
    if prior=='docs-logs' and (doc or re.fullmatch(r'(?:cdn\s*)?(?:api|接口)[。.!！ ]*',s)):return Decision(('api-doc',))
    if cache or prior=='cache-cost':
        if charge:
            if has(r'(?:回源流量|回源带宽).{0,10}(?:怎么收费|单价|多少钱)|缓存(?:存储)?(?:费|价格)',s):return None
            return Decision(('cache-cost',))
        if has(INCIDENT,s) or has(r'刷新|预热|清除|清理|purge|preload',s):return None
        if has(MECH,s):return Decision(('cache-rule',))
    for family,pat in [('docs-logs',r'(?:cdn\s*)?(?:api|接口|日志)(?:呢|问题)?'),('cache-cost',r'(?:cdn\s*)?缓存(?:问题|呢)?')]:
        if re.fullmatch(pat+r'[？?。.!！ ]*',s,re.I):return Decision(family=family,question=FAMILIES[family])
    return None

def recognize(text, prior=''):
    current=_active_part(text)
    # Only an explicit second request becomes a second goal; background clauses stay attached.
    parts=[s.strip(' ,，。;；') for s in re.split(r'(?:另外|另一个问题|同时(?:还)?想|还想(?:问|知道|查)?|还要(?:问|查)|并且想|以及(?=(?:怎么|如何|是否))|\balso\b)',current) if s.strip(' ,，。;；')]
    if has(r'\b(?:ecs|oss|rds|waf|slb|dcdn|esa)\b',current) and O.recognize(current)!='console-entry' and not has(r'(?<![a-z])cdn(?![a-z])|加速域名',current):return None
    if not parts:return None
    # A cited manual or an illustrative request in a fault report is context, not its goal.
    if has(r'(?:接口|api).{0,30}(?:返回|响应|跳转|报错)|(?:重定向|redirect).{0,16}(?:节点|接口|request)',current) and not _doc_requested(current) and not has(r'下载.{0,8}日志|导出.{0,8}日志',current):return None
    if prior in FAMILIES and re.fullmatch(r'(?:这个|那个|对|是的|然后呢|不确定|不知道)[？?。.!！ ]*',current):return Decision(family=prior,question=FAMILIES[prior])
    decisions=[_one(s,prior if len(parts)==1 else '') for s in parts]
    if all(d is None for d in decisions):return None
    if len(parts)>1 and any(d is None or d.question for d in decisions):
        return Decision(family='multiple',question='你提到了不止一项需求；这次希望我先处理哪一项？')
    if len(parts)==1:return decisions[0]
    return Decision(tuple(dict.fromkeys(g for d in decisions for g in d.goals)))

def dispatch(question, state, guidance, domain=None, *, verified_target=None, evidence=None, resume_goal=None):
    prior=state.pop('purpose_clarification','')
    previous=state.pop('outcome_context',None)
    state.pop('awaited_evidence',None)
    d=Decision((resume_goal,)) if resume_goal in GOALS else recognize(question,prior)
    if d is None and previous in GOALS and re.fullmatch(r'(?:那|然后)?(?:下一步(?:呢|怎么办)?|怎么验证|如何验证|哪里核对|怎么确认生效|怎么确认)[。！？? ]*',question.strip()):
        guide=guidance[previous]
        state.update(active_key='purpose:'+previous,active_area=GOALS[previous][2],active_answer=None,outcome_context=previous)
        answer=CR.build(result=CR.polish(guide[0]),
                        action_verify=[CR.polish(guide[2]),CR.polish(guide[3])],
                        next_step='请您按上述步骤操作后核对结果。')
        return {'mode':'code','rule':'purpose:'+previous,'scenario':GOALS[previous][1],'area':GOALS[previous][2],'verdict':'guide-only','facts':{},'guardrails_pass':True,'session':state,'answer':answer,'intent':{'state':'explicit_followup','goals':[{'id':previous,'goal':GOALS[previous][3],'object':GOALS[previous][4]}]}}
    if d is None:return None
    if d.question:
        state['purpose_clarification']=d.family
        # Do not revive an earlier topic after ambiguity or a domain change.
        state.update(active_key=None,active_answer=None,active_area=None)
        ask=CR.polish(d.question)
        followup=ask.split('？')[0]+'？' if '？' in ask else ask
        return {'mode':'code','rule':'purpose:clarify','scenario':'需澄清','verdict':'unverified','area':None,'facts':{},'session':state,
                'answer':CR.build(result='需要先确认您要达成的目的。',
                                  next_step='请您说明希望核查的现象或要完成的操作。',
                                  followup=followup),'guardrails_pass':True,'intent':{'state':d.status,'family':d.family,'goals':[]}}
    keys=d.goals; first=keys[0]; goals=[{'id':k,'goal':GOALS[k][3],'object':GOALS[k][4]} for k in keys]
    if len(keys)==1 and not domain and first in ('access-log','access-records','origin-egress','edge-peer') and has(r'(?:帮我|替我|请你|麻烦).{0,8}(?:查|导出|获取|拉取|取一下)',question):
        # The goal is known. Missing evidence is not an ambiguous intent.
        state.update(active_key='purpose:'+first,active_area=GOALS[first][2],active_answer=None,awaited_evidence=first)
        return {'mode':'code','rule':'purpose:'+first,'scenario':GOALS[first][1],'area':GOALS[first][2],
                'verdict':'unverified','facts':{},'guardrails_pass':True,'session':state,
                'answer':CR.build(result='需要先确认查询对象，才能为您核查该域名的数据。',
                                  next_step='请您提供要查询的完整加速域名。'),
                'intent':{'state':'matched','goals':goals,'missing':'domain'}}
    if len(keys)==1:state['outcome_context']=first
    guides=[guidance[k] for k in keys]
    result='；'.join(CR.polish(g[0]).rstrip('。') for g in guides)+'。'
    limits='；'.join(CR.polish(g[1]).rstrip('。') for g in guides)+'。'
    steps=[]
    for k,g in zip(keys,guides):
        prefix=GOALS[k][3]+'：' if len(keys)>1 else ''
        steps.append(prefix+CR.polish(g[2]))
        steps.append(prefix+CR.polish(g[3]))
    note=O.account_note(keys,verified_target,evidence)
    # account_note 只返回布尔观测或固定安全句，不含原始 CNAME/记录值；此处仅去掉统一首行标签并润色透传。
    if isinstance(note,str) and note.startswith('诊断结果：'):note=note[len('诊断结果：'):]
    finding=CR.polish(note) if note else None
    out=CR.build(result=result,finding=finding,action_verify=steps,limits=limits,
                 next_step='请您按上述说明操作或核对；如仍有疑问，请补充具体现象。')
    from _guardrails import check_draft
    if not out or not check_draft(out,'guide-only')['pass']:return None
    # Do not repeat a previous fixed answer when a customer supplies a new goal.
    state.update(active_key='purpose:'+first,active_area=GOALS[first][2],active_answer=None)
    return {'mode':'code','rule':'purpose:'+first,'scenario':GOALS[first][1],'area':GOALS[first][2],'verdict':'guide-only','facts':{},'guardrails_pass':True,'session':state,'answer':out,'intent':{'state':d.status,'goals':goals}}

def request_kind(text):
    """Cross-scenario request mode; no inferred diagnosis or write permission."""
    s=_active_part(text)
    if has(r'不允许|拒绝|不同意|不要(?:再)?(?:执行|停用|删除|启用)',s):return 'decline'
    if has(r'转人工|人工客服|客服电话',s):return 'human_support'
    if has(r'配额|额度|费用|账单|证书|配置|日志',s) and has(r'我的|我[们的]{0,2}账号|本账号|当前还剩|还剩多少|实际用量|我的账单',s):return 'account_check'
    if has(INCIDENT,s):return 'diagnose'
    if has(r'(?:帮我|替我|请你|请立即).{0,8}(?:修改|部署|停用|启用|设置|删除|开通|切换|绑定)',s):return 'request_change'
    if has(r'([区差]别|怎么选|如何选|对比|比较|difference|compare)',s):return 'compare'
    if has(r'文档|手册|api docs?|documentation',s):return 'documentation'
    if has(r'计费规则|计费方式|收费标准|是什么意思|是什么机制|工作原理|适用条件|是否支持|有何限制|how does|what does',s):return 'explain_rule'
    if has(r'如何(?:查询|获取|配置)|怎么(?:查|配置)|步骤|怎样设置|how (?:do|can) i',s):return 'how_to'
    return 'undetermined'


def general_only(question):
    return request_kind(question) in ('compare','explain_rule','documentation') and not has(r'本账号|我的|我司|我们|本月|上月|昨天|当前.{0,8}(?:配置|账单|用量)|实际|剩余|还剩|失败|异常|报错',question)
