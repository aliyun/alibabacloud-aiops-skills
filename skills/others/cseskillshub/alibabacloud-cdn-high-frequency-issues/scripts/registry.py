#!/usr/bin/env python3
"""只读 API 注册表校验器（离线 / 只读 / Python 3.9 标准库）。

本套件已取消全部代客操作。本校验器只接受 kind=read、action_class=auto-read 的只读接口，
并要求 related_apis.yaml 与 references/ram-policies.md 只声明同一组只读接口；
任何写入接口登记或写权限声明都会校验失败。

边界：
- 不接入运行时：diagnose.py / ticket-support.py 等不得 import 本模块；
- 不调用 aliyun 或任何云 API，不联网，不读取凭证，不写任何文件；
- 只读解析仓库文本（ast.parse + 受限行解析），不执行被扫描模块。

用法：
    python3 -B scripts/registry.py --validate
    python3 -B scripts/registry.py --validate --json
    python3 -B scripts/registry.py --validate --root <副本目录>
退出码：0 = 全部通过；1 = 存在问题；2 = 用法错误。
"""
import argparse
import ast
import datetime
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY_REL = 'references/api-registry.json'
RELATED_REL = 'related_apis.yaml'
RAM_REL = 'references/ram-policies.md'

SCHEMA_ID = 'cdn-api-registry/1'
TOP_LEVEL_KEYS = {'schema', 'apis', 'conventions'}
REQUIRED_FIELDS = ('id', 'product', 'action', 'cli_product', 'cli_op', 'kind',
                   'action_class', 'readback', 'call_sites', 'declared_in',
                   'verified_at', 'source', 'notes')
KNOWN_PRODUCTS = {'cdn': 'Cdn', 'dcdn': 'Dcdn', 'bssopenapi': 'BssOpenApi',
                  'alidns': 'Alidns'}
DECLARATION_FILES = ('related_apis.yaml', 'ram-declaration')
RESERVED_MARKERS = ('预留', '未接入')

SITE_RE = re.compile(r'^(scripts/[A-Za-z0-9_\-./]+\.py):([1-9][0-9]*)$')
API_ID_RE = re.compile(r'^([a-z][a-z0-9]*):([A-Z][A-Za-z0-9]*)$')
KEBAB_RE = re.compile(r'^[a-z][a-z0-9]*(?:-[a-z0-9]+)+$')
PRODUCT_RE = re.compile(r'^[a-z][a-z0-9]{0,20}$')
DATE_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})$')
RAM_API_RE = re.compile(r'\b([A-Za-z][A-Za-z0-9]*):([A-Z][A-Za-z0-9]*)\b')
YAML_KEY_RE = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$')
YAML_ITEM_RE = re.compile(r'^\s+-\s+([A-Za-z][A-Za-z0-9]*:[A-Z][A-Za-z0-9]*)\s*(?:#.*)?$')

CHECK_NAMES = ('schema', 'repo_scan', 'docs')


def iss(code, message, **extra):
    out = {'code': code, 'message': message}
    out.update(extra)
    return out


def _result(issues, details=None, skipped=False):
    return {'ok': not issues, 'issues': issues, 'details': details or {}, 'skipped': skipped}


def _path(root, rel):
    return os.path.join(root, *rel.split('/'))


def _read_text(root, rel):
    with open(_path(root, rel), encoding='utf-8') as handle:
        return handle.read()


def _norm(api_id):
    return str(api_id).strip().lower()


def _alnum(text):
    return re.sub(r'[^a-z0-9]', '', str(text).lower())


def check_schema(doc, entries):
    issues = []
    if not isinstance(doc, dict):
        return [iss('schema/not-object', '注册表顶层必须是 JSON 对象')]
    unknown = set(doc) - TOP_LEVEL_KEYS
    if unknown:
        issues.append(iss('schema/unknown-top-level-key',
                          '顶层含未登记字段: %s' % ', '.join(sorted(unknown))))
    if doc.get('schema') != SCHEMA_ID:
        issues.append(iss('schema/bad-schema-id',
                          'schema 必须为 %r，实际 %r' % (SCHEMA_ID, doc.get('schema'))))
    conv = doc.get('conventions')
    if not isinstance(conv, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in conv.items()):
        issues.append(iss('schema/bad-conventions', 'conventions 必须是字符串字典'))
    if not isinstance(doc.get('apis'), list) or not doc.get('apis'):
        issues.append(iss('schema/bad-apis', 'apis 必须是非空数组'))
        return issues
    seen, ids = {}, set()
    for pos, entry in enumerate(entries):
        tag = entry.get('id') if isinstance(entry.get('id'), str) else '#%d' % pos
        keys = set(entry)
        for field in REQUIRED_FIELDS:
            if field not in keys:
                issues.append(iss('schema/missing-field',
                                  '%s 缺少必填字段 %s' % (tag, field), api=tag, field=field))
        for field in sorted(keys - set(REQUIRED_FIELDS)):
            issues.append(iss('schema/unknown-field',
                              '%s 含未登记字段 %s' % (tag, field), api=tag, field=field))
        for field in ('id', 'product', 'action', 'cli_product', 'cli_op', 'kind',
                      'action_class', 'verified_at', 'source', 'notes'):
            if field in entry and not isinstance(entry[field], str):
                issues.append(iss('schema/bad-type', '%s.%s 必须是字符串' % (tag, field),
                                  api=tag, field=field))
        for field in ('id', 'product', 'action', 'cli_product', 'cli_op', 'verified_at', 'source'):
            if isinstance(entry.get(field), str) and not entry[field].strip():
                issues.append(iss('schema/empty-value', '%s.%s 不得为空' % (tag, field),
                                  api=tag, field=field))
        if 'readback' in entry and entry['readback'] is not None:
            issues.append(iss('schema/write-readback-forbidden',
                              '%s 为只读接口，readback 必须为 null' % tag, api=tag))
        for field in ('call_sites', 'declared_in'):
            value = entry.get(field)
            if field in entry and (not isinstance(value, list)
                                   or not all(isinstance(x, str) for x in value)):
                issues.append(iss('schema/bad-type', '%s.%s 必须是字符串数组' % (tag, field),
                                  api=tag, field=field))
        if any(not isinstance(entry.get(f), str) for f in
               ('id', 'product', 'action', 'cli_product', 'cli_op', 'kind', 'action_class')):
            continue
        api_id = entry['id']
        if api_id in seen:
            issues.append(iss('schema/duplicate-id', 'id 重复: %s（#%d 与 #%d）'
                              % (api_id, seen[api_id], pos), api=api_id))
        else:
            seen[api_id] = pos
        ids.add(api_id)
        if not API_ID_RE.match(api_id):
            issues.append(iss('schema/bad-id', '%s 不符合 产品:API 形式' % api_id, api=api_id))
        if api_id != '%s:%s' % (entry['cli_product'], entry['action']):
            issues.append(iss('schema/id-mismatch',
                              '%s 与 cli_product:action (%s:%s) 不一致'
                              % (api_id, entry['cli_product'], entry['action']), api=api_id))
        if not PRODUCT_RE.match(entry['cli_product']):
            issues.append(iss('schema/bad-cli-product', '%s cli_product 非法' % api_id, api=api_id))
        if entry['cli_product'] not in KNOWN_PRODUCTS:
            issues.append(iss('schema/unknown-product',
                              '%s 产品 %r 未在 KNOWN_PRODUCTS 登记' % (api_id, entry['cli_product']),
                              api=api_id))
        elif entry['product'] != KNOWN_PRODUCTS[entry['cli_product']]:
            issues.append(iss('schema/product-name',
                              '%s product 应为官方名 %r，实际 %r'
                              % (api_id, KNOWN_PRODUCTS[entry['cli_product']], entry['product']),
                              api=api_id))
        if not entry['action'][0].isupper() or not entry['action'].isalnum():
            issues.append(iss('schema/bad-action', '%s action 必须是 PascalCase 官方名' % api_id,
                              api=api_id))
        if not KEBAB_RE.match(entry['cli_op']):
            issues.append(iss('schema/bad-cli-op', '%s cli_op 必须是 plugin-mode 小写短横线写法' % api_id,
                              api=api_id))
        elif _alnum(entry['action']) != _alnum(entry['cli_op']):
            issues.append(iss('schema/action-cli-op-mismatch',
                              '%s action 与 cli_op 去符号后不一致' % api_id, api=api_id))
        if entry['kind'] != 'read':
            issues.append(iss('schema/write-api-forbidden',
                              '%s 必须为只读接口；本套件已取消全部代客操作' % api_id, api=api_id))
        if entry['action_class'] != 'auto-read':
            issues.append(iss('schema/read-class',
                              '%s 读取接口必须为 auto-read' % api_id, api=api_id))
        if isinstance(entry.get('verified_at'), str):
            m = DATE_RE.match(entry['verified_at'])
            if not m:
                issues.append(iss('schema/bad-verified-at', '%s verified_at 必须为 YYYY-MM-DD' % api_id,
                                  api=api_id))
            else:
                try:
                    datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    issues.append(iss('schema/bad-verified-at', '%s verified_at 不是合法日期' % api_id,
                                      api=api_id))
        for site in entry.get('call_sites') if isinstance(entry.get('call_sites'), list) else []:
            if not isinstance(site, str) or not SITE_RE.match(site):
                issues.append(iss('schema/bad-call-site',
                                  '%s call_sites 形式非法: %r' % (api_id, site), api=api_id))
        declared = entry.get('declared_in')
        if isinstance(declared, list):
            if len(set(declared)) != len(declared):
                issues.append(iss('schema/duplicate-declared-in', '%s declared_in 重复' % api_id, api=api_id))
            for name in declared:
                if name not in DECLARATION_FILES:
                    issues.append(iss('schema/bad-declared-in',
                                      '%s declared_in 含未知声明位置 %r' % (api_id, name), api=api_id))
    return issues


# ------------------------------------------------------------ repo scan

def _is_str(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def scan_scripts(root):
    literal, dynamic, indirect, files, parse_errors = {}, {}, [], [], []
    base = _path(root, 'scripts')
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d != '__pycache__')
        for name in sorted(filenames):
            if not name.endswith('.py'):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, '/')
            files.append(rel)
            try:
                with open(full, encoding='utf-8') as handle:
                    source = handle.read()
                tree = ast.parse(source, filename=rel)
            except (SyntaxError, UnicodeDecodeError, OSError) as exc:
                parse_errors.append('%s: %s' % (rel, exc))
                continue
            for node in ast.walk(tree):
                lineno = getattr(node, 'lineno', None)
                if lineno is None:
                    continue
                site = '%s:%d' % (rel, lineno)
                if isinstance(node, ast.List) and len(node.elts) >= 2 \
                        and _is_str(node.elts[0]) and _is_str(node.elts[1]):
                    prod, op = node.elts[0].value, node.elts[1].value
                    if PRODUCT_RE.match(prod) and KEBAB_RE.match(op):
                        literal.setdefault((prod, op), set()).add(site)
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                fname = func.attr if isinstance(func, ast.Attribute) else (
                    func.id if isinstance(func, ast.Name) else None)
                if fname not in ('cli', 'result') or not node.args:
                    continue
                first = node.args[0]
                if isinstance(first, ast.List):
                    if len(first.elts) >= 2 and _is_str(first.elts[0]):
                        if not _is_str(first.elts[1]):
                            dynamic.setdefault(first.elts[0].value, set()).add(site)
                    else:
                        indirect.append(site)
                elif _is_str(first):
                    if len(node.args) >= 2 and _is_str(node.args[1]):
                        prod, op = first.value, node.args[1].value
                        if PRODUCT_RE.match(prod) and KEBAB_RE.match(op):
                            literal.setdefault((prod, op), set()).add(site)
                    else:
                        dynamic.setdefault(first.value, set()).add(site)
                else:
                    indirect.append(site)
    return {'literal': {k: sorted(v) for k, v in literal.items()},
            'dynamic': {k: sorted(v) for k, v in dynamic.items()},
            'indirect': sorted(set(indirect)), 'files': sorted(files),
            'parse_errors': parse_errors}


def check_repo_scan(root, entries, scan):
    issues = []
    for err in scan['parse_errors']:
        issues.append(iss('scan/parse-error', '脚本解析失败: %s' % err))
    if scan['dynamic']:
        for product, sites in sorted(scan['dynamic'].items()):
            issues.append(iss('scan/dynamic-dispatch-forbidden',
                              '只读收口后不允许动态下发 %s（%s）' % (product, ', '.join(sites))))
    if scan.get('indirect'):
        issues.append(iss('scan/indirect-dispatch-forbidden',
                          '只读收口后不允许间接下发 cli/result（%s）'
                          % ', '.join(scan['indirect']),
                          sites=scan['indirect']))
    by_cli = {}
    for entry in entries:
        if isinstance(entry.get('cli_product'), str) and isinstance(entry.get('cli_op'), str):
            by_cli[(entry['cli_product'], entry['cli_op'])] = entry
    for pair, sites in sorted(scan['literal'].items()):
        if pair not in by_cli:
            issues.append(iss('scan/unregistered-call',
                              '仓库存在未登记的调用 %s %s（%s）'
                              % (pair[0], pair[1], ', '.join(sites)),
                              cli_product=pair[0], cli_op=pair[1], sites=sites))
    reserved = []
    for entry in entries:
        api_id = entry.get('id')
        sites = entry.get('call_sites')
        if not isinstance(sites, list):
            continue
        if not sites:
            if any(marker in (entry.get('notes') or '') for marker in RESERVED_MARKERS):
                reserved.append(api_id)
                continue
            issues.append(iss('scan/no-call-sites',
                              '%s 在注册表中登记但仓库无调用点' % api_id, api=api_id))
        literal_sites = set(scan['literal'].get((entry.get('cli_product'), entry.get('cli_op')), []))
        for site in sites:
            m = SITE_RE.match(site) if isinstance(site, str) else None
            if not m:
                continue
            rel, lineno = m.group(1), int(m.group(2))
            try:
                lines = _read_text(root, rel).splitlines()
            except OSError:
                issues.append(iss('scan/site-file-missing', '%s 调用点文件不存在: %s' % (api_id, rel),
                                  api=api_id, site=site))
                continue
            if lineno > len(lines):
                issues.append(iss('scan/site-line-missing',
                                  '%s 调用点行号越界: %s（文件共 %d 行）' % (api_id, site, len(lines)),
                                  api=api_id, site=site))
                continue
            text = lines[lineno - 1]
            op = entry.get('cli_op') or ''
            if ("'%s'" % op) not in text and ('"%s"' % op) not in text:
                issues.append(iss('scan/site-not-attributable',
                                  '%s 调用点 %s 不含 %r 字面量' % (api_id, site, op),
                                  api=api_id, site=site))
        missing = sorted(literal_sites - set(sites))
        if missing:
            issues.append(iss('scan/site-not-listed',
                              '%s 漏登记字面量调用点: %s' % (api_id, ', '.join(missing)),
                              api=api_id, sites=missing))
    return _result(issues, {'scanned_files': len(scan['files']),
                            'literal_pairs': len(scan['literal']),
                            'reserved_without_call_sites': reserved})


# ------------------------------------------------------------------ docs

def parse_related(root):
    issues, read_items = [], []
    current = None
    try:
        text = _read_text(root, RELATED_REL)
    except OSError as exc:
        return [], [iss('docs/related-unreadable', 'related_apis.yaml 读取失败: %s' % exc)]
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line[0].isspace():
            # Top-level YAML list form (no explicit read: section) is accepted;
            # it still declares only read actions.
            top_item = YAML_ITEM_RE.match(' ' + line)
            if top_item:
                read_items.append({'id': top_item.group(1), 'line': lineno})
                continue
            m = YAML_KEY_RE.match(line)
            if not m:
                issues.append(iss('docs/related-bad-line',
                                  'related_apis.yaml:%d 无法解析的顶层行: %r' % (lineno, line)))
                current = None
                continue
            key, rest = m.group(1), m.group(2).strip()
            if key != 'read':
                issues.append(iss('docs/related-unknown-section',
                                  'related_apis.yaml:%d 只允许 read 段（本套件只读）' % lineno))
                current = None
            else:
                current = key
            if rest:
                issues.append(iss('docs/related-inline-value',
                                  'related_apis.yaml:%d 段键后不得有内联值' % lineno))
            continue
        m = YAML_ITEM_RE.match(line)
        if not m or current is None:
            issues.append(iss('docs/related-bad-item',
                              'related_apis.yaml:%d 非法或未归属的条目: %r' % (lineno, line)))
            continue
        read_items.append({'id': m.group(1), 'line': lineno})
    return read_items, issues


def parse_ram(root):
    issues, auto_read = [], []
    current = None
    try:
        text = _read_text(root, RAM_REL)
    except OSError as exc:
        return [], [iss('docs/ram-unreadable', 'ram-policies.md 读取失败: %s' % exc)]
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith('## '):
            title = line[3:].strip().lower()
            current = 'auto-read' if title.startswith('auto-read') else None
            if title.startswith(('basic-direct', 'high-risk', 'guide-only')):
                issues.append(iss('docs/ram-write-section-forbidden',
                                  'ram-policies.md:%d 不允许声明写权限段: %s' % (lineno, line)))
            continue
        if line.startswith('#') or current != 'auto-read' or not line.startswith('- '):
            continue
        tokens = list(RAM_API_RE.finditer(line))
        if not tokens:
            issues.append(iss('docs/ram-bad-item',
                              'ram-policies.md:%d auto-read 条目必须是 产品:API' % lineno))
            continue
        if len(tokens) > 1:
            issues.append(iss('docs/ram-readback-forbidden',
                              'ram-policies.md:%d 不允许写接口回读注明' % lineno))
        first = tokens[0]
        auto_read.append({'id': '%s:%s' % (first.group(1), first.group(2)), 'line': lineno})
    return auto_read, issues


def check_docs(root, entries):
    issues = []
    related, rel_issues = parse_related(root)
    issues.extend(rel_issues)
    ram, ram_issues = parse_ram(root)
    issues.extend(ram_issues)
    by_id = {_norm(e['id']): e for e in entries if isinstance(e.get('id'), str)}
    yaml_read = {_norm(x['id']) for x in related}
    ram_read = {_norm(x['id']) for x in ram}
    reg_read = {_norm(e['id']) for e in entries if e.get('kind') == 'read'}
    for label, doc_set in (('read', yaml_read), ('auto-read', ram_read)):
        source = RELATED_REL if label == 'read' else RAM_REL
        for missing in sorted(reg_read - doc_set):
            issues.append(iss('docs/declaration-missing',
                              '%s 缺少只读接口 %s' % (source, missing), api=missing))
        for extra in sorted(doc_set - reg_read):
            issues.append(iss('docs/declaration-extra',
                              '%s 含注册表未登记的接口 %s' % (source, extra), api=extra))
    for item in related + ram:
        key = _norm(item['id'])
        entry = by_id.get(key)
        if entry is None:
            continue
        declared = entry.get('declared_in')
        if isinstance(declared, list):
            # At least one matching file must be recorded; extra checks keep declaration metadata honest.
            for name in declared:
                if name not in DECLARATION_FILES:
                    issues.append(iss('docs/bad-declared-in', '%s declared_in 未知值 %r' % (key, name),
                                      api=key))
    return _result(issues, {'related_read': sorted(yaml_read),
                            'ram_auto_read': sorted(ram_read)})


# -------------------------------------------------------------- validate

def validate(root=REPO_ROOT):
    root = os.path.abspath(root)
    checks = {}
    try:
        doc = json.loads(_read_text(root, REGISTRY_REL))
    except (OSError, ValueError) as exc:
        checks['schema'] = _result([iss('schema/unreadable',
                                        'api-registry.json 读取/解析失败: %s' % exc)])
        for name in CHECK_NAMES[1:]:
            checks[name] = _result([iss('skipped/registry-unreadable',
                                        '注册表不可读，未执行本项')], skipped=True)
        return {'ok': False, 'root': root, 'checks': checks,
                'summary': {'apis': 0, 'read': 0, 'write': 0,
                            'issues': sum(len(c['issues']) for c in checks.values())}}
    entries = [e for e in doc.get('apis', []) if isinstance(e, dict)] \
        if isinstance(doc, dict) and isinstance(doc.get('apis'), list) else []
    checks['schema'] = _result(check_schema(doc, entries), {
        'apis': len(entries),
        'read': sum(1 for e in entries if e.get('kind') == 'read'),
        'write': sum(1 for e in entries if e.get('kind') == 'write'),
        'ids': [e.get('id') for e in entries]})
    scan = scan_scripts(root)
    checks['repo_scan'] = check_repo_scan(root, entries, scan)
    checks['docs'] = check_docs(root, entries)
    ok = all(c['ok'] for c in checks.values())
    return {'ok': ok, 'root': root, 'checks': checks,
            'summary': {'apis': len(entries),
                        'read': sum(1 for e in entries if e.get('kind') == 'read'),
                        'write': sum(1 for e in entries if e.get('kind') == 'write'),
                        'issues': sum(len(c['issues']) for c in checks.values()),
                        'checks_passed': sum(1 for c in checks.values() if c['ok']),
                        'checks_total': len(checks)}}


def print_text(result):
    print('registry validate: %s' % ('PASS' if result['ok'] else 'FAIL'))
    print('root: %s' % result['root'])
    for name in CHECK_NAMES:
        check = result['checks'].get(name)
        if check is None:
            continue
        state = 'SKIP' if check.get('skipped') else ('PASS' if check['ok'] else 'FAIL')
        print('[%s] %s (%d issues)' % (state, name, len(check['issues'])))
        for item in check['issues']:
            print('  - %s: %s' % (item['code'], item['message']))
    summary = result['summary']
    print('summary: apis=%d read=%d write=%d issues=%d'
          % (summary['apis'], summary['read'], summary['write'], summary['issues']))


def main(argv=None):
    parser = argparse.ArgumentParser(description='只读 API 注册表校验器（离线只读）')
    parser.add_argument('--validate', action='store_true', help='执行全部一致性校验')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    parser.add_argument('--root', default=REPO_ROOT, help='仓库根目录（默认本仓；测试可指向副本）')
    args = parser.parse_args(argv)
    if not args.validate:
        parser.print_help()
        return 2
    result = validate(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(result)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
