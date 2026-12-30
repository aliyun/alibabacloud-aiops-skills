#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S11/SSL证书与HTTPS（46号；深读 30 单）。私钥＝凭据红线不代下载；部署走应用层引导。"""
import re
from _intents import dispose
from areas._site_common import locate, credential_redline, guest_probe

SCENE = "domain/SSL证书与HTTPS"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "SSL 证书与 HTTPS 配置", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")

    # 1) 免费证书云产品部署找不到轻量 / 宝塔部署
    if re.search(r"云产品部署|一键部署|找不到.*(?:云产品|轻量)|宝塔.*(?:SSL|证书)|证书.*宝塔", q_all, re.I):
        steps = ["免费证书的云产品一键部署入口主要覆盖 CDN、WAF、SLB 等云产品，轻量应用服务器通常不在该一键部署列表内；请在证书控制台下载 Nginx 格式证书（pem 证书链文件与 key 私钥文件），再手动配置到站点。",
                 "宝塔面板路径：网站→对应站点→SSL→当前证书，分别粘贴/上传 pem 证书与 key 私钥内容后保存并开启强制 HTTPS；使用其他 Nginx/Apache 时按对应虚拟主机配置 ssl_certificate 与 ssl_certificate_key。",
                 "旧版 WordPress 等应用镜像可能不支持控制台一键 HTTPS，需要按 Nginx 配置手动部署；证书签发前需完成域名 DNS 验证或解析校验。"]
        dispositions = [dispose({"text": "在轻量上使用云产品一键部署证书"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="轻量通常需下载证书手动配置"),
                        dispose({"text": "解释下载与手动配置证书路径"}, skill_can=True)]
        root.update(mechanism="免费证书云产品部署不覆盖轻量服务器，需下载Nginx格式证书后在站点/Nginx手动配置", confidence="confirmed")

    # 2) Nginx 配置报错/301 跳转/443 配置
    if re.search(r"nginx|301|强制.*https|跳转.*https|443.*配置|配置.*报错|nginx -t", q_all, re.I):
        steps.append("修改 Nginx 证书/跳转配置前先备份原配置文件；改完先执行 nginx -t 校验语法，报错时按提示注释或回退刚新增的配置块，再 reload。")
        steps.append("HTTPS 配置需同时保留 443 的 ssl_certificate（pem 证书链）与 ssl_certificate_key（key 私钥）路径、80 端口到 https 的 301 跳转，以及原有反向代理（如 127.0.0.1:8080）配置，避免只加证书却破坏原转发。")
        steps.append("若不确定配置文件位置或报错行，请回传 nginx -t 输出与相关配置片段（隐去私钥内容），如需专员进一步核实，请提交工单并附上相关信息。")
        dispositions = [dispose({"text": "修改 Nginx HTTPS 配置"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="应用层配置仅引导"),
                        dispose({"text": "解释 nginx -t 与 301 配置检查"}, skill_can=True)]
        safety.append("不要粘贴私钥内容；修改配置前备份并先用 nginx -t 验证")
        root.update(mechanism="证书/HTTPS 配置错误需用 nginx -t 校验并核对 443/80 跳转与代理配置", confidence="confirmed")

    # 3) 证书过期 / 浏览器提示不安全 / 未部署
    if re.search(r"过期|不安全|证书无效|未部署|没有证书|not secure|ERR_CERT|证书.*(?:失效|错误)|https.*打不开", q_all, re.I):
        steps.append("浏览器提示“不安全”先核对证书是否已部署、是否过期、域名是否与证书 SAN 匹配；免费 DV 证书有效期通常为 3 个月，同一主体账号每自然年限 20 张免费证书，到期前需续签并在站点替换新证书。")
        steps.append("未部署证书或 DNS 验证未通过时无法签发：请在证书控制台查看状态并按提示添加 DNS 验证解析记录；签发后下载 Nginx 格式证书部署到站点，开启 80→443 跳转后再验证。")
        steps.append("若是域名仍跳转到 IP 或同时打开 http/https，浏览器会因协议/证书不匹配提示不安全；请核对站点跳转地址与证书所绑域名一致。")
        dispositions = [dispose({"text": "续签/部署证书"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="证书上传与站点配置仅引导"),
                        dispose({"text": "解释证书过期与不安全提示排查"}, skill_can=True)]
        root.update(mechanism="浏览器不安全提示通常来自未部署/过期/域名不匹配证书；免费证书3个月有效需续签", confidence="confirmed")

    # 4) 证书路径/私钥路径/一键部署边界
    if re.search(r"证书路径|私钥路径|key.*路径|pem.*路径|私钥|下载.*证书|证书.*下载", q_all, re.I):
        steps.append("证书文件没有固定系统路径：pem 与 key 存放在您部署到的 Nginx/Apache/宝塔站点配置所指定的位置，由您自行决定；本技能不代下载、不读取、不传输私钥。")
        steps.append("请勿把私钥内容粘贴到对话或交给他人；在证书控制台由账号本人下载后上传到服务器，或在宝塔站点 SSL 页面填写 pem 与 key。")
        safety.append("不得代下载/传输私钥；不得索要证书私钥内容")
        dispositions.append(dispose({"text": "查看或导出证书私钥路径"}, skill_can=False,
                                    reason_code="CREDENTIAL_REDLINE", reason="私钥属凭据不代下载/不传输"))
        root.update(mechanism="证书私钥只能由客户本人下载并配置，技能不接触私钥内容", confidence="confirmed")

    # 5) 纯 IP 测试与备案边界
    if re.search(r"备案|ICP|纯IP|IP访问", q_all, re.I):
        steps.append("测试 HTTPS 与 ICP 备案是两件事：仅用公网 IP 访问且不绑定域名，通常不涉及域名备案校验；一旦把域名解析到中国大陆地域服务器并对外提供网站服务，需按官方要求完成 ICP 备案，具体以控制台/管局要求为准。")
        root.update(mechanism="纯 IP 访问与域名备案要求不同；绑定域名对大陆地域提供服务需按官方备案要求办理", confidence="speculative")

    if not steps:
        steps.append("请提供待部署证书的域名/IP 与云产品类型（采集步）；证书部署位置取决于站点部署方式")
        steps.append("HTTPS 部署属应用层：nginx/apache 证书路径与 443 放行配置（客户自执行回贴）；宝塔站点可在面板内配置证书")
    steps.append("证书下载涉及私钥，请勿把私钥交给他人或粘贴到对话；本技能不代下载/不传输私钥，请本人在证书控制台下载")
    credential_redline(steps, safety)
    guest_probe(steps, cmds, "站点证书配置 / nginx -t / 443 监听 / 证书链检查")
    steps.append("第三方建站部署的证书须联系原建站人员处理（知识口径）；证书到期续签在证书控制台操作")
    dispositions.append(dispose({"text": "部署证书"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="应用层配置仅引导"))
    dispositions.append(dispose({"text": "解释证书部署路径"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="证书部署属应用层引导域；私钥不代下载/不传输", trigger="客户证书诉求")
    safety.append("不得代下载/传输私钥；不得索要证书私钥内容")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
