"""Bounded, explicitly opted-in measurements of verified public service endpoints."""
import http.client
import ipaddress
import re
import shutil
import socket
import ssl
import subprocess

from _public_dns import PUBLIC_RESOLVERS, dig_argv

TIMEOUT=5

def public(ip):
    try:
        addr=ipaddress.ip_address(ip); return addr.is_global and not addr.is_multicast
    except (TypeError,ValueError): return False

def hostname(s):
    return isinstance(s,str) and len(s)<=253 and all(re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?',x) for x in s.split('.')) and '.' in s

def _dig_short(domain,record_type):
    if not shutil.which('dig'):return []
    values=[]
    for resolver in PUBLIC_RESOLVERS:
        try:
            p=subprocess.run(dig_argv(domain,record_type,resolver),capture_output=True,text=True,timeout=TIMEOUT)
        except (OSError,subprocess.TimeoutExpired):continue
        if p.returncode==0:
            values.extend(x.strip() for x in p.stdout.splitlines() if x.strip())
    return values

def resolve_a(host):
    if not hostname(host): return None
    if public(host): return host
    ips=[x for x in _dig_short(host,'A') if re.fullmatch(r'[0-9.]+',x)]
    return ips[0] if ips and all(public(x) for x in ips) else None

def cname_check(domain,expected=None):
    out={'cname':None,'is_cdn':None}
    if not hostname(domain):return out
    vals=[x.lower().rstrip('.') for x in _dig_short(domain,'CNAME') if hostname(x.rstrip('.'))]
    if vals and len(set(vals))==1:
        out.update(cname=vals[0],is_cdn=(vals[0]==expected.lower().rstrip('.')) if expected else None)
    return out

def http_probe(host,ip,scheme='https',path='/',port=None):
    result={'ok':False,'status':None,'beian_block':None,'tls':{'ok':None}}; sock=None;conn=None
    if not public(ip) or not hostname(host) or scheme not in ('http','https') or not path.startswith('/') or re.search(r'[\x00-\x20\x7f]',path):return result
    port=int(port or (443 if scheme=='https' else 80))
    if port not in (80,443):return result
    try:
        sock=socket.create_connection((ip,port),timeout=TIMEOUT)
        if scheme=='https':
            sock=ssl.create_default_context().wrap_socket(sock,server_hostname=host);cert=sock.getpeercert()
            result['tls']={'ok':True,'trusted':True,'san':[x for t,x in cert.get('subjectAltName',[]) if t=='DNS'],'not_after':cert.get('notAfter')}
        conn=http.client.HTTPConnection(host,port,timeout=TIMEOUT);conn.sock=sock
        conn.request('GET',path,headers={'Host':host,'Connection':'close','Accept-Encoding':'identity'}); res=conn.getresponse();status=res.status
        result.update(ok=True,status=status,beian_block=False)
        if status==403:
            body=res.read(8192).decode('utf-8','replace').lower();result['beian_block']=('beian-block' in body or '未备案' in body or '未进行备案' in body)
    except ssl.SSLCertVerificationError:result['tls']={'ok':False,'error':'certificate-verification'}
    except ssl.SSLError:result['tls']={'ok':False,'error':'handshake'}
    except (OSError,http.client.HTTPException,ValueError):pass
    finally:
        if conn:conn.close()
        if sock:sock.close()
    return result

def tls_probe(domain,port=443):return http_probe(domain,resolve_a(domain),'https','/',port)['tls']

def responsibility(node_ok,origin_ok,hijack=False):
    if hijack:return 'local-net-invalid'
    if node_ok is None or origin_ok is None:return 'unknown'
    if node_ok and not origin_ok:return 'origin'
    if not node_ok and origin_ok:return 'cdn'
    return 'both-ok' if node_ok else 'backend-or-network'

def probe(domain,*,expected_cname=None,scheme='https',path='/',origin=None):
    unknown={'ok':False,'status':None,'beian_block':None};cn=cname_check(domain,expected_cname)
    # Only an observed CNAME matching the authenticated configuration identifies an edge.
    n=http_probe(domain,resolve_a(domain),scheme,path) if cn['is_cdn'] is True else dict(unknown); o=dict(unknown)
    # Compare the identical path, scheme and authority; skip custom Host/port mappings.
    if origin and origin.get('content') and str(origin.get('port'))==('443' if scheme=='https' else '80'):
        o=http_probe(domain,resolve_a(origin['content']),scheme,path)
    def success(r):return 200<=r['status']<400 if r.get('ok') and isinstance(r.get('status'),int) else None
    return {'cname':cn,'node':n,'origin':o,'tls':n.get('tls',{'ok':None}),'node_probed':n['ok'],'origin_probed':o['ok'],'responsibility':responsibility(success(n),success(o))}
