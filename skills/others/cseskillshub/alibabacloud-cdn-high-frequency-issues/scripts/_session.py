"""Private, session-bound state. Receipts expire and are consumed atomically."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time


def scope(session=None):
    # A host-assigned identity takes precedence over input from a model.
    return os.environ.get('CODEX_THREAD_ID') or os.environ.get('QODER_SESSION_ID') or session


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@contextlib.contextmanager
def db():
    directory = Path(os.environ.get('XDG_STATE_HOME') or (Path.home()/'.local/state'))/'alibabacloud-cdn-high-frequency-issues'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise ValueError('本机会话存储不安全；不执行。')
    path = directory/'sessions.sqlite3'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600); os.close(fd)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError('会话文件权限异常；不执行。')
    conn = sqlite3.connect(str(path), timeout=5)
    try:
        with conn:
            conn.execute('CREATE TABLE IF NOT EXISTS records (k TEXT PRIMARY KEY,v TEXT NOT NULL,exp INTEGER NOT NULL)')
            conn.execute('DELETE FROM records WHERE exp<=?', (int(time.time()),))
            yield conn
    finally:
        conn.close()


def save(kind,session,obj,ttl=1800):
    if not session: raise ValueError('缺少独立会话标识。')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO records VALUES (?,?,?)',(digest([kind,session]),json.dumps(obj),int(time.time())+ttl))


def get(kind,session,consume=False):
    if not session: return None
    with db() as c:
        key=digest([kind,session]); row=c.execute('SELECT v FROM records WHERE k=?',(key,)).fetchone()
        if consume: c.execute('DELETE FROM records WHERE k=?',(key,))
        return json.loads(row[0]) if row else None


def prepare(kind,session,binding,ttl=300):
    token=secrets.token_hex(16); save(kind,session,{'token':token,'binding':digest(binding)},ttl); return token


def redeem(kind,session,token,binding):
    record=get(kind,session,consume=True)
    return bool(record and secrets.compare_digest(record['token'],str(token or '')) and record['binding']==digest(binding))
