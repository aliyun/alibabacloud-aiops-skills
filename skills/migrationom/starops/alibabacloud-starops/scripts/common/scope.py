"""Cloud scope resolution: explicit profile, then saved defaults, then the Aliyun CLI current profile.

Region follows a separate, project-wide convention: only an explicit `cn-beijing` or
`ap-southeast-1` is kept; anything else (omitted, blank, whitespace, an unknown value,
or a value staged in defaults.json / the CLI) resolves to the default region. The
shared `normalize_region` helper is the single source of this rule; callers must not
re-implement a region whitelist.

The CLI document is parsed inside this script. `cli_scope` returns a raw (profile, region)
tuple; resolve_scope uses only the profile and discards the region (never consulted for
routing). Credentials are never copied into results or logs. A missing profile is an
explicit error: the account is never guessed.
"""
import json
import os
import stat

from . import state
from .inputs import option_value

DEFAULT_REGION = "cn-beijing"
VALID_REGIONS = (DEFAULT_REGION, "ap-southeast-1")
MAX_SCOPE_FILE_BYTES = 64 * 1024

EXPLICIT = "explicit"
SAVED_THREAD = "thread_context"
SAVED_DEFAULT = "saved_default"
CLI_PROFILE = "cli_profile"
FALLBACK_REGION = "default_region"


def guidance():
    return ("Pass --profile explicitly, save {}/defaults.json, or configure the current "
            "profile with 'aliyun configure'.".format(state.manage_root()))


class ScopeError(ValueError):
    """No profile could be resolved from any allowed source; nothing was sent to the cloud."""


def defaults_path():
    return state.manage_root() / "defaults.json"


def cli_config_path():
    """Aliyun CLI reads $HOME/.aliyun/config.json (config: configPath "/.aliyun")."""
    return state.home_base() / ".aliyun" / "config.json"


def _name_value(value, label, kind):
    """Keep the CLI's free-form name semantics; refuse only what cannot be an option value."""
    try:
        return option_value(value, "--" + ("profile" if kind == "profile name" else "region"))
    except ValueError:
        raise ScopeError("{} has an unusable {}".format(label, kind)) from None


def normalize_region(region):
    """Return the actual (region, source) for any supplied region value.

    An explicit `cn-beijing`/`ap-southeast-1` string is kept with source `explicit`;
    every other input, including None, blank, whitespace, and non-string JSON values,
    resolves to `DEFAULT_REGION` with source `default_region`.
    """
    if isinstance(region, str) and region in VALID_REGIONS:
        return region, EXPLICIT
    return DEFAULT_REGION, FALLBACK_REGION


def read_saved_defaults():
    """Read the profile from the project defaults file; a stored region is ignored, other keys refused."""
    try:
        text = state.read_private_text(defaults_path(), MAX_SCOPE_FILE_BYTES)
    except FileNotFoundError:
        return {}
    except OSError:
        raise ScopeError("{} exists but is not a readable regular file inside the private "
                         "state directory; fix or remove it.".format(defaults_path())) from None
    try:
        data = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        raise ScopeError("{} must contain a JSON object.".format(defaults_path())) from None
    if not isinstance(data, dict):
        raise ScopeError("{} must contain a JSON object.".format(defaults_path()))
    unknown = sorted(key for key in data if key not in ("profile", "region"))
    if unknown:
        raise ScopeError("{} may only hold profile and region (found {}); credentials never "
                         "belong in it.".format(defaults_path(), ", ".join(unknown)))
    saved = {}
    if data.get("profile") is not None:
        saved["profile"] = _name_value(data["profile"], str(defaults_path()), "profile name")
    return saved


def _read_cli_document(path):
    """Bounded, non-following read of the CLI config; unreadable means unavailable."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as stream:
            entry = os.fstat(stream.fileno())
            if not stat.S_ISREG(entry.st_mode) or entry.st_size > MAX_SCOPE_FILE_BYTES:
                return None
            data = stream.read(MAX_SCOPE_FILE_BYTES + 1)
    except OSError:
        return None
    if len(data) > MAX_SCOPE_FILE_BYTES:
        return None
    try:
        document = json.loads(data.decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError, RecursionError):
        return None
    return document if isinstance(document, dict) else None


def cli_scope(profile=None):
    """Return (profile name, raw region id) from the CLI config for profile lookup only.

    The `current` profile (or the named one) is resolved; the region id is returned
    unvalidated because region now comes only from `normalize_region`, never the CLI.
    Credential-bearing fields are never returned.
    """
    document = _read_cli_document(cli_config_path())
    if not document:
        return None, None
    names = {}
    entries = document.get("profiles")
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                names[entry["name"]] = entry.get("region_id")
    name = profile or (document.get("current") if isinstance(document.get("current"), str) else None)
    if not name or name not in names:
        return None, None
    if profile is None:
        name = _name_value(name, str(cli_config_path()), "profile name")
    region = names.get(name)
    return name, region if isinstance(region, str) else None


def resolve_scope(profile=None, region=None):
    """Resolve the account and the actual region to use, with the source of each field.

    Profile order: explicit flag, saved defaults file, Aliyun CLI current profile.
    A profile is never invented: no source means an error. Region is resolved only from
    the supplied value via `normalize_region` — defaults.json and the CLI region_id are
    deliberately not consulted, so a fully explicit profile reads no routing file.
    """
    sources = {}
    resolved_region, sources["region"] = normalize_region(region)
    if profile:
        # An explicit flag keeps the CLI's own string semantics and needs no file read.
        return {"profile": profile, "region": resolved_region, "source": dict(sources, profile=EXPLICIT)}
    saved = read_saved_defaults()
    if saved.get("profile"):
        sources["profile"] = SAVED_DEFAULT
        return {"profile": saved["profile"], "region": resolved_region, "source": sources}
    cli_name, _ = cli_scope()
    if cli_name:
        sources["profile"] = CLI_PROFILE
        return {"profile": cli_name, "region": resolved_region, "source": sources}
    raise ScopeError("no Aliyun profile is available from --profile, {} or the CLI "
                     "current profile; {}".format(defaults_path(), guidance()))


def describe(scope):
    """The only scope fields safe to show or store: profile, region and the source of each."""
    if not scope or not scope.get("source"):
        return None
    return {"profile": scope.get("profile"), "region": scope.get("region"),
            "source": dict(scope["source"])}


def annotate(result, scope):
    """Report the account/region actually used and where each field came from."""
    shown = describe(scope)
    if shown and isinstance(result, dict):
        return dict(result, scope=shown)
    return result
