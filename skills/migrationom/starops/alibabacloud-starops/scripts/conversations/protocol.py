"""STAROps request payloads, live turn results and read-only history decoding."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import mimetypes
import os.path
import re
import uuid
from typing import Any, NamedTuple, Optional

SANDBOX_ROOT = "/home/starops"


def _business_variables(context):
    variables = {"cloud_site": context.cloud_site}
    if context.workspace:
        variables["workspace"] = context.workspace
    if context.project:
        variables["project"] = context.project
    return variables


def model_value(value):
    from ..common import models
    if models.validate(value) is None:
        raise ValueError("--model must use provider:modelId, for example qwen:qwen3.8-max")
    return value


def attachment_reference(attachments):
    """Upload attachments as a text-body reference; metadata comes from the upload records only."""
    entries = []
    for record in attachments:
        artifact_path = record["artifact_path"]
        name = os.path.basename(record["file"]) or artifact_path
        entries.append({"kind": "file", "artifactPath": artifact_path,
                        "sandboxPath": SANDBOX_ROOT + "/" + artifact_path, "name": name,
                        "mimeType": mimetypes.guess_type(name)[0] or "application/octet-stream",
                        "size": record["bytes"]})
    listing = "\n".join("- file: {}, path: {}".format(e["name"], e["sandboxPath"]) for e in entries)
    payload = json.dumps({"version": 1, "attachments": entries},
                         ensure_ascii=False, separators=(",", ":"))
    return ('Uploaded {} attachments:\n{}\n'
            '<code vibeops_object type="vibeops-upload-attachments" hidden="true">\n'
            '{}\n</code>').format(len(entries), listing, payload)


def question_body(question, context, model="", attachments=(), *, reasoning_effort=None):
    """CreateChat body fields (all body-location); submitted via the 0600 file channel."""
    from ..common import models
    selection = models.model_config(model or None, reasoning_effort)
    if attachments:
        question += "\n\n" + attachment_reference(attachments)
    messages = [{"messageId": uuid.uuid4().hex, "role": "user", "contents": [{"type": "text", "value": question}]}]
    variables = _business_variables(context)
    variables.update(language="zh", timeZone="Asia/Shanghai",
                     timeStamp=datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S"))
    if selection:
        variables["config"] = json.dumps({"model": selection, "disableThreadData": False},
                                        separators=(",", ":"))
    return {"messages": messages, "variables": variables}


def interact_body(response, context, region):
    variables = _business_variables(context)
    variables.update(userInteractive=json.dumps(response, ensure_ascii=False), region=region)
    return {"variables": variables}


class StreamResult(NamedTuple):
    # One turn, including correlated confirmation evidence.
    run_id: Optional[str]
    answers: list[str]
    status: Optional[str]
    interactive: list[dict[str, Any]]
    accepted: bool  # An interaction response was received; this does not establish task success.
    error: Optional[dict] = None
    consumed_calls: tuple[str, ...] = ()  # callIds with explicit consumption evidence, used for targeted storage cleanup.
    terminal: bool = False  # Whether stream_done was observed, not whether the process exited.
    complete: bool = True  # Complete diagnosis requires a full read and turn completion; pending confirmation and stop also depend on status.
    next_token: Optional[str] = None


def remote_error(obj):
    """Recognize API errors by structured fields, never by answer wording."""
    if not isinstance(obj, dict):
        return None
    for item in (obj, obj.get("error"), obj.get("data")):
        if not isinstance(item, dict):
            continue
        code = item.get("Code", item.get("code"))
        message = item.get("Message", item.get("message"))
        status = item.get("StatusCode", item.get("statusCode", item.get("httpStatus")))
        if isinstance(status, str) and status.isdigit():
            status = int(status)
        http_failure = isinstance(status, int) and not isinstance(status, bool) and status >= 400
        if http_failure or (isinstance(code, str) and code not in ("", "OK", "Success", "200")
                            and isinstance(message, str)):
            return {"code": code, "message": message or "Remote request failed",
                    "http_status": status,
                    "request_id": item.get("RequestId", item.get("requestId"))}
    return None


def finalize(result, action, error=None, complete=True, next_token=None, expected_call=None):
    """Resolve one outcome before any final output is written."""
    failure = result.error or error
    status = result.status or "completed"
    complete = complete and result.complete
    # Resolve explicit errors, incomplete reads, action mapping and empty answers in that order for all output modes.
    if failure:
        status = "failed"
        result = result._replace(interactive=[])
        complete = False
    elif status == "interactive_pending" and complete and action != "get-data":
        # Progress can still be returned if the transport subsequently fails.
        result = result._replace(answers=[])
    elif not complete and status not in ("failed", "interrupted"):
        status = "partial"
    # Successful stop needs no diagnostic body; other completed results require a nonempty answer.
    elif action == "stop" and status == "completed":
        status = "stopped"
    elif (expected_call and status == "completed" and not result.interactive
          and expected_call not in result.consumed_calls):
        status, complete = "partial", False
    elif status == "completed" and not any(a.strip() for a in result.answers):
        status = "no_answer"
    return result._replace(status=status, error=failure, complete=complete,
                           next_token=next_token or result.next_token)


def exit_code(result):
    if result.status == "interactive_pending":
        return 4
    return 0 if result.status in ("completed", "stopped") else 1


def _stream_envelopes(lines):
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _text_artifacts(msg):
    """Yield user-visible artifacts with valid text parts."""
    artifacts = msg.get("artifacts", [])
    for artifact in artifacts if isinstance(artifacts, list) else []:
        if not isinstance(artifact, dict):
            continue
        metadata = artifact.get("metadata")
        # An internal Result may contain only closing text; an explicitly hidden artifact must not replace the user report.
        if isinstance(metadata, dict) and metadata.get("vibeops_send_to_user") is False:
            continue
        parts = artifact.get("parts")
        if isinstance(parts, list) and any(
                isinstance(part, dict) and part.get("kind") == "text"
                and isinstance(part.get("text"), str) and part["text"].strip()
                for part in parts):
            yield artifact


def _extract_texts(msg: dict[str, Any]) -> tuple[list[str], list[str]]:
    chunks: list[str] = []
    artifacts_out: list[str] = []

    contents = msg.get("contents", [])
    if isinstance(contents, list):
        for c in contents:
            if isinstance(c, dict) and c.get("type") == "text":
                value = c.get("value", "")
                if isinstance(value, str) and value:
                    chunks.append(value)

    for art in _text_artifacts(msg):
        for part in art["parts"]:
            if isinstance(part, dict) and part.get("kind") == "text":
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    artifacts_out.append(text.strip())

    # Older employees returned the final report inside this tool instead of an artifact.
    tools = msg.get("tools")
    for tool in tools if isinstance(tools, list) else ():
        if isinstance(tool, dict) and (tool.get("name") or tool.get("id")) == "generate_diagnosis_report":
            artifacts_out.extend(_report_text(tool.get("contents")))

    return chunks, artifacts_out


def _report_text(parts):
    for part in parts if isinstance(parts, list) else ():
        if isinstance(part, str) and part.strip():
            yield part.strip()
        elif isinstance(part, dict):
            for key in ("text", "value", "content", "delta", "answer", "message"):
                value = part.get(key)
                if isinstance(value, str) and value.strip():
                    yield value.strip()
            for key in ("contents", "items", "data"):
                child = part.get(key)
                yield from _report_text([child] if isinstance(child, dict) else child)


def _find_hil_call_id(msg: dict[str, Any], payload: dict[str, Any], data: dict[str, Any]) -> str:
    """Return the best available callId, preferring the message-level :hil: id."""
    candidates = [
        msg.get("callId", ""),
        payload.get("callId", ""),
        data.get("callId", ""),
    ]
    for c in candidates:
        if isinstance(c, str) and ":hil:" in c:
            return c
    for c in candidates:
        if isinstance(c, str) and c:
            return c
    return ""


def build_interactive_record(msg: dict[str, Any], payload: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Build a HITL record for user_ack events. Uses message-level callId (critical for routing)."""
    detail = payload.get("userAck") if isinstance(payload.get("userAck"), dict) else {}

    options = detail.get("options")
    if not isinstance(options, list):
        options = payload.get("options")
    if not isinstance(options, list):
        options = []

    source = detail.get("source")
    if not isinstance(source, dict):
        source = {}

    modified_data = detail.get("data")
    if not isinstance(modified_data, dict):
        modified_data = {}

    return {
        "call_id": _find_hil_call_id(msg, payload, data),
        "type": payload.get("type", ""),
        "source": source,
        "data": modified_data,
        "options": options,
        "title": detail.get("title") or payload.get("title") or "",
        "message": detail.get("message") or payload.get("message") or "",
    }


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


class _MessageAnswers:
    """Combine message snapshots/deltas and keep artifacts alongside their text."""

    def __init__(self):
        self.records = {}

    def add(self, msg, sequence, chunks, artifacts):
        # trace/request identifies a turn and message/call identifies a message; role keeps system and assistant content separate.
        # Without a correlatable ID, preserve input order rather than merge or overwrite unrelated answers.
        scope = msg.get("traceId") or msg.get("requestId")
        identity = msg.get("messageId") or msg.get("callId") or ("message", sequence)
        key = (scope, identity, msg.get("role"))
        # is_final describes the artifact only; without a replacement relationship, keep other text from the same turn.
        previous = self.records.get(key, {"chunks": [], "artifacts": [], "seen": set()})
        timestamp = msg.get("timestamp")
        if timestamp is not None:
            # Deduplicate by timestamp and complete event to handle overlapping pages while preserving distinct equal-text fragments.
            # Local batch boundaries and outer envelopes may change on replay and must not determine remote event identity.
            remote_message = {k: v for k, v in msg.items() if not k.startswith("_starops_")}
            event_key = (str(timestamp), json.dumps(remote_message, sort_keys=True, ensure_ascii=False))
            if event_key in previous["seen"]:
                return
            previous["seen"].add(event_key)
        if artifacts:
            previous["artifacts"] = _dedupe(previous["artifacts"] + artifacts)
        contents = msg.get("contents", [])
        texts = [c for c in contents if isinstance(c, dict) and c.get("type") == "text"] if isinstance(contents, list) else []
        if texts:
            append = any(c.get("append") is True for c in texts)
            # append=True is incremental; an explicit text snapshot replaces that message body, while artifacts do not.
            previous["chunks"] = previous["chunks"] + chunks if append else chunks
        self.records[key] = previous

    def answers(self):
        return [answer for record in self.records.values()
                for answer in _dedupe(["".join(record["chunks"])] + record["artifacts"])
                if answer]


class EventState:
    # Reduce protocol events only; the caller handles persistence, transport errors and the final exit code.
    def __init__(self, expected_call=None):
        self.expected_call = expected_call
        self.status = None
        self.pending = None
        # accepted means an interaction response was observed; it does not establish diagnostic success.
        self.accepted = False
        self.terminal = False
        self.finished = False
        self.consumed = set()
        self.unsupported_interactive = False

    @staticmethod
    def call_id(event, message):
        payload = event.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        # An ACK message.callId may identify the response message itself; payload.callId identifies the acknowledged HIL.
        # Other events still prefer the message ID; also support older ACKs without payload.callId.
        if event.get("type") == "interactive_response":
            candidates = (payload.get("callId"), message.get("callId"))
        else:
            candidates = (message.get("callId"), payload.get("callId"))
        for value in candidates:
            if isinstance(value, str) and value:
                return value
        return ""

    def matches_pending(self, call):
        # Correlate only by the full routing ID; a sole pending entry or shared prefix does not identify the response target.
        return bool(self.pending and call and call == self.pending.get("call_id"))

    def apply(self, event, message):
        kind = event.get("type")
        payload = event.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        call = self.call_id(event, message)
        if kind == "interactive" and payload.get("type") == "user_ack":
            record = build_interactive_record(message, payload, message.get("_starops_envelope") or message)
            if record["call_id"] not in self.consumed:
                self.pending = record
        elif kind == "interactive":
            self.unsupported_interactive = True
        elif kind == "interactive_response":
            if call:
                self.consumed.add(call)
                self.accepted = True
                if self.matches_pending(call):
                    self.pending = None
        elif kind == "cancel":
            if not self.finished:
                self.status = "interrupted"
                self.pending = None
        elif kind == "task_finished":
            if self.status == "interrupted":
                return
            # Completion of an unrelated call cannot end the current HIL; only matching calls update its result state.
            if self.expected_call and self.expected_call == call:
                self.consumed.add(call)
            if self.pending and not self.matches_pending(call):
                return
            self.finished = True
            success = payload.get("success")
            self.status = "completed" if success is True else "failed"
            if self.pending and self.matches_pending(call):
                self.consumed.add(self.pending["call_id"])
                self.pending = None
        elif kind == "stream_done":
            # Stream completion does not override task_finished failure or automatically clear pending confirmation.
            self.terminal = True
            # Closing the transport is not evidence that the diagnostic task succeeded.


NEGATIVE_DECISIONS = frozenset(("no", "cancel", "skip", "reject", "deny"))


def validate_ack(record, response, expected_call_id=None):
    """Require affirmative decisions to identify the user-confirmed pending call."""
    current = record.get("call_id")
    if expected_call_id is not None and expected_call_id != current:
        raise ValueError("HIL call_id changed; inspect the current operation before responding")
    if response["decision"].lower() not in NEGATIVE_DECISIONS and not expected_call_id:
        raise ValueError("Affirmative HIL decisions require --call-id for the user-confirmed operation")
    # call_id binds the confirmation target, not read-only permission; names, readOnly flags and display text do not classify access.
    # Server-side employee permissions restrict scope; the user must confirm the operation, and the client does not verify that prerequisite.


def _require_call_id(record: dict[str, Any]) -> str:
    """Require a nonempty message-level HIL routing ID before serialization."""
    value = record.get("call_id")
    call_id = value.strip() if isinstance(value, str) else ""
    if not call_id:
        raise ValueError("Interactive record has no 'call_id'. Cannot route response.")
    # Route using the message-level HIL ID; a base callId or missing route cannot identify the server suspension point.
    prefix, separator, route = call_id.partition(":hil:")
    if not separator or not prefix or not route:
        raise ValueError("call_id requires a nonempty ':hil:' routing suffix.")
    return call_id


def option_values(record: dict[str, Any]) -> list[str]:
    """Return the legal decision values declared by the event's options."""
    values: list[str] = []
    options = record.get("options")
    if not isinstance(options, list):
        # Guard against malformed inputs (e.g. a bare string): without this,
        # `for o in "nope"` would iterate characters and produce ["n","o","p","e"].
        return values
    for o in options:
        if isinstance(o, dict):
            v = o.get("value")
            if isinstance(v, str) and v:
                values.append(v)
            else:
                return []
        elif isinstance(o, str) and o:
            values.append(o)
        else:
            return []
    return values


def resolve_decision(record: dict[str, Any], decision: str) -> str:
    """Validate decision against the event's options. Supports 1-based index."""
    values = option_values(record)
    if not values:
        raise ValueError("Interactive record has no valid option values.")
    # A number may be a declared option value; match the exact value before interpreting it as a 1-based index.
    if decision in values:
        return decision
    if re.fullmatch(r"[1-9]\d*", decision):
        idx = int(decision) - 1
        if idx < len(values):
            return values[idx]
    raise ValueError("Decision '{}' is not one of the option values {}.".format(decision, values))


def build_ack_response(record: dict[str, Any], decision: str, expected_call_id=None) -> dict[str, Any]:
    """Build userInteractive payload for user_ack events."""
    for field in ("source", "data"):
        if record.get(field) is not None and not isinstance(record[field], dict):
            raise ValueError("Interactive '{}' must be an object.".format(field))
    response = {
        "callId": _require_call_id(record),
        "source": record.get("source") or {},
        "decision": resolve_decision(record, decision),
        "modifiedData": record.get("data") or {},
    }
    validate_ack(record, response, expected_call_id)
    return response


class _Turn:
    """Accumulate messages for one run, across stream batches or history pages."""

    def __init__(self, run_id=None, expected_call=None):
        self.run_id = run_id
        self.text = _MessageAnswers()
        self.state = EventState(expected_call)
        self.count = 0

    def observe(self, message):
        self.count += 1
        if message.get("role") in ("assistant", "system"):
            chunks, artifacts = _extract_texts(message)
            self.text.add(message, self.count, chunks, artifacts)
        events = message.get("events")
        for event in events if isinstance(events, list) else ():
            if isinstance(event, dict):
                self.state.apply(event, message)

    def result(self, live, error=None):
        state = self.state
        if state.unsupported_interactive:
            error = error or {"code": "UnsupportedInteractiveType",
                              "message": "This interactive event is not supported; respond in the STAROps console. No decision was sent."}
        pending = [state.pending] if state.pending else []
        complete = state.status != "interrupted" and (
            bool(pending) or (state.finished and (state.terminal or not live)))
        status = "interactive_pending" if pending else state.status
        return StreamResult(self.run_id, self.text.answers(), status or ("interrupted" if live and not state.terminal else "partial"),
                            pending, state.accepted, error, tuple(state.consumed), state.terminal, complete)


def decoded_messages(envelope):
    for message in envelope.get("messages", []):
        if isinstance(message, dict):
            yield dict(message, _starops_envelope=envelope,
                       traceId=message.get("traceId") or message.get("requestId")
                       or envelope.get("traceId") or envelope.get("requestId"))


def parse_sse_stream(lines, expected_call=None, *, replay=False, on_progress=None):
    turn = _Turn(expected_call=expected_call)
    error = None
    try:
        for event in _stream_envelopes(lines):
            error = remote_error(event)
            if error:
                break
            envelope = event.get("data")
            if not isinstance(envelope, dict) or not isinstance(envelope.get("messages"), list):
                continue
            for message in decoded_messages(envelope):
                if not turn.run_id:
                    turn.run_id = message.get("traceId") or message.get("callId")
                turn.observe(message)
            if on_progress:
                on_progress({"messages": turn.count, "has_text": bool(turn.text.answers()),
                             "waiting": bool(turn.state.pending), "terminal": turn.state.terminal})
            if turn.state.terminal or turn.state.unsupported_interactive or (turn.state.pending and not replay):
                break
    except TimeoutError as exc:
        error = {"code": "Timeout", "message": str(exc)}
    # Reconnect replays the original card before its receipt. A truncated replay
    # cannot establish that the last card we saw still needs a decision.
    if replay and not turn.state.terminal:
        turn.state.pending = None
    return turn.result(live=True, error=error)


@dataclass
class HistoryResult:
    turns: list[StreamResult]
    summary: StreamResult


def _history_messages(page):
    data = page.get("data")
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                if isinstance(item.get("messages"), list):
                    yield from decoded_messages(item)
                else:
                    yield item
        return
    data = data if isinstance(data, dict) else {}
    for envelope in (data, page, page.get("thread"), data.get("thread"), data.get("data")):
        if isinstance(envelope, dict) and isinstance(envelope.get("messages"), list):
            yield from decoded_messages(envelope)
            return


def parse_history(pages, error=None, complete=True, next_token=None):
    # Preserve first-seen turn order when later pages replay an older message.
    turns = {}
    turn_ids = {}
    current = None
    for page in pages:
        for message in _history_messages(page):
            run_id = message.get("traceId") or message.get("requestId")
            if run_id:
                current = run_id
            elif current is None or (message.get("role") == "user" and _extract_texts(message)[0]):
                current = ("unidentified", len(turns))
            if current not in turns:
                turns[current] = _Turn(run_id)
            turn = turns[current]
            turn.observe(message)
            turn_id = message.get("turnId")
            if turn_id:
                if any(event.get("type") == "cancel" for event in message.get("events", [])
                       if isinstance(event, dict)):
                    target = turn_ids.get(turn_id)
                    if target is not None and target is not turn:
                        target.state.apply({"type": "cancel"}, message)
                elif message.get("role") == "assistant":
                    turn_ids[turn_id] = turn
    # Receipts can arrive in a different run from the card they consume.
    # Full call IDs correlate them; a shared prefix never does.
    consumed = set().union(*(turn.state.consumed for turn in turns.values()))
    for turn in turns.values():
        if turn.state.pending and turn.state.pending["call_id"] in consumed:
            turn.state.pending = None
    records = [finalize(turn.result(live=False), "get-data") for turn in turns.values()]
    latest = records[-1] if records else StreamResult(None, [], "partial", [], False, complete=False)
    latest = latest._replace(consumed_calls=tuple(sorted(consumed)))
    summary = finalize(latest, "get-data", error=error, complete=complete, next_token=next_token)
    return HistoryResult(records, summary)
