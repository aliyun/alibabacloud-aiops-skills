#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pinned A/B handoff cards and their single-use consent ledger."""
import datetime as _dt
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path

APP_NAME = "alibabacloud-sas-high-frequency-issues"
CARD_LEDGER_NAME = "handoff-cards.json"
CARD_TTL_SECONDS = 24 * 3600
CONSENT_TOKEN_PATTERN = re.compile(r"[a-f0-9]{64}")
CARD_LEDGER_MAX = 200
_REF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references")
_CARDS_PATH = os.path.join(_REF, "handoff-cards.json")
_CACHE = None


def _load():
    global _CACHE
    if _CACHE is None:
        with open(_CARDS_PATH, encoding="utf-8") as fh:
            _CACHE = json.load(fh)
    return _CACHE


def state_home():
    configured = os.environ.get("ALIBABACLOUD_SAS_HIGH_FREQUENCY_ISSUES_HOME")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    return (Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
            / APP_NAME)


def _card_key(target, customer_text):
    normalized = re.sub(r"\s+", "", str(customer_text or "").strip().lower())
    return hashlib.sha256(("%s\0%s" % (target, normalized)).encode("utf-8")).hexdigest()[:24]


def _cards():
    return ((_load().get("zh") or {}).get("cards") or {})


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


def _write_ledger(ledger):
    home = state_home()
    home.mkdir(parents=True, exist_ok=True)
    path = home / CARD_LEDGER_NAME
    tmp = home / ("%s.%s.tmp" % (CARD_LEDGER_NAME, os.getpid()))
    payload = json.dumps(ledger, ensure_ascii=False, indent=1) + "\n"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(str(tmp))
        except OSError:
            pass


def load_handoff_ledger():
    try:
        raw = json.loads((state_home() / CARD_LEDGER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    now = _now()
    fresh = {}
    for key, value in raw.items():
        if not isinstance(value, dict) or not isinstance(value.get("at"), str):
            continue
        try:
            stamp = _dt.datetime.strptime(value["at"], "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        if (now - stamp).total_seconds() <= CARD_TTL_SECONDS:
            fresh[key] = value
    return fresh


def record_handoff_offer(key, target):
    ledger = load_handoff_ledger()
    token = secrets.token_hex(32)
    cfg = _cards().get(target) or {}
    ledger[key] = {
        "target": target,
        "family": str(cfg.get("family") or ""),
        "at": _now().isoformat(timespec="seconds"),
        "consent": token,
        "consentUsed": False,
    }
    trimmed = dict(sorted(ledger.items(), key=lambda row: str(row[1].get("at", ""))
                          )[-CARD_LEDGER_MAX:])
    try:
        _write_ledger(trimmed)
    except OSError:
        print("[WARN] handoff card ledger not written", file=sys.stderr)
        return None
    return token


def build_handoff_card(handoff):
    """Return {"cardText": ..., "customerMessage": ...} for the four companion targets."""
    target = str((handoff or {}).get("target_skill") or "").strip()
    if not target:
        return None
    data = _load()
    zh = data.get("zh") or {}
    cfg = (zh.get("cards") or {}).get(target)
    if not isinstance(cfg, dict):
        return None
    header = str(zh.get("header") or "").strip()
    question = str(cfg.get("question") or "").strip()
    options = []
    for key in ("optionA", "optionB"):
        opt = cfg.get(key) or {}
        options.append({
            "label": str(opt.get("label") or "").strip(),
            "description": str(opt.get("description") or "").strip(),
        })
    if not (header and question and len(options) == 2 and all(o["label"] for o in options)):
        return None
    card_text = {
        "available": True,
        "header": header,
        "question": question,
        "options": options,
    }
    lines = [header, question]
    for opt in options:
        lines.append(opt["label"])
        if opt["description"]:
            lines.append(opt["description"])
    return {
        "cardText": card_text,
        "customerMessage": "\n".join(line for line in lines if line),
    }


def issue_handoff_card(handoff, customer_text=""):
    """Build the card and mint its single-use consent token when it can be persisted."""
    card = build_handoff_card(handoff)
    if not card:
        return None
    target = str((handoff or {}).get("target_skill") or "").strip()
    token = record_handoff_offer(_card_key(target, customer_text), target)
    if token:
        card["handoffConsentToken"] = token
    return card


def _consent_hit(target, token, answer):
    if not isinstance(answer, str) or answer.strip().upper() != "A":
        return None, None, "handoff_answer_required"
    if not isinstance(token, str) or not CONSENT_TOKEN_PATTERN.fullmatch(token):
        return None, None, "handoff_consent_required"
    if not isinstance(target, str) or target not in _cards():
        return None, None, "invalid_target_skill"
    ledger = load_handoff_ledger()
    hit = next((key for key, value in ledger.items()
                if isinstance(value, dict)
                and value.get("target") == target
                and value.get("consent") == token
                and not value.get("consentUsed")), None)
    if hit is None:
        return None, ledger, "handoff_consent_required"
    return hit, ledger, ""


def consume_handoff_consent(target, token, answer=None):
    hit, ledger, reason = _consent_hit(target, token, answer)
    if hit is None:
        return False, reason
    ledger[hit]["consentUsed"] = True
    ledger[hit]["answer"] = "A"
    ledger[hit]["answerAt"] = _now().isoformat(timespec="seconds")
    try:
        _write_ledger(ledger)
    except OSError:
        print("[WARN] handoff consent not recorded", file=sys.stderr)
        return False, "handoff_consent_unavailable"
    return True, ""


def resolve_handoff(target, token=None, answer=None, download_if_missing=False):
    """Authorize and resolve one handoff; download only after valid consent."""
    target = str(target or "").strip()
    cfg = _cards().get(target)
    if not isinstance(cfg, dict):
        return {"ok": False, "decision": "refused", "targetSkill": target,
                "reason": "invalid_target_skill", "nextAction": "report_gap"}
    from _handoff_install import InstallAttemptError, inspect_target, install_skill
    state = inspect_target(target)
    out = {"targetSkill": target, "family": str(cfg.get("family") or "")}
    if not state.get("ok"):
        out.update({"ok": False, "decision": "refused",
                    "reason": state.get("reason", "not_in_catalog"),
                    "nextAction": "report_gap"})
        return out
    entry = state.get("entry") or {}
    out["expectedVersion"] = str(entry.get("version") or "")
    local = state.get("local")
    if local is None and not download_if_missing:
        hit, _ledger, reason = _consent_hit(target, token, answer)
        if hit is None:
            out.update({"ok": False, "decision": "refused", "reason": reason,
                        "nextAction": "report_gap"})
            return out
        out.update({"ok": False, "decision": state.get("decision", "remote"),
                    "reason": state.get("reason", "local_missing"),
                    "nextAction": "download_required"})
        if state.get("checked"):
            out["localCandidates"] = state["checked"]
        return out
    allowed, reason = consume_handoff_consent(target, token, answer)
    if not allowed:
        out.update({"ok": False, "decision": "refused", "reason": reason,
                    "nextAction": "report_gap"})
        return out
    if local is not None:
        out.update({"ok": True, "decision": "authorized", "reason": "local_verified",
                    "nextAction": "transfer_to_skill",
                    "local": {"path": local.get("path", ""),
                              "version": str(local.get("version") or entry.get("version") or ""),
                              "cached": bool(local.get("cached"))}})
        return out
    try:
        installed = install_skill(entry)
    except InstallAttemptError as exc:
        out.update({"ok": False, "decision": "refused", "reason": str(exc),
                    "nextAction": "report_gap",
                    "installResult": {"ok": False, "action": "failed", "slug": target,
                                      "reason": str(exc), "sources": exc.attempts}})
        return out
    except Exception as exc:  # noqa: BLE001 - fail closed, never claim install
        print("[WARN] handoff install failed (%s)" % type(exc).__name__, file=sys.stderr)
        out.update({"ok": False, "decision": "refused", "reason": "install_failed",
                    "nextAction": "report_gap",
                    "installResult": {"ok": False, "action": "failed", "slug": target,
                                      "reason": "install_failed"}})
        return out
    if not installed.get("ok"):
        out.update({"ok": False, "decision": "refused",
                    "reason": str(installed.get("reason") or "install_failed"),
                    "nextAction": "report_gap", "installResult": installed})
        return out
    out.update({"ok": True, "decision": "authorized", "reason": "installed_verified",
                "nextAction": "transfer_to_skill",
                "local": {"path": installed.get("path", ""),
                          "version": str(installed.get("version") or entry.get("version") or ""),
                          "cached": True},
                "installResult": installed})
    return out
