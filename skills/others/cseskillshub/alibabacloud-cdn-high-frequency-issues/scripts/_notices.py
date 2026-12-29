#!/usr/bin/env python3
"""客户告知渲染器（离线 / 只读 / Python 3.9 标准库 / fail-closed）。

把“向客户显示什么”收进 references/customer-notices.json 注册表，由代码确定性
渲染，模型不得临时改写文案、注入自由文本、域名、账号、长编号、路径或密钥。

边界：
- 由输出校验层统一渲染，diagnose.py 等运行时入口不直接 import 本模块；
- 不联网、不调用任何云 API、不读取凭证、不写任何文件；
- 只读解析 references/customer-notices.json 与 references/external-skills.json；
- 未知 code、缺参、多余参数、非登记占位符、非法 URL、未登记 slug 一律拒绝。

用法（模块）：
    import _notices as N
    N.render('specialist_instruction', slug='alibabacloud-cdn-refresh-preload')
    renderer = N.NoticeRenderer(N.load_notices(), {'alibabacloud-cdn-refresh-preload'})
    renderer.render('capability_gap')

说明性 schema 见 references/customer-notices.json；本渲染器是权威，不依赖 jsonschema。
同一 code+params 每次输出字节级一致。
"""
import json
import os
import re

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTICES_REL = 'references/customer-notices.json'
CATALOG_REL = 'references/external-skills.json'

SCHEMA_ID = 'cdn-customer-notices/1'
TOP_LEVEL_KEYS = {'schema', 'notices'}
ENTRY_KEYS = {'code', 'severity', 'template', 'required_params', 'action_required'}
SEVERITIES = ('info', 'action_required', 'blocked')
# 客户告知只允许 slug 一种占位符；新增占位符类型必须先在此登记并加校验。
ALLOWED_PARAM_KEYS = {'slug'}
SLUG_RE = re.compile(r'^alibabacloud-[a-z0-9][a-z0-9-]*$')
CODE_RE = re.compile(r'^[a-z][a-z0-9_]*$')
PLACEHOLDER_RE = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*)\}')
DOWNLOAD_URL_TEMPLATE = 'https://skills.aliyun.com/api/public/skills/{slug}/download'
URL_HOST = 'skills.aliyun.com'
_URL_OUT_RE = re.compile(r'https?://[^\s]+')
_URL_OK_RE = re.compile(r'^https://' + re.escape(URL_HOST) + r'/api/public/skills/([a-z0-9-]+)/download$')

# 模板/参数值里不允许出现的客户可识别形态（官方下载 URL 先被剔除再扫描）。
_UNSAFE_PATTERNS = (
    re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+'),                 # email / 账号
    re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b'),              # IP
    re.compile(r'\b\d{10,}\b'),                              # 长数字（账号/长编号）
    re.compile(r'\bLTAI[A-Za-z0-9]{4,}\b'),                  # AK ID
    re.compile(r'(?:^|[\s"\'(（])(?:[A-Za-z]:)?[/~][^\s"\'）)]*'),  # 绝对/家目录路径
)
_VALUE_DOMAIN_RE = re.compile(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.[a-z]{2,}', re.I)
_MAX_TEMPLATE = 600
_MAX_VALUE = 128


class NoticeError(ValueError):
    """渲染/校验拒绝。reason 是固定原因码，detail 不含客户可识别信息。"""

    def __init__(self, reason, detail=None):
        self.reason = reason
        self.detail = detail
        super().__init__(reason if detail is None else '%s: %s' % (reason, detail))


def _read_json(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def load_notices(path=None):
    return _read_json(path or os.path.join(REPO_ROOT, *NOTICES_REL.split('/')))


def load_registered_slugs(catalog_path=None):
    """从专项目录提取已登记 slug（最小读取，fail-closed：异常即空集）。"""
    path = catalog_path or os.path.join(REPO_ROOT, *CATALOG_REL.split('/'))
    try:
        data = _read_json(path)
        skills = data.get('skills') if isinstance(data, dict) else None
        if not isinstance(skills, list):
            return set()
        return {e['slug'] for e in skills
                if isinstance(e, dict) and isinstance(e.get('slug'), str)
                and SLUG_RE.match(e['slug'])}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _placeholders(template):
    return PLACEHOLDER_RE.findall(template)


def _brace_safe(template):
    # 去掉全部合法占位符后不得残留任何花括号（拒绝 {slug!r}/{slug.__class__}/{{}}）。
    return '{' not in PLACEHOLDER_RE.sub('', template) and '}' not in PLACEHOLDER_RE.sub('', template)


def _template_pii_safe(template):
    rest = template.replace(DOWNLOAD_URL_TEMPLATE, '')
    if '://' in rest:
        return False
    return not any(p.search(rest) for p in _UNSAFE_PATTERNS)


def validate_notices(data):
    """结构校验，返回错误列表（每项 {code, reason}）。空列表 = 合法。"""
    errors = []

    def err(code, reason):
        errors.append({'code': code, 'reason': reason})

    if not isinstance(data, dict):
        return [{'code': None, 'reason': 'not_object'}]
    if set(data) != TOP_LEVEL_KEYS:
        err(None, 'top_level_keys')
    if data.get('schema') != SCHEMA_ID:
        err(None, 'schema')
    notices = data.get('notices')
    if not isinstance(notices, list):
        err(None, 'notices_not_list')
        return errors
    seen = set()
    for entry in notices:
        if not isinstance(entry, dict):
            err(None, 'entry_not_object')
            continue
        code = entry.get('code')
        label = code if isinstance(code, str) else None
        if set(entry) != ENTRY_KEYS:
            err(label, 'entry_keys')
        if not isinstance(code, str) or not CODE_RE.match(code):
            err(label, 'code_format')
        elif code in seen:
            err(label, 'duplicate_code')
        else:
            seen.add(code)
        if entry.get('severity') not in SEVERITIES:
            err(label, 'severity')
        if not isinstance(entry.get('action_required'), bool):
            err(label, 'action_required_type')
        params = entry.get('required_params')
        if not isinstance(params, list) or any(not isinstance(p, str) for p in params):
            err(label, 'required_params_type')
            params = []
        if len(set(params)) != len(params):
            err(label, 'required_params_duplicate')
        if any(p not in ALLOWED_PARAM_KEYS for p in params):
            err(label, 'required_params_unregistered')
        template = entry.get('template')
        if not isinstance(template, str) or not template.strip():
            err(label, 'template_empty')
            continue
        if len(template) > _MAX_TEMPLATE or any(ord(c) < 32 for c in template):
            err(label, 'template_unsafe')
        if not _brace_safe(template):
            err(label, 'template_placeholder_unregistered')
        if set(_placeholders(template)) != set(params):
            err(label, 'placeholder_param_mismatch')
        if not _template_pii_safe(template):
            err(label, 'template_pii')
        if '://' in template:
            if template.count(DOWNLOAD_URL_TEMPLATE) != 1 \
                    or '://' in template.replace(DOWNLOAD_URL_TEMPLATE, ''):
                err(label, 'template_url_not_allowlisted')
            if 'slug' not in params:
                err(label, 'template_url_missing_slug')
    return errors


def _value_unsafe(value):
    if len(value) > _MAX_VALUE or any(ord(c) < 32 for c in value):
        return True
    if '://' in value or '@' in value or '\\' in value:
        return True
    if value.startswith('/') or value.startswith('~'):
        return True
    if _VALUE_DOMAIN_RE.search(value):
        return True
    return any(p.search(value) for p in _UNSAFE_PATTERNS)


class NoticeRenderer:
    """确定性渲染器。构造即校验；render 对未知 code/缺参/多余参数/非法值 fail-closed。"""

    def __init__(self, notices_data, registered_slugs):
        errors = validate_notices(notices_data)
        if errors:
            raise NoticeError('notices_invalid', errors)
        self._by_code = {e['code']: e for e in notices_data['notices']}
        self._slugs = frozenset(registered_slugs or ())

    def codes(self):
        return sorted(self._by_code)

    def _check_value(self, key, value):
        if not isinstance(value, str):
            raise NoticeError('invalid_param_value', key)
        if key == 'slug':
            if not SLUG_RE.match(value):
                raise NoticeError('invalid_param_value', 'slug')
            if value not in self._slugs:
                raise NoticeError('skill_not_registered', value)
        if _value_unsafe(value):
            raise NoticeError('unsafe_param_value', key)

    def _format(self, template, params):
        return PLACEHOLDER_RE.sub(lambda m: params[m.group(1)], template)

    def _check_output_urls(self, message):
        for url in _URL_OUT_RE.findall(message):
            match = _URL_OK_RE.match(url)
            if not match or match.group(1) not in self._slugs:
                raise NoticeError('unsafe_url', url)

    def render(self, code, **params):
        entry = self._by_code.get(code)
        if entry is None:
            raise NoticeError('unknown_notice_code', code)
        required = set(entry['required_params'])
        provided = set(params)
        if required - provided:
            raise NoticeError('missing_params', sorted(required - provided))
        if provided - required:
            raise NoticeError('unexpected_params', sorted(provided - required))
        for key in sorted(required):
            self._check_value(key, params[key])
        message = self._format(entry['template'], params)
        self._check_output_urls(message)
        return {'code': code, 'severity': entry['severity'],
                'action_required': entry['action_required'], 'message': message}


_DEFAULT_RENDERER = None


def default_renderer():
    global _DEFAULT_RENDERER
    if _DEFAULT_RENDERER is None:
        _DEFAULT_RENDERER = NoticeRenderer(load_notices(), load_registered_slugs())
    return _DEFAULT_RENDERER


def render(code, **params):
    return default_renderer().render(code, **params)
