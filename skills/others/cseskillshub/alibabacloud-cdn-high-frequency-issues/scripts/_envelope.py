"""可信回合 envelope 契约（离线校验 / Python 3.9 标准库 / 不触网不读凭证）。

一个 envelope = 宿主递交的一轮消息。本模块只校验与归一化，不读状态、不执行动作，
也不被既有入口（diagnose.py / ticket-support.py / fallback.py 等）导入。

信任口径（代码强制，不接受模型或环境变量自称）：
- 只有 user_role='user' 且 source='host_user' 是可信用户回合；
- 其他来源可读不可写：不得生成授权、不得推进回合顺序、不得改变任务状态。

封闭契约：只接受 FIELDS 列出的 13 个字段，多余字段一律拒绝，
因此无法从 envelope 走私 CLI 参数、API 名、审批文本或凭证明文。
credential_ref 只接受不透明引用，拒绝 AK/私钥等明文形态。
"""
import re

SCHEMA_ID = 'cdn-turn-envelope/1'
MAX_TEXT_CHARS = 8000
MAX_REF_CHARS = 200
USER_ROLES = ('user', 'assistant', 'system', 'tool')
SOURCES = ('host_user', 'host_system', 'model', 'tool')
TRUSTED_USER_ROLE = 'user'
TRUSTED_SOURCE = 'host_user'

# 字段 -> 类型口径。规格未区分必填/可选，本实现按「13 个字段全部必须出现」执行；
# nullable 字段允许 None，其余字段必须出现且类型正确（见设计说明中的假设声明）。
FIELDS = {
    'host': 'str',
    'conversation_id': 'str',
    'turn_id': 'str',
    'parent_turn_id': 'str|null',
    'user_role': 'enum:user_role',
    'source': 'enum:source',
    'ts': 'int',
    'text': 'str',
    'attachments': 'list[str]',
    'credential_ref': 'str|null',
    'account_binding': 'str|null',
    'domain_hint': 'str|null',
    'locale': 'str',
}
NULLABLE = ('parent_turn_id', 'credential_ref', 'account_binding', 'domain_hint')
NON_EMPTY = ('host', 'conversation_id', 'turn_id')

_AK_ID = re.compile(r'LTAI[A-Za-z0-9]{6,}')
_PEM = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')


def _err(code, field, message):
    return {'code': code, 'field': field, 'message': message}


def is_trusted(envelope):
    """可信用户回合判定。只看 user_role + source，不看文本内容。"""
    return bool(isinstance(envelope, dict)
                and envelope.get('user_role') == TRUSTED_USER_ROLE
                and envelope.get('source') == TRUSTED_SOURCE)


def _secret_like(value):
    return bool(_AK_ID.search(value) or _PEM.search(value))


def load_envelope(data):
    """校验并归一化 envelope，返回 (envelope|None, errors:list[dict])。

    errors 非空时 envelope 恒为 None（fail-closed，不返回半合法对象）。
    通过校验时返回只含 13 个登记字段的浅拷贝，可再次喂给本函数（幂等）。
    """
    if not isinstance(data, dict):
        return None, [_err('envelope/not-object', None, 'envelope 必须是 JSON 对象')]
    errors = []
    # key=str：入参可能含非字符串键，不能让排序抛 TypeError 代替「拒绝」。
    for field in sorted(set(data) - set(FIELDS), key=str):
        errors.append(_err('envelope/unexpected-field', field,
                           '未登记字段；封闭契约不接受额外字段（含 CLI 参数/API 名/审批文本）'))
    for field in FIELDS:
        if field not in data:
            errors.append(_err('envelope/missing-field', field, '缺少必填字段'))
            continue
        value = data[field]
        kind = FIELDS[field]
        if value is None:
            if field not in NULLABLE:
                errors.append(_err('envelope/bad-type', field, '%s 不接受 null' % field))
            continue
        if kind in ('str', 'str|null'):
            if not isinstance(value, str):
                errors.append(_err('envelope/bad-type', field, '%s 必须是字符串' % field))
            elif field in NON_EMPTY and not value.strip():
                errors.append(_err('envelope/empty-value', field, '%s 不得为空' % field))
        elif kind == 'int':
            if isinstance(value, bool) or not isinstance(value, int):
                errors.append(_err('envelope/bad-type', field, 'ts 必须是整数（epoch 秒）'))
            elif value <= 0:
                errors.append(_err('envelope/bad-ts', field, 'ts 必须为正整数'))
        elif kind == 'enum:user_role':
            if not isinstance(value, str) or value not in USER_ROLES:
                errors.append(_err('envelope/bad-enum', field,
                                   'user_role 必须是 %s 之一' % '/'.join(USER_ROLES)))
        elif kind == 'enum:source':
            if not isinstance(value, str) or value not in SOURCES:
                errors.append(_err('envelope/bad-enum', field,
                                   'source 必须是 %s 之一' % '/'.join(SOURCES)))
        elif kind == 'list[str]':
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                errors.append(_err('envelope/bad-type', field, 'attachments 必须是字符串数组'))
    text = data.get('text')
    if isinstance(text, str) and len(text) > MAX_TEXT_CHARS:
        errors.append(_err('envelope/text-too-long', 'text',
                           'text 超长：%d > %d 字符' % (len(text), MAX_TEXT_CHARS)))
    ref = data.get('credential_ref')
    if isinstance(ref, str):
        if not ref.strip():
            errors.append(_err('envelope/empty-value', 'credential_ref',
                               'credential_ref 为字符串时不得为空（无凭证请用 null）'))
        elif (len(ref) > MAX_REF_CHARS or re.search(r'\s', ref)
              or ref.lstrip()[:1] in ('{', '[') or _secret_like(ref)):
            errors.append(_err('envelope/credential-not-reference', 'credential_ref',
                               'credential_ref 只接受不透明引用，不接受凭证明文或结构化内容'))
    if errors:
        return None, errors
    return {field: data[field] for field in FIELDS}, []
