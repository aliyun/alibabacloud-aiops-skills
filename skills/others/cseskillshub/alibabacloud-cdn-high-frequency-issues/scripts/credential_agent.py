#!/usr/bin/env python3
"""Agent 原生凭证获取（本机安全弹窗 + 自动 broker + 可选续跑诊断）。

客户无需手动用 CLI（弹窗为主；失败/取消附可选单命令终端兜底）。本模块是 Agent 可调用的确定性入口：缺少有效技能
专用凭证时（隔离与 ambient 双模式均可触发），Agent 调用本工具即可自动完成「启动技能专用 broker（如未
运行）→ 弹出本机安全输入框（不回显）→ 建立内存租约 → 可选续跑 diagnose」，
用户全程只与 Agent 对话。明文 AK 不进聊天/日志/argv/磁盘。

调用链（Agent 侧）：
    python3 -B scripts/credential_agent.py --acquire [--socket-dir DIR] [--ttl 900]
    python3 -B scripts/credential_agent.py --question "<客户原话>" \
        [--domain D | --auto-domain] [--pipeline auto] [--session ID]
    python3 -B scripts/credential_agent.py --stop-broker [--socket-dir DIR]
--question 即「acquire + 续跑诊断」：acquire 成功后在同一隔离环境
（CDN_SKILL_ISOLATED_CREDENTIALS=1）运行 diagnose.py 并逐字转发其 JSON 信封；
acquire 取消/失败则不调用 diagnose，返回固定原因码与安全指引。

安全边界与威胁模型（能防什么、不能防什么）：
- 输入弹窗：macOS 系统 osascript `display dialog`，三步清晰中文按钮。
  第 1/3 步 AccessKey ID：说明仅用于本次 CDN 只读诊断、形态提示（通常 LTAI
  开头 16~28 位）、建议只读权限、凭证仅存本机内存；按钮「取消/继续」。
  第 2/3 步 AccessKey Secret：hidden answer 不回显，说明只读用途与安全边界；
  按钮「取消/继续」。第 3/3 步 STS SecurityToken：明确不需要必填——普通
  AccessKey 不需要 STS，只有 STS 临时凭证才填写；hidden answer 不回显；
  按钮「取消/跳过/继续」，默认「跳过」：点「跳过」以空 STS 正常建立租约，
  不报错。任何一步点「取消」即退出录入（input_cancelled），不提供凭证则
  不会读取账号数据。弹窗脚本是固定常量，不含任何用户数据；取消/空输入/
  GUI 不可用一律 fail-closed 返回固定码，并附可选单命令终端兜底；绝不回退
  默认 profile/AK。弹窗每轮等待 600 秒；input_timeout/gui_unavailable 整体
  重试一次三步弹窗，取消/空/非法不重试；重试仍失败按原原因码 fail-closed。
- osascript 的返回值经 stdout 管道进入本进程内存：这是本机进程间传递，
  明文只在内存中短暂存在，绝不打印、不落盘、不进 argv/env、不进聊天；
  使用后尽力丢弃引用（Python 无法保证内存清零）。同 UID 进程仍可读取
  本进程内存/连接 broker socket（与本地凭证代理既有边界一致）；0600/0700 只防其他用户。
- 本模块不取租约 env、不接触租约明文凭证：lease 建立后由 diagnose.py 内部
  经 credential_isolation 发现租约并合并子进程 env。
- broker 自动启动只用技能专用目录（主目录 <state>/alibabacloud-cdn-high-frequency-issues/cdn-cred，
  发现兼容 ~/.cdn-cred）；已有可用 broker/有效租约直接复用，不重复启动/弹窗。
  本次调用自启的 broker 在录入取消/失败时回收；成功则保留（租约在其内存中）。
  自启时在技能目录写 agent-broker.pid（0600，仅 pid + 令牌单向哈希，非凭证），
  供跨调用停止时核验身份；停止/失败即清理。
  --stop-broker 只停止经令牌哈希/命令行与属主核验匹配的本技能 broker 进程，
  绝不动其他进程；无法核验身份时不 kill（fail-closed）。
- 不读取/修改用户默认 CLI 配置或任何用户 profile；隔离规则与上文一致。
- 全部失败返回固定原因码（不含凭证/栈）；输出 JSON 不含 AK/Secret/STS/lease_id。

退出码：0 成功；1 取消/失败（固定原因码）；2 用法错误。
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time

_SDIR = os.path.dirname(os.path.abspath(__file__))
if _SDIR not in sys.path:
    sys.path.insert(0, _SDIR)
import _cred_client
import _child_env
import credential_isolation as ISO
import credential_setup as SETUP          # 复用 validate_fields（仅提示文案清晰化，校验逻辑不变）
import credential_guidance as GUIDANCE    # 复用 READ_SCOPES / detect_chat_secret

REPO_ROOT = os.path.dirname(_SDIR)
BROKER_SCRIPT = os.path.join(_SDIR, 'credential_broker.py')
DIAGNOSE_SCRIPT = os.path.join(_SDIR, 'diagnose.py')
BROKER_SCRIPT_NAME = 'credential_broker.py'
PID_FILENAME = 'agent-broker.pid'

DEFAULT_TTL = 900
BROKER_READY_TIMEOUT = 10.0
BROKER_STOP_TIMEOUT = 5.0
INPUT_TIMEOUT = 600.0
DIAGNOSE_TIMEOUT = 300.0
AGENT_BINDING = 'agent-native'

# 固定安全指引（对客安全措辞：无内部词/路径/凭证形态/执行断言/索取措辞）。
GUIDANCE_RETRY = ('专用凭证未完成录入：如不想提供，可取消或不录入，我们不会读取您的账号数据；'
                  '如需继续，请重新发起本机安全输入。输入内容不会进入对话，'
                  '本技能不会改用本机默认凭证。')
GUIDANCE_UNAVAILABLE = ('本机安全输入当前不可用：未建立专用凭证，只读核查未运行；'
                        '本技能不会改用本机默认凭证，可稍后重试安全输入。')
GUIDANCE_DIAGNOSE_FAILED = ('专用凭证已就绪，但本轮只读核查未能完成：未获得可信结果，'
                            '请稍后重试；本技能不会改用本机默认凭证。')

_ABSENT_REASONS = frozenset({'broker_unreachable', 'token_missing'})

# 本进程自启的 broker（socket_dir -> Popen），仅用于停止时回收子进程。
_STARTED = {}


# --------------------------------------------------------------- 安全输入弹窗

DIALOG_TITLE = 'CDN 只读诊断 · 本机安全凭证录入'
PROMPT_AK_ID = ('第 1/3 步：请输入 AccessKey ID（通常 LTAI 开头、16~28 位）。'
                '用途：仅本次 CDN 只读诊断，建议使用只读权限的 AccessKey。'
                '凭证仅存本机内存，不写文件、日志或聊天。如不想提供，请点「取消」。')
PROMPT_AK_SECRET = ('第 2/3 步：请输入 AccessKey Secret（输入不显示）。'
                    '仅用于本次 CDN 只读诊断；凭证仅存本机内存，不写文件、日志或聊天。'
                    '如不想提供，请点「取消」。')
PROMPT_STS_TOKEN = ('第 3/3 步：STS SecurityToken（不需要必填；输入不显示）。'
                    '普通 AccessKey 不需要 STS；只有使用 STS 临时凭证才填写，'
                    '填写后请点「继续」。没有 STS 或不想提供，请直接点「跳过」；'
                    '如不想继续录入，请点「取消」。')

# AppleScript 固定模板：三步 display dialog，清晰中文按钮（第 1/2 步「取消/继续」，
# 默认继续；第 3 步「取消/跳过/继续」，默认跳过——不需要必填）。Secret/STS 两步
# hidden answer 不回显（计数恒为 2）。点「跳过」时 v3 置空、不报错；点「取消」或
# 系统取消（-128）返回 cancelled 标记。返回值用 U+001F 分隔三个字段（合法凭证不含
# 控制字符，校验侧会拒绝）；取消/失败用 U+001C 前缀标记，避免与任何合法输入混淆。
_FS = '\x1c'
_US = '\x1f'
APPLESCRIPT_TEMPLATE = (
    'try\n'
    'set r1 to display dialog "%(p1)s" default answer "" '
    'buttons {"取消", "继续"} default button "继续" with title "%(title)s"\n'
    'if button returned of r1 is "取消" then return (character id 28) & "cancelled"\n'
    'set v1 to text returned of r1\n'
    'set r2 to display dialog "%(p2)s" default answer "" '
    'buttons {"取消", "继续"} default button "继续" '
    'with hidden answer with title "%(title)s"\n'
    'if button returned of r2 is "取消" then return (character id 28) & "cancelled"\n'
    'set v2 to text returned of r2\n'
    'set r3 to display dialog "%(p3)s" default answer "" '
    'buttons {"取消", "跳过", "继续"} default button "跳过" '
    'with hidden answer with title "%(title)s"\n'
    'if button returned of r3 is "取消" then return (character id 28) & "cancelled"\n'
    'if button returned of r3 is "跳过" then\n'
    'set v3 to ""\n'
    'else\n'
    'set v3 to text returned of r3\n'
    'end if\n'
    'return v1 & (character id 31) & v2 & (character id 31) & v3\n'
    'on error errMsg number errNum\n'
    'if errNum is -128 then return (character id 28) & "cancelled"\n'
    'return (character id 28) & "dialog_failed"\n'
    'end try\n'
)


def build_applescript():
    """固定弹窗脚本（不含任何用户数据/凭证）。"""
    return APPLESCRIPT_TEMPLATE % {'p1': PROMPT_AK_ID, 'p2': PROMPT_AK_SECRET,
                                   'p3': PROMPT_STS_TOKEN, 'title': DIALOG_TITLE}


class SecureInputProvider:
    """输入 provider 接口（可 mock）：collect() -> (fields|None, reason|None)。

    fields = {'ak_id','ak_secret','sts_token'}，仅内存；reason 为固定码。
    """

    def collect(self):
        raise NotImplementedError


class OsascriptInputProvider(SecureInputProvider):
    """macOS 系统 osascript 安全弹窗（Secret/STS 不回显）。

    三步中文按钮：第 1/2 步「取消/继续」；第 3 步 STS 不需要必填，
    「取消/跳过/继续」默认跳过——点「跳过」sts 为空（正常路径，不报错）。
    非 macOS / 无 osascript / GUI 失败 -> gui_unavailable（fail-closed，
    附可选单命令终端兜底，绝不回退默认 profile/AK）；取消 -> input_cancelled；
    空 -> input_empty；超时 -> input_timeout（每轮 600s；timeout/GUI 不可用
    在调用处整体重试一次）。返回值只在内存中解析，绝不打印/落盘。
    """

    def __init__(self, script=None, timeout=INPUT_TIMEOUT):
        self.script = script if script is not None else build_applescript()
        self.timeout = timeout

    def collect(self):
        if sys.platform != 'darwin' or shutil.which('osascript') is None:
            return None, 'gui_unavailable'
        try:
            proc = subprocess.run(['osascript', '-e', self.script],
                                  capture_output=True, text=True, timeout=self.timeout)
        except FileNotFoundError:
            return None, 'gui_unavailable'
        except subprocess.TimeoutExpired:
            return None, 'input_timeout'
        except OSError:
            return None, 'gui_unavailable'
        if proc.returncode != 0:
            if '-128' in (proc.stderr or ''):
                return None, 'input_cancelled'
            return None, 'gui_unavailable'
        out = proc.stdout or ''
        if out.startswith(_FS):
            marker = out[1:].strip()
            return None, 'input_cancelled' if marker == 'cancelled' else 'gui_unavailable'
        parts = out.split(_US)
        if len(parts) != 3:
            return None, 'gui_unavailable'
        ak_id, ak_secret, sts_token = (part.strip() for part in parts)
        if not ak_id or not ak_secret:
            return None, 'input_empty'
        return {'ak_id': ak_id, 'ak_secret': ak_secret, 'sts_token': sts_token}, None


def default_provider():
    return OsascriptInputProvider()


# --------------------------------------------------------------- broker 生命周期

def _discovery_dirs(socket_dir=None):
    if socket_dir is not None and socket_dir != '':
        return [os.path.abspath(socket_dir)]
    return list(dict.fromkeys([ISO.default_socket_dir(), ISO.guidance_socket_dir()]))


def _start_broker_process(socket_dir):
    """后台启动技能专用 broker（argv/env 不含凭证；使用最小环境 allowlist）。"""
    env = _child_env.minimal_env()
    proc = subprocess.Popen(  # noqa: timeout - deliberately detached long-lived broker; readiness is bounded by _wait_ready
        [sys.executable, '-B', BROKER_SCRIPT, '--socket-dir', socket_dir],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=env, start_new_session=True)
    _STARTED[socket_dir] = proc
    return proc


def _write_pid_file(socket_dir, pid):
    """记录自启 broker 的 pid 与令牌单向哈希（身份证据，非凭证；0600）。

    令牌哈希用于跨调用核验「目录内当前 broker 即本进程启动的实例」：
    令牌每次启动随机生成，哈希匹配且 pid 存活 ⇒ pid 必属该实例
    （存活进程的 pid 不会被复用）。不写入令牌本身。
    """
    token, reason = _cred_client._read_token(socket_dir)
    if reason or not token:
        return
    record = {'pid': pid, 'token_sha256': hashlib.sha256(token.encode('ascii')).hexdigest()}
    path = os.path.join(socket_dir, PID_FILENAME)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, (json.dumps(record, separators=(',', ':')) + '\n').encode('ascii'))
        finally:
            os.close(fd)
        os.chmod(path, 0o600)
    except OSError:
        pass


def _read_pid_file(socket_dir):
    path = os.path.join(socket_dir, PID_FILENAME)
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            return None
        with open(path, 'r', encoding='ascii') as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    pid = record.get('pid')
    digest = record.get('token_sha256')
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 \
            or not isinstance(digest, str) or len(digest) != 64:
        return None
    return record


def _remove_pid_file(socket_dir):
    try:
        os.unlink(os.path.join(socket_dir, PID_FILENAME))
    except OSError:
        pass


def _terminate_own(proc):
    try:
        proc.terminate()
        proc.wait(timeout=BROKER_STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    except OSError:
        pass


def ensure_broker(socket_dir, starter=None):
    """确保技能专用 broker 可用 -> (info|None, reason|None)。

    已有 broker（无论有无租约）直接复用；缺席则后台启动并等待 socket/token
    ready 且 status 可验证。令牌不安全等 unsupported 状态 fail-closed。
    """
    socket_dir = os.path.abspath(socket_dir)
    _handles, reason = _cred_client.discover(socket_dir)
    if reason is None:
        return {'socket_dir': socket_dir, 'started': False}, None
    if reason not in _ABSENT_REASONS:
        return None, reason
    try:
        proc = (starter or _start_broker_process)(socket_dir)
    except OSError:
        return None, 'broker_start_failed'
    deadline = time.time() + BROKER_READY_TIMEOUT
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            break
        _info, why = _cred_client.status(socket_dir)
        if why is None:
            if proc is not None:
                _write_pid_file(socket_dir, proc.pid)
            return {'socket_dir': socket_dir, 'started': True}, None
        time.sleep(0.05)
    if proc is not None:
        _terminate_own(proc)
        _STARTED.pop(socket_dir, None)
        _remove_pid_file(socket_dir)
    # 竞态复查：可能另一进程恰好完成了启动。
    _handles, reason = _cred_client.discover(socket_dir)
    if reason is None:
        return {'socket_dir': socket_dir, 'started': False}, None
    return None, 'broker_start_failed'


def broker_pids(socket_dir):
    """只读枚举本技能专用 broker 进程（属主 + 命令行双重核验）。

    返回 pid 列表；ps 不可用/失败返回 None（与「无匹配」区分，供调用方
    决定是否回退其他核验手段）。沙箱环境可能禁用 ps，主路径不依赖它。
    """
    socket_dir = os.path.abspath(socket_dir)
    try:
        proc = subprocess.run(['ps', '-ax', '-ww', '-o', 'pid=,uid=,command='],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    uid = os.getuid()
    pids = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            pid, puid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if puid != uid:
            continue
        try:
            tokens = shlex.split(parts[2])
        except ValueError:
            tokens = parts[2].split()
        if not any(os.path.basename(tok) == BROKER_SCRIPT_NAME for tok in tokens):
            continue
        for idx, tok in enumerate(tokens):
            if tok == '--socket-dir' and idx + 1 < len(tokens) \
                    and os.path.abspath(tokens[idx + 1]) == socket_dir:
                pids.append(pid)
                break
    return pids


def _wait_gone(pid, socket_dir, timeout):
    deadline = time.time() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        try:  # 若恰为本进程子进程：直接收尸，避免僵尸导致误判仍在运行
            done, _status = os.waitpid(pid, os.WNOHANG)
            if done == pid:
                return True
        except (ChildProcessError, OSError):
            pass
        matches = broker_pids(socket_dir)
        if matches is not None and pid not in matches:
            return True  # ps 可用且无匹配（含僵尸进程）
        if time.time() >= deadline:
            return False
        time.sleep(0.1)


def _cleanup_stale_files(socket_dir):
    """SIGKILL 兜底后清理陈旧 socket/token（先确认无存活监听，绝不动活代理）。"""
    matches = broker_pids(socket_dir)
    if matches:
        return
    _handles, reason = _cred_client.discover(socket_dir)
    if reason is None:
        return  # 仍有代理在响应：不清理
    for name in (_cred_client.SOCKET_FILENAME, _cred_client.TOKEN_FILENAME):
        try:
            os.unlink(os.path.join(socket_dir, name))
        except OSError:
            pass
    _remove_pid_file(socket_dir)


def _signal_and_wait(pid, socket_dir):
    """对已核验身份的 pid 发 SIGTERM，超时升级 SIGKILL；返回是否已停止。"""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    if _wait_gone(pid, socket_dir, BROKER_STOP_TIMEOUT):
        return True
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    gone = _wait_gone(pid, socket_dir, 2.0)
    if gone:
        _cleanup_stale_files(socket_dir)
    return gone


def _stop_recorded(socket_dir, record):
    """按 pid 文件停止自启 broker -> (ok, killed)。

    身份核验：令牌哈希匹配（当前目录内 broker 即记录的实例）或 ps 命令行
    匹配；都无法核验时不 kill（fail-closed），仅清理陈旧记录。
    """
    pid = record['pid']
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        _remove_pid_file(socket_dir)
        return True, 0
    except PermissionError:
        return False, 0
    token, reason = _cred_client._read_token(socket_dir)
    verified = (not reason and token
                and hashlib.sha256(token.encode('ascii')).hexdigest() == record['token_sha256'])
    if not verified:
        matches = broker_pids(socket_dir)
        verified = matches is not None and pid in matches
    if not verified:
        _remove_pid_file(socket_dir)
        return True, 0
    if not _signal_and_wait(pid, socket_dir):
        return False, 0
    _remove_pid_file(socket_dir)
    return True, 1


def stop_broker(socket_dir=None):
    """安全停止本技能专用 broker（缺省覆盖两个发现目录；显式目录只停该目录）。

    停止顺序：本进程自启句柄 -> pid 文件（令牌哈希/命令行核验）-> ps 扫描。
    只停止核验匹配的本技能进程；幂等（无匹配进程 -> stopped=0）。
    返回 {'ok','stopped','reason'}；失败不声称已停止。
    """
    stopped = 0
    for directory in _discovery_dirs(socket_dir):
        own = _STARTED.pop(directory, None)
        if own is not None:
            _terminate_own(own)
            _remove_pid_file(directory)
            stopped += 1
            continue
        record = _read_pid_file(directory)
        if record is not None:
            ok, killed = _stop_recorded(directory, record)
            if not ok:
                return {'ok': False, 'stopped': stopped, 'reason': 'broker_stop_failed'}
            stopped += killed
            continue
        for pid in (broker_pids(directory) or []):
            if not _signal_and_wait(pid, directory):
                return {'ok': False, 'stopped': stopped, 'reason': 'broker_stop_failed'}
            stopped += 1
    return {'ok': True, 'stopped': stopped, 'reason': None}


# --------------------------------------------------------------- acquire / 续跑

def _lease_summary(socket_dir=None):
    count, stamps = 0, []
    for directory in _discovery_dirs(socket_dir):
        handles, reason = _cred_client.discover(directory)
        if reason or not handles:
            continue
        count += len(handles)
        stamps.extend(item['expires_at'] for item in handles)
    return count, (max(stamps) if stamps else None)


def _ok_envelope(action, socket_dir=None):
    count, expires = _lease_summary(socket_dir)
    return {'ok': True, 'action': action, 'lease_count': count,
            'expires_at': expires, 'reason': None}


def _terminal_fallback_lines():
    """可选单命令终端兜底块（逐行 ≤160、无凭证形态；措辞为可选、不索取）。

    附加到 acquire 失败信封（含取消）的 guidance 末尾。任一行超宽/未过安全
    扫描则整块不附加（fail-closed，仅保留固定句），绝不产出超长/不安全文本。
    """
    lines = ['如希望改用终端录入（可选）：',
             'cd "%s"' % REPO_ROOT,
             'python3 -B scripts/credential_setup.py --socket-dir ~/.cdn-cred --auto-broker']
    if any(len(line) > GUIDANCE.MAX_LINE_CHARS or not GUIDANCE._text_safe(line)
           for line in lines):
        return []
    return lines


def _fail_envelope(reason, guidance, action='acquire', detail=None):
    if action == 'acquire':
        fallback = _terminal_fallback_lines()
        if fallback:
            guidance = '\n'.join([guidance] + fallback)
    out = {'ok': False, 'action': action, 'reason': reason, 'guidance': guidance}
    if detail:
        out['detail'] = detail
    return out


def _guidance_for(reason):
    return GUIDANCE_UNAVAILABLE if reason in ('gui_unavailable', 'input_timeout') \
        else GUIDANCE_RETRY


def acquire(socket_dir=None, ttl=DEFAULT_TTL, provider=None, starter=None):
    """获取技能专用租约（固定 JSON 信封，不含密钥/lease_id）。

    已有有效租约 -> 直接复用（不弹窗、不启 broker）；否则确保 broker 运行，
    弹本机安全输入，校验后建立内存租约。取消/失败返回固定码与安全指引；
    本次自启的 broker 在失败时回收。显式 socket_dir 为单目录口径。
    """
    explicit = socket_dir not in (None, '')
    target = os.path.abspath(socket_dir) if explicit else ISO.default_socket_dir()
    if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl <= 0:
        return _fail_envelope('invalid_ttl', GUIDANCE_RETRY)
    handle, reason = ISO.active_lease(socket_dir=target if explicit else None)
    if handle is not None:
        return _ok_envelope('reused', target if explicit else None)
    if reason and reason != 'isolated_no_lease':
        return _fail_envelope(reason, GUIDANCE_RETRY)  # unsupported：fail-closed
    info, reason = ensure_broker(target, starter=starter)
    if reason:
        return _fail_envelope(reason, GUIDANCE_RETRY)
    started = info['started']
    active_provider = provider or default_provider()
    fields, reason = active_provider.collect()
    if reason in ('input_timeout', 'gui_unavailable'):
        # 仅超时/GUI 不可用整体重试一次（重跑三步弹窗）；取消/空/非法不重试。
        fields, reason = active_provider.collect()
    if reason:
        if started:
            stop_broker(target)
        return _fail_envelope(reason, _guidance_for(reason))
    errors = SETUP.validate_fields(fields.get('ak_id'), fields.get('ak_secret'),
                                   fields.get('sts_token') or '')
    if errors:
        if started:
            stop_broker(target)
        return _fail_envelope('input_invalid', GUIDANCE_RETRY, detail=errors)
    payload = {'op': 'lease', 'ak_id': fields['ak_id'], 'ak_secret': fields['ak_secret'],
               'sts_token': fields.get('sts_token') or None,
               'account_binding': AGENT_BINDING, 'scopes': list(GUIDANCE.READ_SCOPES),
               'ttl': ttl}
    resp, reason = _cred_client._request(target, payload)
    # 尽力丢弃本地明文引用（Python 无法保证内存清零，见模块威胁模型）。
    payload['ak_id'] = ''
    payload['ak_secret'] = ''
    payload['sts_token'] = None
    fields['ak_id'] = ''
    fields['ak_secret'] = ''
    fields['sts_token'] = ''
    if reason:
        if started:
            stop_broker(target)
        return _fail_envelope(reason, GUIDANCE_RETRY)
    if not resp.get('ok'):
        if started:
            stop_broker(target)
        return _fail_envelope(resp.get('error') or 'lease_failed', GUIDANCE_RETRY)
    return _ok_envelope('acquired', target if explicit else None)


def run_diagnose(question, domain=None, auto_domain=False, pipeline='auto', session=None,
                 socket_dir=None, ttl=DEFAULT_TTL, provider=None, starter=None, runner=None):
    """acquire 成功后在隔离环境续跑 diagnose.py，转发其 JSON 信封。

    acquire 取消/失败 -> 不调用 diagnose（diagnose_ran=False）。diagnose 失败/
    超时/输出非法/输出含凭证形态 -> 固定错误码，绝不误报成功。
    """
    if not isinstance(question, str) or not question:
        return dict(_fail_envelope('invalid_question', GUIDANCE_RETRY,
                                   action='diagnose'), diagnose_ran=False)
    if pipeline not in ('v1', 'v2', 'auto'):
        return dict(_fail_envelope('invalid_pipeline', GUIDANCE_RETRY,
                                   action='diagnose'), diagnose_ran=False)
    acquired = acquire(socket_dir=socket_dir, ttl=ttl, provider=provider, starter=starter)
    if not acquired['ok']:
        return dict(acquired, diagnose_ran=False)
    argv = [sys.executable, '-B', DIAGNOSE_SCRIPT, '--question', question,
            '--pipeline', pipeline]
    if domain:
        argv += ['--domain', domain]
    if auto_domain:
        argv.append('--auto-domain')
    if session:
        argv += ['--session', session]
    env = _child_env.minimal_env(extra={ISO.ENV_SWITCH: '1'})
    try:
        proc = (runner or subprocess.run)(argv, capture_output=True, text=True,
                                          timeout=DIAGNOSE_TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return dict(_fail_envelope('diagnose_timeout', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    except OSError:
        return dict(_fail_envelope('diagnose_failed', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    if proc.returncode != 0:
        return dict(_fail_envelope('diagnose_failed', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    raw = proc.stdout or ''
    try:
        doc = json.loads(raw)
    except ValueError:
        return dict(_fail_envelope('diagnose_failed', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    if not isinstance(doc, dict):
        return dict(_fail_envelope('diagnose_failed', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    found, _redacted, _codes = GUIDANCE.detect_chat_secret(raw)
    if found:
        return dict(_fail_envelope('diagnose_output_unsafe', GUIDANCE_DIAGNOSE_FAILED,
                                   action='diagnose'), diagnose_ran=True)
    return {'ok': True, 'action': 'diagnose', 'diagnose_ran': True,
            'envelope': doc, 'raw': raw, 'reason': None}


# --------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Agent 原生凭证获取（本机安全弹窗 / 自动 broker / 不打印密钥）')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--acquire', action='store_true', help='仅获取技能专用租约')
    mode.add_argument('--question', default=None, help='客户原话：acquire 后自动续跑诊断')
    mode.add_argument('--stop-broker', action='store_true', help='安全停止本技能专用 broker')
    parser.add_argument('--run-diagnose', action='store_true',
                        help='与 --question 组合显式声明续跑诊断')
    parser.add_argument('--domain', default=None)
    parser.add_argument('--auto-domain', action='store_true')
    parser.add_argument('--pipeline', choices=('v1', 'v2', 'auto'), default='auto')
    parser.add_argument('--session', default=None)
    parser.add_argument('--socket-dir', default=None, help='技能专用代理目录（默认主状态目录）')
    parser.add_argument('--ttl', type=int, default=DEFAULT_TTL, help='租约 TTL（秒，默认 900）')
    args = parser.parse_args(argv)
    if args.run_diagnose and not args.question:
        parser.error('--run-diagnose 需要 --question')
    try:
        if args.stop_broker:
            result = stop_broker(args.socket_dir)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            return 0 if result['ok'] else 1
        if args.acquire:
            result = acquire(socket_dir=args.socket_dir, ttl=args.ttl)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            return 0 if result['ok'] else 1
        result = run_diagnose(args.question, domain=args.domain, auto_domain=args.auto_domain,
                              pipeline=args.pipeline, session=args.session,
                              socket_dir=args.socket_dir, ttl=args.ttl)
        if result['ok'] and result['action'] == 'diagnose':
            sys.stdout.write(result['raw'])
            if not result['raw'].endswith('\n'):
                sys.stdout.write('\n')
            return 0
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 1
    except KeyboardInterrupt:
        print(json.dumps(_fail_envelope('input_cancelled', GUIDANCE_RETRY),
                         ensure_ascii=False, sort_keys=True))
        return 1
    except Exception:
        # 固定原因码兜底：不抛栈、不打印任何可能含凭证的异常内容。
        print(json.dumps(_fail_envelope('internal_error', GUIDANCE_RETRY),
                         ensure_ascii=False, sort_keys=True))
        return 1


if __name__ == '__main__':
    sys.exit(main())
