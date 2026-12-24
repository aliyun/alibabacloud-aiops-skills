"""Bundled STAROps model registry and local selection validation."""
import json
from pathlib import Path
import re

from .inputs import no_value_flag

REGISTRY = Path(__file__).resolve().parents[2] / "references" / "definitions" / "models.json"


def registered_models():
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return {
        provider["provider"] + ":" + model["modelId"]: dict(model, provider=provider["provider"])
        for provider in data["providers"] for model in provider["models"]
    }


def validate(value, reasoning_effort=None):
    if value is None:
        if reasoning_effort is not None:
            raise ValueError("--reasoning-effort requires --model provider:modelId")
        return None
    if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_-]{0,63}:[A-Za-z0-9][A-Za-z0-9._/-]{0,199}", value):
        raise ValueError("--model must use provider:modelId, for example qwen:qwen3.8-max")
    entries = registered_models()
    if value not in entries:
        raise ValueError("Unknown model " + value + ". Available models: " + ", ".join(entries))
    model = entries[value]
    options = model.get("reasoningEffort", {}).get("options", [])
    if reasoning_effort is not None and reasoning_effort not in options:
        raise ValueError("Invalid --reasoning-effort for " + value + ". Available values: "
                         + (", ".join(options) or "(none)"))
    return model


def model_config(value, reasoning_effort=None, *, id_field="modelID"):
    model = validate(value, reasoning_effort)
    if model is None:
        return None
    config = {"provider": model["provider"], id_field: model["modelId"]}
    if reasoning_effort is not None:
        config["reasoningEffort"] = reasoning_effort
    return config


def dispatch(tokens):
    for token in tokens:
        head, separator, _ = token.partition("=")
        if head not in ("--json", "--help", "-h"):
            raise ValueError("list-models accepts only --json or --help; no account is needed")
        no_value_flag(head, separator)
    if "--help" in tokens or "-h" in tokens:
        print("Usage: python3 scripts/starops.py <conversations|missions> list-models [--json]")
        print("Lists bundled provider:modelId names, default reasoning effort and allowed values.")
        print("Runs locally without Aliyun CLI, credentials, account scope or cloud calls.")
        return None, 0
    return {"status": "ok", "command": "list-models",
            "models": [dict(model, model=name) for name, model in registered_models().items()]}, 0
