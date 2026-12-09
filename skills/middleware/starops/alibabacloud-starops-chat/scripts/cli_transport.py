"""Own CLI process groups, bounded I/O, and private raw captures."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import codecs
import json
import os
import selectors
import signal
import subprocess
import tempfile
import time
import uuid

from thread_store import private_directory, write_private_text


@dataclass
class Invocation:
    stdout: str
    stderr: str
    returncode: int


class CliTransport:
    def __init__(self, binary="aliyun"):
        self.binary = binary

    @staticmethod
    def terminate(process):
        """Signal only the independent group created by this transport."""
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=0.2)
        except subprocess.TimeoutExpired:
            pass
        # The leader may have exited while a plugin still owns the group.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()

    def run(self, args, timeout=70):
        # Write stderr to a temporary file to avoid blocking on an unread pipe or mixing diagnostics into stdout JSON.
        # Pass argv without a shell; a separate process group confines cleanup to this CLI and its plugin descendants.
        with tempfile.TemporaryFile() as err:
            process = subprocess.Popen([self.binary] + list(args), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=err, start_new_session=True)
            try:
                stdout, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.terminate(process)
                stdout, _ = process.communicate()
                return Invocation(stdout.decode("utf-8", "replace"), "CLI request timed out", 1)
            finally:
                self.terminate(process)
            err.seek(0)
            return Invocation(stdout.decode("utf-8", "replace"),
                              err.read().decode("utf-8", "replace"), process.returncode)

    @staticmethod
    def lines(process, timeout, dump=None):
        # UTF-8 bytes for one character may span reads; the incremental decoder retains incomplete byte sequences.
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        pending = ""
        # Use one monotonic deadline for the whole invocation; incoming fragments do not extend it indefinitely.
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Stream exceeded {} seconds".format(timeout))
                if not selector.select(remaining):
                    raise TimeoutError("Stream exceeded {} seconds".format(timeout))
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    pending += decoder.decode(b"", final=True)
                    if pending:
                        if dump:
                            dump.write(pending)
                            dump.flush()
                        yield pending
                    return
                pending += decoder.decode(chunk)
                while "\n" in pending:
                    line, pending = pending.split("\n", 1)
                    if dump:
                        dump.write(line + "\n")
                        dump.flush()
                    yield line + "\n"

    def stream(self, args, parser, timeout):
        with tempfile.TemporaryFile() as err:
            directory = os.environ.get("STAROPS_DUMP_RAW")
            raw = None
            raw_path = None
            if directory:
                # Raw events may contain business data; require explicit capture and exclusively create private UUID-named files.
                raw_path = Path(directory) / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex + ".stdout")
                with private_directory(raw_path.parent, create=True) as fd:
                    raw_fd = os.open(raw_path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o600, dir_fd=fd)
                raw = os.fdopen(raw_fd, "w", encoding="utf-8")
            process = None
            try:
                process = subprocess.Popen([self.binary] + list(args), stdin=subprocess.DEVNULL,
                                           stdout=subprocess.PIPE, stderr=err, start_new_session=True)
                result = parser(self.lines(process, timeout, raw))
                # Give a naturally finishing CLI time to publish its exit code.
                try:
                    code = process.wait(timeout=0.05)
                except subprocess.TimeoutExpired:
                    # The parser may stop at a terminal event or HIL; subsequent local cleanup signals are not remote failures.
                    code = None
                self.terminate(process)
                err.seek(0)
                diagnostic = err.read().decode("utf-8", "replace")
                if raw_path:
                    write_private_text(raw_path.with_suffix(".stderr"), diagnostic)
                error = None
                if code not in (None, 0):
                    error = {"code": "CliExit", "message": "aliyun CLI exited with code {}. {}".format(code, diagnostic).strip(),
                             "cli_exit": code}
                elif diagnostic and result.status in ("failed", "interrupted"):
                    error = {"code": "CliError", "message": diagnostic.strip()}
                return result, error
            finally:
                # Timeouts, parser errors and external signals all use this cleanup path so no plugin child retains the pipes.
                if process is not None:
                    self.terminate(process)
                    process.stdout.close()
                if raw:
                    raw.close()
