"""Guide-only handling for configuration-change requests. This module never writes to the cloud."""
import json
import os
import re
import sys

from _turn_input import interpret

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import customer_report  # noqa: E402

REPO_ROOT = os.path.dirname(SDIR)
GUIDES_REL = 'references/operation-guides.json'
SCHEMA = 'cdn-operation-guides/1'
GUIDE_KEYS = {'id', 'title', 'ui_path', 'steps', 'impact', 'verify', 'limitations'}
TOP_KEYS = {'schema', 'note', 'guides'}
GUIDE_IDS = (
    'domain-stop', 'domain-enable', 'ip-acl', 'referer-config',
    'url-auth-config', 'cache-ttl-config', 'origin-config',
    'cert-deploy-update', 'quota-application',
)
GENERIC_GUIDE = (
    customer_report.build(
        result='该配置项需要您在控制台自行操作，我们为您整理了通用指引。',
        reason='不同配置项的入口与步骤以控制台实际页面为准，需结合您的目标配置项确认。',
        next_step='请您在 CDN 控制台对应产品页面核对当前配置后自行操作；如需具体操作指引，请说明目标配置项。')
)

DOMAIN = re.compile(
    r'(?<![\w.@-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?![a-z0-9.-])',
    re.I | re.ASCII)
DOMAIN_NOUN = r'(?:加速域名|CDN\s*域名|域名|accelerated\s+domain|CDN\s+domain)'
LIFECYCLE = re.compile(r'停用|启用|停掉|暂停加速|恢复加速|\b(?:disable|enable|stop|start)\b', re.I)
REFUSAL = re.compile(r'(?:请勿|不要|先别|不准|不想|拒绝|不同意|别再|不允许|do not|don\'t|decline|cancel)', re.I)
INQUIRY = re.compile(r'怎么|如何|能否|是否|可以吗|为什么|会不会|原因|影响|会怎样|\?|？|\bhow\b|\bwhat\b|\bwhy\b|\bif\b|\bcan I\b', re.I)
OBJECTS_ELSEWHERE = re.compile(
    r'证书|鉴权|缓存|预热|刷新|回源|防盗链|规则|带宽|日志|退款|计费|账单|\bHTTPS?\b(?!://)', re.I)
PLAIN_REFUSAL = re.compile(
    r'(?:我|先|请)?(?:不|否|不必了|不用了|取消|算了|不要|拒绝|不同意|no|cancel)[。.!！\s]*', re.I)

# Explicit change-request cues. Diagnostic questions without an action verb are kept
# on the read-only diagnosis path.
CHANGE_VERB = re.compile(
    r'(?:修改|改|调整|设置|配置|新增|添加|增加|加上|加进|添上|加到|加入|放到|移出|移除|去掉|删除|删掉|撤销|取消|'
    r'替换|更换|换掉|换|部署|上传|更新|续期|申请|提交|提额|提高|提升|关闭|开启|启用|停用|开放|放行|'
    r'加白|加黑|拉黑|disable|enable|stop|start|update|replace|delete|remove|add|set|deploy|apply)', re.I)
REQUEST_CUE = re.compile(
    r'(?:帮我|替我|给我|请|麻烦|我要|我想|把|将|代我|现在就|立即|直接|'
    r'需要你|please|help me)', re.I)
HOW_TO = re.compile(r'(?:怎么|如何|怎样|在哪|哪里|哪个页面|入口|步骤|方法|how to|where)', re.I)
# Fault-report markers: a symptom/why question stays on the read-only diagnosis path
# even when it mentions a configuration verb as background ("配置后图片 403").
FAULT_REPORT = re.compile(
    r'(?<!\d)(?:400|403|404|405|429|500|502|503|504)(?!\d)|'
    r'报错|出错|错误|失败|异常|故障|拦截了|误拦|被拦|拦了|'
    r'无法访问|访问不了|打不开|不生效|没生效|未生效|不起作用|没有生效|'
    r'变慢|超时|中断|不通|被盗链|盗链了|下降|不正常|有问题|'
    r'为什么|为何|什么原因|怎么回事|排查|诊断', re.I)

DOMAIN_DELETE = re.compile(
    r'(?:删除|移除|注销|\bdelete\b|\bremove\b)\s*(?:(?:这个|该|一个|我的|已停用的|永久|彻底|CDN|加速|the|this|accelerated)\s*)*'
    r'(?:域名|domain|<host>)(?!\s*(?:的)?\s*(?:缓存|数据|日志|文件|证书|密钥|配置项|解析|记录|源站|规则|cache|files|logs|certificate))',
    re.I)
DOMAIN_DELETE_2 = re.compile(
    r'(?:把|将)\s*(?:这个|该|我的)?\s*(?:CDN\s*)?(?:加速域名|域名|<host>)\s*(?:<host>\s*)?(?:永久|彻底)?(?:删除|移除)',
    re.I)
REQUEST = re.compile(r'(?:请(?:你|帮我)?|麻烦|我要|我想|帮我|代我|替我).{0,12}', re.I)

IP_ACL = re.compile(
    r'(?:ip|地址).{0,12}(?:黑|白)名单|(?:黑|白)名单.{0,12}(?:ip|地址|acl)|'
    r'\bip\s*acl\b|黑白名单|\bacl\b|加白|加黑|拉黑', re.I)
REFERER = re.compile(r'referer|防盗链', re.I)
URL_AUTH = re.compile(r'url\s*鉴权|签名鉴权|鉴权配置|鉴权类型|鉴权密钥|auth_key|url.?auth', re.I)
CACHE_TTL = re.compile(r'(?:缓存\s*(?:ttl|过期时间|过期|时间|规则)|文件类型缓存|路径缓存|\bttl\b)', re.I)
ORIGIN_CFG = re.compile(r'(?:源站|回源)', re.I)
ORIGIN_CHANGE = re.compile(
    r'(?:源站|回源).{0,24}(?:修改|改|调整|替换|更换|换|添加|新增|删除|移除|配置|设置|端口|Host|协议)|'
    r'(?:修改|改|调整|替换|更换|换|添加|新增|删除|移除|配置|设置).{0,24}(?:源站|回源)', re.I)
CERT = re.compile(r'证书|\bhttps\b|\bssl\b', re.I)
CERT_CHANGE = re.compile(r'(?:部署|上传|更新|更换|替换|续期|申请|绑定|开启|关闭|配置|设置|安装)', re.I)
QUOTA = re.compile(r'配额|提额|提升配额|提高配额|扩容', re.I)
QUOTA_CHANGE = re.compile(r'(?:申请|提交|提额|提高|提升|增加|扩容|加急)', re.I)


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_list(value):
    return (isinstance(value, list) and bool(value)
            and all(_nonempty_str(item) for item in value))


def validate_guides(doc):
    """Validate the fixed guide document; return a sorted error list (empty = valid)."""
    errors = []
    if not isinstance(doc, dict):
        return ['not-object']
    if set(doc) != TOP_KEYS:
        errors.append('top-level-keys')
    if doc.get('schema') != SCHEMA:
        errors.append('schema')
    if not _nonempty_str(doc.get('note')):
        errors.append('note')
    guides = doc.get('guides')
    if not isinstance(guides, list) or len(guides) != len(GUIDE_IDS):
        errors.append('guides-count')
        return errors
    seen = []
    for item in guides:
        if not isinstance(item, dict) or set(item) != GUIDE_KEYS:
            errors.append('guide-keys')
            continue
        gid = item.get('id')
        if gid not in GUIDE_IDS or gid in seen:
            errors.append('guide-id')
        else:
            seen.append(gid)
        if not _nonempty_str(item.get('title')):
            errors.append('guide-title')
        if not _nonempty_str(item.get('ui_path')):
            errors.append('guide-ui-path')
        for key in ('steps', 'impact', 'verify', 'limitations'):
            if not _valid_list(item.get(key)):
                errors.append('guide-' + key)
    if sorted(seen) != sorted(GUIDE_IDS):
        errors.append('guide-set')
    return errors


def load_guides(root=None):
    base = REPO_ROOT if root is None else root
    doc = _read_json(os.path.join(base, *GUIDES_REL.split('/')))
    if validate_guides(doc):
        return None
    return {item['id']: item for item in doc['guides']}


def render_guide(guide_id, root=None):
    guides = load_guides(root)
    if guides is None or guide_id not in guides:
        return GENERIC_GUIDE
    item = guides[guide_id]
    action_verify = ['操作入口为 ' + item['ui_path'] + '。']
    action_verify.extend(item['steps'])
    action_verify.append('风险提醒：' + '；'.join(t.rstrip('。') for t in item['impact']) + '。')
    action_verify.append('验证方式：' + '；'.join(t.rstrip('。') for t in item['verify']) + '。')
    return customer_report.build(
        result='为您整理了「' + item['title'] + '」的控制台操作指引，请您自行操作并复测。',
        action_verify=action_verify,
        limits=item['limitations'],
        next_step='请您按上述指引在控制台完成操作，保存后刷新页面核对配置，并复测业务访问是否正常。',
        details={})


def _explicit_change(text):
    if not CHANGE_VERB.search(text):
        return False
    if REQUEST_CUE.search(text):
        return True
    if re.match(r'^\s*' + CHANGE_VERB.pattern, text, re.I):
        return True
    if HOW_TO.search(text):
        return True
    return False


def _match_operation_guide(text):
    # Counter-example protection: pure fault reports never take the guide-only
    # early exit; existing read-only fault routing keeps ownership of the turn.
    if FAULT_REPORT.search(text):
        return None
    if IP_ACL.search(text) and _explicit_change(text):
        return 'ip-acl'
    if REFERER.search(text) and _explicit_change(text):
        return 'referer-config'
    if URL_AUTH.search(text) and _explicit_change(text):
        return 'url-auth-config'
    if CACHE_TTL.search(text) and _explicit_change(text):
        return 'cache-ttl-config'
    if ORIGIN_CHANGE.search(text) and _explicit_change(text):
        return 'origin-config'
    if CERT.search(text) and CERT_CHANGE.search(text) and _explicit_change(text):
        return 'cert-deploy-update'
    if QUOTA.search(text) and QUOTA_CHANGE.search(text) and _explicit_change(text):
        return 'quota-application'
    return None


def dispatch(question, sid=None, state=None):
    """Return a guide-only response for explicit change requests; never writes or prepares consent.

    Returns None for diagnostic/consultation questions so existing read-only routing continues.
    """
    state = state if isinstance(state, dict) else {}
    literal = (question or '').strip()
    if not literal:
        return None
    # Legacy write-offer state must never authorize or execute anything.
    state.pop('write_offer', None)
    state.pop('submit_pending', None)

    text, _, kind = interpret(literal)
    if kind != 'question':
        return None

    def reply(key, message, **extra):
        out = {
            'mode': 'code', 'rule': key, 'verdict': 'guide-only',
            'scenario': '控制台操作', 'area': None, 'facts': {},
            'guardrails_pass': True, 'session': state, 'answer': message,
        }
        out.update(extra)
        return out

    # Explicit refusal/negation must not be mistaken for a change request.
    if PLAIN_REFUSAL.fullmatch(text) or (
            REFUSAL.search(text) and re.search(
                r'域名|ip|白名单|黑名单|referer|防盗链|鉴权|缓存|ttl|源站|回源|证书|配额|提额|停用|启用|暂停|恢复',
                text, re.I)):
        return reply('guide-declined',
                     customer_report.build(
                         result='已按您的决定停止相关操作，配置保持原样。',
                         reason='后续如需调整，您可以随时在控制台自行处理。',
                         next_step='请您后续如需核对或调整配置，在 CDN 控制台域名管理中选择对应域名操作即可。'))

    scrub = text.replace('⟦H⟧', '<host>').replace('⟦U⟧', '<host>')
    deleting = bool(DOMAIN_DELETE.search(scrub) or DOMAIN_DELETE_2.search(scrub))
    if deleting:
        return reply(
            'domain-delete-guide',
            customer_report.build(
                result='永久删除加速域名属于不可恢复操作，需要您在控制台自行确认执行。',
                reason='删除后原有 CDN 配置无法恢复；如只是暂时中断加速，选择停用即可，无需删除。',
                action_verify='请您在 CDN 控制台「域名管理」中先保存配置、迁走访问流量，再核对目标域名后自行删除。',
                next_step='请您确认是否确需永久删除；如仅需暂停加速，请改用停用操作。'))
    if REQUEST.search(text) and re.search(r'(?:退订|退款)', text) and not REFUSAL.search(text):
        return reply(
            'unsubscribe-guide',
            customer_report.build(
                result='退订与退款需要您在费用与成本控制台自行核对并提交。',
                reason='退款条件与金额以官方规则和订单页展示为准，需按订单实际情况确认。',
                action_verify='请您在费用与成本的退订或订单入口核对商品、金额、退款条件及对已有服务的影响。',
                next_step='请您核对无误后自行决定是否提交退订。'))
    if re.search(r'(?:永久|彻底)(?:删除|清除).{0,12}(?:文件|数据)', text):
        return reply(
            'data-delete-guide',
            customer_report.build(
                result='永久删除文件或数据不可撤销，需要您在对应服务控制台自行操作。',
                reason='删除前需确认数据所在服务、备份和影响范围；若只是要刷新 CDN 缓存，无需永久删除源文件。',
                next_step='请您确认备份与影响范围后，在对应服务的控制台自行操作。'))
    if REQUEST.search(text) and re.search(r'(?:开通.{0,6}CDN|(?:添加|新增).{0,8}(?:CDN|加速)域名)', text, re.I):
        return reply(
            'activation-guide',
            customer_report.build(
                result='开通 CDN 服务与新增加速域名需要您在控制台自行完成。',
                reason='开通前需确认计费方式、加速区域、域名归属和备案要求，避免影响后续使用。',
                next_step='请您在 CDN 控制台核对上述信息后自行开通或添加域名。'))

    guide_id = _match_operation_guide(text)
    if guide_id:
        return reply('guide:' + guide_id, render_guide(guide_id))

    match = LIFECYCLE.search(text)
    domains = sorted(set(x.lower() for x in DOMAIN.findall(literal)))
    noun = bool(re.search(DOMAIN_NOUN, text, re.I))
    targeted = noun or bool(domains)
    if match and targeted and not OBJECTS_ELSEWHERE.search(text):
        # Reported state/symptom or "why" question stays on the read-only diagnosis path.
        if re.search(r'(?:已(?:经)?|被|显示|自动|状态(?:为|是))\s*' + re.escape(match[0]),
                     text, re.I):
            return None
        if INQUIRY.search(text) and re.search(r'为什么|原因|why', text, re.I):
            return None
        if re.match(r'^(?:确认(?:停用|启用)|confirm\b)', text, re.I):
            return reply('guide:domain-lifecycle-confirm',
                         customer_report.build(
                             result='启停操作需要您在控制台自行执行，此前的确认不会触发任何变更。',
                             reason='域名启停涉及业务访问与费用，需由您结合实际情况操作。',
                             next_step='请您按下方指引在 CDN 控制台自行处理。')
                         + '\n\n'
                         + render_guide('domain-stop' if '停' in match[0] or match[0].lower() == 'stop'
                                       else 'domain-enable'))
        verbs = {('停用' if m[0].lower() in ('停用', '停掉', '暂停加速', 'disable', 'stop') else '启用')
                 for m in LIFECYCLE.finditer(text)}
        if len(verbs) > 1:
            return reply('guide:domain-lifecycle-clarify',
                         customer_report.build(
                             result='您的请求同时包含启用与停用，需要您明确目标操作。',
                             reason='启用与停用是相反操作，需按业务需要分别选择。',
                             next_step='请您在 CDN 控制台「域名管理」中按需要分别选择启用或停用，并核对操作后的域名状态。'))
        guide_id = 'domain-stop' if '停用' in verbs else 'domain-enable'
        return reply('guide:' + guide_id, render_guide(guide_id))
    return None
