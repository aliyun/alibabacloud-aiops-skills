"""access-diagnosis 检查链：DNS/CNAME→域名状态→节点/状态码→回源→证书→缓存。统一对客格式。"""
from . import _base as B
import _intel
CHECKS = ['dig CNAME 接入', 'DescribeCdnDomainDetail 域名状态', 'DescribeDomainConfigs 回源/缓存', 'DescribeDomainHttpCodeData 状态码']
def run(domain=None, question=None, **kw):
    intel=_intel.rule_first('access-diagnosis', question)
    r = B.cli(['cdn','describe-cdn-domain-detail','--domain-name',domain]) if domain else {'ok':False,'err':'no domain','out':''}
    extra=['浏览器 F12 网络面板查看响应头 EagleID 与状态码',
           '绕过 CDN 直接访问源站测试，以区分问题出在源站还是 CDN']
    if intel:
        text=B.intel_card(intel, read_ok=bool(domain and r['ok']),
                          checked_label='域名基本信息与证书状态',
                          next_step=None if domain else '请您提供完整加速域名后重试，我们再为您核查。')
    else:
        text='\n'.join(B.degraded('access-diagnosis',CHECKS,extra_steps=extra))
    return text.split('\n')
