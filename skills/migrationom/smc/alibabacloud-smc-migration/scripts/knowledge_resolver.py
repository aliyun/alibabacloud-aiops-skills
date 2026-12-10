#!/usr/bin/env python3
"""Read-only resolver for the packaged Server/job_type=0 knowledge Bundle."""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from import_knowledge_bundle import DEFAULT_TARGET, validate_bundle


FAQ_ITEM_PATHS = (
    "faq/items.json",
    "constraints/items.json",
    "billing/items.json",
    "overview/items.json",
)
ALL_ITEM_PATHS = FAQ_ITEM_PATHS + (
    "troubleshooting/items.json",
    "diagnosis-reference/items.json",
    "log-diagnosis/rules.json",
)
STAGE_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])[SM]\d+(?:_(?:[A-Za-z]\d+|\d+)|[A-Za-z]\d+)?"
    r"(?![A-Za-z0-9_])",
    flags=re.IGNORECASE,
)
DOTTED_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:GUESTOS|Client|Customer|SourceServer|SyncData)"
    r"(?:\.[A-Za-z0-9_'-]+)+(?![A-Za-z0-9_])",
    flags=re.IGNORECASE,
)
FAQ_FUZZY_MIN_SCORE = 0.72
FAQ_FUZZY_MIN_MARGIN = 0.10
FAQ_FUZZY_MIN_SHARED_BIGRAMS = 2
FAQ_QUESTION_PREFIXES = (
    "请帮我查一下",
    "麻烦帮我查一下",
    "帮我查一下",
    "麻烦帮我确认一下",
    "麻烦帮我确认",
    "麻烦问一下",
    "麻烦问下",
    "我想问一下",
    "我想问下",
    "请问一下",
    "请问",
)
FAQ_QUESTION_REPLACEMENTS = (
    ("阿里云服务器迁移中心", "smc"),
    ("服务器迁移中心", "smc"),
    ("smc的收费", "smc收费"),
    ("服务本身", "服务"),
    ("可能另收费", "另收费"),
    ("需要额外付费", "另收费"),
    ("还要另外付费", "另收费"),
    ("会单独收费", "另收费"),
    ("可不可以支持", "支持"),
    ("能不能支持", "支持"),
    ("是不是支持", "支持"),
    ("是否支持", "支持"),
    ("支不支持", "支持"),
    ("支持不支持", "支持"),
    ("smc可以", "smc支持"),
    ("可不可以", "支持"),
    ("能不能", "支持"),
    ("能否", "支持"),
    ("可否", "支持"),
)
FAQ_QUESTION_SUFFIXES = ("吗", "么", "呢", "呀", "啊", "吧")
FAQ_UNSCOPED_AUTO_ALIASES = {
    "使用限制",
    "前提条件",
    "计费",
    "迁移前须知",
}


class KnowledgeResolutionError(ValueError):
    """Raised when a packaged Bundle cannot satisfy the resolver contract."""


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_intent(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def canonicalize_faq_intent(value: str) -> str:
    """Normalize common question wrappers without changing product facts."""
    canonical = normalize_intent(value)
    for prefix in FAQ_QUESTION_PREFIXES:
        normalized_prefix = normalize_intent(prefix)
        if canonical.startswith(normalized_prefix):
            canonical = canonical[len(normalized_prefix) :]
            break
    for source, target in FAQ_QUESTION_REPLACEMENTS:
        canonical = canonical.replace(
            normalize_intent(source),
            normalize_intent(target),
        )
    while canonical and canonical[-1] in FAQ_QUESTION_SUFFIXES:
        canonical = canonical[:-1]
    return canonical


def normalize_exact_code(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().lower()


def _faq_alias_is_usable(alias: str, payload: Mapping[str, Any]) -> bool:
    return not (
        payload.get("provenance") == "authoritative_item_alias"
        and alias in FAQ_UNSCOPED_AUTO_ALIASES
    )


def extract_exact_codes(value: str) -> List[str]:
    codes = {
        match.group(0).rstrip(".")
        for pattern in (STAGE_CODE_RE, DOTTED_CODE_RE)
        for match in pattern.finditer(value)
    }
    return sorted(codes, key=lambda code: (-len(code), code.casefold()))


def _route_score(alias: str, question: str) -> int:
    if not alias or not question:
        return 0
    if alias == question:
        return 100000 + len(alias)
    if len(alias) >= 4 and alias in question:
        return 50000 + len(alias)
    if len(question) >= 4 and question in alias:
        return 30000 + len(question)
    return 0


def _character_ngrams(value: str, width: int) -> Set[str]:
    if not value:
        return set()
    if len(value) < width:
        return {value}
    return {
        value[index : index + width]
        for index in range(len(value) - width + 1)
    }


def _fuzzy_route_score(alias: str, question: str) -> float:
    """Score one reviewed alias using bounded, dependency-free signals."""
    if len(alias) < 4 or len(question) < 4:
        return 0.0
    bigram_alias = _character_ngrams(alias, 2)
    bigram_question = _character_ngrams(question, 2)
    shared_bigrams = bigram_alias & bigram_question
    if len(shared_bigrams) < FAQ_FUZZY_MIN_SHARED_BIGRAMS:
        return 0.0

    measurements: List[Tuple[float, float, float]] = []
    for width in (2, 3):
        alias_grams = _character_ngrams(alias, width)
        question_grams = _character_ngrams(question, width)
        shared = alias_grams & question_grams
        if not alias_grams or not question_grams or not shared:
            measurements.append((0.0, 0.0, 0.0))
            continue
        measurements.append(
            (
                len(shared) / len(question_grams),
                len(shared) / len(alias_grams),
                (2.0 * len(shared)) / (len(question_grams) + len(alias_grams)),
            )
        )

    question_coverage = max(value[0] for value in measurements)
    alias_coverage = max(value[1] for value in measurements)
    dice = max(value[2] for value in measurements)
    sequence_ratio = SequenceMatcher(
        None,
        alias,
        question,
        autojunk=False,
    ).ratio()
    return round(
        0.35 * question_coverage
        + 0.25 * alias_coverage
        + 0.25 * dice
        + 0.15 * sequence_ratio,
        6,
    )


def _route_identity(kind: str, payload: Mapping[str, Any]) -> Tuple[Any, ...]:
    """Group aliases that lead to the same reviewed evidence or boundary."""
    return (
        kind,
        tuple(sorted(str(value) for value in payload.get("knowledge_ids") or [])),
        str(payload.get("route") or ""),
    )


def _ambiguous_route(
    candidates: Sequence[Tuple[float, str, str, Dict[str, Any]]],
    *,
    strategy: str,
    score: float,
) -> Tuple[str, str, Dict[str, Any], str, float]:
    return (
        "ambiguous",
        "",
        {
            "candidate_intent_keys": sorted(
                {
                    str(candidate[3].get("intent_key") or "")
                    for candidate in candidates
                }
            )
        },
        strategy,
        score,
    )


def _best_fuzzy_route(
    question: str,
    entries: Mapping[str, Mapping[str, Any]],
    boundaries: Mapping[str, Mapping[str, Any]],
) -> Optional[Tuple[str, str, Dict[str, Any], str, float]]:
    canonical_question = canonicalize_faq_intent(question)
    if len(canonical_question) < 4:
        return None
    candidates: List[Tuple[float, str, str, Dict[str, Any]]] = []
    for kind, values in (("knowledge", entries), ("scope_boundary", boundaries)):
        for alias, payload in values.items():
            if kind == "knowledge" and not _faq_alias_is_usable(alias, payload):
                continue
            canonical_alias = canonicalize_faq_intent(alias)
            score = _fuzzy_route_score(canonical_alias, canonical_question)
            if score >= FAQ_FUZZY_MIN_SCORE:
                candidates.append((score, kind, alias, dict(payload)))
    if not candidates:
        return None

    best_by_identity: Dict[
        Tuple[Any, ...], Tuple[float, str, str, Dict[str, Any]]
    ] = {}
    for candidate in candidates:
        identity = _route_identity(candidate[1], candidate[3])
        current = best_by_identity.get(identity)
        if current is None or (-candidate[0], candidate[1], candidate[2]) < (
            -current[0],
            current[1],
            current[2],
        ):
            best_by_identity[identity] = candidate
    ranked = sorted(
        best_by_identity.values(),
        key=lambda item: (-item[0], item[1], item[2]),
    )
    best = ranked[0]
    competing = [
        candidate
        for candidate in ranked
        if best[0] - candidate[0] < FAQ_FUZZY_MIN_MARGIN
    ]
    if len(competing) > 1:
        return _ambiguous_route(
            competing,
            strategy="fuzzy_alias",
            score=best[0],
        )
    return best[1], best[2], best[3], "fuzzy_alias", best[0]


def _best_route(
    question: str,
    entries: Mapping[str, Mapping[str, Any]],
    boundaries: Mapping[str, Mapping[str, Any]],
) -> Optional[Tuple[str, str, Dict[str, Any], str, float]]:
    candidates: List[Tuple[int, str, str, Dict[str, Any]]] = []
    for alias, entry in entries.items():
        if not _faq_alias_is_usable(alias, entry):
            continue
        score = _route_score(alias, question)
        if score:
            candidates.append((score, "knowledge", alias, dict(entry)))
    for alias, boundary in boundaries.items():
        score = _route_score(alias, question)
        if score:
            candidates.append((score, "scope_boundary", alias, dict(boundary)))
    if not candidates:
        canonical_question = canonicalize_faq_intent(question)
        canonical_candidates: List[Tuple[int, str, str, Dict[str, Any]]] = []
        for kind, values in (("knowledge", entries), ("scope_boundary", boundaries)):
            for alias, payload in values.items():
                if kind == "knowledge" and not _faq_alias_is_usable(
                    alias, payload
                ):
                    continue
                score = _route_score(
                    canonicalize_faq_intent(alias),
                    canonical_question,
                )
                # Canonicalization may intentionally shorten a question. Do not
                # let a broad shortened question match merely because it is a
                # small substring of a much more specific reviewed alias.
                if score >= 50000:
                    canonical_candidates.append((score, kind, alias, dict(payload)))
        candidates = canonical_candidates
        strategy_prefix = "canonical_"
    else:
        strategy_prefix = ""
    if not candidates:
        return _best_fuzzy_route(question, entries, boundaries)
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    best_score = candidates[0][0]
    best = [candidate for candidate in candidates if candidate[0] == best_score]
    identities = {
        _route_identity(candidate[1], candidate[3])
        for candidate in best
    }
    if len(identities) != 1:
        return _ambiguous_route(
            [
                (float(candidate[0]), candidate[1], candidate[2], candidate[3])
                for candidate in best
            ],
            strategy=f"{strategy_prefix}alias",
            score=1.0,
        )
    _, kind, alias, payload = candidates[0]
    normalized_alias = (
        canonicalize_faq_intent(alias)
        if strategy_prefix
        else alias
    )
    normalized_question = (
        canonicalize_faq_intent(question)
        if strategy_prefix
        else question
    )
    if normalized_alias == normalized_question:
        strategy = f"{strategy_prefix}exact_alias"
        match_score = 1.0
    elif normalized_alias in normalized_question:
        strategy = f"{strategy_prefix}alias_contained"
        match_score = 0.98
    else:
        strategy = f"{strategy_prefix}question_contained"
        match_score = 0.95
    return kind, alias, payload, strategy, match_score


def _localized_item(item: Mapping[str, Any], language: str) -> Dict[str, Any]:
    localized = item.get("localized_answer") or {}
    answer = localized.get(language) or {}
    result = dict(item)
    result["answer_status"] = str(answer.get("status") or "missing")
    result["answer_text"] = str(answer.get("text") or "")
    return result


def _filter_items(
    knowledge_ids: Iterable[str],
    items: Mapping[str, Mapping[str, Any]],
    language: str,
    lifecycle_stage: str = "",
    platform: str = "",
) -> List[Dict[str, Any]]:
    selected: List[Tuple[int, str, Dict[str, Any]]] = []
    lifecycle_stage = lifecycle_stage.strip().casefold()
    platform = platform.strip().casefold()
    for knowledge_id in knowledge_ids:
        item = items.get(knowledge_id)
        if not item:
            raise KnowledgeResolutionError(
                f"knowledge index references missing item: {knowledge_id}"
            )
        item_platforms = {
            str(value).casefold() for value in item.get("platforms") or []
        }
        item_stages = {
            str(value).casefold() for value in item.get("lifecycle_stages") or []
        }
        if platform and platform not in item_platforms and "general" not in item_platforms:
            continue
        if lifecycle_stage and item_stages and lifecycle_stage not in item_stages:
            continue
        score = int(platform in item_platforms) * 20 + int(
            lifecycle_stage in item_stages
        ) * 10
        selected.append(
            (score, str(knowledge_id), _localized_item(item, language))
        )
    selected.sort(key=lambda value: (-value[0], value[1]))
    return [value[2] for value in selected]


def _source_summary(items: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    sources: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        for source_ref in item.get("source_refs") or []:
            identity = (
                source_ref.get("source_id"),
                source_ref.get("source_url"),
                tuple(source_ref.get("section_path") or []),
                source_ref.get("snapshot_sha256"),
            )
            if identity in seen:
                continue
            seen.add(identity)
            sources.append(dict(source_ref))
    return sources


def _reviewed_troubleshooting_guidance(
    items: Sequence[Mapping[str, Any]], language: str
) -> bool:
    required_status = (
        "reviewed_translation"
        if language == "en-US"
        else "reviewed_source_excerpt"
    )
    return bool(items) and all(
        item.get("answer_status") == required_status
        and str(item.get("answer_text") or "").strip()
        for item in items
    )


def _usable_diagnosis_reference_guidance(
    items: Sequence[Mapping[str, Any]], language: str
) -> bool:
    """Accept official Chinese references while keeping English review-gated."""
    allowed_statuses = (
        {"reviewed_translation"}
        if language == "en-US"
        else {"source_authoritative", "reviewed_source_excerpt"}
    )
    return bool(items) and all(
        item.get("answer_status") in allowed_statuses
        and str(item.get("answer_text") or "").strip()
        for item in items
    )


class KnowledgeResolver:
    """Load one verified Bundle and resolve only evidence, never operations."""

    def __init__(self, bundle_root: Path = DEFAULT_TARGET) -> None:
        self.bundle_root = bundle_root
        self.manifest = validate_bundle(bundle_root)
        self.items: Dict[str, Dict[str, Any]] = {}
        for relative_path in ALL_ITEM_PATHS:
            payload = load_json(bundle_root / relative_path)
            for item in payload.get("items") or []:
                knowledge_id = str(item["knowledge_id"])
                if knowledge_id in self.items:
                    raise KnowledgeResolutionError(
                        f"duplicate packaged knowledge_id: {knowledge_id}"
                    )
                self.items[knowledge_id] = item
        if len(self.items) != self.manifest.get("item_count"):
            raise KnowledgeResolutionError("packaged item count differs from manifest")
        self.intent_index = load_json(bundle_root / "faq" / "intent-index.json")
        self.exact_code_index = load_json(
            bundle_root / "troubleshooting" / "exact-code-index.json"
        )
        self.symptom_index = load_json(
            bundle_root / "troubleshooting" / "symptom-index.json"
        )
        self.diagnosis_reference_index: Dict[str, List[str]] = {}
        for knowledge_id, item in self.items.items():
            if item.get("knowledge_type") != "diagnosis_reference":
                continue
            for code in item.get("exact_codes") or []:
                key = normalize_exact_code(str(code))
                self.diagnosis_reference_index.setdefault(key, []).append(
                    knowledge_id
                )
        for knowledge_ids in self.diagnosis_reference_index.values():
            knowledge_ids.sort()

    def resolve_faq(self, question: str, language: str) -> Dict[str, Any]:
        normalized = normalize_intent(question)
        if not normalized:
            return {
                "resolution_status": "evidence_insufficient",
                "reason_code": "FAQ_QUESTION_EMPTY",
                "question_normalized": normalized,
                "items": [],
                "sources": [],
            }
        route = _best_route(
            normalized,
            self.intent_index.get("entries") or {},
            self.intent_index.get("scope_boundaries") or {},
        )
        if route is None:
            return {
                "resolution_status": "evidence_insufficient",
                "reason_code": "FAQ_KNOWLEDGE_NOT_FOUND",
                "question_normalized": normalized,
                "items": [],
                "sources": [],
            }
        kind, matched_alias, payload, match_strategy, match_score = route
        if kind == "ambiguous":
            return {
                "resolution_status": "evidence_insufficient",
                "reason_code": "FAQ_INTENT_AMBIGUOUS",
                "question_normalized": normalized,
                "match_strategy": match_strategy,
                "match_score": match_score,
                "candidate_intent_keys": payload["candidate_intent_keys"],
                "items": [],
                "sources": [],
            }
        if kind == "scope_boundary":
            localized_message = payload.get("localized_message") or {}
            return {
                "resolution_status": "scope_boundary",
                "reason_code": "FAQ_SCOPE_BOUNDARY",
                "question_normalized": normalized,
                "matched_alias": matched_alias,
                "match_strategy": match_strategy,
                "match_score": match_score,
                "intent_key": payload.get("intent_key"),
                "route": payload.get("route"),
                "message": localized_message.get(language),
                "items": [],
                "sources": [],
            }
        resolved_items = _filter_items(
            payload.get("knowledge_ids") or [],
            self.items,
            language,
        )
        if not resolved_items:
            return {
                "resolution_status": "evidence_insufficient",
                "reason_code": "FAQ_SCOPE_FILTERED",
                "question_normalized": normalized,
                "matched_alias": matched_alias,
                "match_strategy": match_strategy,
                "match_score": match_score,
                "intent_key": payload.get("intent_key"),
                "items": [],
                "sources": [],
            }
        missing_translation = [
            item["knowledge_id"]
            for item in resolved_items
            if language == "en-US"
            and item.get("answer_status") != "reviewed_translation"
        ]
        if missing_translation:
            return {
                "resolution_status": "evidence_insufficient",
                "reason_code": "FAQ_REVIEWED_TRANSLATION_MISSING",
                "question_normalized": normalized,
                "matched_alias": matched_alias,
                "match_strategy": match_strategy,
                "match_score": match_score,
                "intent_key": payload.get("intent_key"),
                "missing_translation_knowledge_ids": missing_translation,
                "items": [],
                "sources": _source_summary(resolved_items),
            }
        return {
            "resolution_status": "matched",
            "reason_code": "FAQ_KNOWLEDGE_MATCHED",
            "question_normalized": normalized,
            "matched_alias": matched_alias,
            "match_strategy": match_strategy,
            "match_score": match_score,
            "intent_key": payload.get("intent_key"),
            "match_provenance": payload.get("provenance"),
            "knowledge_ids": [item["knowledge_id"] for item in resolved_items],
            "items": resolved_items,
            "sources": _source_summary(resolved_items),
        }

    def resolve_troubleshooting(
        self,
        *,
        exact_codes: Sequence[str] = (),
        evidence_text: str = "",
        language: str = "zh-CN",
        lifecycle_stage: str = "",
        platform: str = "",
    ) -> Dict[str, Any]:
        explicit_codes = [
            str(code).strip() for code in exact_codes if str(code).strip()
        ]
        detected_codes = extract_exact_codes(evidence_text)
        codes: List[str] = []
        seen_codes = set()
        for code in sorted(
            explicit_codes + detected_codes,
            key=lambda value: (-len(value), value.casefold()),
        ):
            normalized = normalize_exact_code(code)
            if normalized not in seen_codes:
                seen_codes.add(normalized)
                codes.append(code)

        exact_entries = self.exact_code_index.get("entries") or {}
        if codes:
            unknown_codes: List[str] = []
            for code in codes:
                key = normalize_exact_code(code)
                entry = exact_entries.get(key)
                if entry:
                    resolved_items = _filter_items(
                        entry.get("knowledge_ids") or [],
                        self.items,
                        language,
                        lifecycle_stage=lifecycle_stage,
                        platform=platform,
                    )
                    if resolved_items:
                        if not _reviewed_troubleshooting_guidance(
                            resolved_items, language
                        ):
                            return {
                                "resolution_status": "evidence_insufficient",
                                "match_type": "exact_code",
                                "reason_code": (
                                    "TROUBLESHOOTING_REVIEWED_GUIDANCE_MISSING"
                                ),
                                "matched_code": code,
                                "knowledge_ids": [
                                    item["knowledge_id"] for item in resolved_items
                                ],
                                "items": [],
                                "sources": _source_summary(resolved_items),
                                "symptom_fallback_allowed": False,
                            }
                        return {
                            "resolution_status": "matched",
                            "match_type": "exact_code",
                            "reason_code": "TROUBLESHOOTING_EXACT_CODE_MATCHED",
                            "matched_code": code,
                            "canonical_codes": entry.get("canonical_codes") or [],
                            "knowledge_ids": [
                                item["knowledge_id"] for item in resolved_items
                            ],
                            "items": resolved_items,
                            "sources": _source_summary(resolved_items),
                        }

                reference_ids = self.diagnosis_reference_index.get(key) or []
                if reference_ids:
                    resolved_items = _filter_items(
                        reference_ids,
                        self.items,
                        language,
                        lifecycle_stage=lifecycle_stage,
                        platform=platform,
                    )
                    if resolved_items:
                        if not _usable_diagnosis_reference_guidance(
                            resolved_items, language
                        ):
                            return {
                                "resolution_status": "evidence_insufficient",
                                "match_type": "exact_code",
                                "reason_code": (
                                    "DIAGNOSIS_REFERENCE_REVIEWED_GUIDANCE_MISSING"
                                ),
                                "matched_code": code,
                                "knowledge_ids": [
                                    item["knowledge_id"] for item in resolved_items
                                ],
                                "items": [],
                                "sources": _source_summary(resolved_items),
                                "symptom_fallback_allowed": False,
                            }
                        canonical_codes = sorted(
                            {
                                str(canonical)
                                for item in resolved_items
                                for canonical in item.get("exact_codes") or []
                            },
                            key=str.casefold,
                        )
                        return {
                            "resolution_status": "matched",
                            "match_type": "exact_code",
                            "reason_code": "DIAGNOSIS_REFERENCE_EXACT_CODE_MATCHED",
                            "matched_code": code,
                            "canonical_codes": canonical_codes,
                            "knowledge_ids": [
                                item["knowledge_id"] for item in resolved_items
                            ],
                            "items": resolved_items,
                            "sources": _source_summary(resolved_items),
                        }
                unknown_codes.append(code)
            return {
                "resolution_status": "evidence_insufficient",
                "match_type": "unknown_exact_code",
                "reason_code": "TROUBLESHOOTING_EXACT_CODE_UNKNOWN",
                "unknown_exact_codes": unknown_codes or codes,
                "symptom_fallback_allowed": False,
                "items": [],
                "sources": [],
            }

        normalized_evidence = normalize_intent(evidence_text)
        candidates: List[Tuple[int, str, List[str]]] = []
        for symptom, knowledge_ids in (
            self.symptom_index.get("entries") or {}
        ).items():
            score = _route_score(symptom, normalized_evidence)
            if score:
                candidates.append((score, symptom, list(knowledge_ids)))
        if not candidates:
            return {
                "resolution_status": "evidence_insufficient",
                "match_type": "none",
                "reason_code": "TROUBLESHOOTING_EVIDENCE_INSUFFICIENT",
                "symptom_fallback_allowed": True,
                "items": [],
                "sources": [],
            }
        candidates.sort(key=lambda value: (-value[0], value[1]))
        top_score = candidates[0][0]
        top_ids = sorted(
            {
                knowledge_id
                for score, _, knowledge_ids in candidates
                if score == top_score
                for knowledge_id in knowledge_ids
            }
        )
        resolved_items = _filter_items(
            top_ids,
            self.items,
            language,
            lifecycle_stage=lifecycle_stage,
            platform=platform,
        )
        if resolved_items and not _reviewed_troubleshooting_guidance(
            resolved_items, language
        ):
            return {
                "resolution_status": "evidence_insufficient",
                "match_type": "reviewed_guidance_missing",
                "reason_code": "TROUBLESHOOTING_REVIEWED_GUIDANCE_MISSING",
                "candidate_knowledge_ids": [
                    item["knowledge_id"] for item in resolved_items
                ],
                "items": [],
                "sources": _source_summary(resolved_items),
            }
        if len(resolved_items) != 1:
            return {
                "resolution_status": "evidence_insufficient",
                "match_type": "ambiguous_symptom",
                "reason_code": "TROUBLESHOOTING_SYMPTOM_AMBIGUOUS",
                "candidate_knowledge_ids": [
                    item["knowledge_id"] for item in resolved_items
                ],
                "items": [],
                "sources": [],
            }
        return {
            "resolution_status": "matched",
            "match_type": "symptom",
            "reason_code": "TROUBLESHOOTING_SYMPTOM_MATCHED",
            "knowledge_ids": [resolved_items[0]["knowledge_id"]],
            "items": resolved_items,
            "sources": _source_summary(resolved_items),
        }


_DEFAULT_RESOLVER: Optional[KnowledgeResolver] = None


def get_knowledge_resolver() -> KnowledgeResolver:
    global _DEFAULT_RESOLVER
    if _DEFAULT_RESOLVER is None:
        _DEFAULT_RESOLVER = KnowledgeResolver()
    return _DEFAULT_RESOLVER
