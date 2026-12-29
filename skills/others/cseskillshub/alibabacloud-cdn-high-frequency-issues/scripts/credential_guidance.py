#!/usr/bin/env python3
"""凭证引导与对话凭证处置（离线 / Python 3.9 标准库 / 不日志 / 不落盘 / 不打印密钥）。

职责：
1. 由 references/credential-guidance.json 确定性渲染统一对客格式指引（注册表
   原文固定 3 步、≤14 行；第 3 项 STS 不需要必填、可直接回车跳过，不想提供
   可取消/不录入，不提供则不读取账号数据）；绝不主动索要 AK；未知码/缺参/
   多余参数/非法文案一律拒绝。渲染结果自带 `renderer` 来源标记（恒为
   RENDERER_ID），供 output_gate 只在显式声明该渲染器时启用受控例外
   （登记见 references/customer-output-rules.md）。
2. 识别用户主动发到对话里的凭证形态（LTAI / STS. / AccessKeySecret= / PEM），
   返回脱敏文本与固定码 chat_secret；绝不返回命中原文。
3. 用户当前回合主动提供凭证且本机代理可用时，把凭证经 _cred_client._request
   写入代理内存（只读用途、单次短期租约 TTL=300），返回 lease_id 与到期时间；
   不写 argv、不写环境变量、不落盘、不打印、不记录。
4. 只读查询租约状态（lease_status）与“已完成”确认（ack）；ready 才允许继续。
5. 隔离模式（credential_isolation.isolation_enabled）启用时，在指引
   末尾附加固定隔离说明（代码常量 ISOLATION_NOTE，不进 JSON 注册表）；
   隔离关闭时渲染逐字不变。说明行自身通过输出校验扫描（无内部词/路径/明文）。

边界：
- 本模块不 import 任何运行时入口（diagnose/evidence 等），
  不 import subprocess/urllib/http 等网络或进程模块；唯一外部依赖是
  _cred_client 的 AF_UNIX 本地 IPC（本地 IPC，不是联网）。
  对客文本拼装复用 customer_report（纯格式化离线库，零执行）。
- 全部公开函数失败时返回固定原因码或抛 GuidanceError（reason 为固定码），
  异常与返回值都不含凭证内容。
- secret_bundle / 提取出的明文只在内存中使用；函数返回前尽力丢弃引用。
  Python 无法保证内存清零（见报告威胁模型）。
- default_socket_dir() 只计算路径，不创建目录、不写任何文件；
  目录创建由 credential_broker.py 启动时负责。

用法（模块）：
    import credential_guidance as G
    G.assess('missing', 'read_domain')
    G.render('ak_required', operation='read_domain')
    found, redacted, codes = G.detect_chat_secret(text)
用法（CLI）：
    python3 -B scripts/credential_guidance.py --assess --state missing \
        --operation read_domain [--socket-dir DIR] [--json]
退出码：0 正常；1 渲染/校验拒绝（固定原因码）；2 用法错误。
"""
import argparse
import json
import os
import re
import sys
import time

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import _cred_client

REPO_ROOT = os.path.dirname(_SDIR)
GUIDANCE_REL = 'references/credential-guidance.json'
SCHEMA_ID = 'cdn-credential-guidance/1'
# 渲染器来源标记：render() 返回值带 `renderer` 键，output_gate 只对显式声明为该
# 渲染器（受控例外，登记见 references/customer-output-rules.md）的输出放行封闭词汇。
RENDERER_ID = 'credential_guidance'
TOP_LEVEL_KEYS = {'schema', 'entries'}
ENTRY_KEYS = {'code', 'title', 'steps', 'required_params', 'action_required'}
REQUIRED_CODES = ('ak_required', 'ak_lease_expired', 'ak_chat_handoff',
                  'ak_chat_handoff_unavailable', 'ak_setup_unavailable')
CHAT_CODES = frozenset({'ak_chat_handoff', 'ak_chat_handoff_unavailable'})
ALLOWED_PLACEHOLDERS = {'operation', 'socket_dir', 'skill_root'}
PLACEHOLDER_RE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')
CODE_RE = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
OPERATION_RE = re.compile(r'^[a-z][a-z0-9_]{0,31}$')

MAX_LINE_CHARS = 160
MAX_STEP_CHARS = 500
MAX_LINES = 14
MAX_SOCKET_DIR_CHARS = 200
GENERIC_OPERATION = 'account_read'
OPERATION_LABELS = {'read_domain': '域名配置', 'read_bill': '账单',
                    'read_quota': '配额', 'write_action': '变更前置检查',
                    'account_read': '账号读取'}
DEFAULT_SOCKET_DIR = '<state>/cdn-cred'
STATE_APP_DIRNAME = 'alibabacloud-cdn-high-frequency-issues'

# 对话凭证处置的租约参数：只读用途、单次短期租约（TTL=300，run_v2 结束即撤销）。
CHAT_LEASE_TTL = 300
READ_SCOPES = ('cdn', 'dcdn', 'bssopenapi', 'quotas', 'sts')
HANDOFF_BINDING = 'chat-handoff'

# 提醒行是代码常量（JSON 条目固定 5 字段，不含提醒字段）。
REMINDER = '勿在对话发送密钥；终端录入不回显；完成后回复“已完成”。'
CHAT_REMINDER = '密钥已暴露，建议轮换；勿在对话重发；终端录入不回显；完成后回复“已完成”。'

# 隔离模式固定说明（代码常量；隔离启用时附加到指引末尾）。对客措辞，
# 语义不变：仅用本地终端录入的专用凭证，缺失/过期不回退其他凭证配置。
# 本行不含内部词/路径/凭证形态/执行声明，单独可通过 output_gate.scan_output_text。
ISOLATION_NOTE = '本次核查仅使用您在本地终端录入的专用凭证，不会读取您本机的其他凭证配置；专用凭证缺失或过期时，需要您重新录入后才能继续。'

# 统一格式结构行开销（诊断结果/下一步替换原有行，另加 2 空行 + 诊断报告/原因解释/
# 动作/验证说明 标题 + 下一步行）；注册表原文行数上限 MAX_LINES 不变。
_UNIFIED_WRAPPER_LINES = 6

# 各指引码的对客原因解释（忠实于注册表步骤内容，不新增事实）。
_GUIDANCE_REASONS = {
    'ak_required': '未读取账号数据；凭证仅在本机使用，不会进入对话。',
    'ak_lease_expired': '凭证已过期，未读取账号数据；请在本机重新录入。',
    'ak_chat_handoff': '该凭证已视为暴露，建议用后禁用并重建。',
    'ak_chat_handoff_unavailable': '本机凭证代理未运行，未读取账号数据；该凭证已视为暴露。',
    'ak_setup_unavailable': '未读取账号数据；请用终端一条命令完成录入。',
}
_GUIDANCE_NEXT_DEFAULT = '请您完成后回复“已完成”，再继续核查。'
_GUIDANCE_NEXT = {
    'ak_chat_handoff': '请您用后禁用并重建；如需重录，完成后回复“已完成”。',
}

# 索取措辞黑名单：指引绝不主动索要密钥。
SOLICITATION_PHRASES = ('请提供', '发我', '粘贴到对话', '请发送', '提供密钥',
                        '提供AK', '把密钥发', '发送到对话', '告诉我密钥',
                        '密钥发我', '提供您的密钥')

# 凭证形态（与 evidence_engine / output_gate 口径同型；只用于识别与脱敏）。
_AK_RE = re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{4,}(?![A-Za-z0-9])')
_STS_RE = re.compile(r'(?<![A-Za-z0-9])STS\.[A-Za-z0-9]{16,}')
_ASSIGN_RE = re.compile(
    r'(?i)(access[_-]?key[_-]?secret|secret[_-]?access[_-]?key|accesskeysecret)'
    r'(\s*[:=]\s*)([A-Za-z0-9/+=]{8,})')
_TOKEN_ASSIGN_RE = re.compile(
    r'(?i)(security[_-]?token|sessiontoken|securitytoken)'
    r'(\s*[:=]\s*)([A-Za-z0-9/+=._-]{16,})')
_PEM_BLOCK_RE = re.compile(r'-----BEGIN [A-Z0-9 ]*-----[\s\S]*?-----END [A-Z0-9 ]*-----')
_PEM_OPEN_RE = re.compile(r'-----BEGIN [A-Z0-9 ]*-----')
_DETECT_PATTERNS = (_AK_RE, _STS_RE, _ASSIGN_RE, _TOKEN_ASSIGN_RE, _PEM_OPEN_RE)

# 租约字段上限（与 credential_broker.FIELD_LIMITS 一致）。
_FIELD_LIMITS = {'ak_id': 128, 'ak_secret': 512, 'sts_token': 8192,
                 'account_binding': 256}
_ABSENT_REASONS = frozenset({'broker_unreachable', 'token_missing'})


class GuidanceError(ValueError):
    """渲染/校验拒绝。reason 是固定原因码，不含凭证或客户可识别信息。"""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def default_socket_dir():
    """计算默认代理目录路径（只计算，不创建、不写盘）。

    与 _session.py 的状态目录同根：XDG_STATE_HOME 或 ~/.local/state，
    下挂 alibabacloud-cdn-high-frequency-issues/cdn-cred。
    """
    base = os.environ.get('XDG_STATE_HOME') \
        or os.path.join(os.path.expanduser('~'), '.local', 'state')
    return os.path.join(base, STATE_APP_DIRNAME, 'cdn-cred')


def _resolve_socket_dir(socket_dir):
    if socket_dir == DEFAULT_SOCKET_DIR:
        return default_socket_dir()
    return socket_dir


def _has_secret_shape(text):
    return any(pattern.search(text) for pattern in _DETECT_PATTERNS)


def _text_safe(text):
    if '://' in text or 'http' in text.lower() or 'www.' in text.lower():
        return False
    # 否定语境的“不要发送密钥”是安全提醒，不算索取；仅正向索取才拒绝。
    for phrase in SOLICITATION_PHRASES:
        start = 0
        while True:
            index = text.find(phrase, start)
            if index < 0:
                break
            prefix = text[max(0, index - 5):index]
            if not re.search(r'(请勿|不要|勿|禁止|不得|别|无需)$', prefix):
                return False
            start = index + len(phrase)
    return not _has_secret_shape(text)


def load_guidance(path=None):
    """读取并整份校验指引注册表；任何违规抛 GuidanceError（整份拒绝）。"""
    target = path or os.path.join(REPO_ROOT, *GUIDANCE_REL.split('/'))
    try:
        with open(target, encoding='utf-8') as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        raise GuidanceError('guidance_unreadable')
    if not isinstance(doc, dict) or set(doc) != TOP_LEVEL_KEYS:
        raise GuidanceError('guidance_bad_top_level')
    if doc['schema'] != SCHEMA_ID:
        raise GuidanceError('guidance_bad_schema')
    entries = doc['entries']
    if not isinstance(entries, list) or not entries:
        raise GuidanceError('guidance_bad_entries')
    result = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
            raise GuidanceError('guidance_entry_fields')
        code = entry['code']
        if not isinstance(code, str) or not CODE_RE.match(code):
            raise GuidanceError('guidance_bad_code')
        if code in result:
            raise GuidanceError('guidance_duplicate_code')
        title = entry['title']
        steps = entry['steps']
        if not isinstance(title, str) or not 0 < len(title) <= MAX_LINE_CHARS:
            raise GuidanceError('guidance_bad_title')
        if not isinstance(steps, list) or len(steps) != 3:
            raise GuidanceError('guidance_steps_not_three')
        for step in steps:
            if not isinstance(step, str) or not 0 < len(step) <= MAX_STEP_CHARS:
                raise GuidanceError('guidance_bad_step')
            for line in step.split('\n'):
                if len(line) > MAX_LINE_CHARS:
                    raise GuidanceError('guidance_bad_step')
        if entry['required_params'] != ['operation']:
            raise GuidanceError('guidance_bad_required_params')
        if not isinstance(entry['action_required'], bool):
            raise GuidanceError('guidance_bad_action_required')
        for text in [title] + steps:
            for name in PLACEHOLDER_RE.findall(text):
                if name not in ALLOWED_PLACEHOLDERS:
                    raise GuidanceError('guidance_unknown_placeholder')
            if not _text_safe(text):
                raise GuidanceError('guidance_unsafe_text')
        result[code] = entry
    for code in REQUIRED_CODES:
        if code not in result:
            raise GuidanceError('guidance_missing_required_code')
    return result


def _clean_field(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and not any(ch.isspace() or ord(ch) < 32 for ch in value))


def render(code, *, operation, socket_dir=None):
    """确定性渲染一条指引。未知码/缺参/多余参数/非法值一律拒绝。

    返回 {code, title, text, steps, action_required, renderer}。title/steps 为
    注册表原文（固定 3 步，原文 ≤14 行、每行 ≤160 字符，校验不变；{skill_root}
    用实际 REPO_ROOT 绝对路径填充）；renderer 恒为 RENDERER_ID（渲染器来源标记，
    供 output_gate 识别受控例外，缺失即按默认严格口径拒绝）；text 为统一对客格式
    「诊断结果 + 诊断报告（原因解释/动作/验证说明/限制）+ 下一步：请您……」，
    终端/安全指引保留在动作/验证说明与限制中，逐行仍过 _text_safe。
    """
    import customer_report as CR
    entries = load_guidance()
    if not isinstance(code, str) or code not in entries:
        raise GuidanceError('unknown_code')
    if not isinstance(operation, str) or not OPERATION_RE.match(operation):
        raise GuidanceError('invalid_operation')
    if socket_dir is not None:
        if not isinstance(socket_dir, str) or not _clean_field(socket_dir, MAX_SOCKET_DIR_CHARS) \
                or '://' in socket_dir or _has_secret_shape(socket_dir):
            raise GuidanceError('invalid_socket_dir')
    entry = entries[code]
    values = {'operation': OPERATION_LABELS.get(operation, operation),
              'socket_dir': socket_dir or '', 'skill_root': REPO_ROOT}
    title = entry['title'].format_map(values)
    steps = [step.format_map(values) for step in entry['steps']]
    lines = [title]
    for step in steps:
        lines.extend(step.split('\n'))
    if len(lines) > MAX_LINES:
        raise GuidanceError('text_too_many_lines')
    for line in lines:
        if len(line) > MAX_LINE_CHARS:
            raise GuidanceError('text_too_long')
        if not _text_safe(line):
            raise GuidanceError('unsafe_text')
    # 统一对客格式：注册表原文校验通过后拼装；结构行另计，逐行仍做安全校验。
    step_lines = []
    for step in steps[:2]:
        step_lines.extend(CR.polish(line) for line in step.split('\n') if line.strip())
    text = CR.build(result=CR.polish(title),
                    reason=_GUIDANCE_REASONS.get(code, ''),
                    action_verify=step_lines,
                    limits=CR.polish(steps[2]),
                    next_step=_GUIDANCE_NEXT.get(code, _GUIDANCE_NEXT_DEFAULT),
                    chain=None,
                    details={})
    if not text:
        raise GuidanceError('unsafe_text')
    text_lines = text.split('\n')
    if len(text_lines) > MAX_LINES + _UNIFIED_WRAPPER_LINES:
        raise GuidanceError('text_too_many_lines')
    for line in text_lines:
        if len(line) > MAX_LINE_CHARS:
            raise GuidanceError('text_too_long')
        if line and not _text_safe(line):
            raise GuidanceError('unsafe_text')
    return {'code': code, 'title': title, 'text': text,
            'steps': steps, 'action_required': entry['action_required'],
            'renderer': RENDERER_ID}


def assess(credential_state, operation, *, socket_dir=DEFAULT_SOCKET_DIR):
    """凭证状态 -> 简短指引或 ready。

    ok -> {'state':'ready'}；missing/denied -> ak_required；
    expired -> ak_lease_expired；cli_missing/cli-missing -> ak_setup_unavailable；
    None -> 只读查询 lease_status(socket_dir) 推导；未知状态 -> 固定拒绝码。
    """
    if not isinstance(operation, str) or not OPERATION_RE.match(operation):
        raise GuidanceError('invalid_operation')
    state = credential_state
    if state == 'cli-missing':
        state = 'cli_missing'
    if state == 'ok':
        return {'state': 'ready'}
    code_by_state = {'missing': 'ak_required', 'expired': 'ak_lease_expired',
                     'denied': 'ak_required', 'cli_missing': 'ak_setup_unavailable'}
    if state is None:
        status = lease_status(_resolve_socket_dir(socket_dir))
        if status == 'ready':
            return {'state': 'ready'}
        code = 'ak_lease_expired' if status == 'expired' else 'ak_setup_unavailable'
    elif state in code_by_state:
        code = code_by_state[state]
    else:
        return {'state': 'rejected', 'reason': 'unknown_state'}
    rendered = render(code, operation=operation, socket_dir=socket_dir)
    rendered = _with_isolation_note(rendered)
    return dict({'state': 'guidance'}, **rendered)


def _with_isolation_note(rendered):
    """隔离启用时给指引附加固定隔离说明；关闭时原样返回（逐字不变）。

    说明为代码常量（JSON 条目固定 5 字段，不含隔离字段）。附加后总行数仍
    ≤MAX_LINES+统一格式结构行、每行 ≤MAX_LINE_CHARS 且逐行 _text_safe；不满足则丢弃说明、
    返回原指引（fail-closed，不抛异常、不产出超长/不安全文本）。
    """
    try:
        import credential_isolation as ISO
        if not ISO.isolation_enabled():
            return rendered
    except Exception:
        return rendered
    text = rendered.get('text')
    if not isinstance(text, str) or not text:
        return rendered
    lines = text.split('\n') + [ISOLATION_NOTE]
    if len(lines) > MAX_LINES + _UNIFIED_WRAPPER_LINES \
            or any(len(line) > MAX_LINE_CHARS or not _text_safe(line) for line in lines):
        return rendered
    return dict(rendered, text='\n'.join(lines), isolation_note=ISOLATION_NOTE)


def detect_chat_secret(text):
    """识别对话中的凭证形态 -> (found, redacted_text, codes)。

    命中 LTAI / STS. / AccessKeySecret= / SecurityToken= / PEM 时
    codes=['chat_secret']，调用方必须停止正常流程；返回文本绝不包含命中原文。
    普通文本不误报；非字符串输入按无命中处理。
    """
    if not isinstance(text, str) or not text:
        return False, '', []
    found = any(pattern.search(text) for pattern in _DETECT_PATTERNS)
    if not found:
        return False, text, []
    redacted = _PEM_BLOCK_RE.sub('[redacted]', text)
    redacted = _PEM_OPEN_RE.sub('[redacted]', redacted)
    redacted = _ASSIGN_RE.sub(lambda m: m.group(1) + m.group(2) + '[redacted]', redacted)
    redacted = _TOKEN_ASSIGN_RE.sub(lambda m: m.group(1) + m.group(2) + '[redacted]', redacted)
    redacted = _STS_RE.sub('[redacted]', redacted)
    redacted = _AK_RE.sub('[redacted]', redacted)
    if any(pattern.search(redacted) for pattern in _DETECT_PATTERNS):
        redacted = '[redacted]'  # fail-closed：仍有残留形态时整段脱敏
    return True, redacted, ['chat_secret']


def extract_secret_bundle(text):
    """从用户当前回合主动提供的文本中提取凭证字段（仅内存使用）。

    只接受带标签的 Secret/Token 赋值与 LTAI/STS. 形态；提取不完整或形态非法
    返回 None（调用方不得要求用户重发）。绝不打印/记录/返回给对客文本。
    """
    if not isinstance(text, str) or not text:
        return None
    ak_match = _AK_RE.search(text)
    secret_match = _ASSIGN_RE.search(text)
    if ak_match is None or secret_match is None:
        return None
    ak_id = ak_match.group(0)
    ak_secret = secret_match.group(3)
    sts_match = _STS_RE.search(text) or _TOKEN_ASSIGN_RE.search(text)
    sts_token = None
    if sts_match is not None:
        sts_token = sts_match.group(0) if sts_match.re is _STS_RE else sts_match.group(3)
    bundle = {'ak_id': ak_id, 'ak_secret': ak_secret, 'sts_token': sts_token,
              'account_binding': HANDOFF_BINDING}
    if not _valid_bundle(bundle):
        return None
    return bundle


def _valid_bundle(bundle):
    if not isinstance(bundle, dict):
        return False
    ak_id = bundle.get('ak_id')
    ak_secret = bundle.get('ak_secret')
    if not _clean_field(ak_id, _FIELD_LIMITS['ak_id']) \
            or not _clean_field(ak_secret, _FIELD_LIMITS['ak_secret']):
        return False
    if ak_id == ak_secret or ak_secret.startswith('LTAI'):
        return False
    if '-----BEGIN' in ak_id or '-----BEGIN' in ak_secret:
        return False
    sts = bundle.get('sts_token')
    if sts is not None and sts != '':
        if not _clean_field(sts, _FIELD_LIMITS['sts_token']) or '-----BEGIN' in sts:
            return False
    binding = bundle.get('account_binding', HANDOFF_BINDING)
    if not _clean_field(binding, _FIELD_LIMITS['account_binding']):
        return False
    return True


def lease_status(socket_dir):
    """只读查询本机代理租约状态 -> 'ready'|'absent'|'expired'|'unsupported'。

    经 _cred_client.status（op=status），不取 env、不取 lease_id、不接触密钥。
    代理未运行/令牌缺失 -> absent；令牌文件不安全/超时/坏响应 -> unsupported；
    有租约且全部已到期 -> expired；有未到期租约 -> ready。
    注意：代理会即时清理过期租约，expired 仅在时钟边界可观测；
    租约过期通常表现为 absent（见报告限制）。
    """
    info, reason = _cred_client.status(socket_dir)
    if reason:
        return 'absent' if reason in _ABSENT_REASONS else 'unsupported'
    count = info.get('lease_count')
    expires = info.get('expires_at')
    if isinstance(count, bool) or not isinstance(count, int) or count < 0 \
            or not isinstance(expires, list):
        return 'unsupported'
    if count == 0:
        return 'absent'
    stamps = [item for item in expires if isinstance(item, int) and not isinstance(item, bool)]
    if not stamps:
        return 'unsupported'
    return 'ready' if max(stamps) > time.time() else 'expired'


def handoff_from_chat(secret_bundle, socket_dir):
    """把用户当前回合主动提供的凭证写入本机代理内存（仅内存，短期租约）。

    只在用户主动提供凭证时调用；scopes 固定为只读用途产品白名单、单次租约 TTL=300。
    成功 -> {'ok':True,'lease_id','expires_at'}；失败 -> {'ok':False,'reason':固定码}。
    不写 argv、不写环境变量、不落盘、不打印、不记录；返回前尽力丢弃明文引用
    （Python 无法保证内存清零）。
    """
    if not isinstance(socket_dir, str) or not socket_dir:
        return {'ok': False, 'reason': 'invalid_socket_dir'}
    if not _valid_bundle(secret_bundle):
        return {'ok': False, 'reason': 'invalid_bundle'}
    binding = secret_bundle.get('account_binding') or HANDOFF_BINDING
    payload = {'op': 'lease', 'ak_id': secret_bundle['ak_id'],
               'ak_secret': secret_bundle['ak_secret'],
               'sts_token': secret_bundle.get('sts_token') or None,
               'account_binding': binding, 'scopes': list(READ_SCOPES),
               'ttl': CHAT_LEASE_TTL}
    resp, reason = _cred_client._request(socket_dir, payload)
    # 尽力丢弃本地明文引用（无法保证清零，见报告威胁模型）。
    payload['ak_secret'] = ''
    payload['sts_token'] = None
    payload['ak_id'] = ''
    if reason:
        return {'ok': False, 'reason': reason}
    if not resp.get('ok'):
        return {'ok': False, 'reason': resp.get('error') or 'broker_error'}
    lease_id = resp.get('lease_id')
    expires_at = resp.get('expires_at')
    if not isinstance(lease_id, str) or not lease_id \
            or isinstance(expires_at, bool) or not isinstance(expires_at, int):
        return {'ok': False, 'reason': 'bad_response'}
    return {'ok': True, 'lease_id': lease_id, 'expires_at': expires_at}


def ack(socket_dir):
    """用户回复“已完成”后调用：只读确认租约状态。

    ready -> {'state':'ready'}（才允许继续）；否则再次返回简短指引。
    不执行任何写操作、不取 env、不接触密钥。
    """
    status = lease_status(socket_dir)
    if status == 'ready':
        return {'state': 'ready'}
    code = 'ak_lease_expired' if status == 'expired' else 'ak_setup_unavailable'
    rendered = render(code, operation=GENERIC_OPERATION)
    rendered = _with_isolation_note(rendered)
    return dict({'state': 'guidance'}, **rendered)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='凭证引导（离线 / 只读 / 不索取、不打印密钥）')
    parser.add_argument('--assess', action='store_true', help='按凭证状态输出简短指引')
    parser.add_argument('--state', default=None,
                        help='凭证状态：ok/missing/expired/denied/cli_missing；缺省查询本机代理')
    parser.add_argument('--operation', default=GENERIC_OPERATION,
                        help='需要身份的只读操作标签（如 read_domain）')
    parser.add_argument('--socket-dir', default=DEFAULT_SOCKET_DIR,
                        help='代理目录（默认 <state>/cdn-cred）')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)
    if not args.assess:
        parser.print_help(sys.stderr)
        return 2
    try:
        result = assess(args.state, args.operation, socket_dir=args.socket_dir)
    except GuidanceError as exc:
        print('credential guidance: FAIL (%s)' % exc.reason, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif result['state'] == 'ready':
        print('ready')
    else:
        print(result['text'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
