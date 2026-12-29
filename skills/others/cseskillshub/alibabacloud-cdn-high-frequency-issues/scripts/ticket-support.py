#!/usr/bin/env python3
"""CDN read-only support and specialist handoff entry. All configuration changes are guide-only."""
import argparse, json, os, sys, re
SDIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SDIR)
import _trigger_route as tr
import _guardrails as G
from areas import _base as B
import customer_report as CR
AREAS = {'access-diagnosis': 'access_diagnosis', 'domain-cert-config': 'domain_cert_config',
         'billing-quota': 'billing_quota', 'consult-compliance-log': 'consult_compliance_log'}
import _skill_handoff as sh
sh.register_area_slugs(AREAS.keys())
HANDOFF_CHECK_FLAG = '--skill-handoff-check'
# 固定拒绝答复（统一对客格式）：fail-closed 语义不变，任何代客写调用都不执行。
GUIDE_ONLY_REFUSAL = ('诊断结果：配置变更需要您自行在控制台操作。\n'
                      '\n'
                      '诊断报告：\n'
                      '原因解释：配置修改、申请或启停操作需要您在控制台自行完成，以便您确认每一步的影响。\n'
                      '\n'
                      '下一步：请您按控制台指引自行操作，并在操作后复测确认结果。')
def kebab(k):
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', k).lower()
def skill_handoff_check(argv):
    """Resolve one hand-off: stay here / use installed / offer confirmation card / degrade.

    Read-only, never installs. stdout is an internal JSON wrapper; only its
    `answer` field is customer-visible and always uses the v3 format. Internal
    state/portal metadata must not be exposed to the customer.
    """
    ap = argparse.ArgumentParser(prog='ticket-support.py %s' % HANDOFF_CHECK_FLAG)
    ap.add_argument(HANDOFF_CHECK_FLAG, action='store_true', dest='handoff_check')
    ap.add_argument('--target', default='')
    ap.add_argument('--keywords', default='')
    ap.add_argument('--language', default='zh', choices=['zh', 'en'])
    ap.add_argument('--handoff-consent', default=''); ap.add_argument('--choice', default='')
    ap.add_argument('--card-out', default='', metavar='HTML_PATH', help='Codex visualize fallback: write inline interactive card HTML here')
    ap.add_argument('--session'); ap.add_argument('--offer-id')
    a = ap.parse_args(argv)
    if not (a.target or a.keywords):
        answer = CR.build(
            result='尚未确定需要转交的专项技能目标。',
            next_step='请您说明要匹配的专项技能目标，我们再继续核对。')
        print(json.dumps({'state': 'needs_target', 'answer': answer},
                         ensure_ascii=False))
        return 1
    import _handoff as H, _session as S
    session=S.scope(a.session)
    if a.target not in H.TARGETS.values():
        answer = CR.build(
            result='此目标不在当前官方专项目录内，暂无法为您转交。',
            reason='当前目录中没有与该目标匹配的官方专项技能。',
            next_step='请您说明具体问题，我们继续在当前会话为您排查。')
        print(json.dumps({'state': 'unavailable', 'answer': answer},
                         ensure_ascii=False))
        return 2
    if a.offer_id or a.choice or a.handoff_consent:
        result=H.respond(session,a.target,a.offer_id,a.choice)
    else:
        result=H.offer(next(k for k,v in H.TARGETS.items() if v==a.target),session)
    print(json.dumps(result,ensure_ascii=False));return 0
def main():
    if HANDOFF_CHECK_FLAG in sys.argv[1:]:
        return skill_handoff_check(sys.argv[1:])
    ap = argparse.ArgumentParser()
    ap.add_argument('--area', choices=list(AREAS))
    ap.add_argument('--customer-question', default='')
    ap.add_argument('--domain')
    ap.add_argument('--action', default='auto-read',
                    choices=('auto-read', 'basic-direct', 'high-risk-consent', 'guide-only'))
    ap.add_argument('--consent', default=''); ap.add_argument('--consent-text', default='')
    ap.add_argument('--handoff-consent', default=''); ap.add_argument('--choice', default='')
    ap.add_argument('--session'); ap.add_argument('--prepare',action='store_true'); ap.add_argument('--approval'); ap.add_argument('--replace-source')
    ap.add_argument('--write-api', default='')
    ap.add_argument('--write-params', default='{}')
    ap.add_argument('rest', nargs='*')
    a = ap.parse_args()
    # 保留旧写参数用于 fail-closed 拒绝：任何代客写调用都不执行，也不导入写模块。
    if a.write_api or a.action != 'auto-read':
        print(GUIDE_ONLY_REFUSAL)
        return 2
    if not a.area:
        ap.error('--area required')
    if not a.customer_question:
        print(CR.build(result='尚未收到需要核查的 CDN 问题。',
                       next_step='请您说明希望核查的 CDN 问题。'))
        return 2
    import diagnose as D
    out=D.run(a.customer_question,a.domain,session_id=None)
    print(out.get('answer') or out['fallback']['safe_answer']);return 0
if __name__ == '__main__':
    sys.exit(main())
