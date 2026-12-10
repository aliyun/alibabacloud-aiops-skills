#!/usr/bin/env python3
"""Validate and import the reviewed Server/job_type=0 knowledge Bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Set


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = (
    ROOT.parent
    / "smc-faq-data"
    / "bundles"
    / "alibabacloud-smc-migration"
    / "server-job-type-0"
)
DEFAULT_TARGET = ROOT / "references" / "knowledge" / "server-job-type-0"
COMMAND_REGISTRY = ROOT / "scripts" / "command_registry.py"
LEGACY_SEQUENCE_ID_RE = re.compile(r"\b(?:FAQ|ERR)-\d{3}\b", re.IGNORECASE)
LOCAL_ABSOLUTE_PATH_RE = re.compile(r"(?:/Users/|[A-Za-z]:\\Users\\)")
CREDENTIAL_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|access_key_id|access_key_secret|ak|sk)\b"
    r"\s*[:=]\s*[\"']?[A-Za-z0-9/+_.=-]{6,}"
)
FORBIDDEN_RUNTIME_KEYS = {
    "auto_fixable",
    "automation_eligible",
    "operation_keys",
    "confirmation_required",
    "registry_record_id",
    "migration_registry",
}


class KnowledgeBundleError(ValueError):
    """Raised when the imported Bundle violates its runtime contract."""


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def stable_hash(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256_bytes(payload)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def without_hash(payload: Mapping[str, Any], field: str) -> Dict[str, Any]:
    result = dict(payload)
    result.pop(field, None)
    return result


def iter_keys(value: Any) -> Iterable[str]:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            yield str(key)
            yield from iter_keys(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from iter_keys(nested)


def _safe_artifact_path(root: Path, value: str) -> Path:
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".json":
        raise KnowledgeBundleError(f"invalid Bundle artifact path: {value}")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as error:
        raise KnowledgeBundleError(
            f"Bundle artifact escapes root: {value}"
        ) from error
    return resolved


def _validate_public_items(payload: Mapping[str, Any], relative_path: str) -> None:
    if "items" not in payload:
        return
    items = payload.get("items") or []
    if payload.get("item_count") != len(items):
        raise KnowledgeBundleError(f"item_count mismatch: {relative_path}")
    seen: Set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise KnowledgeBundleError(f"invalid item in {relative_path}")
        knowledge_id = str(item.get("knowledge_id") or "")
        if not knowledge_id.startswith("ki.") or knowledge_id in seen:
            raise KnowledgeBundleError(
                f"invalid or duplicate knowledge_id in {relative_path}: {knowledge_id}"
            )
        seen.add(knowledge_id)
        if item.get("migration_category") != "server" or item.get("job_type") != 0:
            raise KnowledgeBundleError(
                f"non-Server/job_type=0 item in {relative_path}: {knowledge_id}"
            )
        if item.get("migration_family") != "agent_based":
            raise KnowledgeBundleError(
                f"non-agent-based item in {relative_path}: {knowledge_id}"
            )
        if item.get("action_policy") != "evidence_only":
            raise KnowledgeBundleError(
                f"non-evidence item in {relative_path}: {knowledge_id}"
            )
        if item.get("authority") not in {"official", "client_source_logic"}:
            raise KnowledgeBundleError(
                f"unreviewed authority in {relative_path}: {knowledge_id}"
            )
        if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("knowledge_sha256") or "")):
            raise KnowledgeBundleError(
                f"invalid knowledge hash in {relative_path}: {knowledge_id}"
            )
        localized = item.get("localized_answer") or {}
        if localized.get("source_knowledge_sha256") != item.get("knowledge_sha256"):
            raise KnowledgeBundleError(
                f"localization source hash mismatch: {knowledge_id}"
            )
        if not str((localized.get("zh-CN") or {}).get("text") or "").strip():
            raise KnowledgeBundleError(f"missing zh-CN answer: {knowledge_id}")
        en_us = localized.get("en-US") or {}
        if en_us.get("status") == "reviewed_translation" and not str(
            en_us.get("text") or ""
        ).strip():
            raise KnowledgeBundleError(
                f"reviewed English answer is empty: {knowledge_id}"
            )
        if item.get("knowledge_type") == "troubleshooting" and item.get(
            "exact_codes"
        ):
            if (
                (localized.get("zh-CN") or {}).get("status")
                != "reviewed_source_excerpt"
                or en_us.get("status") != "reviewed_translation"
            ):
                raise KnowledgeBundleError(
                    "exact-code troubleshooting guidance is not reviewed "
                    f"bilingually: {knowledge_id}"
                )
        source_refs = item.get("source_refs") or []
        if not source_refs:
            raise KnowledgeBundleError(f"missing source refs: {knowledge_id}")
        for source_ref in source_refs:
            if not re.fullmatch(
                r"[0-9a-f]{64}", str(source_ref.get("snapshot_sha256") or "")
            ):
                raise KnowledgeBundleError(f"invalid source snapshot: {knowledge_id}")
            if not source_ref.get("section_path"):
                raise KnowledgeBundleError(f"missing source section: {knowledge_id}")
            authority = source_ref.get("authority")
            if authority == "official" and not source_ref.get("source_url"):
                raise KnowledgeBundleError(f"missing official URL: {knowledge_id}")
            if authority == "client_source_logic" and not source_ref.get(
                "source_revision"
            ):
                raise KnowledgeBundleError(
                    f"missing client source revision: {knowledge_id}"
                )


def validate_bundle(
    root: Path,
    command_registry: Path = COMMAND_REGISTRY,
) -> Dict[str, Any]:
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise KnowledgeBundleError(f"Bundle manifest is missing: {manifest_path}")
    if not command_registry.is_file():
        raise KnowledgeBundleError(
            f"consumer command registry is missing: {command_registry}"
        )
    manifest = load_json(manifest_path)
    if manifest.get("schema_version") != 1:
        raise KnowledgeBundleError("unsupported Bundle schema_version")
    if (
        manifest.get("bundle_id")
        != "alibabacloud-smc-migration/server-job-type-0"
        or manifest.get("migration_category") != "server"
        or manifest.get("job_type") != 0
        or manifest.get("migration_family") != "agent_based"
    ):
        raise KnowledgeBundleError("Bundle scope must be Server/job_type=0/agent_based")
    if manifest.get("action_policy") != "evidence_only":
        raise KnowledgeBundleError("Bundle action_policy must be evidence_only")
    if stable_hash(without_hash(manifest, "manifest_sha256")) != manifest.get(
        "manifest_sha256"
    ):
        raise KnowledgeBundleError("Bundle manifest_sha256 mismatch")
    if manifest.get("consumer_command_registry_sha256") != sha256_file(
        command_registry
    ):
        raise KnowledgeBundleError("consumer command registry hash mismatch")
    artifacts = manifest.get("artifacts") or []
    if not artifacts or stable_hash(artifacts) != manifest.get(
        "bundle_content_sha256"
    ):
        raise KnowledgeBundleError("Bundle content manifest mismatch")

    declared_paths: Set[str] = set()
    item_count = 0
    for artifact in artifacts:
        relative_path = str(artifact.get("path") or "")
        if relative_path in declared_paths:
            raise KnowledgeBundleError(f"duplicate Bundle artifact: {relative_path}")
        declared_paths.add(relative_path)
        path = _safe_artifact_path(root, relative_path)
        if not path.is_file():
            raise KnowledgeBundleError(f"Bundle artifact is missing: {relative_path}")
        payload = load_json(path)
        if stable_hash(without_hash(payload, "payload_sha256")) != payload.get(
            "payload_sha256"
        ):
            raise KnowledgeBundleError(f"payload hash mismatch: {relative_path}")
        if payload.get("payload_sha256") != artifact.get("payload_sha256"):
            raise KnowledgeBundleError(f"manifest artifact hash mismatch: {relative_path}")
        if payload.get("migration_category") != "server" or payload.get(
            "job_type"
        ) != 0:
            raise KnowledgeBundleError(f"artifact scope mismatch: {relative_path}")
        _validate_public_items(payload, relative_path)
        item_count += len(payload.get("items") or [])

    actual_paths = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.json")
        if path.is_file() and path.name != "manifest.json"
    }
    if actual_paths != declared_paths:
        raise KnowledgeBundleError(
            "Bundle artifact set mismatch: "
            f"missing={sorted(declared_paths - actual_paths)}, "
            f"unexpected={sorted(actual_paths - declared_paths)}"
        )
    if item_count != manifest.get("item_count"):
        raise KnowledgeBundleError("Bundle manifest item_count mismatch")

    payload_tree = {
        "manifest.json": manifest,
        **{path: load_json(root / path) for path in sorted(declared_paths)},
    }
    serialized = json.dumps(payload_tree, ensure_ascii=False)
    if LEGACY_SEQUENCE_ID_RE.search(serialized):
        raise KnowledgeBundleError("legacy FAQ/ERR sequence ID leaked into Bundle")
    if LOCAL_ABSOLUTE_PATH_RE.search(serialized):
        raise KnowledgeBundleError("local absolute path leaked into Bundle")
    if CREDENTIAL_ASSIGNMENT_RE.search(serialized):
        raise KnowledgeBundleError("credential assignment leaked into Bundle")
    forbidden_keys = FORBIDDEN_RUNTIME_KEYS & set(iter_keys(payload_tree))
    if forbidden_keys:
        raise KnowledgeBundleError(
            f"forbidden runtime keys leaked into Bundle: {sorted(forbidden_keys)}"
        )
    return manifest


def _atomic_copy(source: Path, target: Path) -> bool:
    payload = source.read_bytes()
    if target.is_file() and target.read_bytes() == payload:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".part")
    temporary.write_bytes(payload)
    os.replace(temporary, target)
    return True


def import_bundle(source: Path, target: Path) -> Dict[str, Any]:
    manifest = validate_bundle(source)
    expected_paths = {
        "manifest.json",
        *(str(artifact["path"]) for artifact in manifest["artifacts"]),
    }
    if target.exists():
        unexpected = {
            path.relative_to(target).as_posix()
            for path in target.rglob("*.json")
            if path.is_file()
        } - expected_paths
        if unexpected:
            raise KnowledgeBundleError(
                f"target contains unexpected Bundle artifacts: {sorted(unexpected)}"
            )
    changed_files = 0
    for relative_path in sorted(expected_paths):
        source_path = _safe_artifact_path(source, relative_path)
        target_path = _safe_artifact_path(target, relative_path)
        changed_files += int(_atomic_copy(source_path, target_path))
    imported_manifest = validate_bundle(target)
    if imported_manifest != manifest:
        raise KnowledgeBundleError("imported Bundle differs from validated source")
    return {
        "ok": True,
        "changed_files": changed_files,
        "bundle_id": manifest["bundle_id"],
        "item_count": manifest["item_count"],
        "bundle_content_sha256": manifest["bundle_content_sha256"],
        "manifest_sha256": manifest["manifest_sha256"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate or import the reviewed Server/job_type=0 knowledge Bundle."
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    args = parser.parse_args()
    try:
        if args.write:
            result = import_bundle(args.source.resolve(), args.target.resolve())
        else:
            manifest = validate_bundle(args.target.resolve())
            result = {
                "ok": True,
                "changed_files": 0,
                "bundle_id": manifest["bundle_id"],
                "item_count": manifest["item_count"],
                "bundle_content_sha256": manifest["bundle_content_sha256"],
                "manifest_sha256": manifest["manifest_sha256"],
            }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, KeyError, json.JSONDecodeError, KnowledgeBundleError) as error:
        print(
            json.dumps(
                {"ok": False, "error": str(error)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
