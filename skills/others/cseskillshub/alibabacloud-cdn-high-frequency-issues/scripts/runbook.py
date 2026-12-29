"""Evidence-based diagnostic playbooks（统一对客格式渲染）."""
import json, os
import customer_report as CR
SDIR = os.path.dirname(os.path.abspath(__file__))
RUNBOOKS = json.load(open(os.path.join(SDIR, '..', 'references', 'runbooks.json')))['runbooks']

# 简写 cause -> 对客结论句（与 runbooks.json 分支一一对应，仅做对客化改写，
# 不新增事实；未登记的完整句 cause 走 CR.polish 通用对客化）。
_RESULT_COPY = {
 '证书状态off未部署': '当前域名在 CDN 侧的证书状态为关闭，尚未部署。',
 '证书续期问题': '您咨询的是证书续期问题；证书续期后需在 CDN 侧重新部署才会生效。',
 '节点正常源站直测失败→源站责任': '节点直测正常而源站直测失败，问题环节在源站。',
 '源站正常节点异常→CDN责任': '源站直测正常而节点直测异常，问题环节在 CDN 侧。',
 '回源5xx待责任面切割': '回源 5xx 还需区分问题出在源站还是 CDN，请按下方步骤核对。',
 '回源白名单问题': '该问题指向源站对 CDN 回源 IP 的放行配置，请按下方步骤核对。',
 'CNAME未生效/解析未切': 'CNAME 解析尚未生效或未切换到 CDN 分配值。',
 '解析问题': '该问题属于 CNAME 解析配置范畴，请按下方步骤核对。',
 '抵扣范围矩阵': '资源包抵扣按类型×地域×计费项矩阵判定。',
 '抵扣按类型×地域×计费项矩阵': '资源包抵扣按类型×地域×计费项矩阵判定。',
 '选型对比': 'CDN 适合静态加速，DCDN 支持动态+静态，ESA 提供边缘安全+加速。',
 'CDN静态/DCDN动态+静态/ESA边缘安全+加速;省级区域封禁需WAF/ESA': 'CDN 适合静态加速，DCDN 支持动态+静态，ESA 提供边缘安全+加速；省级区域封禁需 WAF/ESA。',
 '日志/监控/报表口径': '离线日志、实时日志与运营报表的生成时效和保留期各不相同。',
 '离线日志8h延迟/仅31天;实时日志投SLS;运营报表n+1需提前开启;真实IP取ali-cdn-real-ip/X-Forwarded-For': '离线日志约 8 小时延迟、仅保留 31 天；实时日志需投递到日志服务；运营报表次日生成且需提前开启；真实客户端 IP 取 ali-cdn-real-ip 或 X-Forwarded-For。',
 'URL鉴权签名': 'URL 鉴权需按鉴权类型生成带签名的 URL，并处理有效期与重签。',
 'URL鉴权按类型生成带签名URL,处理有效期与重签': 'URL 鉴权需按鉴权类型生成带签名的 URL，并处理有效期与重签。',
 '防盗链配置': '该问题指向 Referer 防盗链配置，请按下方步骤核对。',
 'IP/区域封禁粒度': 'IP 黑/白名单分账号级与域名级；区域封禁为国家/大区粒度，省级需 WAF/ESA。',
 'IP黑/白名单账号级或域名级;区域封禁国家/大区;省级需WAF/ESA': 'IP 黑/白名单分账号级与域名级；区域封禁为国家/大区粒度，省级需 WAF/ESA。',
 '配额口径': '每日 URL 刷新/预热条数可在配额中心提额；接口调用频次/单次上限为平台固定值。',
 '每日URL刷新/预热条数可配额中心提额;API调用频次/单次上限平台固定不可单用户调': '每日 URL 刷新/预热条数可在配额中心提额；接口调用频次/单次上限为平台固定值，无法按单个账号调整。',
 '商务转交': '商务/合同/催办/优惠类诉求不属于 CDN 技术排查，需通过商务/客户经理渠道处理。',
 '商务/合同/催办/优惠属非CDN技术,转商务/客户经理': '商务/合同/催办/优惠类诉求不属于 CDN 技术排查，需通过商务/客户经理渠道处理。',
 '控制台入口/权限': '按钮灰色或找不到入口，多为配置未生效或权限不足。',
 '源站直测亦拦截→源站自身合规': '直接访问源站也被拦截，说明是源站自身合规拦截。',
 '访问异常待探针/只读消歧,不猜': '目前还无法确认访问异常的具体环节，需要进一步核对。',
 '源站责任(直测失败节点正常)': '直接访问源站测试失败而节点正常，问题环节在源站。',
 'CDN责任(源站正常节点异常)': '源站正常而节点异常，问题环节在 CDN 侧。',
 'TLS握手失败→证书未部署/不匹配': 'TLS 握手失败，指向证书未部署或不匹配。',
 'SAN不匹配': '该问题指向证书 SAN 域名与加速域名不匹配，请按下方步骤核对。',
 'TLS握手失败→证书链不全/SNI/未部署': 'TLS 握手失败，指向证书链不全、SNI 或证书未部署。',
 '占用/归属': '该问题指向域名被其他账号占用或归属未验证，请按下方步骤核对。',
 'TXT验证': '该问题指向 TXT 验证记录误删或未生效，请按下方步骤核对。',
 '账单口径': '账单按地域/计费项聚合；下行流量、静态 HTTPS 请求数、峰值带宽为不同计费项。',
 '账单按地域/计费项聚合;下行/静态HTTPS/峰值带宽为不同计费项': '账单按地域/计费项聚合；下行流量、静态 HTTPS 请求数、峰值带宽为不同计费项。',
 '退订仅指引': '退订不可逆，需要您自行操作；已使用的资源包选非全额退订（退款=实付−已消耗）。',
 '跨境/区域慢': '跨境/区域访问慢与链路距离相关；请核对加速区域与用户地域是否匹配。',
 '跨境/区域访问慢属链路预期;加速区域与用户地域不匹配': '跨境/区域访问慢与链路距离相关；请核对加速区域与用户地域是否匹配。',
 '预热/带宽/限流': '该问题可能与预热不足、Range 回源或命中率相关，请按下方步骤核对。',
 '慢因预热不足/Range/命中率': '访问慢可能与预热不足、Range 回源或命中率相关，请按下方步骤核对。',
}

# 简写动作/验证 -> 对客步骤（仅对客化改写，不新增事实）。
_STEP_COPY = {
 '续期+CDN切换+回读': '在证书服务续期后，于 CDN 侧切换新证书并重新查询确认生效',
 'CDN侧切换新证书+回读': '在 CDN 侧切换新证书并重新查询确认生效',
 'CNAME+dig验证': '在云解析添加 CNAME 指向 CDN 分配值，并用 dig 验证生效',
 '放行回源段+直测': '在源站放行 CDN 回源 IP 段后，直接访问源站测试确认',
 '静态CDN/动态DCDN/安全ESA': '按业务选型：静态选 CDN、动态选 DCDN、边缘安全选 ESA',
 '离线8h/31天;实时SLS;报表n+1': '离线日志约 8 小时延迟、保留 31 天；实时日志投递到日志服务；运营报表次日生成',
 '核对类型/地域/计费项': '核对资源包类型、地域与计费项是否匹配',
 '签名逻辑+有效期+重签': '按官方签名逻辑生成签名 URL，处理有效期与重签',
 'dig验证;排除同名A记录冲突': '用 dig 验证 CNAME 生效，并排除同名 A 记录冲突',
 'dig CNAME生效': '用 dig 确认 CNAME 解析生效',
 'dig确认生效后重新验证': '用 dig 确认解析生效后重新验证',
 '修正TXT+dig+重验': '修正 TXT 记录，用 dig 确认生效后重新验证',
 '源站直测恢复': '直接访问源站测试，确认访问恢复正常',
 '源站放行后直测': '源站放行后直接访问源站测试确认',
 '命中率回升': '确认缓存命中率回升',
 '账单抵扣明细': '在账单中核对抵扣明细',
 '回读新证书生效': '重新查询确认新证书生效',
 '提供域名/URL+状态码+时间;或授权只读核查': '提供完整加速域名/URL、状态码与发生时间，以便继续核查',
}


def _step(text):
    return _STEP_COPY.get(text, CR.polish(text))


def _pred(when, f, probes):
    for k, v in (when or {}).items():
        if k == 'probe':
            if (probes or {}).get('responsibility') != v:
                return False
        elif k == 'tls_fail':
            if not ((probes or {}).get('tls', {}).get('ok') is False):
                return False
        elif k == 'cert_off':
            if f.get('cert_status') != 'off':
                return False
        elif k == 'domain_offline':
            if f.get('domain_status') != 'offline':
                return False
        elif k == 'cname_missing':
            if not (f.get('cname') and not f.get('cname_ok', True)):
                return False
        elif k == 'bps_above':
            if not f.get('bps_peak_above'):
                return False
        elif k == 'fact':
            if not f.get(v):
                return False
        else:
            return False
    return True


def evaluate(sub, f, probes=None):
    rb = RUNBOOKS.get(sub)
    if not rb:
        return None
    for br in rb['branches']:
        if _pred(br.get('when'), f, probes):
            return _render(rb, br)
    return _render(rb, rb['default'])


def _render(rb, br):
    result = _RESULT_COPY.get(br['cause'], CR.polish(br['cause']))
    steps = [_step(a) for a in br['actions']]
    for v in rb.get('verify') or []:
        steps.append('完成后核对：' + _step(v))
    if br.get('anchor'):
        steps.append('官方文档参考：' + br['anchor'])
    return CR.build(result=result, action_verify=steps,
                    next_step='请您按上述步骤操作或核对后复测；如仍异常，请补充具体现象与发生时间。')
