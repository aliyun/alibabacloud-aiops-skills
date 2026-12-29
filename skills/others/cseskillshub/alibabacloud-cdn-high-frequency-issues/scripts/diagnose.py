"""确定性诊断引擎：路由→只读→事实→接地谓词→规则→对客模板→guardrails。

核心路径无LLM。防臆造硬约束：
- 每个谓词必须接地于「成功且可解析」的只读响应（facts.reads）；缺失数据≠否定事实。
- NotFound 与 权限/网络错误严格区分：前者→归属澄清，后者→unverified不下结论。
- 模板填充缺事实→fail-closed转兜底，绝不输出None/编造数值。
- 对客文本只用 API_LABEL 中文描述，禁止内部API名；整稿过 _guardrails.check_draft。
规则未命中→llm-fallback：代码组装受限prompt+代码校验输出，LLM仅填中间（见fallback.py）。
"""
import argparse, json, os, re, subprocess, sys
SDIR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SDIR)
import facts as F, _guardrails as G
import fallback as FB
import _tables as T
import runbook as RB
import _handoff as H, _session as S
import _purpose as P
import customer_report as CR
import v2_non_diagnosis as ND
import v2_limited_diagnosis as LD
from _turn_input import interpret
from pathlib import Path
PURPOSE_GUIDANCE=json.loads((Path(SDIR).parent/"references"/"intent-guidance.json").read_text(encoding="utf-8"))
from urllib.parse import urlsplit

RULES_DOC = json.load(open(os.path.join(SDIR, '..', 'references', 'diag-rules.json')))
RULES = RULES_DOC['rules']
import _doc_refs as DR
ANCHORS, _ANCHOR_VERDICT = DR.load_and_validate()


def extract_domain(text):
    """从客户原话提取首个域名/URL主机名（确定性，无LLM）。"""
    t = text or ''
    m = re.search(r'https?://([A-Za-z0-9][A-Za-z0-9.-]+\.[A-Za-z]{2,})', t)
    if m:
        return m.group(1).lower()
    m = re.search(r'(?:[\u4e00-\u9fff]|^|[\s（(：:])([a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,})', t, re.I)
    return m.group(1).lower() if m else None


def predicates(f, ev, domain):
    R = f.get('reads', {})

    def grounded(api):
        r = R.get(api, {})
        return bool(r.get('ok') and r.get('parse_ok'))

    detail_ok = grounded('describe-cdn-domain-detail')
    detail_err = R.get('describe-cdn-domain-detail', {}).get('err_code', '')
    detail_attempted = 'describe-cdn-domain-detail' in R
    cfg_ok = grounded('describe-cdn-domain-configs')
    bal_ok = grounded('query-account-balance')
    pkg_ok = grounded('query-resource-package-instances')
    pkgs = f.get('cdn_packages', [])
    scope = f.get('scope')
    avail = f.get('available_num')

    # 证书off：必须detail读取成功且字段明确为off（None/缺失不算off）
    cert_off = detail_ok and (f.get('cert_status') == 'off' or f.get('ssl_protocol') == 'off')
    # 欠费：可用额度<=0（现金0但有信用额度≠欠费）
    arrears = bal_ok and avail is not None and avail <= 0
    # 域名NotFound：仅当错误码明确NotFound/not-belong；其他错误单独走read_error
    nf = bool(domain) and detail_attempted and not detail_ok and (
        'NotFound' in detail_err or 'NotExist' in detail_err)
    re_ = bool(domain) and detail_attempted and not detail_ok and not nf
    # 无CDN包：读取成功+分页完整+过滤后为空
    no_pkg = pkg_ok and f.get('package_page_complete') and len(pkgs) == 0
    # 地域不匹配：包与scope均已读；region启发式（内地/国内/mainland vs 海外/overseas）
    def mainland(r):
        return bool(re.search(r'内地|国内|mainland|china', str(r), re.I)) and not re.search(r'非|海外|overseas|outside', str(r), re.I)
    def overseas(r):
        return bool(re.search(r'海外|overseas|非.*内地|outside', str(r), re.I))
    region_mismatch = False
    if pkg_ok and pkgs and detail_ok and scope:
        if scope == 'overseas':
            region_mismatch = f.get('package_page_complete') and all(mainland(p.get('region')) for p in pkgs)
        elif scope in ('domestic', 'cn-mainland'):
            region_mismatch = all(overseas(p.get('region')) for p in pkgs) and len(pkgs) > 0
    # 封顶下线：offline已读 + (描述提及封顶 或 配置读取成功且含cap类函数)
    cap_signal = ('封顶' in str(f.get('domain_description', ''))) or (
        cfg_ok and any(re.search(r'cap|封顶', str(fn.get('name', '')) + json.dumps(fn.get('args', {}), ensure_ascii=False), re.I) for fn in f.get('functions', [])))
    bps_ok = grounded('describe-domain-bps-data')
    peak = f.get('bps_peak')
    thr = T.THRESHOLDS['bandwidth_report_gbps'] * 1e9
    bps_below = bps_ok and peak is not None and peak < thr
    bps_above = bps_ok and peak is not None and peak > thr
    cap_offline = detail_ok and f.get('domain_status') == 'offline' and cap_signal
    _pb = f.get('probes') or {}
    return {
        'arrears': arrears, 'cert_off': cert_off, 'no_cdn_package': no_pkg,
        'region_mismatch': region_mismatch, 'scope_overseas': detail_ok and scope == 'overseas',
        'cap_offline': cap_offline, 'domain_not_found': nf, 'domain_read_error': re_,
        'bps_peak_below': bps_below, 'bps_peak_above': bps_above,
        'probe_origin': _pb.get('responsibility') == 'origin' and _pb.get('node_probed') and _pb.get('origin_probed'),
        'probe_cdn': _pb.get('responsibility') == 'cdn' and _pb.get('node_probed') and _pb.get('origin_probed'),
        'probe_tls_fail': _pb.get('tls', {}).get('ok') is False and detail_ok,
        'probe_hijack': bool((f.get('probes') or {}).get('hijack_suspect')),
        'probe_beian_origin': bool((f.get('probes') or {}).get('origin', {}).get('beian_block')),
        'probe_beian_cdn': bool((f.get('probes') or {}).get('node', {}).get('beian_block')) and (f.get('probes') or {}).get('origin', {}).get('ok') is True and (f.get('probes') or {}).get('origin', {}).get('status') in range(200,400),
    }


def match_rule(q, f, pred):
    priority=('domain_not_found','domain_read_error','probe_beian_origin','probe_beian_cdn','probe_origin','probe_cdn','probe_tls_fail')
    for r in sorted(RULES,key=lambda x:priority.index(x['when']['fact']) if x['when'].get('fact') in priority else len(priority)):
        w = r.get('when', {})
        if 'question' in w and not re.search(w['question'], q, re.I):
            continue
        if w.get('not_question') and re.search(w['not_question'], q, re.I):
            continue
        if 'fact' in w and not pred.get(w['fact']):
            continue
        if 'fact_exists' in w and f.get(w['fact_exists']) is None:
            continue
        return r
    ec = T.error_lookup(q)
    if ec:
        return {'id': 'errorcode-table', 'type': 'errorcode', 'verdict': ec['verdict'],
                'cause': ec['cause'], 'actions': [ec['action']], 'anchor': ''}
    return None


# 加速区域枚举 -> 对客展示（仅渲染层映射，不改事实/判定）。
_SCOPE_LABEL = {'overseas': '全球（不含中国内地）', 'domestic': '仅中国内地',
                'cn-mainland': '仅中国内地', 'global': '全球'}

# 规则对客文案（统一格式）：内容与 references/diag-rules.json 的 cause/actions/clarify
# 一一对应，仅做对客化改写；占位符与原模板相同，缺事实仍 fail-closed 转兜底。
# 字段：result 必填；finding/reason/actions/limits/followup 按需；next 必填（客户动作）。
RULE_COPY = {
 'quota-refresh': {
  'result': '已为您查询到当前账号的刷新/预热配额。',
  'finding': 'URL刷新每日{refresh_url_quota}条、剩余{refresh_url_remain}条；URL预热每日{preload_quota}条、剩余{preload_remain}条；目录刷新每日{dir_quota}条、剩余{dir_remain}条。',
  'actions': ['如需提升每日条数：配额中心→CDN→提交申请；接口调用频次为平台固定值，无法按单个账号调整。'],
  'next': '请您在配额余量内安排刷新预热；如需提额，请在配额中心提交申请。'},
 'arrears': {
  'result': '当前可用额度为零或负数，但仅凭余额还不能确认欠费停服。',
  'reason': '是否停服需要结合欠费账单与停服记录判断。',
  'actions': ['在费用中心核对欠费账单、停服记录和发生时间。'],
  'next': '请您在费用中心核对后，如仍有疑问请补充具体现象。'},
 'cert-off': {
  'result': '当前域名在 CDN 侧的证书配置为关闭状态。',
  'reason': '证书关闭会影响 HTTPS 访问，但这不单独证明本次访问失败的原因。',
  'actions': ['CDN控制台→域名管理→目标域名→HTTPS配置→上传/选择覆盖该域名的证书并开启',
              '保存后重新查询确认证书状态；在证书服务上传后仍需在 CDN 侧部署。'],
  'next': '请您按上述步骤部署证书后，用同一 HTTPS 地址复测。'},
 'no-cdn-package': {
  'result': '当前账号资源包共{package_total_count}个，其中没有 CDN/全站加速资源包，CDN 用量按量计费、无抵扣。',
  'reason': '已核对资源包清单，未找到可抵扣 CDN 用量的资源包。',
  'actions': ['如需抵扣：购买下行流量包（中国内地）或海外一口价包，地域需匹配',
              '资源包按账号生效、无需绑定域名，先到期先抵扣',
              '静态 HTTPS 请求数不在流量包抵扣范围'],
  'next': '请您按计费需求选择合适的资源包，并核对地域与计费项匹配。'},
 'package-region-mismatch': {
  'result': '当前账号资源包地域与域名加速区域不匹配（域名加速区域为{scope}），不匹配地域的流量不被抵扣。',
  'reason': '资源包只能抵扣与其地域匹配的用量。',
  'actions': ['核对资源包地域与域名加速区域（控制台→域名管理→加速区域）',
              '中国内地包仅抵扣内地下行流量；海外需非内地一口价包',
              '静态 HTTPS 请求数不在流量包抵扣范围'],
  'next': '请您核对资源包与加速区域的地域匹配，必要时更换匹配的资源包。'},
 'icp-overseas-scope': {
  'result': '该域名配置为仅海外加速；仅凭加速区域或 403 还不能确认备案拦截。',
  'actions': ['核对实际响应页面、加速区域与访问地点，再区分源站和节点。'],
  'next': '请您核对访问地点与响应内容后复测；如仍异常，请补充完整 URL 与报错截图。'},
 'handoff-business': {
  'result': '商务/合同/催办/专员跟进类诉求不属于 CDN 技术排查，需通过人工渠道处理。',
  'actions': ['通过人工客服或客户经理渠道反馈，附上已核实的情况与所需材料，并约定回复时限。'],
  'next': '请您从控制台支持入口或客户经理渠道联系人工支持。'},
 'consult-region-granularity': {
  'result': 'CDN 区域封禁为国家/大区级粒度，不支持省/市级。',
  'reason': '省级区域封禁需使用 WAF 3.0 或 ESA（中国境内支持省份，不支持地级市）。',
  'actions': ['如需省级限制：使用 WAF 3.0 区域封禁或 ESA；CDN 仅支持国家/大区粒度。'],
  'next': '请您按所需粒度选择对应产品配置区域封禁。'},
 'consult-refresh-quota-fixed': {
  'result': '刷新/预热接口调用频次与单次提交上限为平台固定值，无法按单个账号解除。',
  'reason': '每日 URL 刷新/预热条数配额与接口调用频次是两类限制：前者可在配额中心申请提额，后者为平台固定值。',
  'actions': ['每日条数提额：配额中心→CDN→提交申请。'],
  'next': '请您在配额中心提交每日条数提额申请，并在配额内安排调用。'},
 'consult-refund': {
  'result': '资源包退订不可逆，需要您自行操作；退订类型分为未生效退订、未使用全额退与非全额退订。',
  'reason': '已使用的资源包选非全额退订，退款金额为实付减去已消耗部分。',
  'actions': ['费用与成本控制台→订购订单→资源退订→资源包→选择退订类型',
              '已使用选非全额（退款=实付−已消耗）；未使用且 30 天内/生效前可全额退',
              '退订不可逆，请确认金额与影响后再操作'],
  'next': '请您核对退订类型与退款金额后，在费用与成本控制台自行完成退订。'},
 'consult-real-ip': {
  'result': '源站获取真实客户端 IP：读取 ali-cdn-real-ip 请求头，或 X-Forwarded-For 中首个非私网地址。',
  'actions': ['Nginx 可取 $http_ali_cdn_real_ip，或 X-Forwarded-For 首个非私网地址',
              '按源站类型配置取头方式，避免取到代理链中的错误地址'],
  'next': '请您按源站类型配置取头方式，并用一次实际访问核对取到的客户端 IP。'},
 'consult-cert-expiry': {
  'result': '证书到期或续期后，需在 CDN 侧重新部署才会生效。',
  'actions': ['在证书服务申请/续期覆盖该域名的证书',
              'CDN控制台→域名管理→HTTPS配置→切换新证书并重新查询确认'],
  'next': '请您完成续期与 CDN 侧部署后，用同一 HTTPS 地址复测。'},
 'consult-cert-match': {
  'result': '证书须覆盖加速域名；证书 SAN 域名与加速/绑定域名不一致会导致部署失败。',
  'actions': ['核对证书 SAN 列表包含加速域名（证书服务→证书详情）',
              '不匹配时：重新上传/申请覆盖该域名的证书并在 CDN 侧部署'],
  'next': '请您核对证书域名列表，必要时更换覆盖该域名的证书后复测。'},
 'consult-bill': {
  'result': '账单按地域与计费项聚合；下行流量、静态 HTTPS 请求数、按峰值带宽是不同的计费项。',
  'actions': ['费用中心→账单→按地域/计费项聚合核对',
              '资源包抵扣范围见官方抵扣说明；出账存在延迟属正常现象'],
  'next': '请您按地域与计费项核对账单明细。'},
 'consult-deduction-scope': {
  'result': '资源包抵扣按类型×地域×计费项矩阵判定。',
  'actions': ['下行流量包（中国内地）仅抵扣中国内地下行流量',
              '海外一口价包仅抵扣海外下行流量',
              '静态 HTTPS 请求数需静态 HTTPS 请求包；按峰值带宽计费不被流量包抵扣'],
  'next': '请您对照资源包类型、地域与计费项核对抵扣范围。'},
 'consult-cname-onboard': {
  'result': '接入失败常见于 CNAME 未生效、域名占用归属或 TXT 验证记录问题。',
  'reason': '这是接入环节的常见原因，具体需按下方步骤核对确认。',
  'actions': ['云解析 DNS→添加 CNAME 指向 CDN 分配值，并用 dig 验证生效',
              '域名占用：完成归属验证/解绑；TXT 验证：按控制台提示修正后重新验证'],
  'next': '请您按上述步骤核对解析与验证记录后复测接入。'},
 'consult-domain-state': {
  'result': '域名状态包括运行中、停用（手动/封顶/欠费）、配置下发中与 CNAME 待配置。',
  'actions': ['控制台→域名管理查看状态；停用时核对停用原因（手动/封顶/欠费）',
              'CNAME 待配置：在云解析添加 CNAME 指向 CDN 分配值并用 dig 验证'],
  'next': '请您在控制台查看域名当前状态，并按对应原因处理。'},
 'access-throttle-exclude': {
  'result': '此查询窗口内目标域名的带宽峰值为 {bps_peak_gbps} Gbps；不能据报备阈值排除限流。',
  'actions': ['对照故障窗口、域名限速配置、命中率及源站延迟逐项核对。'],
  'next': '请您按上述维度核对后复测；如仍异常，请补充故障时间与完整 URL。'},
 'access-throttle-review': {
  'result': '观测窗口内带宽峰值为 {bps_peak_gbps} Gbps；峰值本身不能证明限流。',
  'actions': ['查询到的带宽峰值已超过 10 Gbps 报备阈值，请核对是否已做突发报备',
              '查封顶/限流配置'],
  'next': '请您核对突发报备与封顶/限流配置后复测。'},
 'access-probe-hijack': {
  'result': '本地 DNS 存在劫持嫌疑（无关域名解析到同一 IP），本机探测结果无效。',
  'reason': '本地解析被干扰时，探测结果不能代表真实链路。',
  'actions': ['更换网络或使用公共 DNS 后复测。'],
  'limits': '本机劫持嫌疑下的探测结果不作为结论依据。',
  'next': '请您换网络或公共 DNS 复测后再反馈结果。'},
 'access-probe-origin': {
  'result': '节点直测正常而源站直测失败，问题环节在源站。',
  'actions': ['检查源站安全组、端口与服务状态', '在源站放行 CDN 回源 IP 段'],
  'next': '请您核对源站放行与服务状态后复测。'},
 'access-probe-cdn': {
  'result': '源站直测正常而节点直测异常，问题环节在 CDN 侧。',
  'actions': ['通过控制台支持入口提交节点 IP、响应头 EagleID 与发生时间，以便进一步核实。'],
  'next': '请您通过控制台支持入口提交上述信息以便进一步核实。'},
 'access-probe-tls': {
  'result': 'TLS 握手失败，指向 CDN 侧证书未部署或不匹配。',
  'actions': ['CDN控制台→域名管理→HTTPS配置部署覆盖该域名的证书', '确认 SNI 与证书链完整'],
  'next': '请您部署匹配证书后，用同一 HTTPS 地址复测。'},
 'consult-url-auth': {
  'result': 'URL 鉴权由应用服务端生成有效期内的签名 URL，客户端用该地址访问 CDN；密钥留在服务端。',
  'actions': ['核对 CDN 的鉴权类型、时间与签名参数，将服务端生成的完整 URL 返回给客户端',
              '用测试资源分别验证有效签名和过期签名的响应，排查编码或时间偏差'],
  'next': '请您按上述方式核对签名生成与验证结果。'},
 'consult-origin-config': {
  'result': '回源协议/端口/Host 配置与源站不匹配会导致回源失败。',
  'actions': ['CDN控制台→域名管理→回源配置核对协议/端口/Host',
              '绕过 CDN 直接访问源站测试以区分问题环节；确认源站监听与回源配置匹配'],
  'next': '请您核对回源配置与源站监听后复测。'},
 'consult-filing': {
  'result': '该现象指向备案接入或合规拦截；有备案号不等于备案已接入阿里云。',
  'actions': ['核对备案是否已接入阿里云（有备案号≠已接入）',
              '绕过 CDN 直接访问源站测试以区分问题环节；核对加速区域与备案匹配'],
  'next': '请您核对备案接入状态与加速区域后复测。'},
 'consult-selection': {
  'result': 'CDN/DCDN/ESA 能力边界不同：CDN 主打静态加速，DCDN 支持动态+静态，ESA 提供边缘安全+加速。',
  'actions': ['按业务选型：静态选 CDN、动态选 DCDN、边缘安全选 ESA',
              '省级区域封禁需 WAF/ESA；可参考官方产品对比文档'],
  'next': '请您按业务形态选择对应产品。'},
 'filing-responsibility': {
  'result': '源站直测也返回备案拦截，说明是源站自身合规拦截，而非 CDN 备案接入问题。',
  'actions': ['在源站侧完成合规/备案整改', 'CDN 侧无需变更'],
  'next': '请您完成源站侧整改后复测访问。'},
 'filing-cdn-access': {
  'result': '节点返回备案拦截而源站直测正常，指向 CDN 备案接入或加速区域问题。',
  'actions': ['完成备案接入阿里云，并确认加速区域包含中国内地', '接入完成后复测访问是否恢复'],
  'next': '请您完成备案接入后复测访问。'},
 'consult-ip-block': {
  'result': 'IP 封禁在账号级对全部域名生效；海量 IP 封禁为付费政企能力。',
  'reason': '账号级 IP 封禁通过官方封禁接口设置，对账号下所有域名生效。',
  'actions': ['控制台→访问控制→IP 黑/白名单',
              '账号级封禁对全部域名生效；海量 IP 封禁需政企付费能力'],
  'next': '请您在控制台访问控制中核对 IP 黑/白名单配置。'},
 'invalid-record-clarify': {
  'result': '目前只收到电话记录占位信息，还没有真实问题内容。',
  'next': '请您补充加速域名/URL、现象与开始时间（提供一项即可）。'},
 'usage-cap-offline': {
  'result': '域名当前处于停用状态，且存在用量封顶迹象，可能因封顶阈值触发自动下线。',
  'actions': ['控制台→域名管理→用量封顶核对阈值', '调整/解除封顶后观察状态是否恢复'],
  'next': '请您核对用量封顶配置与阈值。',
  'followup': '为便于进一步判断，请问您是否配置过用量封顶？'},
 'domain-not-in-account': {
  'result': '当前账号未找到该加速域名，未能核查到其配置。',
  'actions': ['确认域名归属账号（资源包/配置/配额均按账号生效）',
              '跨账号不共用；提供当前账号下的域名后再核查'],
  'next': '请您确认域名所属账号。',
  'followup': '为便于继续核查，请问您能否确认域名所属账号，或提供当前账号下的加速域名？'},
 'domain-read-error': {
  'result': '本次域名核查失败（权限、网络或限流原因），域名状态未知，暂不下结论。',
  'actions': ['稍后重试；如为权限问题，请授予 RAM CDN 只读权限',
              '凭证请您在本地终端自行配置；请勿在对话中发送密钥'],
  'next': '请您核对权限与网络后重试。'},
}

# errorcode-table（_tables.ERROR_CODE_MAP）对客文案：按原 cause 键一一对应。
ERRORCODE_COPY = {
 '域名不在当前凭证账号': {
  'result': '该域名不在当前账号下。',
  'next': '请您确认域名归属账号；跨账号资源不共用。'},
 'RAM权限不足': {
  'result': '当前凭证的 RAM 权限不足，相关查询未能完成。',
  'actions': ['为所用凭证授予 CDN 只读或对应权限策略后重试。'],
  'next': '请您补充授权后重试。'},
 '接口限流(瞬态)': {
  'result': '接口调用触发了瞬时限流。',
  'actions': ['稍后重试并适当降低调用频次。'],
  'next': '请您稍后重试。'},
 '回源超时/源站不可达': {
  'result': '该报错指向回源超时或源站不可达。',
  'actions': ['绕过 CDN 直接访问源站测试以区分问题环节；检查源站安全组、端口与回源超时配置。'],
  'next': '请您核对源站可达性后复测。'},
 '回源建连失败': {
  'result': '回源建连失败。',
  'actions': ['检查源站防火墙/安全组是否放行 CDN 回源 IP 段。'],
  'next': '请您核对源站放行配置后复测。'},
 '鉴权/防盗链/备案拦截': {
  'result': '403 可能来自鉴权、防盗链或备案拦截，需要逐项区分。',
  'actions': ['逐项核对 Referer 防盗链、URL 鉴权、ICP 备案与区域封禁配置。'],
  'next': '请您逐项核对后复测；如仍返回 403，请补充完整 URL 与响应截图。'},
 '节点/调度类错误': {
  'result': '该错误码属于节点/调度类问题，需要进一步核实。',
  'actions': ['记录响应头 EagleID 与客户端 IP，通过控制台支持入口提交以便进一步核实。'],
  'next': '请您通过控制台支持入口提交上述信息。'},
 'CDN不支持PATCH等方法': {
  'result': 'CDN 不支持 PATCH 等请求方法。',
  'actions': ['改用 CDN 支持的请求方法后重试。'],
  'next': '请您调整请求方法后重试。'},
 'CDN侧证书未部署/不匹配': {
  'result': '该报错指向 CDN 侧证书未部署或不匹配。',
  'actions': ['在 CDN 侧部署覆盖该域名的证书，并确认 SNI 配置。'],
  'next': '请您部署匹配证书后用同一地址复测。'},
 'CNAME未生效': {
  'result': 'CNAME 解析尚未生效。',
  'actions': ['在云解析添加/修正 CNAME 指向 CDN 分配值，并用 dig 验证生效。'],
  'next': '请您修正解析后复测。'},
}


def render(r, f, ev):
    """统一格式渲染：诊断结果 + 诊断报告 + 下一步：请您……。

    文案来自 RULE_COPY/ERRORCODE_COPY（与规则 cause/actions/clarify 对应）；
    占位符所需事实缺失 -> None（fail-closed 转兜底，与原实现一致）。
    """
    scal = {k: v for k, v in f.items() if not isinstance(v, (list, dict)) and v is not None}
    if isinstance(scal.get('scope'), str):
        scal['scope'] = _SCOPE_LABEL.get(scal['scope'], scal['scope'])
    copy = RULE_COPY.get(r['id'])
    if copy is None and r.get('type') == 'errorcode':
        copy = ERRORCODE_COPY.get(r['cause'])
    if copy is None:
        return None  # fail-closed：无对客文案映射→不渲染→转兜底
    try:
        vals = {k: (v.format(**scal) if isinstance(v, str)
                    else [x.format(**scal) for x in v])
                for k, v in copy.items()}
    except (KeyError, IndexError, ValueError):
        return None  # fail-closed：模板所需事实缺失→不渲染→转兜底
    labels = []
    for rd in ev.get('reads', []):
        if rd.get('ok'):
            parts = rd.get('api', '').split()
            lab = F.API_LABEL.get(parts[1] if len(parts) >= 2 else '', '')
            if lab and lab not in labels:
                labels.append(lab)
    if r.get('type') in ('consult', 'errorcode'):
        checked = '官方产品规则与文档'
    else:
        checked = labels[:3] or None
    reason = vals.get('reason')
    if not reason and r.get('type') not in ('consult', 'errorcode') and labels:
        reason = '该结论来自对您账号当前配置与用量数据的核查。'
    actions = list(vals.get('actions') or [])
    if r.get('anchor'):
        actions.append('官方文档参考：' + r['anchor'])
    # v3：链路与详情从 ev.reads 确定性派生（逐行步骤；失败项写未能核查+类别）；
    # 关键观测从已抽取事实 f 按白名单派生（脱敏，逐条换行）。
    # consult/errorcode 不读账号 -> 固定 guide-only 链路、无详情。
    if r.get('type') in ('consult', 'errorcode'):
        chain = CR.GUIDE_ONLY_CHAIN
        details = None
    else:
        recs = []
        for rd in ev.get('reads', []):
            parts = rd.get('api', '').split()
            short = parts[1] if len(parts) >= 2 else ''
            if short:
                recs.append({'api_ref': short,
                             'status': 'ok' if rd.get('ok') else 'error',
                             'error_code': rd.get('code') or ''})
        chain = CR.derive_chain(recs)
        details = CR.derive_details(recs, facts=f)
    return CR.build(result=vals['result'], checked=checked, finding=vals.get('finding'),
                    reason=reason, action_verify=actions or None, limits=vals.get('limits'),
                    next_step=vals['next'], followup=vals.get('followup'),
                    chain=chain, details=details)


def _append_note(answer, note):
    """把补充句插到结尾追问之前（无追问时追加为末行），保持追问恒为最后一行。"""
    lines = (answer or '').split('\n')
    if lines and lines[-1].endswith('？'):
        lines.insert(len(lines) - 1, note)
    else:
        lines.append(note)
    return '\n'.join(lines)


def retrieve_anchors(question, area):
    kw = FB._keywords(question)
    scored = []
    for x in ANCHORS:
        kws = ' '.join(x.get('keywords', []))
        hits = sum(1 for k in kw if k in kws)
        if area and x.get('area') == area:
            hits += 1
        if x.get('status')=='conflict-hold' or not x.get('verified'): continue
        if hits and any(k.lower() in kws.lower() for k in kw):
            scored.append((hits, x))
    scored.sort(key=lambda t: -t[0])
    return [x['url'] for _, x in scored if FB._allowed_host(x['url'].split('/')[2])][:3]


def _elliptical(q):
    """Only naming a mechanism and asking "what about under it" — no new requested outcome."""
    import re as _r
    return bool(_r.fullmatch(r'(?:那|那么|然后)?(?:这个|那个)?[A-Za-z\u4e00-\u9fff]{0,14}(?:下的?|方面|这块|这部分)?呢[？?。!！ ]*', q or ''))


def _is_followup(q, session):
    """改述/follow-up/收尾 判定(code): 共享活跃规则关键词 或 短follow-up 或 收尾; 新域名/强新场景不carry。"""
    import _trigger_route as TR
    if TR.is_greeting(q):
        return True
    if re.search(r'另外|换个|再问|不是这个|不是这|不是说|改问|其实',q or ''): return False
    if re.search(r'内地选项|无法设.*省|为什么只有.*选项|省份选项',q or ''): return session.get('active_key')=='consult-region-granularity'
    if re.fullmatch(r'(这个呢|那怎么办|然后呢|这一步呢|还是没有|还是不行|刚才那个)[？?。 ]*',q or ''): return True
    # Naming a mechanism and asking "what about under it" continues the active goal; it is not a new topic.
    if (session.get('active_answer') or session.get('active_key')) and re.fullmatch(r'(?:那|那么|然后)?(?:这个|那个)?[A-Za-z\u4e00-\u9fff]{0,14}(?:下的?|方面|这块|这部分)?呢[？?。!！ ]*',q or ''):
        return True
    key = session.get('active_key') or ''
    r = next((x for x in RULES if x['id'] == key), None)
    if r:
        grams = FB._keywords(r.get('cause', '') + ' ' + r.get('when', {}).get('question', ''))
        if len(grams & FB._keywords(q)) >= 2:
            return True
    return False


def _trigger_route_rank_sub(q):
    import _trigger_route as TR
    return TR.rank_sub(q, SDIR, slots=G.detect_known_slots(q))


def _scenario_hits(q):
    # Multi-turn topic switching uses the same object-gated recognition as the first turn.
    import _trigger_route as TR
    return TR.rank_sub(q, SDIR, slots=G.detect_known_slots(q))


def _chat_secret_prelude(question):
    """Redact credentials pasted in chat before any pipeline path runs.

    Returns (question_for_pipeline, early_output_or_None, lease_or_None). When
    the skill broker is reachable (or can be auto-started locally), the
    credential is written to a local single-use 300s lease and configured for
    this round; the caller revokes the
    returned lease when the round ends (main's try/finally below, and
    pipeline_v2's own finally for leases it creates directly). No
    process-exit-only revocation is registered here. Otherwise the fixed
    exposure guidance is returned and the diagnosis does not run.
    """
    try:
        import credential_guidance as CG
        found, redacted, _codes = CG.detect_chat_secret(question)
    except Exception:
        return question, None, None
    if not found:
        return question, None, None
    socket_dir = CG.default_socket_dir()
    try:
        _info, reason = CG._cred_client.status(socket_dir)
        if reason in CG._ABSENT_REASONS:
            import credential_agent as agent
            _started, why = agent.ensure_broker(socket_dir)
            if why is None:
                _info, reason = CG._cred_client.status(socket_dir)
        handoff = None
        if reason is None:
            bundle = CG.extract_secret_bundle(question)
            if bundle is not None:
                handoff = CG.handoff_from_chat(bundle, socket_dir)
        if handoff is not None and handoff.get('ok'):
            lease = {'socket_dir': socket_dir, 'lease_id': handoff['lease_id']}
            from areas import _base as B
            if B.configure_broker(socket_dir, handoff['lease_id']):
                return redacted, None, lease
            # 配置失败：本轮不使用该租约，立即尽力撤销，避免留有可用句柄。
            _revoke_chat_lease(lease)
    except Exception:
        pass
    try:
        rendered = CG.render('ak_chat_handoff_unavailable', operation='account_read')
        text = rendered.get('text') if isinstance(rendered, dict) else None
    except Exception:
        text = None
    if not isinstance(text, str) or not text:
        text = ('诊断结果：本轮未读取账号数据。\n\n诊断报告：\n原因解释：对话中出现的凭证已视为暴露，建议尽快禁用并重建。\n\n下一步：请您轮换凭证后重新发起核查。')
    early = {'mode': 'code', 'rule': 'credential-fail-closed', 'verdict': 'unverified',
             'answer': text, 'guardrails_pass': True, 'facts': {}, 'area': None,
             'session': {}, 'scenario': '需澄清',
             'intent': {'state': 'credential_exposed', 'scenario': '需澄清', 'goals': []}}
    return redacted, early, None


def _revoke_chat_lease(lease):
    """Round-end cleanup for a pre-pipeline chat lease (best effort, idempotent).

    A repeated revoke (already revoked/expired), a missing broker or a socket
    error must never raise to the host or change the returned envelope.
    """
    if not lease:
        return
    try:
        import credential_guidance as CG
        CG._cred_client.revoke(lease.get('socket_dir'), lease.get('lease_id'))
    except Exception:
        pass
    try:
        from areas import _base as B
        B.clear_broker()
    except Exception:
        pass


def run(question, domain=None, ev=None, session=None, *, session_id=None, active_probe=False):
    import _trigger_route as tr
    try:
        import credential_guidance as _CG
        _found, _redacted, _ = _CG.detect_chat_secret(question)
        if _found:
            question = _redacted
    except Exception:
        pass
    session=session if isinstance(session,dict) else {}; session.setdefault('intents',[])
    domain=domain.lower().rstrip('.') if domain else None
    if domain and session.get('domain')!=domain:
        awaited=session.get('awaited_evidence') if not session.get('domain') and interpret(question)[2]=='evidence_only' else None
        session.clear();session.update(intents=[],domain=domain)
        if awaited:session['awaited_evidence']=awaited
    import _action_turn as AT
    action_turn=AT.dispatch(question,session_id,session)
    if action_turn:
        for key in ('purpose_clarification','outcome_context','awaited_evidence'):session.pop(key,None)
        if session.pop('pending',None) and session_id:S.get('handoff',session_id,consume=True)
        return action_turn
    pending=session.pop('pending',None)
    def response(mode,rule,verdict,answer,**more):
        return dict(mode=mode,rule=rule,verdict=verdict,answer=answer,area=(ev or {}).get('area'),facts={},guardrails_pass=True,session=session,**more)
    if pending and session_id:
        choice=question.strip().upper(); action=H.respond(session_id,pending['name'],pending['offerId'],choice)
        if choice in ('A','B','取消','拒绝','CANCEL'):
            return response('code-handoff','handoff-choice','guide-only',action['answer'],handoff=action)
    if question.strip().upper() in ('A','B'):
        return response('code','no-pending-choice','unverified',CR.build(
            result='当前没有待确认的专项选择。',
            reason='专项选择只在收到对应指引卡后有效。',
            next_step='请您说明要继续处理的问题，或等待新的指引卡后再选择。'))
    original_question=question
    question,supplied,kind=interpret(question)
    if kind=='evidence_only' and session.get('awaited_evidence') in P.GOALS and (domain or supplied & {'U','H'}):
        return P.dispatch(question,session,PURPOSE_GUIDANCE,domain or 'provided',verified_target=domain,evidence=ev,resume_goal=session['awaited_evidence'])
    if kind in ('event','evidence_only'):
        session.pop('outcome_context',None);session.pop('awaited_evidence',None)
        session.pop('purpose_clarification',None)
        session.update(active_key=None,active_area=None,active_answer=None)
        if kind=='event':
            answer=CR.build(result='目前只收到通话状态记录，还无法确定您要解决的问题。',
                            next_step='请您说明这次希望解决的具体问题。')
        else:
            answer=CR.build(result='已收到您提供的材料。',
                            next_step='请您说明希望核查的现象或结果。',
                            followup='请问您希望核查哪一个现象或结果？')
        return response('code','input-needs-purpose','unverified',answer,scenario='需澄清',intent={'state':'necessary_clarification','goals':[],'evidence_types':sorted(supplied)})
    if session.get('active_answer') and _elliptical(question) and not re.search(r'另外|换个|再问|不是这个|改问|其实',question) and G.check_draft(session['active_answer'],'guide-only')['pass']:
        carried = {'mode':'code-carry','rule':session.get('active_key'),'verdict':'carry','answer':session['active_answer'],
                   'guardrails_pass':True,'facts':{},'area':session.get('active_area'),'session':session}
        cs=_scene_of_key(session.get('active_key'))
        if cs:carried['scenario']=cs;carried['intent']={'state':'carry_forward','goals':[]}
        return carried
    import _product as PR
    pkind,ppayload=PR.recognize(question)
    if pkind in ('ambiguous','other','dcdn-fault'):
        resp=PR.answer(pkind,ppayload,question)
        resp.update(area=None,facts={},guardrails_pass=True,session=session)
        return resp
    if not re.search(r'转人工|人工客服|售后电话|客服电话',question):
        purpose=P.dispatch(question,session,PURPOSE_GUIDANCE,domain or session.get('domain'),verified_target=domain,evidence=ev)
        if purpose:return purpose
    else:
        for key in ('purpose_clarification','outcome_context','awaited_evidence'):session.pop(key,None)
    ext=tr.external_signal(question)
    if ext and not (ext[0]=='EXTERNAL-refresh' and re.search(r'配额|剩余|提额|次数',question)):
        if ext[0]=='EXTERNAL-transfer':return response('code-handoff','external-transfer','guide-only',CR.build(
            result='如需人工协助，可以通过以下渠道联系。',
            next_step='请您在当前会话继续说明问题，或从控制台支持入口联系人工支持。'))
        action=H.offer(ext[0],session_id)
        if action['state']=='offered':session['pending']={k:action[k] for k in ('name','offerId')}
        return response('code-handoff',ext[0],'guide-only',action['answer'],handoff=action)
    if ev is None:
        from evidence import collect
        ev=collect(question,domain)
    if ev.get('area')=='billing-quota' and ev.get('credential_state') in ('read-error','cli-missing','denied','missing') and re.search(r'账单|扣费|流量费|费用',question) and not re.search(r'配额|限额',question):
        from areas import _base as B
        state=ev['credential_state']
        reason='账号数据读取失败，未能核实账单。' if state=='read-error' else B.credential_reason(state)
        return response('code','billing-check-unverified','unverified',CR.build(
            result='暂时无法核实账单，未能确认费用变化的原因。',
            reason=reason+'在没有账单与用量证据前，无法确认是哪个业务导致费用增长。',
            action_verify=['在费用与成本的账单明细中选相同长度的两个账期，按产品、计费项与地域比较差额',
                           '在 CDN 用量查询中对照相同时段各域名的下行流量与请求数',
                           '核对计费方式、抵扣记录和出账时间'],
            limits='请勿在对话中发送密钥。',
            next_step='请您按上述步骤核对账单与用量。'))
    if ev.get('credential_state')=='read-error':
        return response('code','account-read-error','unverified',CR.build(
            result='此次账号查询未成功，暂时无法判断实际配置或额度。',
            next_step='请您核对当前网络及控制台状态后重试。'))
    if ev.get('credential_state') in ('cli-missing','denied','missing'):
        from areas import _base as B
        return response('code','credential-fail-closed','unverified',B.credential_block(ev['credential_state']))
    if re.search(r'(?i)(?:我|本账号|当前|今天).{0,16}(?:配额|额度)|(?:配额|额度).{0,10}(?:剩|还|多少)',question) and not any(r.get('ok') and 'describe-cdn-user-quota' in r.get('api','') for r in ev.get('reads',[])):
        return response('code','quota-unread','unverified',CR.build(
            result='未能读取当前账号的实际配额，暂时无法给出剩余数值。',
            next_step='请您核对读取权限，或在控制台刷新预热页查看当前配额。'))
    if re.search('(?i)(?:VIP|节点).{0,6}(?:IP|地址)|VIP地址',question):
        return response('code','node-address','guide-only',CR.build(
            result='您要查询的是加速节点地址，与屏蔽 IP 是不同的问题。',
            reason='节点会随调度变化，单次 DNS 应答不代表全量节点。',
            limits='查询结果只代表当次调度，不能作为永久节点清单。',
            next_step='请您核对具体加速域名和查询时间后再查询节点地址。'))
    subs = _trigger_route_rank_sub(question)
    f = F.extract(ev)
    if active_probe and domain and ev.get('area') in ('access-diagnosis','domain-cert-config','consult-compliance-log') and f.get('domain_status') and f.get('cname') and ev.get('target_domain')==domain:
        from areas import access_probes as AP
        target=re.search(r'https?://[^\s，。；]+',original_question); parsed=urlsplit(target[0]) if target else None
        scheme=parsed.scheme if parsed and parsed.hostname==domain else 'https'
        path=(parsed.path or '/') if parsed and parsed.hostname==domain else '/'
        sources=f.get('sources') or []; cfg=f.get('reads',{}).get('describe-cdn-domain-configs',{})
        # Never assume an origin Host or protocol when an override might apply.
        origin=sources[0] if len(sources)==1 and cfg.get('parse_ok') and not any(any(k in str(fn.get('name','')).lower() for k in ('origin','host','back','sni')) for fn in f['functions']) else None
        f['probes']=AP.probe(domain,expected_cname=f['cname'],scheme=scheme,path=path,origin=origin)
    pred = predicates(f, ev, domain)
    f.update(pred)
    from scenario_effect import apply as _scenario_effect
    eff = _scenario_effect(question, ev, f, domain)
    if eff and G.check_draft(eff['answer'], eff['status'], require_head=False)['pass']:
        scal = {k: v for k, v in f.items()
                if not isinstance(v, (list, dict)) and v is not None}
        return {'mode': 'code', 'rule': 'scenario:' + eff['conclusion_id'],
                'verdict': eff['status'], 'answer': eff['answer'],
                'guardrails_pass': True, 'facts': scal, 'actions': [],
                'executed': False, 'area': ev.get('area'), 'session': session}
    r = match_rule(question, f, pred)
    if not r and subs:
        if len(subs)>1 and subs[0][0]==subs[1][0] and subs[0][2]!=subs[1][2]:
            return response('code','clarify-intent','unverified',CR.build(
                result='需要先区分两种情况，才能继续为您核查。',
                next_step='请您选择要先核查的方向。',
                followup='请问您希望先查'+subs[0][1]+'，还是'+subs[1][1]+'？'))
        import _decisive as DEC
        ask = DEC.missing(subs[0][1], original_question)
        if ask:
            session.update(active_key=None, active_answer=None)
            return response('code', 'decisive-clarify', 'unverified',
                            CR.build(result='目前还无法确认具体原因，需要您补充一项关键信息。',
                                     reason='缺少这项信息时无法区分问题环节，为避免给出错误结论，先向您确认。',
                                     next_step=ask),
                            scenario=tr.load_sub(SDIR)[subs[0][1]]['parent'],
                            intent={'state': 'necessary_clarification', 'goals': []})
        probes = f.get('probes')
        rans = RB.evaluate(subs[0][1], f, probes)
        if rans and G.check_draft(rans, 'guide-only')['pass']:
            # runbook 输出不得旁路输出校验：官方文档链接等仍需通过 output_gate 白名单。
            try:
                import output_gate as OG
                scan_issues = OG.scan_output_text(rans, OG.renderer_slugs(None))
            except Exception:
                scan_issues = ['output/scan-unavailable']
            if not scan_issues:
                session.update(active_key='runbook:'+subs[0][1],active_answer=rans,active_area=ev.get('area'))
                return {'mode': 'code-runbook', 'rule': 'runbook:' + subs[0][1], 'verdict': 'runbook', 'answer': rans,
                        'guardrails_pass': True, 'facts': {}, 'area': ev.get('area'), 'session': session}
    scal = {k: v for k, v in f.items() if not isinstance(v, (list, dict)) and v is not None}
    if r:
        session['active_key'] = r['id']; session['active_area'] = ev.get('area')
        if not any(i['key'] == r['id'] for i in session['intents']):
            session['intents'].append({'key': r['id'], 'area': ev.get('area')})
        session['intents'] = session['intents'][-3:]
        ans = render(r, f, ev)
        # A second label is not an independent intent. Only add a related, explicitly requested topic.
        if ans and re.search(r'另外|同时|还有|以及|而且',question):
            clauses=re.split(r'另外|同时|还有|以及|而且',question)
            for clause in clauses[1:]:
                second=match_rule(clause,{},{}); other=render(second,{}, {'reads':[]}) if second and second['id']!=r['id'] else None
                if other:
                    ans=_append_note(ans,'关于您提到的另一项：'+other.splitlines()[0].split('：',1)[1]);break
                if clause.strip():ans=_append_note(ans,'您还提到另一项情况；请您说明该项的具体现象，我们会分开核查。');break
        if ans:
            chk = G.check_draft(ans, 'guide-only')
            if chk['pass']:
                session['active_answer']=ans
                return {'mode': 'code', 'rule': r['id'], 'verdict': r['verdict'], 'answer': ans,
                        'guardrails_pass': True, 'facts': scal, 'area': ev.get('area'), 'session': session}
            s = G.scrub(ans)
            if G.check_draft(s, 'guide-only')['pass']:
                return {'mode': 'code', 'rule': r['id'], 'verdict': r['verdict'], 'answer': s,
                        'guardrails_pass': True, 'facts': scal, 'area': ev.get('area')}
        rule_failed = r['id']
    else:
        rule_failed = None
    # 末轮取向: 无规则命中时按会话状态 carry/switch, 不盲目落 fallback
    hits = _scenario_hits(question)
    new_strong = [h for h in hits if h[2].startswith('core:') and h[1] and (session.get('active_area') is None or h[2] != 'core:' + str(session.get('active_area')))]
    if domain and session.get('domain') and domain != session.get('domain'):
        session['active_answer'] = None; session['active_key'] = None
    session['domain'] = domain or session.get('domain')
    if session.get('active_answer') and not new_strong and _is_followup(question, session) and G.check_draft(session['active_answer'],'guide-only')['pass']:
        carried = {'mode': 'code-carry', 'rule': session.get('active_key'), 'verdict': 'carry',
                'answer': session['active_answer'], 'guardrails_pass': True, 'facts': scal,
                'area': session.get('active_area'), 'session': session}
        cs = _scene_of_key(session.get('active_key'))
        if cs: carried['scenario'] = cs; carried['intent'] = {'state': 'carry_forward', 'goals': []}
        return carried
    if new_strong:
        session['active_area'] = new_strong[0][2].split(':', 1)[1]
        session['active_key'] = None; session['active_answer'] = None
    if len(hits) >= 2 and session.get('active_answer'):
        session['multi'] = [h[1] for h in hits[:2]]
    anchors = retrieve_anchors(question, ev.get('area'))
    safe = FB.safe_answer(ev, f, anchors, question)
    recognized = None
    if hits:
        _sub = tr.load_sub(SDIR)[hits[0][1]]
        recognized = {'scene': _sub['parent'], 'sub_scenario': hits[0][1], 'request_kind': P.request_kind(original_question)}
    pkg = FB.build_prompt(question, ev, f, anchors, ev.get('area'),history=([{'previous_intent':session.get('active_key')}] if session.get('active_key') else []),intent=recognized)
    return {'mode': 'llm-fallback', 'rule': None, 'rule_failed': rule_failed, 'verdict': None,
            'answer': None, 'retrieved_anchors': anchors, 'facts': scal, 'area': ev.get('area'),
            'fallback': {'prompt': pkg, 'safe_answer': safe}, 'observed_account_fields':[k for k in ('cert_status','domain_status','scope','refresh_url_quota','available_num','package_total_count') if scal.get(k) is not None], 'session': session}


RULE_SCENE={
 'quota-refresh':'配额与开通','consult-refresh-quota-fixed':'配额与开通','quota-unread':'配额与开通',
 'billing-check-unverified':'计费流量','arrears':'计费流量','no-cdn-package':'计费流量','package-region-mismatch':'计费流量','consult-bill':'计费流量','consult-deduction-scope':'计费流量','consult-refund':'计费流量',
 'cert-off':'HTTPS证书','consult-cert-expiry':'HTTPS证书','consult-cert-match':'HTTPS证书','access-probe-tls':'HTTPS证书',
 'consult-ip-block':'鉴权防盗链','consult-url-auth':'鉴权防盗链','consult-region-granularity':'鉴权防盗链',
 'consult-filing':'备案合规','filing-responsibility':'备案合规','filing-cdn-access':'备案合规','icp-overseas-scope':'备案合规',
 'consult-selection':'使用咨询','node-address':'API日志','consult-real-ip':'API日志','handoff-business':'商务与合同','external-transfer':'无效/描述不清',
 'EXTERNAL-refresh':'缓存与刷新','EXTERNAL-traffic':'流量盗刷','consult-cname-onboard':'域名接入','consult-domain-state':'域名接入','usage-cap-offline':'域名接入',
 'consult-origin-config':'回源','access-probe-origin':'回源','access-throttle-exclude':'访问慢','access-throttle-review':'访问慢','invalid-record-clarify':'需澄清','clarify-intent':'需澄清'}

def _scene_of_key(key):
    """Scene of an already-recognized goal, so an elliptical follow-up keeps the customer's purpose."""
    import _trigger_route as tr
    key = key or ''
    if key in RULE_SCENE: return RULE_SCENE[key]
    if key.startswith('runbook:'):
        sub = tr.load_sub(SDIR).get(key.partition(':')[2])
        return sub['parent'] if sub else None
    if key.startswith('purpose:') and key.partition(':')[2] in P.GOALS:
        return P.GOALS[key.partition(':')[2]][1]
    return None


def dispatched_scene(out,question):
    import _trigger_route as tr
    rule=out.get('rule','') or ''
    if out.get('intent') and out.get('scenario'):return out['scenario']
    if rule in ('domain-delete-guide','activation-guide'):return '域名接入'
    if rule=='unsubscribe-guide':return '计费流量'
    if rule.startswith('guide:'):return '控制台操作'
    if rule in RULE_SCENE:return RULE_SCENE[rule]
    if rule.startswith('runbook:'):return tr.load_sub(SDIR)[rule.partition(':')[2]]['parent']
    if rule in ('domain-not-in-account','domain-read-error','credential-fail-closed','errorcode-table') or out['mode']=='llm-fallback':
        hits=tr.rank_sub(question,SDIR,slots=G.detect_known_slots(question))
        if hits:return tr.load_sub(SDIR)[hits[0][1]]['parent']
    return '需澄清'

CNAME_RE = re.compile(r'cname|解析', re.I)
CNAME_WRITE_RE = re.compile(
    r'(?:帮我|替我|给我|请你).{0,12}(?:修改|改|删除|添加|暂停|切换|启用|停用).{0,12}(?:cname|解析|记录)|'
    r'(?:修改|改|删除|添加|暂停|切换|启用|停用).{0,12}(?:cname|解析|记录)|'
    r'(?:cname|解析|记录).{0,12}(?:修改|改|删除|添加|暂停|切换|启用|停用)', re.I)

# 问题 -> goal 的确定性路由（顺序即优先级，CNAME 保持最先匹配）。
# 既有五类 active 场景（Referer/URL 鉴权/IP 地域/配额限流/403-404）排在前面，
# 新增四类 A 类场景（计费/证书/域名状态/回源）排在其后，避免抢占既有场景的明显问题。
# 新增四类内部按需求建卡顺序：计费 -> 证书 -> 域名状态 -> 回源。
SCENARIO_ROUTES = (
    ('cname_diagnosis', CNAME_RE),
    ('referer_diagnosis', re.compile(r'referer|防盗链|空referer', re.I)),
    ('url_auth_diagnosis', re.compile(r'url.?鉴权|auth_key|timestamp|签名过期|签名不生效', re.I)),
    ('ip_region_diagnosis', re.compile(r'ip.*(黑|白)名单|区域封禁|地域封禁', re.I)),
    ('quota_throttle_diagnosis', re.compile(r'配额|提额|限流|限速|封顶|刷新.*次数|预热.*次数|带宽.*(限|超|慢)', re.I)),
    ('http_code_diagnosis', re.compile(r'403|404|forbidden|not found|访问被拒', re.I)),
    ('billing_diagnosis', re.compile(r'抵扣|资源包|账单|扣费|计费|退款|退订|余额|用量明细|计费口径', re.I)),
    ('cert_diagnosis', re.compile(r'证书|SSL|TLS|SAN|续期|过期|部署失败', re.I)),
    ('domain_state_diagnosis', re.compile(r'域名占用|归属|TXT\s*验证|跳转|重定向|域名状态|域名接入', re.I)),
    ('origin_diagnosis', re.compile(r'回源|源站|回源端口|回源协议|回源Host|源站不可达|502|504', re.I)),
)

# 咨询意图线索与诊断症状线索（确定性，无 LLM）。
# 「含咨询线索 且 无诊断症状」时 C guide 优先于 SCENARIO_ROUTES，避免
# “文件存放在源站还是 CDN”“域名接入备案拦截怎么处理”这类咨询问法被
# 源站/域名接入 等诊断 pattern 抢占；含诊断症状时保持 SCENARIO_ROUTES 优先
# （如“境外用户访问慢怎么选源站”仍走 origin 诊断，不被 guide 抢占）。
# 口径：裸“拦截/攻击/防护”不算诊断症状（备案拦截、攻击防护边界是咨询问法），
# 只有 被拦截/拦截掉/被攻击/盗刷 等事件形态才算症状；“慢”算症状。
CONSULT_CUE_RE = re.compile(
    r'关系|区别|对比|怎么选|如何选|选型|边界|能力|支持哪些|是否支持|有哪些|是什么|怎么处理|还是')
DIAG_SYMPTOM_RE = re.compile(
    r'打不开|无法访问|访问不了|无法打开|无法使用|无法显示|不能正常访问|不可用|'
    r'报错|错误|失败|异常|超时|未生效|不生效|没生效|失效|'
    r'慢|卡顿|很卡|卡住|延迟|迟缓|缓慢|耗时|丢包|抖动|中断|挂了|不通|被拒|拒绝|'
    r'被拦截|拦截掉|被屏蔽|被封|封禁|被停|下线|停用|'
    r'盗刷|被刷|滥用|恶意|突增|被攻击|'
    r'过期|到期|不匹配|白屏|占用|冲突|违规|整改|'
    r'变回|还原|回滚|恢复原|缺失|缺段|少了|空文件|未生成|没有了|不见|找不到|灰色|'
    r'待配置|待验证|不一致|不一样|差异|对不上|超限|超额|耗尽|用完|不足|'
    r'403|404|401|500|502|503|504|522|5xx|[345]\d\d|'
    r'timeout|latency|slow|error|failed|miss', re.I)
# 明确“回源”语义 -> origin_diagnosis 优先于 ip_region_diagnosis
# （“回源IP白名单”是回源放行问题，不是 IP 地域封禁）；仅“IP 黑/白名单、区域封禁”
# 无回源语义时仍 ip_region_diagnosis，既有路由不回归。
ORIGIN_SEMANTIC_RE = re.compile(r'回源')


def route_goal(question):
    """问题 -> 卡 goal（确定性，无LLM）；未命中返回 None（auto 回退 v1）。

    三种卡：D 类明确意图（退订退款/违规整改/商务转交）优先于诊断 goal，
    直接走转交卡；C/D 其余命中只在既有诊断 goal 未命中时生效，
    保持 SCENARIO_ROUTES 的优先顺序，不抢占 10 张 active 诊断卡的明确问题。

    B 类证据受限子场景（无 active 卡）排在最后，只有既有诊断 goal 与
    C/D 都未命中时才返回 limited goal，给出固定诊断提示（不抢占既有路由）。

    优先级 D handoff > 咨询意图 guide（含咨询线索且无诊断症状）>
    SCENARIO_ROUTES（明确“回源”语义时 origin 优先于 ip_region）> 其余 C guide >
    B limited > None。咨询 guide 前置只覆盖「ND 已确定性命中 guide + 咨询线索 +
    无诊断症状」的问法，不抢占带症状的诊断问题；V1 回退口径不变。
    """
    text = question or ''
    non_diag = ND.route(text)
    if non_diag is not None and non_diag['card_kind'] == 'handoff':
        return non_diag['goal']
    # 明确咨询/指南意图（无诊断症状）先返回 C guide，避免被诊断 pattern 抢占。
    if non_diag is not None and non_diag['card_kind'] == 'guide' \
            and CONSULT_CUE_RE.search(text) and not DIAG_SYMPTOM_RE.search(text):
        return non_diag['goal']
    for goal, pattern in SCENARIO_ROUTES:
        if pattern.search(text):
            # 含明确“回源”语义的 IP 白名单问题走 origin，不走 ip_region。
            if goal == 'ip_region_diagnosis' and ORIGIN_SEMANTIC_RE.search(text):
                return 'origin_diagnosis'
            return goal
    if non_diag is not None:
        return non_diag['goal']
    limited = LD.route(text)
    if limited is not None:
        return limited['goal']
    return None


def choose_pipeline(requested, question, domain):
    """auto：命中诊断卡片场景且非 CNAME 写操作时走 v2，其余走 v1；显式选择优先。

    一般场景需有域名才走 v2；billing 为账号级查询，无域名也可走 v2。
    指南卡/转交卡（guide/handoff）不读账号证据，无域名也走 v2。
    B 类 limited 固定诊断提示同样不读账号证据，无域名也走 v2。
    无匹配 active 卡时 v2 会回退 v1（见 main），故此处仅决定是否尝试 v2。
    """
    if requested in ('v1', 'v2'):
        return requested
    goal = route_goal(question)
    if goal is None or CNAME_WRITE_RE.search(question or ''):
        return 'v1'
    if ND.is_non_diagnosis_goal(goal):
        return 'v2'
    if LD.is_limited_goal(goal):
        return 'v2'
    if domain or goal == 'billing_diagnosis':
        return 'v2'
    return 'v1'


def _carry_session(sid, key, area, answer, domain):
    """early_guide/v2：只写下一轮省略式追问所需的最小 carry 会话（dialog）。

    只更新 active_key/active_area/active_answer/domain/intents；answer 为空不写
    active_answer；不写 validation/facts 库。读写会话存储的异常口径与 v1 路径一致
    （_session.db 判定本机存储不安全时 fail-closed 抛出，不静默绕过）。
    """
    if not sid or not key: return
    previous=S.get('dialog',sid) or {}
    intents=list(previous.get('intents') or [])
    if not any(isinstance(i,dict) and i.get('key')==key for i in intents):
        intents.append({'key':key,'area':area})
    carry=dict(previous)
    carry.update(intents=intents[-3:],active_key=key,active_area=area,
                 domain=domain or previous.get('domain'))
    if answer: carry['active_answer']=answer
    S.save('dialog',sid,carry)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--question',required=True);ap.add_argument('--domain');ap.add_argument('--auto-domain',action='store_true');ap.add_argument('--session');ap.add_argument('--probe',action='store_true',help='Use only after the user authorizes contacting these public endpoints.')
    ap.add_argument('--pipeline',choices=('v1','v2','auto'),default='auto',help='auto=有域名且命中诊断卡片场景（CNAME/Referer/URL鉴权/IP地域/配额限流/403/404）走 v2、指南/转交卡无需域名也走 v2、其余走 v1（默认）；v2=强制 v2 流程；v1=强制现有确定性引擎')
    ap.add_argument('--cards',metavar='DIR',default=None,help='诊断卡片目录（仅 v2 使用；默认 references/capabilities）')
    ap.add_argument('--json',action='store_true',help='输出 JSON（两条流程默认即 JSON，此开关仅显式声明）')
    a=ap.parse_args()
    # 对话中主动粘贴凭证：先脱敏并走本机单次租约/固定暴露指引，任何流程都不接触原文。
    a.question, secret_early, chat_lease = _chat_secret_prelude(a.question)
    try:
        if secret_early:
            secret_early['scenario'] = dispatched_scene(secret_early, a.question)
            secret_early['intent'] = {'state': 'credential_exposed',
                                      'scenario': secret_early['scenario'], 'goals': []}
            print(json.dumps(secret_early, ensure_ascii=False))
            return
        dom=a.domain or (extract_domain(a.question) if a.auto_domain else None)
        # 配置变更请求统一先走 guide-only 固定指引，不读取账号、不执行写操作。
        import _action_turn as AT
        early_guide=AT.dispatch(a.question, a.session, {})
        if early_guide:
            early_guide['scenario']=dispatched_scene(early_guide,a.question)
            early_guide['intent']={'state':'guide_only','scenario':early_guide['scenario'],'goals':[],
                                   'request_kind':P.request_kind(a.question)}
            # early_guide：仅写最小 carry 会话（dialog），不写 validation/facts。
            _carry_session(S.scope(a.session),early_guide.get('rule'),early_guide.get('area'),
                           early_guide.get('answer'),dom)
            print(json.dumps(early_guide,ensure_ascii=False))
            return
        pipeline=choose_pipeline(a.pipeline,a.question,dom)
        if pipeline=='v2':
            # v2：仅写最小 carry 会话（dialog），不写 validation/facts；不执行动作；--probe 在本分支不使用。
            import pipeline_v2
            goal=route_goal(a.question)
            out_v2=pipeline_v2.run_v2(a.question,dom,cards_dir=a.cards,goal=goal)
            # guide/handoff 固定模板不依赖 active 卡（capability_active=0），
            # auto 不得因此回退 v1；诊断路径的回退口径保持不变。
            # B 类 limited 固定诊断提示同样不依赖 active 卡，auto 不回退 v1。
            if a.pipeline!='auto' or out_v2.get('capability_active',0)>0 \
                    or ND.is_non_diagnosis_goal(goal) or LD.is_limited_goal(goal):
                # auto 不回退：在 print 前写 carry（goal 未命中不写占位 key）；
                # 回退 v1 的路径由 v1 自身写会话，不重复写。
                _carry_session(S.scope(a.session),out_v2.get('rule') or ('v2:'+goal if goal else None),
                               out_v2.get('area'),out_v2.get('answer'),dom)
                print(json.dumps(out_v2,ensure_ascii=False,sort_keys=True))
                return
            # auto 且没有可用 active 卡：回退 v1，保证非卡片场景不回归。
        sid=S.scope(a.session);previous=S.get('dialog',sid) if sid else {}
        out=run(a.question,dom,session=previous,session_id=sid,active_probe=a.probe)
        out['scenario']=dispatched_scene(out,a.question)
        # A request that also owns another product keeps its CDN answer and gains an explicit boundary.
        import _product as PR
        pk,pp=PR.recognize(a.question)
        if pk=='mixed' and out.get('answer'):
            note=PR.boundary_note(pp)
            cand=_append_note(out['answer'],note)
            if G.check_draft(cand,out.get('verdict') or 'guide-only')['pass']:out['answer']=cand
        out.setdefault('intent',{'state':'existing_dispatch','scenario':out['scenario'],'goals':[]})
        out['intent']['request_kind']=P.request_kind(a.question)
        if sid:
            S.save('dialog',sid,out.pop('session',{}));S.save('validation',sid,{'anchors':out.get('retrieved_anchors',[]),'facts':out.get('facts',{}),'safe':out.get('fallback',{}).get('safe_answer'),'observed':out.get('observed_account_fields',[]),'fallback':out['mode']=='llm-fallback'})
        else:out.pop('session',None)
        print(json.dumps(out,ensure_ascii=False))
    finally:
        # prelude 单次租约随本轮结束撤销（覆盖 v1/v2、早退与异常路径）；撤销幂等、
        # 尽力而为，重复撤销或代理不可达不抛错。pipeline_v2 自身 finally 撤销不变。
        _revoke_chat_lease(chat_lease)
if __name__=='__main__': main()
