"""锚点完整性校验：运行时不搜索，只校验/引用冻结锚点。

边界：
1. fail-whole：锚点文件作为整体校验（字段白名单/唯一id/注册产品/合法kind/每域上限）；
   单条坏记录拒绝整文件→verdict=anchors-rejected，调用方改从区域知识作答、不引用。
2. 不伪造文档：help.aliyun.com 对错slug返回200+not-found壳→soft-404；状态码≠有body。
   每run至多fetch一个official body；blocked/oversized/console-url 各自降级verdict。
3. 不运行时判定口径冲突：conflict-hold 锚点带两个官方来源与对客措辞，表面两者不选边。
selftest() 纯函数无网络。
"""
import json, os, re, hashlib, urllib.request, urllib.error

REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'references')
FIELDS = {'id', 'kind', 'area', 'url', 'rule', 'keywords', 'verified', 'status', 'body_hash', 'sources', 'customer_wording', 'per_account_override'}
PRODUCTS = ('cdn', 'dcdn', 'esa', 'waf', 'user-center')
KINDS = ('T1', 'T2')
PER_AREA_CAP = 8
SOFT404_BYTES = 24666
_PROBED = {}


def load_and_validate(path=None):
    path = path or os.path.join(REF, 'doc-anchors.json')
    try:
        with open(path, encoding='utf-8') as handle:
            doc = json.load(handle)
        anchors = doc['anchors']
    except Exception:
        return [], 'anchors-rejected'
    seen = set(); per_area = {}
    for a in anchors:
        if not isinstance(a, dict) or set(a.keys()) - FIELDS:
            return [], 'anchors-rejected'
        if not a.get('id') or a['id'] in seen:
            return [], 'anchors-rejected'
        seen.add(a['id'])
        if a.get('kind') not in KINDS:
            return [], 'anchors-rejected'
        url = a.get('url', '')
        if not any(p in url for p in PRODUCTS):
            return [], 'anchors-rejected'
        per_area[a.get('area')] = per_area.get(a.get('area'), 0) + 1
        if per_area[a.get('area')] > PER_AREA_CAP:
            return [], 'anchors-rejected'
    return anchors, 'ok'


def _is_soft_404(status, body):
    if status != 200:
        return False
    b = body or b''
    if len(b) == SOFT404_BYTES:
        return True
    return bool(re.search(rb'page not found|404|not-found', b[:4000], re.I)) and len(b) < 40000


def probe_one(url, timeout=15):
    if url in _PROBED:
        return _PROBED[url]
    if 'console.aliyun.com' in url:
        v = 'console-url'
    else:
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'cdn-skill-docref'}), timeout=timeout)
            body = r.read(200000)
            if len(body) >= 200000:
                v = 'oversized'
            elif _is_soft_404(r.status, body):
                v = 'soft-404'
            else:
                v = 'ok'
        except urllib.error.HTTPError as e:
            v = 'soft-404' if e.code == 404 else 'http-%d' % e.code
        except Exception:
            v = 'blocked-egress'
    _PROBED[url] = v
    return v


def citation_lines(area, question, anchors=None, probe=False):
    anchors, verdict = load_and_validate() if anchors is None else (anchors, 'ok')
    if verdict != 'ok':
        return [], verdict
    import fallback as FB
    kw = FB._keywords(question)
    scored = []
    for a in anchors:
        if area and a.get('area') != area:
            continue
        if a.get('status') == 'conflict-hold':
            scored.append((0, a))  # 表面冲突双方,不选边
            continue
        hits = sum(1 for k in kw if k in ' '.join(a.get('keywords', [])) + a.get('rule', ''))
        if hits:
            scored.append((hits, a))
    scored.sort(key=lambda t: -t[0])
    lines = []; probed = 0
    for _, a in scored[:3]:
        if a.get('status') == 'conflict-hold':
            lines.append('官方口径需按你的条件确认: ' + a.get('customer_wording', '') + ' | ' + ' ; '.join(a.get('sources', [])))
            continue
        if probe and probed < 1:
            v = probe_one(a['url']); probed += 1
            if v != 'ok':
                continue
        lines.append(a['rule'] + ' ' + a['url'])
    return lines, 'ok'


def selftest():
    assert _is_soft_404(200, b'x' * SOFT404_BYTES)
    assert not _is_soft_404(200, b'<html>real doc body</html>' * 100)
    assert not _is_soft_404(404, b'')
    bad = [{'id': 'x', 'kind': 'T1', 'area': 'a', 'url': 'https://help.aliyun.com/zh/cdn/x', 'rule': 'r', 'keywords': [], 'verified': True, 'status': 'active', 'EXTRA': 1}]
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, 'anchors.json')
        with open(p, 'w', encoding='utf-8') as handle:
            json.dump({'anchors': bad}, handle)
        assert load_and_validate(p)[1] == 'anchors-rejected'
    return True


if __name__ == '__main__':
    a, v = load_and_validate()
    print('validate:', v, 'anchors:', len(a), 'selftest:', selftest())
