"""Own CLI process groups and bounded I/O; no raw capture, no debug inheritance."""
from dataclasses import dataclass
import codecs
import os
import selectors
import subprocess
import tempfile
import time


from ..common.metadata import ConditionRequired
from ..common.process import clean_env, terminate_group


@dataclass
class Invocation:
    stdout: str
    stderr: str
    returncode: int


class CliTransport:
    def __init__(self, binary="aliyun"):
        self.binary = binary

    terminate = staticmethod(terminate_group)

    def _start(self, args, err):
        try:
            return subprocess.Popen([self.binary] + list(args), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=err, start_new_session=True,
                                    env=clean_env())
        except FileNotFoundError:
            # Only a missing executable is cli_unavailable; other OSErrors keep their own class.
            raise ConditionRequired("cli_unavailable") from None

    def run(self, args, timeout=70):
        # Write stderr to a temporary file to avoid blocking on an unread pipe or mixing diagnostics into stdout JSON.
        # Pass argv without a shell; a separate process group confines cleanup to this CLI and its plugin descendants.
        with tempfile.TemporaryFile() as err:
            process = self._start(args, err)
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
    def lines(process, timeout):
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
                        yield pending
                    return
                pending += decoder.decode(chunk)
                while "\n" in pending:
                    line, pending = pending.split("\n", 1)
                    yield line + "\n"

    def stream(self, args, parser, timeout):
        # Raw event capture is intentionally absent: unredacted business data must never reach disk.
        with tempfile.TemporaryFile() as err:
            process = None
            try:
                process = self._start(args, err)
                result = parser(self.lines(process, timeout))
                # Give a naturally finishing CLI time to publish its exit code.
                try:
                    code = process.wait(timeout=0.05)
                except subprocess.TimeoutExpired:
                    # The parser may stop at a terminal event or HIL; subsequent local cleanup signals are not remote failures.
                    code = None
                self.terminate(process)
                err.seek(0)
                diagnostic = err.read().decode("utf-8", "replace")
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
