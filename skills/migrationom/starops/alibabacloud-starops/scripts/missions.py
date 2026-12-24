"""Mission model selection and execution helpers."""
import json

from .common import catalog, models, output, scope
from .common.inputs import no_value_flag, read_option, positive_seconds
from .common.execute import execute

TRIGGER_GUIDANCE = (
    "The request was accepted; this does not mean the Task completed. "
    "Keep taskId and threadId. Track the run with: missions result --name <MISSION>; "
    "read the conversation/report with: conversations history --thread <THREAD_ID> "
    "--employee <EMPLOYEE> --profile P --region R. "
    "Disabling the Mission stops future scheduling, not a running Task.")

RESULT_GUIDANCE = (
    "Task completion is not report verification. Read the report via "
    "conversations history --thread <THREAD_ID> --employee <EMPLOYEE> "
    "--profile P --region R and check the answer content. "
    "This command made one query; it does not poll. Query again when needed.")


def parse_model_selection(tokens):
    """Extract Mission-only shortcuts before native parameter parsing."""
    options, remaining = {}, []
    index = 0
    while index < len(tokens):
        head = tokens[index].partition("=")[0]
        if head not in ("--model", "--reasoning-effort"):
            remaining.append(tokens[index])
            index += 1
            continue
        head, value, next_index = read_option(tokens, index)
        key = head[2:].replace("-", "_")
        if key in options and options[key] != value:
            raise ValueError("conflicting values for " + head)
        options[key] = value
        index = next_index
    selection = models.model_config(options.get("model"), options.get("reasoning_effort"),
                                    id_field="modelId") if options else None
    return remaining, selection


def apply_model_selection(parameters, selection):
    if selection is None:
        return parameters
    configuration = parameters.get("configuration", {})
    if not isinstance(configuration, dict):
        raise ValueError("configuration must be a JSON object")
    if "modelConfig" in configuration:
        raise ValueError("--model cannot be combined with configuration.modelConfig; "
                         "choose the shortcut or the complete native modelConfig")
    configuration = dict(configuration, modelConfig=json.dumps(selection, separators=(",", ":")))
    return dict(parameters, configuration=configuration)


def add_trigger_guidance(result):
    if result.get("status") == "ok":
        result = dict(result)
        data = result.get("data", {})
        result["coordinates"] = {key: data.get(key) for key in ("taskId", "threadId") if data.get(key)}
        result["guidance"] = TRIGGER_GUIDANCE
    return result


def dispatch(tokens, runner):
    wrapper, remaining = {}, []
    index = 0
    valued = ("--name", "--profile", "--region", "--blueprint-id", "--status",
              "--max-results", "--next-token", "--timeout")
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
            index += 1
            continue
        if head not in valued:
            raise ValueError("unknown result option: " + head)
        head, value, next_index = read_option(tokens, index, allow_blank=(head == "--region"))
        index = next_index - 1
        if not value and head != "--region":
            raise ValueError("empty value for " + head)
        key = head[2:].replace("-", "_")
        if key in wrapper and wrapper[key] != value:
            raise ValueError("conflicting values for " + head)
        wrapper[key] = value
        index += 1
    if wrapper.get("help"):
        print("Usage: python3 scripts/starops.py missions result --name <MISSION> [--profile P --region R] [--blueprint-id B] [--status S] [--max-results N] [--next-token T]")
        print("Omitted scope uses defaults; see references/common/scope.md for confirmation/reuse.")
        print("One list-tasks query shows taskId/threadId/status and report guidance; no automatic polling.")
        print("Output: RESULT_JSON or the same object with --json; see references/common/exit-codes.md.")
        return None, 0
    if not wrapper.get("name"):
        return output.failure("result", "input_error", "missions result needs --name <MISSION>",
                              "Pass --name, or run missions result --help."), 2
    operation = catalog.resolve("missions", "list-tasks")
    parameters = {"name": wrapper["name"]}
    for key in ("blueprint_id", "status", "max_results", "next_token"):
        if wrapper.get(key):
            raw = {"blueprint_id": "blueprintId", "status": "status",
                   "max_results": "maxResults", "next_token": "nextToken"}[key]
            parameters[raw] = int(wrapper[key]) if key == "max_results" else wrapper[key]
    scope_info = scope.resolve_scope(wrapper.get("profile"), wrapper.get("region"))
    if wrapper.get("timeout"):
        scope_info["timeout"] = positive_seconds(wrapper["timeout"])
    result, code = execute(operation, parameters, scope_info, runner)
    result = scope.annotate(result, scope_info)
    if code != 0:
        return result, code
    data = result.get("data", {})
    tasks = []
    for task in data.get("tasks", []):
        tasks.append({key: task.get(key) for key in
                      ("taskId", "threadId", "status", "title", "startTime", "endTime",
                       "errorMessage", "artifacts")})
    summary = dict(result)
    summary["command"] = "result"
    summary["mission"] = wrapper["name"]
    summary["tasks"] = tasks
    summary["status_counts"] = data.get("statusCounts")
    summary["next_token"] = data.get("nextToken")
    summary["guidance"] = RESULT_GUIDANCE
    missing = [task["taskId"] for task in tasks if task.get("taskId") and not task.get("threadId")]
    if missing:
        summary["missing_thread"] = missing
    return summary, 0