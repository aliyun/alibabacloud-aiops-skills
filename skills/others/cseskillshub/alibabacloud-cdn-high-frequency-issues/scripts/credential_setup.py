#!/usr/bin/env python3
"""一次性凭证录入助手（仅真实 TTY；getpass 不回显）。

客户在本地终端运行本助手，把 AK/STS 直接提交给本地凭证代理换取短期租约；
Agent 对话侧不接触明文。本文件是本地凭证录入骨架：不被既有运行代码导入，不调用
aliyun 或任何云 API，不联网，不写任何文件。

硬性约束：
- sys.stdin.isatty() 与 sys.stdout.isatty() 必须均为真，否则拒绝运行；
- 密钥只经 getpass.getpass() 读取：不接受命令行参数、环境变量或 stdin 管道
  传入密钥；不回显、不进 shell history；
- 默认不负责启动代理；代理未运行时给出明确启动命令。加 --auto-broker 时
  代理缺席则自动后台启动技能专用代理（复用 credential_agent.ensure_broker），
  就绪后进入录入；已存在则直接复用、不重复启动。自启失败/就绪超时 fail-closed。

用法（在本地真实终端，一条命令完成录入，可从任意 cwd 运行）：
    python3 -B "<skill-root>/scripts/credential_setup.py" --socket-dir <dir> [--ttl 900]
        [--scopes cdn,dcdn,bssopenapi,quotas,sts] [--auto-broker]
退出码：0 租约建立；1 输入被拒/代理不可达/租约被拒；2 非 TTY 或用法错误。
"""
import argparse
import getpass
import os
import re
import sys
import time

import _cred_client
import credential_broker as broker

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROKER_SCRIPT = os.path.join(REPO_ROOT, 'scripts', 'credential_broker.py')
AK_ID_HINT_RE = re.compile(r'^LTAI[A-Za-z0-9]{12,24}$')
DEFAULT_TTL = 900


def _tty_ok():
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def validate_fields(ak_id, ak_secret, sts_token):
    """返回拒绝原因列表；原因文本不回显任何输入值。"""
    errors = []
    fields = [('ak_id', ak_id), ('ak_secret', ak_secret)]
    if sts_token:
        fields.append(('sts_token', sts_token))
    for name, value in fields:
        if not isinstance(value, str) or not value:
            errors.append('%s 为空' % name)
            continue
        if '-----BEGIN' in value or '-----END' in value or '\n' in value or '\r' in value:
            errors.append('%s 疑似 PEM/多行内容，已拒绝' % name)
        if any(ch.isspace() for ch in value):
            errors.append('%s 含空白字符，已拒绝' % name)
        if len(value) > broker.FIELD_LIMITS[name]:
            errors.append('%s 超长' % name)
    if ak_id and ak_secret and ak_id == ak_secret:
        errors.append('AK ID 与 Secret 相同，疑似粘贴错误')
    if isinstance(ak_secret, str) and ak_secret.startswith('LTAI'):
        errors.append('Secret 字段疑似填入了 AK ID（LTAI 前缀），已拒绝')
    return errors


def collect_credentials():
    print('凭证仅用于本次 CDN 只读诊断：仅在本机终端输入、仅存本机代理内存；'
          '不回显、不进 shell history、不写入文件、不发送到对话。')
    ak_id = getpass.getpass(
        '第 1/3 项 AccessKey ID（通常 LTAI 开头、16~28 位；建议使用只读权限的 AccessKey；'
        '如不想提供，按 Ctrl+C 取消）: ').strip()
    ak_secret = getpass.getpass(
        '第 2/3 项 AccessKey Secret（输入不回显；仅用于本次 CDN 只读诊断，'
        '凭证仅存本机代理内存；如不想提供，按 Ctrl+C 取消）: ').strip()
    sts_token = getpass.getpass(
        '第 3/3 项 STS SecurityToken（不需要必填；普通 AccessKey 不需要 STS，'
        '只有 STS 临时凭证才填写；没有 STS 或不想提供直接回车跳过；输入不回显）: ').strip()
    return ak_id, ak_secret, sts_token


def main(argv=None):
    parser = argparse.ArgumentParser(description='一次性凭证录入助手（仅真实 TTY）')
    parser.add_argument('--socket-dir', required=True, help='代理 socket 与令牌文件所在目录')
    parser.add_argument('--ttl', type=int, default=DEFAULT_TTL, help='租约 TTL（秒，默认 900）')
    parser.add_argument('--scopes', default=','.join(broker.PRODUCT_WHITELIST),
                        help='产品白名单子集，逗号分隔')
    parser.add_argument('--auto-broker', action='store_true',
                        help='代理缺席时自动后台启动技能专用代理并就绪后录入（已存在则复用）')
    args = parser.parse_args(argv)
    if not _tty_ok():
        print('拒绝运行：本助手必须在本地真实终端（TTY）中运行，'
              '不支持管道/重定向/非交互环境。请在本地终端重试。', file=sys.stderr)
        return 2
    if args.ttl <= 0:
        print('--ttl 必须为正整数', file=sys.stderr)
        return 2
    scopes = [item.strip() for item in args.scopes.split(',') if item.strip()]
    if not scopes or any(item not in broker.PRODUCT_WHITELIST for item in scopes):
        print('scopes 非法：仅支持 %s' % ','.join(broker.PRODUCT_WHITELIST), file=sys.stderr)
        return 2
    if args.auto_broker:
        # 懒导入：credential_agent 模块级 import credential_setup，函数内导入避免循环。
        import credential_agent as AGENT
        _info, reason = AGENT.ensure_broker(args.socket_dir)
        if reason is not None:
            print('无法连接本地凭证代理（%s）。' % reason, file=sys.stderr)
            print('请先在本地终端启动代理：\n  python3 -B %s --socket-dir %s'
                  % (BROKER_SCRIPT, args.socket_dir), file=sys.stderr)
            return 1
    ak_id, ak_secret, sts_token = collect_credentials()
    errors = validate_fields(ak_id, ak_secret, sts_token)
    if errors:
        for reason in errors:
            print('输入被拒绝：%s' % reason, file=sys.stderr)
        return 1
    if not AK_ID_HINT_RE.match(ak_id):
        print('提示：常见 AccessKey ID 以 LTAI 开头、长度 16~28；当前输入形态不符。'
              '这只是形态提示，不构成真实性校验。')
    binding = input('账号绑定标签（建议账号 UID/别名，仅本地标识；回车=default）: ').strip() or 'default'
    payload = {'op': 'lease', 'ak_id': ak_id, 'ak_secret': ak_secret,
               'sts_token': sts_token or None, 'account_binding': binding,
               'scopes': scopes, 'ttl': args.ttl}
    resp, reason = _cred_client._request(args.socket_dir, payload)
    # 尽快丢弃本地明文引用（Python 无法保证内存清零，见报告威胁模型）
    ak_secret = ''
    sts_token = ''
    payload['ak_secret'] = ''
    payload['sts_token'] = None
    if reason:
        print('无法连接本地凭证代理（%s）。' % reason, file=sys.stderr)
        print('请先在本地终端启动代理：\n  python3 -B %s --socket-dir %s'
              % (BROKER_SCRIPT, args.socket_dir), file=sys.stderr)
        return 1
    if not resp.get('ok'):
        print('租约建立被拒绝：%s' % (resp.get('error') or 'unknown'), file=sys.stderr)
        return 1
    masked = ak_id[:4] + '****' + ak_id[-4:] if len(ak_id) >= 8 else '****'
    expires = time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(resp['expires_at']))
    print('租约已建立（凭证仅存于代理进程内存，到期自动失效）：')
    print('  AccessKey ID : %s' % masked)
    print('  lease_id     : %s' % resp['lease_id'])
    print('  到期时间     : %s' % expires)
    print('  账号指纹     : %s' % resp['account_fingerprint'])
    print('安全提示：请勿把 AK/Secret/STS 发送到对话、人工支持或日志；使用完成后请撤销租约，'
          '并在控制台禁用/轮换该 AccessKey。')
    print('撤销租约：python3 -B %s --clear'
          % os.path.join(REPO_ROOT, 'scripts', 'credential_isolation.py'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
