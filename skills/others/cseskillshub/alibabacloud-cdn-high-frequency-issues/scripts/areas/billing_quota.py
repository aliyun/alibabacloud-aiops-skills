"""billing-quota 检查链：资源包抵扣范围→账单明细→配额/限流。账号级读不需域名。统一对客格式。"""
from . import _base as B
import _intel, datetime
CHECKS = ['QueryResourcePackageInstances 抵扣范围', 'DescribeCdnUserQuota 配额', 'QueryBill 账单明细']
def run(question=None, **kw):
    intel=_intel.rule_first('billing-quota', question)
    r = B.cli(['bssopenapi','query-resource-package-instances'])
    if intel:
        text=B.intel_card(intel, read_ok=bool(r['ok']), checked_label='资源包清单')
    else:
        text='\n'.join(B.degraded('billing-quota',CHECKS,
                                  extra_steps=['核对资源包类型/地域/计费项是否匹配；如需提升配额，请在配额中心提交申请']))
    return text.split('\n')
