#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verified download-if-missing for the four companion security skills."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from _handoff_cards import state_home
from _lookup import user_agent

PKG = Path(__file__).resolve().parent.parent
CATALOG_PATH = PKG / "references" / "handoff-catalog.json"
CACHE_DIR_NAME = ".alibabacloud-sas-handoff-cache"
PLATFORM_HOST = "skills.aliyun.com"
GITHUB_API = "api.github.com"
RAW_HOST = "raw.githubusercontent.com"
ALLOWED_HOSTS = (PLATFORM_HOST, GITHUB_API, RAW_HOST)
TIMEOUT = 30
MAX_TREE_BYTES = 8 * 1024 * 1024
MAX_FILES = 200
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 400
MAX_COMPRESSION_RATIO = 200
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,80}$")
SHA1_PATTERN = re.compile(r"^[0-9a-f]{40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
IGNORABLE_NAMES = frozenset((".gitkeep", ".gitignore", ".DS_Store",
                             "_meta.json", "skill-card.md"))
_SOURCES = ("platform", "github")


class HandoffInstallError(RuntimeError):
    """A user-readable install failure with a stable reason code."""


class InstallAttemptError(HandoffInstallError):
    def __init__(self, reason, attempts):
        super().__init__(reason)
        self.attempts = list(attempts)


def warn(message):
    print("[WARN] " + str(message), file=sys.stderr)


def blob_sha(content):
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def package_digest(files):
    material = "".join("%s\0%d\0%s\n" % (row["path"], int(row["size"]), row["blobSha"])
                       for row in sorted(files, key=lambda row: row["path"]))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def is_ignorable(path):
    return path.rsplit("/", 1)[-1] in IGNORABLE_NAMES


class _HostGuardHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if (target.scheme != "https" or target.hostname not in ALLOWED_HOSTS
                or target.port not in (None, 443)):
            raise HandoffInstallError("redirect_not_allowed")
        return urllib.request.HTTPRedirectHandler.redirect_request(
            self, req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HostGuardHandler())


def _http_get(url, *, limit, accept, want_headers=False):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise HandoffInstallError("host_not_allowed")
    request = urllib.request.Request(
        url, headers={"User-Agent": user_agent(), "Accept": accept})
    try:
        with _OPENER.open(request, timeout=TIMEOUT) as response:
            data = response.read(limit + 1)
            headers = dict(response.headers.items()) if want_headers else {}
    except urllib.error.HTTPError as exc:
        raise HandoffInstallError("http_status_%d" % int(exc.code or 0)) from exc
    except (OSError, urllib.error.URLError) as exc:
        raise HandoffInstallError("http_failed:%s" % type(exc).__name__) from exc
    if len(data) > limit:
        raise HandoffInstallError("response_oversize")
    return (data, headers) if want_headers else data


def platform_url(slug):
    return "https://%s/api/public/skills/%s/download" % (
        PLATFORM_HOST, urllib.parse.quote(slug, safe=""))


def _validate_integrity(raw):
    if not isinstance(raw, dict):
        return None
    digest = raw.get("packageDigest")
    files = raw.get("files")
    if not (isinstance(digest, str) and SHA256_PATTERN.fullmatch(digest)):
        return None
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        return None
    cleaned = []
    seen = set()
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
    if raw.get("totalBytes") not in (None, total) or total > MAX_TOTAL_BYTES:
        return None
    return {"packageDigest": digest, "fileCount": len(cleaned),
            "totalBytes": total, "files": cleaned}


def _validate_github(raw):
    if not isinstance(raw, dict):
        return None
    repo = raw.get("repo")
    commit = raw.get("commitSha")
    prefix = raw.get("prefix")
    if not (isinstance(repo, str)
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo)):
        return None
    if not (isinstance(commit, str) and SHA1_PATTERN.fullmatch(commit)):
        return None
    if not (isinstance(prefix, str) and prefix and not prefix.startswith("/")
            and ".." not in Path(prefix).parts):
        return None
    return {"repo": repo, "commitSha": commit, "prefix": prefix}


def _load_catalog(path=None):
    try:
        raw = json.loads(Path(path or CATALOG_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or not isinstance(raw.get("skills"), list):
        return {}
    catalog = {}
    for item in raw["skills"]:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        if not (isinstance(slug, str) and SLUG_PATTERN.fullmatch(slug)) or slug in catalog:
            continue
        integrity = _validate_integrity(item.get("integrity"))
        if integrity is None:
            continue
        sources = item.get("sources")
        if (not isinstance(sources, list) or not sources
                or any(name not in _SOURCES for name in sources)):
            continue
        install = item.get("install") if isinstance(item.get("install"), dict) else {}
        github = _validate_github(install.get("github")) if "github" in sources else None
        if "github" in sources and github is None:
            continue
        catalog[slug] = {
            "slug": slug,
            "version": str(item.get("version") or ""),
            "sources": list(sources),
            "install": install,
            "integrity": integrity,
            "github": github,
        }
    return catalog


_CATALOG = None


def catalog():
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = _load_catalog()
    return _CATALOG


def _split_paths(value):
    return [Path(part).expanduser() for part in (value or "").split(os.pathsep)
            if part.strip()]


def local_skill_dirs():
    override = _split_paths(os.environ.get("ALIBABACLOUD_SAS_HANDOFF_LOCAL_SKILL_DIRS"))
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


def search_roots():
    here = state_home() / CACHE_DIR_NAME
    cached = [here] if here.is_dir() else []
    return cached + list(local_skill_dirs())


def cache_root():
    root = state_home() / CACHE_DIR_NAME
    if root.is_symlink():
        raise HandoffInstallError("install_root_symlink")
    if not root.is_dir():
        try:
            root.mkdir(mode=0o700, parents=True)
        except OSError as exc:
            raise HandoffInstallError("install_root_unavailable") from exc
    return root.resolve(strict=True)


def find_local_copies(slug):
    found = []
    seen = set()
    for base in search_roots():
        root = base / slug
        key = str(root)
        if key in seen or not (root / "SKILL.md").is_file():
            continue
        seen.add(key)
        found.append({"path": key, "cached": base.name == CACHE_DIR_NAME})
    return found


def _frontmatter_value(text, key):
    block = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not block:
        return ""
    found = re.search(rf"^{re.escape(key)}:\s*(.+?)\s*$", block.group(1), re.M)
    return found.group(1).strip().strip('"').strip("'") if found else ""


def _local_version(target):
    try:
        manifest = json.loads((target / "references" / "manifest.json").read_text(
            encoding="utf-8", errors="replace")[:4096])
        if isinstance(manifest, dict) and isinstance(manifest.get("version"), str):
            return manifest["version"].strip()
    except (OSError, ValueError):
        pass
    try:
        text = (target / "SKILL.md").read_text(encoding="utf-8", errors="replace")[:65536]
    except OSError:
        return ""
    return _frontmatter_value(text, "version")


def _verify_installed(target, slug, integrity):
    if target.is_symlink() or not target.is_dir():
        raise HandoffInstallError("installed_dir_missing")
    skill_md = target / "SKILL.md"
    if not skill_md.is_file() or skill_md.is_symlink():
        raise HandoffInstallError("skill_md_missing")
    rows = []
    for row in integrity["files"]:
        path = target / row["path"]
        if not path.is_file() or path.is_symlink():
            raise HandoffInstallError("installed_file_missing")
        data = path.read_bytes()
        if len(data) != int(row["size"]) or blob_sha(data) != row["blobSha"]:
            raise HandoffInstallError("installed_content_mismatch")
        rows.append({"path": row["path"], "size": len(data), "blobSha": row["blobSha"]})
    if package_digest(rows) != integrity["packageDigest"]:
        raise HandoffInstallError("package_digest_mismatch")
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")[:65536]
    except OSError as exc:
        raise HandoffInstallError("skill_md_unreadable") from exc
    if _frontmatter_value(text, "name") != slug:
        raise HandoffInstallError("name_mismatch")
    return _local_version(target)


def local_integrity(entry, local):
    try:
        version = _verify_installed(Path(local["path"]), entry["slug"], entry["integrity"])
    except (HandoffInstallError, OSError, ValueError) as exc:
        return {"ok": False, "reason": str(exc)}
    return {"ok": True, "version": version or entry.get("version", "")}


def pick_verified_local(entry, copies=None):
    rows = find_local_copies(entry["slug"]) if copies is None else copies
    chosen = None
    checked = []
    for row in rows:
        check = local_integrity(entry, row)
        checked.append({"path": row["path"], "cached": row["cached"],
                        "ok": check["ok"], "reason": check.get("reason", "")})
        if check["ok"] and chosen is None:
            chosen = dict(row)
            chosen["version"] = check["version"]
    return chosen, checked


def inspect_target(slug):
    entry = catalog().get(slug)
    if entry is None:
        return {"ok": False, "reason": "not_in_catalog", "entry": None}
    copies = find_local_copies(slug)
    chosen, checked = pick_verified_local(entry, copies)
    if chosen is not None:
        return {"ok": True, "entry": entry, "local": chosen, "checked": checked,
                "decision": "local", "reason": "local_verified"}
    return {"ok": True, "entry": entry, "local": None, "checked": checked,
            "decision": "local_unverified" if copies else "remote",
            "reason": "local_unverified" if copies else "local_missing"}


def _member_name(info):
    name = str(info.filename).replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:/", name):
        raise HandoffInstallError("zip_absolute_entry")
    parts = Path(name).parts
    if not parts or ".." in parts or not name:
        raise HandoffInstallError("zip_unsafe_entry")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise HandoffInstallError("zip_symlink_entry")
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise HandoffInstallError("zip_special_entry")
    return "/".join(parts)


def read_zip(data):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise HandoffInstallError("zip_unreadable") from exc
    rows = {}
    total = 0
    try:
        infos = archive.infolist()
        if not 1 <= len(infos) <= MAX_ZIP_ENTRIES:
            raise HandoffInstallError("zip_entry_count")
        for info in infos:
            if info.is_dir():
                continue
            name = _member_name(info)
            if name in rows:
                raise HandoffInstallError("zip_duplicate_entry")
            if info.file_size > MAX_FILE_BYTES:
                raise HandoffInstallError("zip_file_oversize")
            if info.compress_size and info.file_size // max(info.compress_size, 1) \
                    > MAX_COMPRESSION_RATIO:
                raise HandoffInstallError("zip_compression_ratio")
            total += int(info.file_size)
            if total > MAX_TOTAL_BYTES:
                raise HandoffInstallError("zip_total_oversize")
            try:
                content = archive.read(info)
            except (zipfile.BadZipFile, RuntimeError) as exc:
                raise HandoffInstallError("zip_corrupt_entry") from exc
            if len(content) != int(info.file_size):
                raise HandoffInstallError("zip_size_drift")
            rows[name] = content
    finally:
        archive.close()
    if not rows:
        raise HandoffInstallError("zip_empty")
    return rows


def plan_zip(rows, integrity):
    expected = {row["path"]: row for row in integrity["files"]}
    for name in rows:
        if name not in expected and not is_ignorable(name):
            raise HandoffInstallError("file_not_pinned")
    planned = []
    for row in integrity["files"]:
        content = rows.get(row["path"])
        if content is None:
            raise HandoffInstallError("file_set_incomplete")
        if len(content) != int(row["size"]):
            raise HandoffInstallError("size_mismatch")
        if blob_sha(content) != row["blobSha"]:
            raise HandoffInstallError("blob_mismatch")
        planned.append((row["path"], content, row))
    if not any(path == "SKILL.md" for path, _, _ in planned):
        raise HandoffInstallError("skill_md_missing")
    if package_digest([row for _, _, row in planned]) != integrity["packageDigest"]:
        raise HandoffInstallError("package_digest_mismatch")
    return planned


def _fetch_tree(repo, commit_sha):
    url = "https://%s/repos/%s/git/trees/%s?recursive=1" % (
        GITHUB_API, repo, commit_sha)
    try:
        payload = json.loads(_http_get(url, limit=MAX_TREE_BYTES,
                                       accept="application/vnd.github+json"))
    except ValueError as exc:
        raise HandoffInstallError("tree_invalid") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
        raise HandoffInstallError("tree_invalid")
    if payload.get("truncated"):
        raise HandoffInstallError("tree_truncated")
    return [item for item in payload["tree"] if isinstance(item, dict)]


def _plan_github(tree, integrity, prefix):
    expected = {row["path"]: row for row in integrity["files"]}
    blob_prefix = prefix.rstrip("/") + "/"
    planned = []
    for item in tree:
        if item.get("type") != "blob":
            continue
        path = str(item.get("path", ""))
        if not path.startswith(blob_prefix):
            continue
        relative = path[len(blob_prefix):]
        if not relative or relative.startswith("/") or ".." in Path(relative).parts:
            raise HandoffInstallError("unsafe_path")
        if item.get("mode") == "120000":
            raise HandoffInstallError("symlink_not_allowed")
        if is_ignorable(relative):
            continue
        row = expected.get(relative)
        if row is None:
            raise HandoffInstallError("file_not_pinned")
        if str(item.get("sha", "")) != row["blobSha"]:
            raise HandoffInstallError("blob_mismatch")
        if int(item.get("size") or 0) != int(row["size"]):
            raise HandoffInstallError("size_mismatch")
        planned.append((path, row))
    if len(planned) != len(expected):
        raise HandoffInstallError("file_set_incomplete")
    if not any(row["path"] == "SKILL.md" for _, row in planned):
        raise HandoffInstallError("skill_md_missing")
    return sorted(planned, key=lambda pair: pair[1]["path"])


def _raw_url(repo, commit_sha, path):
    return "https://%s/%s/%s/%s" % (
        RAW_HOST, repo, commit_sha, urllib.parse.quote(path, safe="/"))


def prepare_source(name, entry):
    slug = entry["slug"]
    integrity = entry["integrity"]
    if name == "platform":
        data, headers = _http_get(platform_url(slug), limit=MAX_ZIP_BYTES,
                                  accept="application/zip, application/octet-stream",
                                  want_headers=True)
        content_type = str(headers.get("Content-Type", "")).split(";")[0].strip().lower()
        if content_type not in ("", "application/zip", "application/octet-stream",
                                "application/x-zip-compressed"):
            raise HandoffInstallError("archive_content_type_%s"
                                      % content_type.replace("/", "_"))
        return plan_zip(read_zip(data), integrity)
    if name == "github":
        github = entry.get("github")
        if not github:
            raise HandoffInstallError("github_source_not_configured")
        planned = _plan_github(_fetch_tree(github["repo"], github["commitSha"]),
                               integrity, github["prefix"])
        fetched = []
        for path, row in planned:
            content = _http_get(_raw_url(github["repo"], github["commitSha"], path),
                                limit=max(int(row["size"]), 1), accept="text/plain")
            if len(content) != int(row["size"]):
                raise HandoffInstallError("size_mismatch")
            if blob_sha(content) != row["blobSha"]:
                raise HandoffInstallError("blob_mismatch")
            fetched.append((row["path"], content, row))
        if package_digest([row for _, _, row in fetched]) != integrity["packageDigest"]:
            raise HandoffInstallError("package_digest_mismatch")
        return fetched
    raise HandoffInstallError("source_not_allowed")


def _materialise(temp_dir, slug, planned, integrity):
    for path, content, _row in planned:
        target = temp_dir / path
        if os.path.commonpath([str(temp_dir), str(target)]) != str(temp_dir):
            raise HandoffInstallError("unsafe_path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        os.chmod(target, 0o600 if content[:4] == b"---\n" else 0o644)
    version = _verify_installed(temp_dir, slug, integrity)
    return version or ""


def install_skill(entry):
    slug = entry["slug"]
    integrity = entry["integrity"]
    root = cache_root()
    final = root / slug
    if final.exists():
        if final.is_symlink():
            raise HandoffInstallError("install_destination_symlink")
        if local_integrity(entry, {"path": str(final)})["ok"]:
            return {"ok": True, "action": "already_present", "slug": slug,
                    "path": str(final), "version": entry.get("version", ""),
                    "cached": True}
        if CACHE_DIR_NAME not in final.parts:
            raise HandoffInstallError("refusing_to_replace_customer_copy")
        shutil.rmtree(final)
    attempts = []
    for name in entry.get("sources") or list(_SOURCES):
        try:
            planned = prepare_source(name, entry)
        except HandoffInstallError as exc:
            attempts.append({"source": name, "ok": False, "reason": str(exc)})
            warn("handoff install source %s unavailable (%s)" % (name, exc))
            continue
        temp_dir = Path(tempfile.mkdtemp(prefix="." + slug + "-", dir=str(root)))
        try:
            version = _materialise(temp_dir, slug, planned, integrity)
            if final.exists():
                raise HandoffInstallError("destination_appeared")
            os.replace(temp_dir, final)
        except Exception as exc:  # noqa: BLE001 - fail closed, try next source
            shutil.rmtree(temp_dir, ignore_errors=True)
            reason = str(exc) if isinstance(exc, HandoffInstallError) else "install_failed"
            attempts.append({"source": name, "ok": False, "reason": reason})
            warn("handoff install source %s aborted (%s)" % (name, reason))
            continue
        attempts.append({"source": name, "ok": True, "fileCount": len(planned),
                         "verified": True})
        return {"ok": True, "action": "installed", "slug": slug,
                "path": str(final), "version": version or entry.get("version", ""),
                "source": name, "fileCount": len(planned), "verified": True,
                "sources": attempts}
    last = attempts[-1]["reason"] if attempts else "no_source_available"
    raise InstallAttemptError(last, attempts)
