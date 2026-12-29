"""Consent applies to the last verified offer in this conversation only.

This module is guidance-only: accepting A never downloads, extracts or installs
anything. It returns the official portal address and customer self-service steps.
Customer-facing answers use the unified 诊断结果/诊断报告/下一步 format; the pinned
host card (cardText) and state/portalUrl/steps/A-B semantics are kept unchanged.
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import customer_report  # noqa: E402
import _session as store
import _skill_handoff as catalog

TARGETS={'EXTERNAL-refresh':'alibabacloud-cdn-refresh-preload','EXTERNAL-traffic':'alibabacloud-cdn-traffic-anomaly'}
PORTAL_STEPS=(
    '使用您的 Agent 或浏览器打开官方门户下载地址，自行下载专项技能包。',
    '按门户页面指引自行安装到本机技能目录。',
    '安装完成后重启对话生效。',
)

def offer(signal,session):
    slug=TARGETS[signal]; result=catalog.plan(token=slug,keywords='')
    if result.get('verdict')=='local':
        return {'state':'installed','name':slug,'answer':customer_report.build(
            result='本机已有对应专项技能，无需下载。',
            reason='您可以直接使用该技能继续排查当前问题。',
            next_step='请您使用该专项技能继续排查当前问题。')}
    own=next((x for x in result.get('candidates',[]) if x.get('name')==slug),None)
    if result.get('verdict')!='card' or not own or not session:
        return {'state':'unavailable','answer':customer_report.build(
            result='暂无法确认该专项技能的可用情况。',
            reason='您可以在当前会话继续排查。',
            next_step='请您告知当前最需要解决的现象，我们继续在这里为您排查。')}
    ct=catalog.card_text({'slug':slug,'title':catalog.humanise(slug),'summary':own.get('scope',''),'matchedScenes':[]},'absent','zh')
    if not ct.get('available'):
        return {'state':'unavailable','answer':customer_report.build(
            result='专项技能信息不完整，暂无法交接。',
            reason='您可以在当前会话继续排查。',
            next_step='请您告知当前最需要解决的现象，我们继续在这里为您排查。')}
    receipt=store.prepare('handoff',session,slug)
    options=[o['label']+' —— '+o['description'] for o in ct['options']]
    return {'state':'offered','name':slug,'offerId':receipt,'cardText':ct,
            'answer':customer_report.build(
                result='您的问题适合由专项技能进一步处理，请您选择是否获取官方门户指引。',
                reason='专项技能可覆盖您描述的这类问题，获取时需通过官方门户自行下载安装。',
                action_verify=options,
                limits='若暂不需要，选择 B 即可留在当前会话继续排查。',
                next_step='请您回复 A 或 B 告知您的选择。')}

def respond(session,slug,receipt,choice):
    valid=store.redeem('handoff',session,receipt,slug) if session else False
    if not valid:
        return {'state':'expired','answer':customer_report.build(
            result='此前的选择已失效。',
            reason='专项交接需要重新发起以确认可用情况。',
            next_step='请您重新发起专项排查。')}
    if choice!='A':
        return {'state':'declined','answer':customer_report.build(
            result='已按您的选择不再获取专项指引。',
            reason='您可以在当前会话继续排查。',
            next_step='请您告知当前最需要解决的现象，我们继续在这里为您排查。')}
    if slug not in TARGETS.values():
        return {'state':'unavailable','answer':customer_report.build(
            result='暂无法确认该专项技能的可用情况。',
            reason='专项技能信息需核实后才能交接。',
            next_step='请您在当前会话继续排查。')}
    url=catalog.PORTAL_URL % slug
    return {
        'state':'portal_guidance',
        'name':slug,
        'portalUrl':url,
        'steps':list(PORTAL_STEPS),
        'answer':customer_report.build(
            result='已收到您的选择，专项技能需要您通过官方门户自行获取。',
            action_verify=['请您使用 Agent 或浏览器打开官方门户地址：%s' % url,
                           '按门户页面指引下载并安装到本机技能目录，安装后重启对话即可使用。'],
            next_step='请您完成安装后重启对话，继续专项排查。'),
    }
