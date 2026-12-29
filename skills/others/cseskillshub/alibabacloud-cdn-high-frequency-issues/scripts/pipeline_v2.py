#!/usr/bin/env python3
"""v2 诊断流程（opt-in / 默认 v1 / 空库 fail-closed / 零执行 / Python 3.9 标准库）。

把能力匹配、证据模型、客户告知、输出校验接成一条可调用的流程：

    run_v2(question, domain=None, *, collector=None, cards_dir=None, now=None,
           socket_dir=None, account_binding=None, condition_registry_path=None) -> dict

数据流：
    capability.status(cards_dir, ctx, today)                      (能力匹配)
      -> active=0：不调用 collector，直接 fail-closed（no_active_capability）
      -> active>0：validate_directory + usable_active_cards 取真实 active 卡
         condition_map.resolve_plan + engine.plan_reads（空 store）  (条件映射与读取计划)
         -> 计划非法的卡不进入评估（issue 记 plan/*），其他卡继续；零执行
         collector(question, domain) 的 reads                     (只读采集)
         -> adapter：reads -> 证据记录（状态映射 / 顶层标量 fields / 分页判定）
         -> EvidenceStore 校验：非法证据跳过并记录原因码，不中断
         -> condition_map.map_hypothesis：条件字符串 -> 结构化谓词   (条件映射)
         -> evaluate_hypothesis：每张可评估卡的首个假设              (证据评估)
         -> 最保守状态选择 + 结论校验（reviewed / mapped_all / 可用性）
         -> output_gate.render：answer 只来自校验输出的 text        (输出校验 + 客户告知)
    动作：不构造/不执行动作计划，executed 恒 False；所有路径 actions 恒 []。
    本套件已取消全部代客配置操作，配置变更仅通过 guide-only 固定指引返回。

输出 cdn-pipeline-v2/1（封闭，10 键；异常时追加第 11 键 error）：
    {schema, mode:'v2', status, answer, capability_active, evidence_count,
     evidence_issues, actions, executed, gate_ok}

边界：
- 本模块不写任何文件、不执行任何动作、不联网、不读取凭证、不新增子进程；
- 唯一可能的外部调用是 collector 缺省时的 evidence.collect（既有只读路径），
  且只在“有 active 卡”时才走到；空库永不触碰账号、不产出根因；
- 输出不含原始响应、凭证、客户原话全文；异常只回固定类型名（不含 message）；
- 任何异常（collector / 解析 / gate）都 fail-closed，不抛到宿主。

凭证引导接入：
- 入口先 credential_guidance.detect_chat_secret(question)；命中先脱敏。本机代理
  （AF_UNIX 本地 IPC，非联网）缺席时经 credential_agent.ensure_broker 自启；可用则
  extract_secret_bundle + handoff_from_chat 写入单次短期租约（TTL=300），成功后
  areas._base.configure_broker 并继续正常流程（下游只用脱敏 question）；否则返回
  ak_chat_handoff_unavailable 简短指引（视为暴露建议轮换，不要求重发）。
- 该对话单次租约在 run_v2 结束（含失败/异常路径）即经 _cred_client.revoke 撤销；
  撤销尽力而为，代理不可达时租约亦于 TTL=300 到期自动失效。不主动索要凭证。
- collector 结果显式报告 credential_state ∈ {missing,expired,denied,cli_missing}
  时返回对应简短指引，不产出根因；未报告该字段则既有行为不变。
- 用户精确回复“已完成”时调用 ack：ready 才继续，否则再次指引。
- 指引短路 answer 只来自 credential_guidance 的确定性安全渲染：渲染结果自带
  `renderer` 来源标记，再以该标记调用 output_gate 受控例外扫描（登记见
  references/customer-output-rules.md「受控凭证录入指引例外」；仅放行动态 skill_root
  的 cd 行、固定单命令、`~/.cdn-cred`、`已完成`、`未读取账号数据`）；不执行动作；
  结果/异常不含密钥或原始 question。
- 本轮结束（含异常）即撤销对话单次租约并 clear_broker，恢复默认凭证链，不留全局副作用。

关于 import 方式：
    能力/证据/输出校验与客户告知同为离线库，本模块用普通 import 复用；隔离由守卫
    “运行时入口不得导入离线库”保证（pipeline_v2 已登记为离线消费方）。
    collector 缺省时的 evidence 是运行时模块，用普通延迟 import。

证据引擎接入：
- condition_map（离线库，普通 import）把场景卡片条件字符串经人工 review 的受控注册表
  映射为结构化谓词；未登记 / draft / 注册表非法一律保持未解析（UNKNOWN）。
- account_binding 写入证据 target.account_binding，并传给 evaluate_hypothesis / usable；
  None 只匹配 None，账号不匹配的证据不参与条件评估。
- collector 之前用 resolve_plan + plan_reads（空 store）校验每张卡的 evidence_plan：
  非法计划的卡不进入评估（issue 记 plan/*），其他卡继续；executed 恒 False。
- 结论校验：confirmed 需 state=confirmed 且 reviewed 且 mapped_all；probable 需 mapped_all
  且被引证据可用；refuted 不输出根因。其余一律 unverified，answer 仍只来自输出校验。
- 条件/计划 issue 只进 evidence_issues（固定码，不含原始值），不新增告知码、不直接对客。

场景确定性结论接入：
- goal ∈ SCENARIO_GOALS（五类 active 场景 + 四类 A 类场景 billing/cert/
  domain_state/origin）时，证据 store 建好后、CNAME 专用块之前，
  复用 v1 确定性引擎（facts.extract + diagnose.predicates + scenario_effect.apply）；
  结论非空且过输出扫描即返回；无匹配结论时直接证据不足，不进入卡片假设评估：
  scenario spec 是这些 goal 的唯一对客结论源，卡片 hypothesis 不生成第二份结论。
- 缺省 collector 按 goal 选 area：cname / cdn-quota / access-diagnosis /
  billing-quota / domain-cert-config；billing 无域名也可采集。
  不再因目录里存在 CNAME 卡而强制 cname 采集。CNAME 分支与 goal=None 行为不变。
- 卡片假设与 scenario spec 的关系见 references/card-conclusion-relations.json：
  spec 托管卡（supported_goals ∩ {SCENARIO_GOALS, cname_diagnosis} 非空）的
  hypothesis 仅作证据级观察与离线契约校验，不进入运行时假设结论生成；
  非 spec 托管卡（如合成夹具）仍走通通用假设评估路径。

三种卡（指南卡 C / 转交卡 D）接入：
- goal 为已登记的 guide_*/handoff_* 时，在凭证识别与卡片检查之前直接返回固定模板
  （references/v2-guides.json / v2-handoffs.json，经 scenario_effect 转发）；
  不调用 collector、不读取凭证、不产生 evidence_count/hypotheses，
  capability_active 恒 0、actions 恒 []、executed 恒 False；
  文本过 output_gate.scan_output_text，被拒或模板非法即 SAFE_TEXT + gate_ok=False。
- 诊断路径（SCENARIO_GOALS / cname_diagnosis / goal=None）行为不变。

B 类证据受限子场景（固定诊断提示）接入：
- goal 为已登记的 5 个 limited goal（log_monitor / traffic_abuse / cache_refresh /
  access_probe / access_slow）时，在 guide/handoff 分支之后、凭证识别与卡片检查之前
  直接返回 references/v2-limited-diagnosis.json 的固定提示（v2_limited_diagnosis）；
- 不调用 collector、不读取凭证、不查询后台日志与云监控、不做探测、不产生证据与假设，
  capability_active 恒 0、evidence_count 恒 0、actions 恒 []、executed 恒 False；
- status 恒 unverified（证据未覆盖，不声称确定根因）；文本过 output_gate.scan_output_text，
  被拒或模板非法即 SAFE_TEXT + gate_ok=False；
- 既有 diagnosis / cname / guide / handoff 路径行为不变。
"""
import datetime
import json
import math
import os
import re
import sys

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import _notices as _notices
import capability as _capability
import condition_map as _condition_map
import evidence_engine as _evidence_engine
import output_gate as _output_gate
import json
import math
import os
import re
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SDIR)
CARDS_REL = 'references/capabilities'
REGISTRY_REL = 'references/api-registry.json'

SCHEMA_ID = 'cdn-pipeline-v2/1'
MODE = 'v2'
GATE_INPUT_SCHEMA = 'cdn-gate-input/1'

# gate 拒绝 / 异常时的固定安全文本（统一对客格式）：不含根因、不含执行断言、
# 不含内部机制词与「本轮/未执行任何动作」等内部元话语。
SAFE_TEXT = ('诊断结果：目前无法给出可确认的结论。\n'
             '\n'
             '诊断报告：\n'
             '原因解释：现有信息不足以确认原因，需要进一步核对后才能给您准确答复。\n'
             '\n'
             '下一步：请您补充一项关键信息（如完整加速域名、异常现象或报错截图）后重新发起，我们再为您核查。')

NOTICE_NO_CAPABILITY = 'no_active_capability'
NOTICE_EVIDENCE_INSUFFICIENT = 'evidence_insufficient_decisive_question'
NOTICE_CREDENTIAL_DENIED = 'credential_denied'

# 读取结果显式报告的凭证失败态 -> 简短指引（不产出根因）。
# 口径：collector 结果里的 credential_state 字段（evidence.collect 会计算）；
# 注入的 collector 未报告该字段时不触发，既有行为不变。
GUIDANCE_STATES = ('missing', 'expired', 'denied', 'cli_missing', 'cli-missing')

# 场景 goal（CNAME 仍走专用分支）；focus 用于访问控制结论过滤。
# 五类 active 场景 + 四类 A 类场景（计费/证书/域名状态/回源）都在 store 建好后、
# CNAME 块之前复用 v1 确定性引擎派发；新增四类无 focus（SCENARIO_FOCUS 未登记）。
SCENARIO_GOALS = ('quota_throttle_diagnosis', 'http_code_diagnosis',
                  'referer_diagnosis', 'url_auth_diagnosis', 'ip_region_diagnosis',
                  'billing_diagnosis', 'cert_diagnosis',
                  'domain_state_diagnosis', 'origin_diagnosis')
# 由 scenario spec 统一产出对客结论的 goal（含 CNAME）。这些 goal 的卡片
# hypothesis 只作证据级观察与离线契约校验，不参与运行时第二份结论生成。
SPEC_MANAGED_GOALS = frozenset(SCENARIO_GOALS) | {'cname_diagnosis'}
SCENARIO_FOCUS = {'referer_diagnosis': 'referer',
                  'url_auth_diagnosis': 'url_auth',
                  'ip_region_diagnosis': 'ip_region'}
# goal -> 缺省 collector 的只读采集 area（与 evidence.READS 一致）。
# billing 为账号级查询，无域名也可采集（billing-quota 读不依赖域名）。
SCENARIO_AREAS = {'quota_throttle_diagnosis': 'cdn-quota',
                  'http_code_diagnosis': 'access-diagnosis',
                  'referer_diagnosis': 'access-diagnosis',
                  'url_auth_diagnosis': 'access-diagnosis',
                  'ip_region_diagnosis': 'access-diagnosis',
                  'billing_diagnosis': 'billing-quota',
                  'cert_diagnosis': 'domain-cert-config',
                  'domain_state_diagnosis': 'domain-cert-config',
                  'origin_diagnosis': 'access-diagnosis'}

MAX_READS = 100          # 与 MAX_EVIDENCE 对齐；超出部分不采集
MAX_FIELDS = 32          # 单条证据最多保留的顶层标量数
MAX_KEY_LEN = 64
MAX_VALUE_LEN = 200      # 超长字符串整条丢弃（不截断，避免改写观测值）
MAX_CODE_LEN = 128
MAX_BINDING_LEN = 128    # 账号标签长度上限（与 evidence target 口径一致）
MAX_SCAN_DEPTH = 4
MAX_SCAN_NODES = 500
MAX_SCAN_ITEMS = 100

# 状态映射（口径见报告 §证据映射表）。判定顺序：权限/身份拒绝 -> 超时 -> NotFound -> 其他。
DENIED_CODES = frozenset({'NoPermission', 'ImplicitDeny', 'Forbidden.RAM',
                          'Forbidden.NoPermission'})
CREDENTIAL_CODES = frozenset({'InvalidAccessKeyId.NotFound', 'SignatureDoesNotMatch',
                              'NoCredential', 'InvalidSecurityToken.Expired',
                              'MissingAccessKeyId'})
TIMEOUT_CODES = frozenset({'RequestTimeout', 'SDK.ServerUnreachable', 'SDK.HttpError'})
DENIED_RE = re.compile(r'NoPermission|ImplicitDeny|Forbidden[.]RAM|Forbidden[.]NoPermission',
                       re.I)
TIMEOUT_RE = re.compile(r'timeout|timed out', re.I)
NOT_FOUND_RE = re.compile(r'NotFound|NotExist|not belong', re.I)
PAGE_MARKERS = ('PageNumber', 'PageSize', 'MaxResults')
TOKEN_MARKERS = ('NextToken', 'Marker')

# 最保守优先：refuted > unverified > probable > confirmed。
# confirmed 不再无条件硬降级，改由 _resolve_verdict 的 reviewed/mapped_all 校验决定。
STATE_PRECEDENCE = {'refuted': 0, 'unverified': 1, 'probable': 2, 'confirmed': 3}

# 这两类计划 issue 说明步骤结构本身非法，plan_reads 的空数组会漏判，必须 fail-closed。
PLAN_FATAL_CODES = frozenset({'plan/bad-input', 'plan/bad-step'})

def _issue(evidence_id, api_ref, codes):
    """跳过原因只记固定原因码与 id/api_ref，绝不回显原始响应或异常 message。"""
    return {'id': evidence_id, 'api_ref': api_ref, 'codes': sorted(set(codes))}


def _evidence_id(pos):
    return 'ev-v2-%04d' % (pos + 1)


def _resolve_now(now):
    """now 缺省取当前本地时间（秒级）；注入时按证据口径归一化。非法 now 抛 ValueError。"""
    if now is None:
        return datetime.datetime.now().astimezone().replace(microsecond=0)
    return _evidence_engine.normalize_now(now)


def _clean_domain(domain):
    if not isinstance(domain, str):
        return None
    text = domain.strip()
    return text or None


def _clean_binding(account_binding):
    """账号标签归一化：None 或短、无空白/控制字符、非密钥形态的字符串。

    非法即抛 ValueError，由 run_v2 收敛成 fail-closed 信封（不猜账号、不静默改标签）。
    口径与证据 schema 一致：账号标签也会被引擎的敏感形态扫描拒绝（如长数字/邮箱），
    因此只接受合成或脱敏后的账号标签，不接受原始 UID/邮箱形态。
    """
    if account_binding is None:
        return None
    if not isinstance(account_binding, str):
        raise ValueError('invalid account_binding')
    text = account_binding.strip()
    if not text or len(text) > MAX_BINDING_LEN or _hits_secret(text) \
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127
                   for char in text):
        raise ValueError('invalid account_binding')
    return text


# 指引操作标签（确定性映射；只用于渲染中文指引，不接触凭证）。
def _operation_hint(domain, question):
    text = question if isinstance(question, str) else ''
    if re.search(r'账单|扣费|费用|余额', text):
        return 'read_bill'
    if re.search(r'配额|限额|提额|quota', text, re.I):
        return 'read_quota'
    if domain:
        return 'read_domain'
    return 'account_read'


def _operation_for_area(area, domain):
    if area == 'billing-quota':
        return 'read_bill'
    if area in ('access-diagnosis', 'domain-cert-config'):
        return 'read_domain'
    return _operation_hint(domain, '')


def _guidance_envelope(rendered, state):
    """指引短路：answer 只来自 credential_guidance 的确定性安全渲染。

    该渲染器自带注册表校验（固定 3 步/每行 ≤160/无索取措辞/无 URL/无凭证形态），
    渲染结果自带 `renderer` 来源标记（credential_guidance.RENDERER_ID），再经
    output_gate.scan_output_text 扫描。F-10 受控例外（登记见
    references/customer-output-rules.md「受控凭证录入指引例外」）只在该渲染器标记
    下生效：放行动态 skill_root 的 `cd "..."` 行、固定单命令
    `python3 -B scripts/credential_setup.py --socket-dir ~/.cdn-cred --auto-broker`、
    `~/.cdn-cred`、`已完成` 与 `未读取账号数据`。其余渲染器路径一律不放宽；
    渲染缺失、标记缺失或被拒均 fail-closed 回 SAFE_TEXT 且 gate_ok=False。
    """
    text = rendered.get('text') if isinstance(rendered, dict) else None
    if not isinstance(text, str) or not text:
        return _envelope('unverified', SAFE_TEXT, False, state)
    scan_issues = _output_gate.scan_output_text(
        text, _output_gate.renderer_slugs(None),
        renderer=rendered.get('renderer'))
    if scan_issues:
        return _envelope('unverified', SAFE_TEXT, False, state)
    return _envelope('unverified', text, True, state)


def _hits_secret(text):
    engine = _evidence_engine
    return any(pattern.search(text) for _, _, pattern in engine.SECRET_PATTERNS)


def _safe_str(value, limit):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > limit or _hits_secret(text):
        return None
    return text


def _load_api_index():
    """(cli_product, cli_op) -> {id, kind}。注册表不可读 -> 空索引（fail-closed）。"""
    path = os.path.join(REPO_ROOT, *REGISTRY_REL.split('/'))
    try:
        with open(path, encoding='utf-8') as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return {}
    index = {}
    entries = doc.get('apis', []) if isinstance(doc, dict) else []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        product, op = entry.get('cli_product'), entry.get('cli_op')
        api_id = entry.get('id')
        if isinstance(product, str) and isinstance(op, str) and isinstance(api_id, str):
            index[(product, op)] = {'id': api_id, 'kind': entry.get('kind')}
    return index


def _reject_constant(text):
    raise ValueError('non-finite JSON constant')


def _strict_json(text):
    """只接受可解析的 JSON 对象；NaN/Infinity/截断/非对象一律 None（解析失败）。"""
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        value = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, TypeError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _read_status(read):
    """collector read -> (证据 status, error_code)。ok=True 的解析/分页判定在调用方。"""
    if read.get('ok') is True:
        return 'ok', None
    code = read.get('code')
    code = code if isinstance(code, str) else ''
    err = read.get('err')
    err = err if isinstance(err, str) else ''
    blob = (code + ' ' + err).strip()
    error_code = _safe_str(code, MAX_CODE_LEN)
    if code in DENIED_CODES or DENIED_RE.search(blob):
        return 'denied', error_code
    if code in CREDENTIAL_CODES:
        return 'denied', error_code
    if code in TIMEOUT_CODES or TIMEOUT_RE.search(blob):
        return 'timeout', error_code
    if NOT_FOUND_RE.search(blob):
        return 'not_found', error_code
    return 'missing', error_code


def _as_count(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _list_lengths(node, depth):
    """TotalCount 所在对象子树（向下 2 层）内的数组长度；用于核对分页完整性。"""
    lengths = []
    stack = [(node, depth)]
    nodes = 0
    while stack:
        current, level = stack.pop()
        nodes += 1
        if nodes > MAX_SCAN_NODES:
            break
        if not isinstance(current, dict) or level - depth >= 2:
            continue
        for key in sorted(current, key=str):
            child = current[key]
            if isinstance(child, list):
                lengths.append(len(child))
            elif isinstance(child, dict):
                stack.append((child, level + 1))
    return lengths


def _pagination(payload):
    """通用分页判定 -> (complete, page_count)。无法确认一律 False（partial）。

    规则：任一处非空 NextToken/Marker 或 IsTruncated=true -> 不完整；
    有 TotalCount -> 必须能在其子树找到唯一长度的数组且长度等于 TotalCount
    （TotalCount=0 且无数组视为完整）；无 TotalCount 但有分页标记 -> 无法确认；
    两者都没有 -> 单对象响应，视为完整。collector 一次调用只取一页，page_count=1。
    """
    totals = []
    truncated = False
    markers = False
    nodes = 0
    stack = [(payload, 1)]
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > MAX_SCAN_NODES:
            return False, 1
        if isinstance(node, dict):
            for key in TOKEN_MARKERS:
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    truncated = True
            if node.get('IsTruncated') is True:
                truncated = True
            if any(key in node for key in PAGE_MARKERS):
                markers = True
            if 'TotalCount' in node:
                total = _as_count(node['TotalCount'])
                if total is None:
                    return False, 1
                totals.append((total, _list_lengths(node, depth)))
            if depth < MAX_SCAN_DEPTH:
                for key in sorted(node, key=str):
                    stack.append((node[key], depth + 1))
        elif isinstance(node, list):
            if depth < MAX_SCAN_DEPTH:
                for item in node[:MAX_SCAN_ITEMS]:
                    stack.append((item, depth + 1))
    if truncated:
        return False, 1
    if totals:
        for total, lengths in totals:
            distinct = sorted(set(lengths))
            if not distinct:
                if total != 0:
                    return False, 1
                continue
            if len(distinct) != 1 or distinct[0] != total:
                return False, 1
        return True, 1
    if markers:
        return False, 1
    return True, 1


def _put_scalar(fields, dropped, key, value):
    if len(fields) >= MAX_FIELDS:
        dropped.add('fields_truncated')
        return
    if not isinstance(key, str) or not key.strip() or len(key) > MAX_KEY_LEN \
            or _hits_secret(key):
        dropped.add('field_key_dropped')
        return
    if isinstance(value, str):
        if len(value) > MAX_VALUE_LEN:
            dropped.add('field_overlong_dropped')
            return
        if _hits_secret(value):
            dropped.add('field_sensitive_dropped')
            return
        fields[key] = value
    elif isinstance(value, bool) or isinstance(value, int):
        fields[key] = value
    elif isinstance(value, float):
        if math.isfinite(value):
            fields[key] = value
        else:
            dropped.add('field_nonfinite_dropped')
    else:
        dropped.add('field_nonscalar_dropped')


def _as_number(value):
    """可解析有限数字（字符串允许千分位）；bool/空值/非法 -> None。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return float(value)
    if isinstance(value, str):
        text = value.replace(',', '').strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _http_code_fields(payload):
    """把DescribeDomainHttpCodeData归一化为可由条件注册表评估的扁平字段。"""
    import facts as _facts
    summary = _facts._http_code_summary(payload)
    if not isinstance(summary, dict) or not summary:
        return {}
    out = {}
    for src, dst in (('http_total_count', 'HttpTotalCount'),
                     ('http_403_count', 'Http403Count'),
                     ('http_404_count', 'Http404Count'),
                     ('http_5xx_count', 'Http5xxCount'),
                     ('http_top_error_code', 'HttpTopErrorCode')):
        if src in summary:
            out[dst] = summary[src]
    total = summary.get('http_total_count')
    c403, c404, c5xx = (summary.get('http_403_count'),
                        summary.get('http_404_count'),
                        summary.get('http_5xx_count'))
    r403, r404, r5xx = (summary.get('http_403_ratio'),
                        summary.get('http_404_ratio'),
                        summary.get('http_5xx_ratio'))
    total_num = _as_number(total)
    if total_num is not None and total_num > 0 \
            and all(_as_number(x) is not None for x in (c403, c404, c5xx)):
        a, b, c = c403, c404, c5xx
    elif all(_as_number(x) is not None for x in (r403, r404, r5xx)):
        a, b, c = r403, r404, r5xx
    else:
        return out
    out['Http403Dominant'] = bool(a > 0 and a > b and a > c)
    out['Http404Dominant'] = bool(b > 0 and b > a and b > c)
    out['Http5xxDominant'] = bool(c > 0 and c > a and c > b)
    out['HttpErrorsAbsent'] = 'http_top_error_code' not in summary
    return out


def _config_summary_fields(payload):
    """把DescribeCdnDomainConfigs归一化为访问控制类别事实（仅分类/计数，不保留配置原文）。"""
    container = payload.get('DomainConfigs')
    configs = container.get('DomainConfig') if isinstance(container, dict) else None
    if not isinstance(configs, list):
        return {}
    names = set()
    url_auth_enabled = False
    for item in configs:
        if not isinstance(item, dict):
            continue
        name = item.get('FunctionName')
        if not isinstance(name, str) or not name:
            continue
        names.add(name)
        if name == 'aliauth':
            args = {}
            function_args = item.get('FunctionArgs')
            if isinstance(function_args, dict):
                for arg in function_args.get('FunctionArg') or []:
                    if isinstance(arg, dict) and isinstance(arg.get('ArgName'), str):
                        args[arg['ArgName']] = arg.get('ArgValue')
            auth_type = str(args.get('auth_type') or '').strip().lower()
            if auth_type != 'no_auth':
                url_auth_enabled = True
    referer = ('referer_white_list_set' in names
               or 'referer_black_list_set' in names)
    ip_acl = ('ip_allow_list_set' in names or 'ip_black_list_set' in names)
    count = sum((bool(referer), bool(url_auth_enabled), bool(ip_acl),
                 'ali_location' in names, 'cdn_remote_auth' in names))
    return {
        'RefererConfigured': bool(referer),
        'UrlAuthConfigured': bool(url_auth_enabled),
        'IpAclConfigured': bool(ip_acl),
        'AccessControlCount': count,
        'AccessMultiple': count >= 2,
    }


def _extract_fields(payload, api_ref=None, domain=None):
    """顶层标量 + 已知接口的嵌套/规范化字段。

    顶层规则不变；对 CNAME、访问控制、HTTP 状态码、余额与源站详情抽取
    条件注册表可直接评估的安全标量字段。仍限长/限数/敏感形态丢弃，
    不回显原值。
    """
    fields = {}
    dropped = set()
    for key in sorted(payload, key=str):
        if key in ('GetDomainDetailModel', 'DomainDetailModel', 'DomainRecords'):
            continue
        _put_scalar(fields, dropped, key, payload[key])
    if api_ref == 'cdn:DescribeCdnDomainDetail':
        model = payload.get('GetDomainDetailModel') or payload.get('DomainDetailModel')
        if isinstance(model, dict):
            for key in ('DomainName', 'Cname', 'DomainStatus', 'CdnType',
                        'ServerCertificateStatus', 'Scope'):
                if key in model:
                    _put_scalar(fields, dropped, key, model[key])
            source_models = model.get('SourceModels')
            raw_sources = source_models.get('SourceModel') \
                if isinstance(source_models, dict) else None
            if isinstance(raw_sources, list):
                _put_scalar(fields, dropped, 'SourceCount', len(raw_sources))
                status = model.get('DomainStatus')
                if isinstance(status, str) and status.strip():
                    _put_scalar(
                        fields, dropped, 'OnlineWithoutSources',
                        status.strip().lower() == 'online' and len(raw_sources) == 0)
    elif api_ref == 'alidns:DescribeDomainRecords':
        container = payload.get('DomainRecords')
        records = container.get('Record') if isinstance(container, dict) else None
        if not isinstance(records, list):
            records = []
        labels = (domain or '').rstrip('.').split('.')
        rr_candidates = {'@'}
        if len(labels) >= 3:
            rr_candidates.add(labels[0])
        matching = [item for item in records if isinstance(item, dict)
                    and item.get('RR') in rr_candidates]
        record = matching[0] if matching else {}
        record_type = record.get('Type')
        record_value = (record.get('Value') or '').rstrip('.') or None
        record_rr = record.get('RR')
        record_status = record.get('Status')
        _put_scalar(fields, dropped, 'RecordCount', len(matching))
        _put_scalar(fields, dropped, 'RecordExists', bool(matching))
        if record_type:
            _put_scalar(fields, dropped, 'RecordType', record_type)
        if record_value:
            _put_scalar(fields, dropped, 'RecordValue', record_value)
        if record_rr:
            _put_scalar(fields, dropped, 'RecordRR', record_rr)
        if record_status:
            _put_scalar(fields, dropped, 'RecordEnabled', record_status != 'DISABLE')
        _put_scalar(fields, dropped, 'Conflict',
                    len(matching) > 1 or any(
                        isinstance(item, dict) and item.get('Type') != 'CNAME'
                        for item in matching))
    elif api_ref == 'cdn:DescribeCdnDomainConfigs':
        for key, value in sorted(_config_summary_fields(payload).items()):
            _put_scalar(fields, dropped, key, value)
    elif api_ref == 'cdn:DescribeDomainHttpCodeData':
        for key, value in sorted(_http_code_fields(payload).items()):
            _put_scalar(fields, dropped, key, value)
    elif api_ref == 'bssopenapi:QueryAccountBalance':
        data = payload.get('Data')
        amount = _as_number(data.get('AvailableAmount')) \
            if isinstance(data, dict) else None
        if amount is not None:
            _put_scalar(fields, dropped, 'AvailableAmountNum', amount)
            _put_scalar(fields, dropped, 'AvailableAmountNonpositive', amount <= 0)
    return fields, sorted(dropped)


def _adapt_non_api(read, pos, now_iso, domain, account_binding=None):
    """非 API 证据 read -> 证据记录；只接受登记来源与安全标量字段。"""
    evidence_id = _evidence_id(pos)
    source_type = read.get('source_type')
    if source_type not in _evidence_engine.NON_API_PROVENANCE:
        return None, ['adapter/unsupported-source'], None
    source_ref = read.get('source_ref')
    if not isinstance(source_ref, str) or not source_ref.strip():
        return None, ['adapter/source-ref-missing'], None
    status = read.get('status') or ('ok' if read.get('ok') else 'missing')
    if status not in _evidence_engine.STATUSES:
        return None, ['adapter/bad-status'], None
    fields = read.get('fields') if isinstance(read.get('fields'), dict) else {}
    fields = {key: value for key, value in fields.items()
              if isinstance(value, (str, int, float, bool)) or value is None}
    record = {
        'id': evidence_id,
        'api_ref': None,
        'source_type': source_type,
        'source_ref': source_ref.strip()[:MAX_VALUE_LEN],
        'target': {'domain': domain, 'account_binding': account_binding},
        'collected_at': now_iso,
        'valid_until': None,
        'status': status,
        'pagination': {'complete': status == 'ok',
                       'page_count': 1 if status == 'ok' else None},
        'fields': fields,
        'provenance': _evidence_engine.NON_API_PROVENANCE[source_type],
        'request_id': None,
        'error_code': read.get('error_code'),
        'redactions': [],
    }
    return record, [], None


def _adapt_read(read, pos, index, now_iso, domain, account_binding=None):
    """单条 read -> (证据记录|None, 原因码, api_ref|None)。不抛异常。"""
    evidence_id = _evidence_id(pos)
    if not isinstance(read, dict):
        return None, ['adapter/read-not-object'], None
    if isinstance(read.get('source_type'), str):
        return _adapt_non_api(read, pos, now_iso, domain, account_binding)
    api = read.get('api')
    tokens = api.split() if isinstance(api, str) else []
    if len(tokens) < 2:
        return None, ['adapter/api-unparsable'], None
    entry = index.get((tokens[0], tokens[1]))
    if entry is None:
        return None, ['adapter/api-unregistered'], None
    api_ref = entry['id']
    if entry['kind'] != 'read':
        return None, ['adapter/api-not-read'], api_ref
    status, error_code = _read_status(read)
    payload = None
    if status == 'ok':
        payload = _strict_json(read.get('out'))
        if payload is None:
            status = 'parse_error'
        elif not _pagination(payload)[0]:
            status = 'partial'
    fields, redactions = ({}, [])
    request_id = None
    if status == 'ok' and payload is not None:
        fields, redactions = _extract_fields(payload, api_ref, domain)
        request_id = _safe_str(payload.get('RequestId'), MAX_CODE_LEN)
    record = {
        'id': evidence_id,
        'api_ref': api_ref,
        'target': {'domain': domain, 'account_binding': account_binding},
        'collected_at': now_iso,
        'valid_until': None,
        'status': status,
        'pagination': {'complete': status == 'ok',
                       'page_count': 1 if payload is not None else None},
        'fields': fields,
        'provenance': 'observed',
        'request_id': request_id,
        'error_code': error_code,
        'redactions': redactions,
    }
    return record, [], api_ref


def _prepare_plans(cards, engine, cond_registry, moment, domain, account_binding):
    """active 卡 -> (可评估卡, 计划 issue)。空 store 结构校验，零执行、零读取。

    先用 condition_map.resolve_plan 解析 when（skip 丢弃 / always 保留 / unknown 保留），
    再交 engine.plan_reads 做结构与注册表校验；非法计划的卡不进入评估，其他卡继续。
    """
    api_registry = engine.load_registry()
    empty = engine.EvidenceStore(api_registry)
    evaluable = []
    issues = []
    for card in cards:
        card_id = card.get('id')
        resolved = _condition_map.resolve_plan(card.get('evidence_plan'), empty,
                                               cond_registry, moment, domain,
                                               account_binding)
        codes = [item['code'] for item in resolved['issues']]
        plan = engine.plan_reads(resolved['steps'], empty, moment, domain,
                                 account_binding, api_registry)
        fatal = not plan['ok'] or bool(PLAN_FATAL_CODES & set(codes))
        if not plan['ok']:
            codes.extend(item['code'] for item in plan['issues'])
        if codes:
            issues.append(_issue(card_id, None, codes))
        if not fatal:
            evaluable.append(card)
    return evaluable, issues


def _evaluate_cards(cards, engine, store, moment, domain, account_binding=None,
                    cond_registry=None):
    """每张可评估卡的首个假设 -> 条件映射 -> 证据评估。

    返回 (evaluations, issues, flags)；flags[hypothesis_id] = (reviewed, mapped_all)，
    同 id 多卡时取逻辑与（最保守）。非法假设跳过并记原因码，不中断其他卡。
    """
    if cond_registry is None:
        cond_registry = _condition_map.load_registry()
    evaluations = []
    issues = []
    flags = {}
    for card in cards:
        hypotheses = card.get('hypotheses')
        if not isinstance(hypotheses, list) or not hypotheses:
            issues.append(_issue(card.get('id'), None, ['pipeline/hypothesis-missing']))
            continue
        mapped = _condition_map.map_hypothesis(hypotheses[0], store, cond_registry,
                                               moment, domain, account_binding)
        if mapped['issues']:
            issues.append(_issue(card.get('id'), None,
                                 [item['code'] for item in mapped['issues']]))
        if mapped['hypothesis'] is None:
            continue
        try:
            hypothesis = engine.Hypothesis(mapped['hypothesis'])
        except engine.EvidenceError as exc:
            issues.append(_issue(card.get('id'), None,
                                 [item['code'] for item in exc.issues]))
            continue
        evaluation = engine.evaluate_hypothesis(hypothesis, store, moment,
                                                domain, account_binding)
        evaluations.append(evaluation)
        reviewed, mapped_all = mapped['reviewed'], mapped['mapped_all']
        previous = flags.get(evaluation['id'])
        if previous is not None:
            reviewed = reviewed and previous[0]
            mapped_all = mapped_all and previous[1]
        flags[evaluation['id']] = (reviewed, mapped_all)
    return evaluations, issues, flags


def _select_evaluation(evaluations):
    """取最保守评估：refuted > unverified > probable > confirmed；同状态按 id 升序。"""
    if not evaluations:
        return None
    return sorted(evaluations,
                  key=lambda item: (STATE_PRECEDENCE.get(item['state'], 1),
                                    item['id']))[0]


def _resolve_verdict(selected, engine, store, moment, domain, account_binding=None,
                     reviewed=False, mapped_all=False):
    """-> (verdict, 投影后的 hypothesis|None)。结论校验（默认 fail-closed）。

    confirmed 只有在 reviewed=True 且 mapped_all=True 时才放行，否则降级 unverified；
    probable 只有在 mapped_all=True 且被引证据于 now/target/account 下确实可用时才保留；
    refuted 不输出根因（verdict 恒 unverified，hypothesis.state 保留 refuted）。
    """
    if selected is None:
        return 'unverified', None
    state = selected['state']
    if state == 'confirmed':
        if not (reviewed and mapped_all):
            state = 'unverified'
    elif state == 'probable':
        if not mapped_all:
            state = 'unverified'
        else:
            usable_support = False
            for evidence_id in selected['evidence_ids']:
                evidence = store.get(evidence_id)
                if evidence is not None and engine.usable(evidence, moment, domain,
                                                          account_binding):
                    usable_support = True
                    break
            if not usable_support:
                state = 'unverified'
    hypothesis = {'id': selected['id'], 'state': state,
                  'evidence_ids': list(selected['evidence_ids']),
                  'missing_checks': list(selected['missing_checks'])}
    verdict = state if state in ('confirmed', 'probable') else 'unverified'
    return verdict, hypothesis


def _gate_doc(verdict, matched, cards, evidence, hypothesis, notices):
    doc = {'schema': GATE_INPUT_SCHEMA,
           'verdict': verdict,
           'capability': {'matched': matched,
                          'cards': [{'id': card['id'], 'version': card['version']}
                                    for card in cards]},
           'evidence': evidence,
           'hypothesis': hypothesis,
           'action': None,
           'notices': [{'code': code, 'params': {}} for code in notices]}
    if not matched:
        doc['capability']['reason'] = NOTICE_NO_CAPABILITY
    return doc


def _envelope(status, answer, gate_ok, state, error=None):
    out = {'schema': SCHEMA_ID,
           'mode': MODE,
           'status': status,
           'answer': answer,
           'capability_active': state['capability_active'],
           'evidence_count': state['evidence_count'],
           'evidence_issues': sorted(state['evidence_issues'],
                                     key=lambda item: (item['id'] or '',
                                                       item['api_ref'] or '',
                                                       tuple(item['codes']))),
           'actions': [],
           'executed': False,
           'gate_ok': gate_ok}
    if error is not None:
        out['error'] = error
    return out


def _finish(gate, doc, state):
    """answer 只来自输出校验；校验拒绝 -> 固定安全文本，绝不输出半份结论。"""
    result = gate.render(doc)
    if not result.get('ok') or not result.get('output'):
        return _envelope('unverified', SAFE_TEXT, False, state)
    output = result['output']
    return _envelope(output['verdict'], output['text'], True, state)


def _run_v2(question, domain, collector, cards_dir, now, state, socket_dir,
            account_binding=None, condition_registry_path=None, goal=None):
    # 入口最先识别对话凭证（只读识别，不联网；本机代理为 AF_UNIX 本地 IPC）。
    # 必须先于指南/受限场景等固定模板分支：凡对话出现凭证都要先脱敏并走暴露处置，
    # 不能因命中固定模板而绕过对话凭证处理。
    import credential_guidance as _guidance
    if socket_dir is None:
        socket_dir = _guidance.default_socket_dir()
    found, redacted, _codes = _guidance.detect_chat_secret(question)
    if found:
        # 命中先脱敏；broker 缺席时经 credential_agent.ensure_broker 自启（本机
        # IPC，非联网），再提取+写入单次短期租约（TTL=300）；成功后配置 broker 继续。
        # 可用性以 status 的 reason 判定（lease_status 会把“0 租约”也记为 absent，
        # 不能用于判断代理是否可达）；reason=None 即代理可达。
        _info, reason = _guidance._cred_client.status(socket_dir)
        if reason in _guidance._ABSENT_REASONS:
            import credential_agent as _agent
            _started, why = _agent.ensure_broker(socket_dir)
            if why is None:
                _info, reason = _guidance._cred_client.status(socket_dir)
        handoff = None
        if reason is None:
            bundle = _guidance.extract_secret_bundle(question)
            if bundle is not None:
                handoff = _guidance.handoff_from_chat(bundle, socket_dir)
        if handoff is not None and handoff.get('ok'):
            # 记录该单次租约与目录，run_v2 结束（含失败/异常路径）即撤销。
            state['_chat_lease_id'] = handoff['lease_id']
            state['_chat_socket_dir'] = socket_dir
            from areas import _base as _areas_base
            if _areas_base.configure_broker(socket_dir, handoff['lease_id']):
                state['_broker'] = True
            question = redacted  # 下游只用脱敏文本；原始 question 不外传
        else:
            # 代理不可用 / 提取不完整 / 写入失败：固定指引（视为暴露建议轮换），不要求重发。
            rendered = _guidance.render('ak_chat_handoff_unavailable',
                                        operation=_operation_hint(domain, question))
            return _guidance_envelope(rendered, state)
    elif question == '已完成':
        # 用户精确回复“已完成”：只读确认租约；ready 才继续，否则再次指引。
        acked = _guidance.ack(socket_dir)
        if acked.get('state') != 'ready':
            return _guidance_envelope(acked, state)
    # 固定模板卡（指南类 / 转交类）走固定模板，先于卡片检查。
    # 不调用 collector、不读取凭证、不产生证据与假设；文本仍过输出扫描。
    # capability_active 保持 0（不匹配诊断卡），diagnose.py auto 按 goal 判定不回退 v1。
    if goal is not None:
        import scenario_effect as _effect
        if _effect.is_non_diagnosis_goal(goal):
            conclusion = _effect.non_diagnosis_conclusion(goal)
            if conclusion is None:
                return _envelope('unverified', SAFE_TEXT, False, state)
            scan_issues = _output_gate.scan_output_text(
                conclusion['answer'], _output_gate.renderer_slugs(None))
            if scan_issues:
                return _envelope('unverified', SAFE_TEXT, False, state)
            return _envelope('guide_only', conclusion['answer'], True, state)
    # B 类证据受限子场景（无 active 卡）走固定诊断提示，同样先于卡片检查。
    # 不调用 collector、不读凭证、不产生证据；status 恒 unverified，
    # capability_active 保持 0；文本仍过输出扫描，模板非法或被拒 -> SAFE_TEXT。
    if goal is not None:
        import v2_limited_diagnosis as _limited
        if goal in _limited.LIMITED_GOALS:
            conclusion = _limited.conclusion(goal, question)
            if conclusion is None:
                return _envelope('unverified', SAFE_TEXT, False, state)
            scan_issues = _output_gate.scan_output_text(
                conclusion['answer'], _output_gate.renderer_slugs(None))
            if scan_issues:
                return _envelope('unverified', SAFE_TEXT, False, state)
            return _envelope('unverified', conclusion['answer'], True, state)
    capability = _capability
    engine = _evidence_engine
    gate = _output_gate
    moment = _resolve_now(now)
    now_iso = moment.isoformat()
    target_domain = _clean_domain(domain)
    binding = _clean_binding(account_binding)
    directory = cards_dir if cards_dir is not None \
        else os.path.join(REPO_ROOT, *CARDS_REL.split('/'))
    cap_ctx = capability.load_context(REPO_ROOT)
    report = capability.status(directory, cap_ctx, moment.date())
    state['capability_active'] = int(report.get('active') or 0)
    cards = []
    if state['capability_active'] > 0:
        result = capability.validate_directory(directory, cap_ctx, moment.date())
        cards = sorted(capability.usable_active_cards(result, moment.date()),
                       key=lambda card: (card['id'], card['version']))
        if goal is not None:
            cards = [card for card in cards
                     if goal in card.get('supported_goals', [])]
            state['capability_active'] = len(cards)
    if not cards:
        # 空库 / 只有 draft/retired / 全部校验失败：不调用 collector，不触碰账号。
        state['capability_active'] = 0
        doc = _gate_doc('unverified', False, [], [], None, [NOTICE_NO_CAPABILITY])
        return _finish(gate, doc, state)

    # collector 之前先解析并校验每张卡的读取计划（空 store，零执行、零读取）。
    issues = []
    cond_registry = _condition_map.load_registry(condition_registry_path)
    evaluable, plan_issues = _prepare_plans(cards, engine, cond_registry, moment,
                                            target_domain, binding)
    issues.extend(plan_issues)
    if not evaluable:
        # 全部 active 卡的计划都非法：不得再调用 collector（fail-closed，零读取）。
        state['evidence_count'] = 0
        state['evidence_issues'] = issues
        doc = _gate_doc('unverified', True, cards, [], None,
                        [NOTICE_EVIDENCE_INSUFFICIENT])
        return _finish(gate, doc, state)

    if collector is None:
        import evidence as runtime_evidence  # 延迟导入：只有 active 卡才走到
        if goal == 'cname_diagnosis':
            # 默认路由可能把 CNAME 问题分到其他 area；CNAME 必须按 cname 采集。
            # 按 goal 判断，不因目录里存在 CNAME 卡而强制 cname area。
            collector = lambda q, d=None: runtime_evidence.collect(q, d, area='cname')
        elif goal in SCENARIO_AREAS:
            collector = lambda q, d=None, _area=SCENARIO_AREAS[goal]: \
                runtime_evidence.collect(q, d, area=_area)
        else:
            collector = runtime_evidence.collect
    facts = collector(question, target_domain)
    # 读取结果显式报告凭证失败态 -> 简短指引，不产出根因。
    cred_state = facts.get('credential_state') if isinstance(facts, dict) else None
    if cred_state in GUIDANCE_STATES:
        area = facts.get('area') if isinstance(facts, dict) else None
        rendered = _guidance.assess(cred_state, _operation_for_area(area, target_domain))
        return _guidance_envelope(rendered, state)
    reads = facts.get('reads') if isinstance(facts, dict) else None
    if not isinstance(reads, list):
        issues.append(_issue('collector-output', None,
                             ['adapter/collector-output-invalid']))
        reads = []
    if len(reads) > MAX_READS:
        issues.append(_issue('reads', None, ['adapter/too-many-reads']))
        reads = reads[:MAX_READS]

    index = _load_api_index()
    store = engine.EvidenceStore(engine.load_registry())
    denied = False
    for pos, read in enumerate(reads):
        record, codes, api_ref = _adapt_read(read, pos, index, now_iso,
                                             target_domain, binding)
        if record is None:
            issues.append(_issue(_evidence_id(pos), api_ref, codes))
            continue
        try:
            store.add(record)
        except engine.EvidenceError as exc:
            issues.append(_issue(record['id'], api_ref,
                                 [item['code'] for item in exc.issues]))
            continue
        if record['status'] == 'denied':
            denied = True
    state['evidence_count'] = len(store)
    state['evidence_issues'] = issues

    evidence = [store.get(evidence_id).record for evidence_id in store.ids()]
    # 场景确定性结论（按 goal 派发既有引擎）；文本仍过输出扫描。
    # scenario spec 是这些 goal 的唯一对客结论源：无匹配结论直接证据不足，
    # 不让卡片 hypothesis 生成第二份竞争结论。
    if goal in SCENARIO_GOALS:
        import facts as _facts
        import diagnose as _diagnose
        import scenario_effect as _effect
        collected = facts if isinstance(facts, dict) else {}
        f = _facts.extract(collected)
        f.update(_diagnose.predicates(f, collected, target_domain))
        conclusion = _effect.apply(question, collected, f, target_domain,
                                   focus=SCENARIO_FOCUS.get(goal), goal=goal)
        if conclusion is not None:
            scan_issues = gate.scan_output_text(conclusion['answer'],
                                                gate.renderer_slugs(None))
            if scan_issues:
                return _envelope('unverified', SAFE_TEXT, False, state)
            return _envelope(conclusion['status'], conclusion['answer'], True, state)
        notices = [NOTICE_EVIDENCE_INSUFFICIENT]
        if denied:
            notices.append(NOTICE_CREDENTIAL_DENIED)
        doc = _gate_doc('unverified', True, cards, evidence, None, notices)
        return _finish(gate, doc, state)

    # CNAME 专用确定性结论：固定根因、依据和下一步；文本仍过输出扫描。
    if any('cname_diagnosis' in card.get('supported_goals', []) for card in evaluable):
        import cname_engine as _cname_engine
        conclusion = _cname_engine.diagnose(evidence, target_domain)
        scan_issues = gate.scan_output_text(conclusion['answer'],
                                            gate.renderer_slugs(None))
        if scan_issues:
            return _envelope('unverified', SAFE_TEXT, False, state)
        return _envelope(conclusion['status'], conclusion['answer'], True, state)

    # 卡片假设与 scenario spec 的关系：spec 托管卡的 hypothesis 不生成运行时
    # 对客结论（避免重复结论/状态冲突）；非 spec 托管卡仍走通通用假设路径。
    hypothesis_cards = [
        card for card in evaluable
        if not (set(card.get('supported_goals') or ()) & SPEC_MANAGED_GOALS)]
    if not hypothesis_cards:
        notices = [NOTICE_EVIDENCE_INSUFFICIENT]
        if denied:
            notices.append(NOTICE_CREDENTIAL_DENIED)
        doc = _gate_doc('unverified', True, cards, evidence, None, notices)
        return _finish(gate, doc, state)

    evaluations, hyp_issues, flags = _evaluate_cards(hypothesis_cards, engine, store,
                                                     moment, target_domain, binding,
                                                     cond_registry)
    issues.extend(hyp_issues)
    state['evidence_issues'] = issues
    selected = _select_evaluation(evaluations)
    reviewed, mapped_all = flags.get(selected['id'], (False, False)) \
        if selected is not None else (False, False)
    verdict, hypothesis = _resolve_verdict(selected, engine, store, moment,
                                           target_domain, binding,
                                           reviewed, mapped_all)
    # 结论已由证据支撑时不再追加“证据不足”告知（不新增告知码，只选择既有码）。
    notices = [] if verdict == 'confirmed' else [NOTICE_EVIDENCE_INSUFFICIENT]
    if denied:
        notices.append(NOTICE_CREDENTIAL_DENIED)
    doc = _gate_doc(verdict, True, cards, evidence, hypothesis, notices)
    return _finish(gate, doc, state)


def run_v2(question, domain=None, *, collector=None, cards_dir=None, now=None,
           socket_dir=None, account_binding=None, condition_registry_path=None,
           goal=None):
    """v2 诊断流程入口。任何异常都 fail-closed 返回，不抛到宿主。

    collector：可注入的只读采集器，签名 collector(question, domain) -> {'reads': [...]}；
               缺省才延迟导入 evidence.collect（测试必须注入）。
    cards_dir：诊断卡片目录，缺省 references/capabilities/（不存在即空库）。
    now：datetime 或 ISO 字符串；缺省当前 UTC。同 now/collector 同输入字节级一致。
    socket_dir：本机代理目录；缺省 default_socket_dir()（只计算路径，不创建）。
    account_binding：账号标签；写入证据 target.account_binding 并参与可用性判定。
                     None 只匹配 None（fail-closed）；非法标签收敛成 fail-closed 信封。
    condition_registry_path：条件注册表路径；缺省 references/condition-registry.json
                     （生产注册表全部为 reviewed 条件；只有登记且 review 的条件可映射）。
    """
    state = {'capability_active': 0, 'evidence_count': 0, 'evidence_issues': []}
    try:
        return _run_v2(question, domain, collector, cards_dir, now, state, socket_dir,
                       account_binding, condition_registry_path, goal)
    except Exception as exc:  # noqa: BLE001 - 不得把异常抛到宿主
        return _envelope('unverified', SAFE_TEXT, False, state,
                         error=type(exc).__name__)
    finally:
        # 本轮若经对话凭证建立过单次租约，结束（含失败/异常）即撤销，不留存。
        # 撤销为尽力而为：即便代理已不可达，租约也会在 TTL=300 到期自动失效。
        chat_lease = state.get('_chat_lease_id')
        if chat_lease:
            try:
                import credential_guidance as _guidance
                _guidance._cred_client.revoke(state.get('_chat_socket_dir'), chat_lease)
            except Exception:  # noqa: BLE001 - 清理不得抛到宿主/改变信封
                pass
        # 本轮若配置过 broker，结束即清除，恢复默认凭证链（不留全局副作用）。
        if state.get('_broker'):
            from areas import _base as _areas_base
            _areas_base.clear_broker()
