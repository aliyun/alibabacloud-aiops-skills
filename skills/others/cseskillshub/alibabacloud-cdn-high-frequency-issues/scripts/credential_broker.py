#!/usr/bin/env python3
"""本地凭证代理骨架（凭证仅存进程内存；未接入运行时）。

目标：客户在本地终端录入 AK/STS，Agent 运行代码只通过短期租约换取环境字典，
不接触录入过程。本文件是本地凭证代理骨架：不被 diagnose.py / ticket-support.py /
areas/_base.py 等既有运行代码导入；不调用 aliyun 或任何云 API；不联网。

协议：Unix domain socket 上的 JSON Lines（UTF-8，一行一请求一响应）。
每个请求都必须携带正确的 setup_token（启动时随机生成，写入同目录 0600 令牌
文件）；单连接令牌错误达到 MAX_TOKEN_FAILURES 次即关闭该连接。
操作：lease / env / revoke / status / discover。错误响应只含固定原因码与字段名，
绝不回显请求字段值。
discover（隔离模式跨进程发现）：只返回活跃租约句柄
（lease_id / expires_at），绝不返回 AK/Secret/STS 等凭证字段；
句柄敏感级低于 env（同 UID + 令牌文件可读即可取 env），不扩大威胁面。

安全边界（能防什么、不能防什么见报告威胁模型）：
- 凭证不落盘、不进日志、不进 argv；退出即消失。
- 0600/0700 只防其他用户；同 UID 进程仍可连接 socket、读取本进程内存。

用法：
    python3 -B scripts/credential_broker.py --socket-dir <dir> [--ttl-max 3600]
退出码：0 正常退出；2 用法/环境错误。
"""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import signal
import socket
import socketserver
import stat
import sys
import threading
import time

SOCKET_FILENAME = 'broker.sock'
TOKEN_FILENAME = 'setup.token'
MAX_REQUEST_BYTES = 16 * 1024
DEFAULT_TTL_MAX = 3600
MAX_TOKEN_FAILURES = 5
PRODUCT_WHITELIST = ('cdn', 'dcdn', 'bssopenapi', 'quotas', 'sts')
ENV_ID = 'ALIBABA_CLOUD_ACCESS_KEY_ID'
ENV_SECRET = 'ALIBABA_CLOUD_ACCESS_KEY_SECRET'
ENV_STS = 'ALIBABA_CLOUD_SECURITY_TOKEN'
FIELD_LIMITS = {'ak_id': 128, 'ak_secret': 512, 'sts_token': 8192, 'account_binding': 256}
PEM_MARKERS = ('-----BEGIN', '-----END')


def _err(code, field=None):
    """错误响应只含固定原因码（可选字段名），不含任何请求字段值。"""
    out = {'ok': False, 'error': code}
    if field:
        out['field'] = field
    return out


def _is_clean_str(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and not any(ch.isspace() or ord(ch) < 32 for ch in value))


def _looks_like_pem(value):
    return isinstance(value, str) and any(marker in value for marker in PEM_MARKERS)


class BrokerState:
    """全部租约状态仅存内存；进程退出即消失，不做任何持久化。"""

    def __init__(self, ttl_max):
        self.ttl_max = ttl_max
        self._salt = secrets.token_hex(16)  # 进程级随机盐，仅内存
        self._lock = threading.Lock()
        self._leases = {}       # lease_id -> 租约记录（含明文凭证，仅内存）
        self._by_binding = {}   # account_binding -> 当前有效 lease_id
        self._revoked = set()   # 已撤销/被顶替的 lease_id（只存句柄，不存凭证）
        self._expired = set()   # 已过期的 lease_id（只存句柄；凭证记录已删除）

    def fingerprint(self, ak_id):
        return hashlib.sha256((self._salt + ':' + ak_id).encode('utf-8')).hexdigest()

    def dispatch(self, req):
        op = req.get('op')
        if op == 'lease':
            return self._lease(req)
        if op == 'env':
            return self._env(req)
        if op == 'revoke':
            return self._revoke(req)
        if op == 'status':
            return self._status()
        if op == 'discover':
            return self._discover()
        return _err('unknown_op')

    def _validate_lease(self, req):
        for name in ('ak_id', 'ak_secret', 'account_binding'):
            value = req.get(name)
            if not _is_clean_str(value, FIELD_LIMITS[name]) or _looks_like_pem(value):
                return _err('invalid_field', name)
        if req['ak_id'] == req['ak_secret']:
            return _err('invalid_field', 'ak_secret')
        if req['ak_secret'].startswith('LTAI'):
            return _err('invalid_field', 'ak_secret')  # Secret 位置疑似填了 AK ID
        sts = req.get('sts_token')
        if sts is not None and sts != '':
            if not _is_clean_str(sts, FIELD_LIMITS['sts_token']) or _looks_like_pem(sts):
                return _err('invalid_field', 'sts_token')
        scopes = req.get('scopes')
        if not isinstance(scopes, list) or not 1 <= len(scopes) <= len(PRODUCT_WHITELIST):
            return _err('invalid_field', 'scopes')
        for item in scopes:
            if not isinstance(item, str) or item not in PRODUCT_WHITELIST:
                return _err('invalid_scope')
        ttl = req.get('ttl')
        if isinstance(ttl, bool) or not isinstance(ttl, int):
            return _err('invalid_field', 'ttl')
        if ttl <= 0 or ttl > self.ttl_max:
            return _err('ttl_out_of_range', 'ttl')
        return None

    def _lease(self, req):
        bad = self._validate_lease(req)
        if bad:
            return bad
        binding = req['account_binding']
        lease_id = secrets.token_hex(16)
        now = time.time()
        record = {'ak_id': req['ak_id'], 'ak_secret': req['ak_secret'],
                  'sts_token': req.get('sts_token') or None,
                  'binding': binding, 'scopes': sorted(set(req['scopes'])),
                  'expires_at': int(now) + req['ttl'],
                  'fingerprint': self.fingerprint(req['ak_id'])}
        with self._lock:
            self._purge_expired_locked(now)
            old = self._by_binding.get(binding)
            if old is not None:  # 单账号单租约：旧租约立即失效
                self._leases.pop(old, None)
                self._revoked.add(old)
            self._leases[lease_id] = record
            self._by_binding[binding] = lease_id
        return {'ok': True, 'lease_id': lease_id, 'expires_at': record['expires_at'],
                'account_fingerprint': record['fingerprint']}

    def _drop(self, lease_id):
        record = self._leases.pop(lease_id, None)
        if record is not None and self._by_binding.get(record['binding']) == lease_id:
            del self._by_binding[record['binding']]

    def _purge_expired_locked(self, now):
        """删除已过期租约的明文记录；调用方必须持锁。只保留句柄用于固定原因码。"""
        expired = [lid for lid, record in self._leases.items()
                   if now >= record['expires_at']]
        for lease_id in expired:
            self._drop(lease_id)
            self._expired.add(lease_id)

    def _lookup(self, lease_id):
        """返回 (record, error_response)；调用方必须持锁。"""
        if lease_id in self._revoked:
            return None, _err('lease_revoked')
        if lease_id in self._expired:
            return None, _err('lease_expired')
        record = self._leases.get(lease_id)
        if record is None:
            return None, _err('lease_unknown')
        if time.time() >= record['expires_at']:
            self._drop(lease_id)
            self._expired.add(lease_id)  # 凭证已删，仅留句柄保证原因码稳定
            return None, _err('lease_expired')
        return record, None

    def _env(self, req):
        lease_id = req.get('lease_id')
        if not isinstance(lease_id, str) or not lease_id:
            return _err('invalid_field', 'lease_id')
        with self._lock:
            record, bad = self._lookup(lease_id)
            if bad:
                return bad
            env = {ENV_ID: record['ak_id'], ENV_SECRET: record['ak_secret']}
            if record['sts_token']:
                env[ENV_STS] = record['sts_token']
            return {'ok': True, 'env': env, 'expires_at': record['expires_at']}

    def _revoke(self, req):
        lease_id = req.get('lease_id')
        if not isinstance(lease_id, str) or not lease_id:
            return _err('invalid_field', 'lease_id')
        with self._lock:
            record, bad = self._lookup(lease_id)
            if bad:
                return bad
            self._drop(lease_id)
            self._revoked.add(lease_id)
        return {'ok': True, 'revoked': True}

    def _status(self):
        now = time.time()
        with self._lock:
            self._purge_expired_locked(now)
            active = sorted(int(r['expires_at']) for r in self._leases.values())
        return {'ok': True, 'lease_count': len(active), 'expires_at': active}

    def _discover(self):
        """只返回活跃租约句柄（lease_id/expires_at），不含任何凭证字段。

        供隔离模式的独立进程发现本机终端录入的租约；TTL 过期语义与 _status
        一致（仅统计未到期租约）；过期租约在此/status 时即删除明文记录并转入
        _expired（仅留句柄）；撤销/顶替的租约已从 _leases 删除，不会出现。
        """
        now = time.time()
        with self._lock:
            self._purge_expired_locked(now)
            handles = [{'lease_id': lid, 'expires_at': int(r['expires_at'])}
                       for lid, r in self._leases.items()]
        handles.sort(key=lambda item: item['expires_at'])
        return {'ok': True, 'leases': handles}


class _Handler(socketserver.StreamRequestHandler):
    """每连接一个线程；不记录任何请求原文。"""

    def handle(self):
        failures = 0
        while True:
            try:
                line = self.rfile.readline(MAX_REQUEST_BYTES + 1)
            except (OSError, ValueError):
                return
            if not line:
                return
            if len(line) > MAX_REQUEST_BYTES or not line.endswith(b'\n'):
                if not self._send(_err('request_too_large')):
                    return
                return
            try:
                req = json.loads(line.decode('utf-8'))
            except ValueError:
                if not self._send(_err('invalid_json')):
                    return
                continue
            if not isinstance(req, dict):
                if not self._send(_err('bad_request')):
                    return
                continue
            token = req.get('setup_token')
            if not isinstance(token, str) or not hmac.compare_digest(
                    token.encode('utf-8'), self.server.setup_token.encode('utf-8')):
                failures += 1
                if not self._send(_err('bad_token')):
                    return
                if failures >= MAX_TOKEN_FAILURES:
                    return  # 令牌错误过多：关闭该连接
                continue
            failures = 0
            try:
                resp = self.server.state.dispatch(req)
            except Exception:
                resp = _err('internal_error')  # 不输出堆栈，避免泄露请求内容
            if not self._send(resp):
                return

    def _send(self, resp):
        try:
            data = (json.dumps(resp, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
            self.wfile.write(data)
            self.wfile.flush()
            return True
        except (OSError, ValueError):
            return False


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def _prepare_dir(path):
    if os.path.islink(path):
        raise ValueError('socket 目录不能是符号链接')
    if not os.path.exists(path):
        os.makedirs(path, mode=0o700)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError('socket 路径不是目录')
    if st.st_uid != os.getuid():
        raise ValueError('socket 目录属主不是当前用户')
    if st.st_mode & 0o077:
        raise ValueError('socket 目录权限过宽（要求 0700），请修正后重试')
    os.chmod(path, 0o700)


def _clear_stale_socket(sock_path):
    if not os.path.exists(sock_path):
        return
    if not stat.S_ISSOCK(os.lstat(sock_path).st_mode):
        raise ValueError('socket 路径被非 socket 文件占用')
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(1.0)
    try:
        probe.connect(sock_path)
    except ConnectionRefusedError:
        os.unlink(sock_path)  # 明确无进程监听：陈旧 socket
    except FileNotFoundError:
        return
    except OSError as exc:
        # 超时/EAGAIN 等不能证明无进程；宁可拒绝启动，也不删除可能仍在服务的 socket。
        raise ValueError('无法确认现有 socket 是否存活：%s' % (exc.strerror or 'unknown'))
    else:
        raise ValueError('该目录已有代理在运行')
    finally:
        probe.close()


def _write_token(token_path, token):
    fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (token + '\n').encode('ascii'))
    finally:
        os.close(fd)
    os.chmod(token_path, 0o600)
    st = os.lstat(token_path)
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError('令牌文件权限异常')


def main(argv=None):
    parser = argparse.ArgumentParser(description='本地凭证代理（凭证仅存内存）')
    parser.add_argument('--socket-dir', required=True, help='socket 与令牌文件所在目录（0700）')
    parser.add_argument('--ttl-max', type=int, default=DEFAULT_TTL_MAX,
                        help='租约 TTL 上限（秒，默认 3600）')
    args = parser.parse_args(argv)
    if args.ttl_max <= 0:
        parser.error('--ttl-max 必须为正整数')
    socket_dir = os.path.abspath(args.socket_dir)
    sock_path = os.path.join(socket_dir, SOCKET_FILENAME)
    token_path = os.path.join(socket_dir, TOKEN_FILENAME)
    server = None
    own_socket = False  # 只清理本进程创建的文件，绝不动别的代理的 socket/令牌
    own_token = False
    try:
        _prepare_dir(socket_dir)
        _clear_stale_socket(sock_path)
        old_umask = os.umask(0o077)  # bind 期间收紧 umask，避免权限竞态窗口
        try:
            server = _Server(sock_path, _Handler)
        finally:
            os.umask(old_umask)
        own_socket = True
        os.chmod(sock_path, 0o600)
        st = os.lstat(sock_path)
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('socket 文件权限异常')
        setup_token = secrets.token_hex(32)
        server.setup_token = setup_token
        server.state = BrokerState(args.ttl_max)

        def _stop(signum, frame):
            # self-check: allow-next DESTRUCT-OP 服务收到终止信号后的线程停止调用，不是删除资源的破坏性操作
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        _write_token(token_path, setup_token)  # 令牌文件就绪后才对外宣告 ready
        own_token = True
    except (OSError, ValueError) as exc:
        if server is not None:
            server.server_close()
        if own_socket:
            try:
                os.unlink(sock_path)
            except OSError:
                pass
        if own_token:
            try:
                os.unlink(token_path)
            except OSError:
                pass
        print('broker 启动失败：%s' % exc, file=sys.stderr)
        return 2
    print(json.dumps({'event': 'ready', 'socket': sock_path, 'token_file': token_path,
                      'ttl_max': args.ttl_max}, ensure_ascii=False), flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
        for path in (sock_path, token_path):  # 退出清理 socket 与令牌文件
            try:
                os.unlink(path)
            except OSError:
                pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
