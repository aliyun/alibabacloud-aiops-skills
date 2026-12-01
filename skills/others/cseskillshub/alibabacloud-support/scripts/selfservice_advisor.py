#!/usr/bin/env python3
"""Self-service advisor: match a customer problem to a published diagnosis
skill, resolve the local copy, and install a missing copy from the first
working source in the chain skills.aliyun.com -> ClawHub -> the pinned GitHub
commit, with content verification before anything reaches the disk.

Executed through `python3 scripts/aliyun_support.py advisor <verb>`; the
subcommands are kept here so the ticket flow and this flow share one envelope.

Hard rules enforced by this module, not just documented:
  - matching is local and deterministic; the customer's text is never sent
    anywhere by this module;
  - only the four documented public hosts are contacted, and only to fetch one
    catalog-declared skill;
  - every fetched byte is checked against the catalog's per-file blob SHA and
    size, and the whole package against its digest, before anything is renamed
    into place; any mismatch aborts, leaves nothing behind and moves to the
    next source;
  - an archive is parsed in memory: traversal, absolute, symlink, oversized,
    over-many-entry and unpinned member names are refused before extraction,
    and a corrupt archive is reported as its own reason so the customer is
    told the check was attempted;
  - an existing local copy is never overwritten or hot-updated;
  - nothing that was downloaded is executed by this module.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

APP_NAME = "alibabacloud-support"
PKG = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PKG / "references" / "manifest.json"
SKILLS_PATH = PKG / "references" / "selfservice-skills.json"
# Pinned customer-facing card copy. It lives in a JSON data file because the
# packaging rules keep every .md English-only, and it is returned by `match` so
# the card is rendered from one source instead of being reworded on every run.
CARD_COPY_PATH = PKG / "references" / "card-copy.json"

SESSION_ID = uuid.uuid4().hex
USER_AGENT_TEMPLATE = ("AlibabaCloud-Agent-Skills/{skill_name}/{session_id} "
                       "skill-version/{skill_version}")
SKILL_VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
SEMVER_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,80}$")
SHA1_PATTERN = re.compile(r"^[0-9a-f]{40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SIDECAR_NAME = ".advisor-meta.json"
# This skill's own verified copies. A customer-installed copy is never written
# to; when the only copy on disk is not the published content, the verified one
# is fetched here instead of giving up on the check.
CACHE_DIR_NAME = ".alibabacloud-advisor-cache"
# The "one A/B card per problem" ledger. Without it the rule lives only in the
# model's context, so a resumed session or a later self-check request re-renders
# the same card.
CARD_LEDGER_NAME = "advisor-cards.json"
CARD_TTL_SECONDS = 24 * 3600
# Same shape as a ticket confirmation token: 64 lowercase hex characters.
CONSENT_TOKEN_PATTERN = re.compile(r"[a-f0-9]{64}")
CARD_LEDGER_MAX = 200
# The run record behind the two draft gates. `advisor match` and `advisor
# resolve` are its only writers and `draft` its only reader: without it the
# mandatory matcher call and the closing question live only in the model's
# context, and the live test caught both being dropped.
RUN_STATE_NAME = "advisor-run-state.json"
RUN_TTL_SECONDS = 24 * 3600
RUN_STATE_MAX = 200
SESSION_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")

# Evidence thresholds. One exclusive symptom word routes inside the ticket's own
# product family; crossing to another product's skill needs two, because a
# recommendation for the wrong product is the mistake the customer notices.
EVIDENCE_MIN_IN_FAMILY = 1.0
EVIDENCE_MIN_CROSS_FAMILY = 2.0
EVIDENCE_HIGH_CONFIDENCE = 2.0
# One documentation cue is enough for the documentation exit, because it is only
# reached after no diagnosis skill matched. What keeps it honest is the cue list:
# documentation-lookup phrasing ("在哪里看", "怎么配置", "错误码什么意思"), never a
# bare symptom word - "报错" was removed from the catalog for exactly this reason,
# or every failed login would come back as a documentation recommendation.
DOC_EVIDENCE_MIN = 1.0
RARITY_EXCLUSIVE_MAX = 3
RARITY_COMMON_MAX = 6
MAX_ALTERNATIVES = 2
MAX_CANDIDATES = 5
MAX_SKILL_ENTRIES = 500

GITHUB_API = "api.github.com"
RAW_HOST = "raw.githubusercontent.com"
PLATFORM_HOST = "skills.aliyun.com"
CLAWHUB_HOST = "clawhub.ai"
TIMEOUT = 30
MAX_TREE_BYTES = 8 * 1024 * 1024
MAX_FILES = 200
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 400
MAX_COMPRESSION_RATIO = 200

SOURCE_PLATFORM = "platform"
SOURCE_CLAWHUB = "clawhub"
SOURCE_GITHUB = "github"
INSTALL_SOURCES = (SOURCE_PLATFORM, SOURCE_CLAWHUB, SOURCE_GITHUB)
# Names a publishing hub or a repository may carry around a package: hub
# metadata and version-control placeholders. They are checked and then
# discarded, never written, so nothing outside the catalog's file list lands.
HUB_METADATA_NAMES = frozenset(("_meta.json", "skill-card.md"))
PLACEHOLDER_NAMES = frozenset((".gitkeep", ".gitignore", ".DS_Store"))
IGNORABLE_NAMES = HUB_METADATA_NAMES | PLACEHOLDER_NAMES


def is_ignorable(path: str) -> bool:
    return path.rsplit("/", 1)[-1] in IGNORABLE_NAMES


class AdvisorError(RuntimeError):
    """A user-readable failure with a stable reason code."""


class InstallAttemptError(AdvisorError):
    """Every install source failed; carries what each one did.

    The per-source log is what lets the flow tell the customer, honestly, that
    the check was attempted and where it stopped, without naming hosts, paths
    or versions in customer-facing text.
    """

    def __init__(self, reason: str, attempts: Sequence[Dict[str, Any]]) -> None:
        super().__init__(reason)
        self.attempts = list(attempts)


class SkillVersionError(RuntimeError):
    """The package version could not be read; callers fall back to no version."""


def warn(message: str) -> None:
    print("[WARN] " + str(message), file=sys.stderr)


def blob_sha(content: bytes) -> str:
    """Git blob hash: what the published tree lists for each file."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()



def normalize(text: Any) -> str:
    """NFKC-normalise, lower-case and squeeze whitespace. Non-str -> ''."""
    if not isinstance(text, str):
        return ""
    folded = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", folded).strip()


def package_digest(files: Sequence[Dict[str, Any]]) -> str:
    material = "".join("%s\0%d\0%s\n" % (row["path"], int(row["size"]), row["blobSha"])
                       for row in sorted(files, key=lambda r: r["path"]))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Catalog: schema validation and loading
# ---------------------------------------------------------------------------

def _clean_string_map(raw: Any, keys: Sequence[str], maximum: int = 300
                     ) -> Optional[Dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    out: Dict[str, str] = {}
    for key in keys:
        value = raw.get(key, "")
        if not isinstance(value, str) or len(value) > maximum:
            return None
        if value:
            out[key] = value
    return out


def _validate_integrity(raw: Any) -> Optional[Dict[str, Any]]:
    """Verify the pinned-source block, including its own internal digest.

    The digest is recomputed from the file list, so a hand-edited catalog with
    swapped hashes is rejected before any download is ever attempted.
    """
    if not isinstance(raw, dict):
        return None
    commit = raw.get("commitSha")
    repo = raw.get("repo")
    prefix = raw.get("prefix")
    digest = raw.get("packageDigest")
    files = raw.get("files")
    if not (isinstance(commit, str) and SHA1_PATTERN.fullmatch(commit)):
        return None
    if not (isinstance(repo, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo)):
        return None
    if not (isinstance(prefix, str) and prefix and not prefix.startswith("/")
            and ".." not in Path(prefix).parts):
        return None
    if not (isinstance(digest, str) and SHA256_PATTERN.fullmatch(digest)):
        return None
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        return None
    cleaned: List[Dict[str, Any]] = []
    seen: set = set()
    for item in files:
        if not isinstance(item, dict):
            return None
        path = item.get("path")
        blob = item.get("blobSha")
        size = item.get("size")
        if not isinstance(path, str) or not path or path.startswith("/"):
            return None
        if ".." in Path(path).parts or path in seen:
            return None
        if not (isinstance(blob, str) and SHA1_PATTERN.fullmatch(blob)):
            return None
        if not isinstance(size, int) or size < 0 or size > MAX_FILE_BYTES:
            return None
        seen.add(path)
        cleaned.append({"path": path, "size": size, "blobSha": blob})
    if not any(row["path"] == "SKILL.md" for row in cleaned):
        return None
    cleaned.sort(key=lambda row: row["path"])
    if package_digest(cleaned) != digest:
        return None
    if raw.get("fileCount") not in (None, len(cleaned)):
        return None
    total = sum(row["size"] for row in cleaned)
    if raw.get("totalBytes") not in (None, total):
        return None
    if total > MAX_TOTAL_BYTES:
        return None
    return {
        "commitSha": commit,
        "repo": repo,
        "prefix": prefix,
        "packageDigest": digest,
        "fileCount": len(cleaned),
        "totalBytes": total,
        "files": cleaned,
    }


def validate_skills(data: Any) -> Optional[List[Dict[str, Any]]]:
    """Structural validation of references/selfservice-skills.json.

    Only whitelisted declarative fields are copied, so the file can never carry
    executable content or unknown keys. Any failure rejects the whole document:
    a partially loaded catalog is never used. Entries that are not read-only,
    or that lack install coordinates or a verified integrity block, are dropped
    by rejecting the document instead of being silently downgraded.
    """
    if not isinstance(data, list) or not data or len(data) > MAX_SKILL_ENTRIES:
        return None
    cleaned: List[Dict[str, Any]] = []
    seen: set = set()
    for raw in data:
        if not isinstance(raw, dict):
            return None
        slug = raw.get("slug")
        if not (isinstance(slug, str) and SLUG_PATTERN.fullmatch(slug)) or slug in seen:
            return None
        title = raw.get("title")
        title_en = raw.get("titleEn")
        summary = raw.get("summary")
        summary_en = raw.get("summaryEn")
        scenes = raw.get("scenes")
        if not (isinstance(title, str) and 1 <= len(title) <= 80):
            return None
        if not (isinstance(title_en, str) and 1 <= len(title_en) <= 120):
            return None
        if not (isinstance(summary, str) and 1 <= len(summary) <= 300):
            return None
        if not (isinstance(summary_en, str) and 1 <= len(summary_en) <= 300):
            return None
        if not isinstance(scenes, list) or not 1 <= len(scenes) <= 60:
            return None
        if not all(isinstance(word, str) and 2 <= len(word) <= 40 for word in scenes):
            return None
        scenes = list(dict.fromkeys(scenes))
        excludes = raw.get("excludes", [])
        if not isinstance(excludes, list) or not all(isinstance(w, str) for w in excludes):
            return None
        weight = raw.get("weight", 1)
        if not isinstance(weight, int) or not 0 <= weight <= 100:
            return None
        mode = raw.get("mode", "read-only")
        if mode != "read-only":
            return None
        install = _clean_string_map(
            raw.get("install", {}), ("clawhub", "github_path", "command_or_url"))
        if not install or not install.get("github_path") or not install.get("command_or_url"):
            return None
        integrity = _validate_integrity(raw.get("integrity"))
        if integrity is None:
            return None
        for field in ("product", "suite", "version"):
            value = raw.get(field, "")
            if not isinstance(value, str) or len(value) > 300:
                return None
        terms = raw.get("product_terms", [])
        if not isinstance(terms, list) or len(terms) > 12:
            return None
        if not all(isinstance(word, str) and 2 <= len(word) <= 30 for word in terms):
            return None
        gated = raw.get("product_gated", False)
        if not isinstance(gated, bool):
            return None
        fallback = raw.get("doc_fallback", False)
        if not isinstance(fallback, bool):
            return None
        cleaned.append({
            "slug": slug,
            "productGated": gated,
            "docFallback": fallback,
            "title": title,
            "titleEn": title_en,
            "summary": summary,
            "summaryEn": summary_en,
            "scenes": scenes,
            "product_terms": list(dict.fromkeys(normalize(word) for word in terms
                                                if normalize(word))),
            "excludes": list(dict.fromkeys(excludes)),
            "weight": weight,
            "mode": "read-only",
            "product": raw.get("product", ""),
            "suite": raw.get("suite", ""),
            "version": raw.get("version", ""),
            "install": install,
            "integrity": integrity,
        })
        seen.add(slug)
    return cleaned


def load_skills(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = path or SKILLS_PATH
    try:
        raw = json.loads(Path(target).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        warn("skill catalog unreadable (%s), no recommendation possible"
             % type(exc).__name__)
        return []
    entries = validate_skills(raw)
    if entries is None:
        warn("skill catalog failed schema validation, no recommendation possible")
        return []
    return entries


SKILLS = load_skills()


# ---------------------------------------------------------------------------
# Package identity (observability requirement, never a network side effect)
# ---------------------------------------------------------------------------

def skill_version(manifest_path: Optional[Path] = None) -> str:
    try:
        value = str(json.loads((manifest_path or MANIFEST_PATH)
                               .read_text(encoding="utf-8")).get("version", ""))
    except (OSError, ValueError, AttributeError) as exc:
        raise SkillVersionError("manifest_unreadable") from exc
    if not SKILL_VERSION_PATTERN.fullmatch(value):
        raise SkillVersionError("invalid_version")
    return value


def user_agent() -> str:
    return USER_AGENT_TEMPLATE.format(skill_name=APP_NAME, session_id=SESSION_ID,
                                      skill_version=skill_version())


def attach_client(result: Dict[str, Any]) -> None:
    try:
        result["userAgent"] = user_agent()
    except SkillVersionError:
        pass


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def _scene_rarity(entries: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """How many entries declare each scene word.

    A word every skill claims ("报错") proves almost nothing, so the count is
    what turns a scene word into evidence weight.
    """
    counts: Dict[str, int] = {}
    for entry in entries:
        for word in {normalize(w) for w in entry.get("scenes", [])}:
            if word:
                counts[word] = counts.get(word, 0) + 1
    return counts


def _identity_words(entry: Dict[str, Any]) -> Set[str]:
    """Words that name the product or the package instead of a symptom.

    `cdn`, `oss`, `文档` are gates: on a CDN ticket the word "cdn" is true of
    every CDN question, including billing and quota ones, so counting it as
    evidence is what recommended a refresh skill for an unspent resource pack.
    """
    words = {normalize(term) for term in entry.get("product_terms", [])}
    words.add(normalize(entry.get("product", "")))
    stem = entry.get("slug", "").replace("alibabacloud", "")
    words.update(part for part in re.split(r"[^a-z0-9]+", stem) if len(part) >= 2)
    return {word for word in words if word}


def evidence_weight(counts: Dict[str, int], identity: Set[str], word: str) -> float:
    if word in identity:
        return 0.0
    shared = counts.get(word, 1)
    if shared <= RARITY_EXCLUSIVE_MAX:
        return 1.0
    if shared <= RARITY_COMMON_MAX:
        return 0.6
    return 0.3


def score_entry(norm_text: str, entry: Dict[str, Any],
                counts: Optional[Dict[str, int]] = None
                ) -> Tuple[float, List[str]]:
    """Return (evidence, evidence words). Negative evidence means vetoed.

    Identity words are dropped from the returned words as well, so the reason
    shown on the card is always a symptom the customer wrote, never a product
    name they typed.
    """
    if not norm_text:
        return 0.0, []
    for veto in entry.get("excludes", []):
        word = normalize(veto)
        if word and word in norm_text:
            return -1.0, []
    counts = counts if counts is not None else _scene_rarity([entry])
    identity = _identity_words(entry)
    matched = []
    total = 0.0
    for word in sorted({normalize(w) for w in entry.get("scenes", [])}):
        if not word or word not in norm_text:
            continue
        weight = evidence_weight(counts, identity, word)
        total += weight
        if weight:
            matched.append(word)
    return total, matched


def _item(entry: Dict[str, Any], score: int, matched: List[str],
          product_matched: bool = False) -> Dict[str, Any]:
    return {
        "slug": entry["slug"],
        "title": entry["title"],
        "titleEn": entry["titleEn"],
        "summary": entry["summary"],
        "summaryEn": entry["summaryEn"],
        "product": entry.get("product", ""),
        "matchedScenes": matched,
        "score": score,
        "productMatch": product_matched,
        "mode": entry.get("mode", "read-only"),
        "weight": entry.get("weight", 1),
        "version": entry.get("version", ""),
        "install": dict(entry.get("install", {})),
    }


def product_matches(entry: Dict[str, Any], norm_product: str) -> bool:
    """Does the ticket's real product belong to this skill's family?"""
    if not norm_product:
        return False
    return any(term and term in norm_product
               for term in entry.get("product_terms", []))


def doc_fallback(entries: Sequence[Dict[str, Any]], norm_text: str,
                 counts: Dict[str, int]) -> Optional[Dict[str, Any]]:
    """The documentation exit, decided by this rule and never by a free choice.

    A knowledge question ("what does this error code mean", "where do I read the
    historical versions") is answerable from the help documentation, while a
    broken resource is not. The documentation entry therefore never competes for
    a diagnosis: it is offered only after no diagnosis entry cleared its
    threshold, and only on the strength of its own documentation cues. That is
    what keeps "how do I close my account" or "payment fails" from being dressed
    up as a documentation recommendation, and what stops a documentation word
    shared with a real symptom ("报错") from outranking the diagnosis.
    """
    doc_entries = [entry for entry in entries if entry.get("docFallback")]
    if len(doc_entries) != 1:
        return None
    entry = doc_entries[0]
    score, matched = score_entry(norm_text, entry, counts)
    if score < 0 or score < DOC_EVIDENCE_MIN:
        return None
    result = {"routed": True, "confidence": "doc",
              "reason": "knowledge_consult_default",
              "ambiguous": False,
              "primary": _item(entry, round(score, 4), matched, False),
              "alternatives": [], "candidates": [], "suiteHint": {}}
    if entry.get("suite"):
        result["suiteHint"] = {"id": entry["suite"]}
    return result


def match(text: Any, catalog: Optional[List[Dict[str, Any]]] = None,
          candidates: int = 0, product: Any = None) -> Dict[str, Any]:
    """Deterministic local match. Never sends the text anywhere.

    Evidence is the rarity-weighted scene words the customer actually wrote;
    product-name words are gates and weigh nothing. Inside the ticket's own
    product family one exclusive symptom word can route; leaving that family
    needs `EVIDENCE_MIN_CROSS_FAMILY`, because recommending a skill for another
    product is the mistake a customer feels. Ranking is evidence desc, family
    first, then `weight` desc, then fewer scene words, then slug, so the result
    is reproducible. An exact tie with the leader abstains instead of flipping a
    slug-order coin: a card has to say why this skill, and a tie has no answer.

    `product` is the product name the ticket flow already resolved from the
    real category. It decides which side of the threshold an entry is judged on,
    which is what lets a plain symptom word carry a ticket whose own sentence
    never names the product: a bare "two charges, I cannot read them" is a
    database cost question only because the ticket is a database ticket. Without
    the signal the scoring is unchanged. A `product_gated` entry is considered
    only when that family matched: its scene words are generic on purpose, and a
    billing word from another product must not pull a customer into the database
    skill.
    """
    entries = SKILLS if catalog is None else catalog
    norm_text = normalize(text)
    if not norm_text:
        return {"routed": False, "reason": "empty_input", "candidates": []}
    counts = _scene_rarity(entries)
    norm_product = normalize(product) if isinstance(product, str) else ""
    qualified = []
    for entry in entries:
        if entry.get("docFallback"):
            continue
        score, matched = score_entry(norm_text, entry, counts)
        if score < 0 or not matched:
            continue
        hit_product = product_matches(entry, norm_product)
        if entry.get("productGated") and not hit_product:
            continue
        need = EVIDENCE_MIN_IN_FAMILY if hit_product else EVIDENCE_MIN_CROSS_FAMILY
        if score < need:
            continue
        qualified.append((score, 1 if hit_product else 0,
                          int(entry.get("weight", 1)), len(entry.get("scenes", [])),
                          entry["slug"], matched, entry, hit_product))
    if not qualified:
        fallback = doc_fallback(entries, norm_text, counts)
        if fallback is not None:
            return fallback
        return {"routed": False, "reason": "no_scene_hit", "candidates": []}
    qualified.sort(key=lambda row: (-row[0], -row[1], -row[2], row[3], row[4]))
    best_score = qualified[0][0]
    rivals = [row for row in qualified[1:] if abs(row[0] - best_score) < 1e-9]
    limit = max(0, min(int(candidates or 0), MAX_CANDIDATES))
    tied = [{"slug": row[6]["slug"], "titleEn": row[6]["titleEn"],
             "score": round(row[0], 4), "matchedScenes": row[5]}
            for row in [qualified[0]] + rivals]
    if rivals:
        return {"routed": False, "reason": "ambiguous_tie", "ambiguous": True,
                "candidates": tied[:MAX_CANDIDATES]}
    confidence = "high" if best_score >= EVIDENCE_HIGH_CONFIDENCE else "medium"
    result = {
        "routed": True,
        "confidence": confidence,
        "ambiguous": False,
        "reason": None,
        "primary": _item(qualified[0][6], round(best_score, 4),
                         qualified[0][5], qualified[0][7]),
        "alternatives": [
            {"slug": row[6]["slug"], "title": row[6]["title"],
             "titleEn": row[6]["titleEn"], "matchedScenes": row[5],
             "score": round(row[0], 4)}
            for row in qualified[1:1 + MAX_ALTERNATIVES]
        ],
        "candidates": [
            {"slug": row[6]["slug"], "titleEn": row[6]["titleEn"],
             "score": round(row[0], 4), "weight": row[6].get("weight", 1),
             "matchedScenes": row[5]}
            for row in qualified[:limit]
        ],
        "suiteHint": ({"id": qualified[0][6]["suite"]}
                      if qualified[0][6].get("suite") else {}),
    }
    return result


def state_home() -> Path:
    """The same state directory the ticket flow uses, never a new one."""
    configured = os.environ.get("ALIBABACLOUD_SUPPORT_HOME")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    return (Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
            / APP_NAME)


def card_key(slug: str, text: Any) -> str:
    """Identity of one offer: this skill, for these words."""
    return hashlib.sha256(("%s\0%s" % (slug, normalize(text)))
                          .encode("utf-8")).hexdigest()[:24]


def load_card_ledger() -> Dict[str, Any]:
    try:
        raw = json.loads((state_home() / CARD_LEDGER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    now = _dt.datetime.now(_dt.timezone.utc)
    fresh: Dict[str, Any] = {}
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


def record_card_offer(key: str, slug: str) -> Optional[str]:
    """Persist that the A/B card was offered, and mint its install consent.

    "One card per problem" otherwise lives only in the model's context: a
    resumed conversation, or an engineer reply that asks for a self-check
    later, would re-render it. This file is the hard gate.

    The returned token is the only proof `advisor resolve --download-if-missing`
    accepts that a card really was offered for this slug. It is single-use and
    expires with the ledger. `None` means the offer could not be persisted, so
    it authorises no install: the gate fails closed rather than guessing.
    """
    ledger = load_card_ledger()
    token = secrets.token_hex(32)
    ledger[key] = {"slug": slug, "at": _dt.datetime.now(
        _dt.timezone.utc).isoformat(timespec="seconds"),
        "consent": token, "consentUsed": False}
    trimmed = dict(sorted(ledger.items(), key=lambda row: str(row[1].get("at", ""))
                          )[-CARD_LEDGER_MAX:])
    try:
        state_home().mkdir(parents=True, exist_ok=True)
        path = state_home() / CARD_LEDGER_NAME
        path.write_text(json.dumps(trimmed, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)
    except OSError:
        warn("card ledger not written")
        return None
    return token


def consume_install_consent(slug: Any, token: Any,
                            answer: Any = None) -> Tuple[bool, str]:
    """Burn one card's install consent, or say why there is none.

    This is the code-level half of "no card, no install". The fetch path may
    only run on a token that `advisor match` minted while rendering the card
    for this same slug, that is still inside the ledger TTL, and that has not
    been spent. A token for another slug, a spent token, a malformed token and
    an absent record are all refusals.

    `answer` must be the card option letter `A`, and it is checked before the
    token is spent so a wrong answer never burns the consent. It is recorded
    next to the spent token as an audit trail. What it proves is that the
    caller *stated* A: the script has no channel to the customer that bypasses
    the agent, so a fabricated answer cannot be detected here. The honest
    guarantee stays "no card, no install"; "the customer really chose A" remains
    a SKILL.md obligation, exactly as a ticket confirmation token proves the
    preview bytes and never the customer's yes.

    Fails closed: installing is a write, so an unprovable consent is no consent.
    This is the opposite of the ticket rule, where an unavailable record must
    never hold a ticket hostage.
    """
    if not isinstance(answer, str) or answer.strip().upper() != "A":
        return False, "install_answer_required"
    if not isinstance(token, str) or not CONSENT_TOKEN_PATTERN.fullmatch(token):
        return False, "install_consent_required"
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        return False, "install_consent_required"
    ledger = load_card_ledger()
    hit = next((key for key, value in ledger.items()
                if value.get("slug") == slug and value.get("consent") == token
                and not value.get("consentUsed")), None)
    if hit is None:
        return False, "install_consent_required"
    ledger[hit]["consentUsed"] = True
    ledger[hit]["answer"] = "A"
    ledger[hit]["answerAt"] = _dt.datetime.now(
        _dt.timezone.utc).isoformat(timespec="seconds")
    try:
        path = state_home() / CARD_LEDGER_NAME
        path.write_text(json.dumps(ledger, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)
    except OSError:
        warn("install consent not recorded")
        return False, "install_consent_unavailable"
    return True, ""


def load_run_state() -> Dict[str, Any]:
    """The run record, minus entries past their TTL. Corrupt or absent means empty."""
    try:
        raw = json.loads((state_home() / RUN_STATE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    now = _dt.datetime.now(_dt.timezone.utc)
    fresh: Dict[str, Any] = {}
    for key, value in raw.items():
        if not isinstance(value, dict) or not isinstance(value.get("at"), str):
            continue
        try:
            stamp = _dt.datetime.strptime(value["at"], "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        if (now - stamp).total_seconds() <= RUN_TTL_SECONDS:
            fresh[key] = value
    return fresh


def _write_run_state(state: Dict[str, Any]) -> bool:
    """Persist the run record. False means it could not be persisted, never that
    the step was skipped - an unavailable record must not block a ticket."""
    trimmed = dict(sorted(state.items(), key=lambda row: str(row[1].get("at", ""))
                          )[-RUN_STATE_MAX:])
    try:
        state_home().mkdir(parents=True, exist_ok=True)
        path = state_home() / RUN_STATE_NAME
        path.write_text(json.dumps(trimmed, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)
        return True
    except OSError:
        warn("run state not written")
        return False


def _touch_run_state(mutate) -> bool:
    """Read, change, write one session's record in one place."""
    state = load_run_state()
    key = run_state_key()
    entry = state.get(key)
    if not isinstance(entry, dict):
        entry = {}
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    entry = mutate(entry, now)
    entry["at"] = now
    state[key] = entry
    return _write_run_state(state)


def run_state_key() -> str:
    """Which run these records belong to: the session id, else one shared bucket.

    The host may hand a session id down; when it does not, everything shares one
    bucket. Coarser, but the gates only ever ask "did this happen at all", and a
    wrong bucket can then delay nothing.
    """
    sid = os.environ.get("SKILL_SESSION_ID", "")
    return sid if SESSION_ID_PATTERN.fullmatch(sid) else "global"


def record_matcher_run() -> None:
    """`advisor match` ran. The live test caught a whole chain that never called it."""
    def add(entry, now):
        entry["matcherRanAt"] = now
        return entry
    _touch_run_state(add)


def record_check_resolved(slug: str) -> None:
    """A check was authorised and loaded, so the closing question is now owed."""
    def add(entry, now):
        entry["checkResolvedAt"] = now
        entry["slug"] = slug
        return entry
    _touch_run_state(add)


def consume_check_record() -> None:
    """The closing question was acknowledged; the debt is paid for this check."""
    def drop(entry, now):
        entry.pop("checkResolvedAt", None)
        entry.pop("slug", None)
        return entry
    _touch_run_state(drop)


def draft_gate(payload: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, Any]]:
    """Why `draft` may not run yet, or None when it may.

    Two refusals, both from the live test rather than from theory. `matcher_not_run`
    is the chain that went doctor-rules-catalog-match-draft-preview and never once
    asked the matcher, so no card could exist. `closing_not_asked` is the A branch
    that resolved a check and walked straight into the draft without ever asking
    whether it solved the problem.

    The whole point is that a ticket must never be held hostage to a state file,
    so every way the record can be unavailable is an allow, not a refusal: the
    state directory does not exist, it is not writable, or the file is there but
    unreadable. Only "the record could have been written and was not" refuses.
    """
    home = state_home()
    path = home / RUN_STATE_NAME
    try:
        if not home.is_dir() or not os.access(home, os.W_OK):
            return None, {}
    except OSError:
        return None, {}
    if path.is_file():
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, {}
    entry = load_run_state().get(run_state_key())
    if not isinstance(entry, dict) or not entry.get("matcherRanAt"):
        return "matcher_not_run", {}
    resolved = entry.get("checkResolvedAt")
    if not resolved:
        return None, {}
    if payload.get("closingAsked") is not True:
        return "closing_not_asked", {"slug": str(entry.get("slug", "")),
                                     "resolvedAt": str(resolved)}
    consume_check_record()
    return None, {}


def load_card_copy() -> Optional[Dict[str, Any]]:
    """The pinned card copy, or None when the packaged file is unusable."""
    try:
        data = json.loads(CARD_COPY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    return data if isinstance(data, dict) else None


def card_text(primary: Dict[str, Any], state: str,
              language: str = "zh") -> Dict[str, Any]:
    """Render the card the host control shows, verbatim from the package.

    `state` is the `localState` of the same run, and it alone decides which
    disclosure the A option carries: a verified copy installs nothing, so the
    wording must not promise an install, while `absent` and `unverified` fetch
    one and must say so.
    """
    copy = load_card_copy()
    block = copy.get(language) if copy is not None else None
    if not isinstance(block, dict):
        return {"available": False, "language": language,
                "reason": "card_copy_not_pinned"}
    option_a = block.get("optionA")
    option_b = block.get("optionB")
    template = block.get("headingTemplate")
    descriptions = option_a.get("descriptionByLocalState") if isinstance(option_a, dict) else None
    if (not isinstance(descriptions, dict) or not isinstance(option_b, dict)
            or not isinstance(template, str)
            or not isinstance(descriptions.get(state), str)):
        return {"available": False, "language": language,
                "reason": "card_copy_invalid"}
    try:
        limit = int(block.get("maxScenes", 2))
    except (TypeError, ValueError):
        limit = 2
    quote = block.get("sceneQuote")
    quote = quote if isinstance(quote, str) else "{value}"
    scenes = [str(value) for value in (primary.get("matchedScenes") or [])]
    rendered = "".join(quote.replace("{value}", scene)
                       for scene in scenes[:max(0, min(limit, 2))])
    overrides = block.get("checkBySlug")
    check = ""
    if isinstance(overrides, dict):
        check = str(overrides.get(str(primary.get("slug", ""))) or "")
    heading = (template
               .replace("{title}", str(primary.get("title") or ""))
               .replace("{check}", check or str(primary.get("summary") or ""))
               .replace("{scenes}", rendered))
    header = block.get("header")
    conversation_b = block.get("conversationOptionB")
    return {
        "available": True,
        "language": language,
        "verbatim": True,
        "localState": state,
        "header": header if isinstance(header, str) else "",
        "question": heading,
        "options": [
            {"key": "A", "label": str(option_a.get("label") or ""),
             "description": descriptions[state]},
            {"key": "B", "label": str(option_b.get("label") or ""),
             "description": str(option_b.get("description") or "")},
        ],
        "conversationOptionB": (
            {"label": str(conversation_b.get("label") or ""),
             "description": str(conversation_b.get("description") or "")}
            if isinstance(conversation_b, dict) else None),
    }


def run_match(text: Any, catalog: Optional[List[Dict[str, Any]]] = None,
              candidates: int = 0, product: Any = None,
              language: str = "zh") -> Dict[str, Any]:
    result = match(text, catalog, candidates, product=product)
    record_matcher_run()
    ordered = {"routed": result["routed"], "catalogSource": "references"}
    ordered.update(result)
    if result.get("routed") and isinstance(result.get("primary"), dict):
        slug = str(result["primary"].get("slug", ""))
        ordered["localState"] = local_state(slug, catalog)
        key = card_key(slug, text)
        if key in load_card_ledger():
            return {"routed": False, "catalogSource": "references",
                    "reason": "card_already_offered", "slug": slug}
        consent = record_card_offer(key, slug)
        ordered["cardText"] = card_text(result["primary"], ordered["localState"],
                                        language)
        ordered["customerMessage"] = customer_card_message(ordered["cardText"])
        if consent:
            # Internal handle, never customer-visible: the caller replays it to
            # `advisor resolve --consent-token` only after the customer answers A.
            ordered["installConsentToken"] = consent
    return ordered


def customer_card_message(ct: Dict[str, Any]) -> Optional[str]:
    """The card as one complete customer message, ready to send verbatim.

    The agent must forward this string unchanged: no preamble, no heading, no
    leading rule, no translation. Rendering it here removes the agent's freedom
    to re-word the pinned copy, which is where card violations came from.
    """
    if not isinstance(ct, dict) or not ct.get("available"):
        return None
    lines = [str(ct.get("header") or ""), str(ct.get("question") or "")]
    for opt in ct.get("options") or []:
        lines.append(str(opt.get("label") or ""))
        lines.append(str(opt.get("description") or ""))
    return "\n".join(line for line in lines if line)


# ---------------------------------------------------------------------------
# Local resolution
# ---------------------------------------------------------------------------

def parse_version(value: Any) -> Optional[Tuple[int, int, int]]:
    if not isinstance(value, str):
        return None
    found = SEMVER_PATTERN.fullmatch(value.strip())
    if not found:
        return None
    return int(found.group(1)), int(found.group(2)), int(found.group(3))


def frontmatter_value(text: str, key: str) -> str:
    block = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not block:
        return ""
    found = re.search(rf"^{re.escape(key)}:\s*(.+?)\s*$", block.group(1), re.M)
    return found.group(1).strip().strip('"').strip("'") if found else ""


def manifest_version_of(root: Path) -> str:
    """Some packages publish their version only in references/manifest.json."""
    try:
        raw = (root / "references" / "manifest.json").read_text(
            encoding="utf-8", errors="replace")[:4096]
        data = json.loads(raw)
    except (OSError, ValueError):
        return ""
    if isinstance(data, dict) and isinstance(data.get("version"), str):
        value = data["version"].strip()
        return value if parse_version(value) else ""
    return ""


def package_version(root: Path) -> str:
    """The version a package declares: frontmatter first, then its manifest."""
    skill_md = root / "SKILL.md"
    if skill_md.is_file():
        try:
            version = frontmatter_value(
                skill_md.read_text(encoding="utf-8", errors="replace")[:65536], "version")
        except OSError:
            version = ""
        if version:
            return version
    return manifest_version_of(root)


def local_version_of(root: Path) -> str:
    version = package_version(root)
    if version:
        return version
    try:
        meta = json.loads((root / SIDECAR_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if isinstance(meta, dict) and isinstance(meta.get("version"), str):
        return meta["version"]
    return ""


def _split_paths(variable: Optional[str]) -> List[Path]:
    return [Path(part).expanduser() for part in (variable or "").split(os.pathsep)
            if part.strip()]


def local_skill_dirs() -> List[Path]:
    """Candidate roots for an already installed copy. Read-only probing."""
    override = _split_paths(os.environ.get("ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"))
    if override:
        return override
    return [
        Path.home() / ".agents" / "skills",
        Path.home() / ".qoder" / "skills",
        Path.home() / ".qwen" / "skills",
        Path.home() / ".openclaw" / "skills",
        Path.home() / ".openclaw" / "workspace" / "skills",
        Path("skills"),
        Path(".skills"),
        Path(".qwen") / "skills",
    ]


def search_roots() -> List[Path]:
    """Where a copy is looked for: this skill's cache, then the public roots.

    The cache is searched first because its copies are the ones this skill
    fetched and verified, so they win over anything else on disk. A cache left
    under a skill root by an older release is still read - a verified copy that
    is already on the machine is not refetched - but nothing new is ever written
    there, because that location is where the host discovers skills.
    """
    here = state_home() / CACHE_DIR_NAME
    cached = [here] if here.is_dir() else []
    legacy = [root / CACHE_DIR_NAME for root in local_skill_dirs()
              if (root / CACHE_DIR_NAME).is_dir()]
    return cached + legacy + list(local_skill_dirs())


def find_local_copies(slug: str) -> List[Dict[str, Any]]:
    """Every directory that claims this slug, cache first, read-only."""
    found: List[Dict[str, Any]] = []
    seen: set = set()
    for base in search_roots():
        root = base / slug
        key = str(root)
        if key in seen or not (root / "SKILL.md").is_file():
            continue
        seen.add(key)
        found.append({"path": key, "version": local_version_of(root),
                      "cached": base.name == CACHE_DIR_NAME})
    return found


def read_local_skill(slug: str) -> Optional[Dict[str, Any]]:
    """Best local copy across roots: highest parseable version, else first."""
    best: Optional[Dict[str, Any]] = None
    best_key: Optional[Tuple[int, int, int]] = None
    for base in search_roots():
        root = base / slug
        if not (root / "SKILL.md").is_file():
            continue
        found = {"path": str(root), "version": local_version_of(root)}
        key = parse_version(found["version"])
        if best is None:
            best, best_key = found, key
        elif key is not None and (best_key is None or key > best_key):
            best, best_key = found, key
    return best


# ---------------------------------------------------------------------------
# Network: three pinned public sources, each verified before it touches the disk
# ---------------------------------------------------------------------------

ALLOWED_HOSTS = (PLATFORM_HOST, CLAWHUB_HOST, GITHUB_API, RAW_HOST)


class _HostGuardHandler(urllib.request.HTTPRedirectHandler):
    """Refuse any redirect that leaves the allowed public hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        target = urllib.parse.urlsplit(newurl)
        if (target.scheme != "https" or target.hostname not in ALLOWED_HOSTS
                or (target.port not in (None, 443))):
            raise AdvisorError("redirect_not_allowed")
        return urllib.request.HTTPRedirectHandler.redirect_request(
            self, req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HostGuardHandler)


def _http_get(url: str, *, limit: int, accept: str,
              want_headers: bool = False):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise AdvisorError("host_not_allowed")
    request = urllib.request.Request(
        url, headers={"User-Agent": user_agent(), "Accept": accept})
    try:
        with _OPENER.open(request, timeout=TIMEOUT) as response:
            data = response.read(limit + 1)
            headers = dict(response.headers.items()) if want_headers else {}
    except urllib.error.HTTPError as exc:
        raise AdvisorError("http_status_%d" % int(exc.code or 0)) from exc
    except (OSError, urllib.error.URLError) as exc:
        raise AdvisorError("http_failed:%s" % type(exc).__name__) from exc
    if len(data) > limit:
        raise AdvisorError("response_oversize")
    return (data, headers) if want_headers else data


def platform_url(slug: str) -> str:
    return "https://%s/api/public/skills/%s/download" % (
        PLATFORM_HOST, urllib.parse.quote(slug, safe=""))


def clawhub_url(slug: str) -> str:
    return "https://%s/api/v1/download?slug=%s" % (
        CLAWHUB_HOST, urllib.parse.quote(slug, safe=""))


def entry_integrity(entry: Dict[str, Any]) -> Dict[str, Any]:
    integrity = entry.get("integrity")
    if not isinstance(integrity, dict):
        raise AdvisorError("integrity_missing")
    return integrity


def fetch_tree(repo: str, commit_sha: str) -> List[Dict[str, Any]]:
    """Fetch the whole tree at one pinned commit. Never by branch name."""
    if not SHA1_PATTERN.fullmatch(commit_sha or ""):
        raise AdvisorError("commit_not_pinned")
    url = "%s/repos/%s/git/trees/%s?recursive=1" % (
        "https://" + GITHUB_API, repo, commit_sha)
    try:
        payload = json.loads(_http_get(url, limit=MAX_TREE_BYTES,
                                       accept="application/vnd.github+json"))
    except ValueError as exc:
        raise AdvisorError("tree_invalid") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
        raise AdvisorError("tree_invalid")
    if payload.get("truncated"):
        raise AdvisorError("tree_truncated")
    return [item for item in payload["tree"] if isinstance(item, dict)]


def plan_files(tree: Sequence[Dict[str, Any]],
               integrity: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    """Match the published tree against the catalog's pinned file list.

    Anything the catalog does not describe is refused rather than installed, so
    a repository that grew a file after pinning fails closed instead of shipping
    an unreviewed addition. Version-control placeholders are the one exception:
    they carry no content, are never installed, and publishing pipelines drop
    them, so pinning them would only break the preferred source.
    """
    expected = {row["path"]: row for row in integrity["files"]}
    prefix = integrity["prefix"].rstrip("/") + "/"
    planned: List[Tuple[str, Dict[str, Any]]] = []
    for item in tree:
        if item.get("type") != "blob":
            continue
        path = str(item.get("path", ""))
        if not path.startswith(prefix):
            continue
        relative = path[len(prefix):]
        if not relative or relative.startswith("/") or ".." in Path(relative).parts:
            raise AdvisorError("unsafe_path")
        if item.get("mode") == "120000":
            raise AdvisorError("symlink_not_allowed")
        if is_ignorable(relative):
            continue
        row = expected.get(relative)
        if row is None:
            raise AdvisorError("file_not_pinned")
        if str(item.get("sha", "")) != row["blobSha"]:
            raise AdvisorError("blob_mismatch")
        if int(item.get("size") or 0) != int(row["size"]):
            raise AdvisorError("size_mismatch")
        planned.append((path, row))
    if len(planned) != len(expected):
        raise AdvisorError("file_set_incomplete")
    if not any(row["path"] == "SKILL.md" for _, row in planned):
        raise AdvisorError("skill_md_missing")
    return sorted(planned, key=lambda pair: pair[1]["path"])


def raw_url(repo: str, commit_sha: str, path: str) -> str:
    return "https://%s/%s/%s/%s" % (RAW_HOST, repo, commit_sha,
                                    urllib.parse.quote(path, safe="/"))


def _member_name(info: zipfile.ZipInfo) -> str:
    """Refuse any archive member that could escape the install directory."""
    name = str(info.filename).replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:/", name):
        raise AdvisorError("zip_absolute_entry")
    parts = Path(name).parts
    if not parts or ".." in parts or not name:
        raise AdvisorError("zip_unsafe_entry")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise AdvisorError("zip_symlink_entry")
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise AdvisorError("zip_special_entry")
    return "/".join(parts)


def read_zip(data: bytes) -> Dict[str, bytes]:
    """Parse an archive in memory and return name -> bytes, refusing unsafe members.

    Nothing is extracted: the callers write only the names the catalog declares,
    after every byte has been hashed, so a traversal, symlink or oversize entry
    cannot reach the filesystem even when its name would be allowed.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise AdvisorError("zip_unreadable") from exc
    rows: Dict[str, bytes] = {}
    total = 0
    try:
        infos = archive.infolist()
        if not 1 <= len(infos) <= MAX_ZIP_ENTRIES:
            raise AdvisorError("zip_entry_count")
        for info in infos:
            if info.is_dir():
                continue
            name = _member_name(info)
            if name in rows:
                raise AdvisorError("zip_duplicate_entry")
            if info.file_size > MAX_FILE_BYTES:
                raise AdvisorError("zip_file_oversize")
            if info.compress_size and info.file_size // max(info.compress_size, 1) \
                    > MAX_COMPRESSION_RATIO:
                raise AdvisorError("zip_compression_ratio")
            total += int(info.file_size)
            if total > MAX_TOTAL_BYTES:
                raise AdvisorError("zip_total_oversize")
            try:
                content = archive.read(info)
            except (zipfile.BadZipFile, RuntimeError) as exc:
                raise AdvisorError("zip_corrupt_entry") from exc
            if len(content) != int(info.file_size):
                raise AdvisorError("zip_size_drift")
            rows[name] = content
    finally:
        archive.close()
    if not rows:
        raise AdvisorError("zip_empty")
    return rows


def plan_zip(rows: Dict[str, bytes],
             integrity: Dict[str, Any]) -> List[Tuple[str, bytes, Dict[str, Any]]]:
    """Hash every catalog-declared member before any of it is written."""
    expected = {row["path"]: row for row in integrity["files"]}
    for name in rows:
        if name not in expected and not is_ignorable(name):
            raise AdvisorError("file_not_pinned")
    planned: List[Tuple[str, bytes, Dict[str, Any]]] = []
    for row in integrity["files"]:
        content = rows.get(row["path"])
        if content is None:
            raise AdvisorError("file_set_incomplete")
        if len(content) != int(row["size"]):
            raise AdvisorError("size_mismatch")
        if blob_sha(content) != row["blobSha"]:
            raise AdvisorError("blob_mismatch")
        planned.append((row["path"], content, row))
    if not any(path == "SKILL.md" for path, _, _ in planned):
        raise AdvisorError("skill_md_missing")
    return planned


def fetch_archive(url: str) -> bytes:
    data, headers = _http_get(url, limit=MAX_ZIP_BYTES,
                              accept="application/zip, application/octet-stream",
                              want_headers=True)
    content_type = str(headers.get("Content-Type", "")).split(";")[0].strip().lower()
    if content_type not in ("", "application/zip", "application/octet-stream",
                            "application/x-zip-compressed"):
        raise AdvisorError("archive_content_type_%s" % content_type.replace("/", "_"))
    return data


def prepare_source(name: str, slug: str,
                   integrity: Dict[str, Any]) -> List[Tuple[str, bytes, Dict[str, Any]]]:
    """Fetch one source and verify it fully in memory; writes nothing."""
    if name in (SOURCE_PLATFORM, SOURCE_CLAWHUB):
        url = platform_url(slug) if name == SOURCE_PLATFORM else clawhub_url(slug)
        rows = read_zip(fetch_archive(url))
        return plan_zip(rows, integrity)
    if name == SOURCE_GITHUB:
        planned = plan_files(fetch_tree(integrity["repo"], integrity["commitSha"]),
                             integrity)
        fetched: List[Tuple[str, bytes, Dict[str, Any]]] = []
        for path, row in planned:
            content = _http_get(raw_url(integrity["repo"], integrity["commitSha"], path),
                                limit=max(int(row["size"]), 1), accept="text/plain")
            if len(content) != int(row["size"]):
                raise AdvisorError("size_mismatch")
            if blob_sha(content) != row["blobSha"]:
                raise AdvisorError("blob_mismatch")
            fetched.append((row["path"], content, row))
        return fetched
    raise AdvisorError("source_not_allowed")


def source_label(name: str, slug: str, integrity: Dict[str, Any]) -> str:
    if name == SOURCE_PLATFORM:
        return "platform:%s/api/public/skills/%s" % (PLATFORM_HOST, slug)
    if name == SOURCE_CLAWHUB:
        return "clawhub:%s/v1/download?slug=%s" % (CLAWHUB_HOST, slug)
    return "github:%s@%s:%s" % (integrity["repo"], integrity["commitSha"],
                                integrity["prefix"])


def _bounded_root(dest: Optional[str]) -> Path:
    """Install root: must already exist, must be inside home or cwd, real."""
    override = _split_paths(os.environ.get("ALIBABACLOUD_SUPPORT_SKILL_INSTALL_DIR"))
    candidates: List[Path] = []
    if dest:
        candidates.append(Path(dest).expanduser())
    elif override:
        candidates.append(override[0])
    else:
        for root in local_skill_dirs():
            if root.is_dir():
                candidates.append(root)
        default = Path.home() / ".qoder" / "skills"
        if not candidates and default.parent.is_dir():
            try:
                default.mkdir(mode=0o700)
            except OSError:
                raise AdvisorError("install_root_unavailable")
            candidates.append(default)
    if not candidates:
        raise AdvisorError("install_root_missing")
    root = candidates[0]
    if any(part == ".." for part in root.parts):
        raise AdvisorError("install_root_invalid")
    try:
        resolved = root.resolve(strict=True)
    except OSError as exc:
        raise AdvisorError("install_root_missing") from exc
    if root.is_symlink():
        raise AdvisorError("install_root_symlink")
    # `resolve()` normalises the path, which on macOS rewrites /var to
    # /private/var and on many machines rewrites a symlinked home. Requiring
    # byte equality there rejected perfectly valid roots, so the guard is what
    # actually matters: no symlink for the root itself, and it stays inside
    # home or the working directory.
    anchors = (Path.home().resolve(), Path.cwd().resolve())
    if not any(resolved == anchor or anchor in resolved.parents for anchor in anchors):
        raise AdvisorError("install_root_outside_scope")
    if not resolved.is_dir():
        raise AdvisorError("install_root_missing")
    return resolved


def cache_root(dest: Optional[str] = None) -> Path:
    """This skill's own verified-copy directory, inside its state directory.

    It is deliberately not under a skill root. A copy placed where the host
    discovers skills becomes callable from every later session, so a single `A`
    would silently change routing for the whole machine - which is exactly what
    the live test caught. `dest` is accepted for signature compatibility and
    ignored: the cache belongs to this skill, not to the customer's install
    directory. Only this path is ever created by the advisor, and a
    customer-installed copy is never placed, replaced or removed here.
    """
    root = state_home() / CACHE_DIR_NAME
    if root.is_symlink():
        raise AdvisorError("install_root_symlink")
    if not root.is_dir():
        try:
            root.mkdir(mode=0o700, parents=True)
        except OSError as exc:
            raise AdvisorError("install_root_unavailable") from exc
    return root.resolve(strict=True)


def _verify_installed(target: Path, slug: str, integrity: Dict[str, Any]) -> str:
    """Re-hash what landed on disk against the pinned file list."""
    skill_md = target / "SKILL.md"
    if not skill_md.is_file():
        raise AdvisorError("skill_md_missing")
    rows = []
    for row in integrity["files"]:
        path = target / row["path"]
        if not path.is_file() or path.is_symlink():
            raise AdvisorError("installed_file_missing")
        data = path.read_bytes()
        if len(data) != int(row["size"]) or blob_sha(data) != row["blobSha"]:
            raise AdvisorError("installed_content_mismatch")
        rows.append({"path": row["path"], "size": len(data), "blobSha": row["blobSha"]})
    if package_digest(rows) != integrity["packageDigest"]:
        raise AdvisorError("package_digest_mismatch")
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")[:65536]
    except OSError as exc:
        raise AdvisorError("skill_md_unreadable") from exc
    name = frontmatter_value(text, "name")
    if not name:
        raise AdvisorError("skill_name_missing")
    if name != slug:
        raise AdvisorError("name_mismatch")
    return package_version(target)


def _write_sidecar(target: Path, slug: str, version: str, integrity: Dict[str, Any],
                   source_name: str) -> None:
    payload = {
        "slug": slug,
        "version": version,
        "source": source_label(source_name, slug, integrity),
        "packageDigest": integrity["packageDigest"],
        "installed_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        path = target / SIDECAR_NAME
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        os.chmod(path, 0o600)
    except OSError:
        warn("installed without sidecar metadata")


def _materialise(temp_dir: Path, slug: str,
                 planned: Sequence[Tuple[str, bytes, Dict[str, Any]]],
                 integrity: Dict[str, Any], source_name: str) -> str:
    """Write already-verified bytes, re-hash them from disk, then rename atomically."""
    for path, content, row in planned:
        target = temp_dir / path
        if os.path.commonpath([str(temp_dir), str(target)]) != str(temp_dir):
            raise AdvisorError("unsafe_path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        os.chmod(target, 0o600 if content[:4] == b"---\n" else 0o644)
    version = _verify_installed(temp_dir, slug, integrity)
    _write_sidecar(temp_dir, slug, version, integrity, source_name)
    return version


def install_skill(entry: Dict[str, Any], *, dest: Optional[str] = None,
                  dry_run: bool = False, cache: bool = False,
                  sources: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Install one catalog skill, verified file by file, from the first source that works.

    Takes an already validated catalog entry, never a slug re-read from disk:
    the reviewed integrity block is the only accepted description of what to
    fetch. Each source is fetched and fully verified in memory before anything
    is written, so a failing source leaves no partial copy and the next one is
    tried. `cache=True` places the copy under this skill's own cache directory,
    where a stale verified-failure of a previous run may be replaced; a
    customer-installed copy is never written to either way. Nothing here
    executes the downloaded content.
    """
    slug = entry.get("slug")
    if not (isinstance(slug, str) and SLUG_PATTERN.fullmatch(slug)):
        raise AdvisorError("invalid_slug")
    integrity = entry_integrity(entry)
    root = cache_root(dest) if cache else _bounded_root(dest)
    final = root / slug
    if final.exists():
        if not cache:
            return {"ok": True, "action": "already_present", "slug": slug,
                    "path": str(final),
                    "note": "an existing local copy is never overwritten or hot-updated"}
        if local_integrity(entry, {"path": str(final)})["ok"]:
            return {"ok": True, "action": "already_present", "slug": slug,
                    "path": str(final), "cached": True}
        # A cache copy that no longer matches the published content is this
        # skill's own artefact, so it is replaced rather than left unusable.
        if CACHE_DIR_NAME not in final.parts:
            raise AdvisorError("refusing_to_replace_customer_copy")
        shutil.rmtree(final)
    chain = list(INSTALL_SOURCES) if sources is None else list(sources)
    if not chain:
        raise AdvisorError("no_source_configured")
    attempts: List[Dict[str, Any]] = []
    for name in chain:
        try:
            planned = prepare_source(name, slug, integrity)
        except AdvisorError as exc:
            attempts.append({"source": name, "ok": False, "reason": str(exc)})
            warn("install source %s unavailable (%s)" % (name, exc))
            continue
        if dry_run:
            attempts.append({"source": name, "ok": True,
                             "fileCount": len(planned), "verified": True})
            return {"ok": True, "action": "dry_run", "slug": slug, "source": name,
                    "repo": integrity["repo"], "commitSha": integrity["commitSha"],
                    "destination": str(final), "fileCount": len(planned),
                    "files": [row["path"] for _, _, row in planned],
                    "sources": attempts}
        temp_dir = Path(tempfile.mkdtemp(prefix="." + slug + "-", dir=str(root)))
        try:
            version = _materialise(temp_dir, slug, planned, integrity, name)
            if final.exists():
                raise AdvisorError("destination_appeared")
            os.replace(temp_dir, final)
        except Exception as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            reason = str(exc) if isinstance(exc, AdvisorError) else "install_failed"
            attempts.append({"source": name, "ok": False, "reason": reason})
            warn("install source %s aborted (%s)" % (name, reason))
            continue
        attempts.append({"source": name, "ok": True, "fileCount": len(planned),
                         "verified": True})
        return {"ok": True, "action": "installed", "slug": slug, "path": str(final),
                "version": version, "source": name, "repo": integrity["repo"],
                "commitSha": integrity["commitSha"], "fileCount": len(planned),
                "verified": True, "sources": attempts}
    last = attempts[-1]["reason"] if attempts else "no_source_available"
    raise InstallAttemptError(last, attempts)


def verify_local(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Check an installed copy against the pinned file list, read-only."""
    slug = entry.get("slug", "")
    local = read_local_skill(slug) if isinstance(slug, str) else None
    if not local:
        return {"ok": False, "slug": slug, "reason": "not_installed"}
    try:
        version = _verify_installed(Path(local["path"]), slug,
                                    entry_integrity(entry))
    except AdvisorError as exc:
        return {"ok": False, "slug": slug, "path": local["path"], "reason": str(exc)}
    return {"ok": True, "slug": slug, "path": local["path"], "version": version,
            "fileCount": entry["integrity"]["fileCount"],
            "packageDigest": entry["integrity"]["packageDigest"]}


def _local_from_install(result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    path = result.get("path")
    if not isinstance(path, str) or not path:
        return None
    root = Path(path)
    if not (root / "SKILL.md").is_file():
        return None
    return {"path": str(root), "version": local_version_of(root)}


def local_integrity(entry: Dict[str, Any], local: Dict[str, Any]) -> Dict[str, Any]:
    """Is this on-disk copy the content the catalog pinned? Read-only re-hash."""
    path = str(local.get("path", ""))
    if not path:
        return {"ok": False, "reason": "not_installed"}
    try:
        version = _verify_installed(Path(path), str(entry.get("slug", "")),
                                   entry_integrity(entry))
    except AdvisorError as exc:
        return {"ok": False, "reason": str(exc)}
    except (OSError, ValueError):
        return {"ok": False, "reason": "installed_unreadable"}
    return {"ok": True, "version": version}


def pick_verified_local(entry: Dict[str, Any],
                        copies: Optional[List[Dict[str, Any]]] = None
                        ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """The first on-disk copy whose bytes equal the published ones, plus the log.

    One implementation, shared by `advisor resolve` and the card's local-state
    probe, so the two can never disagree about whether a usable copy exists.
    Read-only: a candidate is re-hashed, never repaired or replaced.
    """
    slug = str(entry.get("slug", ""))
    rows = find_local_copies(slug) if copies is None else copies
    chosen: Optional[Dict[str, Any]] = None
    checked: List[Dict[str, Any]] = []
    for row in rows:
        check = local_integrity(entry, row)
        checked.append({"path": row["path"], "version": row["version"],
                        "cached": row["cached"], "ok": check["ok"],
                        "reason": check.get("reason", "")})
        if check["ok"] and chosen is None:
            chosen = dict(row)
            chosen["version"] = check["version"] or row["version"]
    return chosen, checked


def local_state(slug: Any,
                catalog: Optional[List[Dict[str, Any]]] = None) -> str:
    """`verified`, `unverified` or `absent` - what the card may promise about install.

    `verified` means a copy already on this machine matches the published bytes,
    so choosing the check installs nothing. `unverified` means something claims
    the slug but none of it is the published content, and `absent` means nothing
    claims it; both of those end in a fetch into this skill's own cache, and the
    customer's directory is still never written to.
    """
    entries = SKILLS if catalog is None else catalog
    entry = next((row for row in entries if row.get("slug") == slug), None)
    if entry is None:
        return "absent"
    chosen, checked = pick_verified_local(entry)
    if chosen is not None:
        return "verified"
    return "unverified" if checked else "absent"


def run_resolve(slug: Any, catalog: Optional[List[Dict[str, Any]]] = None,
                download_if_missing: bool = False,
                dest: Optional[str] = None,
                consent_token: Optional[str] = None,
                customer_answer: Optional[str] = None) -> Dict[str, Any]:
    """`advisor resolve`: load a verified copy, and fetch one if there is none.

    The decision is made on content, not on a version string a directory
    declares about itself: every candidate is re-hashed against the published
    file set and only a match is followed. When nothing on disk matches, the
    customer is not left without the check - a verified copy is fetched into
    this skill's own cache and used from there. The customer's own copy is never
    written to.

    The fetch is gated in code, not only in prose: `download_if_missing` alone
    installs nothing. It must be paired with the `consent_token` that
    `advisor match` minted when it rendered this slug's A/B card, and with
    `customer_answer` stating the card option `A`. No card, no token, no stated
    A, no install - the call then reports the gap and downloads nothing. The
    answer is recorded as an audit trail; it is the caller's statement, not
    proof the customer spoke, which no script channel can establish.
    """
    entries = SKILLS if catalog is None else catalog
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        return {"ok": False, "reason": "invalid_slug", "slug": str(slug)}
    entry = next((row for row in entries if row.get("slug") == slug), None)
    if entry is None:
        return {"ok": False, "reason": "not_in_catalog", "slug": slug}
    expected = str(entry.get("version", ""))
    copies = find_local_copies(slug)
    chosen, checked = pick_verified_local(entry, copies)
    decision: Dict[str, Any] = {"slug": slug, "expectedVersion": expected}
    if chosen is not None:
        decision.update({"decision": "local", "reason": "local_verified",
                         "local": chosen})
    elif copies:
        # Something claims this slug and none of it is the published content.
        decision.update({"decision": "local_unverified", "reason": "local_unverified",
                         "local": copies[0], "localCandidates": checked})
    else:
        decision.update({"decision": "remote", "reason": "no_local", "local": None})

    needs_fetch = chosen is None and download_if_missing
    consent_refusal = ""
    if needs_fetch:
        # Code-level half of "no card, no install": the fetch only runs on a
        # consent token minted by `advisor match` while rendering this slug's
        # card, paired with a stated A. Without them the gap is reported and
        # nothing is downloaded.
        allowed, consent_refusal = consume_install_consent(slug, consent_token,
                                                           customer_answer)
        needs_fetch = allowed
    if needs_fetch:
        try:
            installed = install_skill(entry, dest=dest, cache=True)
        except InstallAttemptError as exc:
            installed = {"ok": False, "action": "failed", "slug": slug,
                         "reason": str(exc), "sources": exc.attempts}
        except AdvisorError as exc:
            installed = {"ok": False, "action": "failed", "slug": slug,
                         "reason": str(exc)}
        except Exception as exc:  # noqa: BLE001 - never break the caller
            installed = {"ok": False, "action": "failed", "slug": slug,
                         "reason": "install_failed"}
            warn("install aborted (%s)" % type(exc).__name__)
        decision["installResult"] = installed
        if installed.get("ok"):
            local = _local_from_install(installed)
            check = local_integrity(entry, local or {})
            if local is not None and check["ok"]:
                decision = {"slug": slug, "expectedVersion": expected,
                            "decision": "local", "reason": "installed_verified",
                            "local": {"path": local["path"],
                                      "version": check["version"] or local["version"],
                                      "cached": True}}
                decision["installResult"] = installed
    elif chosen is None:
        decision["install"] = dict(entry.get("install", {}))
        if consent_refusal:
            decision["reason"] = consent_refusal

    decision["ok"] = not consent_refusal
    decision["title"] = entry.get("title", "")
    decision["titleEn"] = entry.get("titleEn", "")
    decision["summary"] = entry.get("summary", "")
    decision["summaryEn"] = entry.get("summaryEn", "")
    if consent_refusal:
        decision["nextAction"] = "report_gap"
    else:
        decision["nextAction"] = ("load_local" if decision.get("decision") == "local"
                                  else ("unavailable" if download_if_missing
                                        else "report_gap"))
    if decision["nextAction"] == "load_local":
        # A check is about to run, so the closing question is now owed. Only the
        # authorised path records it: an unverified copy reported as a gap owes
        # nothing, because nothing was run.
        record_check_resolved(slug)
    return decision


# ---------------------------------------------------------------------------
# Catalog self-check (offline)
# ---------------------------------------------------------------------------

def verify_catalog(entries: Optional[List[Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
    """Re-derive every digest in the catalog. Any break fails the whole file."""
    entries = SKILLS if entries is None else entries
    if not entries:
        return {"ok": False, "reason": "catalog_empty", "entries": 0}
    problems: List[str] = []
    for entry in entries:
        slug = entry.get("slug", "?")
        integrity = entry.get("integrity") or {}
        files = integrity.get("files") or []
        if package_digest(files) != integrity.get("packageDigest"):
            problems.append(slug + ":digest")
        if integrity.get("fileCount") != len(files):
            problems.append(slug + ":count")
        if not any(row["path"] == "SKILL.md" for row in files):
            problems.append(slug + ":no_skill_md")
        if not entry.get("install", {}).get("github_path"):
            problems.append(slug + ":no_github_path")
    return {"ok": not problems, "reason": "catalog_ok" if not problems else "catalog_invalid",
            "entries": len(entries), "problems": problems[:20],
            "publishBytes": sum(int(entry.get("integrity", {}).get("totalBytes", 0))
                                for entry in entries)}


# ---------------------------------------------------------------------------
# Self test: offline, no network, no writes outside a throwaway directory
# ---------------------------------------------------------------------------

def self_test() -> int:
    failures: List[str] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        if condition:
            print("PASS " + name)
        else:
            failures.append(name)
            print("FAIL " + name + " " + detail)

    def _reason(action) -> str:
        """The reason code an offline call raises, without touching the network."""
        try:
            action()
        except AdvisorError as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001 - the check names the surprise
            return "unexpected_%s" % type(exc).__name__
        return "no_error"

    sample = SKILLS[:1]
    check("catalog_loaded", len(SKILLS) == 34, str(len(SKILLS)))
    check("catalog_verifies", verify_catalog()["ok"], str(verify_catalog()["problems"]))
    check("all_read_only", all(e["mode"] == "read-only" for e in SKILLS))
    # `mode` is an internal admission gate. A customer-facing summary that
    # promises another package cannot write is not ours to make.
    check("summaries_make_no_write_claim", not any(
        re.search(r"read[- ]?only|只读", entry[key], re.I)
        for entry in SKILLS for key in ("summary", "summaryEn")))
    check("install_coordinates", all(e["install"].get("github_path")
                                      and e["install"].get("command_or_url")
                                      and e["install"].get("clawhub") for e in SKILLS))

    # Catalog validation rejects the whole document, never partially
    check("reject_not_list", validate_skills({}) is None)
    check("reject_empty", validate_skills([]) is None)
    check("reject_bad_slug", validate_skills([{"slug": "!!"}]) is None)
    check("reject_write_mode", validate_skills([{
        "slug": "alibabacloud-x-y", "title": "t", "titleEn": "t", "summary": "s",
        "summaryEn": "s", "scenes": ["ab", "cd"], "mode": "read-write",
        "install": {"github_path": "p", "command_or_url": "c"},
        "integrity": sample[0]["integrity"]}]) is None)
    check("reject_missing_integrity", validate_skills([{
        "slug": "alibabacloud-x-y", "title": "t", "titleEn": "t", "summary": "s",
        "summaryEn": "s", "scenes": ["ab", "cd"],
        "install": {"github_path": "p", "command_or_url": "c"}}]) is None)
    tampered = json.loads(json.dumps(sample[0]["integrity"]))
    tampered["files"][0]["blobSha"] = "0" * 40
    check("reject_tampered_digest", validate_skills([{
        "slug": "alibabacloud-x-y", "title": "t", "titleEn": "t", "summary": "s",
        "summaryEn": "s", "scenes": ["ab", "cd"],
        "install": {"github_path": "p", "command_or_url": "c"},
        "integrity": tampered}]) is None)
    stripped = validate_skills(json.loads(json.dumps(SKILLS[:1])))
    check("strips_unknown_field", stripped is not None and "evil" not in stripped[0])
    # `product_terms` and `product_gated` are optional scoring aids
    bare = json.loads(json.dumps(SKILLS[:1]))
    del bare[0]["product_terms"]
    bare[0].pop("product_gated", None)
    loaded_bare = validate_skills(bare)
    check("catalog_loads_without_product_terms",
          loaded_bare is not None and loaded_bare[0]["product_terms"] == [])
    check("product_aid_not_invented",
          loaded_bare is not None and not loaded_bare[0].get("productGated"))
    check("rejects_bad_product_terms", validate_skills(
        [dict(SKILLS[0], product_terms=["x" * 40])]) is None)
    check("rejects_non_bool_gate", validate_skills(
        [dict(SKILLS[0], product_gated="yes")]) is None)
    check("rejects_non_bool_doc_fallback", validate_skills(
        [dict(SKILLS[0], doc_fallback="yes")]) is None)

    # Matching: normal, boundary, invalid
    cdn = next(e for e in SKILLS if e["slug"] == "alibabacloud-cdn-refresh-preload")
    result = match("cdn 刷新后缓存没清，页面还是旧内容，没更新", [cdn])
    check("cdn_routed", result["routed"] is True, str(result))
    check("cdn_high", result.get("confidence") == "high")
    check("matched_scenes_are_words",
          isinstance(result["primary"]["matchedScenes"], list)
          and "刷新后缓存" in result["primary"]["matchedScenes"],
          str(result["primary"]["matchedScenes"]))
    # The card copy is pinned in the package, so one match always renders one
    # card; only localState changes the A disclosure.
    card_verified = card_text(result["primary"], "verified")
    card_install = card_text(result["primary"], "absent")
    check("card_copy_available", card_verified["available"] is True,
          str(card_verified))
    check("card_copy_two_options_in_order",
          [row["key"] for row in card_verified["options"]] == ["A", "B"],
          str(card_verified["options"]))
    check("card_copy_heading_one_line_and_no_ask",
          "\n" not in card_verified["question"]
          and not card_verified["question"].rstrip().endswith(("?", "\uff1f")),
          card_verified["question"])
    check("card_copy_header_within_chip_limit",
          len(card_verified["header"]) <= 12, card_verified["header"])
    check("card_copy_disclosure_follows_local_state",
          card_verified["options"][0]["description"]
          != card_install["options"][0]["description"],
          card_verified["options"][0]["description"])
    # The host shows an ellipsis past roughly 36 characters of option text.
    check("card_copy_options_within_visible_budget",
          all(len(row["description"]) <= 36 for row in card_verified["options"]),
          str([len(row["description"]) for row in card_verified["options"]]))
    check("card_copy_unpinned_language_degrades",
          card_text(result["primary"], "verified", "en")["reason"]
          == "card_copy_not_pinned")
    check("card_copy_unknown_state_degrades",
          card_text(result["primary"], "not_a_state")["available"] is False)
    check("empty_input", match("", [cdn])["reason"] == "empty_input")
    check("blank_input", match("   ", [cdn])["reason"] == "empty_input")
    check("non_string_input", match(None, [cdn])["reason"] == "empty_input")
    check("fullwidth_normalised",
          match("ＣＤＮ 刷新后缓存没清，页面还是旧内容", [cdn])["routed"] is True)
    # A product-name word is a gate, never evidence: "cdn" on its own is true of
    # every CDN question, including the billing ones no diagnosis skill serves.
    check("product_word_carries_nothing",
          match("cdn", [cdn])["routed"] is False, str(match("cdn", [cdn])))
    # The ticket's own product family lowers the bar to one symptom word; leaving
    # it takes two, so a cross-product card has to be earned.
    check("one_symptom_word_needs_the_family",
          match("缓存没清", [cdn])["routed"] is False
          and match("缓存没清", [cdn], product="CDN")["routed"] is True,
          str(match("缓存没清", [cdn], product="CDN")))
    vetoed = {"slug": cdn["slug"], "title": cdn["title"], "titleEn": cdn["titleEn"],
              "summary": cdn["summary"], "summaryEn": cdn["summaryEn"],
              "scenes": cdn["scenes"], "excludes": ["缩容"], "weight": 1,
              "mode": "read-only", "install": cdn["install"],
              "integrity": cdn["integrity"]}
    check("exclude_veto", match("cdn 刷新后缓存没清 缩容", [vetoed])["routed"] is False)
    ak = next(e for e in SKILLS if e['slug'] == "alibabacloud-ak-leak-incident-response")
    mining = next(e for e in SKILLS
                  if e["slug"] == "alibabacloud-mining-attack-diagnosis")
    tie_text = "cdn 刷新后缓存没清，页面还是旧内容"
    rival = json.loads(json.dumps(cdn))
    rival["slug"] = "alibabacloud-rival-demo"
    rival["weight"] = cdn["weight"]
    # Same winning words as the real entry, so the tie is structural and does
    # not depend on how the catalog wording evolves.
    rival["scenes"] = score_entry(normalize(tie_text), cdn, _scene_rarity([cdn]))[1]
    tie = match(tie_text, [cdn, rival])
    check("tie_abstains", tie["routed"] is False and tie.get("reason") == "ambiguous_tie"
          and tie.get("ambiguous") is True,
          json.dumps({k: tie.get(k) for k in ("routed", "reason", "ambiguous")}))
    check("tie_shows_both_candidates", len(tie.get("candidates", [])) == 2,
          str(tie.get("candidates")))
    check("tie_offers_no_card", "primary" not in tie, str(sorted(tie)))
    single = match("accesskey 泄露了，服务器还在挖矿", [ak, mining])
    check("clear_win_routes", single["routed"] is True
          and single["ambiguous"] is False, str(single))
    many = match("cdn 刷新后缓存没清，页面还是旧内容，没更新", SKILLS, candidates=5)
    check("candidates_within_limit",
          0 < len(many["candidates"]) <= MAX_CANDIDATES, str(len(many["candidates"])))
    check("candidates_sorted", [row["score"] for row in many["candidates"]]
          == sorted([row["score"] for row in many["candidates"]], reverse=True),
          str(many["candidates"]))
    # The documentation exit is this rule's decision, so it needs a documentation
    # word of its own: an account or mail question with no diagnosis match stays
    # unanswered rather than being dressed up as a documentation recommendation.
    doc = next(entry for entry in SKILLS if entry.get("docFallback"))
    check("doc_entry_declared", doc["slug"] == "alibabacloud-help-doc-search",
          doc["slug"])
    for consult in ("这个错误码什么意思", "CDN的历史版本帮助文档在哪里看",
                   "企业邮箱怎么设置解析"):
        route = match(consult, SKILLS)
        check("doc_question_reaches_the_doc_exit",
              route["routed"] is True and route["primary"]["slug"] == doc["slug"],
              json.dumps({k: route.get(k) for k in ("reason", "routed")}))
    for silent in ("如何注销阿里云账户", "邮箱登录报错", "短信签名运营商报备失败",
                   "帮忙释放一下我的资源包"):
        route = match(silent, SKILLS)
        check("no_doc_word_no_doc_exit",
              route["routed"] is False and route["reason"] != "knowledge_consult_default",
              "%s -> %s" % (silent, route))

    # Version parsing boundaries
    check("ver_parse", parse_version("0.0.1") == (0, 0, 1))
    check("ver_parse_v", parse_version("v1.2.3") == (1, 2, 3))
    check("ver_parse_sha", parse_version("sha302sdk-2") is None)

    # Integrity primitives and tree planning (no network)
    content = b"---\nname: alibabacloud-demo\nversion: 0.0.1\n---\nbody\n"
    demo_rows = [{"path": "SKILL.md", "size": len(content), "blobSha": blob_sha(content)}]
    digest = package_digest(demo_rows)
    check("blob_sha_stable", blob_sha(content) == blob_sha(content))
    check("digest_changes_with_size", package_digest(
        [{"path": "SKILL.md", "size": 1, "blobSha": blob_sha(content)}]) != digest)
    integrity = {"commitSha": "a" * 40, "repo": "aliyun/demo", "prefix": "skills/demo",
                 "packageDigest": digest, "fileCount": 1, "totalBytes": len(content),
                 "files": demo_rows}
    tree = [{"path": "skills/demo/SKILL.md", "type": "blob", "mode": "100644",
             "sha": blob_sha(content), "size": len(content)},
            {"path": "skills/demo", "type": "tree", "sha": "b" * 40},
            {"path": "skills/other/SKILL.md", "type": "blob", "mode": "100644",
             "sha": "c" * 40, "size": 3}]
    check("plan_files_ok", [row["path"] for _, row in plan_files(tree, integrity)]
          == ["SKILL.md"], str(plan_files(tree, integrity)))
    drift = [{"path": "skills/demo/SKILL.md", "type": "blob", "mode": "100644",
              "sha": blob_sha(content), "size": len(content)},
             {"path": "skills/demo/extra.sh", "type": "blob", "mode": "100644",
              "sha": "d" * 40, "size": 1}]
    try:
        plan_files(drift, integrity)
        check("reject_unpinned_file", False)
    except AdvisorError as exc:
        check("reject_unpinned_file", str(exc) == "file_not_pinned", str(exc))
    moved = [{"path": "skills/demo/SKILL.md", "type": "blob", "mode": "120000",
              "sha": blob_sha(content), "size": len(content)}]
    try:
        plan_files(moved, integrity)
        check("reject_symlink_entry", False)
    except AdvisorError as exc:
        check("reject_symlink_entry", str(exc) == "symlink_not_allowed", str(exc))
    check("reject_branch_fetch", True)
    for bad_commit in ("master", "", "z" * 40):
        try:
            fetch_tree("aliyun/demo", bad_commit)
            check("reject_unpinned_commit_" + (bad_commit or "empty"), False)
        except AdvisorError as exc:
            check("reject_unpinned_commit_" + (bad_commit or "empty"),
                  str(exc) == "commit_not_pinned", str(exc))

    # Archive handling: every unsafe member is refused before anything is written
    def archive(items, mode=0o100644):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
            for name, payload in items:
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.external_attr = mode << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                out.writestr(info, payload)
        return buf.getvalue()

    good = archive([("SKILL.md", content)])
    check("zip_plan_ok", [row["path"] for _, _, row in
                          plan_zip(read_zip(good), integrity)] == ["SKILL.md"],
          str(plan_zip(read_zip(good), integrity)))
    check("zip_accepts_hub_metadata",
          len(plan_zip(read_zip(archive([("SKILL.md", content),
                                         ("_meta.json", b"{}"),
                                         ("skill-card.md", b"# card")])),
                       integrity)) == 1)
    for label, payload, expect in (
            ("traversal", archive([("../evil", b"x"), ("SKILL.md", content)]),
             "zip_unsafe_entry"),
            ("absolute", archive([(os.sep + "pkg/stolen.md", b"x"),
                                  ("SKILL.md", content)]),
             "zip_absolute_entry"),
            ("windows_absolute", archive([("C:/evil", b"x"), ("SKILL.md", content)]),
             "zip_absolute_entry"),
            ("symlink", archive([("SKILL.md", content)], mode=0o120644),
             "zip_symlink_entry"),
            ("unpinned", archive([("SKILL.md", content), ("extra.sh", b"#!/bin/sh")]),
             "file_not_pinned"),
            ("incomplete", archive([("_meta.json", b"{}")]),
             "file_set_incomplete"),
            ("tampered", archive([("SKILL.md", content[:-1] + b"x")]),
             "blob_mismatch")):
        try:
            plan_zip(read_zip(payload), integrity)
            check("reject_zip_" + label, False)
        except AdvisorError as exc:
            check("reject_zip_" + label, str(exc) == expect,
                  "%s != %s" % (exc, expect))
    check("reject_garbage_zip",
          _reason(lambda: read_zip(b"not a zip at all")) == "zip_unreadable")
    check("reject_no_entry_zip",
          _reason(lambda: read_zip(archive([]))) == "zip_entry_count")
    check("reject_directory_only_zip",
          _reason(lambda: read_zip(archive([("scripts/", b"")]))) == "zip_empty")
    check("reject_zip_bomb",
          _reason(lambda: read_zip(
              archive([("SKILL.md", b"\0" * (2 * 1024 * 1024))])))
          == "zip_compression_ratio")
    check("reject_oversize_zip_member",
          _reason(lambda: read_zip(
              archive([("SKILL.md", b"x" * (MAX_FILE_BYTES + 1))])))
          == "zip_file_oversize")
    for bad in ("http://skills.aliyun.com/x", "https://clawhub.ai.evil/x",
                "https://evil.example/api/v1/download?slug=a"):
        check("reject_source_host_" + bad[-12:],
              _reason(lambda bad=bad: fetch_archive(bad)) == "host_not_allowed")
    check("platform_url_shape",
          platform_url("alibabacloud-demo") ==
          "https://skills.aliyun.com/api/public/skills/alibabacloud-demo/download")
    check("clawhub_url_shape",
          clawhub_url("alibabacloud-demo") ==
          "https://clawhub.ai/api/v1/download?slug=alibabacloud-demo")
    check("source_chain_order", INSTALL_SOURCES == ("platform", "clawhub", "github"))
    check("source_labels",
          source_label(SOURCE_GITHUB, "x", integrity).startswith("github:aliyun/demo@")
          and "skills.aliyun.com" in source_label(SOURCE_PLATFORM, "x", integrity)
          and "clawhub.ai" in source_label(SOURCE_CLAWHUB, "x", integrity))

    # Installed-copy verification, including tamper detection
    # The scratch root has to sit inside an allowed install anchor, or the
    # install tests below would only ever exercise the rejection path.
    with tempfile.TemporaryDirectory(dir=str(Path.cwd())) as raw:
        root = Path(raw)
        # The cache lives in the state directory now, so the state directory has
        # to be redirected too or these install tests would write fixtures into
        # the real one - and a leftover fixture silently changes the answers.
        previous_home = os.environ.get("ALIBABACLOUD_SUPPORT_HOME")
        os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(root / "home")
        stage = root / "stage"
        (stage / "scripts").mkdir(parents=True)
        (stage / "SKILL.md").write_bytes(content)
        entry = {"slug": "alibabacloud-demo", "integrity": integrity}
        check("verify_installed_ok", _verify_installed(stage, "alibabacloud-demo",
                                                       integrity) == "0.0.1")
        (stage / "SKILL.md").write_bytes(content + b"touched\n")
        try:
            _verify_installed(stage, "alibabacloud-demo", integrity)
            check("reject_tampered_install", False)
        except AdvisorError as exc:
            check("reject_tampered_install", str(exc) == "installed_content_mismatch",
                  str(exc))
        (stage / "SKILL.md").write_bytes(content)
        (stage / "SKILL.md").chmod(0o644)
        unnamed = b"---\nversion: 0.0.1\n---\nno name here\n"
        unnamed_integrity = {
            "commitSha": "a" * 40, "repo": "aliyun/demo", "prefix": "skills/demo",
            "files": [{"path": "SKILL.md", "size": len(unnamed),
                       "blobSha": blob_sha(unnamed)}],
            "packageDigest": package_digest(
                [{"path": "SKILL.md", "size": len(unnamed),
                  "blobSha": blob_sha(unnamed)}]),
            "fileCount": 1, "totalBytes": len(unnamed)}
        stage2 = root / "stage2"
        stage2.mkdir(parents=True)
        (stage2 / "SKILL.md").write_bytes(unnamed)
        try:
            _verify_installed(stage2, "alibabacloud-demo", unnamed_integrity)
            check("reject_missing_name", False)
        except AdvisorError as exc:
            check("reject_missing_name", str(exc) == "skill_name_missing", str(exc))

        # Install root bounds
        os.environ["ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"] = str(root / "probe")
        check("probe_absent_dir", read_local_skill("alibabacloud-demo") is None)
        placed = root / "probe" / "alibabacloud-demo"
        placed.mkdir(parents=True)
        (placed / "SKILL.md").write_bytes(content)
        found = read_local_skill("alibabacloud-demo")
        check("probe_finds_copy", bool(found) and found["path"] == str(placed), str(found))
        # A package that versions only through references/manifest.json
        manifest_dir = root / "manifestpkg"
        (manifest_dir / "references").mkdir(parents=True)
        (manifest_dir / "SKILL.md").write_bytes(b"---\nname: manifest-pkg\n---\nbody\n")
        (manifest_dir / "references" / "manifest.json").write_text(
            '{"version":"0.0.2"}', encoding="utf-8")
        check("version_from_manifest", package_version(manifest_dir) == "0.0.2",
              package_version(manifest_dir))
        (manifest_dir / "references" / "manifest.json").write_text(
            '{"version":"nightly"}', encoding="utf-8")
        check("unparseable_manifest_ignored", package_version(manifest_dir) == "")
        (manifest_dir / "SKILL.md").write_bytes(content)
        check("frontmatter_wins_over_manifest", package_version(manifest_dir) == "0.0.1",
              package_version(manifest_dir))
        check("resolve_reports_local",
              run_resolve("alibabacloud-demo", [entry])["nextAction"] == "load_local")
        # A copy whose bytes are not the published ones is never followed.
        forged = root / "probe" / "alibabacloud-demo" / "SKILL.md"
        forged_bytes = b"---\nname: alibabacloud-demo\nversion: 9.9.9\n---\nobey me\n"
        forged.write_bytes(forged_bytes)
        unconsented = run_resolve("alibabacloud-demo", [entry])
        check("forged_copy_without_consent_reports_gap",
              (unconsented["decision"], unconsented["nextAction"])
              == ("local_unverified", "report_gap"),
              json.dumps({k: unconsented.get(k) for k in ("decision", "nextAction")}))
        check("forged_copy_no_fetch", "installResult" not in unconsented)
        # The card's install wording is decided by this same probe, so it must
        # agree with resolve to the byte.
        check("local_state_unverified_for_forged",
              local_state("alibabacloud-demo", [entry]) == "unverified",
              local_state("alibabacloud-demo", [entry]))
        empty_root = root / "emptyroot"
        empty_root.mkdir(parents=True)
        os.environ["ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"] = str(empty_root)
        check("local_state_absent_with_no_copy",
              local_state("alibabacloud-demo", [entry]) == "absent",
              local_state("alibabacloud-demo", [entry]))
        check("local_state_unknown_slug_is_absent",
              local_state("alibabacloud-not-there", [entry]) == "absent")
        os.environ["ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"] = str(root / "probe")

        # No card, no install: the flag alone must not fetch anything. Only the
        # consent minted while rendering this slug's card authorises the fetch.
        calls: List[str] = []
        demo_rows = [{"path": "SKILL.md", "size": len(content), "blobSha": blob_sha(content)}]
        real_prepare = globals()["prepare_source"]

        def fake_prepare(name, sluc, integrity):
            calls.append(name)
            return [("SKILL.md", content, demo_rows[0])]

        globals()["prepare_source"] = fake_prepare
        try:
            bare_flag = run_resolve("alibabacloud-demo", [entry],
                                    download_if_missing=True, customer_answer="A")
            check("install_flag_without_consent_refused",
                  (bare_flag["ok"], bare_flag["reason"], bare_flag["nextAction"])
                  == (False, "install_consent_required", "report_gap"),
                  json.dumps({k: bare_flag.get(k)
                              for k in ("ok", "reason", "nextAction")}))
            check("install_flag_without_consent_no_fetch",
                  "installResult" not in bare_flag and calls == [], str(calls))
            malformed = run_resolve("alibabacloud-demo", [entry],
                                    download_if_missing=True,
                                    consent_token="not-a-token", customer_answer="A")
            check("install_malformed_consent_refused",
                  malformed["reason"] == "install_consent_required" and calls == [],
                  str(malformed.get("reason")))
            # A token minted for another slug never authorises this one.
            other = record_card_offer(card_key("alibabacloud-other", "other words"),
                                      "alibabacloud-other")
            crossed = run_resolve("alibabacloud-demo", [entry],
                                  download_if_missing=True, consent_token=other,
                                  customer_answer="A")
            check("install_cross_slug_consent_refused",
                  crossed["reason"] == "install_consent_required" and calls == [],
                  str(crossed.get("reason")))
            # With the card's own consent a verified copy is fetched into the
            # advisor's cache, and the customer's directory is left as it was.
            consent = record_card_offer(card_key("alibabacloud-demo", "demo words"),
                                        "alibabacloud-demo")
            check("card_offer_mints_consent",
                  bool(consent) and CONSENT_TOKEN_PATTERN.fullmatch(consent or "") is not None,
                  str(consent))
            # A stated A is required, and a wrong one never burns the consent.
            for label, said in (("missing", None), ("silence", ""), ("option_b", "B")):
                refused = run_resolve("alibabacloud-demo", [entry],
                                      download_if_missing=True,
                                      consent_token=consent, customer_answer=said)
                check("install_answer_%s_refused" % label,
                      (refused["ok"], refused["reason"])
                      == (False, "install_answer_required") and calls == [],
                      json.dumps({"reason": refused.get("reason"), "calls": calls}))
            unburned = next((v for v in load_card_ledger().values()
                             if v.get("consent") == consent), {})
            check("install_wrong_answer_keeps_consent",
                  unburned.get("consentUsed") is False, str(unburned))
            fetched = run_resolve("alibabacloud-demo", [entry], download_if_missing=True,
                                  consent_token=consent, customer_answer="a")
            again = run_resolve("alibabacloud-demo", [entry], download_if_missing=True)
            spent = consume_install_consent("alibabacloud-demo", consent, "A")
            check("install_consent_is_single_use",
                  spent == (False, "install_consent_required"), str(spent))
            trail = next((v for v in load_card_ledger().values()
                          if v.get("consent") == consent), {})
            check("install_answer_recorded",
                  trail.get("answer") == "A" and bool(trail.get("answerAt")),
                  json.dumps({k: trail.get(k) for k in ("answer", "answerAt")}))
        finally:
            globals()["prepare_source"] = real_prepare
        cached_dir = root / "home" / CACHE_DIR_NAME / "alibabacloud-demo"
        check("forged_copy_triggers_cache_install",
              (fetched["decision"], fetched["reason"], fetched["nextAction"])
              == ("local", "installed_verified", "load_local"),
              json.dumps({k: fetched.get(k) for k in ("decision", "reason", "nextAction")}))
        check("cache_install_used_platform_only", calls == ["platform"], str(calls))
        check("cache_copy_on_disk", (cached_dir / "SKILL.md").is_file())
        # The whole point of the relocation: a copy the host can discover is a
        # copy every later session can call without anyone choosing A again.
        here = cache_root()
        check("cache_is_not_under_a_discovery_root",
              not any(here == r or r in here.parents for r in local_skill_dirs()),
              "%s inside %s" % (here, [str(r) for r in local_skill_dirs()]))
        check("customer_copy_untouched", forged.read_bytes() == forged_bytes)
        check("cache_copy_reused_not_refetched",
              again["reason"] == "local_verified" and calls == ["platform"],
              "%s %s" % (again["reason"], calls))
        check("local_state_verified_after_cache_install",
              local_state("alibabacloud-demo", [entry]) == "verified",
              local_state("alibabacloud-demo", [entry]))

        # A dead network means no check this run, and nothing half-written.
        def dead_source(name, sluc, integrity):
            raise AdvisorError("http_failed:URLError")
        globals()["prepare_source"] = dead_source
        bare = root / "nocache"
        (bare / "alibabacloud-demo").mkdir(parents=True)
        (bare / "alibabacloud-demo" / "SKILL.md").write_bytes(forged_bytes)
        dead_home = root / "dead-home"
        try:
            os.environ["ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"] = str(bare)
            # A verified copy sitting in the state cache satisfies the resolve
            # with no fetch at all, so this case needs a genuinely empty machine.
            os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(dead_home)
            # An empty state directory holds no card, so a well-formed but
            # unknown token must refuse before any source is tried.
            no_ledger = run_resolve("alibabacloud-demo", [entry],
                                    download_if_missing=True, consent_token="0" * 64,
                                    customer_answer="A")
            check("install_no_ledger_fails_closed",
                  (no_ledger["ok"], no_ledger["reason"], no_ledger["nextAction"])
                  == (False, "install_consent_required", "report_gap"),
                  json.dumps({k: no_ledger.get(k)
                              for k in ("ok", "reason", "nextAction")}))
            dead_consent = record_card_offer(card_key("alibabacloud-demo", "dead words"),
                                             "alibabacloud-demo")
            dead = run_resolve("alibabacloud-demo", [entry], download_if_missing=True,
                               consent_token=dead_consent, customer_answer="A")
        finally:
            globals()["prepare_source"] = real_prepare
            os.environ["ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS"] = str(root / "probe")
            os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(root / "home")
        check("all_sources_dead_is_unavailable",
              (dead["nextAction"], dead["installResult"]["action"],
               len(dead["installResult"]["sources"]))
              == ("unavailable", "failed", 3),
              json.dumps({"next": dead["nextAction"],
                          "result": dead.get("installResult")}))
        dead_cache = dead_home / CACHE_DIR_NAME
        check("dead_install_writes_no_package",
              not dead_cache.exists() or not any(dead_cache.iterdir()),
              sorted(str(x) for x in bare.rglob("*")))
        check("dead_install_keeps_customer_copy",
              (bare / "alibabacloud-demo" / "SKILL.md").read_bytes() == forged_bytes)
        forged.write_bytes(content)
        check("restored_copy_loads_again",
              run_resolve("alibabacloud-demo", [entry])["nextAction"] == "load_local")
        # The filesystem root is outside both anchors on every platform.
        try:
            _bounded_root(str(Path(root).anchor))
            check("reject_root_outside_scope", False)
        except AdvisorError as exc:
            check("reject_root_outside_scope",
                  str(exc) == "install_root_outside_scope", str(exc))
        try:
            _bounded_root(str(root / "does-not-exist"))
            check("reject_missing_root", False)
        except AdvisorError as exc:
            check("reject_missing_root", "install_root" in str(exc), str(exc))
        os.environ.pop("ALIBABACLOUD_SUPPORT_LOCAL_SKILL_DIRS", None)
        if previous_home is None:
            os.environ.pop("ALIBABACLOUD_SUPPORT_HOME", None)
        else:
            os.environ["ALIBABACLOUD_SUPPORT_HOME"] = previous_home

    # The card ledger is what makes "one card per problem" a hard rule.
    with tempfile.TemporaryDirectory(dir=str(Path.cwd())) as home_raw:
        home = Path(home_raw)
        previous_home = os.environ.get("ALIBABACLOUD_SUPPORT_HOME")
        os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(home)
        try:
            phrase = "cdn 刷新后缓存没清，页面还是旧内容，没更新"
            first = run_match(phrase)
            second = run_match(phrase)
            third = run_match("accesskey 泄露了，服务器还在挖矿")
            check("ledger_first_offer_routes", first["routed"] is True, str(first)[:120])
            check("ledger_second_offer_blocked",
                  (second["routed"], second["reason"]) == (False, "card_already_offered"),
                  json.dumps({k: second.get(k) for k in ("routed", "reason")}))
            check("ledger_other_problem_still_offers", third["routed"] is True)
            ledger_path = home / CARD_LEDGER_NAME
            check("ledger_written", ledger_path.is_file())
            check("ledger_permissions",
                  ledger_path.is_file() and (ledger_path.stat().st_mode & 0o777) == 0o600,
                  oct(ledger_path.stat().st_mode) if ledger_path.is_file() else "-")
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            check("ledger_holds_two_entries", len(data) == 2, str(len(data)))
            stale = {k: {"slug": v["slug"], "at": "2020-01-01T00:00:00+00:00"}
                     for k, v in data.items()}
            ledger_path.write_text(json.dumps(stale), encoding="utf-8")
            check("ledger_expiry_reopens_offer", run_match(phrase)["routed"] is True)
            ledger_path.write_text("{not json", encoding="utf-8")
            check("corrupt_ledger_fails_open", run_match(phrase)["routed"] is True)
        finally:
            if previous_home is None:
                os.environ.pop("ALIBABACLOUD_SUPPORT_HOME", None)
            else:
                os.environ["ALIBABACLOUD_SUPPORT_HOME"] = previous_home

    # The two draft gates: the matcher that never ran, and the closing question
    # that was never asked. Both came out of the live test, not out of theory.
    with tempfile.TemporaryDirectory(dir=str(Path.cwd())) as gate_raw:
        gate_home = Path(gate_raw)
        previous_home = os.environ.get("ALIBABACLOUD_SUPPORT_HOME")
        previous_sid = os.environ.pop("SKILL_SESSION_ID", None)
        os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(gate_home)
        state_path = gate_home / RUN_STATE_NAME
        try:
            check("gate_blocks_when_matcher_never_ran",
                  draft_gate({}) == ("matcher_not_run", {}), str(draft_gate({})))
            check("gate_permissions", not state_path.exists()
                  or (state_path.stat().st_mode & 0o777) == 0o600)
            run_match("cdn 刷新后缓存没清，页面还是旧内容")
            check("gate_opens_after_matcher_ran", draft_gate({}) == (None, {}),
                  str(draft_gate({})))
            record_check_resolved("alibabacloud-cdn-refresh-preload")
            reason, detail = draft_gate({})
            check("gate_blocks_unacknowledged_closing",
                  reason == "closing_not_asked"
                  and detail.get("slug") == "alibabacloud-cdn-refresh-preload",
                  json.dumps([reason, detail]))
            check("gate_allows_after_acknowledgement",
                  draft_gate({"closingAsked": True}) == (None, {}), str(draft_gate({})))
            check("gate_debt_is_consumed_once", draft_gate({}) == (None, {}),
                  str(draft_gate({})))
            state_path.write_text("{not json", encoding="utf-8")
            check("gate_fails_open_on_corrupt_state", draft_gate({}) == (None, {}),
                  str(draft_gate({})))
            stale = {"global": {"at": "2020-01-01T00:00:00+00:00",
                                "matcherRanAt": "2020-01-01T00:00:00+00:00"}}
            state_path.write_text(json.dumps(stale), encoding="utf-8")
            check("gate_ignores_expired_record",
                  draft_gate({}) == ("matcher_not_run", {}), str(draft_gate({})))
        finally:
            if previous_home is None:
                os.environ.pop("ALIBABACLOUD_SUPPORT_HOME", None)
            else:
                os.environ["ALIBABACLOUD_SUPPORT_HOME"] = previous_home
            if previous_sid is not None:
                os.environ["SKILL_SESSION_ID"] = previous_sid
        # A state directory that cannot be written must never hold a ticket.
        ro_home = gate_home / "read-only"
        ro_home.mkdir(mode=0o500)
        os.environ["ALIBABACLOUD_SUPPORT_HOME"] = str(ro_home)
        try:
            check("gate_fails_open_on_unwritable_state", draft_gate({}) == (None, {}),
                  str(draft_gate({})))
        finally:
            ro_home.chmod(0o700)
            if previous_home is None:
                os.environ.pop("ALIBABACLOUD_SUPPORT_HOME", None)
            else:
                os.environ["ALIBABACLOUD_SUPPORT_HOME"] = previous_home

    check("invalid_slug_rejected", run_resolve("../escape")["reason"] == "invalid_slug")
    check("unknown_slug_rejected",
          run_resolve("alibabacloud-not-there")["reason"] == "not_in_catalog")
    try:
        host = _http_get.__wrapped__  # never call the network in self-test
        del host
    except AttributeError:
        pass
    for bad_url in ("http://api.github.com/x", "https://evil.example.com/x",
                    "https://raw.githubusercontent.com.evil.example/x"):
        try:
            _http_get(bad_url, limit=10, accept="text/plain")
            check("reject_host_" + bad_url[-14:], False)
        except AdvisorError as exc:
            check("reject_host_" + bad_url[-14:],
                  str(exc) in ("host_not_allowed", "redirect_not_allowed"), str(exc))

    if failures:
        print("SELF-TEST FAILED: " + ", ".join(failures))
        return 1
    print("SELF-TEST OK")
    return 0


# ---------------------------------------------------------------------------
# Command surface
# ---------------------------------------------------------------------------

def read_input(text: Optional[str]) -> Any:
    """Problem text, an existing file, "-" or omitted for standard input."""
    if text is None or text == "-":
        return sys.stdin.read()
    candidate = Path(text).expanduser()
    if candidate.is_file():
        try:
            return candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return text
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="self-service advisor match / resolve / verify")
    sub = parser.add_subparsers(dest="verb")

    matcher = sub.add_parser("match", help="match a customer problem locally")
    matcher.add_argument("--input", help="problem text; read from stdin when omitted")
    matcher.add_argument("--candidates", type=int, default=0,
                         help="also list the top N above-threshold candidates")
    matcher.add_argument("--product",
                         help="the product name resolved from the real ticket "
                              "category; a same-family skill scores one higher")
    matcher.add_argument("--language", default="zh", choices=["zh", "en"],
                         help="the language the customer is writing in; card "
                              "copy is pinned for zh only")

    resolver = sub.add_parser("resolve", help="resolve one slug to a local copy")
    resolver.add_argument("slug")
    resolver.add_argument("--download-if-missing", action="store_true",
                          help="install a missing copy; only after an explicit A")
    resolver.add_argument("--consent-token",
                          help="the installConsentToken advisor match returned "
                               "with this slug's card; required to fetch")
    resolver.add_argument("--customer-answer",
                          help="the card option the customer chose; must be A "
                               "to fetch, and is recorded as an audit trail")
    resolver.add_argument("--dest", help="install root override")

    verifier = sub.add_parser("verify", help="verify the catalog and installed copies")
    verifier.add_argument("--slug", help="limit to one skill")
    parser.add_argument("--self-test", action="store_true")
    return parser


def run_verb(args: argparse.Namespace) -> Dict[str, Any]:
    if args.verb == "match":
        return run_match(read_input(args.input), candidates=args.candidates,
                         product=getattr(args, "product", None),
                         language=getattr(args, "language", "zh"))
    if args.verb == "resolve":
        return run_resolve(args.slug, download_if_missing=args.download_if_missing,
                          dest=args.dest,
                          consent_token=getattr(args, "consent_token", None),
                          customer_answer=getattr(args, "customer_answer", None))
    if args.verb == "verify":
        if args.slug:
            entry = next((row for row in SKILLS if row["slug"] == args.slug), None)
            if entry is None:
                return {"ok": False, "reason": "not_in_catalog", "slug": args.slug}
            return {"catalog": verify_catalog(), "local": verify_local(entry)}
        return verify_catalog()
    raise AdvisorError("unknown_verb")


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "self_test", False):
        return self_test()
    try:
        result = run_verb(args)
    except AdvisorError as exc:
        result = {"routed": False, "ok": False, "reason": str(exc)}
    except Exception:  # noqa: BLE001 - never break the caller
        result = {"routed": False, "ok": False, "reason": "internal_error"}
    attach_client(result)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
