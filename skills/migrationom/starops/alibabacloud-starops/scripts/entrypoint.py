"""Unified entry: choose a capability group, handle common options and help.

Cloud modules are imported only when a cloud group is dispatched, so knowledge
and practices work without CLI, credentials or valid definitions.
"""
import json
from .common.inputs import (no_value_flag, positive_seconds, read_option,
                           read_small_text, reject_flag_values)
import sys

from .common import output

WRAPPER_FLAGS = ("--profile", "--region", "--json", "--timeout", "--input-file",
                 "--current-file", "--changes-file", "--credentials-file")
FORBIDDEN_FLAGS = frozenset((
    "--endpoint", "--api-version", "--user-agent", "--cli-query", "--quiet",
    "--log-level", "--pager", "--cli-output", "--cli-dry-run", "--yes", "--force",
    "--cli-input-json", "--mode", "--read-timeout", "--connect-timeout",
    "--header", "--body-file", "--cli-ai-mode"))
MAX_INPUT_BYTES = 1024 * 1024

GROUP_SUMMARY = {
    "conversations": "Conversations: create, start/continue, history, reconnect, confirmation, stop",
    "missions": "Missions: configuration, schedules, manual runs, Task records and reports",
    "resources": "Resources: employees, Skills, MCP, Satellites, extensions, machines, notifications, satellited",
    "knowledge": "Knowledge: official public material; no cloud account or preflight check",
    "practices": "Practices: public articles; no cloud account or preflight check",
    "batch": "Batch: approve a whole list, execute per object, summarize results",
    "check": "Check: read-only CLI/plugin/API version/credential preflight",
}


def top_help():
    lines = ["Usage: python3 scripts/starops.py <group> <command> [options]", "", "Groups and supporting entry points:"]
    for group, summary in GROUP_SUMMARY.items():
        lines.append("  {:<14} {}".format(group, summary))
    lines.extend(["", "Shared cloud options: --profile P --region R [--json]",
                  "  [--input-file F] [--current-file F --changes-file F] [--credentials-file F] [--timeout S]",
                  "Omitted profile resolves from ~/.starops/manage/defaults.json, then the Aliyun CLI current",
                  "profile. Region uses an explicit cn-beijing/ap-southeast-1, otherwise cn-beijing; it is never",
                  "inherited from defaults.json or the CLI. Missing profile fails; accounts are never guessed.",
                  "Every command supports --help. Start cloud workflows with check --group <G> and scope confirmation.",
                  "knowledge/practices read public material without accounts or checks."])
    return "\n".join(lines)


def display_group(group):
    return "resources notifications" if group == "notifications" else group


def group_help(group):
    from .common import catalog
    data = catalog.load(group)
    lines = ["Usage: python3 scripts/starops.py {} <command> [options]".format(display_group(group)), "",
             "Commands ({}):".format(data.get("service", "starops"))]
    for name, entry in catalog.entries(data).items():
        if entry.get("special"):
            lines.append("  {:<34} {}".format(name, entry.get("help", "Special action")))
        else:
            lines.append("  {:<34} {:<5} {}".format(name, ("read" if entry.get("kind", "read") == "read" else "write"),
                                                    entry.get("help") or "(description unavailable)"))
    if group == "resources":
        lines.extend(["", "Subgroups:",
                      "  notifications <cms-command>   CMS notifications (API 2024-03-30)",
                      "  satellited <check|install|bind|status|start|stop|restart>   Official machine client"])
    lines.extend(["", "Options: --profile P --region R [--json] [--input-file F]",
                  "  [--current-file F --changes-file F] [--credentials-file F] [--timeout S]",
                  "Business parameters retain CLI flag names; see <command> --help for values.",
                  "Before cloud operations run check --group {}; see references/common/scope.md for confirmation.".format(group)])
    return "\n".join(lines)


def read_json_file(path, label):
    text = read_small_text(path, MAX_INPUT_BYTES, label)
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        raise ValueError(label + " file must contain a JSON object") from None
    if not isinstance(data, dict):
        raise ValueError(label + " file must contain a JSON object")
    return data


def parse_wrapper(tokens):
    wrapper, remaining = {}, []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        head, separator, inline = token.partition("=")
        if head in ("--help", "-h"):
            no_value_flag(head, separator)
            wrapper["help"] = True
            index += 1
            continue
        if head == "--json":
            no_value_flag(head, separator)
            wrapper["json"] = True
            index += 1
            continue
        if head not in WRAPPER_FLAGS:
            remaining.append(token)
            index += 1
            continue
        head, value, next_index = read_option(tokens, index, allow_blank=(head == "--region"))
        index = next_index - 1
        if not value and head != "--region":
            raise ValueError("empty value for " + head)
        key = head[2:].replace("-", "_")
        if key in wrapper and wrapper[key] != value:
            raise ValueError("conflicting values for " + head)
        wrapper[key] = value
        index += 1
    return wrapper, remaining


def parse_business(tokens, schema):
    from .common import metadata
    from .common.metadata import ConditionRequired
    flags = {}
    for name, parameter in schema.items():
        flags[metadata.flag_for(parameter)] = name
    parameters = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        head, separator, inline = token.partition("=")
        if head in FORBIDDEN_FLAGS:
            raise ConditionRequired("unsupported_override:" + head)
        if head not in flags:
            raise ValueError("unknown parameter flag: " + head + " (see --help)")
        head, value, next_index = read_option(tokens, index, allow_empty=True)
        index = next_index - 1
        name = flags[head]
        typed = metadata.parse_value(value, schema[name])
        if name in parameters and parameters[name] != typed:
            raise ValueError("conflicting values for " + head)
        parameters[name] = typed
        index += 1
    return parameters


def command_help(operation, runner):
    from .common import metadata
    from .common.credentials import RESPONSE_EXPORT_COMMANDS
    from .common.execute import CURRENT_STATE_READS
    from .common.metadata import ConditionRequired
    lines = ["Usage: python3 scripts/starops.py {} {} [business options]".format(
        display_group(operation["group"]), operation["command"]),
        "Wrapper options: --profile P --region R [--json] [--input-file F] [--timeout S]"]
    if operation.get("merge_rules"):
        lines.append("Merge options: --current-file F --changes-file F [--credentials-file F]")
    if operation["group"] == "missions" and operation["command"] in ("create-mission", "update-mission"):
        lines.extend(["Model options: [--model provider:modelId] [--reasoning-effort VALUE]",
                      "Use missions list-models --json locally for models and allowed reasoning efforts.",
                      "Effort requires --model; omitted effort is not sent (server model default).",
                      "Maps to configuration.modelConfig (provider/modelId); cannot combine with a native modelConfig.",
                      "The shortcut replaces that full model-config string; other Mission fields are preserved."])
    if operation.get("sensitive_paths"):
        if operation["command"] in RESPONSE_EXPORT_COMMANDS:
            lines.append("Response credentials (private files only): " + ", ".join(operation["sensitive_paths"]))
            lines.append("This command rejects credential input and --credentials-file.")
        else:
            lines.append("Sensitive fields (credential-file input only): " + ", ".join(operation["sensitive_paths"]))
    streaming = operation["group"] == "conversations" and operation["command"] == "create-chat"
    if streaming:
        lines.extend(["Output: streamed THREAD/RESULT_JSON/ANSWER_BYTES; --json uses thread/progress/done events.",
                      "Default wait: 1800 seconds. Retain the exact thread and verify unknown outcomes before resending.",
                      "Text, variables, and confirmation data use temporary 0600 --body-file files, never process arguments.",
                      "Exit codes: 0 completed/stopped, 1 failure/interruption/no answer, 2 value supplied to a valueless switch, 4 awaiting confirmation,",
                      "5 unmet conditions, 130 local Ctrl+C, 143 local SIGTERM."])
    else:
        lines.append("Output: RESULT_JSON by default; --json emits the same object.")
        if operation["command"] == "get-artifact":
            lines.append("GetArtifact saves CLI file output to 0600 files under ~/.starops/manage/artifacts; JSON formatting/newlines may differ from originals.")
        if operation["command"] in CURRENT_STATE_READS:
            lines.append("This update reads live configuration and preserves omitted fields before submission.")
            lines.append("Read failure prevents writes; see this command's parameter help for clearing fields.")
            lines.append("--current-file/--changes-file values merge over live configuration;")
            lines.append("input files do not replace pre-reading; missing fields remain preserved.")
        if operation["command"] in ("create-artifact-upload-token", "create-ticket"):
            lines.append("Issued credentials stay in private files and are never printed.")
        lines.append("Query results are redacted; returned credentials are saved privately under")
        lines.append("~/.starops/manage/credentials. Results expose file paths only.")
        lines.append("Exit codes: 0 success, 2 failure/input error, 4 unknown write, 5 unmet conditions. See references/common/exit-codes.md.")
    try:
        schema = metadata.parameters(operation, runner)
    except ConditionRequired as error:
        print("\n".join(lines))
        print("Error: API parameter help unavailable: " + error.condition, file=sys.stderr)
        return 5
    display_schema = schema
    if operation["group"] == "conversations":
        employee_field = None
        if operation["command"] == "create-chat" and "digitalEmployeeName" in schema:
            employee_field = "digitalEmployeeName"
            lines.append("Optional --digital-employee-name defaults to apsara-ops for new/unknown threads.")
            lines.append("Saved threads keep their original employee and reject conflicts.")
        elif "name" in schema:
            employee_field = "name"
            lines.append("Optional --name defaults to apsara-ops; supply it to choose another employee.")
        if employee_field:
            # Render only the wrapper-defaulted employee as optional; the cached schema and the
            # real required validation stay unchanged.
            display_schema = dict(schema)
            display_schema[employee_field] = dict(schema[employee_field], required=False)
    lines.append("")
    lines.append(metadata.help_text(operation, display_schema))
    print("\n".join(lines))
    return 0


def _merge_inputs(wrapper, flag_parameters, operation):
    from .common.configuration import merge_configuration
    rules = operation.get("merge_rules")
    if not rules:
        raise ValueError("this command does not support --current-file/--changes-file merge")
    current = read_json_file(wrapper["current_file"], "current") if wrapper.get("current_file") else {}
    changes = read_json_file(wrapper["changes_file"], "changes") if wrapper.get("changes_file") else {}
    merged = merge_configuration(current, changes, rules)
    for name, value in flag_parameters.items():
        if name in merged and merged[name] != value:
            raise ValueError("flag and file disagree on parameter: " + name)
        merged[name] = value
    for field in rules.get("required_body", []):
        if field not in merged:
            raise ValueError("merged configuration lacks required field: " + field)
    return merged


def run_generic(group, tokens, runner):
    from .common import catalog, metadata, scope, skill_files
    from .common.credentials import prepare_for_execute, read_credentials
    from .common.execute import SKILL_FILE_COMMANDS, execute
    selection = None
    if group == "missions":
        from . import missions
        tokens, selection = missions.parse_model_selection(tokens)
    wrapper, remaining = parse_wrapper(tokens)
    if not remaining:
        if selection is not None:
            raise ValueError("--model requires create-mission or update-mission")
        print(group_help(group))
        return None, 0
    command = remaining[0]
    if selection is not None and command not in ("create-mission", "update-mission"):
        raise ValueError("--model/--reasoning-effort are only supported by create-mission and update-mission")
    try:
        operation = catalog.resolve(group, command)
    except catalog.UnknownCommand:
        return output.failure(command, "unknown_command",
                              "command not in group " + group,
                              "Run the group with --help to list commands."), 2
    if operation.get("special"):
        return output.failure(command, "special_action",
                              "this action has its own entry",
                              "Use: python3 scripts/starops.py {} {} --help".format(
                                  display_group(group), command)), 2
    if wrapper.get("help"):
        return None, command_help(operation, runner)
    schema = metadata.parameters(operation, runner)
    parameters = parse_business(remaining[1:], schema)
    if wrapper.get("input_file"):
        from_file = read_json_file(wrapper["input_file"], "input")
        for name, value in from_file.items():
            if name in parameters and parameters[name] != value:
                raise ValueError("input file and flag disagree on parameter: " + name)
            parameters[name] = value
    if wrapper.get("current_file") or wrapper.get("changes_file"):
        parameters = _merge_inputs(wrapper, parameters, operation)
    if selection is not None:
        parameters = missions.apply_model_selection(parameters, selection)
    credentials = read_credentials(wrapper["credentials_file"]) if wrapper.get("credentials_file") else None
    parameters, secure = prepare_for_execute(operation, parameters, schema, credentials)
    # Only conversation employee names have a default. Check supplied names, including
    # input-file values, before constructing CLI arguments.
    employee_name = False
    if group == "conversations" and "name" in schema:
        from .conversations import DEFAULT_EMPLOYEE, actions
        employee_name = True
        if "name" not in parameters:
            parameters["name"] = DEFAULT_EMPLOYEE
    metadata.validate(parameters, schema)
    if employee_name:
        actions.employee_value(parameters["name"])
        actions.option_value(parameters["name"], "--name")
    if command in SKILL_FILE_COMMANDS:
        skill_files.validate(command, parameters)
    scope_info = scope.resolve_scope(wrapper.get("profile"), wrapper.get("region"))
    if wrapper.get("timeout"):
        scope_info["timeout"] = positive_seconds(wrapper["timeout"])
    result, code = execute(operation, parameters, scope_info, runner, secure)
    return scope.annotate(result, scope_info), code


def _create_chat_request(tokens, runner):
    """Validate native create-chat input; returns (parsed_args, None) or (None, code)."""
    from .common import catalog, metadata
    from .conversations import DEFAULT_EMPLOYEE, actions
    wrapper, remaining = parse_wrapper(tokens)
    operation = catalog.resolve("conversations", "create-chat")
    if wrapper.get("help"):
        return None, command_help(operation, runner)
    if any(wrapper.get(key) for key in ("credentials_file","current_file","changes_file")):
        raise ValueError("create-chat does not accept credential/configuration merge files")
    schema = metadata.parameters(operation, runner)
    parameters = parse_business(remaining, schema)
    if wrapper.get("input_file"):
        for name, value in read_json_file(wrapper["input_file"], "input").items():
            if name in parameters and parameters[name] != value:
                raise ValueError("input file and flag disagree on parameter: " + name)
            parameters[name] = value
    # digitalEmployeeName may be omitted for a new thread: validate against a copy that carries
    # the default so metadata stays satisfied, but keep it absent from the real request. resolve_
    # context then supplies the default for unknown threads and a saved thread keeps its owner.
    validating = dict(parameters)
    if "digitalEmployeeName" in schema and "digitalEmployeeName" not in validating:
        validating["digitalEmployeeName"] = DEFAULT_EMPLOYEE
    metadata.validate(validating, schema)
    # metadata's string check allows blanks, so re-check any supplied employee (flag or input
    # file) with employee_value; an explicit empty/invalid value must still fail.
    if "digitalEmployeeName" in parameters:
        actions.employee_value(parameters["digitalEmployeeName"])
    action = parameters.get("action", "create")
    if action not in ("create", "reconnect", "stop"):
        raise ValueError("create-chat action must be create, reconnect or stop")
    if action == "create" and not parameters.get("messages"):
        raise ValueError("create-chat create requires a nonempty messages array; use chat for a question")
    if action != "create" and any(parameters.get(k) for k in ("messages","variables")):
        raise ValueError("reconnect/stop do not accept messages or variables; use the dedicated control action")
    control = ["chat" if action == "create" else action]
    for field, flag in (("threadId","--thread"),("digitalEmployeeName","--employee")):
        if parameters.get(field):control += [flag, parameters[field]]
    for field in ("profile","region","timeout"):
        if field == "region":
            if wrapper.get(field) is not None:
                control += ["--" + field, wrapper[field]]
        elif wrapper.get(field):
            control += ["--" + field, wrapper[field]]
    if wrapper.get("json"):control.append("--json")
    for field in ("workspace","project"):
        if field in parameters.get("variables",{}):
            control += ["--"+field, parameters["variables"][field]]
    args = actions.parse_args(control, require_question=False)
    if action == "create":
        # Body fields (messages/variables) go to the CLI only through the 0600 body file.
        args["_payload"] = {"messages": parameters["messages"]}
        if parameters.get("variables"):
            args["_payload"]["variables"] = parameters["variables"]
    return args, None


def dispatch_create_chat(tokens, runner):
    """The native CreateChat request uses the verified stream/control path."""
    from .common.inputs import FlagValueError
    from .conversations import actions
    # Input errors before the stream path stay in the chat framing: one error event, exit 1.
    json_mode = "--json" in tokens
    try:
        args, code = _create_chat_request(tokens, runner)
    except FlagValueError:
        raise
    except (ValueError, OSError, TypeError) as error:
        actions.emit_error(actions.redact(str(error)), json_mode, command="create-chat")
        return None, 1
    if args is None:
        return None, code
    return actions.dispatch([], parsed_args=args)


def dispatch_conversations(tokens, runner):
    if tokens and tokens[0] == "create-chat":
        return dispatch_create_chat(tokens[1:], runner)
    if tokens and tokens[0] in ("chat", "upload", "history", "reconnect", "interact", "stop"):
        from .conversations import actions
        return actions.dispatch(tokens)
    return run_generic("conversations", tokens, runner)


SWITCH_FLAGS = ("--json", "--help", "-h")


def dispatch(argv, runner=None):
    # A switch carrying any value is refused before help or group routing.
    reject_flag_values(argv, SWITCH_FLAGS)
    head, separator, _ = (argv[0] if argv else "").partition("=")
    if not argv or head in ("--help", "-h"):
        print(top_help())
        return None, 0
    group, rest = argv[0], argv[1:]
    if group in ("knowledge", "practices"):
        from . import documents
        return documents.dispatch(group, rest)
    if group == "check":
        from . import checks
        return checks.dispatch(rest, runner)
    if group in ("conversations", "missions") and rest and rest[0] == "list-models":
        from .common import models
        return models.dispatch(rest[1:])
    from .common.execute import CliRunner
    runner = runner if runner is not None else CliRunner()
    if group == "batch":
        from . import batch
        return batch.dispatch(rest, runner)
    if group == "conversations":
        if not rest or rest[0] in ("--help", "-h"):
            print(group_help("conversations"))
            return None, 0
        return dispatch_conversations(rest, runner)
    if group == "missions":
        if rest and rest[0] == "result":
            from . import missions
            return missions.dispatch(rest[1:], runner)
        result, code = run_generic("missions", rest, runner)
        if rest and rest[0] == "run-mission-task" and result is not None:
            from . import missions
            result = missions.add_trigger_guidance(result)
        return result, code
    if group == "resources":
        if rest and rest[0] == "notifications":
            return run_generic("notifications", rest[1:], runner)
        if rest and rest[0] == "satellited":
            from . import satellited
            return satellited.dispatch(rest[1:], runner)
        return run_generic("resources", rest, runner)
    return output.failure(group, "unknown_group", "unknown group: " + group,
                          "Run python3 scripts/starops.py --help."), 2


def attempted_command(argv):
    if not argv:
        return None
    if argv[0] == "check":
        return "check"
    offset = 2 if len(argv) > 1 and argv[:2] in (["resources", "notifications"], ["resources", "satellited"]) else 1
    return argv[offset] if len(argv) > offset and not argv[offset].startswith("-") else argv[0]


def main(argv=None, runner=None):
    from .common.metadata import ConditionRequired
    argv = sys.argv[1:] if argv is None else list(argv)
    json_mode = "--json" in argv
    command = attempted_command(argv)
    try:
        result, code = dispatch(argv, runner)
    except ConditionRequired as error:
        result = {"status": "condition_required", "command": command, "condition": error.condition,
                  "error": {"kind": "condition", "condition": error.condition, "message": error.condition,
                            "suggestion": "Resolve the stated condition; see --help."}}
        code = 5
    except (ValueError, OSError) as error:
        result = output.failure(command, "input_error", str(error),
                                "Check the command --help and correct the input.")
        code = 2
    except Exception as error:
        result = output.failure(command, "internal_error", "internal processing failed",
                                "Report the failing command; do not retry writes blindly.",
                                exception_type=type(error).__name__)
        code = 2
    if result is not None:
        output.emit(result, json_mode)
    return code