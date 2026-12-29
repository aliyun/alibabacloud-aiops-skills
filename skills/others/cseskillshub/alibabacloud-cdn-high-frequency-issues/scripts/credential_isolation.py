#!/usr/bin/env python3
"""凭证隔离模式最小 helper（离线 / Python 3.9 标准库 / 不打印、不落盘密钥）。

目标：测试/只读复现时让 CDN 技能只使用技能专用凭证（本机终端录入的代理租约），
绝不回退用户本机默认 aliyun profile / ambient 默认凭证链；不动用户其他云 CLI
配置。方案为「broker 租约 + ALIBABA_CLOUD_IGNORE_PROFILE=TRUE 环境注入」：

- 凭证来源：credential_broker.py 内存租约（credential_setup.py 本机 TTY 录入）。
  隔离模式下 areas._base.cli() 经本模块取租约 env；缺失/过期/撤销/代理不可达
  一律 fail-closed（不调用 aliyun、不回退默认链），返回专用错误码与固定指引。
- 跨进程发现：代理新增 discover 操作只返回活跃租约句柄（lease_id/expires_at，
  不含凭证）；独立的 diagnose.py 进程无需预先 configure_broker 即可发现租约。
  发现目录有两个（均为技能专用）：主目录 <state>/alibabacloud-cdn-high-frequency-issues/cdn-cred
  （与 credential_guidance.default_socket_dir 同根），以及既有固定指引命令使用的
  ~/.cdn-cred（references/credential-guidance.json 的终端 A/B 命令逐字使用该目录；
  不改冻结指引数据，发现侧兼容两目录，保证“按指引录入即可被读取”）。
  主目录优先：主目录有活跃租约即用主目录；主目录缺席/无租约才查 ~/.cdn-cred；
  主目录代理状态 unsupported（令牌不安全等）时 fail-closed，不静默改查副目录。
  显式传入 socket_dir 时只查该目录（确定性单目录口径）。
- CLI 隔离：已在本机 aliyun CLI 3.5.0 用 --dryrun 离线核验（合成凭证/临时 HOME）：
  默认凭证链为「命令行 --profile > 用户默认 CLI 配置文件 > 环境变量」，仅注入
  租约 env 不足以隔离默认 profile；ALIBABA_CLOUD_IGNORE_PROFILE=TRUE（必须全
  大写）使 CLI 忽略配置文件 Profile、仅用环境变量凭证，且无 env AK 时直接报错
  不回退配置文件。因此隔离模式合并 env 时：只使用最小环境 allowlist、
  注入租约 env、置 ALIBABA_CLOUD_IGNORE_PROFILE=TRUE，并且不传 --profile。
- 清理：clear_skill_credentials 只撤销技能专用租约（代理内存即时失效）；
  本方案不创建专用 profile、不写任何磁盘凭证，绝不读取/修改/删除
  用户默认 CLI 配置或其中任何 profile。清理后再读取即进入缺凭证指引。

边界：
- 不 import 运行时入口（diagnose/pipeline/evidence 等）；不 import
  subprocess/urllib/http 等网络或进程模块；唯一外部依赖是 _cred_client 的
  AF_UNIX 本地 IPC（本地 IPC，不是联网）与惰性 credential_guidance
  渲染（离线读 JSON）。
- 全部公开函数失败返回固定原因码；返回值/异常不含凭证内容。租约 env 只在
  内存中合并进子进程环境，不打印、不落盘、不进 argv。
- default_socket_dir() 只计算路径（与 credential_guidance.default_socket_dir
  同根同目录），不创建目录、不写文件；目录由代理启动时创建。

用法（模块）：
    import credential_isolation as ISO
    ISO.isolation_enabled()                 # CDN_SKILL_ISOLATED_CREDENTIALS=1
    ISO.isolated_env(configured=None)       # (env|None, reason|None)
    ISO.clear_skill_credentials()           # 只撤销技能专用租约
用法（CLI，本机终端）：
    python3 -B scripts/credential_isolation.py --status [--json]
    python3 -B scripts/credential_isolation.py --clear [--json]
    python3 -B scripts/credential_isolation.py --guidance [--state missing] [--json]
退出码：0 正常；1 操作被拒/失败（固定原因码）；2 用法错误。
"""
import argparse
import json
import os
import sys
import time

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import _cred_client
import _child_env

# 确定性隔离开关：仅环境变量，值为字面 '1' 才启用；关闭时既有默认链逐字不变。
ENV_SWITCH = 'CDN_SKILL_ISOLATED_CREDENTIALS'
# CLI 忽略配置文件 Profile 的开关（官方文档要求全大写 TRUE；小写无效，已核验）。
IGNORE_PROFILE_ENV = 'ALIBABA_CLOUD_IGNORE_PROFILE'
IGNORE_PROFILE_VALUE = 'TRUE'
# 专用错误码：隔离模式专用凭证缺失/过期/失效（credential_state 映射为 missing）。
ISOLATED_MISSING_CODE = 'IsolatedCredentialMissing'

STATE_APP_DIRNAME = 'alibabacloud-cdn-high-frequency-issues'
SOCKET_DIRNAME = 'cdn-cred'
# 既有固定指引（credential-guidance.json 终端 A/B 命令）使用的技能专用目录。
GUIDANCE_SOCKET_DIRNAME = '.cdn-cred'

# 隔离模式合并 env 时必须剔除的 ambient 凭证 / profile 选择变量（官方环境变量
# 表口径）。ALIBABA_CLOUD_REGION_ID 等非凭证变量保留（CLI 缺省 region 已核验）。
AMBIENT_CREDENTIAL_ENV = frozenset({
    'ALIBABA_CLOUD_ACCESS_KEY_ID', 'ALIBABA_CLOUD_ACCESS_KEY_SECRET',
    'ALIBABA_CLOUD_SECURITY_TOKEN', 'ALIBABA_CLOUD_PROFILE',
    'ALIBABA_CLOUD_IGNORE_PROFILE', 'ALIBABA_CLOUD_CREDENTIALS_URI',
    'ALIBABA_CLOUD_ROLE_ARN', 'ALIBABA_CLOUD_OIDC_PROVIDER_ARN',
    'ALIBABA_CLOUD_OIDC_TOKEN_FILE', 'ALIBABA_CLOUD_EXTERNAL_ID',
    'ALIBABA_CLOUD_STS_ENDPOINT',
    'ALICLOUD_ACCESS_KEY', 'ALICLOUD_SECRET_KEY', 'ALICLOUD_SECURITY_TOKEN',
    'ALICLOUD_PROFILE',
})

_ABSENT_REASONS = frozenset({'broker_unreachable', 'token_missing'})
# 撤销时这些原因表示租约已失效（过期/已撤销/未知），等同清理完成，不算失败。
_ALREADY_GONE = frozenset({'lease_expired', 'lease_revoked', 'lease_unknown'})


def isolation_enabled():
    """隔离开关是否启用（确定性：仅 env == '1'）。"""
    return os.environ.get(ENV_SWITCH) == '1'


def default_socket_dir():
    """技能专用代理目录（只计算，不创建、不写盘；与 guidance 同根同目录）。"""
    base = os.environ.get('XDG_STATE_HOME') \
        or os.path.join(os.path.expanduser('~'), '.local', 'state')
    return os.path.join(base, STATE_APP_DIRNAME, SOCKET_DIRNAME)


def guidance_socket_dir():
    """既有固定指引命令使用的技能专用目录 ~/.cdn-cred（只计算，不创建）。"""
    return os.path.join(os.path.expanduser('~'), GUIDANCE_SOCKET_DIRNAME)


def _resolve_socket_dir(socket_dir):
    if socket_dir is None or socket_dir == '':
        return default_socket_dir()
    return socket_dir


def _discovery_dirs(socket_dir):
    """发现目录列表：显式目录 -> 单目录；缺省 -> 主目录 + 指引目录（去重）。"""
    if socket_dir is not None and socket_dir != '':
        return [socket_dir]
    return list(dict.fromkeys([default_socket_dir(), guidance_socket_dir()]))


def discover_handles(socket_dir=None):
    """只读发现活跃租约句柄 -> (handles|None, reason|None)；不含凭证。"""
    return _cred_client.discover(_resolve_socket_dir(socket_dir))


def active_lease(configured=None, socket_dir=None):
    """解析隔离模式应使用的租约句柄 -> (handle|None, reason|None)。

    显式配置的句柄（_base.configure_broker，如对话 handoff 租约）优先且独占：
    失效时直接返回原因，绝不静默切换到发现的其他租约（避免换账号）。
    未配置时按 _discovery_dirs 顺序发现：主目录优先，有活跃租约即取该目录
    到期时间最晚者（并列按 lease_id 字典序，确定性）；主目录缺席/无租约才查
    指引目录；主目录 unsupported 直接 fail-closed 返回原因，不改查副目录。
    全部缺席/无租约 -> 'isolated_no_lease'。
    """
    if isinstance(configured, dict) \
            and isinstance(configured.get('socket_dir'), str) and configured['socket_dir'] \
            and isinstance(configured.get('lease_id'), str) and configured['lease_id']:
        return {'socket_dir': configured['socket_dir'],
                'lease_id': configured['lease_id']}, None
    for directory in _discovery_dirs(socket_dir):
        handles, reason = _cred_client.discover(directory)
        if reason:
            if reason in _ABSENT_REASONS:
                continue  # 该目录代理缺席：查下一个技能专用目录
            return None, reason  # unsupported：fail-closed，不静默换目录
        if handles:
            best = max(handles, key=lambda item: (item['expires_at'], item['lease_id']))
            return {'socket_dir': directory, 'lease_id': best['lease_id']}, None
    return None, 'isolated_no_lease'


def isolated_env(configured=None, socket_dir=None):
    """隔离模式子进程环境 -> (env|None, reason|None)。

    成功：ambient 剔除凭证/profile 变量 + 租约 env + IGNORE_PROFILE=TRUE。
    失败：固定原因码（isolated_no_lease / lease_expired / lease_revoked /
    lease_unknown / broker_unreachable / token_missing / ...），调用方必须
    fail-closed，不得回退默认凭证链。env 只在内存中传递，不打印、不落盘。
    """
    handle, reason = active_lease(configured=configured, socket_dir=socket_dir)
    if handle is None:
        return None, reason or 'isolated_no_lease'
    env, reason = _cred_client.lease_env(handle['socket_dir'], handle['lease_id'])
    if reason:
        return None, reason
    if not isinstance(env, dict) or not env:
        return None, 'bad_response'
    merged = _child_env.minimal_env(extra=env)
    merged[IGNORE_PROFILE_ENV] = IGNORE_PROFILE_VALUE
    return merged, None


def lease_state(socket_dir=None):
    """技能专用租约状态 -> 'ready'|'absent'|'expired'|'unsupported'（只读）。

    对 _discovery_dirs 逐目录判定后聚合：任一 ready -> ready；否则任一
    expired -> expired；否则任一 unsupported -> unsupported；否则 absent。
    单目录口径：代理未运行/令牌缺失 -> absent；令牌不安全/超时/坏响应 ->
    unsupported；无活跃租约 -> absent；有租约且全部已到期 -> expired（代理
    即时清理过期租约，expired 仅在时钟边界可观测，通常表现为 absent）。
    """
    states = []
    for directory in _discovery_dirs(socket_dir):
        handles, reason = _cred_client.discover(directory)
        if reason:
            states.append('absent' if reason in _ABSENT_REASONS else 'unsupported')
            continue
        if not handles:
            states.append('absent')
            continue
        now = time.time()
        states.append('ready' if any(item['expires_at'] > now for item in handles) else 'expired')
    for state in ('ready', 'expired', 'unsupported'):
        if state in states:
            return state
    return 'absent'


def status(socket_dir=None):
    """隔离模式状态（不含凭证、不含 lease_id）：开关/目录/租约状态/数量。"""
    directories = _discovery_dirs(socket_dir)
    count = 0
    reason = None
    for directory in directories:
        handles, why = _cred_client.discover(directory)
        if isinstance(handles, list):
            count += len(handles)
        elif why and why not in _ABSENT_REASONS:
            reason = why
    return {'isolation': isolation_enabled(), 'socket_dir': directories[0],
            'lease_state': lease_state(socket_dir), 'lease_count': count,
            'reason': reason}


def clear_skill_credentials(socket_dir=None):
    """清除技能专用凭证：只撤销技能专用目录内的租约（代理内存即时失效）。

    缺省覆盖全部发现目录（主目录 + 指引目录 ~/.cdn-cred）；显式 socket_dir
    只清该目录。任一目录 unsupported -> fail-closed 报告原因，不声称清理完成。
    绝不读取/修改/删除用户默认 CLI 配置或任何用户 profile；本方案不创建
    专用 profile、不写磁盘凭证，因此无磁盘凭证可删。代理未运行 -> 租约已随
    进程内存消失，报告 absent。返回 {'ok','revoked','lease_state','reason'}；
    清理后再次读取应进入缺凭证指引（missing）。
    """
    revoked = 0
    for directory in _discovery_dirs(socket_dir):
        handles, reason = _cred_client.discover(directory)
        if reason:
            if reason in _ABSENT_REASONS:
                continue
            return {'ok': False, 'revoked': revoked,
                    'lease_state': lease_state(socket_dir), 'reason': reason}
        for item in handles:
            ok, why = _cred_client.revoke(directory, item['lease_id'])
            if ok or why in _ALREADY_GONE:
                revoked += 1
            else:
                return {'ok': False, 'revoked': revoked,
                        'lease_state': lease_state(socket_dir), 'reason': why or 'broker_error'}
    return {'ok': True, 'revoked': revoked,
            'lease_state': lease_state(socket_dir), 'reason': None}


def guidance_text(state='missing', operation='account_read', socket_dir=None):
    """固定指引（惰性复用 credential_guidance 渲染；隔离启用时自动附隔离说明）。

    返回 assess 同形 dict（state ready/guidance/rejected + 渲染字段）；
    渲染失败抛 GuidanceError（reason 为固定码），调用方 fail-closed。
    """
    import credential_guidance as guidance
    return guidance.assess(state, operation,
                           socket_dir=socket_dir or guidance.DEFAULT_SOCKET_DIR)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='凭证隔离 helper（离线 / 只撤销技能专用租约 / 不打印密钥）')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--status', action='store_true', help='查看隔离开关与专用租约状态')
    mode.add_argument('--clear', action='store_true', help='清除技能专用凭证（只撤销专用租约）')
    mode.add_argument('--guidance', action='store_true', help='输出固定缺凭证指引')
    parser.add_argument('--socket-dir', default=None, help='技能专用代理目录（默认 <state>/cdn-cred）')
    parser.add_argument('--state', default='missing',
                        help='guidance 凭证状态：missing/expired/denied/cli_missing')
    parser.add_argument('--operation', default='account_read', help='只读操作标签')
    parser.add_argument('--json', action='store_true', help='输出结构化 JSON')
    args = parser.parse_args(argv)
    if args.status:
        result = status(args.socket_dir)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print('隔离模式: %s' % ('启用' if result['isolation'] else '关闭'))
            print('专用租约状态: %s（数量 %s）' % (result['lease_state'], result['lease_count']))
        return 0
    if args.clear:
        result = clear_skill_credentials(args.socket_dir)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        elif result['ok']:
            print('已清除技能专用凭证：撤销租约 %s 个；当前状态 %s。'
                  % (result['revoked'], result['lease_state']))
            print('未触碰本机默认 CLI 配置与其他 profile；重新录入请按缺凭证指引在本机终端操作。')
        else:
            print('清除被拒（%s）：未确认清理完成，请重试或检查本机代理。' % result['reason'],
                  file=sys.stderr)
        return 0 if result['ok'] else 1
    try:
        result = guidance_text(args.state, args.operation, socket_dir=args.socket_dir)
    except Exception as exc:
        reason = getattr(exc, 'reason', None) or 'guidance_unavailable'
        print('credential isolation guidance: FAIL (%s)' % reason, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif result.get('state') == 'ready':
        print('ready')
    else:
        print(result.get('text', ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
