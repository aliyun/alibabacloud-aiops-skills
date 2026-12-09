#!/usr/bin/env python3
"""STAROps command orchestration. The shell entry point only delegates here."""
from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys

from enum import Enum
from functools import partial
from typing import Any, Optional
from urllib.parse import urlencode

from cli_transport import CliTransport
import protocol
import thread_store


# Match explicit credential fields and AK/STS formats without redacting service IDs or diagnostic evidence.
_SECRET_FIELD = (r"access[_-]?key[_-]?(?:id|secret)|security[_-]?token|"
                 r"sts[_-]?token|secretkey|password|authorization")
_SECRET_KEY = re.compile(r"(?:" + _SECRET_FIELD + r")\s*\Z", re.I)
_SECRET = re.compile(
    rf"""((?:{_SECRET_FIELD})\s*["']?\s*[:=]\s*)"""
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z0-9/+=._-]{16,})""", re.I
)
_STS = re.compile(r'\bSTS\.[A-Za-z0-9_-]{16,}\b')
_AK = re.compile(r'\bLTAI[A-Za-z0-9]{16,}\b')


def redact(text):
    def mask(match):
        value = match.group(2)
        quote = value[0] if value[0] in "\"'" else ""
        return match.group(1) + quote + "[REDACTED]" + quote

    return _AK.sub("[REDACTED]", _STS.sub("STS.[REDACTED]",
                   _SECRET.sub(mask, str(text))))


def redact_value(value):
    if isinstance(value, dict):
        return {key: "[REDACTED]" if isinstance(key, str) and _SECRET_KEY.search(key) else redact_value(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return redact(value) if isinstance(value, str) else value


STAROPS_CONSOLE_CHAT_URL = "https://starops.console.aliyun.com/chat"
DEFAULT_REGION = "cn-beijing"
DEFAULT_ENDPOINT = "starops.cn-beijing.aliyuncs.com"
ENDPOINT_REGION_RE = re.compile(r"^starops\.([a-z0-9-]+)\.aliyuncs\.com$")


class OutputMode(str, Enum):
    CLI = "cli"
    JSON = "json"
    PIPE = "pipe"


# ── Output formatters ─────────────────────────────────────────────────────


def build_starops_url(thread_id: str, employee_name: str, endpoint: str = "") -> str:
    match = ENDPOINT_REGION_RE.match(endpoint or DEFAULT_ENDPOINT)
    region = match.group(1) if match else DEFAULT_REGION
    params = urlencode({
        "threadId": thread_id,
        "assistantId": employee_name,
        "staropsClusterRegion": region,
    })
    return "{}?{}".format(STAROPS_CONSOLE_CHAT_URL, params)


def emit_thread(thread_id: str, employee_name: str, mode: OutputMode, endpoint: str = "") -> None:
    starops_url = build_starops_url(thread_id, employee_name, endpoint)
    if mode == OutputMode.JSON:
        print(json.dumps({
            "type": "thread", "thread_id": thread_id, "starops_url": starops_url,
        }, ensure_ascii=False), flush=True)
    elif mode == OutputMode.PIPE:
        print("THREAD: {}".format(thread_id), flush=True)
        print("STAROPS_URL: {}".format(starops_url), flush=True)
    else:
        print("[Thread: {}]".format(thread_id), flush=True)
        print("[STAROps: {}]".format(starops_url), flush=True)


def emit_done(thread_id, status, answers, mode, run_id=None, result=None, turns=None):
    """Render the resolved outcome; length framing keeps arbitrary text lossless."""
    answers = [redact(answer) for answer in answers]
    # Compute has_answer from actual content; a later display placeholder is not a diagnostic answer.
    metadata = {
        "status": status, "has_answer": any(a.strip() for a in answers),
        "complete": result.complete if result else True,
        "next_token": result.next_token if result else None,
        "error": result.error if result else None,
    }
    if turns is not None:
        metadata["turns"] = turns
    metadata = redact_value(metadata)
    cards = redact_value(result.interactive) if result and status == "interactive_pending" else []
    if mode == OutputMode.JSON:
        print(json.dumps(dict(metadata, type="done", thread_id=thread_id,
                              answers=answers, run_id=run_id), ensure_ascii=False), flush=True)
        if cards:
            print("INTERACTIVE_EVENT: {}".format(json.dumps(cards[-1], ensure_ascii=False)), file=sys.stderr, flush=True)
        return
    if run_id:
        print("RUN_ID: {}".format(run_id), file=sys.stderr, flush=True)
    placeholder = {
        "interactive_pending": "(Interaction pending: see INTERACTIVE_EVENT on stderr.)",
        "interrupted": "(Stream interrupted before completion. Keep the thread ID to review it later.)",
        "no_answer": "(No assistant answer was returned.)",
    }.get(status, "(No assistant answer was returned.)")
    if turns is not None and status == "interactive_pending":
        placeholder = "(History records a pending confirmation.)"
    text = "\n\n".join(a for a in answers if a.strip()).strip() or placeholder
    if mode == OutputMode.PIPE:
        if status and status != "completed":
            print("STATUS: {}".format(status), flush=True)
        print("RESULT_JSON: {}".format(json.dumps(metadata, ensure_ascii=False)), flush=True)
        # Measure the redacted, joined UTF-8 body so callers can safely read END-like text within the payload.
        print("ANSWER_BYTES: {}".format(len(text.encode("utf-8"))), flush=True)
        print("=== STAROPS ANSWER BEGIN ===", flush=True)
        print(text, flush=True)
        print("=== STAROPS ANSWER END ===", flush=True)
    else:
        print(text, flush=True)
    if cards:
        for rec in cards:
            print("INTERACTIVE_EVENT: {}".format(json.dumps(rec, ensure_ascii=False)),
                  file=sys.stderr, flush=True)
        _print_interactive_prompt(cards[-1], mode)
    if metadata["error"]:
        print("ERROR: {}".format(json.dumps(metadata["error"], ensure_ascii=False)), file=sys.stderr, flush=True)


def emit_history(args, history):
    turns = [{"run_id": turn.run_id, "answers": turn.answers, "status": turn.status}
             for turn in history.turns]
    if args.mode == OutputMode.JSON or len(turns) <= 1:
        answers = [answer for turn in history.turns for answer in turn.answers]
    else:
        answers = ["[{}] {}".format(turn.run_id or index, "\n".join(turn.answers))
                   for index, turn in enumerate(history.turns, 1) if turn.answers]
    # History may describe an old confirmation. Only live actions can prompt for a decision.
    summary = history.summary._replace(interactive=[])
    run_id = summary.run_id if len(turns) == 1 else None
    emit_done(args.thread, summary.status, answers, args.mode, run_id, summary, turns)


def emit_error(msg: str, mode: OutputMode, detail=None) -> None:
    if mode == OutputMode.JSON:
        record = {"type": "error", "message": msg}
        if detail is not None:
            record["error"] = detail
        print(json.dumps(record, ensure_ascii=False), flush=True)
    print("ERROR: {}".format(msg), file=sys.stderr, flush=True)


def _print_interactive_prompt(record: dict[str, Any], mode: OutputMode) -> None:
    """Emit a human-readable HIL prompt to stderr alongside INTERACTIVE_EVENT."""
    if mode == OutputMode.JSON:
        return
    title = record.get("title") or ""
    message = record.get("message") or ""
    options = record.get("options") or []
    lines = ["Interaction pending: the STAROps Agent is waiting for input."]
    if title:
        lines.append("Title: {}".format(title))
    if message:
        lines.append("Message: {}".format(message))
    if options:
        lines.append("Options:")
        for idx, opt in enumerate(options, 1):
            if isinstance(opt, dict):
                label = opt.get("label") or opt.get("value") or ""
                value = opt.get("value") or label
                lines.append("  {}. {} (value: {})".format(idx, label, value))
            elif isinstance(opt, str):
                lines.append("  {}. {}".format(idx, opt))
    if record.get("call_id"):
        lines.append("Target call_id: {}".format(record["call_id"]))
    lines.append("Respond with: run_starops.sh interact --thread <id> --call-id <current-call-id> --decision <value-or-index>")
    for line in lines:
        print(redact(line), file=sys.stderr, flush=True)


MAPPING = {
    "workspace": "STAROPS_AGENT_WORKSPACE", "project": "STAROPS_AGENT_PROJECT",
    "employeeId": "STAROPS_AGENT_EMPLOYEE", "endpoint": "STAROPS_AGENT_ENDPOINT",
    "uid": "STAROPS_AGENT_UID", "cloud_site": "STAROPS_AGENT_CLOUD_SITE",
    "model": "STAROPS_AGENT_MODEL",
}


def load_config():
    path = os.path.expanduser("~/.starops/config.json")
    try:
        with open(path, encoding="utf-8") as stream:
            config = json.load(stream)
    except FileNotFoundError:
        config = {}
    if not isinstance(config, dict):
        raise ValueError("STAROps config must contain an object")
    values = {}
    for key, variable in MAPPING.items():
        # Nonempty environment values override the config file; runtime applies those overrides even when the file is absent.
        value = os.environ.get(variable)
        if value:
            values[key] = value
            continue
        value = config.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError("Invalid config field type: " + key)
        values[key] = str(value)
    return values


MODEL_MAP = {
    "qwen3.8-max": "qwen:qwen3.8-max",
    "qwen3.7-max": "qwen:qwen3.7-max",
    "qwen3.7-plus": "qwen:qwen3.7-plus",
    "qwen3.7-flash": "qwen:qwen3.7-flash",
    "glm-5.2": "glm:glm-5.2",
    "deepseek-pro": "deepseek:deepseek-v4-pro",
    "deepseek-flash": "deepseek:deepseek-v4-flash",
}

# Allowed characters: keeps model strings JSON- and shell-safe.
PROVIDER_RE = re.compile(r"^[a-z0-9_-]+$")
MODEL_ID_RE = re.compile(r"^[a-zA-Z0-9_.:-]+$")


def resolve_model(raw: Optional[str]) -> str:
    """Return resolved provider:modelId, or empty string if raw is empty."""
    if raw is None:
        return ""
    raw = raw.strip()
    if raw == "":
        return ""

    # Direct provider:modelId format.
    if ":" in raw:
        provider, _, model_id = raw.partition(":")
        if not provider or not model_id:
            raise ValueError(
                f"Invalid STAROPS_AGENT_MODEL='{raw}'. "
                "Format: 'provider:modelId' or a known short name."
            )
        _validate(provider, model_id, raw)
        return f"{provider}:{model_id}"

    # Short-name lookup.
    resolved = MODEL_MAP.get(raw)
    if resolved is None:
        raise ValueError(
            f"Unknown model short name '{raw}'. "
            f"Use a 'provider:modelId' string (e.g. 'qwen:qwen3.8-max') "
            f"or one of the supported short names: {', '.join(sorted(MODEL_MAP))}"
        )
    return resolved


def _validate(provider: str, model_id: str, raw: str) -> None:
    """Validate provider/modelId character sets."""
    if not PROVIDER_RE.match(provider):
        raise ValueError(
            f"Invalid provider '{provider}' in STAROPS_AGENT_MODEL='{raw}'. "
            "Provider must match [a-z0-9_-]."
        )
    if not MODEL_ID_RE.match(model_id):
        raise ValueError(
            f"Invalid modelId '{model_id}' in STAROPS_AGENT_MODEL='{raw}'. "
            "ModelId must match [a-zA-Z0-9_.:-]."
        )


MANIFEST_PATH = Path(__file__).resolve().parents[1] / "references" / "manifest.json"
VERSION_PATTERN = re.compile(
    r"v?(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def load_skill_version():
    """Read the manifest for each invocation; never guess a fallback version."""
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Cannot read references/manifest.json: {}".format(exc)) from exc
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError("references/manifest.json must declare a version such as v2.0.0")
    return version


def build_user_agent():
    """Generate a fresh, skill-local request session for each wrapper invocation."""
    version = load_skill_version()
    session_id = secrets.token_hex(16)
    return "AlibabaCloud-Agent-Skills/alibabacloud-starops-chat/{} skill-version/{}".format(session_id, version)


class ArgumentParser(argparse.ArgumentParser):
    # Let main handle argument errors uniformly instead of letting argparse exit before error output.
    def error(self, message):
        raise ValueError(message)
    def format_help(self):
        return super().format_help().replace("usage:", "Usage:", 1)


def positive(value):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", value) or int(value) > 2147483647:
        raise argparse.ArgumentTypeError("must be a positive integer up to 2147483647")
    return int(value)


def thread_id(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value):
        raise argparse.ArgumentTypeError("must be a protocol thread ID")
    return value


def employee_identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", value):
        raise argparse.ArgumentTypeError("must be a valid employee identifier")
    return value


def arguments(argv):
    parser = ArgumentParser(description="Read-only STAROps conversations", prog="run_starops.sh")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=ArgumentParser)
    for name in ("check", "chat", "interact", "reconnect", "stop", "get-data"):
        p = sub.add_parser(name)
        if name == "check":
            continue
        p.add_argument("--thread", required=name != "chat", type=thread_id)
        p.add_argument("--employee", type=employee_identifier,
                       help="Digital Employee for this invocation; overrides STAROPS_AGENT_EMPLOYEE and config")
        p.add_argument("--mode", choices=("pipe", "cli", "json"), default="pipe")
        if name in ("chat", "interact", "reconnect"):
            p.add_argument("--timeout", type=positive, default=1800)
        if name == "chat":
            p.add_argument("--question", required=True)
            p.add_argument("--workspace")
            p.add_argument("--project")
            p.epilog = "STAROPS_AGENT_MODEL: short name or provider:modelId (optional)"
        if name == "interact":
            p.add_argument("--decision", required=True)
            p.add_argument("--call-id", help="Current HIL call_id confirmed by the user; required for affirmative decisions")
        if name == "get-data":
            p.add_argument("--max-results", type=positive, default=100)
            p.add_argument("--max-pages", type=positive, default=20)
            p.add_argument("--next-token", default="")
    args = parser.parse_args(argv)
    if args.command == "chat" and not args.question.strip():
        raise ValueError("--question must not be empty")
    if args.command == "interact" and not args.decision:
        raise ValueError("--decision is required")
    if args.command == "get-data" and (args.max_results > 100 or args.max_pages > 1000):
        raise ValueError("--max-results must be 1-100 and --max-pages 1-1000")
    return args


@dataclass
class RuntimeContext:
    # Store thread routing and business variables for recovery; Aliyun CLI still resolves credentials itself.
    endpoint: str = "starops.cn-beijing.aliyuncs.com"
    employee: str = "apsara-ops"
    cloud_site: str = "cn"
    workspace: str = ""
    project: str = ""
    uid: str = ""
    model: str = ""

    @classmethod
    def configured(cls):
        values = load_config()
        context = cls(endpoint=values.get("endpoint", cls.endpoint),
                      employee=values.get("employeeId", cls.employee),
                      cloud_site=values.get("cloud_site", cls.cloud_site),
                      workspace=values.get("workspace", ""), project=values.get("project", ""),
                      uid=values.get("uid", ""), model=values.get("model", ""))
        if context.cloud_site not in ("cn", "intl"):
            raise ValueError("cloud_site must be cn or intl")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]+", context.endpoint):
            raise ValueError("endpoint must be a hostname, optionally with a port")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]+", context.employee):
            raise ValueError("employee must be a valid identifier")
        return context


def api_error(invocation):
    try:
        error = protocol.remote_error(json.loads(invocation.stdout))
    except ValueError:
        error = None
    return error or {"code": "CliExit", "message": invocation.stderr.strip() or invocation.stdout.strip()
                     or "aliyun CLI exited with code {}".format(invocation.returncode),
                     "cli_exit": invocation.returncode}


def get_data(transport, context, common, args):
    # Reduce all available pages together so text fragments and HIL acknowledgements retain event order across pages.
    pages = []
    cursor = args.next_token
    seen = {cursor} if cursor else set()
    complete, error = True, None
    for count in range(args.max_pages):
        call = ["starops", "get-thread-data", "--name", context.employee,
                "--thread-id", args.thread, "--max-results", str(args.max_results)] + common
        if cursor:
            call += ["--next-token", cursor]
        invocation = transport.run(call + ["--read-timeout", "60", "--connect-timeout", "10"])
        if invocation.returncode:
            error, complete = api_error(invocation), False
            break
        try:
            page = json.loads(invocation.stdout)
            if not isinstance(page, dict):
                raise ValueError("expected a JSON object")
            error = protocol.remote_error(page)
            if error:
                complete = False
                break
            token = None
            for envelope in (page, page.get("data")):
                if isinstance(envelope, dict):
                    for key in ("nextToken", "NextToken", "next_token", "Next_Token"):
                        if envelope.get(key) not in (None, ""):
                            token = envelope[key]
                            break
                    if token is not None:
                        break
            if token is not None and not isinstance(token, str):
                raise ValueError("nextToken must be a string")
        except (ValueError, TypeError) as exc:
            complete, error = False, {"code": "InvalidPage", "message": str(exc)}
            break
        pages.append(page)
        # Save the next cursor even at the page limit so callers can continue reading.
        cursor = token or ""
        if not cursor:
            break
        # A repeated cursor means the server cannot advance; stop and mark partial instead of looping.
        if cursor in seen:
            complete = False
            error = {"code": "CursorNotAdvancing",
                     "message": "Repeated nextToken after {} pages; stop continuation.".format(count + 1)}
            cursor = ""  # Do not return an invalid cursor as a continuation token.
            break
        seen.add(cursor)
    else:
        if cursor:
            complete = False
            print("WARNING: output truncated at {} pages; result is partial.".format(args.max_pages), file=sys.stderr)
    if error:
        print("ERROR: history retrieval failed; result is partial.", file=sys.stderr)
    return protocol.parse_history(pages, error=error, complete=complete, next_token=cursor or None)


class Cancelled(BaseException):
    # Bypass ordinary application error handling; stack unwinding runs transport cleanup for the process group.
    def __init__(self, code):
        self.code = code


def cancel(signum, frame):
    raise Cancelled(130 if signum == signal.SIGINT else 143)


def open_thread(thread, defaults, workspace=None, project=None):
    stored = thread_store.load_context(thread) if thread is not None else None
    if stored is None:
        context = replace(defaults)
    else:
        context = replace(RuntimeContext(**stored), model=defaults.model, uid=defaults.uid)
    if (context.endpoint, context.employee, context.cloud_site) != (
            defaults.endpoint, defaults.employee, defaults.cloud_site):
        raise ValueError("Thread endpoint/employee/cloud_site differs from current configuration")
    for field, requested in (("workspace", workspace), ("project", project)):
        if requested is not None:
            if stored is not None and requested != getattr(context, field):
                raise ValueError("Thread {} conflicts with the requested value".format(field))
            setattr(context, field, requested)
    return context, stored is not None


def announce(args, context):
    emit_thread(args.thread, context.employee, args.mode, context.endpoint)
    args.announced = True


class RemoteError(ValueError):
    def __init__(self, detail):
        self.detail = redact_value(detail)
        super().__init__(json.dumps(self.detail, ensure_ascii=False))


def checked_response(response, operation):
    if response.returncode:
        raise RemoteError(api_error(response))
    data = json.loads(response.stdout)
    if not isinstance(data, dict):
        raise ValueError("Invalid {} response".format(operation))
    error = protocol.remote_error(data)
    if error:
        raise RemoteError(error)
    return data


def create_thread(transport, context, common):
    call = ["starops", "create-thread", "--name", context.employee] + common
    if context.workspace:
        call += ["--variables", "workspace=" + context.workspace]
    response = transport.run(call + ["--read-timeout", "120", "--connect-timeout", "10"], timeout=130)
    if response.stderr:
        print(redact(response.stderr.strip()), file=sys.stderr)
    data = checked_response(response, "create-thread")
    return thread_id(data.get("threadId") or data.get("id") or data.get("thread_id") or "")


def live_action(transport, args, context, common, payload=(), expected_call=None):
    action = "create" if args.command == "chat" else args.command
    call = ["starops", "create-chat", "--action", action, "--digital-employee-name", context.employee,
            "--thread-id", args.thread] + list(payload) + common
    timeout = getattr(args, "timeout", 60)
    call += ["--read-timeout", str(timeout), "--connect-timeout", "10"]
    parser = partial(protocol.parse_sse_stream, expected_call=expected_call, replay=action == "reconnect")
    result, error = transport.stream(call, parser, timeout)
    return protocol.finalize(result, args.command, error=error,
                             expected_call=expected_call if action == "interact" else None)


def send_question(transport, args, context, common, model):
    payload = protocol.question_payload(args.question, context, model)
    return live_action(transport, args, context, common, payload)


def chat(transport, args, defaults, common):
    new = args.thread is None
    context, saved = open_thread(args.thread, defaults, args.workspace, args.project)
    model = resolve_model(context.model)
    if new:
        args.thread = create_thread(transport, context, common)
        try:
            thread_store.save_context(args.thread, asdict(context))
        except OSError:
            # The service already created this thread. Return its ID even when local storage fails.
            announce(args, context)
            raise
    before = thread_store.confirmation_snapshot(args.thread, recover=True)
    announce(args, context)
    result = send_question(transport, args, context, common, model)
    if not new and not saved and result.status != "failed":
        thread_store.save_context(args.thread, asdict(context))
    return reconcile_confirmation(args.thread, context, before, result)


def reconcile_confirmation(thread, context, before, result):
    if result.status == "interactive_pending":
        saved = thread_store.update_confirmation(thread, before, result.interactive[-1], asdict(context))
        if not saved:
            # Another process changed the pending card while the request was in flight.
            return result._replace(status="partial", interactive=[], complete=False)
    elif before.pending and before.pending.get("call_id") in result.consumed_calls and result.complete and not result.error:
        thread_store.update_confirmation(thread, before, None, asdict(context))
    return result


def interact(transport, args, context, common):
    before = thread_store.confirmation_snapshot(args.thread)
    if before.pending is None:
        raise ValueError("No pending event found for thread '{}'".format(args.thread))
    response = protocol.build_ack_response(before.pending, args.decision, args.call_id)
    region = ENDPOINT_REGION_RE.match(context.endpoint)
    payload = protocol.interact_payload(response, context, region.group(1) if region else DEFAULT_REGION)
    result = live_action(transport, args, context, common, payload, response["callId"])
    return reconcile_confirmation(args.thread, context, before, result)


def reconnect(transport, args, context, common):
    before = thread_store.confirmation_snapshot(args.thread, recover=True)
    call_id = before.pending.get("call_id") if before.pending else None
    result = live_action(transport, args, context, common, expected_call=call_id)
    return reconcile_confirmation(args.thread, context, before, result)


def stop(transport, args, context, common):
    with thread_store.confirmation_lock(args.thread) as fd:
        result = live_action(transport, args, context, common)
        if result.status == "stopped":
            thread_store.finish_stop(args.thread, fd)
        return result


def check(transport, ua):
    response = transport.run(["sts", "GetCallerIdentity", "--endpoint",
                              os.environ.get("STAROPS_STS_ENDPOINT", "sts.aliyuncs.com"),
                              "--read-timeout", "60", "--connect-timeout", "10", "--user-agent", ua])
    checked_response(response, "GetCallerIdentity")
    print("All checks passed.")
    return 0


def main(argv=None):
    args = None
    argv = sys.argv[1:] if argv is None else argv
    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    try:
        args = arguments(argv)
        ua = build_user_agent()
        context = RuntimeContext.configured()
        if getattr(args, "employee", None):
            context = replace(context, employee=args.employee)
        if not shutil.which("aliyun"):
            raise ValueError("'aliyun' not found in PATH. Install Aliyun CLI >= 3.3.3")
        transport = CliTransport()
        if transport.run(["starops", "--help"], timeout=10).returncode:
            raise ValueError("starops plugin not installed. Run: aliyun plugin install --names aliyun-cli-starops")
        if args.command == "check":
            return check(transport, ua)
        common = ["--endpoint", context.endpoint, "--cli-ai-mode", "--user-agent", ua]
        if args.command == "chat":
            result = chat(transport, args, context, common)
        else:
            context, _ = open_thread(args.thread, context)
            announce(args, context)
            if args.command == "get-data":
                history = get_data(transport, context, common, args)
                emit_history(args, history)
                return protocol.exit_code(history.summary)
            if args.command == "interact":
                result = interact(transport, args, context, common)
            elif args.command == "stop":
                result = stop(transport, args, context, common)
            else:
                result = reconnect(transport, args, context, common)
        emit_done(args.thread, result.status, result.answers, args.mode, result.run_id, result)
        return protocol.exit_code(result)
    except Cancelled as exc:
        print("ERROR: {}.".format("Interrupted" if exc.code == 130 else "Terminated"), file=sys.stderr)
        return exc.code
    except (OSError, ValueError, TypeError, argparse.ArgumentTypeError) as exc:
        message = redact(str(exc))
        if getattr(args, "announced", False):
            result = protocol.StreamResult(None, [], "failed", [], False, error={"code": "LocalError", "message": message}, complete=False)
            emit_done(args.thread, result.status, [], args.mode, result=result)
        else:
            emit_error(message, getattr(args, "mode", OutputMode.PIPE), getattr(exc, "detail", None))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
