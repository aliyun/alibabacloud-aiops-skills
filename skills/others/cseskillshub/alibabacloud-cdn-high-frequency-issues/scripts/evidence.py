#!/usr/bin/env python3
"""证据入口（架构v2）：只供路由/读证据/动作校验/知识候选，不直出对客结论；结论由宿主agent结合references组织。"""
import argparse, json, os, sys, datetime, re, shutil, subprocess
SDIR=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,SDIR)
import _trigger_route as tr, _guardrails as G, _intel, _purpose as P
from areas import _base as B
DOMAIN_APIS={'describe-cdn-domain-detail','describe-cdn-domain-configs','describe-domain-http-code-data','describe-domain-bps-data','describe-domain-certificate-info'}
READS={'cname':[], 'access-diagnosis':[['cdn','describe-cdn-domain-detail'],['cdn','describe-cdn-domain-configs'],['cdn','describe-domain-http-code-data'],['cdn','describe-domain-bps-data']],
 'domain-cert-config':[['cdn','describe-cdn-domain-detail'],['cdn','describe-domain-certificate-info'],['cdn','describe-cdn-domain-configs'],['dcdn','describe-dcdn-user-domains']],
 'billing-quota':[['bssopenapi','query-resource-package-instances','--page-size','100'],['bssopenapi','query-bill'],['bssopenapi','query-account-balance'],['cdn','describe-cdn-user-quota']],
 'cdn-quota':[['cdn','describe-cdn-domain-detail'],['cdn','describe-cdn-user-quota'],['cdn','describe-user-domains'],['cdn','describe-domain-bps-data']],
 'consult-compliance-log':[]}
from _public_dns import PUBLIC_RESOLVERS, dig_argv  # self-check: allow INFO-PUBLIC-IP,NET-UNTRUSTED 已在网络目的地章节声明并经需求方授权的公共DNS只读解析用途；解析器字面量已移至共享模块 scripts/_public_dns.py（登记见 dev-tools/audit-records/self-check-suppressions.md）


def _dig_cname(domain,resolver):
    if not shutil.which('dig'):
        return None
    try:
        p=subprocess.run(dig_argv(domain,'CNAME',resolver),
                         capture_output=True,text=True,timeout=5)
    except (OSError,subprocess.TimeoutExpired):
        return None
    if p.returncode!=0:
        return None
    return [x.strip().rstrip('.').lower() for x in p.stdout.splitlines() if x.strip()]


def _public_cname_read(domain,assigned):
    """公共 DNS 只读观测：两个解析器，字段只保留布尔值。"""
    out={'source_type':'dns_public',
         'source_ref':'resolvers:'+','.join(PUBLIC_RESOLVERS),
         'fields':{},'error_code':None,'redactions':[]}
    if not shutil.which('dig'):
        out['status']='missing'
        return out
    responders=[]; matches=[]; present=False
    for resolver in PUBLIC_RESOLVERS:
        values=_dig_cname(domain,resolver)
        if values is not None:
            responders.append(values)
            present = present or bool(values)
            if assigned:
                matches.append(bool(values) and all(value==assigned for value in values))
    out['status']='ok' if responders else 'timeout'
    out['fields']['CnamePresent']=present
    if len(responders)>=2 and assigned:
        out['fields']['ChainMatches']=all(matches)
    return out


def _cname_reads(domain):
    reads=[]

    def add(api, res):
        reads.append({'api':api,'ok':res['ok'],'code':res.get('code',''),
                      'out':res['out'],'err':res['err']})

    add('cdn describe-cdn-domain-detail',
        _dispatch_read('cdn','describe-cdn-domain-detail',domain))
    zones=B.cli(['alidns','describe-domains','--page-number','1','--page-size','50'])
    reads.append({'api':'alidns describe-domains','ok':zones['ok'],
                  'code':zones.get('code',''),'out':zones['out'],'err':zones['err']})
    zone=None
    if zones['ok']:
        try:
            for item in json.loads(zones['out']).get('Domains',{}).get('Domain',[]):
                name=item.get('DomainName')
                if name and (domain==name or domain.endswith('.'+name)):
                    zone=name
                    break
        except Exception:
            zone=None
    if zone:
        recs=B.cli(['alidns','describe-domain-records','--domain-name',zone,
                    '--page-number','1','--page-size','500'])
        reads.append({'api':'alidns describe-domain-records','ok':recs['ok'],
                      'code':recs.get('code',''),'out':recs['out'],'err':recs['err']})
    assigned=''
    try:
        payload=json.loads(reads[0]['out'])
        model=payload.get('GetDomainDetailModel') or payload.get('DomainDetailModel') or payload
        assigned=(model.get('Cname') or '').strip().rstrip('.').lower()
    except Exception:
        assigned=''
    reads.append(_public_cname_read(domain,assigned))
    return reads


def _ownership_reads(domain,full=True):
    """域名归属/TXT 验证方向的只读证据（尽力而为的补充采集）。

    只用已登记的 alidns DescribeDomains/DescribeDomainRecords：先列 zone，
    再读最长匹配 zone 的记录；无匹配 zone -> 只有 zones 一条读。
    读取失败不阻塞主场景：本组读取不参与 credential_state 判定，
    事实层（facts.extract/域名状态引擎）对失败/缺失不产事实（fail-closed）。
    """
    reads=[]
    zones=B.cli(['alidns','describe-domains','--page-number','1','--page-size','50'])
    reads.append({'api':'alidns describe-domains','ok':zones['ok'],
                  'code':zones.get('code',''),
                  'out':zones['out'] if full else zones['out'][:600],
                  'err':zones['err'] if full else zones['err'][:200]})
    zone=None
    if zones['ok']:
        try:
            for item in json.loads(zones['out']).get('Domains',{}).get('Domain',[]):
                name=item.get('DomainName')
                if name and (domain==name or domain.endswith('.'+name)):
                    if zone is None or len(name)>len(zone):
                        zone=name
        except Exception:
            zone=None
    if zone:
        recs=B.cli(['alidns','describe-domain-records','--domain-name',zone,
                    '--page-number','1','--page-size','500'])
        reads.append({'api':'alidns describe-domain-records','ok':recs['ok'],
                      'code':recs.get('code',''),
                      'out':recs['out'] if full else recs['out'][:600],
                      'err':recs['err'] if full else recs['err'][:200]})
    return reads


def collect(q,domain=None,area=None,full=True):
    from types import SimpleNamespace
    a=SimpleNamespace(domain=domain,area=area,full_out=full)
    lx=tr.load_lexicon(SDIR); top=tr.rank_areas(q,lx)
    area=a.area or tr.priority_route(q) or (top[0][0] if top else None)
    if area is None and domain and re.search(r'cname|解析',q,re.I):
        area='cname'
    reads=[]
    ownership=[]  # 归属/TXT 方向补充读取；不参与 credential_state 判定
    purpose=P.recognize(q)
    if purpose is not None and not a.area:
        area=P.GOALS[purpose.goals[0]][2] if purpose.goals else None
    policy_only=bool(re.search(r'规则|选型|区别|计费方式|如何办理|如何生成|怎么生成',q)) and not re.search(r'我的|当前|本账号|剩余|失败',q)
    policy_only = (policy_only or P.general_only(q) or purpose is not None) and not a.area  # 显式 area（V2 按 goal）不被 purpose/policy_only 压空 reads；未显式 area（V1）行为不变
    if area=='cname' and a.domain:
        reads=_cname_reads(a.domain)
        if not a.full_out:
            for r in reads:
                if 'out' in r:
                    r['out']=r['out'][:600]
                if 'err' in r:
                    r['err']=r['err'][:200]
    elif not policy_only and (a.domain or area in ('billing-quota','cdn-quota')):
        for r in READS.get(area,[]):
            if area=='billing-quota' and re.search(r'配额|提额|quota',q,re.I) and r[1]!='describe-cdn-user-quota': continue
            if r[1] in DOMAIN_APIS and not a.domain: continue
            res=_dispatch_read(r[0],r[1],a.domain)
            reads.append({'api':' '.join(r),'ok':res['ok'],'code':res.get('code',''),'out':res['out'] if a.full_out else res['out'][:600],'err':res['err'] if a.full_out else res['err'][:200]})
        if area=='domain-cert-config' and a.domain:
            ownership=_ownership_reads(a.domain,a.full_out)
    # C1/C4: 域名读全 NotFound → 先列账号实际域名澄清，抑制 intel 猜测，不替换客户指定域
    clarify=None
    if area in ('access-diagnosis','domain-cert-config') and a.domain and reads:
        dr=[r for r in reads if ('describe-cdn-domain-detail' in r['api'] or 'describe-cdn-domain-configs' in r['api'])]
        if dr and all((not r['ok']) and any(k in r['err'] for k in ('NotFound','not belong','NotExist')) for r in dr):
            lst=B.cli(['cdn','describe-user-domains','--page-size','50']); doms=[]
            try: doms=[x.get('DomainName') for x in json.loads(lst['out']).get('Domains',{}).get('PageData',[])]
            except Exception: pass
            clarify={'reason':'all-domain-reads-NotFound','account_domains':doms,
                     'action':'先与客户澄清目标域名/归属账号；不得用 intel 首位猜测；不得替换为账号内其他域名'}
    intel=_intel.rule_first(area,q) if (area and not clarify) else None
    cred='ok'
    for r in reads:
        cs=B.credential_state(r)
        if cs!='ok': cred=cs; break
    if area=='billing-quota' and cred=='ok' and reads and not any(r.get('ok') for r in reads): cred='read-error'
    # 归属/TXT 补充读取在 credential_state 判定之后并入 reads：
    # alidns 无权限/失败不得把证书/域名状态主场景短路成凭证指引。
    reads.extend(ownership)
    return {'target_domain':domain,'area':area,'credential_state':cred,'scenario':tr.rank_scenario(q,SDIR),'route_top3':[t[0] for t in top[:3]],'external':([] if purpose else tr.external_signal(q)),
      'reads':reads,'intel':intel,'clarify_domains':clarify,'slots':G.detect_known_slots(q),'credential':'default-chain'}


def _dispatch_read(product, op, domain):
    """Fail-closed fixed read dispatch; every CLI call keeps literal API args."""
    if product=='cdn' and op=='describe-cdn-domain-detail':
        return B.cli(['cdn','describe-cdn-domain-detail','--domain-name',domain])
    if product=='cdn' and op=='describe-cdn-domain-configs':
        return B.cli(['cdn','describe-cdn-domain-configs','--domain-name',domain])
    if product=='cdn' and op=='describe-domain-http-code-data':
        return B.cli(['cdn','describe-domain-http-code-data','--domain-name',domain])
    if product=='cdn' and op=='describe-domain-bps-data':
        return B.cli(['cdn','describe-domain-bps-data','--domain-name',domain])
    if product=='cdn' and op=='describe-cdn-user-quota':
        return B.cli(['cdn','describe-cdn-user-quota'])
    if product=='cdn' and op=='describe-domain-certificate-info':
        return B.cli(['cdn','describe-domain-certificate-info','--domain-name',domain])
    if product=='cdn' and op=='describe-user-domains':
        return B.cli(['cdn','describe-user-domains'])
    if product=='dcdn' and op=='describe-dcdn-user-domains':
        return B.cli(['dcdn','describe-dcdn-user-domains'])
    if product=='bssopenapi' and op=='query-resource-package-instances':
        return B.cli(['bssopenapi','query-resource-package-instances','--page-size','100'])
    if product=='bssopenapi' and op=='query-bill':
        return B.cli(['bssopenapi','query-bill','--billing-cycle',datetime.date.today().strftime('%Y-%m')])
    if product=='bssopenapi' and op=='query-account-balance':
        return B.cli(['bssopenapi','query-account-balance'])
    return {'ok':False,'code':'UnregisteredRead','out':'','err':'unregistered read'}


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--question','--customer-question',required=True);ap.add_argument('--domain');ap.add_argument('--area',choices=READS);ap.add_argument('--full-out',action='store_true');a=ap.parse_args();print(json.dumps(collect(a.question,a.domain,a.area,a.full_out),ensure_ascii=False))
