#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""客户端与授权域（本轮未实现子场景）：诚实兜底，不硬答。"""
from areas._stub import run as _run


def run(customer_text, lookups=None, underspecified=False, domain_scores=None):
    return _run("access", customer_text, lookups, underspecified, domain_scores)

def run_ak_leak(customer_text, lookups=None, evidence_text=None, **kwargs):
    """AK泄露与异常子账号（排查类）。官方 。

    只读：禁用/删除 AK/删除异常 RAM 用户仅引导（）；不索要凭据（）；入侵根因调查转派（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="ak-leak")
    cap = capability_check(customer_text)
    wants_proxy = any(k in (customer_text or "") for k in ("帮我禁用", "代禁用", "帮我删除", "代删", "帮我改密码"))
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sts GetCallerIdentity", "purpose": "凭证身份/账号作用域定界"},
            {"api": "ActionTrail LookupEvents", "purpose": "AK 调用事件/异常 RAM 用户创建溯源（影响面）",
             "params": {"LookupAttribute.1.Key": "ServiceName", "LookupAttribute.1.Value": "Ram"},
             "note": "ServiceName 非合法参数名，须 LookupAttribute.n.Key/Value（经验）"}]
    steps = ["告警还原四要素：AK 标识／异常分类／异常 IP／时间；先分清「AK 异常调用」与「主机登录」两类对象",
             "异常分类「异常的创建高权限子账户行为」＝AK 可能已泄露；处置＝删除已冻结异常 RAM 用户＋禁用非必要 AK＋轮转",
             "身份权限定界：AK 权限＝所属用户权限；主账号 AK 等同完全管理权限且无法条件限制；建议控制台访问 RAM 用户开 MFA",
             "影响面判定：调用是否成功＋是否只读——调用全失败→未造成资损不升级入侵事件；全 Describe 只读→云上资源未被改动",
             "因果链核实：异常 RAM 用户 CreateDate 与操作审计 eventTime 一致＝因果链判据；必须先问「该 AK 是否仍在业务使用」再谈禁用（禁删前置）",
             "处置顺序（，仅引导）：先建新 AK 替换到业务并验证正常→再禁用已泄露 AK；禁用立即生效但禁用后仍可能收到告警",
             "经验：禁用≠止告警，失败调用同样出告警，告警存在性不能当入侵成功证据；点「告警处理」≠处置完成，AK 泄露须修改更换 AK",
             "经验：账号类型选择以「主账号 AK 是否已整改」为分水岭（已整改用 RAM 用户、未整改继续云账户）",
             "能力边界 ：入侵根因调查/失陷取证属本地调查技能，本技能转派；应用层手机号泄露属代码脱敏非 SAS 基础设施检测范围须能力边界纠偏",
             "处置前后果告知（经验红线补齐）：禁用/删除 AK、删除异常 RAM 子账号前须确认业务影响＋告知不可逆后果",
             "自验：操作审计核对异常调用是否停止、异常 RAM 用户是否已删除、新 AK 业务是否正常"]
    ctx = (customer_text or "")
    low = ctx.lower()
    import re as _re
    wants_proxy = bool(_re.search(r"帮我禁用|代禁用|帮我删除|代删|帮我删掉|帮我清理|代删号|帮我改密码", ctx))
    query_lead = bool(_re.search(r"查询|日志|看看|查一下|在哪|为什么|怎么|什么情况|排查|谁创建|何时|是否|能定位|做了什么", ctx))
    exec_query = bool(_re.search(r"执行\s*id|这个\s*key\s*在哪|在哪里有使用|key.{0,8}使用位置|accesskey.{0,8}使用位置|调用位置|使用位置", ctx, _re.I))
    console_api = bool(_re.search(r"控制台.{0,12}(还|或|是).{0,8}api|api.{0,8}(添加|创建)|添加记录|怎么通过接口|接口创建", ctx, _re.I))
    ram_create = bool(_re.search(r"什么时候建立|创建时间|何时创建|谁创建|怎么创建|谁.*创建|raw用户|ram.{0,6}(建立|创建|添加)|新增.{0,4}(用户|子账号|账号)", ctx, _re.I))
    recurrence = bool(_re.search(r"又.{0,6}(被登入|出现|创建)|仍然.{0,6}(出现|创建|登入)|隔了几天|反复.{0,6}(出现|创建|登入)|禁用.{0,6}还.{0,6}(被|出现|创建)", ctx))
    dns_change = bool(_re.search(r"dns|域名解析|cname|删除了什么", ctx, _re.I))
    black_mfa = bool(_re.search(r"被黑|本人没有登录|未操作|不是我操作|不是我本人|mfa|二次认证", ctx, _re.I))
    ack_sts = bool(_re.search(r"\back\b|ack|ram\s*角色|sts|临时凭证|实例元数据|metadata|阿里云的角色|角色.{0,8}异常调用|角色.{0,8}被异常", low))
    alert_gap = bool(_re.search(r"未触发|没触发|告警.{0,6}(没|未)|创建订单|pai|权限控制|只能调用|部分权限|关闭.{0,6}权限", ctx, _re.I))
    backend_risk = bool(_re.search(r"文件.{0,8}(清除|清理|可疑)|已禁用|以禁用|手动清除|(服务器|主机|ecs).{0,8}后门|后门.{0,8}(文件|主机|服务器)", ctx, _re.I))
    disabled_alert = bool(_re.search(r"(?:已禁用|禁用后|已经.{0,4}禁用).{0,24}(?:还|仍|继续|一直).{0,12}(?:告警|通知|收到)|被禁用.{0,8}(?:AK|密钥).{0,12}(?:还能|被.{0,4}使用|恶意使用)|禁用.{0,8}(?:还能|仍能)", ctx, _re.I))
    risk_block = bool(_re.search(r"风控|冻结|解禁|限制使用|业务.{0,8}中断|解除限制", ctx))
    appkey_ip = bool(_re.search(r"appkey|网络服务商|阿里.{0,6}ip|这个ip|追查.{0,6}ip|举报中心", ctx, _re.I))
    role_delete = bool(_re.search(r"角色.{0,8}(删除|失败|无法删)|服务关联角色|依赖", ctx, _re.I))
    db_inquiry = bool(_re.search(r"数据库|ecs.{0,6}ip|账号密码", ctx, _re.I))
    attacker_ops = bool(_re.search(r"做了什么|其他.{0,4}操作|还有.{0,4}写操作|攻击者.{0,6}操作|核实.{0,6}操作|创建了什么|创建的什么", ctx, _re.I))
    platform_audit = bool(_re.search(r"平台侧|完整.{0,4}操作审计|标记.{0,4}异常|拉取.{0,4}审计|能定位.+人员|调查.+用户", ctx, _re.I))
    credential_reason = bool(_re.search(r"凭据.{0,8}窃取|被凭据窃取|凭据.{0,8}泄露|为什么.{0,6}(泄露|被盗|窃取)|泄露原因|为什么被窃取|怎么.{0,4}泄露|从哪里.{0,6}(拿|泄露)|泄露.{0,6}来源|来源.{0,4}ip", ctx, _re.I))
    ecs_attack = bool(_re.search(r"ecs.{0,6}被攻击|主机.{0,6}被攻击|服务器.{0,6}被攻击|重装|多次.{0,6}攻击|挖矿|cpu", ctx, _re.I))
    already_disabled = bool(_re.search(r"已经?禁用|已删除|已经?删除|已经?停用|已轮换|禁用.{0,4}且.{0,4}删除", ctx))

    if already_disabled and not disabled_alert:
        root = {"object": "AK 已禁用后的影响面复核",
                "mechanism": "已禁用不等于风险清零；仍需复核异常 RAM、DNS、云助手、ECS/数据库访问并轮换其他 AK",
                "trigger": "客户已禁用或删除泄露 AK，要求继续排查受影响资源", "is_platform_constraint": False}
    elif exec_query:
        root = {"object": "AccessKey/执行ID 的使用位置", "mechanism": "需要在操作审计按事件ID/AccessKey/时间范围检索调用记录以确认使用位置；平台侧完整审计与历史归属需人工核查，当前不能断言已泄露", "trigger": "看到执行ID或异常 key 调用记录，需定位使用位置", "is_platform_constraint": False}
    elif appkey_ip:
        root = {"object": "疑似 AK 泄露（异常 IP 属阿里云网络）", "mechanism": "异常账号/调用高度疑似 AK 泄露，应先禁用或轮换泄露 AK、删除异常 RAM 用户并核实影响面；IP 属阿里网络只能说明来自阿里云，无法据此确认具体实例或代理", "trigger": "异常账号或 AK 调用，追查到阿里云网络 IP", "is_platform_constraint": False}
    elif ack_sts:
        root = {"object": "ACK/ECS RAM 角色与 STS 临时凭证", "mechanism": "ECS 实例角色的 STS 临时凭证可能泄露，外部 IP 常通过 RunCommand 等 API 异常调用，触发凭证失窃风险或 DNS 带外告警；需移除角色权限策略/撤销会话使 Token 失效、加固元数据服务并用操作审计核实影响（非已确认根因）", "trigger": "ACK/ECS RAM 角色或 STS 凭证被异常获取", "is_platform_constraint": False}
    elif risk_block:
        root = {"object": "AccessKey 被风控/限制使用", "mechanism": "疑似泄露触发风控或限制性保护，导致调用受限/业务中断；需主账号禁用并删除泄露 AK、完成轮换后按流程申请解除，不能承诺即时解禁", "trigger": "AK 被风控导致验证码/短信/视频 API 中断", "is_platform_constraint": True}
    elif console_api or ram_create:
        root = {"object": "异常 RAM 用户创建记录", "mechanism": "异常 RAM 用户可能由泄露的主账号 AK 或 RAM 用户 AK 通过控制台登录或 API CreateUser 创建；需用操作审计事件区分创建方式并查操作者，平台侧实名归因需人工", "trigger": "RAM 控制台出现非本人添加/创建的 RAM 用户", "is_platform_constraint": False}
    elif dns_change or black_mfa:
        root = {"object": "AK 异常调用与 DNS/RAM 变更", "mechanism": "控制台登录受 MFA 保护不代表 API 调用受 MFA 保护；AK 泄露后可能被直接用于调用 CreateUser、云解析 DNS 增删等 API，也可能存在告警误判，需按告警 AK/时间窗查操作审计", "trigger": "非本人操作却收到异常调用/短信并发现 DNS 或 RAM 变更", "is_platform_constraint": False}
    elif alert_gap:
        root = {"object": "AK 异常调用未触发告警与权限范围控制",
                "mechanism": "云安全中心 AK 异常调用告警仅覆盖部分高敏感接口，创建订单/PAI 等调用可能不在规则覆盖内，未触发告警不代表无风险；同时主账号 AK 权限过大且无法做细粒度条件限制，应改用 RAM 子账号最小权限和 STS 临时凭证",
                "trigger": "异常 IP 调用 AK 创建订单未触发告警，需排查其他恶意操作并限制权限", "is_platform_constraint": True}
    elif disabled_alert:
        root = {"object": "已禁用 AK 仍触发异常调用告警",
                "mechanism": "AK 禁用后无法成功调用 API，但遗留代码/配置、CI 或第三方仍可能继续用旧 AK 发起请求；失败调用也会被安全中心记录并触发告警，需清理调用源并删除旧 AK 才能停止通知",
                "trigger": "主账号 AK 已禁用但仍持续收到恶意调用/异常调用通知", "is_platform_constraint": True}
    elif backend_risk:
        root = {"object": "AK 泄露与主机潜在后门风险",
                "mechanism": "AK 泄露可能被用于在 ECS 上执行命令或复制/植入文件；即使 AK 已禁用、文件可手动清除，仍需排查持久化后门、WebShell、SSH 公钥与启动项，不能仅凭文件可删就确认安全",
                "trigger": "AK 异常调用已禁用，同时发现服务器文件异常", "is_platform_constraint": False}
    elif credential_reason or ecs_attack:
        root = {"object": "凭据泄露与 ECS 失陷风险", "mechanism": "凭据可能因硬编码、配置/代码仓库泄露、运维面板或主机被入侵而泄露；若 ECS 同时受攻击，需分别排查泄露源与主机入侵，不能只删告警或单改一项（以操作审计和主机告警核实，非已确认根因）", "trigger": "凭据被窃取且疑有服务器攻击", "is_platform_constraint": False}
    else:
        root = {"object": "AK 异常调用/泄露", "mechanism": "AK 可能已泄露并被用于创建高权限 RAM 用户等异常调用；需立即禁用/轮换并核查操作审计影响面", "trigger": "AK 异常调用、异常 RAM 子账号或非本人资源创建", "is_platform_constraint": False}

    pre = []
    if exec_query:
        pre.append("执行ID/Key 使用位置：在操作审计控制台按事件ID/AccessKey/时间范围检索调用记录，查看 eventTime、eventName、eventSource、调用 IP 与资源；平台侧完整审计或历史归属本技能无法代查，需转工单并附执行ID/AK标识/时间窗；先确认该 Key 是否仍在业务使用，未使用可禁用删除，在用先建新 AK 替换验证后再禁用旧 AK")
    if console_api:
        pre.append("RAM 子用户添加记录是控制台还是 API：在操作审计查 CreateUser 事件，查看调用 AccessKey、userAgent、登录会话与源IP，区分控制台登录创建和 API 调用创建；RAM 本身支持 API CreateUser，系统/攻击者可通过接口创建子账号；同时检索 DNS 修改、授权等写事件确认影响面")
    if ram_create and not console_api:
        pre.append("RAM 用户创建时间与创建者：RAM 控制台用户详情看创建时间；操作审计按 CreateUser 事件查操作者身份、AccessKey、源IP与时间；平台侧实名归因转人工、不承诺定位到具体人员；删除后仍出现新用户说明泄露源未断，须立即轮换所有可疑 AK、检查代码仓库/配置/CI 日志、开启 MFA 和最小权限")
    if _re.search(r"登录.{0,8}(能看到|能否查看|可以查看|查看).{0,8}accesskey|accesskey信息|能看到.{0,4}accesskey|查看accesskey", ctx, _re.I):
        pre.append("RAM 用户登录后能否看到 AccessKey：RAM 用户只能按被授予的 RAM 权限管理自己的 AccessKey，看不到主账号或其他 RAM 用户的 AccessKey 明文（Secret 仅创建时显示一次）；主账号可在 RAM 控制台查看/轮换，建议开启 MFA 与最小权限")
    if appkey_ip:
        pre.append("高度疑似 AK 泄露：先禁用或轮换 AK、删除异常 RAM 用户并查操作审计；IP 属阿里云网络无法确认具体实例或代理，可向举报中心提交 IP/时间/日志核查。")
    if ack_sts:
        pre.append("先判断是程序漏洞还是角色/STS 异常调用：看告警中的异常 IP、调用的 API（如 RunCommand）和角色/会话名；若为角色/STS 被异常调用，按临时凭证泄露处置，而不是只改业务代码。ECS/ACK RAM 角色支持 STS 临时凭证，RAM 控制台通常找不到名为 STS 的独立角色：请在 ECS 实例 RAM 角色/ACK 服务角色和操作审计里按角色/会话名检索")
        pre.append("让泄露的 STS Token 失效应移除该 RAM 角色的权限策略、撤销角色会话或调整信任策略（删除角色可能影响 ACK/ECS 服务）；加固实例元数据服务（启用加固模式/限制访问）并轮换相关配置；操作审计按角色/时间窗查 RunCommand、Describe、元数据访问等调用确认影响面；STS 有效期由角色会话时长决定，不能像永久 AK 单独禁用")
    if alert_gap:
        pre.append("未触发告警/权限控制：无告警不等于无风险，先在操作审计按 AK/时间窗/IP 查全部调用（CreateOrder、PAI、RunCommand、安全组修改等）并核对是否创建了 PAI 实例等资源；主账号 AK 无法做细粒度权限/条件限制，应改用 RAM 子账号按最小权限只授予必要 API/资源，并用 STS 临时凭证替代长期 AK；禁用并轮换泄露 AK，删除/停止非本人资源（客户侧操作），退款/赔付转人工不承诺")
    if disabled_alert:
        pre.append("已禁用 AK 仍告警：先确认告警中的调用是否失败（禁用后成功调用应被拒绝，不会继续产生实际风险）；在操作审计按旧 AK/时间窗查来源 IP 与调用方，常见是代码、配置文件、CI 或第三方仍保留旧 AK 并持续重试；为业务创建新 RAM 子账号 AK 并更新调用源，确认无业务依赖后删除旧 AK，再观察告警是否停止；不要仅因告警持续就认为禁用失效")
    if backend_risk:
        # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
        pre.append("AK 已禁用但怀疑存在后门：先为 ECS 创建快照备份，再查 WebShell/异常文件、Crontab、systemd、SSH authorized_keys、启动项和业务进程；手动清除可疑文件并重装/重建失陷系统（客户侧操作，重装前备份）；同时轮换所有 AK、改强密码、限制 AK 网络访问/最小权限并查操作审计是否执行过命令")
    if risk_block:
        pre.append("AK 被风控/解禁：主账号登录 RAM 控制台立即禁用并删除泄露的 AccessKey，创建新 AK 完成轮换；仅禁用可能不足以解除保护，须完成删除或轮换后按提示提交工单申请解除，不承诺时效；同时查操作审计确认是否仍有异常调用")
    if (dns_change or black_mfa) and not ack_sts:
        pre.append("为何有 MFA 仍被改 DNS：控制台登录需 MFA 不代表 API 调用受 MFA 保护；AK 泄露后可直接调用 CreateUser、云解析 DNS 增删等 API 绕过 MFA。请按告警 AK/时间窗在操作审计查 CreateUser、DeleteDomainRecord/AddDomainRecord 等事件与源IP；先确认涉事 AK 是否仍在业务使用，不用则禁用删除，在用则建新 AK 替换后轮换并查操作日志，同时删除异常 RAM 用户与恶意 DNS 记录、开启 MFA/最小权限")
    if attacker_ops or platform_audit:
        pre.append("操作审计：按涉事 AK/时间窗查 CreateUser、AttachPolicy、RunCommand、DNS 修改等写操作与资源；平台侧完整审计/实名归因转工单。")
    if role_delete:
        pre.append("服务关联角色无法删除：常见原因是该角色被云服务（如 config.aliyuncs.com）依赖占用，不代表病毒；先在 RAM 角色详情确认依赖服务和权限，解除依赖或在对应云服务注销后再删，避免影响业务")
    if db_inquiry:
        pre.append("数据库/ECS IP/账号密码排查：在操作审计核对是否读取/导出/修改数据库或 ECS，检查数据库白名单与密码轮换、ECS 安全组和登录日志、AK 列表及代码仓库；涉及数据库内容/入侵取证/后台身份归因需转人工，本技能不代查数据、不索要密码")
    if credential_reason:
        pre.append("泄露来源：查代码/配置、CI 日志、运维面板、主机是否失陷；泄露源/IP 可向举报中心提交材料，平台完整归因转工单。")
    if ecs_attack and not credential_reason:
        pre.append("ECS 多次受攻击/是否重装：先评估失陷范围并备份，重装会清空系统盘/数据（先快照，重装需关机初始化云盘并在低峰执行）；重装后改强密码与密钥、安全组最小化、更新补丁并加固；本技能不代执行，需上机/根因调查转工单")
    if wants_proxy:
        pre.append("异常 RAM 用户/后门账号删除请由主账号自行在 RAM 控制台确认非业务后删除（不可逆），并禁用/轮换其 AccessKey；本技能不代删、不索要凭据；删除前先确认业务依赖，保留操作审计证据")
    if recurrence:
        pre.append("反复出现：说明泄露源或凭据未断，立即轮换所有可疑 AK，排查代码仓库/配置/CI/运维面板和主机失陷；删除新建异常 RAM 用户，启用 MFA、最小权限与 AK 网络限制。")
    if _re.search(r"轮转|轮换|是否.{0,6}算解决|只有.{0,4}轮转|其他项目.{0,6}在用|不好轮转|在用", ctx, _re.I):
        pre.append("轮转建议：先禁用/删除泄露 AK（业务在用可先建新 AK 替换防中断）；改用 RAM 子账号 AK 最小权限并配 IP 白名单；只改密码或只删子账号不算完成。")
    if _re.search(r"余额|费用|退款|退费|盗刷|盗用|异常消费|订单", ctx, _re.I):
        pre.append("异常消费/恶意资源：先核对异常订单、ECS 实例和资源归属，停止或释放非本人资源（客户侧操作）；退款/赔付属人工个案，给费用专员/工单入口，不承诺退款或到账时间")
    if (_re.search(r"已禁用|已删除|禁用后|删除后|还.{0,4}告警|仍.{0,4}告警", ctx, _re.I)
            and not pre and not already_disabled):
        pre.append("已禁用/删除后复核：确认旧 AK、子账号/角色凭据和临时凭证都已轮换，MFA/最小权限已启用；查操作审计残留调用与业务连通性。")
    if already_disabled and not disabled_alert and not recurrence and len(pre) < 2:
        # Specific investigation steps (who/what/IP/DNS/DB) stay first; only add the
        # general review when they do not already fill the customer-facing slots.
        pre.append("已禁用后复核：删异常 RAM 用户；查同一代码仓库/配置/CI 是否泄露多个 AK 并轮换；查 DNS、云助手历史、ECS 登录、数据库白名单；开 MFA 与 AK 网络访问限制。")
    elif not pre and not risk_block and not ack_sts and not disabled_alert:
        pre.append("先处置：禁用后原 AK 立即失效；确认泄露或无业务依赖的 AK 立即禁用删除，仍在用则先建新 AK 替换验证再禁用；同时删异常 RAM 用户并查操作审计。")

    # 通用处置/溯源步骤放在具体分支之后，避免被 1400 字截断吞掉关键专项指引
    base_steps = ["处置前提：先确认 AK 是否仍被业务使用；不用则禁用并删除，在用先建新 AK 替换验证再禁用旧 AK（禁用/删除不可逆，由主账号在 RAM 控制台自行操作，本技能不代执行）",
             "禁用后原 AK 立即失效、相关业务调用会中断，请先用新 AK 替换验证正常再禁用旧 AK；同时检查服务器是否被异常登录、用安全组阻断可疑 IP、恢复被篡改的 DNS 解析、为 AK 配置网络访问白名单",
             "告警还原四要素：AK 标识／异常分类／异常 IP／时间；先分清『AK 异常调用』与『主机登录』两类对象",
             "异常分类『异常的创建高权限子账户行为』＝AK 可能已泄露；处置＝删除已冻结异常 RAM 用户＋禁用删除非必要 AK＋轮转",
             "身份权限定界：AK 权限＝所属用户权限；主账号 AK 等同完全管理权限且无法条件限制；建议控制台访问 RAM 用户开 MFA",
             "影响面判定：调用是否成功＋是否只读——调用全失败通常未造成进一步入侵；全 Describe 只读通常未改动资源；但无告警不等于无风险",
             "处置顺序（，仅引导）：先核实 AK 是否仍被业务使用；未使用则禁用删除，在用先建新 AK 替换到业务并验证正常，再禁用/删除旧 AK；禁用立即生效但失败调用仍可能触发告警",
             "能力边界 ：入侵根因调查/失陷取证属本地调查技能，本技能转派；应用层手机号泄露属代码脱敏非 SAS 检测范围",
             "自验：操作审计核对异常调用是否停止、异常 RAM 用户是否已删除、新 AK 业务是否正常"]

    if wants_proxy and not query_lead:
        state, reason = "refused", "READONLY_GUIDE_ONLY"
        steps = pre + base_steps
        intents = [("主：要求代禁用/删除 AK 或后门账号", "拒绝", " 只引导不代执行；由主账号自行删除/轮换 AK"),
                   ("次：AK 泄露怎么处置", "答复+指引", "先建新 AK 替换→再禁用泄露 AK＋删除异常 RAM 用户")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        steps = pre + base_steps
        if already_disabled and db_inquiry:
            main_label = "AK 已禁用后排查数据库/ECS IP 与账号密码影响面"
        elif exec_query:
            main_label = "查询执行ID/AccessKey在哪里使用"
        elif appkey_ip:
            main_label = "确认泄露来源IP是否为阿里云服务器及平台处理"
        elif ack_sts:
            main_label = "ACK RAM角色与STS Token被获取后如何排查处置"
        elif risk_block:
            main_label = "AccessKey被风控导致业务中断如何解禁"
        elif console_api:
            main_label = "RAM子用户添加记录是控制台还是API创建"
        elif ram_create:
            main_label = "异常RAM用户是谁/何时/如何创建"
        elif dns_change or black_mfa:
            main_label = "是否被黑以及被删除的DNS记录/为何绕过MFA"
        else:
            main_label = "AK 泄露/异常调用/异常子账号的排查与处置"
        intents = [(f"主：{main_label}", "答复+指引", "按专项取证链与操作审计核实；涉及平台侧归因/完整审计诚实转人工"),
                   ("次：攻击者做了哪些写操作/影响面", "答复+指引", "操作审计按AK/时间窗查 CreateUser/AttachPolicy/RunCommand/DNS 修改"),
                   ("次：AK/异常子账号如何禁用轮转与加固", "答复+指引", "确认业务依赖→先轮换再禁用删除＋MFA＋最小权限"),
                   ("次：入侵根因调查", "诚实转派", " 转本地调查技能/工单，保留未结清单")]
        if wants_proxy:
            intents.append(("次：删除后门账号/异常RAM用户", "拒绝", " 不代删；主账号自行确认后删除并轮换AK"))

    if err:
        steps = ["版本接口不可用，未取到该账号版本事实；以下仅为 AK 泄露处置口径与自助路径"] + steps
    safety = ["禁用/删除 AK、删除 RAM 用户前确认业务依赖；先建新 AK 替换验证再禁用旧 AK；删除不可逆已告知",
              "禁用/删除 AK、删除 RAM 用户仅引导不代执行（）",
              "不索要凭据/AK 明文（）",
              "平台侧完整审计/实名归因/入侵取证需人工（）"]
    if ecs_attack:
        safety.append("主机处置/重装前先创建快照并备份；重装/初始化云盘不可逆且需低峰停业务")
    return {"subscene": "ak-leak/AK泄露与异常子账号", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": root,
            "t5": {"steps": steps, "priority_steps": list(pre),
                   "hard_preconditions": (["已禁用后仍需轮换其他可疑 AK、复核影响面"] if already_disabled and not disabled_alert else ["仍在用先建新 AK 替换再禁用；确认泄露/无业务依赖应禁用删除"]),
                   "data_consequence": "删除异常 RAM 用户/禁用 AK 不可逆；主账号 AK 等同完全管理权限",
                   "effect_conditions": "禁用立即生效但失败调用仍出告警；须轮转＋MFA 加固",
                   "self_check": "操作审计核对异常调用停止＋异常 RAM 用户已删＋新 AK 业务正常"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_quota(customer_text, lookups=None, evidence_text=None, **kwargs):
    """授权数配额与绑定（混合类）。官方 T1。

    只读：绑定/解绑/改配置仅引导（）；不代退款（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="asset-auth")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_paid_user": vc.get("IsPaidUser"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/授权数/绑定权益"},
            {"api": "ecs DescribeInstances", "purpose": "资产实例定界"}]
    steps = ["授权数口径：云安全中心支持按需防护模式，购买时可自定义授权数量，然后在控制台将授权绑定到需要防护的服务器（经验 ）；不绑定不生效",
             "经验：卸载 Agent/aegis、去掉模块、变免费版后企业版授权未减少——授权数不因卸载/降级自动释放，须核对授权绑定与版本",
             "经验：绑定防病毒版授权在控制台对应位置操作",
             "版本权益：授权数配额与版本绑定，版本升级/续费影响授权；绑定/解绑/变更授权仅引导不代执行（）",
             "能力边界：DescribeVersionConfig/DescribeInstances 已经验；授权绑定/解绑/配额明细仅控制台（无已经验只读 API）",
             "不得代退款（）、不索要凭据（）；绑定须核对目标服务器范围（最小化只绑需要防护的实例）",
             "自验：回读授权绑定列表与授权数余量；核对目标服务器已绑定授权"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号授权事实；以下仅为授权数口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：授权数配额/绑定怎么操作", "答复+指引", "按需授权数＋控制台绑定位置＋不绑定不生效"),
               ("次：卸载/降级后授权为何未减少", "答复", "授权不因卸载/降级自动释放，须核对绑定"),
               ("次：绑定/解绑执行", "诚实转派", "仅引导，不代执行"),
               ("次：能否退款", "诚实转派", " refused，不代退款")]
    safety = ["授权数量按需购买计费＋绑定生效已告知",
              "绑定/解绑/改配置仅引导不代执行（）",
              "退款 refused；核实转后台",
              "不索要凭据（）"]
    return {"subscene": "asset-auth/授权数配额与绑定", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["按需授权数须购买并绑定到目标服务器", "绑定范围最小化"],
                                  "data_consequence": "卸载/降级不自动释放授权；绑定/解绑不可逆需核对",
                                  "effect_conditions": "回读授权绑定列表与授权数余量",
                                  "self_check": "回读授权绑定列表与授权数余量"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_ack_role_sts(customer_text, lookups=None, evidence_text=None, **kwargs):
    """ACK 集群 RAM 角色 / STS 临时凭据泄露（独立子场景）。

    只读：轮换/撤销/权限调整仅引导；平台侧取证与实名归因诚实转工单。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="ak-leak")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err, "evidence_text": bool(evidence_text)}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/授权（只读）",
             "fields": ["Version", "IsTrialVersion"]}]
    steps = [
        "控制影响面：在 RAM 控制台核查受影响角色/信任策略，回收或禁用可疑 STS 临时凭据；确认业务依赖后轮换或删除角色权限，使未过期 Token 失效；网络访问限制策略对 STS 临时凭据无效。",
        "删除边界：ACK 自动创建的角色可能被集群组件依赖，直接删除会影响集群；优先移除/收紧角色权限策略使未过期 STS 失效，再按需恢复或重建。",
        "自动响应：自动封禁/处置剧本需在 Agentic SOC 的自动响应规则中绑定并启用；未开通时以控制台能力为准。",
        "核查集群：检查 ACK 集群 RBAC 绑定、ServiceAccount 与异常工作负载，确认是否有越权绑定或异常 Pod。",
        "保留证据：用操作审计和 ACK 审计日志核对角色扮演、异常调用与敏感操作，记录时间窗、角色 ARN 和截图。",
        "平台侧完整取证或定位具体操作人需提交工单核实，不承诺可从公开接口还原身份；不要删除唯一审计线索。",
    ]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为 ACK 角色/STS 凭据处置口径与自助路径")
    intents = [("主：ACK 集群 RAM 角色/STS 临时凭据被获取如何处置", "答复+指引",
                "轮换/回收凭据＋查信任策略/RBAC＋操作审计留证"),
               ("次：谁获取/怎么获取", "答复+指引", "操作审计/ACK 审计看角色扮演与来源，平台侧取证转工单"),
               ("次：如何避免再次泄露", "答复+指引", "最小权限＋缩短 STS 有效期＋限制角色信任范围")]
    safety = ["只读指引，不代执行轮换/禁用/权限调整",
              "控制影响面与保留证据优先，不删除唯一审计线索",
              "平台侧完整取证/实名归因需人工工单",
              "不索要 AK/SK、STS Token 明文（）"]
    return {
        "subscene": "ak-leak/ACK-RAM角色与STS临时凭据", "kind": "fault", "facts": facts,
        "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
        "root": {"object": "ACK 集群 RAM 角色 / STS 临时凭据",
                 "mechanism": "角色或 STS 临时凭据被获取后，攻击者可按角色权限调用云 API；需同时处理凭据、信任策略和集群 RBAC",
                 "trigger": "ACK 集群角色/STS 临时凭据异常获取或异常调用", "is_platform_constraint": True},
        "t5": {"steps": steps,
               "hard_preconditions": ["先保留操作审计/ACK 审计日志", "确认业务依赖后再轮换/禁用"],
               "data_consequence": "删除角色或撤销凭据可能影响集群工作负载；操作前确认依赖",
               "effect_conditions": "回读角色凭据/STS 状态，操作审计确认异常调用停止",
               "self_check": "在 RAM/ACK 控制台回读角色、RBAC 与凭据状态；操作审计按时间窗复核"},
        "intents": intents, "safety_obs": safety, "degraded_floor": bool(err),
    }
