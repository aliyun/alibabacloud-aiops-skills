"""Conversation actions: chat, history, reconnect, interact, stop.

Reuses the verified Chat stream protocol and transport. Local Ctrl+C only ends
this process; an explicit stop is the only path that calls the cloud stop action.
"""
from dataclasses import asdict, dataclass, replace
from functools import partial
import json
import time
from ..common.inputs import (FlagValueError, no_value_flag, option_value, read_option,
                           positive_seconds)
import re
import signal
import sys

from . import DEFAULT_EMPLOYEE, protocol, thread_store, uploads
from .cli_transport import CliTransport
from ..common import credentials, models, output, scope
from ..common.execute import user_agent
from ..common.metadata import ConditionRequired
from ..common.request_bodies import request_body

DEFAULT_REGION = "cn-beijing"
ENDPOINT_REGION_RE = re.compile(r"^starops\.([a-z0-9-]+)\.aliyuncs\.com$")
STAROPS_CONSOLE_CHAT_URL = "https://starops.console.aliyun.com/chat"


def redact(text):
    return output.redact_text(text)


def redact_value(value):
    _, secrets = credentials._sensitive_fields({"sensitive_paths": []}, value)
    return output.redact_value(value, secrets)


@dataclass
class RuntimeContext:
    endpoint: str = "starops." + DEFAULT_REGION + ".aliyuncs.com"
    employee: str = ""
    cloud_site: str = "cn"
    workspace: str = ""
    project: str = ""
    profile: str = ""


def endpoint_for(region):
    if not re.fullmatch(r"[a-z0-9-]+", region or ""):
        raise ValueError("region must be a region ID such as cn-beijing")
    return "starops.{}.aliyuncs.com".format(region)


def build_starops_url(thread_id, employee_name, endpoint=""):
    from urllib.parse import urlencode
    match = ENDPOINT_REGION_RE.match(endpoint or "")
    region = match.group(1) if match else DEFAULT_REGION
    params = {"threadId": thread_id, "assistantId": employee_name, "staropsClusterRegion": region}
    return "{}?{}".format(STAROPS_CONSOLE_CHAT_URL, urlencode(params))


def emit_thread(thread_id, employee_name, json_mode, endpoint=""):
    starops_url = build_starops_url(thread_id, employee_name, endpoint)
    if json_mode:
        print(json.dumps({"type": "thread", "thread_id": thread_id, "starops_url": starops_url},
                         ensure_ascii=False), flush=True)
    else:
        print("THREAD: {}".format(thread_id), flush=True)
        print("STAROPS_URL: {}".format(starops_url), flush=True)


def emit_done(thread_id, status, answers, json_mode, run_id=None, result=None, turns=None,
              requested_model=None, scope_info=None):
    _, secrets = credentials._sensitive_fields({"sensitive_paths": []}, {
        "answers": answers, "interactive": result.interactive if result else [],
        "error": result.error if result else None, "turns": turns})
    answers = [output.redact_text(answer, secrets) for answer in answers]
    metadata = {
        "status": status, "has_answer": any(a.strip() for a in answers),
        "complete": result.complete if result else True,
        "next_token": result.next_token if result else None,
        "error": result.error if result else None,
    }
    if turns is not None:
        metadata["turns"] = turns
    if requested_model:
        metadata["requested_model"] = requested_model
    if scope_info:
        metadata["scope"] = scope_info
    metadata = output.redact_value(metadata, secrets)
    cards = output.redact_value(result.interactive, secrets) if result and status == "interactive_pending" else []
    if json_mode:
        print(json.dumps(dict(metadata, type="done", thread_id=thread_id,
                              answers=answers, run_id=run_id), ensure_ascii=False), flush=True)
        if cards:
            print("INTERACTIVE_EVENT: {}".format(json.dumps(cards[-1], ensure_ascii=False)),
                  file=sys.stderr, flush=True)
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
    if status and status != "completed":
        print("STATUS: {}".format(status), flush=True)
    print("RESULT_JSON: {}".format(json.dumps(metadata, ensure_ascii=False)), flush=True)
    print("ANSWER_BYTES: {}".format(len(text.encode("utf-8"))), flush=True)
    print("=== STAROPS ANSWER BEGIN ===", flush=True)
    print(text, flush=True)
    print("=== STAROPS ANSWER END ===", flush=True)
    for record in cards:
        print("INTERACTIVE_EVENT: {}".format(json.dumps(record, ensure_ascii=False)),
              file=sys.stderr, flush=True)
    if cards:
        _print_interactive_prompt(cards[-1])
    if metadata["error"]:
        print("ERROR: {}".format(json.dumps(metadata["error"], ensure_ascii=False)),
              file=sys.stderr, flush=True)


def _print_interactive_prompt(record):
    lines = ["Interaction pending: the STAROps Agent is waiting for input."]
    for key in ("title", "message"):
        if record.get(key):
            lines.append("{}: {}".format(key.capitalize(), record[key]))
    options = record.get("options") or []
    if options:
        lines.append("Options:")
        for index, option in enumerate(options, 1):
            if isinstance(option, dict):
                label = option.get("label") or option.get("value") or ""
                value = option.get("value") or label
                lines.append("  {}. {} (value: {})".format(index, label, value))
            elif isinstance(option, str):
                lines.append("  {}. {}".format(index, option))
    if record.get("call_id"):
        lines.append("Target call_id: {}".format(record["call_id"]))
    lines.append("Respond with: python3 scripts/starops.py conversations interact "
                 "--thread <id> --call-id <current-call-id> --decision <value-or-index>")
    for line in lines:
        print(redact(line), file=sys.stderr, flush=True)


def emit_error(message, json_mode, detail=None, command=None, condition=None):
    if json_mode:
        record = {"type": "error", "status": "condition_required" if condition else "failed",
                  "command": command, "message": message,
                  "error": {"kind": "condition" if condition else "input_error", "message": message}}
        if condition:
            record["condition"] = condition
            record["error"]["condition"] = condition
        if detail is not None:
            record["error"] = detail
        print(json.dumps(record, ensure_ascii=False), flush=True)
    print("ERROR: {}".format(message), file=sys.stderr, flush=True)


def emit_history(thread, history, json_mode, scope_info=None):
    turns = [{"run_id": turn.run_id, "answers": turn.answers, "status": turn.status}
             for turn in history.turns]
    if json_mode or len(turns) <= 1:
        answers = [answer for turn in history.turns for answer in turn.answers]
    else:
        answers = ["[{}] {}".format(turn.run_id or index, "\n".join(turn.answers))
                   for index, turn in enumerate(history.turns, 1) if turn.answers]
    summary = history.summary
    run_id = summary.run_id if len(turns) == 1 else None
    emit_done(thread, summary.status, answers, json_mode, run_id, summary, turns, scope_info=scope_info)


class Cancelled(BaseException):
    def __init__(self, code):
        self.code = code


def cancel(signum, frame):
    raise Cancelled(130 if signum == signal.SIGINT else 143)


class RemoteError(ValueError):
    def __init__(self, detail):
        self.detail = redact_value(detail)
        super().__init__(json.dumps(self.detail, ensure_ascii=False))


def api_error(invocation):
    try:
        error = protocol.remote_error(json.loads(invocation.stdout))
    except ValueError:
        error = None
    return error or {"code": "CliExit",
                     "message": invocation.stderr.strip() or invocation.stdout.strip()
                     or "aliyun CLI exited with code {}".format(invocation.returncode),
                     "cli_exit": invocation.returncode}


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


def thread_id_value(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value or ""):
        raise ValueError("invalid thread ID")
    return value


def employee_value(value):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", value or ""):
        raise ValueError("invalid employee identifier")
    return value


def parse_args(tokens, *, require_question=True):
    if not tokens:
        raise ValueError("conversation action required: chat, upload, history, reconnect, interact, stop")
    action, rest = tokens[0], tokens[1:]
    if action not in ("chat", "upload", "history", "reconnect", "interact", "stop"):
        raise ValueError("unknown conversation action: " + action)
    args = {"action": action, "json": False, "thread": None, "employee": None,
            "profile": None, "region": None, "timeout": None, "question": None,
            "workspace": None, "project": None, "decision": None, "call_id": None,
            "max_results": None, "max_pages": None, "next_token": "",
            "model": None, "reasoning_effort": None, "files": [], "artifact_path": None, "scope": None}
    valued = {"--thread": "thread", "--employee": "employee", "--profile": "profile",
              "--region": "region", "--timeout": "timeout", "--question": "question",
              "--workspace": "workspace", "--project": "project", "--decision": "decision",
              "--call-id": "call_id", "--max-results": "max_results",
              "--max-pages": "max_pages", "--next-token": "next_token",
              "--model": "model", "--reasoning-effort": "reasoning_effort",
              "--file": "files", "--artifact-path": "artifact_path"}
    index = 0
    while index < len(rest):
        token = rest[index]
        head, separator, inline = token.partition("=")
        if head == "--json":
            no_value_flag(head, separator)
            args["json"] = True
            index += 1
            continue
        if head in ("--help", "-h"):
            no_value_flag(head, separator)
            args["help"] = True
            index += 1
            continue
        if head not in valued:
            raise ValueError("unknown conversation option: " + head)
        head, value, next_index = read_option(rest, index, allow_blank=(head == "--region"))
        index = next_index - 1
        key = valued[head]
        if key == "files":
            args[key].append(value)
            index += 1
            continue
        if args.get(key) not in (None, "") and args[key] != value and key != "next_token":
            raise ValueError("conflicting values for " + head)
        args[key] = value
        index += 1
    if args.get("help"):
        return args
    if args["model"] is not None or args["reasoning_effort"] is not None:
        if action != "chat":
            raise ValueError("--model/--reasoning-effort are only supported by chat")
        models.validate(args["model"], args["reasoning_effort"])
    if args["files"] or args["artifact_path"]:
        if action not in ("chat", "upload"):
            raise ValueError("--file/--artifact-path are only supported by chat and upload")
        if not args["files"]:
            raise ValueError("--artifact-path requires --file")
        args["artifact_path"] = uploads.upload_directory(args["artifact_path"])
    if action == "upload" and not args["files"]:
        raise ValueError("upload requires at least one --file")
    if action == "upload" and args["question"]:
        raise ValueError("upload does not accept --question; use chat --file for a question with files")
    if action == "chat":
        if require_question and (not args["question"] or not args["question"].strip()):
            raise ValueError("--question is required and must not be empty")
        if args["thread"]:
            args["thread"] = thread_id_value(args["thread"])
    elif action != "upload" or args["thread"]:
        args["thread"] = thread_id_value(args["thread"])
    if action == "interact" and not args["decision"]:
        raise ValueError("--decision is required")
    for field in ("profile", "region"):
        if args[field] is not None:
            option_value(args[field], "--" + field, allow_blank=(field == "region"))
    args["timeout"] = (positive_seconds(args["timeout"]) if args["timeout"] is not None
                         else (120 if action == "upload" else 1800))
    args["max_results"] = int(args["max_results"]) if args["max_results"] is not None else 100
    args["max_pages"] = int(args["max_pages"]) if args["max_pages"] is not None else 20
    if not 1 <= args["max_results"] <= 100 or not 1 <= args["max_pages"] <= 1000:
        raise ValueError("--max-results must be 1-100 and --max-pages 1-1000")
    if args["employee"]:
        args["employee"] = employee_value(args["employee"])
    return args


HELP_TEXT = """Usage: python3 scripts/starops.py conversations <action> [options]
Actions:
  chat       --question Q [--thread T] [--employee E] [--workspace W] [--project P]
             [--model provider:modelId] [--reasoning-effort VALUE] [--file F ...] [--artifact-path upload/DIR/]
             New threads use the default employee (apsara-ops) when --employee is omitted; pass
             --employee to override. An explicit invalid/empty employee is rejected. Continuations
             reuse the saved employee/account/region and reject conflicts.
             Model applies to this turn only; server chooses if omitted. Uses the bundled registry.
             Reasoning effort requires --model; omitted effort is not sent (server model default).
             List models locally: conversations list-models [--json]; no account needed.
  upload     --file F [--file F ...] [--artifact-path upload/DIR/]
             New/unknown threads use the default employee when --employee is omitted; known threads reuse saved account/region.
             Streams using STAROps OSS credentials; returns paths, never credentials.
  history    --thread T [--employee E] [--max-results N] [--max-pages N] [--next-token TOK]
             Unsaved threads use the default employee when --employee is omitted; pass --employee to override.
  reconnect  --thread T     Restore live output/current pending cards
  interact   --thread T --decision D [--call-id ID]
             User confirmation must bind current call-id; old cards cannot be reused.
  stop       --thread T     Explicit cloud stop; local Ctrl+C does not stop cloud execution
Shared: [--employee E] [--profile P] [--region R] [--timeout S] [--json]
Unknown scope uses defaults and reports actual values/sources; see references/common/scope.md.
An omitted employee defaults to the digital employee apsara-ops; this is a default target, not a
permission grant. Known threads retain their saved employee and reject any conflict.
Known threads retain context and reject conflicts. Missing context profile requires explicit input;
defaults must not reroute existing threads.
Stream timeout: 1800 seconds by default; --timeout overrides. Pipe retains THREAD/RESULT_JSON/ANSWER_BYTES.
--json emits upload/thread/progress/done events; progress has counts/wait state only, no raw answers/tools.
Standalone upload: 120 seconds per file. chat upload and stream waits each use timeout (default 1800).
Uploads enforce server maxSize/expiry; partial/unknown results do not auto-retry or delete files.
interact restores missing cards from full history; free-text cards remain unsupported.
Text/confirmation use temporary 0600 --body-file files, never arguments; completion/error/Ctrl+C cleans them.
Exit codes: 0 completed/stopped, 1 failed/interrupted/partial/no answer/general input error, 2 value supplied to a valueless switch,
4 pending confirmation, 5 unmet conditions, 130 local Ctrl+C, 143 local SIGTERM.
See references/common/exit-codes.md for upload mappings."""


def saved_thread_scope(context, profile_source):
    """Report the scope a known thread already carries, without touching any default file."""
    match = ENDPOINT_REGION_RE.match(context.endpoint)
    return {"profile": context.profile, "region": match.group(1) if match else "",
            "source": {"profile": profile_source, "region": scope.SAVED_THREAD}}


def resolve_context(args, stored):
    if stored is not None:
        context = RuntimeContext(**stored)
        profile_source = scope.SAVED_THREAD
        if args["employee"] and args["employee"] != context.employee:
            raise ValueError("thread employee differs from the requested employee")
        if args["region"] is not None:
            requested, _ = scope.normalize_region(args["region"])
            if endpoint_for(requested) != context.endpoint:
                raise ValueError("thread region differs from the requested region")
        if args["profile"] and context.profile and args["profile"] != context.profile:
            raise ValueError("thread profile differs from the requested profile")
        if args["profile"] and not context.profile:
            context = replace(context, profile=args["profile"])
            profile_source = scope.EXPLICIT
        for field in ("workspace", "project"):
            requested = args[field]
            if requested is not None:
                if getattr(context, field) and requested != getattr(context, field):
                    raise ValueError("thread {} conflicts with the requested value".format(field))
                context = replace(context, **{field: requested})
        if not context.profile or not ENDPOINT_REGION_RE.fullmatch(context.endpoint):
            raise ValueError("saved thread scope is incomplete; supply an explicit profile and region")
        args["scope"] = saved_thread_scope(context, profile_source)
        return context
    # A saved thread context above already won; only an unknown thread may use defaults.
    # An omitted employee falls back to the default digital employee; an explicit invalid
    # one was already rejected by parse_args, and a blank one is refused below.
    if args["employee"] is not None and not args["employee"]:
        raise ValueError("--employee must not be empty; omit it to use the default digital employee")
    employee = args["employee"] or DEFAULT_EMPLOYEE
    resolved = scope.resolve_scope(args["profile"], args["region"])
    args["profile"], args["region"] = resolved["profile"], resolved["region"]
    args["scope"] = scope.describe(resolved)
    return RuntimeContext(endpoint=endpoint_for(args["region"]),
                          employee=employee, profile=args["profile"],
                          workspace=args["workspace"] or "", project=args["project"] or "")


def common_argv(context, ua):
    option_value(context.profile, "--profile")
    argv = ["--endpoint", context.endpoint, "--cli-ai-mode", "--user-agent", ua]
    if context.profile:
        argv.extend(["--profile", context.profile])
    return argv


def create_thread(transport, context, common):
    call = ["starops", "create-thread", "--name", context.employee] + common
    if context.workspace:
        call += ["--variables", "workspace=" + context.workspace]
    response = transport.run(call + ["--read-timeout", "120", "--connect-timeout", "10"], timeout=130)
    if response.stderr:
        print(redact(response.stderr.strip()), file=sys.stderr)
    data = checked_response(response, "create-thread")
    return thread_id_value(data.get("threadId") or data.get("id") or data.get("thread_id") or "")


def progress_emitter(json_mode):
    """Publish counts only; raw answer/tool content may contain unknown secrets."""
    last = None

    def emit(progress):
        nonlocal last
        now = time.monotonic()
        if last is not None and now - last < 5 and not progress["terminal"] and not progress["waiting"]:
            return
        last = now
        event = dict(progress, type="progress")
        text = json.dumps(event, ensure_ascii=False)
        if json_mode:
            print(text, flush=True)
        else:
            print("PROGRESS_JSON: " + text, file=sys.stderr, flush=True)
    return emit


def live_action(transport, args, context, common, payload=None, expected_call=None):
    action = "create" if args["action"] == "chat" else args["action"]
    # CreateChat body fields (messages/variables/confirmation data) never go through argv.
    body = {"action": action, "digitalEmployeeName": context.employee, "threadId": args["thread"]}
    if payload:
        body.update(payload)
    timeout = args["timeout"] if args["action"] in ("chat", "reconnect", "interact") else 60
    with request_body(body, "starops-chat-") as path:
        call = ["starops", "create-chat", "--body-file", path] + common + \
            ["--read-timeout", str(timeout), "--connect-timeout", "10"]
        parser = partial(protocol.parse_sse_stream, expected_call=expected_call, replay=action == "reconnect",
                         on_progress=progress_emitter(args["json"]))
        result, error = transport.stream(call, parser, timeout)
    return protocol.finalize(result, args["action"], error=error,
                             expected_call=expected_call if action == "interact" else None)


def reconcile_confirmation(thread, context, before, result):
    # Stop holds this lock while calling the service. A finishing older stream
    # waits for its decision, then cannot publish success or a stale card.
    after = thread_store.confirmation_snapshot(thread, recover=True)
    if after.epoch != before.epoch:
        return result._replace(status="interrupted", interactive=[], complete=False)
    if result.status == "interactive_pending":
        saved = thread_store.update_confirmation(thread, before, result.interactive[-1], asdict(context))
        if not saved:
            return result._replace(status="partial", interactive=[], complete=False)
    elif before.pending and before.pending.get("call_id") in result.consumed_calls and result.complete and not result.error:
        # Another turn may have published a newer card between the snapshot and this
        # write; a rejected cleanup must not be reported as a settled completed turn.
        if not thread_store.update_confirmation(thread, before, None, asdict(context)):
            return result._replace(status="partial", complete=False)
    return result


def emit_upload(record, json_mode):
    event = output.redact_value(dict(record, type="upload"))
    text = json.dumps(event, ensure_ascii=False)
    print(text if json_mode else "UPLOAD_JSON: " + text, flush=True)


def do_upload(transport, args, context, common):
    return uploads.upload_files(transport, context, common, args["files"],
                                args["artifact_path"], args["timeout"],
                                on_result=lambda record: emit_upload(record, args["json"]))


def do_chat(transport, args, context, common):
    attachments = do_upload(transport, args, context, common) if args["files"] else []
    new = args["thread"] is None
    if new:
        args["thread"] = create_thread(transport, context, common)
        emit_thread(args["thread"], context.employee, args["json"], context.endpoint)
        try:
            thread_store.save_context(args["thread"], asdict(context))
            before = thread_store.confirmation_snapshot(args["thread"], recover=True)
        except OSError as error:
            return protocol.StreamResult(None, [], "failed", [], False, complete=False,
                                         error={"code": "local_followup_incomplete", "cloud_created": True,
                                                "thread_id": args["thread"],
                                                "message": "thread created in the cloud; local follow-up is incomplete: "
                                                           + redact(str(error)),
                                                "suggestion": "Keep the thread ID shown above; do not create a duplicate "
                                                              "or delete the thread. Fix the local state directory, then continue."})
    else:
        before = thread_store.confirmation_snapshot(args["thread"], recover=True)
        emit_thread(args["thread"], context.employee, args["json"], context.endpoint)
    payload = args.get("_payload") or protocol.question_body(
        args["question"], context, args["model"] or "", attachments,
        reasoning_effort=args.get("reasoning_effort"))
    result = live_action(transport, args, context, common, payload)
    if not new and thread_store.load_context(args["thread"]) is None and result.status != "failed":
        thread_store.save_context(args["thread"], asdict(context))
    return reconcile_confirmation(args["thread"], context, before, result)


def do_interact(transport, args, context, common):
    before = thread_store.confirmation_snapshot(args["thread"], recover=True)
    if before.pending is None:
        result = recover_confirmation(transport, args, context, common, before)
        if result.status != "interactive_pending" or not result.complete:
            if result.status in ("completed", "no_answer"):
                raise ValueError("No current pending event found in complete history; no response was sent")
            return result
        current = thread_store.confirmation_snapshot(args["thread"])
        if current.epoch != before.epoch or current.pending != result.interactive[-1]:
            raise ValueError("Pending event changed during recovery; inspect it again")
        before = current
    response = protocol.build_ack_response(before.pending, args["decision"], args["call_id"])
    region = ENDPOINT_REGION_RE.match(context.endpoint)
    payload = protocol.interact_body(response, context, region.group(1) if region else DEFAULT_REGION)
    result = live_action(transport, args, context, common, payload, response["callId"])
    return reconcile_confirmation(args["thread"], context, before, result)


def do_reconnect(transport, args, context, common):
    before = thread_store.confirmation_snapshot(args["thread"], recover=True)
    call_id = before.pending.get("call_id") if before.pending else None
    result = live_action(transport, args, context, common, expected_call=call_id)
    if not result.complete and not result.error:
        # A replay without its ending cannot prove that an old card is current.
        # Read complete history instead of republishing that card.
        return recover_confirmation(transport, args, context, common, before)
    return reconcile_confirmation(args["thread"], context, before, result)


def recover_confirmation(transport, args, context, common, before):
    history_args = dict(args, next_token="")
    history = get_data(transport, history_args, context, common)
    result = protocol.finalize(history.summary, args["action"])
    result = reconcile_confirmation(args["thread"], context, before, result)
    if result.status in ("completed", "interactive_pending") and not thread_store.load_context(args["thread"]):
        thread_store.save_context(args["thread"], asdict(context))
    return result


def do_stop(transport, args, context, common):
    with thread_store.confirmation_lock(args["thread"]) as fd:
        result = live_action(transport, args, context, common)
        if result.status == "stopped":
            thread_store.finish_stop(args["thread"], fd)
        return result


def get_data(transport, args, context, common):
    pages, cursor = [], args["next_token"]
    seen = {cursor} if cursor else set()
    complete, error = True, None
    for count in range(args["max_pages"]):
        call = ["starops", "get-thread-data", "--name", context.employee,
                "--thread-id", args["thread"], "--max-results", str(args["max_results"])] + common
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
        cursor = token or ""
        if not cursor:
            break
        if cursor in seen:
            complete = False
            error = {"code": "CursorNotAdvancing",
                     "message": "Repeated nextToken after {} pages; stop continuation.".format(count + 1)}
            cursor = ""
            break
        seen.add(cursor)
    if cursor and not error:
        complete = False
    if error:
        print("ERROR: history retrieval failed; result is partial.", file=sys.stderr)
    return protocol.parse_history(pages, error=error, complete=complete, next_token=cursor or None)


def dispatch(tokens, transport=None, *, parsed_args=None):
    """Run one conversation action; output uses the Chat framing. Returns (None, code)."""
    args = None
    previous = {}
    json_requested = bool(parsed_args and parsed_args.get("json")) or "--json" in tokens
    command = parsed_args.get("action") if parsed_args else (tokens[0] if tokens else "conversations")
    try:
        args = parsed_args if parsed_args is not None else parse_args(tokens)
        if args.get("help"):
            print(HELP_TEXT)
            return None, 0
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.getsignal(signum)
            signal.signal(signum, cancel)
        ua = user_agent()
        transport = transport if transport is not None else CliTransport()
        stored = thread_store.load_context(args["thread"]) if args["thread"] else None
        context = resolve_context(args, stored)
        common = common_argv(context, ua)
        if args["action"] == "upload":
            records = do_upload(transport, args, context, common)
            result = {"type": "done", "command": "upload", "status": "uploaded", "uploads": records}
            if args["scope"]:
                result["scope"] = args["scope"]
            text = json.dumps(result, ensure_ascii=False)
            print(text if args["json"] else "RESULT_JSON: " + text, flush=True)
            return None, 0
        if args["action"] == "chat":
            result = do_chat(transport, args, context, common)
        elif args["action"] == "history":
            emit_thread(args["thread"], context.employee, args["json"], context.endpoint)
            before = thread_store.confirmation_snapshot(args["thread"], recover=True)
            history = get_data(transport, args, context, common)
            # A partial page range cannot establish the current confirmation.
            if not args["next_token"] and history.summary.complete:
                history.summary = reconcile_confirmation(args["thread"], context, before, history.summary)
                if not stored and history.summary.status in ("completed", "interactive_pending"):
                    thread_store.save_context(args["thread"], asdict(context))
            emit_history(args["thread"], history, args["json"], args.get("scope"))
            return None, protocol.exit_code(history.summary)
        else:
            emit_thread(args["thread"], context.employee, args["json"], context.endpoint)
            if args["action"] == "interact":
                result = do_interact(transport, args, context, common)
            elif args["action"] == "stop":
                result = do_stop(transport, args, context, common)
            else:
                result = do_reconnect(transport, args, context, common)
        emit_done(args["thread"], result.status, result.answers, args["json"], result.run_id, result,
                  requested_model=args["model"], scope_info=args.get("scope"))
        return None, protocol.exit_code(result)
    except Cancelled as exc:
        print("ERROR: {}.".format("Interrupted" if exc.code == 130 else "Terminated"), file=sys.stderr)
        return None, exc.code
    except ConditionRequired as exc:
        emit_error(exc.condition, bool(args and args["json"]) or json_requested,
                   command=command, condition=exc.condition)
        return None, 5
    except uploads.UploadFailure as exc:
        failure = next(r for r in reversed(exc.records) if r.get("error"))
        # Anything uploaded or left unattempted makes the request only partly done.
        progressed = any(r["status"] in ("uploaded", "paused") for r in exc.records)
        mismatch = failure["error"].get("kind") == "content_mismatch"
        status = "partial" if progressed or mismatch else failure["status"]
        record = output.redact_value({"type": "error", "command": command, "status": status,
                                      "uploads": exc.records, "error": failure["error"]})
        text = json.dumps(record, ensure_ascii=False)
        print(text if args and args["json"] else "RESULT_JSON: " + text, flush=True)
        return None, 1
    except FlagValueError as exc:
        emit_error(str(exc), bool(args and args["json"]) or json_requested, command=command)
        return None, 2
    except (OSError, ValueError, TypeError) as exc:
        message = redact(str(exc))
        if args and args.get("thread") and args["action"] != "history":
            result = protocol.StreamResult(None, [], "failed", [], False,
                                           error={"code": "LocalError", "message": message}, complete=False)
            emit_done(args["thread"], result.status, [], args["json"], result=result)
        else:
            emit_error(message, bool(args and args["json"]) or json_requested,
                       getattr(exc, "detail", None), command=command)
        return None, 1
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)