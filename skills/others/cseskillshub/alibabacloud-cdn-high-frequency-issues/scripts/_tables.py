"""数据即代码：verified 数据表集中于此；未验证能力绝不调用。

事实来源：官方文档/真实API响应核验。UNVERIFIED_CAPABILITIES 中的能力
不实现为任何调用/承诺，仅作边界说明。
"""
# 错误码/症状串 → 根因+动作（代码查表，模型无关）
ERROR_CODE_MAP = [
    (r'InvalidDomain\.NotFound|does not belong', '域名不在当前凭证账号', '确认归属账号/跨账号不共用', 'unverified'),
    (r'NoPermission|Forbidden\.RAM|ImplicitDeny', 'RAM权限不足', '授予CDN只读/对应写策略', 'unverified'),
    (r'Throttling|ThrottlingUser', '接口限流(瞬态)', '有界重试退避;降低调用频次', 'probable'),
    (r'(?<!\d)504(?!\d)|(?<!\d)502(?!\d)|origin timeout', '回源超时/源站不可达', '绑源站IP直测切割责任面;查安全组/端口/回源超时', 'probable'),
    (r'(?<!\d)522(?!\d)|回源建连失败', '回源建连失败', '查源站防火墙/安全组放行CDN回源段', 'probable'),
    (r'(?<!\d)403(?!\d)', '鉴权/防盗链/备案拦截', '切责任面:Referer/URL鉴权/ICP备案/区域封禁', 'probable'),
    (r'(?<!\d)612(?!\d)', '节点/调度类错误', '索EagleID+用户IP,转后端核实', 'unverified'),
    (r'x-swift-error|request parse', 'CDN不支持PATCH等方法', '改用支持方法;边界说明', 'confirmed'),
    (r'ERR_SSL|ssl.*alert|handshake failure', 'CDN侧证书未部署/不匹配', '部署覆盖该域名的证书+确认SNI', 'probable'),
    (r'CNAME.*待配置|待配置', 'CNAME未生效', '云解析添加/修正CNAME到CDN分配值+dig验证', 'probable'),
]
# 抵扣矩阵：包类型×地域×计费项 → 是否抵扣
DEDUCTION_MATRIX = [
    ('下行流量包(中国内地)', '中国内地', '下行流量', True),
    ('下行流量包(中国内地)', '海外', '下行流量', False),
    ('海外一口价包', '海外', '下行流量', True),
    ('海外一口价包', '中国内地', '下行流量', False),
    ('下行流量包', '任意', '静态HTTPS请求数', False),
    ('静态HTTPS请求包', '匹配地域', '静态HTTPS请求数', True),
    ('任意流量包', '任意', '按峰值带宽计费', False),
]
# 域名状态机
DOMAIN_STATE = {
    'online': '加速生效中',
    'offline': '已停用(手动/封顶/欠费);查停用原因',
    'configuring': '配置下发中;等待生效',
    'configure_failed': '配置失败;核对源站/证书/归属',
    'awaiting_cname': 'CNAME待配置;云解析添加CNAME',
}
# 可逆矩阵（动作类别数据源）
REVERSIBILITY = {
    'cert-deploy': ('reversible', 'basic-direct'),
    'origin-modify': ('reversible', 'basic-direct'),
    'auth-cache-rule': ('reversible', 'basic-direct'),
    'quota-application': ('reversible', 'basic-direct'),
    'stop-domain': ('reversible-high-risk', 'high-risk-consent'),
    'enable-domain': ('reversible-high-risk', 'high-risk-consent'),
    'delete-domain': ('irreversible', 'guide-only'),
    'delete-files-data': ('irreversible', 'guide-only'),
    'unsubscribe-refund': ('irreversible', 'guide-only'),
    'add-domain': ('activation', 'guide-only'),
}
# 阈值（官方/核验）
THRESHOLDS = {
    # 官方口径：按流量计费时，单个加速域名本自然月带宽峰值超过 10Gbps 属突发带宽，
    # 需提前至少3个工作日申请（CDN基础服务计费方式与规则）。
    # 来源：https://help.aliyun.com/zh/cdn/product-overview/billing-rules-of-basic-services
    'bandwidth_report_gbps': 10,
    'refresh_url_default_per_day': 10000,
    'preload_default_per_day': 1000,
}
# 未验证能力：绝不调用/承诺
UNVERIFIED_CAPABILITIES = (
    r'(省|市级|地级市).{0,6}(区域封禁|访问控制|粒度)', r'刷新.{0,8}(频次|次数).{0,8}(解除|调整|提额)',
    r'WebSocket', r'PATCH', r'(定时|按时间).{0,6}(切换|加速)', r'(跨账号|迁移).{0,6}(资源包|迁移)',
)
CONSOLE_PATHS = {
    'cert': 'CDN控制台→域名管理→目标域名→HTTPS配置',
    'origin': 'CDN控制台→域名管理→目标域名→回源配置',
    'refresh': 'CDN控制台→刷新预热',
    'quota': '配额中心→CDN',
    'refund': '费用与成本控制台→订购订单→资源退订',
    'cname': '云解析DNS→域名解析→添加CNAME',
}


def error_lookup(text):
    import re
    for pat, cause, action, verdict in ERROR_CODE_MAP:
        if re.search(pat, text or '', re.I):
            return {'cause': cause, 'action': action, 'verdict': verdict}
    return None


def deduction_rows():
    return ['%s×%s×%s→%s' % (a, b, c, '抵扣' if d else '不抵扣') for a, b, c, d in DEDUCTION_MATRIX]


def is_unverified(cap):
    import re
    return any(re.search(u, cap or '', re.I) for u in UNVERIFIED_CAPABILITIES)
