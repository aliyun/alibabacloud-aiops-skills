"""Read-only outcomes competing for the same technical terms. No cloud mutations."""
import re

def has(p,s):return re.search(p,s,re.I) is not None

# (family, primary scene, area, requested task, object)
GOALS={
 'access-records':('data','API日志','consult-compliance-log','获取请求明细','域名访问记录'),
 'usage-ranking':('data','API日志','consult-compliance-log','导出热门资源用量','域名运营统计'),
 'log-fields':('data','API日志','consult-compliance-log','确认字段与统计口径','实时日志字段'),
 'console-entry':('console','控制台操作','consult-compliance-log','找回产品入口','DCDN 控制台'),
 'protocol-capability':('protocol','使用咨询','consult-compliance-log','确认协议支持','标准 CDN 与 WebSocket'),
 'filing-scope':('policy','备案合规','consult-compliance-log','确认加速区域的先决条件','域名备案'),
 'package-binding':('policy','计费流量','billing-quota','确认抵扣适用范围','资源包与域名'),
 'domain-check':('dns','域名接入','domain-cert-config','核对归属或解析校验','校验记录而非缓存内容'),
 'domain-occupied':('dns','域名接入','domain-cert-config','定位占用来源','产品或账号的域名绑定'),
 'domain-migration':('dns','域名接入','domain-cert-config','了解跨账号迁入流程','已接入的 CDN 域名'),
 'product-feedback':('feedback','使用咨询','consult-compliance-log','提出改进建议','产品能力'),
 'region-comparison':('performance','访问慢','access-diagnosis','判断地域对性能的影响','客户端、边缘与源站'),
 'capacity-application':('capacity','配额与开通','billing-quota','提交计划容量报备','业务高峰流量'),
 'regional-incident':('performance','访问慢','access-diagnosis','定位地域访问质量','特定网络的资源请求'),
 'offline-event':('state','域名接入','domain-cert-config','核验意外停服的触发条件','域名状态和下线事件'),
 'redirect-outcome':('rules','控制台操作','domain-cert-config','核对重定向能力','客户端可见的跳转与规则条件'),
 'lifecycle-options':('state','控制台操作','domain-cert-config','区分停止服务的方式','域名和后续计费'),
 'cache-observation':('cache','缓存与刷新','access-diagnosis','验证资源是否命中','单次资源请求'),
 'media-evidence':('availability','访问异常','access-diagnosis','定位播放失败','媒体请求及错误信息'),
}

def recognize(s):
    if has(r'(?:不要|不用|无需)(?:开通|停用|删除|修改)|(?:请|给我|替我|帮我).{0,5}(?:立即)?(?:删除|停用|启用|部署证书|清缓存)',s):return None
    if has(r'(?:301|永久跳转|永久重定向)',s) and has(r'配置|设置|申请|改写|重写|原路径|旧路径',s):return 'redirect-outcome'
    if re.fullmatch(r'(?:请问|咨询一下|我想知道)?\s*(?:cdn(?:服务)?(?:怎么|如何|怎样)?(?:关掉|关闭|停掉)|(?:怎么|如何|怎样)(?:关闭|关掉|停掉)\s*cdn(?:服务)?|我想(?:关掉|关闭)\s*cdn(?:服务)?)\s*[呢啊吗?？。!！ ]*',s,re.I):return 'lifecycle-options'
    if has(r'建议|功能反馈|需求反馈|希望产品|希望(?:能)?(?:增加|新增|优化|支持)|能否增加',s) and has(r'参考|优化|改进|增加|新增|自动(?:化|配置)|产品建议',s) and not has(r'建议(?:买|我|如何|怎么|选择)|有什么建议',s):return 'product-feedback'
    if has(r'全站加速|dcdn',s) and has(r'后台|模块|控制台|入口|菜单|工作台',s) and has(r'没有|不见|找不到|不显示|从哪|在哪|如何进入|怎么进|消失',s):return 'console-entry'
    if has(r'websocket|(?<![a-z])wss(?![a-z])',s) and not has(r'dcdn|全站加速|esa',s) and has(r'支持|能力|能否|能用|未到|没到|没.*到达|能用吗|不通|连接失败|无法连接|❌|support',s):return 'protocol-capability'
    if has(r'备案|\bicp\b',s) and not (has(r'源站|服务器',s) and not has(r'cdn|加速区域|加速域名',s)) and has(r'全球|境外|海外|内地|国内|中国大陆',s) and has(r'能否|是否|可以|可否|需要|要求|必须|要不要|怎么办|能用|能开|能不能',s) and not has(r'拦截页|跳转|\b403\b|收到.{0,8}通知|提示违规',s):return 'filing-scope'
    if has(r'资源包|流量包|下行流量包',s) and has(r'绑定|重新绑|指定.{0,6}域名|单独.{0,7}配置|如何配置使用|怎么生效',s) and not has(r'未抵扣|没抵扣|扣错|多扣|退款|订单号',s):return 'package-binding'
    if has(r'跨账[号户]|其他账[号户]|另一[个]?账[号户]|新账[号户]',s) and has(r'迁入|迁移|转移',s) and has(r'域名|cdn',s):return 'domain-migration'
    if has(r'(?:域名|绑定|cdn).{0,18}(?:被占用|已被绑定|已绑定至其他)|解除占用',s):return 'domain-occupied'
    if has(r'cname|txt记录|泛域名|泛解析',s) and has(r'校验|验证|待配置|不生效|解析不对|主机记录|泛解析|记录值|满足要求',s) and not has(r'缓存(?:还是|仍然|刷新)|旧内容|预热失败|拦截|防护|封禁',s):return 'domain-check'
    if has(r'上量.{0,8}报备|带宽.{0,8}报备|活动.{0,8}报备',s):return 'capacity-application'
    if has(r'实时日志|日志字段',s) and has(r'自定义|header|按用户|用户统计|唯一用户',s):return 'log-fields'
    if has(r'热门\s*(?:url|资源)|top\s*(?:url|资源)|运营报表',s) and has(r'导出|查询|查看|统计|订阅|下载',s):return 'usage-ranking'
    if has(r'访问(?:数据)?明细|请求(?:数据)?明细|数据访问(?:明细|记录)|(?:导出|下载).{0,12}请求记录',s) and not has(r'账单|费用明细|账单实例',s):return 'access-records'
    if has(r'(?:被|自动|无故|反复|为什么.{0,6})(?:停用|停止|下线)|(?:阈值|封顶).{0,45}(?:打不开|停用|无法访问)|(?:打不开|无法访问).{0,55}(?:阈值|封顶)',s) and not has(r'日志服务|源站服务|证书服务',s):return 'offline-event'
    if has(r'(?:是否|有没有|有没|怎么确认|帮我看).{0,8}命中|hit还是miss',s) and not has(r'未命中原因|命中率|流量|计费',s):return 'cache-observation'
    if has(r'慢|延迟|卡顿|更快|快一些|好一些|性能',s) and has(r'海外|境外|跨境|香港|台湾|美国|日本|地区访问|国外|境内|不同地区',s) and not has(r'运营商.{0,8}封禁|白名单|只允许|禁止访问|限速',s):return 'region-comparison' if has(r'备份|备源|如果|换到|迁到|改到|部署在',s) else 'regional-incident'
    if has(r'视频|播放|播放器',s) and has(r'无法播放|不能播放|播不了|播放失败|不能看|卡住',s) and not has(r'403|404|证书错误|鉴权失败',s):return 'media-evidence'
    return None

def account_note(goals, domain, ev=None):
    """Return only verifiable fields for the target, never another account's domains."""
    if domain and (domain.lower().rstrip('.') in ('help.aliyun.com','www.alibabacloud.com','api.aliyun.com') or not re.fullmatch(r'(?=.{3,253}$)(?:[a-z0-9-]+\.)+[a-z]{2,}',domain,re.I)):return ''
    if not domain or not set(goals)&{'domain-check','offline-event','regional-incident','domain-occupied'}:return ''
    import json
    if ev is None:
        from areas import _base as B
        result=B.cli(['cdn','describe-cdn-domain-detail','--domain-name',domain])
    else:
        if ev.get('target_domain')!=domain:return ''
        result=next((r for r in ev.get('reads',[]) if r.get('api','').split()[-1:]==['describe-cdn-domain-detail']),{})
    if not result.get('ok'):
        from areas import _base as B
        code=result.get('code','');
        if 'NotFound' in code:return '当前账号未查到这个加速域名；不能据此判断其他账号或其他产品的绑定状态。'
        condition=B.credential_state(result)
        if condition in ('cli-missing','denied','missing'):return B.credential_block(condition).splitlines()[0].split('——')[-1].strip()
        return '当前账号未能读取此域名配置，下述是核对步骤，不是已验证结论。'
    try:data=json.loads(result.get('out','')).get('GetDomainDetailModel',{})
    except (ValueError,AttributeError,TypeError):return '域名配置响应不可核对，本轮不确认实际状态。'
    if not isinstance(data,dict) or str(data.get('DomainName','')).lower().rstrip('.')!=domain.lower().rstrip('.'):return '未核实返回配置属于目标域名，不据此下结论。'
    notes=[]
    if 'domain-check' in goals:
        cname=data.get('Cname','');
        if isinstance(cname,str) and re.fullmatch(r'(?=.{3,253}$)(?:[a-z0-9-]+\.)+[a-z]{2,}\.?',cname,re.I):
            match=_cname_match(domain,cname,ev)
            if match is True:notes.append('解析记录与 CDN 分配值一致；尚未验证公网解析。')
            elif match is False:notes.append('解析记录与 CDN 分配值不一致；尚未验证公网解析。')
            else:notes.append('解析记录与 CDN 分配值尚未完成比对；尚未验证公网解析。')
    if 'offline-event' in goals:
        status={'online':'运行中','offline':'已停用','configuring':'配置中'}.get(data.get('DomainStatus'))
        if status:notes.append('账号显示域名状态为“'+status+'”；单看状态不能认定触发原因。')
    if 'regional-incident' in goals:
        scope={'domestic':'仅中国内地','overseas':'全球（不含中国内地）','global':'全球'}.get(data.get('Scope'))
        if scope:notes.append('该域名配置的加速区域为“'+scope+'”；这是配置证据，不是慢的根因证明。')
    if 'domain-occupied' in goals:notes.append('当前账号能读取这个 CDN 域名；这不能证明其他应用的解绑已完成。')
    return ''.join(notes)


def _json_dict(text):
    try:
        import json
        value = json.loads(text) if isinstance(text, str) else None
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _cname_match(domain, assigned, ev):
    """Compare DNS CNAME records with the CDN-assigned value as a boolean.

    Returns True/False only when the target record can be identified from the
    supplied evidence; otherwise None. Raw record/CNAME values never leave this
    helper and are never included in customer text.
    """
    if not isinstance(ev, dict) or not isinstance(ev.get('reads'), list):
        return None
    zones = []
    records = []
    for read in ev['reads']:
        if not isinstance(read, dict) or not read.get('ok'):
            continue
        parts = str(read.get('api') or '').split()
        operation = parts[-1] if parts else ''
        payload = _json_dict(read.get('out'))
        if not isinstance(payload, dict):
            continue
        if operation == 'describe-domains':
            rows = (payload.get('Domains') or {}).get('Domain')
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict):
                        zone = str(row.get('DomainName') or '').strip().rstrip('.').lower()
                        if zone:
                            zones.append(zone)
        elif operation == 'describe-domain-records':
            rows = (payload.get('DomainRecords') or {}).get('Record')
            if isinstance(rows, list):
                records.extend(row for row in rows if isinstance(row, dict))
    if not records:
        return None
    target = str(domain or '').strip().rstrip('.').lower()
    zone = None
    for candidate in zones:
        if target == candidate or target.endswith('.' + candidate):
            if zone is None or len(candidate) > len(zone):
                zone = candidate
    if zone is None:
        for row in records:
            candidate = str(row.get('DomainName') or '').strip().rstrip('.').lower()
            if candidate and (target == candidate or target.endswith('.' + candidate)):
                if zone is None or len(candidate) > len(zone):
                    zone = candidate
    if zone is None:
        return None
    rr = '' if target == zone else target[:-(len(zone) + 1)]
    expected = assigned.strip().rstrip('.').lower()
    values = []
    for row in records:
        if str(row.get('Type') or '').strip().upper() != 'CNAME':
            continue
        record_rr = str(row.get('RR') or '').strip().rstrip('.').lower()
        if rr == '':
            if record_rr not in ('', '@'):
                continue
        elif record_rr != rr and record_rr != target:
            continue
        value = str(row.get('Value') or '').strip().rstrip('.').lower()
        if value:
            values.append(value)
    if not values:
        return None
    return all(value == expected for value in values)
