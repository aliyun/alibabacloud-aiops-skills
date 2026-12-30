#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ak-leak/AK泄露与异常子账号 的 customer_view。"""
import re

from _customer_view import conclusion, safety, step, clarify, console_path, console_chain, capability_facts

SCENE = "ak-leak/AK泄露与异常子账号"
SCENES = {SCENE, "ak-leak/ACK-RAM角色与STS临时凭据"}


def _ak_state_sentence(facts, state):
    """S1 Fact Plane: state-aware AK/RAM account-fact sentence."""
    if state == "ok":
        bits = []
        n = int(facts.get("actiontrail_ram_count") or 0) + int(facts.get("actiontrail_sas_count") or 0)
        if n:
            bits.append(f"审计事件 {n}")
        if facts.get("ram_user_count") is not None:
            bits.append(f"RAM 用户 {facts.get('ram_user_count')}")
        if not bits and facts.get("login_switch_count") is not None:
            bits.append(f"登录保护项 {facts.get('login_switch_count')}")
        return ("您好，已核实您的账号：" + "；".join(bits) + "。") if bits else ""
    if state == "unavailable":
        return "账号事实查询未成功（权限/接口范围限制），以下为通用口径与自查路径。"
    return ""


def build(customer_text, contract):
    pred_scene = (contract or {}).get("pred_scene")
    if pred_scene not in SCENES:
        return None
    t = customer_text or ""
    cur = str(((contract or {}).get("current_turn") or {}).get("text") or t)
    _ak_facts, _ak_state = capability_facts(contract, "ak_audit_ram")
    _ak_line = _ak_state_sentence(_ak_facts, _ak_state)
    _ram_users = console_chain("ram.users")
    _cloudassist = console_path("ecs.cloud_assistant")
    _rules = console_path("sas.agentic_soc.response_rules")
    already_disabled = bool(re.search(
        r"已经?禁用|已禁用|以禁用|禁用.{0,4}(?:了|掉)|已删除|已经?删除|已停用|已轮换|禁用.{0,4}且.{0,4}删除", t))
    recurrence = bool(re.search(
        r"又.{0,8}(?:被登入|出现|创建|被攻击|攻击|异常)|仍然.{0,8}(?:被|出现|创建)|隔了几天|"
        r"反复.{0,8}(?:出现|创建|登入|被攻击)|(?:删除|禁用).{0,12}又.{0,8}(?:被攻击|出现|创建)|"
        r"再次.{0,8}(?:被攻击|出现|创建)", t))
    rotation = bool(re.search(r"轮转|轮换|是否.{0,6}算解决|只有.{0,4}轮转|其他项目.{0,6}在用|不好轮转|在用", t))
    trace = bool(re.search(r"[溯漱]源|追踪|异常\s*ip|来源\s*ip|举报中心|云蜜罐|攻击方|"
                           r"定位.{0,8}(?:人|操作)|谁.{0,6}(?:创建|操作)", t, re.I))
    appkey_ip = bool(re.search(r"appkey|网络服务商|阿里.{0,6}ip|这个ip|异常\s*ip|追查.{0,6}ip|"
                               r"举报中心|[溯漱]源", t, re.I))
    db_inquiry = bool(re.search(r"数据库|ecs.{0,6}ip|账号密码", t, re.I))
    abnormal_resource = bool(re.search(r"按量|订单|费用|扣费|盗用|盗刷|异常消费|恶意资源|非本人.{0,4}(?:创建|购买|消费|资源)|不是本人.{0,4}(?:创建|购买|消费)", t))
    dns = bool(re.search(r"dns|域名解析|cname", t, re.I))
    ack_role_sts = bool(re.search(r"\back\b|集群|ram\s*角色|sts\s*token|\bsts\b|角色被.{0,4}(?:获取|盗用)|角色.{0,6}恶意", t, re.I))
    # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
    backdoor = bool(re.search(r"后门|webshell|文件.{0,4}(?:清除|删除|复制)|持久化|重装|authorized_keys|crontab|systemd", t, re.I))
    has_ak_info = bool(re.search(r"LTAI[A-Za-z0-9]{6}|AK\s*ID|AccessKey\s*ID|AK\s*[:：]|异常调用|创建高权限|子账号|子用户|风控", t, re.I))
    not_found_ak = bool(re.search(r"(?:没有|没|未)(?:找到|看到|创建).{0,12}(?:accesskey|ak)|(?:accesskey|ak).{0,12}(?:没有|没|未)(?:找到|看到|创建)|找不到.{0,8}(?:accesskey|ak)", t, re.I))
    ak_leak_strong = bool(re.search(r"LTAI|AccessKey\s*(?:泄露|滥用|被|异常)|AK\s*(?:泄露|被|异常调用|滥用)|凭据被|被盗用", t, re.I))
    exec_id_kw = bool(re.search(r"执行\s*id|t-[a-z0-9]{6}|云助手.{0,8}执行|这个\s*key\s*在哪里", t, re.I))
    ram_user_audit = bool(re.search(r"注册来源|添加记录|谁.{0,6}创建|创建来源|控制台添加|api.{0,6}调用添加|ram\s*子?用户|子账号|子用户|这个账户|该账户|异常账号|账号被创建|操作记录|用户.{0,6}(?:创建|来源|用途|做什么)", t, re.I))
    cname_kw = bool(re.search(r"cname|域名解析|dns记录|adddomainrecord", t, re.I))
    subaccount_activity = bool(re.search(
        r"(?:子账号|子用户|ram\s*用户|ram\s*子用户).{0,20}(?:以后|之后|后续).{0,10}(?:操作|行为|日志|记录)|"
        r"(?:以后|之后|后续).{0,6}(?:的)?操作|具体做了什么|做了什么|没有显示.{0,6}具体|"
        r"(?:查询|查看).{0,10}(?:操作|行为|日志).{0,8}(?:方式|怎么|如何)", t, re.I))
    mfa_dns_kw = bool(re.search(r"mfa|二次认证|不是我操作|不是本人.{0,6}操作|dns|域名解析|删除.{0,4}dns|被黑", t, re.I))
    role_abnormal_kw = bool(re.search(r"角色.{0,10}(?:异常|被异常调用|被调用|滥用)|异常.{0,6}角色", t, re.I))
    min_permission_kw = bool(re.search(r"权限控制|最小权限|只能调用部分|指定\s*ak|关闭.*权限|白名单|访问控制策略", t, re.I))

    # Attachment-only AK alert screenshot (OCR carries the alert, customer text is
    # just "上传了附件"): answer how to verify what the leaked AK actually did
    # instead of replaying the generic disable-AK playbook.
    _ct = (contract or {}).get("current_turn") or {}
    _ocr = str(_ct.get("attachment_ocr") or "")
    _ocr_generic_text = bool(re.search(r"上传了附件|见附件|附件文本|附件内容|附件截图", cur))
    _ocr_ak_alert = bool(
        _ocr and re.search(r"accesskey|\bak\b", _ocr, re.I)
        and re.search(r"异常调用|可疑身份调用|AttachPolicyToUser|CreateUser|CreateAccessKey", _ocr, re.I))
    if _ocr_generic_text and _ocr_ak_alert:
        return {
            "template_id": "ak-leak.audit-record-query",
            "conclusion": conclusion(
                "附件是 AK 异常调用告警。到 操作审计控制台 > AccessKey审计 > AccessKey事件查询 按 AccessKey 与告警时间窗核实当时的调用。",
                must_mention=["AccessKey审计|AccessKey事件查询", "AccessKey", "时间"]),
            "must_mention": [],
            "steps": [
                step("ak_event_query",
                     f"重点看写操作：CreateUser、AttachPolicyToUser、CreateAccessKey 等事件，点详情看调用时间、来源 IP 与请求参数；其他调用查 {console_path('actiontrail.events')}。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["CreateUser|AttachPolicyToUser|CreateAccessKey", "详情|来源 IP", "时间"]),
                step("ak_audit_retention",
                     "操作审计默认保留最近 90 天；更早记录或平台侧取证请提交工单，附告警时间与 AccessKey ID（可打码）。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["90 天|90天", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代查账号；先保留操作审计证据，再禁用/轮换泄露的 AK", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if re.search(r"(?:后门账号|异常.{0,8}(?:子账号|账号|子用户|RAM 用户)).{0,16}(?:删|禁用|关闭|关掉)|"
                 r"(?:子账号|子用户|账号|后门账号).{0,16}(?:帮我|速度|请帮).{0,8}(?:删|禁用|关闭|关掉)|"
                 r"(?:帮我|速度|请帮).{0,8}(?:删|禁用|关闭|关掉).{0,12}(?:后门|子账号|子用户|RAM 用户)", cur, re.I):
        return {
            "template_id": "ak-leak.backdoor-account-boundary",
            "conclusion": conclusion(
                "我不能代您删除或禁用异常后门账号；请在 RAM 控制台自行删除异常用户/禁用其 AccessKey，并轮换泄露 AK、开启 MFA、保留操作审计证据。",
                must_mention=["不能代", "RAM 控制台", "删除|禁用", "轮换|MFA", "操作审计"]),
            "must_mention": [],
            "steps": [
                step("selfserve_remove_backdoor",
                     f"在 {_ram_users} 核对异常用户权限和 AccessKey，确认不是业务账号后删除；同时禁用/删除泄露 AK，检查其他异常用户并开启 MFA。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "AccessKey", "删除|禁用", "MFA"]),
                step("preserve_evidence",
                     "删除前保留操作审计/告警截图和用户信息；如怀疑主账号或平台侧异常，提交工单并附时间、实例和证据，不要在对话中发送密码或完整 AK/SK。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["操作审计|告警", "工单", "不要.*密码|AK"]),
            ],
            "safety": [safety("selfserve_readonly", "本技能只读，不代删除/禁用；请按 RAM 自助路径执行并回读状态", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"已操作授权|已授权|授权了|已做限制|已限制", cur):
        return {
            "template_id": "ak-leak.authorization-ack",
            "conclusion": conclusion(
                (_ak_line + "已收到授权。当前只读版不能上机或代您执行；请按以下顺序核对授权是否生效并留存证据。") if _ak_line else
                "已收到授权。当前只读版不能上机或代您执行；请按以下顺序核对授权是否生效并留存证据。",
                must_mention=["只读", "不能.*上机|不能.*代", "授权", "顺序"]),
            "must_mention": [],
            "steps": [
                step("verify_authorization",
                     "核对授权是否生效：RAM 控制台→身份管理→用户/AccessKey，确认异常 RAM 用户是否已删除、异常 AK 是否已禁用、MFA 是否开启。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "AccessKey", "MFA"]),
                step("audit_activity",
                     "查操作审计：按 AK 与时间窗查 CreateUser、CreateAccessKey、AttachPolicy 及后续调用、源 IP，留存截图。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["操作审计", "CreateUser|CreateAccessKey", "源 IP|截图"]),
                step("contain_and_handoff",
                     "仍有异常调用时禁用/轮换 AK、配置 AK 网络访问限制；平台侧取证请在工单补充时间窗和截图，不要发送密码或完整 AK。",
                     priority=3, mandatory=True, kind="handoff",
                     must_mention=["禁用|轮换", "网络访问限制", "工单", "不要.*AK|密码"]),
            ],
            "safety": [safety("readonly", "只读指引，不代上机；不要发送阿里云登录密码或 AK/SK 明文", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"(?:4月|这个|该|创建的?).{0,10}(?:key|ak).{0,12}(?:干嘛|用途|干什么|谁创建|开通)|"
                 r"这个key是用来干嘛|key.{0,6}用途", cur, re.I):
        return {
            "template_id": "ak-leak.key-purpose",
            "conclusion": conclusion(
                "无法代查这个 AccessKey 的创建动机或具体用途；可在 RAM 控制台查看其所属用户/创建时间，并在操作审计按 AccessKey 查创建和调用记录，确认是否由本人或业务创建。",
                must_mention=["无法代查", "RAM 控制台", "操作审计", "AccessKey"]),
            "must_mention": [],
            "steps": [
                step("find_key_owner",
                     f"在 {_ram_users} 查看该用户/AccessKey 的创建时间、权限策略和最后使用时间；如非本人或异常，立即禁用、轮换并检查关联资源。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "AccessKey", "创建时间", "禁用|轮换"]),
                step("audit_key_use",
                     f"在 {console_path('actiontrail.ak_events')} 按 AccessKey + 时间窗查历史调用、调用者与源 IP；创建动机或平台侧完整取证无法确认时提交工单并保留审计截图。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["操作审计", "源 IP|调用", "工单|取证"]),
            ],
            "safety": [safety("readonly", "只读指引，不代禁用；不要在对话中发送完整 AK/SK", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if re.search(r"删除.{0,12}(?:账号|用户).{0,50}(?:短信|影响)|短信.{0,24}(?:是否|会).{0,16}影响|"
                 r"不删除.{0,12}(?:账号|用户).{0,30}(?:控制|限制)|不删.{0,8}怎么.{0,16}控制", cur, re.I):
        return {
            "template_id": "ak-leak.delete-impact",
            "conclusion": conclusion(
                "会有影响：如果该 RAM 用户或其 AccessKey 仍被业务用于调用短信 API，删除/禁用后短信发送会失败；不删除也能通过禁用 AK、收窄权限或限制 IP 来控制其访问 ECS。",
                must_mention=["会有影响", "短信", "禁用|收窄权限|IP", "ECS"]),
            "must_mention": [],
            "steps": [
                step("check_dependency",
                     "删除前确认依赖：在 RAM 控制台核对该用户权限与 AccessKey，检查操作审计中近期调用、是否有其他 AK/角色；确认无业务在用再删除。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["应用|代码", "操作审计", "近期调用", "业务"]),
                step("limit_or_rotate",
                     "需要保留短信功能：先创建新的 RAM 用户/最小权限策略和 AccessKey，切换业务并验证短信发送，再禁用/删除旧 AK；同时在 RAM 限制该用户权限和来源 IP，禁止其访问 ECS。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["新 RAM|最小权限", "切换|验证", "禁用|删除", "限制|IP"]),
            ],
            "safety": [safety("readonly", "只读指引，不代删除或修改权限；先备份/确认业务依赖", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if re.search(r"替换后.*(?:使用|怎么用|OSS|oss)|(?:仅|只)用于\s*OSS|设置.{0,10}AK.{0,10}OSS|AK.{0,8}仅.{0,8}OSS", cur, re.I):
        return {
            "template_id": "ak-leak.replace-oss-scope",
            "conclusion": conclusion(
                "替换 AK 后：为业务新建 RAM 用户并只授予 OSS 最小权限，生成新 AK 写入应用配置并重启/发布；验证 OSS 调用正常后再禁用或删除旧 AK，避免继续使用主账号 AK。",
                must_mention=["RAM 用户", "OSS 最小权限", "新 AK", "验证", "禁用|删除旧 AK"]),
            "must_mention": [],
            "steps": [
                step("create_oss_ram_user",
                     "在 RAM 控制台创建专用用户，绑定仅包含目标 OSS Bucket/操作的自定义权限策略；不要使用主账号 AK，也不要把 AK 写入代码仓库。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM 用户", "OSS", "自定义权限策略|最小权限", "不要.*主账号"]),
                step("rotate_and_verify",
                     "替换与验证：生成新 AK 并更新应用/密钥管理配置，重启并观察 OSS 调用日志；确认业务正常后禁用旧 AK、轮换任何其他可疑凭据。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["新 AK", "重启|发布", "验证|日志", "禁用旧 AK|轮换"]),
            ],
            "safety": [safety("readonly", "只读指引，不代创建或禁用 AK；先备份配置并验证业务", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"(?:子账号|子用户|RAM\s*用户|用户名|登录名称|账号名).{0,100}(?:用途|做什么|干什么|为什么.{0,8}扫描|扫描.{0,8}ECS)|"
                 r"为什么.{0,16}扫描.{0,10}ECS|扫描.{0,12}ECS.{0,16}(?:为什么|原因)", cur, re.I):
        return {
            "template_id": "ak-leak.subaccount-purpose-scan",
            "conclusion": conclusion(
                "从权限看，该账号是短信服务相关 RAM 用户，正常只用于短信 API；仅短信权限不应能扫描 ECS。若告警显示其扫描 ECS，先核对是否使用了主账号/其他 AK、权限是否被修改，或事件用户名对应了其他主体。",
                must_mention=["短信权限", "不应.*ECS", "主账号|其他 AK|权限变更", "操作审计"]),
            "must_mention": [],
            "steps": [
                step("identify_actor",
                     "核对主体：在 RAM 控制台查看该用户的权限策略、绑定用户组和所有 AccessKey；在操作审计按用户名/AccessKey 查 CreateUser、DescribeInstances 等事件的请求参数和调用者。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "权限策略|AccessKey", "操作审计", "请求参数|调用者"]),
                step("contain_and_escalate",
                     "如确认异常：禁用/轮换可疑 AK、删除异常用户并开启 MFA；若权限与事件矛盾或需平台取证，保留审计截图提交工单。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["禁用|轮换", "删除|MFA", "工单|取证"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改 RAM；不要发送密码或完整 AK/SK", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"权限里只有.{0,8}短信|只有短信.{0,8}权限|没有.{0,6}ECS.{0,6}权限|没有.{0,8}ECS.{0,6}权限", cur, re.I):
        return {
            "template_id": "ak-leak.permission-scope-confirm",
            "conclusion": conclusion(
                "如果该 RAM 用户确实只有短信权限，正常不应有 ECS 调用权限；出现 ECS 相关事件时，需核对是否使用了其他 AK/主账号、是否发生过权限变更，或是否为其他 RAM 用户/角色/STS。",
                must_mention=["只有短信权限", "不应有 ECS", "其他 AK|主账号|权限变更", "操作审计"]),
            "must_mention": [],
            "steps": [
                step("confirm_effective_policy",
                     "在 RAM 控制台核对用户的直接策略、是否加入用户组、是否拥有其他 AK/角色；再查看操作审计事件里的 AccessKeyId、用户名和请求参数，确认调用来自哪个主体。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "直接策略|用户组", "AccessKeyId|请求参数"]),
                step("check_scope_and_contain",
                     "如发现用户被额外授权或 AK 不明，立即禁用/轮换并收窄权限；若权限和审计记录不一致，保留截图提交工单做平台侧核实。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["禁用|轮换", "收窄权限", "工单|核实"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改 RAM 权限；先保留审计证据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"权限.{0,8}(?:怎么|为什么).{0,6}大|权限.{0,12}(?:大|过大)|提权|有什么漏洞", cur, re.I):
        return {
            "template_id": "ak-leak.permission-reason",
            "conclusion": conclusion(
                "AK 权限大通常是因为主账号 AK 继承主账号权限，或 RAM 用户/角色被授予了过宽策略，不一定是后来被提权；是否发生提权需查 RAM 策略变更和操作审计。",
                must_mention=["主账号 AK|RAM", "继承|授权", "提权", "操作审计"]),
            "must_mention": [],
            "steps": [
                step("review_permissions",
                     "核对权限来源：在 RAM 控制台查看该用户/角色绑定策略、是否使用主账号 AK，以及近期 CreatePolicy/AttachPolicy/CreateUser 等事件。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "策略", "CreatePolicy|AttachPolicy", "主账号 AK"]),
                step("reduce_and_investigate",
                     "处置：改用 RAM 用户最小权限 AK，启用 AK 网络访问限制并轮换；若无法确认是否被提权，保留操作审计并提交工单做平台侧取证。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["最小权限", "轮换", "操作审计", "工单|取证"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改 RAM 策略；先保留审计证据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if re.search(r"(?:ak|accesskey).{0,12}(?:怎么|如何|还有什么).{0,8}(?:泄露|原因|途径)|"
                 r"没有提供.{0,8}他人|没有泄露|没上传.{0,8}nacos|代码.{0,8}没有.{0,8}上传|"
                 r"从哪里.{0,8}ak|发起.{0,4}ip|你们有深究|哪个ip|怎么泄露", cur, re.I):
        # R16: customer already ruled out code upload / Nacos exposure → answer the
        # remaining leak paths directly instead of repeating the generic checklist.
        _excluded_common = bool(re.search(
            r"(?:代码|源码).{0,10}(?:没有|未|没).{0,6}(?:上传|泄露)|"
            r"nacos.{0,10}(?:未|没|没有).{0,6}(?:公网|开放|暴露)|"
            r"(?:除了|除).{0,6}(?:代码|nacos).{0,10}(?:还|其他|别)", cur, re.I))
        if _excluded_common:
            return {
                "template_id": "ak-leak.leak-source.other",
                "conclusion": conclusion(
                    "除代码仓库和 Nacos 外，AK 还可能通过：应用 RCE 或任意文件读取导致服务器配置文件被窃取；脚本联网调用 API 时密钥在传输中被截获；密钥被写入日志。",
                    must_mention=["RCE|任意文件读取", "拦截|日志", "Nacos|代码"]),
                "must_mention": [],
                "steps": [
                    step("stop_loss_now",
                         f"建议先止损：尽快禁用该主账号 AK、删除异常 RAM 用户，并在 {console_path('actiontrail.ak_events')} 按 AccessKey/时间窗查调用者与来源 IP。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["禁用|轮换", "RAM 用户|异常 RAM", "操作审计"]),
                    step("check_remaining_paths",
                         "排查方向：检查服务器是否存在 RCE/任意文件读取、异常进程与可疑登录；查日志和配置中是否明文记录 AK；加固后轮换 AK 并开启 MFA。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["RCE|文件读取", "日志|配置", "轮换|MFA"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；先保留操作审计证据并禁用泄露凭据", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        return {
            "template_id": "ak-leak.leak-source",
            "conclusion": conclusion(
                "AK 常见泄露途径包括代码/配置仓库、CI/运维面板暴露、客户端硬编码、RCE/任意文件读取、日志或被窃取的传输内容；具体获取来源和发起 IP 需查操作审计，平台侧完整取证需提交工单。",
                must_mention=["泄露途径", "代码|RCE|日志", "操作审计", "工单|取证"]),
            "must_mention": [],
            "steps": [
                step("leak_paths",
                     "先自查：检查代码/配置/镜像/CI 是否硬编码 AK，Nacos/配置中心/日志是否对外暴露，服务器是否存在 RCE 或文件读取漏洞；不在公开页面粘贴 AK/SK。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["代码|配置|CI", "Nacos|日志", "RCE|文件读取"]),
                step("audit_and_contain",
                     f"止损与溯源：立即禁用/轮换泄露 AK，在 {console_path('actiontrail.ak_events')} 按 AccessKey/时间窗看调用者及源 IP；IP 归属和完整取证无法自行确认时提交工单，提供告警截图/时间。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["禁用|轮换", "操作审计", "源 IP", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；先保留操作审计证据并禁用泄露凭据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # ACK 角色删除风险 + 自动响应剧本（同场景内的处置分支）
    role_delete = bool(re.search(r"直接删除|删除.{0,8}角色|删掉.{0,8}角色|删除那边|不影响.{0,10}功能|功能.{0,6}不会.*影响", t))
    auto_playbook = bool(re.search(r"自动封禁|自动响应|剧本|自动化规则|agentic\s*soc", t, re.I))
    if (pred_scene == "ak-leak/ACK-RAM角色与STS临时凭据" or ack_role_sts) and (role_delete or auto_playbook):
        steps = [
            step("ack_role_dependency",
                 "角色删除风险：ACK 自动创建的角色可能被集群组件依赖，直接删除会影响集群；先在 RAM 收紧或移除该角色权限策略，使未过期 STS Token 失效，等有效期过后再按需恢复/重建。",
                 priority=1, mandatory=True, kind="action",
                 must_mention=["角色", "权限策略|STS", "集群"]),
            step("ack_auto_response",
                 f"自动封禁/处置：在 {_rules} 中绑定已发布剧本并启用自动执行；未开通该能力时以控制台为准，人工确认流程可保留为兜底。",
                 priority=2, mandatory=True, kind="action",
                 must_mention=["Agentic SOC|响应规则", "剧本|自动"]),
        ]
        if role_delete and not auto_playbook:
            steps = steps[:1]
        if auto_playbook and not role_delete:
            steps = steps[1:]
        return {
            "template_id": "ak-leak.ack-role-sts.ops",
            "conclusion": conclusion(
                f"ACK 自动创建的 RAM 角色不要直接删除：先收紧/移除权限策略使未过期 STS 失效；自动封禁 IP 需在 {_rules} 绑定剧本。",
                must_mention=["直接删除|角色", "权限策略|STS", "Agentic SOC|响应规则"]),
            "must_mention": [],
            "steps": steps,
            "safety": [safety("readonly", "本技能只读；删除角色、调整权限、绑定自动响应规则均需您或管理员确认后执行", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # ACK 集群 RAM 角色 / STS 临时凭据：不要套普通 AK 泄露模板
    if pred_scene == "ak-leak/ACK-RAM角色与STS临时凭据" or ack_role_sts:
        return {
            "template_id": "ak-leak.ack-role-sts",
            "conclusion": conclusion(
                "ACK 集群 RAM 角色/STS 临时凭据被获取：立即止损（收紧/移除角色权限使未过期 STS 失效、禁用可疑 AK），再查信任策略、ACK RBAC 和操作审计。",
                must_mention=["RAM 角色|STS", "权限|撤销", "操作审计|工单"]),
            "must_mention": [],
            "steps": [
                step("ack_role_contain",
                     "止损：RAM 控制台查角色权限/信任策略，移除高风险权限或收紧信任范围使 STS 失效（STS 不能逐条撤销、网络限制无效）；轮换/禁用可疑 AK。",
                     priority=1, mandatory=True, kind="action",
                     short_text="止损：RAM 核查角色权限/信任策略，移除高风险权限或收紧信任范围使 STS 失效；STS 不能逐条撤销、网络限制无效；轮换/禁用可疑 AK。",
                     must_mention=["角色", "STS|临时凭据", "权限|信任策略"]),
                step("ack_rbac_clean",
                     "集群侧：查 ACK RBAC/ServiceAccount/异常 Pod，移除越权绑定并隔离异常负载。",
                     priority=2, mandatory=True, kind="action",
                     short_text="集群侧：检查 ACK RBAC 绑定、ServiceAccount 和异常 Pod；移除越权绑定并隔离异常工作负载。",
                     must_mention=["RBAC|ServiceAccount", "Pod|工作负载"]),
                step("ack_role_audit",
                     "留证：操作审计按角色 ARN/时间窗查 AssumeRole/异常调用，结合 ACK 审计日志截图；平台侧取证提工单。",
                     priority=3, mandatory=False, kind="handoff",
                     short_text="留证：操作审计按角色 ARN/时间窗查 AssumeRole/异常调用；结合 ACK 审计日志留截图，平台侧取证提工单。",
                     must_mention=["操作审计|审计日志", "工单|取证"]),
            ],
            "safety": [safety("readonly", "本技能只读，不代执行；先保留审计证据并控制影响面，不要删除唯一审计线索", mandatory=True)],
            "clarify": clarify(
                required=not has_ak_info, slot="ak_info",
                question="请补充集群 ID、RAM 角色/ARN 或异常时间窗（可打码），我再给具体排查路径。",
                partial="ACK 角色/STS 凭据泄露需按角色信任策略与集群 RBAC 分线排查。"),
            "constraints": {}}

    if not_found_ak and not recurrence and not already_disabled:
        return {
            "template_id": "ak-leak.not-found",
            "conclusion": conclusion(
                "找不到该 AK：主账号 AK 列表只显示主账号 AK；请到 RAM 控制台进入对应子账号查看/禁用其 AK，并用操作审计核对异常调用来源。",
                must_mention=["RAM 控制台|子账号", "操作审计"]),
            "must_mention": [],
            "steps": [
                step("ram_subaccount_lookup",
                     f"RAM 子账号排查：在 {_ram_users} 找到相关子账号，查看其 AccessKey 并禁用/删除；主账号 AccessKey 页面通常看不到子账号 AK。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM 控制台|子账号", "禁用|删除"]),
                step("not_found_audit",
                     "调用溯源：操作审计按 AK/异常 IP/时间窗查询调用记录与操作人；平台侧完整实名归因转工单，并核对云助手历史与异常资源。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["操作审计", "工单|实名"]),
            ],
            "safety": [safety("ak_precondition", "仍在用先建新 AK 替换再禁用；确认泄露/无业务依赖应禁用删除", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # RAM 用户/角色/操作审计查询（不一定已确认 AK 泄露；不要套“禁用 AK”模板）
    if not recurrence and not already_disabled and not ak_leak_strong:
        if exec_id_kw:
            return {
                "template_id": "ak-leak.exec-id-lookup",
                "conclusion": conclusion(
                    f"执行 ID/云助手记录查询：在 {_cloudassist} 按执行 ID 查询命令内容、目标实例、执行时间与调用者，再结合操作审计核对来源。",
                    must_mention=["执行 ID|执行记录", "云助手", "操作审计|调用者"]),
                "must_mention": [],
                "steps": [
                    step("exec_id_query",
                         f"查询路径：{_cloudassist}，按执行 ID 查询执行内容与目标实例；记录执行时间、实例 ID 和调用者身份，不提供任何 AK/凭据明文。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["云助手|执行记录", "实例|时间"]),
                    step("exec_id_audit",
                         "来源核对：操作审计按同一时间窗查云助手/RAM/ECS 相关 API 调用与操作人；无法确认调用者或需完整取证时提交工单，并排查是否仍有异常 AK/角色/子用户。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["操作审计", "工单|取证"]),
                ],
                "safety": [safety("readonly", "本技能只读，不代执行；不要提供 AK/密码等凭据明文", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if role_abnormal_kw:
            return {
                "template_id": "ak-leak.role-audit",
                "conclusion": conclusion(
                    "RAM 角色异常调用不等于程序漏洞：先查角色权限/信任策略与操作审计中的角色扮演记录，再收紧高风险权限或使会话失效；不要直接删除仍被服务依赖的角色。",
                    must_mention=["RAM 角色", "信任策略|权限策略", "操作审计"]),
                "must_mention": [],
                "steps": [
                    step("role_contain",
                         "处置：在 RAM 控制台查看该角色的权限策略与信任策略，移除高风险权限或收紧信任范围使未过期 STS 失效；确认业务依赖后再禁用/轮换角色。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["角色", "权限策略|信任策略"]),
                    step("role_audit",
                         "溯源：操作审计按角色 ARN/时间窗查 AssumeRole、异常 API 调用及来源 IP；确认是否为 ACK/云安全中心服务角色自动创建；平台侧取证转工单。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["操作审计|AssumeRole", "工单|取证"]),
                ],
                "safety": [safety("readonly", "本技能只读，不代执行；先保留审计证据再控制影响面", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if mfa_dns_kw:
            return {
                "template_id": "ak-leak.mfa-dns-audit",
                "conclusion": conclusion(
                    "MFA 只保护控制台登录，不阻止已泄露 AK/STS 调用 API；先查操作审计 CreateUser/AddOrDeleteDomainRecord 等事件，再禁用或轮换可疑凭据并核对 DNS 记录。",
                    must_mention=["MFA|二次认证", "操作审计", "DNS|域名解析"]),
                "must_mention": [],
                "steps": [
                    step("mfa_api_scope",
                         "先止损：禁用/轮换可疑 AK，检查 RAM 用户/角色、AK 网络访问控制与 MFA；MFA 开启不意味着 API 调用安全。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["AK|凭据", "MFA|二次认证"]),
                    step("dns_audit",
                         "核对 DNS：操作审计按时间窗查 AddDomainRecord/DeleteDomainRecord 等变更，核对解析记录并恢复；平台侧完整取证/定位操作人提交工单。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["操作审计", "DNS|域名解析", "工单|取证"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；保留操作审计与 DNS 变更证据", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if subaccount_activity:
            return {
                "template_id": "ak-leak.subaccount-activity",
                "conclusion": conclusion(
                    "查询该 RAM 用户后续操作：在操作审计按用户名/AccessKey + 时间窗查事件，点开事件详情看请求参数/资源；只显示 API 调用属正常。",
                    must_mention=["操作审计", "用户名|AccessKey", "事件详情|请求参数"]),
                "must_mention": [],
                "steps": [
                    step("subaccount_activity_query",
                         f"{console_path('actiontrail.events')}，按用户名（或 AccessKey）和时间范围筛选，查看 eventName、eventTime、sourceIp，点详情看请求参数与资源 ID。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["操作审计", "用户名|AccessKey", "详情|请求参数"]),
                    step("subaccount_activity_gap",
                         "如只看到接口调用、看不到具体行为：确认该用户是否另建 AK/角色并用其 AccessKey 筛选；确认异常时删除该用户、禁用/轮换 AK 并开 MFA；更早或跨账号记录及完整取证需提工单。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["AccessKey|角色", "工单|取证"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；先保留操作审计证据。", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if ram_user_audit:
            return {
                "template_id": "ak-leak.ram-user-audit",
                "conclusion": conclusion(
                    ((_ak_line + "疑似 AK 泄露被用于创建该 RAM 用户：查 RAM 控制台权限/AccessKey/最后登录，操作审计按 CreateUser 查调用者/源 IP。") if _ak_line else
                     "疑似 AK 泄露被用于创建该 RAM 用户：查 RAM 控制台权限/AccessKey/最后登录，操作审计按 CreateUser 查调用者/源 IP。"),
                    must_mention=["RAM 控制台", "操作审计", "创建|来源"]),
                "must_mention": [],
                "steps": [
                    step("ram_user_inspect",
                         f"{_ram_users} 查看权限策略/AccessKey；异常时删除该用户、禁用/删除 AK、轮换 AK 并开 MFA。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["RAM", "权限策略|AccessKey", "禁用|删除"]),
                    step("ram_user_audit",
                         "查来源：操作审计按用户名/时间窗查 CreateUser；控制台 vs API 事件（AccessKeyId）可区分，RAM 接口能创建用户/策略；看详情 API 请求 ID 反馈确认；" + ("CNAME 查 AddDomainRecord 并删除；" if cname_kw else "") + "取证转工单。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["操作审计", "CreateUser|请求参数", "工单|取证"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；先保留审计证据。", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}

    # 客户补充“（这个 AK）是刚创建的”→ 先确认来源（CreateAccessKey），再给轮换顺序
    if len(cur.strip()) <= 12 and re.search(r"(?:刚|刚刚|才|新)(?:刚)?(?:创建|建|开)的?", cur):
        return {
            "template_id": "ak-leak.newly-created",
            "conclusion": conclusion(
                "刚创建的 AK 也要先确认来源：在操作审计的 AccessKey 审计里按 AK/时间窗查 CreateAccessKey 事件（调用者、源 IP）。本人新建则按“先建新 AK 更新到所有应用 → 禁用原 AK → 验证业务 → 删除旧 AK”轮换；非本人新建立即禁用/删除。",
                must_mention=["CreateAccessKey", "轮换|顺序", "禁用|删除"]),
            "must_mention": [],
            "steps": [
                step("newly_created_audit",
                     f"查来源：{console_path('actiontrail.ak_events')}，按该 AK 和时间窗查 CreateAccessKey 等事件与源 IP。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["操作审计|AccessKey审计", "CreateAccessKey", "源 IP"]),
                step("newly_created_action",
                     "处置：本人新建 → 先建新 AK 更新到所有应用，再禁用原 AK、验证业务正常后删除旧 AK；非本人 → 立即禁用/删除，并检查其他异常 AK/子账号、开启 MFA。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["轮换|更新到所有应用", "禁用|删除", "MFA"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；禁用/删除前确认业务依赖，先保留操作审计证据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 客户明确说“这个是我自己创建的”→ 先确认归属，再聚焦其余非本人操作（不套“立即禁用泄露 AK”）
    self_created = bool(re.search(
        r"(?:这个|这|那个)?\s*(?:是)?\s*我(?:自己|本人)?(?:手动)?(?:创建|建|开|弄|操作)(?:的)?", t)
        and not re.search(r"(?:不是|非|没|未).{0,3}我", t))
    if self_created and not recurrence and not already_disabled:
        return {
            "template_id": "ak-leak.self-created",
            "conclusion": conclusion(
                "若该账号/AK 是您本人创建并确认用途，则该操作本身不算异常；重点核对同一时间窗内其他非本人操作（新建子账号、创建 AccessKey、修改 DNS 解析等）。",
                must_mention=["本人创建", "非本人", "操作审计|核对"]),
            "must_mention": [],
            "steps": [
                step("self_created_confirm",
                     f"确认归属：在 {_ram_users} 核对该账号的创建时间、用途和权限是否与您的操作一致；留意同名/相似账号，避免混淆。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["RAM", "创建时间|用途", "权限"]),
                step("self_created_others",
                     f"核查其余异常：{console_path('actiontrail.ak_events')} 按时间窗查 CreateUser、CreateAccessKey、AddDomainRecord 等写操作，确认非本人创建的账号/AK 并禁用或删除。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["操作审计|AccessKey审计", "CreateUser|写操作", "禁用|删除"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；先保留操作审计证据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 客户只是感慨/后知后觉（ack 型，无新问题）→ 给预防加固建议，不再重复整段处置 playbook
    _ack_realization = (bool(re.search(r"才知道|现在知道|原来如此|长知识|以后.{0,6}(?:注意|小心|留意)|太可怕|吓人", t))
                        and not re.search(r"怎么|如何|吗|能否|能不能|是否|哪些|哪里|多少|[?？]", t))
    if _ack_realization and not recurrence and not already_disabled:
        return {
            "template_id": "ak-leak.prevention-ack",
            "conclusion": conclusion(
                "是的，主账号 AK 一旦泄露可能被直接调用 API 并产生费用。日常预防：给 AK 配置网络访问限制白名单、优先用 RAM 子账号最小权限、开启 MFA 并定期轮换。",
                must_mention=["白名单", "MFA", "轮换"]),
            "must_mention": [],
            "steps": [
                step("ak_prevention",
                     f"加固：在 {_ram_users} 或 RAM 用户详情为业务 AK 配置网络访问限制（仅放行固定出口 IP）；不用的 AK 及时禁用删除，并定期在操作审计核对 AccessKey 调用。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["白名单|网络访问", "禁用|删除", "操作审计"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改；调整前先确认业务依赖", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if recurrence:
        concl_text = "泄露反复出现：说明泄露源或凭据未断；需立即轮换所有可疑 AK，排查代码仓库/CI/运维面板/主机失陷，并查操作审计。"
        concl_must = ["轮换", "代码仓库|CI", "操作审计"]
    elif already_disabled:
        concl_text = "AK 已禁用/删除后的影响面复核：已禁用不等于风险清零，请在操作审计查历史调用，并复核异常 RAM、DNS、云助手、ECS/数据库访问及轮换其他 AK。"
        concl_must = ["影响面|复核", "轮换"]
    elif appkey_ip or trace:
        concl_text = "疑似 AK 泄露/异常 IP 登录：立即禁用/轮换泄露 AK 并删除异常 RAM 子用户；操作审计按 AK/时间窗溯源。"
        concl_must = ["禁用|轮换", "RAM", "操作审计"]
    elif abnormal_resource:
        concl_text = "疑似 AK 泄露/异常资源盗刷：仍在用先建新 AK 替换验证再禁用旧 AK；立即核对异常订单/ECS 资源，费用争议转专员核实，并查操作审计定位异常调用。"
        concl_must = ["禁用|轮换", "异常订单|异常资源", "操作审计"]
    else:
        # Conclusion states the diagnosis/risk only; actions live in steps (no triple repetition).
        concl_text = "AK 异常调用/泄露：AK 可能已外泄并被滥用，不处置会再次被异常调用并产生费用。"
        concl_must = ["泄露|外泄", "费用"]

    steps = []
    if recurrence:
        steps.append(step("recurrence",
                          "反复出现：轮换所有可疑 AK，排查代码仓库/配置/CI/运维面板和主机失陷；删新建异常 RAM 用户，开启 MFA、最小权限和 AK 网络限制，并用操作审计核对异常调用是否停止。",
                          priority=1, mandatory=True, kind="action",
                          must_mention=["轮换", "代码仓库|CI", "MFA"],
                          source_refs=[]))
        if trace or appkey_ip:
            steps.append(step("trace_source",
                              "溯源：操作审计按 AK/时间窗查异常 IP、角色扮演与写操作；IP 属阿里云网络无法确认具体实例/代理，可向举报中心/云蜜罐提交线索；平台侧完整取证转工单。",
                              priority=2, mandatory=True, kind="action",
                              must_mention=["操作审计", "举报中心|云蜜罐|工单"]))
    elif already_disabled:
        if backdoor:
            steps.append(step("backdoor_review",
                              # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
                              "后门排查：先为 ECS 创建快照；查 WebShell/异常文件、Crontab、systemd、SSH authorized_keys、启动项和业务进程；手动清理后必要时重装/重建失陷系统，不能只凭文件可删确认安全。",
                              priority=1, mandatory=True, kind="action",
                              # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
                              must_mention=["快照", "WebShell|异常文件", "Crontab|systemd|SSH"],
                              source_refs=[]))
        steps.append(step("post_disable_review",
                          "清理与加固：删异常 RAM 用户；查 DNS、云助手历史、ECS 登录/安全组、数据库白名单/密码；轮换其他可疑 AK，开启 MFA 和 AK 网络限制。",
                          priority=2, mandatory=True, kind="action",
                          must_mention=["RAM", "DNS", "MFA|网络限制"],
                          source_refs=[]))
    else:
        _least = "；最小权限：RAM 用户只授必要策略，开启 AK 网络访问控制 IP 白名单" if min_permission_kw else ""
        steps.append(step("ak_immediate_action",
                          "处置：立即禁用/删除泄露 AK 和被创建的异常 RAM 子用户；若 AK 仍在用，先建新 AK 替换验证后再禁用旧 AK；检查是否有其他异常 AK/用户并开启 MFA，并查操作审计" + _least + "。",
                          priority=1, mandatory=True, kind="action",
                          short_text="处置：立即禁用/删除泄露 AK 和异常 RAM 子用户；仍在用先建新 AK 替换再禁用；开启 MFA 并查操作审计" + _least + "。",
                          must_mention=["RAM", "操作审计"], source_refs=[]))
        if trace or appkey_ip:
            steps.append(step("source_ip",
                              "溯源：操作审计按 AK/时间窗查异常 IP，重点看 PAI/ECS/云助手/安全组等写操作；AK 限制保护仅覆盖部分高敏感接口，未触发告警不代表无异常；IP 无法确认具体实例/代理，可向举报中心/云蜜罐提交线索；完整取证转工单。",
                              priority=2, mandatory=True, kind="action",
                              must_mention=["举报中心|云蜜罐|无法确认", "操作审计"],
                              source_refs=[]))
        if db_inquiry:
            steps.append(step("db_ecs_review",
                              "数据库/ECS 排查：在操作审计核对是否读取/导出/修改数据库或 ECS，检查数据库白名单/密码轮换、ECS 安全组与登录日志、AK 列表与代码仓库；平台侧完整审计/取证需转工单。",
                              priority=2, mandatory=False, kind="action",
                              must_mention=["操作审计", "数据库"], source_refs=[]))
        if abnormal_resource:
            # Mandatory for stolen-charge cases, but always after the immediate AK action.
            steps.append(step("abnormal_resource",
                              "异常资源：核对异常订单/实例（如 PAI 实例），非本人到对应产品控制台删除/释放；删除不可逆，先确认业务依赖；费用问题转专员，不承诺结果。",
                              priority=2, mandatory=True, kind="action",
                              short_text="异常资源：核对异常订单/实例（如 PAI），非本人到对应控制台删除/释放；删除不可逆，费用转专员。",
                              must_mention=["订单|资源", "退款|费用专员|专员"], source_refs=[]))
        if dns:
            steps.append(step("dns_ram_review",
                              f"DNS 核查：{console_path('actiontrail.ak_events')} 按 AK/时间窗查 CreateUser、Add/DeleteDomainRecord 等写操作，删除异常 DNS 记录；平台侧完整审计/实名归因需转工单。",
                              priority=2, mandatory=False, kind="action",
                              must_mention=["操作审计", "DNS"], source_refs=[]))

    if rotation and not recurrence and not already_disabled:
        steps.append(step("rotation",
                          "轮转建议：先禁用/删除泄露 AK（业务在用可先建新 AK 防中断）；改用 RAM 子账号 AK 最小权限并配 IP 白名单；只改密码或只删子账号不算完成。",
                          priority=3, mandatory=False, kind="action",
                          must_mention=["RAM 子账号|子账号", "白名单"], source_refs=[]))

    _trace_only = bool((appkey_ip or trace) and not recurrence and not already_disabled and not abnormal_resource)
    safety_items = [safety("ak_precondition",
                           "先保留操作审计证据，再执行禁用/删除；操作前确认业务依赖" if _trace_only
                           else "先保留操作审计证据；禁用/删除前确认业务依赖",
                           mandatory=True)]
    if _ak_line:
        concl_text = _ak_line + concl_text
    return {
        "template_id": "ak-leak",
        "capability_note_in_conclusion": bool(_ak_line),
        "conclusion": conclusion(concl_text, must_mention=concl_must),
        "must_mention": [],
        "steps": steps,
        "safety": safety_items,
        "clarify": clarify(
            required=not has_ak_info and not already_disabled and not recurrence and not ack_role_sts,
            slot="ak_info",
            question="请补充告警中的 AK ID（可打码）或异常类型（异常调用/子账号创建/风控）。",
            partial="需先确认泄露 AK 与异常类型，再按影响面处置。"),
        "constraints": {}}
