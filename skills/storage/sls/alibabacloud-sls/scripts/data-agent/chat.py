#!/usr/bin/env python3
"""Send SLS DataAgent messages through the Aliyun CLI and return one JSON result."""
import json
import os
import signal
import sys
import time
import uuid

from _chat.cli import TOTAL_TIMEOUT, decode_json, run_cli
from _chat.inputs import (InputError, load_json_file, load_session, parse_args,
                          read_input, resolve_target, save_session)
from _chat.protocol import Reply, encode_result, error, validate_context


def _cli_error(result, phase):
    """Normalize process errors without changing the protocol reducer."""
    if result.problem:
        code, message = result.problem
        return error("outcome_unknown" if result.started else "local_rejected",
                     code, message, phase if result.started else "submit")
    if result.returncode != 0:
        # The installed plugin only offers a human SDKError formatter on stderr.
        # Do not guess a business outcome from its prose, exit code, or labels.
        return error("outcome_unknown", "CLI_EXIT", "The CLI exited without a confirmed service result.", phase)
    return None


def _finish_result(reply, failure=None):
    """Assemble one result; aborted executions retain only known location/pending.

    Stream errors enter Reply before this call so its existing error priorities
    and confirmed artifacts apply. Local rejection/exception overrides do not.
    """
    if failure is None:
        result = reply.finish()
    else:
        result = {"status": "unknown" if failure["kind"] == "outcome_unknown" else "failed",
                  "error": failure}
    if reply is not None:
        for key, value in reply.identifiers.items():
            if value and key not in result:
                result[key] = value
        if reply.pending and "interactions" not in result:
            result["interactions"] = list(reply.pending.values())
    return result


def _interrupted(signum, frame):
    # selectors may retry InterruptedError as EINTR; KeyboardInterrupt escapes it.
    raise KeyboardInterrupt("local signal")


def _write_stderr(message):
    descriptor, was_blocking = None, False
    try:
        data = (message + "\n").encode("utf-8")
        descriptor = sys.stderr.fileno()
        was_blocking = os.get_blocking(descriptor)
        if was_blocking:
            os.set_blocking(descriptor, False)
        # Optional diagnostics must not wait for a stderr pipe consumer.
        os.write(descriptor, data)
    except (OSError, ValueError, AttributeError):
        # Diagnostics and optional progress must not decide the business outcome.
        pass
    finally:
        if was_blocking:
            try:
                os.set_blocking(descriptor, True)
            except OSError:
                pass


def _thread_title(text):
    """Return a short single-line title; the service rejects thread creation with an empty body."""
    for line in text.splitlines():
        title = " ".join(line.split())
        if title:
            return title[:50]
    return "chat"


def _create_thread(target, reply, session_file, message_id, deadline, progress, title):
    """Create and record the thread; None means success, otherwise return its error."""
    if progress:
        progress("Creating thread")
    arguments = ["--title", title]
    if target.get("contextModel"):
        arguments += ["--attributes", "contextModel=" + target["contextModel"]]
    created = run_cli("create-thread", target, arguments, deadline=deadline, progress=progress,
                      on_start=lambda: save_session(session_file, target, "creating_thread", message_id))
    failure = _cli_error(created, "submit")
    if failure is not None:
        return failure
    try:
        body = decode_json(created.body)
        thread_id = body.get("threadId") if isinstance(body, dict) else None
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("missing threadId")
        target["threadId"] = thread_id
        reply.identifiers["threadId"] = thread_id
        if progress:
            display_id = thread_id[:128] + ("…" if len(thread_id) > 128 else "")
            progress(f"Thread created (threadId={display_id!r})")
        save_session(session_file, target, "thread_created", message_id)
    except (ValueError, UnicodeError):
        return error("outcome_unknown", "INVALID_THREAD_RESPONSE",
                     "Thread creation did not return a valid thread identifier.", "submit")
    return None


def _model_variables(variables, context_model):
    """Bind the default DataAgent to its Context Model through the userRule variable."""
    if context_model is None:
        return variables
    merged = dict(variables or {})
    if any(key.casefold() == "userrule" for key in merged):
        raise InputError("INVALID_VARIABLES", "userRule is managed by --context-model; do not supply it in variables.")
    merged["userRule"] = "contextModels: " + context_model
    return merged


def _chat_arguments(command, thread_id, message_id, request_input, variables=None, context_model=None):
    """Encode the validated text or interaction reply for its CLI action."""
    action = {"send": "create", "respond": "interact", "reconnect": "reconnect"}[command]
    arguments = ["--thread-id", thread_id, "--action", action]
    if command == "send":
        message = {"messageId": message_id, "role": "user",
                   "contents": [{"type": "text", "value": request_input}]}
        arguments += ["--messages", json.dumps([message], ensure_ascii=False, allow_nan=False)]
        variables = _model_variables(variables, context_model)
        if variables is not None:
            arguments += ["--variables", json.dumps(variables, ensure_ascii=False, allow_nan=False)]
    elif command == "respond":
        # The service creates the inbound message ID; never resubmit the old message.
        variables = _model_variables({"userInteractive": json.dumps(request_input, ensure_ascii=False, allow_nan=False)},
                                     context_model)
        arguments += ["--variables", json.dumps(variables, ensure_ascii=False, allow_nan=False)]
    return arguments


MAX_ARGUMENT_BYTES = 100000  # Conservative cap for one CLI argument; Linux limits a single argument to 128 KiB.


def _reject_oversized(arguments):
    """Reject requests that cannot be passed as command-line arguments, before any thread is created."""
    for argument in arguments:
        if len(argument.encode("utf-8")) > MAX_ARGUMENT_BYTES:
            raise InputError("INPUT_TOO_LARGE", "The encoded request exceeds the " + str(MAX_ARGUMENT_BYTES) +
                             "-byte command-argument limit; shorten the message or variables.")


def main(argv=None):
    if os.name != "posix":
        failure = error("local_rejected", "UNSUPPORTED_PLATFORM",
                        "chat.py requires a POSIX platform (Linux or macOS); native Windows is not supported.", "validation")
        print(json.dumps({"status": "failed", "error": failure}, ensure_ascii=False), flush=True)
        return 2
    target, reply, args = {}, None, None
    deadline = time.monotonic() + TOTAL_TIMEOUT
    message_id, may_submit = None, False
    result, failure = None, None
    previous_handler = signal.signal(signal.SIGTERM, _interrupted)
    try:
        args = parse_args(argv)
        session = load_session(args.session_file)
        context = load_json_file(args.context_file) if args.context_file else None
        target = resolve_target(args, session, context)
        _model_variables(args.variables, target.get("contextModel"))  # Reject conflicts before any submission.
        pending, request_input = [], None
        if args.command == "respond":
            pending = validate_context(context)
        elif args.command == "send":
            if context and context.get("interactions"):
                raise InputError("PENDING_INTERACTIONS", "Known pending interactions require respond, not send.")
        elif context is not None and context.get("interactions"):
            pending = validate_context(context)  # Known pending interactions need the full association check.
        if args.command == "reconnect":
            message_id = (context or {}).get("messageId", session.get("messageId"))
        elif args.command == "send":
            request_input = read_input(args, sys.stdin, deadline=deadline)
            message_id = uuid.uuid4().hex
        reply = Reply(target.get("threadId"), message_id, pending, reconnect=args.command == "reconnect", target=target,
                      expected_root=session.get("callId") if args.command == "reconnect" else None)
        # respond continues the original execution: keep its recorded location even if this call yields no root.
        saved_message_id = session.get("messageId") if args.command == "respond" else message_id
        saved_root = session.get("callId") if args.command == "respond" else reply.expected_root
        if args.command == "respond":
            # Establish the validated pending snapshot before result parsing so
            # even a local input rejection cannot silently discard known items.
            supplied = read_input(args, sys.stdin, deadline=deadline)
            request_input = encode_result(pending, supplied)
            reply.expect_response(pending[supplied["index"]], request_input)
        if args.command in ("send", "respond"):
            _reject_oversized(_chat_arguments(args.command, target.get("threadId", "thread"), message_id, request_input,
                                              args.variables, target.get("contextModel")))
        progress = _write_stderr if args.progress else None
        if "threadId" not in target:
            may_submit = True
            failure = _create_thread(target, reply, args.session_file, message_id, deadline, progress,
                                    _thread_title(request_input))
        if failure is None:
            arguments = _chat_arguments(args.command, target["threadId"], message_id, request_input, args.variables,
                                       target.get("contextModel"))
            if progress:
                progress({"send": "Sending message", "respond": "Submitting interaction result",
                          "reconnect": "Reconnecting to receive output"}[args.command])
            may_submit = True
            recorded_root = None

            def consume(record):
                nonlocal recorded_root
                reply.feed(record)
                if reply.root_id and reply.root_id != recorded_root:
                    save_session(args.session_file, target, "receiving", saved_message_id, reply.root_id)
                    recorded_root = reply.root_id

            execution = run_cli("create-chat", target, arguments, consume,
                                deadline=deadline, progress=progress,
                                on_start=lambda: save_session(args.session_file, target, "submitting", saved_message_id,
                                                              saved_root))
            failure = _cli_error(execution, "read_stream")
        if failure is not None and failure["kind"] == "outcome_unknown":
            # Preserve the first protocol error and root-conflict precedence.
            reply.unknown(failure["code"], failure["message"], failure["phase"])
            failure = None
        result = _finish_result(reply, failure)
        if failure is None:
            try:
                save_session(args.session_file, target, result["status"], saved_message_id,
                             reply.root_id or saved_root)
            except (InputError, OSError) as exc:
                # An optional location record cannot replace the established result.
                code = exc.code if isinstance(exc, InputError) else "SESSION_FILE_ERROR"
                _write_stderr("Final session record not saved (" + code + "); returned result retained.")
    except InputError as exc:
        kind = "outcome_unknown" if may_submit else "local_rejected"
        failure = error(kind, exc.code, exc.message, "execution" if may_submit else "validation")
        result = None
    except (KeyboardInterrupt, InterruptedError):
        failure = error("outcome_unknown" if may_submit else "local_rejected", "INTERRUPTED",
                        "Local execution was interrupted; this does not stop any remote turn.",
                        "read_stream" if may_submit else "validation")
        result = None
    except (OSError, ValueError, UnicodeError):
        failure = error("outcome_unknown" if may_submit else "local_rejected", "LOCAL_ERROR",
                        "A local input, encoding, or execution error prevented a confirmed result.",
                        "execution" if may_submit else "validation")
        result = None
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
    if result is None:
        result = _finish_result(reply, failure)
    try:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)
    except (BrokenPipeError, OSError):
        return 1
    if result["status"] in ("completed", "interactive"):
        return 0
    return 2 if result["error"]["kind"] == "local_rejected" else 1


if __name__ == "__main__":
    sys.exit(main())
