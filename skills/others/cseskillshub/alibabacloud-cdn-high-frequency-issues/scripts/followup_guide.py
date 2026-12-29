#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""固定追问与操作路径模板（RequestId/eagleid、附件/截图、工程师/研发提醒）。

固定话术工具，边界：
- 只读 references/followup-templates.json 并整份校验；不查询后台、不做 RequestId 后台反查、
  不读取附件/不做 OCR/读图、不联网、不写文件、不调用云 API、不读取凭证；
- 不声称“已升级/已联系工程师/已通知研发/已提交支持请求/已读取附件/已查询后台”等执行断言；
- 不 import 离线库（capability / evidence_engine / output_gate），保持运行时隔离；
  对客文本安全由模板内容与测试（output_gate.scan_output_text）保证，本脚本不调用输出校验；
- 输出确定性：同输入多次运行字节级一致；无时变字段、无随机、无 wall-clock；
- 模板非法 / 未知 id / 用法错误 -> 固定安全错误（exit 2，fail-closed JSON），不抛栈、
  不输出半份模板。

用法：
    python3 -B scripts/followup_guide.py --list [--json]
    python3 -B scripts/followup_guide.py --id <request_id_guide|attachment_followup|engineer_reminder> [--json]
    python3 -B scripts/followup_guide.py --id <id> --root <repo-root>   # 测试用：指定数据目录
输出默认即 JSON（--json 为显式声明，效果相同）；对客只发送返回 JSON 的 answer 字段。
退出码：0 = 成功；2 = 用法错误 / 未知 id / 模板非法（fail-closed）。
"""
import argparse
import json
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import customer_report  # noqa: E402

REPO_ROOT = os.path.dirname(SDIR)
TEMPLATES_REL = 'references/followup-templates.json'

SCHEMA = 'cdn-followup-templates/1'
ACTION_CLASS = 'guide-only'
TEMPLATE_IDS = ('request_id_guide', 'attachment_followup', 'engineer_reminder')
TOP_KEYS = {'schema', 'templates'}
TEMPLATE_KEYS = {'id', 'title', 'result', 'answer', 'next_steps', 'limits'}
TEMPLATE_OPTIONAL_KEYS = {'followup'}


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_steps(value):
    return (isinstance(value, list) and 1 <= len(value) <= 4
            and all(_nonempty_str(item) for item in value))


def _valid_limits(value):
    return (isinstance(value, list) and 1 <= len(value) <= 2
            and all(_nonempty_str(item) for item in value))


def validate_templates(doc):
    """整份校验，返回错误码列表（空 = 合法）。封闭契约：未登记字段/缺字段/非法值一律拒绝。"""
    if not isinstance(doc, dict):
        return ['not-object']
    errors = []
    if set(doc) != TOP_KEYS:
        errors.append('top-level-keys')
    if doc.get('schema') != SCHEMA:
        errors.append('schema')
    items = doc.get('templates')
    if not isinstance(items, list) or len(items) != len(TEMPLATE_IDS):
        errors.append('template-count')
        return errors
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            errors.append('template-keys')
            continue
        keys = set(item)
        if keys != TEMPLATE_KEYS and keys != TEMPLATE_KEYS | TEMPLATE_OPTIONAL_KEYS:
            errors.append('template-keys')
            continue
        tid = item['id']
        if not isinstance(tid, str) or tid not in TEMPLATE_IDS or tid in seen:
            errors.append('template-id')
        else:
            seen.add(tid)
        if not _nonempty_str(item['title']):
            errors.append('title')
        if not _nonempty_str(item['result']):
            errors.append('result')
        if not _nonempty_str(item['answer']):
            errors.append('answer')
        if 'followup' in item and not _nonempty_str(item['followup']):
            errors.append('followup')
        if not _valid_steps(item['next_steps']):
            errors.append('next_steps')
        if not _valid_limits(item['limits']):
            errors.append('limits')
    if seen != set(TEMPLATE_IDS):
        errors.append('id-set')
    return errors


def load_templates(root=None):
    """读取并整份校验；合法 -> {id: template}，不可读/非法 -> None（fail-closed）。"""
    base = REPO_ROOT if root is None else root
    doc = _read_json(os.path.join(base, *TEMPLATES_REL.split('/')))
    if validate_templates(doc):
        return None
    return {item['id']: item for item in doc['templates']}


def render(template):
    """固定渲染：统一「诊断结果 + 诊断报告 + 下一步 + 可选追问」格式；非法 -> None。"""
    if not isinstance(template, dict):
        return None
    keys = set(template)
    if keys != TEMPLATE_KEYS and keys != TEMPLATE_KEYS | TEMPLATE_OPTIONAL_KEYS:
        return None
    if template['id'] not in TEMPLATE_IDS:
        return None
    if not _nonempty_str(template['title']) or not _nonempty_str(template['answer']):
        return None
    if not _nonempty_str(template['result']):
        return None
    if 'followup' in template and not _nonempty_str(template['followup']):
        return None
    if not _valid_steps(template['next_steps']) or not _valid_limits(template['limits']):
        return None
    return customer_report.build(
        result=template['result'],
        reason=template['answer'],
        limits=template['limits'],
        next_step=customer_report.join_steps(template['next_steps']),
        followup=template.get('followup'))


def guide(template_id, root=None):
    """单条固定模板 -> 输出 dict；未知 id / 数据非法 -> None（不输出半份模板）。"""
    templates = load_templates(root)
    if templates is None or template_id not in templates:
        return None
    template = templates[template_id]
    answer = render(template)
    if not answer:
        return None
    return {'schema': SCHEMA, 'id': template_id, 'action_class': ACTION_CLASS,
            'answer': answer, 'next_steps': list(template['next_steps']),
            'limits': list(template['limits'])}


def list_ids(root=None):
    """可用 id（固定顺序）；数据非法 -> None。"""
    templates = load_templates(root)
    if templates is None:
        return None
    return [tid for tid in TEMPLATE_IDS if tid in templates]


def _out(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                indent=2) + '\n')


def _fail(code):
    # 固定安全错误：fail-closed JSON，只给类别码，不抛栈、不输出半份模板。
    _out({'schema': SCHEMA, 'ok': False, 'action_class': ACTION_CLASS, 'error': code})


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='固定追问与操作路径模板（guide-only，不查询后台、不声称执行）')
    parser.add_argument('--id', dest='template_id', default=None,
                        help='模板 id：request_id_guide / attachment_followup / engineer_reminder')
    parser.add_argument('--list', dest='list_ids', action='store_true',
                        help='列出可用模板 id')
    parser.add_argument('--json', dest='as_json', action='store_true',
                        help='输出 JSON（默认即 JSON，此开关为显式声明）')
    parser.add_argument('--root', dest='root', default=None,
                        help='数据目录（测试用），默认脚本所在仓库根')
    args = parser.parse_args(argv)

    if args.list_ids == (args.template_id is not None):
        _fail('usage')
        return 2

    if load_templates(args.root) is None:
        _fail('followup-templates-invalid')
        return 2

    if args.list_ids:
        ids = list_ids(args.root)
        _out({'schema': SCHEMA, 'action_class': ACTION_CLASS,
              'ids': ids, 'count': len(ids)})
        return 0

    if args.template_id not in TEMPLATE_IDS:
        _fail('unknown-template-id')
        return 2
    out = guide(args.template_id, args.root)
    if out is None:
        _fail('followup-templates-invalid')
        return 2
    _out(out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
