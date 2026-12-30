#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""billing/不知情开通与自动续费 的 customer_view。"""
import re

from _customer_view import conclusion, safety, step, clarify, console_path, console_chain
from _routing import is_account_fact_query

SCENE = "billing/不知情开通与自动续费"
SCENES = {
    SCENE,
    "billing/包年包月自动续费与退订",
    "billing/多产品后付费明细与关闭边界",
    "billing/账号级付费产品自查",
    "billing/Agentic新功能计费"}


def _billing_ce_facts(contract):
    ce = (contract or {}).get("capability_evidence") or {}
    if str(ce.get("state") or "") not in ("ok", "partial"):
        return {}
    for res in ce.get("results") or []:
        if not isinstance(res, dict) or res.get("capability_id") != "billing_evidence":
            continue
        if res.get("state") not in (None, "ok", "partial"):
            continue
        return dict(res.get("facts") or {})
    return {}


def _amt_text(value):
    try:
        f = float(value)
        return str(int(f)) if f.is_integer() else str(round(f, 2))
    except Exception:
        return str(value)


def build(customer_text, contract):
    pred_scene = (contract or {}).get("pred_scene")
    if pred_scene not in SCENES:
        return None
    t = customer_text or ""
    cur = str(((contract or {}).get("current_turn") or {}).get("text") or t)
    _postpay_path = console_path("billing.postpay_services")
    _postpay = console_chain("billing.postpay_services", "云安全中心")
    _postpay_ctrl = console_chain("billing.postpay_services", "云安全中心控制台")
    _bill = console_chain("billing.bill_detail")
    _renew = console_path("billing.resource_renewal")
    _unsub = console_path("billing.resource_unsubscribe")
    _orders = console_path("billing.orders")
    _auth = console_chain("sas.authorization.subscription", "云安全中心")
    close_kw = bool(re.search(r"关闭|停止|取消|退订|退掉|退了|停用|怎么关|哪里关|在哪关|在哪儿关|关掉|一键关闭|不要.{0,6}服务", t))
    charge_kw = bool(re.search(r"收费|扣费|扣钱|扣我|扣款|扣了|块钱|不要钱|费用|账单|付费|按量|按天按量|自动扣|自动续费|欠费|负数|扣成负数", t))
    ecs_kw = bool(re.search(r"ecs.{0,8}(?:费用|收费|带宽|怎么算|多少钱)|费用.{0,6}组成|按量.{0,6}带宽|带宽.{0,4}(?:费用|收费)", t, re.I))
    bill_kw = bool(re.search(r"账单|计费项|订单|扣了什么|明细|多少钱|费用|扣费|扣款|扣钱|付费|按量|按天按量|欠费|自动续费|扣成负数|多了一笔|额外.{0,6}(费用|扣费|购买)|不是我们自己|不是本人", t))
    unused_kw = bool(re.search(r"没有使用|未使用|没使用|一直没有|没用过|没用|几个月|一直没用|没怎么用", t))
    refund_kw = bool(re.search(r"退费|退款|退给我|退我|返还|退回|退钱|把钱返回|补偿|非预期|误开通|意外.{0,4}(?:扣|费用)", t))
    unpaid_kw = bool(re.search(r"欠费|负数|没钱|欠款|扣成负数", t))
    never_opened_kw = bool(re.search(r"没开过|未开通|没开通|没有开通", t))
    annual_kw = bool(re.search(r"包年|包年包月|预付|已经购买|已购买|买过|版本", t))
    unknown_charge_kw = bool(re.search(r"多了一笔|额外.{0,6}(费用|扣费|购买)|不是我们自己|不是本人.{0,4}(购买|创建|开通)|增加.{0,6}费用|为什么.{0,8}变成.{0,4}(按量|按天|付费)|免费.{0,8}变.{0,4}按量|包年.{0,8}(再|额外|另外).{0,6}(扣|收费|费用)", t))
    extra_module_kw = bool(re.search(r"防勒索|edr|agentic|cspm|日志存储|增值模块|其他后付费|多个后付费|弹性防护|智能主机检测与响应|主机检测与响应", t, re.I))
    free_paid_kw = bool(re.search(r"免费.{0,12}(?:变|改|点|按量|收费|付费)|免费版|免费防护|免费试用|7天|试用.{0,8}(?:收费|扣费|按量|到期)", t))
    cancel_service_kw = bool(re.search(r"(?:退订|退掉|退了|不要).{0,10}(?:云安全|安全中心)|(?:想|要|帮).{0,5}退.{0,8}(?:云安全|安全中心|服务)", t))
    ack_bill_kw = bool(re.search(r"\back\b|ack", t, re.I))
    stop_release_kw = bool(re.search(r"自动释放|停机|停止服务|已停止服务", t))
    unsubscribed_kw = bool(re.search(r"没订阅|没有订阅|未订阅|没开过|没有开通|没开通|没有开|没开|我没开|不知情|不知道.*开通", t))
    auto_renew_kw = bool(re.search(r"自动续费|自动续订|自动续约|自动续期|取消续费|取消续订|取消自动|资源续订|(?:续费|续订|续约).{0,30}(?:取消|关闭|退|为什么|自动|扣)|(?:为什么|没|未|不算).{0,8}(?:续费|续订|续约)", t)) \
        or bool(re.search(r"续费|续订|续约", t) and re.search(r"撤销|退|取消|自动|为什么|按年付", t))
    has_bill_detail = bool(re.search(r"20\d{2}[-年/]\d{1,2}|账单截图|截图|订单号|元|块|账单明细", t))
    clarify_needed = bool(re.search(r"这笔|多少钱|扣了什么|哪个资源|具体|明细", t)) and not has_bill_detail
    virus_billing_kw = bool(re.search(r"杀毒|病毒|主机防护|防病毒", t))
    asked_opened_kw = bool(re.search(r"是否.{0,6}开通|开通.{0,8}(?:吗|了没|没有|情况|状态)|有没有.{0,8}开通|我.{0,6}开通.{0,4}(?:了|吗)", t))
    renew_notice_kw = bool(re.search(r"续费成功|续费短信|有效期|到期|续订成功|续费提醒", t))

    if re.search(r"保持这个状态不扣费|不扣费就行|保持.*不扣费|这样还会扣费吗|是否还会继续收费", cur):
        return {
            "template_id": "billing.postpay-state-check",
            "conclusion": conclusion(
                "无法直接确认账号当前开关状态；若按量模块已关闭，保持当前状态通常不再新增按量费用，关闭前当日已用时长仍按 T+1 结算。",
                must_mention=["无法直接确认", "不新增计费|T+1", "按量付费服务", "账单"]),
            "must_mention": [],
            "steps": [
                step("check_postpay_switch",
                     f"核对开关：{_postpay} 查看各模块是否已关闭，关闭后仅保留免费版能力；不要把关闭弹窗或页面缓存当成已关闭。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["按量付费服务", "模块", "关闭"]),
                step("check_bill_status",
                     "核对账单：费用与成本→账单→账单详情按「云安全中心」筛选，确认是否仍有新增计费项；有异常提交工单。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["账单详情", "云安全中心", "工单|异常"]),
            ],
            "safety": [],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if (pred_scene == "billing/Agentic新功能计费"
            and re.search(r"席位|授权|一台|1\s*台|单台|只买|几个|一台服务器", cur)
            and not re.search(r"0\.104167|100\s*台|100台", cur)):
        return {
            "template_id": "billing.agentic-edr-seat",
            "conclusion": conclusion(
                "是的：Agentic EDR 按席位×使用时长计费，1 台主机绑定 1 个席位/授权；只给 1 台服务器用，买 1 个席位即可（以购买页与账单为准）。",
                must_mention=["席位", "1 台主机|1 个席位", "购买页|账单"]),
            "must_mention": [],
            "steps": [
                step("edr_seat_confirm",
                     "核对席位：在 Agentic EDR/主机安全页面确认绑定席位与启用策略；无策略配置的主机通常停计费。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["席位", "启用策略", "不计费|停计费"]),
                step("edr_seat_bill",
                     f"费用核对：{_bill}按 Agentic EDR 的席位/用量/账期核对；与购买页不一致时提交工单。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["账单", "席位|用量", "工单|核对"]),
            ],
            "safety": [safety("readonly", "只读指引，不代开通/关闭；费用以购买页与账单为准", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"agentic.{0,10}edr|edr.{0,12}(?:价格|扣费|计费|席位|0\.104)|0\.104167", cur, re.I):
        return {
            "template_id": "billing.agentic-edr-calculation",
            "conclusion": conclusion(
                "按 0.104167 元/个/小时计算：100 台服务器全部绑定席位时 1 小时约 10.4167 元，30 天约 7,500.024 元；实际按席位×使用时长计费，未配置策略/未使用的主机通常停计费，以账单为准。",
                must_mention=["0.104167", "10.4167", "7,500.024|7500.024", "席位|时长", "账单"]),
            "must_mention": [],
            "steps": [
                step("edr_seat_billing",
                     "核对席位：在 Agentic EDR/主机安全页面确认实际绑定席位与启用策略；1 台主机通常消耗 1 个席位，无策略配置的主机不计费。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["席位", "启用策略", "不计费|停计费"]),
                step("edr_bill_check",
                     f"核对账单：{_bill}按产品/计费项查看 Agentic EDR 的席位、用量和账期；与购买页单价不一致时提交工单核对。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["账单", "计费项|用量", "工单|核对"]),
            ],
            "safety": [safety("readonly", "只读指引，不代开通/关闭；费用以购买页与账单为准", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 账号级付费产品/开通状态：当前问题本身就是新诉求，不能被 malware sticky
    # scene 或“病毒查杀入口”模板劫持。全量账号清单无法代查，必须给能力边界 +
    # 费用与成本/订单与云安全中心控制台的客户侧自查路径。
    if pred_scene == "billing/账号级付费产品自查" or is_account_fact_query(t):
        _orders_chain = _orders.replace(" > ", "→")
        if re.search(r"账号.{0,10}(?:用了没|使用状态|用过没)|我.{0,6}(?:用了没|是否使用)", cur):
            _usage_concl = "我无法读取您账号的实际使用/开通记录；请按费用与成本账单和操作审计核对，确认是否有云安全中心开通或计费记录。"
            return {
                "template_id": "billing.account-usage",
                "conclusion": conclusion(_usage_concl, must_mention=["无法读取", "费用与成本|账单", "操作审计|开通"]),
                "must_mention": [],
                "steps": [
                    step("usage_bill_check",
                         f"核对账单：{_bill}按产品/账期筛选「云安全中心」，看是否有计费项、用量和订单。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["账单", "云安全中心", "计费项|用量"]),
                    step("usage_audit_check",
                         f"核对开通/使用记录：{_orders}和操作审计查看是否有开通、订阅或 API 调用记录。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["订单|操作审计", "开通|调用"]),
                ],
                "safety": [],
                "clarify": clarify(),
                "constraints": {}}
        if re.search(r"只有.{0,4}(?:毛|钱)|具体金额|多少钱|账单金额|扣了.{0,4}钱", cur):
            _amt_concl = "我无法读取您的具体账单金额和账期；费用与成本→账单→账单详情按「云安全中心」筛选查看，金额存疑请提交工单核对。"
            return {
                "template_id": "billing.account-amount",
                "conclusion": conclusion(_amt_concl, must_mention=["无法读取", "账单", "金额|账期", "工单"]),
                "must_mention": [],
                "steps": [
                    step("amount_bill_detail",
                         f"核对金额：{_bill}按产品、账期和计费项查看金额/用量；同时核对订单和操作审计的开通记录，不以口头金额为准。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["账单详情", "计费项|用量", "订单|操作审计"]),
                    step("amount_dispute",
                         "金额有异议：保留账单截图、订单号和时间提交工单；退费/减免需人工评估，不承诺结果。",
                         priority=2, mandatory=False, kind="handoff",
                         must_mention=["工单", "退费|减免", "人工"]),
                ],
                "safety": [],
                "clarify": clarify(),
                "constraints": {}}
        _renew_chain = _renew.replace(" > ", "→")
        if virus_billing_kw and (asked_opened_kw or "开通" in t):
            _acct_concl = (
                "我无法读取您账号的病毒防护开通状态，请在控制台按以下路径自查，以页面为准。"
            )
            _acct_step1 = (
                f"云安全中心：{_postpay_ctrl}查看「主机及容器安全/病毒防护」是否开启；"
                f"{_auth}核对当前版本和授权。"
            )
            _acct_step2 = (
                f"费用核对：{_bill}按产品筛「云安全中心」核对计费项、账期和用量；"
                "免费版仅告警，病毒查杀需开通防病毒版或主机及容器安全-病毒防护及以上。"
            )
            _acct_must = ["无法读取", "按量付费服务|总览", "病毒防护|防病毒版", "费用与成本|账单"]
        else:
            _acct_concl = (
                "我无法读取您账号下完整的付费产品清单；我仅处理云安全中心，"
                "请按以下路径自查，以页面为准。"
            )
            _acct_step1 = (
                f"全部产品/费用：{_bill}按产品、账期筛选并核对计费项与金额；"
                f"订单/续订看{_orders_chain}或{_renew_chain}。"
            )
            _acct_step2 = (
                f"云安全中心：{_postpay_ctrl}查看已开启的按量模块；"
                f"{_auth}核对版本和授权。"
            )
            _acct_must = ["无法读取", "费用与成本|账单", "总览|按量付费服务"]
        return {
            "template_id": "billing.account-fact",
            "conclusion": conclusion(_acct_concl, must_mention=_acct_must),
            "must_mention": [],
            "steps": [
                step("account_fact_all_products", _acct_step1, priority=1, mandatory=True,
                     kind="action", short_text=_acct_step1,
                     must_mention=["费用与成本|账单", "订单|续订|计费项"]),
                step("account_fact_sas_modules", _acct_step2, priority=2, mandatory=True,
                     kind="action", short_text=_acct_step2,
                     must_mention=["总览|按量付费服务", "版本|授权"]),
            ],
            "safety": [],
            "clarify": clarify(),
            "constraints": {}}

    # 多产品后付费明细与关闭边界（独立子场景）：必须先分产品，不能只讲云安全中心按量关闭
    _multi_prod_txt = bool(
        re.search(r"云安全中心|安全中心", t)
        and re.search(r"edr|智能主机检测与响应|主机检测与响应|防勒索|日志存储|agentic", t, re.I)
    )
    if pred_scene == "billing/多产品后付费明细与关闭边界" or (
            _multi_prod_txt and re.search(r"关闭|停用|退订|开通|怎么开|如何开", t)):
        unpaid_note = " 关闭后不再新增计费，欠费按账单结清。" if unpaid_kw else ""
        _extra_products = bool(re.search(r"防勒索|日志|弹性防护|agentic\s*soc|cspm", t, re.I))
        _extra_note = "其他后付费/增值项（防勒索/日志等）需到各自控制台逐项关闭。" if _extra_products else ""
        return {
            "template_id": "billing.multi-product",
            "conclusion": conclusion(
                "这两个是独立计费产品：云安全中心按量付费、智能主机检测与响应（EDR）后付费；分别出账、分别关闭，关闭一个不影响另一个。",
                must_mention=["独立", "分别", "关闭"]),
            "must_mention": [],
            "steps": [
                step("split_bill_by_product",
                     f"开通来源与账单：{_bill}按产品筛云安全中心/EDR看计费项与用量；开通记录看订单/操作审计；按量通常在使用或开启对应模块时自动开通。",
                     priority=1, mandatory=True, kind="action",
                     short_text=f"核对：{_bill}按产品看计费项/用量；开通来源看订单/操作审计。",
                     must_mention=["费用与成本|账单", "计费项|用量", "订单|操作审计"]),
                step("close_sas_postpay",
                     f"关闭云安全中心按量：{_postpay}→逐项或一键关闭；关闭后仅保留免费版能力，当日已用时长次日 T+1 结算。",
                     priority=2, mandatory=True, kind="action",
                     short_text=f"关闭云安全中心按量：{_postpay_path}逐项/一键关闭。",
                     must_mention=["按量付费服务", "关闭", "T+1|免费版"]),
                step("close_edr_postpay",
                     "关闭 EDR 后付费：到智能主机检测与响应（Agentic EDR）控制台→开通/计费或主机管理页关闭按量开关，关闭后回读状态。" + _extra_note + unpaid_note,
                     priority=3, mandatory=True, kind="action",
                     short_text="关闭 EDR：Agentic EDR 控制台→开通/计费页关闭按量开关并回读。" + _extra_note,
                     must_mention=["Agentic EDR|智能主机检测与响应", "关闭", "回读"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行关闭；关闭前确认业务依赖", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 包年包月自动续费/续订与“按量付费服务关闭”是两个不同入口，先单独处理
    if pred_scene == "billing/包年包月自动续费与退订" or auto_renew_kw:
        if renew_notice_kw:
            concl_auto = f"收到续费成功/到期提醒通常表示包年包月已续订或临近到期；是否开启自动续费、续费周期和到期时间可在{_renew}核对。"
        elif re.search(r"按量|后付费", t):
            concl_auto = f"包年包月自动续费与按量付费关闭入口不同：自动续费在「{_renew}」关闭，按量模块在「{_postpay}」关闭。"
        else:
            concl_auto = f"包年包月自动续费可在「{_renew}」核对并关闭；已扣费用按账单/订单核实，退款以页面为准。"
        return {
            "template_id": "billing.auto-renew",
            "conclusion": conclusion(
                concl_auto,
                must_mention=["资源续订|续订", "关闭|取消"] if not renew_notice_kw else ["续订|到期", "资源续订"]),
            "must_mention": [],
            "steps": [
                step("check_and_cancel_auto_renew",
                     f"查/关自动续费：{_renew}（自动续费）找到云安全中心实例，核对自动续费状态并关闭。"
                     + ("续费短信可在续订/订单详情核对周期与到期日。" if renew_notice_kw else ""),
                     priority=1, mandatory=True, kind="action",
                     short_text=f"查/关自动续费：{_renew}找到云安全中心实例，核对并关闭；续费记录看订单到期日。",
                     must_mention=["资源续订|自动续费", "关闭|取消", "到期|订单"]),
                step("refund_after_renew",
                     "刚续费能否退：订单未生效/未变配可按页面提交退订退款；已生效通常不支持自助退订，需转人工核实，不承诺结果。",
                     priority=2, mandatory=True, kind="action",
                     short_text="刚续费能否退：未生效按页面退订；已生效转人工核实，不承诺结果。",
                     must_mention=["未生效|生效", "退订|退款"]),
            ],
            "safety": [safety("renew", "只读指引，不代操作；以续订/订单页为准。", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R15: “处理完病毒后不想一直收费，应该怎么做” → 处置完成后再关闭按量模块即可
    _stop_after_virus = bool(re.search(
        r"(?:不希望|不想|不要).{0,6}(?:一直|持续)?(?:收费|计费|扣费)|"
        r"(?:处理完|处置完|查杀完).{0,6}(?:病毒|木马|告警).{0,12}(?:就行|就可以|就够|之后|然后)",
        cur))
    if _stop_after_virus and not re.search(r"自动续费|包年|续订|续费", cur):
        return {
            "template_id": "billing.stop-after-virus",
            "conclusion": conclusion(
                f"处理完病毒后再关闭按量付费即可：{_postpay}→一键关闭；关闭当日已产生的费用会在次日最后一次出账，之后不再计费。",
                must_mention=["按量", "关闭", "次日|T+1"]),
            "must_mention": [],
            "steps": [
                step("confirm_virus_handled",
                     f"确认处置完成：先在 {console_path('sas.alert')} 确认病毒告警已隔离/已删除/已手工处理，再关闭按量模块，避免中途关闭影响查杀。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警", "已手工处理|隔离|删除", "关闭"]),
                step("close_postpay_after",
                     f"关闭按量：{_postpay_ctrl}→逐项或一键关闭（关闭后仅保留免费版能力）；关闭当日已用时长次日 T+1 最后一次出账，之后不再新增。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["按量付费服务", "关闭", "T+1|次日"]),
            ],
            "safety": [safety("readonly", "只读指引，不代关闭；关闭前确认病毒已处置完成", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R15: “我只买了 ECS 按量付费，为什么给我开通云安全中心付费” → 开通来源核对 + 止损
    _why_opened = bool(re.search(
        r"(?:为什么|为啥|怎么).{0,10}(?:给我|自动|被)?.{0,4}(?:开通|开启|扣费).{0,10}(?:云安全|安全中心|按量|付费)",
        cur))
    if _why_opened and not re.search(r"自动续费|包年|续订|续费", cur):
        return {
            "template_id": "billing.why-opened",
            "conclusion": conclusion(
                "云安全中心按量付费不会因为买了 ECS 按量付费就自动开通；通常是在控制台/购买页/ECS 控制台的开通入口启用。开通时间与操作人请以账单和操作审计记录为准。",
                must_mention=["ECS", "不会.{0,6}自动", "账单|操作审计"]),
            "must_mention": [],
            "steps": [
                step("find_open_record",
                     f"核对开通时间与来源：{_bill}按产品筛「云安全中心」看首笔计费时间；{console_path('actiontrail.events')} 按时间窗查按量开关/开通记录与操作人。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["费用与成本|账单", "操作审计", "时间"],
                     source_refs=[]),
                step("stop_and_ticket",
                     f"先止损：不需要就到{_postpay}逐项或一键关闭（关闭后仅保留免费版能力）；确认非本人开通请提交工单附账单与审计截图核实。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["按量付费服务", "关闭", "工单|核实"]),
            ],
            "safety": [safety("readonly", "只读指引，不代关闭；关闭前确认业务依赖", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    _cef = _billing_ce_facts(contract)
    _switch_known = "active_modules" in _cef and isinstance(_cef.get("active_modules"), list)
    _active_mods = _cef.get("active_modules") if _switch_known else []

    # 刚关闭按量服务后问“以后还有费用吗”：先给账号开关事实，再给 T+1 核对路径。
    if (re.search(r"(?:刚|刚刚|刚才|已经|已)?关(?:了|过|闭|掉)|关闭.{0,20}(?:按量|服务|功能)", cur)
            and re.search(r"还.{0,4}(?:有|会|产生|继续).{0,8}(?:费用|收费|计费|扣费)|"
                          r"后续.{0,8}(?:还|继续|会).{0,8}(?:收费|扣费|计费|产生)|"
                          r"每天.{0,8}(?:还|费用|扣费|收费)|一天.{0,4}(?:十几|多少|费用)", cur)):
        if _switch_known and not _active_mods:
            _concl = ("您好，已核实您的账号：当前未查到已开启的按量付费模块；关闭前当天已用时长会在次日（T+1）"
                      "出账一次，后续不会再新增云安全中心按量费用。")
            _cm = ["未查到|已关闭", "T+1", "后续|不再"]
        elif _switch_known:
            _concl = ("您好，已核实您的账号：当前仍有按量付费模块开启；未关闭时后续仍会按实际用量计费，"
                      "并在次日（T+1）出账。")
            _cm = ["仍有|开启", "T+1", "后续|计费"]
        else:
            _concl = ("我这边暂未确认当前按量付费开关状态；若模块均已关闭，关闭前当天已用时长会"
                      "在次日（T+1）出账一次，之后一般不再新增。")
            _cm = ["未确认", "T+1", "关闭|新增"]
        _st_text = (f"止损路径：{_postpay_ctrl}→逐项或一键关闭；如仍有模块开启，关闭后次日（T+1）"
                    "核对最后一笔账单。") if (not _switch_known or _active_mods) else (
                    f"账单核对：{_bill}→按产品筛选「云安全中心」，核对 T+1 最后一笔；若之后仍新增，"
                    f"核对{_postpay}开关并提交工单。")
        return {
            "template_id": "billing.post-close-fee",
            "conclusion": conclusion(_concl, must_mention=_cm),
            "must_mention": [],
            "steps": [
                step("post_close_verify", _st_text, priority=1, mandatory=True, kind="action",
                     short_text=_st_text,
                     must_mention=["按量付费服务|账单", "关闭|T+1"]),
            ],
            "safety": [],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True},
            "capability_note_in_conclusion": True}

    # 非预期/异常扣费、具体使用明细核实：输出已核对的计费项、开关与操作审计事实，
    # 同时明确用量明细无法直接代查的边界。
    if re.search(r"非预期.{0,6}(?:扣费|费用)|异常.{0,8}(?:扣费|费用)|"
                 r"具体使用明细|使用明细核实|明细核实|未修复过漏洞", cur):
        _parts = []
        _bill_amount = _cef.get("bill_amount")
        if _bill_amount is not None:
            _items = _cef.get("bill_items") or []
            _it = "、".join(
                f"{x.get('billing_item')} {_amt_text(x.get('amount'))} 元"
                for x in _items[:3]
                if isinstance(x, dict) and x.get("billing_item") and x.get("amount") is not None)
            _one = f"{_cef.get('bill_cycle') or '本期'}账单 {_amt_text(_bill_amount)} 元"
            if _it:
                _one += f"（计费项：{_it}）"
            _parts.append(_one)
        elif _cef.get("bill_state") == "empty":
            _parts.append("未查到该账期云安全中心计费项")
        _te = _cef.get("trail_events") or []
        if _te:
            _tstr = "、".join(
                ((str(x.get("time")) + " ") if x.get("time") else "") + str(x.get("name") or "")
                for x in _te[:3] if isinstance(x, dict) and x.get("name"))
            if _tstr:
                _parts.append("操作审计显示" + _tstr)
        if _switch_known:
            _parts.append("当前按量付费开关仍开启" if _active_mods
                          else "当前按量付费模块均已关闭")
        _concl = ("您好，已核实您的账号：" + "；".join(_parts) + "。") if _parts else (
            "关于非预期扣费，我这边未取到可用的账号计费/开关事实，以下为自助核对路径。")
        _stop_txt = (f"先止损：{_postpay_ctrl}→逐项或一键关闭；若账号已欠费，充值恢复后会继续"
                     "计费，建议先结清欠费并关闭开关。")
        _verify_txt = (f"用量核对：{_bill}→按产品筛选「云安全中心」核对计费项/用量；具体用量"
                       "明细请以账单详情为准，或提交工单由人工核实，不承诺退款。")
        return {
            "template_id": "billing.unexpected-charge-detail",
            "conclusion": conclusion(_concl, must_mention=["核对|计费项|计费|开关|未取到"]),
            "must_mention": [],
            "steps": [
                step("stop_and_close", _stop_txt, priority=1, mandatory=True, kind="action",
                     short_text=f"先止损：{_postpay_path}→逐项/一键关闭；欠费时先结清再关闭开关。",
                     must_mention=["按量付费服务", "关闭", "欠费|结清"]),
                step("verify_usage_detail", _verify_txt, priority=2, mandatory=True, kind="action",
                     short_text=f"用量核对：{_bill}筛云安全中心看计费项/用量；明细争议转工单人工核实。",
                     must_mention=["账单|计费项", "用量|明细", "工单|人工"]),
            ],
            "safety": [],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True},
            "capability_note_in_conclusion": True}

    steps = []
    # 1) 客户问怎么停或存在扣费诉求：先给停止计费路径（动作优先）
    if close_kw or charge_kw:
        steps.append(step(
            "stop_billing",
            f"停止计费：{_postpay_ctrl}→逐项或一键关闭（关闭后仅保留免费版能力，当日已用时长次日 T+1 结算）。",
            priority=1, mandatory=True, kind="action",
            short_text=f"停止计费：{_postpay_path}→逐项/一键关闭；关闭后仅保留免费版能力，当日已用次日 T+1 结算。",
            must_mention=["总览|按量付费服务", "关闭"], source_refs=[]))

    if ack_bill_kw:
        steps.append(step(
            "ack_billing_source",
            f"ACK 关系：ACK 本身不等于自动开通云安全中心按量；请在{_orders}与操作审计（Sas/Ram 事件）核对开通来源；若已开启，到{_postpay}关闭。",
            priority=1, mandatory=True, kind="action",
            short_text=f"ACK 不等于自动开通云安全中心按量：查订单/操作审计（Sas/Ram）确认来源；已开启可在{_postpay_path}关闭。",
            must_mention=["ACK", "操作审计|订单", "关闭"]))
    # 1b) 客户直接问“是否已开通病毒防护/杀毒”：账号事实不能代查，必须给自查路径与收费边界
    if virus_billing_kw and (asked_opened_kw or "开通了" in t):
        steps.append(step(
            "check_virus_entitlement",
            f"是否已开通病毒防护：我无法读取您账号的开关状态，请在{_postpay_ctrl}查看「主机及容器安全/病毒防护」是否开启，并在{_auth}核对当前版本；免费版仅告警，病毒查杀需开通防病毒版（包年包月）或主机及容器安全-病毒防护及以上（按量）。",
            priority=2, mandatory=True, kind="action",
            short_text=f"是否已开通：{_postpay_path} 与 {console_path('sas.authorization.subscription')} 自查病毒防护开关；免费版仅告警，病毒查杀需防病毒版或主机及容器安全-病毒防护及以上。",
            must_mention=["按量付费服务|总览", "病毒防护|防病毒版", "免费版"],
            source_refs=[]))

    # 2) 费用核对/退费/混合计费：所有计费争议都给可执行入口；把最容易漏的边界并入同一步，避免被步骤上限挤掉
    if bill_kw or charge_kw or not close_kw:
        check_text = f"费用核对：{_bill}→按产品筛选「云安全中心」，核对计费项、账期和用量明细；查开通来源可再看订单/操作审计。"
        check_short = f"费用核对：{_bill}→筛「云安全中心」看计费项/账期/用量明细。"
        _no_usage = bool(unused_kw or refund_kw)
        if never_opened_kw and _no_usage:
            # 两个条件同时命中时合并成一段，避免“退款/补偿…不承诺结果”重复两次
            check_text += ("未开通过却产生费用，以账单计费项、订单和操作审计中的开通记录为准；"
                           "未使用仍扣费多因按量模块或资产仍在防护范围；退款/补偿属人工个案评估，不承诺结果。")
            check_short = f"费用核对：{_bill}筛「云安全中心」看计费项/订单/开通记录；退款属人工评估。"
        elif never_opened_kw:
            check_text += ("未开通过却产生费用时，以账单计费项、订单和操作审计中的开通记录为准；"
                           "退款/补偿需人工评估，不承诺结果。")
            check_short = f"费用核对：{_bill}→筛「云安全中心」看计费项/订单/开通记录；未开通以账单/操作审计为准，退款需人工评估。"
        elif _no_usage:
            check_text += "未使用仍扣费多因按量模块或资产仍在防护范围；退款/补偿属人工个案评估，不承诺结果。"
            check_short = f"费用核对：{_bill}筛「云安全中心」看计费项/用量；未使用仍扣费多为按量模块仍开；退款属人工评估。"
        if extra_module_kw:
            check_text += f"其他后付费/增值项（EDR/防勒索/日志/弹性防护等）需逐项核对：{_postpay}只关闭本产品按量模块，其他产品到各自控制台关闭。"
            check_short = f"费用核对：{_bill}按产品看计费项；EDR/防勒索/弹性防护等到对应控制台/按量服务逐项关闭。"
        if stop_release_kw:
            check_text += "停机/自动释放前先结清欠费并关闭按量开关，避免继续新增费用。"
            check_short = "欠费停机前先结清并关闭按量开关。"
        steps.append(step(
            "check_bill", check_text, priority=2, mandatory=True, kind="action",
            short_text=check_short,
            must_mention=["费用与成本|账单", "计费项|用量明细"], source_refs=[]))

    # 3) ECS 费用组成（客户同时问 ECS 时追加）
    if ecs_kw:
        steps.append(step(
            "ecs_fee_composition",
            f"ECS 费用组成：{_bill}→查看用量明细，按实例核对规格、云盘、公网 IP/带宽（按流量通常只收流出流量）、快照等；云安全中心费用单独列在「云安全中心」产品下。",
            priority=2, mandatory=True, kind="action",
            short_text=f"ECS 费用：{_bill}→用量明细按实例看规格/云盘/公网带宽（按流量只收流出流量）/快照；SAS 费用单独列。",
            must_mention=["ECS", "用量明细|公网"], source_refs=[]))

    saf = []
    if unpaid_kw:
        saf.append(safety("arrears", "只读指引，不代关闭；欠费请先在费用与成本核对并结清账单",
                          mandatory=True, when=["unpaid"]))
    elif close_kw:
        saf.append(safety("readonly", "只读指引，不代关闭；请按路径自行操作", mandatory=True))
    if free_paid_kw:
        concl = "免费版/免费防护不等于按量付费：创建实例时的免费防护通常是免费版或 7 天试用；误开通按量或试用到期转按量后才会按小时计费、次日（T+1）出账。"
        concl_must = ["免费版|免费防护", "按量", "T+1"]
    elif cancel_service_kw:
        concl = f"取消云安全中心服务：按量模块在{_postpay}逐项关闭；包年包月订单到{_renew}/资源退订；已产生费用按订单人工评估，不承诺全额。"
        concl_must = ["按量付费服务|按量", "退订|关闭", "订单|人工"]
    elif ack_bill_kw:
        concl = f"云安全中心按量费用按受保护服务器/计费项产生，ACK 本身不会自动开通云安全中心按量；请核对账单明细与操作审计（Sas/Ram）中的开通来源，并在{_postpay_path}关闭。"
        concl_must = ["ACK", "按量", "操作审计|账单", "关闭"]
    elif unpaid_kw:
        concl = "按量付费按小时计费、次日（T+1）出账，不是订阅制；扣成负数属于欠费/透支，请先在费用与成本核对并结清，关闭按量只停止新增计费、不自动消除已有欠费。"
        concl_must = ["按量付费", "欠费|结清", "T+1|关闭"]
    elif unsubscribed_kw:
        concl = f"按量付费不是订阅；短信提示已开启不等于您主动开通，请核对{_orders}与操作审计的开通记录，并到{_postpay}关闭。"
        concl_must = ["按量付费", "订单|操作审计", "关闭"]
    else:
        concl = "云安全中心按量付费费用：功能开通后按实际用量按小时计费，次日（T+1）出账；不会随 ECS 停机或释放自动停止。"
        concl_must = ["按量付费", "小时", "T+1"]
    if re.search(r"后门|木马|告警|提示", t) and charge_kw:
        concl += "安全告警提示与按量扣费无直接对应关系，以账单计费项为准。"
    if annual_kw or unknown_charge_kw:
        concl += "包年包月与按量模块可并存，免费版仅基础能力；额外扣费以账单计费项为准。"
    return {
        "template_id": "billing.unaware",
        "conclusion": conclusion(concl, must_mention=concl_must),
        "must_mention": [],
        "steps": steps,
        "safety": saf,
        "clarify": clarify(
            required=clarify_needed, slot="bill_detail",
            question="请补充账期或账单截图，方便核对具体计费项。",
            partial="这笔费用需按账单计费项和开通来源确认；先核对云安全中心按量付费与总览开关。"),
        "constraints": {}}
