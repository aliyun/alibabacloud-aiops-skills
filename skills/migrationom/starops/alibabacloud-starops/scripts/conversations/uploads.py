"""Upload local files using STAROps-issued OSS POST credentials; never print credentials."""
from contextlib import ExitStack
import http.client
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time
from urllib.parse import urlsplit
import uuid
import xml.etree.ElementTree as ET

from . import protocol
from ..common import credentials, output

CHUNK_SIZE = 64 * 1024


class UploadFailure(ValueError):
    def __init__(self, records):
        self.records = records
        super().__init__("Upload did not complete; inspect per-file results before another request.")


def upload_directory(value):
    if not value:
        return ""
    parts = PurePosixPath(value).parts
    if (not value.startswith("upload/") or "\\" in value or "//" in value
            or any(part in (".", "..") for part in value.split("/"))
            or any(ord(char) < 32 for char in value) or not parts):
        raise ValueError("--artifact-path must be a directory under upload/")
    return value.rstrip("/") + "/"


def _identity(entry):
    return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns


def _open_files(paths, stack):
    files, seen = [], set()
    for path in paths:
        name = Path(path).name
        if not name or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise ValueError("upload filename must not contain control characters")
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            stream = stack.enter_context(os.fdopen(fd, "rb"))
            entry = os.fstat(stream.fileno())
        except (OSError, TypeError):
            raise ValueError("upload file is not readable: " + path) from None
        if not stat.S_ISREG(entry.st_mode):
            raise ValueError("upload file must be a regular file: " + path)
        coordinate = entry.st_dev, entry.st_ino
        if coordinate in seen:
            raise ValueError("duplicate upload file: " + path)
        seen.add(coordinate)
        files.append((path, name, stream, entry))
    return files


def _token(transport, context, common, directory, timeout):
    args = ["starops", "create-artifact-upload-token", "--name", context.employee]
    if directory:
        args += ["--artifact-path", directory]
    response = transport.run(args + common + ["--read-timeout", str(timeout), "--connect-timeout", "10"],
                             timeout=timeout)
    if response.returncode:
        raise ValueError("upload credentials request failed; no file was uploaded")
    try:
        token = json.loads(response.stdout)
    except ValueError:
        raise ValueError("upload credentials response is not JSON") from None
    if (not isinstance(token, dict) or protocol.remote_error(token)
            or token.get("Success") is False or token.get("success") is False):
        raise ValueError("upload credentials request was rejected; no file was uploaded")
    return token


def _validate_token(token, files):
    for field in ("host", "dir", "artifactPath", "accessId", "policy", "signature"):
        value = token.get(field)
        if (not isinstance(value, str) or not value.strip() or value == "[REDACTED]"
                or re.fullmatch(r"\*+", value)):
            raise ValueError("upload credentials lack a usable " + field)
    try:
        host = urlsplit(token["host"])
        port = host.port
    except ValueError:
        raise ValueError("upload host is invalid") from None
    if (host.scheme != "https" or not host.hostname or host.username or host.password
            or host.query or host.fragment or host.path not in ("", "/")
            or port not in (None, 443)
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.aliyuncs\.com", host.hostname)):
        raise ValueError("upload host must be an HTTPS Alibaba Cloud endpoint without redirects")
    directory = upload_directory(token["artifactPath"])
    prefix = token["dir"]
    if (prefix.startswith("/") or "\\" in prefix or not prefix.endswith("/")
            or any(part in (".", "..") for part in prefix.split("/"))
            or any(ord(char) < 32 for char in prefix)):
        raise ValueError("upload credentials contain an invalid object prefix")
    for field in ("expire", "maxSize"):
        value = token.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError("upload credentials contain an invalid " + field)
    if token["expire"] <= time.time():
        raise ValueError("upload credentials have expired; no file was uploaded")
    for path, _, _, entry in files:
        if entry.st_size > token["maxSize"]:
            raise ValueError("upload file exceeds the server maxSize: " + path)
    success = str(token.get("successActionStatus", "200"))
    if success not in ("200", "201", "204"):
        raise ValueError("upload credentials contain an invalid successActionStatus")
    return host.hostname, directory, success


def _form(token, key, success, boundary):
    fields = {"key": key, "OSSAccessKeyId": token["accessId"], "policy": token["policy"],
              "Signature": token["signature"], "success_action_status": success}
    start = b""
    for name, value in fields.items():
        start += ('--{}\r\nContent-Disposition: form-data; name="{}"\r\n\r\n{}\r\n'.format(
            boundary, name, value)).encode("utf-8")
    start += ('--{}\r\nContent-Disposition: form-data; name="file"; filename="upload"\r\n'
              'Content-Type: application/octet-stream\r\n\r\n'.format(boundary)).encode("ascii")
    return start, ("\r\n--" + boundary + "--\r\n").encode("ascii")


def _remote_id(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", value) else None


def _post_file(token, host, success, key, stream, entry, timeout):
    boundary = "starops-" + uuid.uuid4().hex
    start, end = _form(token, key, success, boundary)
    connection = http.client.HTTPSConnection(host, timeout=min(timeout, 10))
    attempted = False
    digest = hashlib.md5()
    deadline = time.monotonic() + timeout

    def bounded():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        connection.timeout = remaining
        if connection.sock:
            connection.sock.settimeout(remaining)

    try:
        if _identity(os.fstat(stream.fileno())) != _identity(entry):
            return "failed", {"kind": "source_changed", "message": "File changed before upload; no object was submitted."}
        connection.putrequest("POST", "/")
        connection.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
        connection.putheader("Content-Length", str(len(start) + entry.st_size + len(end)))
        bounded()
        # endheaders is the first point where bytes can leave this process.
        attempted = True
        connection.endheaders()
        connection.send(start)
        remaining = entry.st_size
        while remaining:
            chunk = stream.read(min(CHUNK_SIZE, remaining))
            if not chunk:
                raise OSError("source changed")
            bounded()
            connection.send(chunk)
            digest.update(chunk)
            remaining -= len(chunk)
        bounded()
        connection.send(end)
        bounded()
        response = connection.getresponse()
        request_id = _remote_id(response.getheader("x-oss-request-id"))
        if 200 <= response.status < 300:
            if _identity(os.fstat(stream.fileno())) != _identity(entry):
                return "unknown", {"kind": "source_changed",
                                   "message": "OSS accepted the upload, but the local file changed; verify its content."}
            detail = {"request_id": request_id}
            etag = (response.getheader("ETag") or "").strip('"')
            if re.fullmatch(r"[A-Fa-f0-9]{32}", etag):
                if etag.lower() != digest.hexdigest():
                    # OSS stored something other than the bytes we sent; treat this object
                    # as unconfirmed so it cannot become an attachment or start a turn.
                    return "unknown", {"kind": "content_mismatch", "etag": etag,
                                       "request_id": request_id,
                                       "message": "OSS accepted the upload but its MD5 ETag does not match "
                                                  "the content that was sent; the stored artifact is unverified."}
                detail.update(etag=etag, content_verified=True)
            return "uploaded", detail
        bounded()
        body = response.read(4096)
        code = None
        try:
            code = _remote_id(ET.fromstring(body).findtext("Code"))
        except ET.ParseError:
            pass
        detail = {"kind": "upload_http", "http_status": response.status, "request_id": request_id,
                  "message": "OSS did not return upload success; no retry was sent."}
        if code:
            detail["error_code"] = code
        return ("unknown" if response.status >= 500 else "failed"), detail
    except (OSError, http.client.HTTPException):
        return ("unknown" if attempted else "failed"), {
            "kind": "upload_transport", "message": "Upload connection failed or timed out; verify the artifact before resubmitting."}
    finally:
        connection.close()


def upload_files(transport, context, common, paths, directory="", timeout=120, on_result=None):
    directory = upload_directory(directory)
    records = []
    with ExitStack() as stack:
        files = _open_files(paths, stack)
        token = _token(transport, context, common, directory, timeout)
        host, logical, success = _validate_token(token, files)
        planned = [(file, uuid.uuid4().hex + "-" + file[1]) for file in files]
        if any(len((token["dir"] + name).encode("utf-8")) > 1023 for _, name in planned):
            raise ValueError("upload object key is too long")
        secrets = credentials.collect_secrets({field: token[field] for field in ("accessId", "policy", "signature")})
        for index, ((path, name, stream, entry), remote_name) in enumerate(planned):
            key = token["dir"] + remote_name
            if token["expire"] <= time.time():
                status, detail = "failed", {"kind": "expired", "message": "Upload credentials expired before this file."}
            else:
                status, detail = _post_file(token, host, success, key, stream, entry, timeout)
            record = {"file": path, "artifact_path": logical + remote_name, "bytes": entry.st_size,
                      "status": status}
            if status == "uploaded":
                record.update({key: value for key, value in detail.items() if value is not None})
            else:
                record["error"] = dict(detail, suggestion="Keep successful files. Inspect this artifact before retrying; do not resend the chat.")
            record = output.redact_value(record, secrets)
            records.append(record)
            if on_result:
                on_result(record)
            if status != "uploaded":
                for (paused_path, _, _, paused_entry), _ in planned[index + 1:]:
                    paused = {"file": paused_path, "bytes": paused_entry.st_size, "status": "paused"}
                    records.append(paused)
                    if on_result:
                        on_result(paused)
                raise UploadFailure(records)
    return records
