"""domain-cert-config 检查链：接入/CNAME→证书部署(CDN侧)→鉴权/防盗链/IP。统一对客格式。"""
from . import _base as B
import _intel
CHECKS = ['DescribeCdnDomainDetail 接入/证书', 'DescribeDomainConfigs 鉴权/referer/IP']
def run(domain=None, question=None, **kw):
    intel=_intel.rule_first('domain-cert-config', question)
    r = B.cli(['cdn','describe-cdn-domain-detail','--domain-name',domain]) if domain else {'ok':False,'err':'no domain','out':''}
    extra=['核对证书链与域名匹配；HTTPS 异常而 HTTP 正常时，优先核对 CDN 侧证书与 SNI',
           '注意：证书在 CDN 侧部署与在源站部署是两回事，需分别核对']
    if intel:
        text=B.intel_card(intel, read_ok=bool(domain and r['ok']),
                          checked_label='域名基本信息与证书状态',
                          next_step=None if domain else '请您提供完整加速域名后重试，我们再为您核查。')
    else:
        text='\n'.join(B.degraded('domain-cert-config',CHECKS,extra_steps=extra))
    return text.split('\n')
