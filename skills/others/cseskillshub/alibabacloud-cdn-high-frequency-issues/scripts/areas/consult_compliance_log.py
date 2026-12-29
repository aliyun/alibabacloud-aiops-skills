"""consult-compliance-log：规则咨询以冻结锚点作答(doc-leg实装,按问题排序)；备案/日志/API 文档腿。统一对客格式。"""
from . import _base as B
import _intel, json, os, re
import customer_report as CR
def _anchors():
    """返回 (anchors, err)。err: None=正常 / 'missing'=文件不存在 / 'parse'=解析失败(显式声明,不静默)。"""
    p=os.path.join(os.path.dirname(__file__),'..','..','references','doc-anchors.json')
    if not os.path.exists(p): return [], 'missing'
    try: return json.load(open(p)).get('anchors',[]), None
    except Exception: return [], 'parse'
def _tokens(q):
    q=(q or '').lower()
    ascii_t=set(re.findall(r'[a-z0-9]+',q))
    cn=set(re.findall(r'[\u4e00-\u9fff]{2,}',q))
    return ascii_t | cn | set(q)
def _rank(anchors, question):
    """按问题与锚点 keywords 的重叠打分；仅取本域锚点；重叠0不引用。"""
    qt=_tokens(question)
    scored=[]
    for a in anchors:
        if a.get('area') not in (None,'consult-compliance-log'): continue
        kws=[k.lower() for k in a.get('keywords',[])]
        score=sum(1 for k in kws if k in (question or '').lower() or k in qt)
        if score>0: scored.append((score,a))
    scored.sort(key=lambda x:-x[0])
    return [a for _,a in scored[:2]]
def run(question=None, anchors=None, **kw):
    intel=_intel.rule_first('consult-compliance-log', question)
    if intel:
        return B.intel_card(intel, attempted=False).split('\n')
    if anchors is None:
        anchors,err=_anchors()
        if err=='parse':
            return CR.build(
                result='目前无法给出可确认的答复。',
                reason='相关产品规则资料暂时不可用，需要进一步核对后才能为您解答。',
                next_step='请您稍后重试，或补充具体问题细节。').split('\n')
    else:
        err=None
    ranked=_rank(anchors, question)
    if ranked:
        refs='；'.join(x.get('url','') for x in ranked if x.get('url'))
        return CR.build(
            result='该问题以官方产品文档说明为准，已为您找到对应说明。',
            reason='以下官方文档与您的问题直接相关：' + refs,
            next_step='请您按文档中的规则核对您的配置；文档未覆盖的部分请补充具体问题。').split('\n')
    return CR.build(
        result='目前没有找到与问题直接对应的官方说明。',
        reason='为避免给您不准确的答复，需要先确认具体场景。',
        next_step='请您补充具体现象或要确认的功能；涉及备案、日志、真实 IP 或接口的问题请说明具体场景。').split('\n')
