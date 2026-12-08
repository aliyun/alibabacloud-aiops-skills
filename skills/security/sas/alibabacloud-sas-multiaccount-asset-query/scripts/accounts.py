#!/usr/bin/env python3
"""accounts.py — SAS multi-account member management (alibabacloud-sas-multiaccount-asset-query)

Vendored from multiaccount-manage's accounts.py and adapted:
- refresh enumerates the full ListAccountsInResourceDirectory result (no DescribeMonitorAccounts filtering)
- added --skip-free: free-edition accounts (SasVersion 0/1) are never physically removed; newly discovered free accounts default to enable=false
- search matches both DisplayName and AccountId (fuzzy)

Usage (invoke with absolute paths from the business working directory; accounts.json is written to the current working directory):
  .venv/bin/python /path/to/scripts/accounts.py refresh --region <cn-shanghai|ap-southeast-1> [--skip-free]
  .venv/bin/python /path/to/scripts/accounts.py list
  .venv/bin/python /path/to/scripts/accounts.py search <keyword>
  .venv/bin/python /path/to/scripts/accounts.py enable <AccountId>
  .venv/bin/python /path/to/scripts/accounts.py disable <AccountId>
  .venv/bin/python /path/to/scripts/accounts.py monitors --region <cn-shanghai|ap-southeast-1>
  .venv/bin/python /path/to/scripts/accounts.py rd-tree --region <cn-shanghai|ap-southeast-1>
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ACCOUNTS_FILE = Path("accounts.json")
SKILL_NAME = "alibabacloud-sas-multiaccount-asset-query"
SKILL_VERSION_FALLBACK = "1.0.0"
_MANIFEST_PATH = Path(__file__).resolve().parent.parent / "references" / "manifest.json"


def get_skill_version():
    """Skill version: read the top-level version from references/manifest.json; fall back to the built-in value on read failure."""
    try:
        return str(json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError):
        return SKILL_VERSION_FALLBACK


def build_user_agent():
    """Observability UA: SKILL_SESSION_ID is injected inline by the agent runtime (optional, empty by default);
    the skill-version suffix comes from references/manifest.json (platform requirement)."""
    session_id = os.environ.get("SKILL_SESSION_ID", "")
    base = f"AlibabaCloud-Agent-Skills/{SKILL_NAME}"
    if session_id:
        base = f"{base}/{session_id}"
    return f"{base} skill-version/{get_skill_version()}"


CLI_CONNECT_TIMEOUT_SECONDS = 10
CLI_READ_TIMEOUT_SECONDS = 60
REGION_CHOICES = ["cn-shanghai", "ap-southeast-1"]

# Fields kept in accounts.json (trimmed from the ListAccountsInResourceDirectory response)
ACCOUNT_FIELDS = [
    "AccountId",
    "DisplayName",
    "FolderId",
    "SasVersion",
    "IsSasDaAccount",
    "IsMaAccount",
    "SaleInstance",
]

FREE_SAS_VERSIONS = {"0", "1"}


def _aliyun_cmd(*args):
    """Build the common aliyun CLI arguments (including --user-agent and timeouts)."""
    return [
        "aliyun",
        "--user-agent",
        build_user_agent(),
        "--connect-timeout",
        str(CLI_CONNECT_TIMEOUT_SECONDS),
        "--read-timeout",
        str(CLI_READ_TIMEOUT_SECONDS),
        *args,
    ]


def _run_cli_sync(args):
    """Run the aliyun CLI synchronously; give installation guidance instead of a raw traceback when the binary is missing."""
    try:
        return subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
    except FileNotFoundError:
        print(
            "Error: aliyun CLI executable not found.\n"
            "Install it first: on macOS run `brew install aliyun-cli`; "
            "other platforms see https://github.com/aliyun/aliyun-cli/releases",
            file=sys.stderr,
        )
        sys.exit(1)


def _parse_json(text, context):
    """Parse the CLI output JSON; give a readable message instead of a raw traceback on failure."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        print(
            f"Error: {context} did not return valid JSON; first 200 chars of the raw output:\n"
            f"{text[:200]}",
            file=sys.stderr,
        )
        sys.exit(1)


def load_accounts():
    if not ACCOUNTS_FILE.exists():
        print("Error: accounts.json does not exist; run refresh first", file=sys.stderr)
        sys.exit(1)
    return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))


def save_accounts(accounts):
    ACCOUNTS_FILE.write_text(
        json.dumps(accounts, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def cmd_refresh(args):
    """Enumerate all resource directory member accounts into accounts.json (no monitored-account filtering).

    --skip-free never physically removes free-edition accounts: the full record set is always kept;
    it only affects the default enable value — newly discovered free accounts default to enable=false;
    existing accounts (including free ones) keep their historical enable state and are never reset by later refreshes.
    """
    result = _run_cli_sync(
        _aliyun_cmd(
            "sas", "list-accounts-in-resource-directory", "--region", args.region
        )
    )
    if result.returncode != 0:
        print(f"aliyun CLI call failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    data = _parse_json(result.stdout, "list-accounts-in-resource-directory")
    raw_accounts = data.get("Accounts", [])

    if not raw_accounts:
        print(
            "Error: ListAccountsInResourceDirectory returned an empty Accounts list.\n"
            "Possible causes: the current credentials are not the RD management account / SAS delegated administrator (DA), "
            "or SAS multi-account governance is not enabled.\n"
            "Enabling multi-account governance requires EnableServiceAccessResourceDirectory"
            " (a write operation this skill does NOT execute; the user must do it in the console or after explicit confirmation).",
            file=sys.stderr,
        )
        sys.exit(1)

    accounts = []
    free_count = 0
    for raw in raw_accounts:
        account = {k: raw.get(k, "") for k in ACCOUNT_FIELDS}
        account["AccountId"] = str(account["AccountId"])
        account["_is_free"] = str(account.get("SasVersion", "")) in FREE_SAS_VERSIONS
        if account["_is_free"]:
            free_count += 1
        accounts.append(account)

    # Keep existing enable states; new accounts default to enable=true (new free accounts default to false with --skip-free)
    existing = {}
    if ACCOUNTS_FILE.exists():
        for a in json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8")):
            existing[str(a["AccountId"])] = a.get("enable", True)

    for account in accounts:
        is_free = account.pop("_is_free")
        default_enable = not (args.skip_free and is_free)
        account["enable"] = existing.get(account["AccountId"], default_enable)

    save_accounts(accounts)
    msg = f"Refreshed {len(accounts)} accounts (full set kept), written to {ACCOUNTS_FILE}"
    if args.skip_free:
        msg += (
            f" (--skip-free: {free_count} free-edition accounts, newly discovered ones disabled by default, "
            "existing accounts keep their enable state)"
        )
    print(msg)


def cmd_search(args):
    """Fuzzy search across both DisplayName and AccountId."""
    keyword = args.keyword.lower()
    accounts = load_accounts()
    results = [
        a
        for a in accounts
        if keyword in a.get("DisplayName", "").lower()
        or keyword in str(a.get("AccountId", "")).lower()
    ]
    if not results:
        print(f"No account matches '{args.keyword}'")
        return
    for a in results:
        status = "enabled" if a.get("enable", True) else "disabled"
        print(f"{a['AccountId']}\t{a.get('DisplayName', '')}\t[{status}]")


def _set_enable(account_id, value):
    accounts = load_accounts()
    found = False
    for a in accounts:
        if str(a["AccountId"]) == str(account_id):
            a["enable"] = value
            found = True
            break
    if not found:
        print(f"Error: account {account_id} not found", file=sys.stderr)
        sys.exit(1)
    save_accounts(accounts)
    action = "enabled" if value else "disabled"
    print(f"Account {account_id} {action}")


def cmd_enable(args):
    _set_enable(args.account_id, True)


def cmd_disable(args):
    _set_enable(args.account_id, False)


def cmd_list(_args):
    """List all accounts."""
    accounts = load_accounts()
    for a in accounts:
        status = "enabled" if a.get("enable", True) else "disabled"
        print(f"{a['AccountId']}\t{a.get('DisplayName', ''):<20}\t[{status}]")


def _run_da_view(action, region):
    """DA-self-view query (no RD parameter); returns the parsed JSON."""
    # --region must follow the action: `sas --region X action` is rejected by aliyun CLI 3.4+/3.5
    result = _run_cli_sync(_aliyun_cmd("sas", action, "--region", region))
    if result.returncode != 0:
        print(f"aliyun CLI call failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    return _parse_json(result.stdout, action)


def cmd_monitors(args):
    """Governed account list (DescribeMonitorAccounts, DA-self view)."""
    data = _run_da_view("describe-monitor-accounts", args.region)
    infos = data.get("AccountIdInfos") or []
    print(f"Governed accounts: {len(infos)} (DescribeMonitorAccounts):")
    for info in infos:
        if isinstance(info, dict):
            print(
                f"{info.get('AccountId', '')}\t"
                f"{info.get('DisplayName', info.get('AccountName', ''))}"
            )
        else:
            print(info)


def cmd_rd_tree(args):
    """Resource directory tree (GetRdTree, DA-self view); prints the raw JSON."""
    data = _run_da_view("get-rd-tree", args.region)
    print(json.dumps(data.get("Data", data), ensure_ascii=False, indent=2))


def get_enabled_accounts():
    """Called by query.py: return all accounts with enable=True."""
    return [a for a in load_accounts() if a.get("enable", True)]


def get_caller_account_id():
    """Resolve the master AccountId of the current credentials.

    Uses CLI plugin mode `aliyun sts get-caller-identity` (requires the aliyun-cli-sts plugin;
    auto-plugin-install can install it; correctly returns the master AccountId under RAM user credentials, verified locally).
    """
    result = _run_cli_sync(_aliyun_cmd("sts", "get-caller-identity"))
    if result.returncode != 0:
        print(f"get-caller-identity call failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    data = _parse_json(result.stdout, "sts get-caller-identity")
    return str(data["AccountId"])


def main():
    parser = argparse.ArgumentParser(
        description="SAS multi-account member management (full resource directory enumeration)"
    )
    sub = parser.add_subparsers(dest="command", metavar="command")
    sub.required = True

    p_refresh = sub.add_parser("refresh", help="Refresh the account list (all resource directory members)")
    p_refresh.add_argument(
        "--region",
        "--region-id",
        dest="region",
        choices=REGION_CHOICES,
        required=True,
        help="SAS API region: cn-shanghai (Chinese mainland) / ap-southeast-1 (international); must be explicit",
    )
    p_refresh.add_argument(
        "--skip-free",
        action="store_true",
        help="Free-edition accounts (SasVersion 0/1) are never removed; the full record set is kept. "
        "Newly discovered free accounts default to enable=false; existing accounts keep their enable state",
    )

    p_search = sub.add_parser("search", help="Fuzzy search accounts by DisplayName / AccountId")
    p_search.add_argument("keyword", help="Search keyword")

    p_enable = sub.add_parser("enable", help="Enable the given account")
    p_enable.add_argument("account_id", help="Account ID")

    p_disable = sub.add_parser("disable", help="Disable the given account")
    p_disable.add_argument("account_id", help="Account ID")

    sub.add_parser("list", help="List all accounts and their states")

    p_monitors = sub.add_parser(
        "monitors", help="Governed account list (DescribeMonitorAccounts, DA view)"
    )
    p_monitors.add_argument(
        "--region", choices=REGION_CHOICES, required=True,
        help="SAS API region; must be explicit",
    )
    p_rd_tree = sub.add_parser(
        "rd-tree", help="Resource directory tree (GetRdTree, DA view)"
    )
    p_rd_tree.add_argument(
        "--region", choices=REGION_CHOICES, required=True,
        help="SAS API region; must be explicit",
    )

    args = parser.parse_args()
    dispatch = {
        "refresh": cmd_refresh,
        "search": cmd_search,
        "enable": cmd_enable,
        "disable": cmd_disable,
        "list": cmd_list,
        "monitors": cmd_monitors,
        "rd-tree": cmd_rd_tree,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()