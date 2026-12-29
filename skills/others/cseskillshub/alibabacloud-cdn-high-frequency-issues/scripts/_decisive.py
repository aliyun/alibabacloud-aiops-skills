"""Ask for the one decisive unknown instead of asserting a probable cause without it.

Deterministic. Evidence presence is judged from what the customer actually supplied, including
the supplied-material markers, so a masked or redacted address still counts as supplied.
Only fault scenes whose root cause cannot be separated without that evidence take this path.
"""
import re
from _turn_input import interpret

URL_OR_HOST = r'https?://|⟦U⟧|⟦H⟧|(?<![a-z0-9.])(?:[a-z0-9-]+\.)+[a-z]{2,}'
STATUS = r'(?<![0-9])[345]\d\d(?![0-9])|报错原文|错误提示|错误代码|截图|⟦A⟧'
TIME = r'\d{1,2}[:：]\d{2}|\d{4}[-/年]\d{1,2}|今天|昨天|刚才|上午|下午|凌晨|时间段|最近|持续'
REGION = r'运营商|电信|联通|移动|地域|地区|省|市|海外|境外|国内|Wi-?Fi| wifi|4G|5G|网络'

# sub-scenario -> (predicate over supplied evidence, the single decisive question)
REQUIRED = {
    '缓存命中率慢': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)) and bool(re.search(TIME, q) or re.search(REGION, q, re.I)),
                 '请提供出现慢的完整 URL（需为 CDN 加速域名而非源站直连地址）、发生时间、客户端地域与运营商，以便区分边缘节点、回源、缓存命中与源站响应慢。'),
    '跨境区域慢': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)) and bool(re.search(REGION, q, re.I)),
               '请提供出现慢的完整 URL 与客户端所在地域/运营商，以便区分跨境链路、边缘节点与回源。'),
    '通用访问待探针': (lambda q, s: bool(re.search(STATUS, q, re.I)) or (bool(re.search(URL_OR_HOST, q, re.I)) and bool(re.search(r'打不开|无法访问|访问不了|不能正常访问|无法显示', q))),
                 '请提供失败的完整 URL 与完整报错原文或 HTTP 状态码（截图也可），以便区分 CDN 边缘、回源与源站侧。'),
    '证书部署失败': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)),
                '请提供出现不安全提示的完整 URL，并确认该域名是否已接入阿里云 CDN，以便区分源站证书与 CDN 节点返回的证书。'),
    'TLS链SNI': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)),
               '请提供出现握手/不安全提示的完整 URL 与客户端报错原文，以便区分证书链、SNI 与域名匹配。'),
    '证书SAN不匹配': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)),
                  '请提供报错的完整 URL 与客户端看到的证书域名，以便核对证书 SAN 是否覆盖该主机名。'),
    '源站不可达5xx': (lambda q, s: bool(re.search(URL_OR_HOST, q, re.I)),
                  '请提供返回 5xx 的完整 URL 与发生时间，以便切割 CDN 边缘与源站责任面。'),
}


def missing(sub, question):
    """Return the single decisive question when the evidence is absent, else None."""
    rule = REQUIRED.get(sub)
    if not rule:
        return None
    ok, ask = rule
    q = question or ''
    supplied = interpret(q)[1]
    text = q
    # Supplied material markers count as evidence of the address even when the value is redacted.
    if 'U' in supplied or 'H' in supplied:
        text = text + ' ⟦H⟧'
    if 'A' in supplied:
        text = text + ' ⟦A⟧'
    if ok(text, supplied):
        return None
    return ask
