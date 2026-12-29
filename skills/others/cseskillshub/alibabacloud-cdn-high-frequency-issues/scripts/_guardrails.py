"""共享契约：凭证 fail-closed / 权限拒绝扫描 / 答案净化 / 动作类别。"""
CREDENTIAL_FAIL_CLOSED = 'CREDENTIAL-FAIL-CLOSED:'
def is_policy_denial(out):
    return any(k in (out or '') for k in ('NoPermission:', 'Forbidden.RAM', 'ImplicitDeny'))
import re as _re
import _output_tokens
_AK_RE = _re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{4,}(?![A-Za-z0-9])')
_STS_RE = _re.compile(r'(?<![A-Za-z0-9])STS\.[A-Za-z0-9]{16,}')
_SECRET_ASSIGN_RE = _re.compile(
    r'(?i)((?:access[_-]?key[_-]?secret|secret[_-]?access[_-]?key|accesskeysecret|'
    r'accesskeyid|security[_-]?token|sessiontoken)\s*[:=]\s*)([A-Za-z0-9/+=]{8,})')
_PEM_RE = _re.compile(
    r'-----BEGIN [A-Z0-9 ]*-----[\s\S]*?-----END [A-Z0-9 ]*-----'
    r'|-----BEGIN [A-Z0-9 ]*-----')


def scrub(text):
    s = text or ''
    s = _SECRET_ASSIGN_RE.sub(lambda m: m.group(1) + '[redacted]', s)
    s = _PEM_RE.sub('[redacted]', s)
    s = _STS_RE.sub('[redacted]', s)
    return _AK_RE.sub('[ak-redacted]', s)


def detect_known_slots(text):
    """CJK 安全边界：中文紧贴 ID/域名/状态码/时间 均识别；已提供不追问。"""
    t = text or ''
    slots = {}
    if _re.search(r'(?:[\u4e00-\u9fff]|^)([a-z0-9][a-z0-9.-]+\.[a-z]{2,})', t): slots['domain'] = True
    if _re.search(r'(?:[\u4e00-\u9fff]|^)m-[0-9a-z]{8,}', t): slots['image_id'] = True
    if _re.search(r'(?:[\u4e00-\u9fff]|^)[idms]-[0-9a-z]{8,}', t): slots['instance_id'] = True
    if _re.search(r'(?:[\u4e00-\u9fff]|^)d-[0-9a-z]{8,}', t): slots['disk_id'] = True
    if _re.search(r'https?://\S+', t): slots['url'] = True
    if _re.search(r'(?:[\u4e00-\u9fff]|^)(403|404|502|504|5\d\d)', t): slots['status_code'] = True
    if _re.search(r'\d{4}-\d{2}-\d{2}|\d{1,2}[:：]\d{2}|今天|昨天|刚才', t): slots['time'] = True
    if _re.search(r'北京|杭州|上海|深圳|cn-[a-z]+', t): slots['region'] = True
    from _turn_input import interpret
    _,given,_=interpret(text)
    if 'U' in given: slots['url']=True
    if 'H' in given: slots['domain']=True
    if 'A' in given: slots['attachment']=True
    return slots

# --- 强制净化层：整条对客消息 leak/offer 检查，文字条款的代码强制 ---
INTERNAL_TOKENS = _output_tokens.INTERNAL_TOKENS
GUIDE_ONLY_OFFER = ('我可以现在逐个走控制台退订','确认后我代','我来代退','我帮你退订','授权后我代','确认仍要退','我逐条走','代提','我直接部署并回读')
def leak_check(text):
    t=text or ''; hits=_output_tokens.find_internal_hits(t, allow_setup_command=True)
    # 「操作记录」仅当作为agent内部日志段头时违规；客户控制台操作记录(如查他人停用痕迹)是合法指引
    if _re.search(r'(?:^|\n)\s*(?:操作记录|操作日志|内部视角|内部日志)\s*[:：]', t) or '内部操作记录' in t:
        hits.append('操作记录(internal-header)')
    if _SECRET_ASSIGN_RE.search(t):
        hits.append('secret-assignment')
    if _STS_RE.search(t):
        hits.append('sts-token')
    if _PEM_RE.search(t):
        hits.append('pem-block')
    return hits
def offer_check(text, action_class):
    # guide-only（不可逆/添加域名）禁止任何「确认后我代做」提议；否定式安全声明(不代做/不代提交)不算提议
    if action_class!='guide-only': return []
    t=text or ''; hits=[]
    for k in GUIDE_ONLY_OFFER:
        for m in _re.finditer(_re.escape(k), t):
            pre=t[max(0,m.start()-3):m.start()]
            if _re.search(r'(不|勿|禁止|不会|绝不|未|没有)$', pre): continue
            hits.append(k); break
    return hits
def check_draft(text, action_class=None, require_head=True):
    v={'leak':leak_check(text)}
    # 统一对客格式保障:所有对客答复首行必须为「诊断结果：<结论>」,无头拒发
    # (约束跳 code 的弱模型输出)。旧 PRIMARY-CAUSE 头已列入 INTERNAL_TOKENS 拒绝。
    if require_head and not _re.match(r'诊断结果：\S', (text or '').strip()):
        v['leak']=v['leak']+['missing_result_head']
    if action_class: v['offer']=offer_check(text,action_class)
    v['pass']=not v['leak'] and not v.get('offer')
    return v
if __name__=='__main__':
    import sys,json
    ac=sys.argv[1] if len(sys.argv)>1 and sys.argv[1] in ('guide-only','basic-direct','high-risk-consent') else None
    print(json.dumps(check_draft(sys.stdin.read(),ac),ensure_ascii=False))
