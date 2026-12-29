#!/usr/bin/env python3
"""本地凭证代理客户端接口（仅 Python 3.9 标准库；离线）。

边界：本模块是本地凭证代理客户端接口，仅由 areas/_base.py 的 cli()
在调用 aliyun 前用 lease_env() 取短期环境字典；显式配置的租约获取失败
一律 fail-closed 返回 IsolatedCredentialMissing，绝不回退 ambient 默认凭证链。

约定：所有公开函数失败时返回原因码（不抛出含密钥的异常）：
    lease_env(socket_dir, lease_id) -> (env_dict | None, reason | None)
    status(socket_dir)            -> (info_dict | None, reason | None)
    revoke(socket_dir, lease_id)  -> (ok: bool, reason | None)
    discover(socket_dir)          -> (handles_list | None, reason | None)
成功时 reason 为 None。原因码是固定字符串，不含凭证内容。
"""
import json
import os
import socket
import stat

SOCKET_FILENAME = 'broker.sock'
TOKEN_FILENAME = 'setup.token'
CONNECT_TIMEOUT = 5.0
MAX_REQUEST_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024


def _read_token(socket_dir):
    path = os.path.join(socket_dir, TOKEN_FILENAME)
    try:
        st = os.lstat(path)
    except OSError:
        return None, 'token_missing'
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        return None, 'token_file_unsafe'
    try:
        with open(path, 'r', encoding='ascii') as handle:
            token = handle.read().strip()
    except (OSError, ValueError):
        return None, 'token_missing'
    if not token:
        return None, 'token_missing'
    return token, None


def _request(socket_dir, payload):
    """发送一个 JSON Lines 请求，返回 (resp_dict | None, reason | None)。

    传输层失败一律映射为固定原因码；异常文本（可能含请求内容）不外传。
    """
    sock_path = os.path.join(socket_dir, SOCKET_FILENAME)
    if not os.path.exists(sock_path):
        return None, 'broker_unreachable'
    token, reason = _read_token(socket_dir)
    if reason:
        return None, reason
    req = dict(payload)
    req['setup_token'] = token
    try:
        data = (json.dumps(req, separators=(',', ':')) + '\n').encode('utf-8')
    except (TypeError, ValueError):
        return None, 'bad_payload'
    if len(data) > MAX_REQUEST_BYTES:
        return None, 'request_too_large'
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(CONNECT_TIMEOUT)
    try:
        conn.connect(sock_path)
        conn.sendall(data)
        buf = b''
        while not buf.endswith(b'\n'):
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_RESPONSE_BYTES:
                return None, 'response_too_large'
        if not buf:
            return None, 'broker_closed'
        resp = json.loads(buf.decode('utf-8'))
        if not isinstance(resp, dict):
            return None, 'bad_response'
        return resp, None
    except socket.timeout:
        return None, 'broker_timeout'
    except (OSError, ValueError):
        return None, 'broker_unreachable'
    finally:
        conn.close()


def lease_env(socket_dir, lease_id):
    """按租约取环境字典；过期/未知/已撤销/代理不可达一律拒绝。"""
    resp, reason = _request(socket_dir, {'op': 'env', 'lease_id': lease_id})
    if reason:
        return None, reason
    if not resp.get('ok'):
        return None, resp.get('error') or 'broker_error'
    env = resp.get('env')
    if not isinstance(env, dict) or not env:
        return None, 'bad_response'
    return env, None


def status(socket_dir):
    """只返回租约数量与到期时间列表，不返回密钥。"""
    resp, reason = _request(socket_dir, {'op': 'status'})
    if reason:
        return None, reason
    if not resp.get('ok'):
        return None, resp.get('error') or 'broker_error'
    return {'lease_count': resp.get('lease_count'), 'expires_at': resp.get('expires_at')}, None


def revoke(socket_dir, lease_id):
    """撤销租约；成功后该 lease_id 立即失效。"""
    resp, reason = _request(socket_dir, {'op': 'revoke', 'lease_id': lease_id})
    if reason:
        return False, reason
    if not resp.get('ok'):
        return False, resp.get('error') or 'broker_error'
    return True, None


def discover(socket_dir):
    """只读发现活跃租约句柄（跨进程隔离凭证发现）。

    返回 [{'lease_id': str, 'expires_at': int}, ...]（按到期时间升序，
    与代理一致）；不含任何凭证字段。响应形状非法一律 fail-closed
    返回 'bad_response'，不猜测、不回退默认凭证链。
    """
    resp, reason = _request(socket_dir, {'op': 'discover'})
    if reason:
        return None, reason
    if not resp.get('ok'):
        return None, resp.get('error') or 'broker_error'
    leases = resp.get('leases')
    if not isinstance(leases, list):
        return None, 'bad_response'
    handles = []
    for item in leases:
        if not isinstance(item, dict):
            return None, 'bad_response'
        lease_id = item.get('lease_id')
        expires_at = item.get('expires_at')
        if not isinstance(lease_id, str) or not lease_id \
                or isinstance(expires_at, bool) or not isinstance(expires_at, int):
            return None, 'bad_response'
        handles.append({'lease_id': lease_id, 'expires_at': expires_at})
    return handles, None
