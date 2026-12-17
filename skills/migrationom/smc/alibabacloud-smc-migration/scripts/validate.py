#!/usr/bin/env python3
"""静态合规门禁 — 阿里云 Cloud Skill 平台 Agent Skills Spec v0.1.0。

本脚本在 CI / 本地提交前运行,失败立即退出非零码。覆盖项:

- §2.1 frontmatter schema(name kebab-case + alibabacloud- 前缀;description ≤1024 无 <>;
  license/compatibility/metadata 字段齐全；目标平台 profile 优先)
- metadata.version 与 references/manifest.json 的发布版本一致
- §3.2.1 SKILL.md ≤500 行
- §3.2.3 references 单文件 >200 行需带 TOC
- §3.2.6 references 内部禁止跨文件引用(单向引用从 SKILL.md 流向 references/)
- §1.3.2 scripts/requirements.txt 必须使用 `==` 锁版本
- related_apis.yaml ↔ references/ram-policies.md 一一对应
- §1.1.7 license 由 frontmatter 声明，发布包不重复签入 LICENSE 文件
- §1.3.1 scripts/smc_ops.py 禁止通过 sshpass 参数传递密码(密码进程可见)
- §1.4.2 关键写操作需通过 Registry mutation receipt 跨进程复用 ClientToken
- 首次迁移、通用能力问答与 Stage 7 路由需通过宿主无关的轨迹行为门禁

用法:
  python3 scripts/validate.py        # 全部检查,失败退出 1
  python3 scripts/validate.py --json # 输出 JSON 报告
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any, List

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
PLATFORM_SCHEMA_PATH = (
    ROOT / "tests" / "fixtures" / "agenthub-frontmatter.schema.json"
)
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from validation_sources import read_contract_source
from runtime_architecture import architecture_problems

from command_registry import (
    USER_OUTPUT_CONTRACTS,
    command_names,
    get_commands,
    validate_registry,
    validate_user_output_contracts,
)
from generate_command_reference import expected_command_files, render_reference
from import_knowledge_bundle import (
    DEFAULT_TARGET as SERVER_KNOWLEDGE_BUNDLE,
    KnowledgeBundleError,
    validate_bundle as validate_knowledge_bundle,
)

# 行数门禁
SKILL_MD_MAX_LINES = 500
SKILL_MD_PROGRESSIVE_MAX_LINES = 300
SKILL_MD_PROGRESSIVE_MAX_WORDS = 4500
REFERENCE_FILE_SOFT_LIMIT = 200  # 超过需要带 TOC

NAME_PATTERN = re.compile(r"^alibabacloud-[a-z0-9]+(-[a-z0-9]+)*$")
DESCRIPTION_MAX = 1024
DISCOVERY_SCOPE_MARKERS = (
    "仅在用户明确表达 SMC 或服务器迁移领域意图时使用",
    "不用于通用助手能力介绍",
    "与服务器迁移无关的问题",
)
DISCOVERY_INTENT_MARKERS = (
    "迁移咨询",
    "SMC FAQ",
    "SMC 客户端报错",
    "错误码",
    "导入迁移源失败",
    "日志诊断",
    "故障排查",
    "SourceId/JobId 前",
)
MANUAL_REMOTE_ROUTE_MARKERS = (
    "远程服务器无法使用 SSH",
    "无法提供 SSH 凭据",
    "手动执行客户端脚本",
    "手动导入迁移源",
    "SourceId",
)


def _fail(checks: List[dict], name: str, msg: str) -> None:
    checks.append({"name": name, "ok": False, "message": msg})


def _ok(checks: List[dict], name: str, msg: str = "") -> None:
    checks.append({"name": name, "ok": True, "message": msg})


def check_knowledge_bundle_contract(checks: List[dict]) -> None:
    problems: List[str] = []
    try:
        manifest = validate_knowledge_bundle(SERVER_KNOWLEDGE_BUNDLE)
    except (OSError, KeyError, json.JSONDecodeError, KnowledgeBundleError) as error:
        manifest = {}
        problems.append(str(error))
    if manifest:
        if manifest.get("item_count", 0) < 100:
            problems.append("Server Bundle item_count unexpectedly regressed below 100")
        counts = manifest.get("item_counts_by_knowledge_type") or {}
        for knowledge_type in (
            "faq",
            "troubleshooting",
            "constraints",
            "billing",
            "overview",
            "diagnosis_reference",
            "log_diagnosis",
        ):
            if not counts.get(knowledge_type):
                problems.append(
                    f"Server Bundle lacks knowledge subtype: {knowledge_type}"
                )
        if (manifest.get("item_counts_by_authority") or {}).get(
            "supplemental", 0
        ):
            problems.append("Server Bundle contains supplemental answer bodies")
    required_files = {
        "scripts/import_knowledge_bundle.py": [
            "def validate_bundle(",
            "consumer command registry hash mismatch",
            "legacy FAQ/ERR sequence ID leaked into Bundle",
        ],
        "tests/test_knowledge_bundle.py": [
            "test_committed_server_bundle_is_valid",
            "test_import_is_idempotent",
            "test_payload_tampering_fails_closed",
        ],
        "scripts/knowledge_resolver.py": [
            "class KnowledgeResolver",
            "def canonicalize_faq_intent(",
            "FAQ_FUZZY_MIN_SCORE",
            "FAQ_FUZZY_MIN_MARGIN",
            "FAQ_UNSCOPED_AUTO_ALIASES",
            "def _best_fuzzy_route(",
            "def resolve_faq(",
            "def resolve_troubleshooting(",
            "GUESTOS",
            "DIAGNOSIS_REFERENCE_EXACT_CODE_MATCHED",
            "DIAGNOSIS_REFERENCE_REVIEWED_GUIDANCE_MISSING",
            "TROUBLESHOOTING_EXACT_CODE_UNKNOWN",
        ],
        "tests/test_knowledge_resolver.py": [
            "test_faq_compound_intent_returns_two_official_items",
            "test_faq_natural_question_wrapper_matches_reviewed_alias",
            "test_faq_reordered_paraphrase_uses_high_confidence_fuzzy_alias",
            "test_faq_broad_questions_still_fail_closed",
            "test_unscoped_automatic_section_aliases_fail_closed",
            "test_faq_close_fuzzy_targets_fail_ambiguous",
            "test_every_published_faq_alias_resolves_to_its_declared_target",
            "test_every_published_scope_boundary_keeps_its_route",
            "test_support_question_variants_keep_the_same_evidence_target",
            "test_guestos_diagnosis_reference_matches_by_exact_code",
            "test_every_guestos_reference_is_reachable_by_code_and_platform",
            "test_guestos_english_reference_without_reviewed_translation_fails_closed",
            "test_unknown_exact_code_never_falls_back_to_symptoms",
        ],
        "tests/test_answer_smc_faq.py": [
            "test_billing_answer_is_code_owned_and_traceable",
            "test_natural_resumable_transfer_question_returns_reviewed_fact",
            "test_unknown_question_stops_without_model_fallback",
        ],
        "references/workflows/faq-quick.md": [
            "Matching is code-owned and exact-first",
            "score character n-grams only against reviewed",
            "fails closed",
            "never searches answer bodies",
        ],
    }
    for relative_path, markers in required_files.items():
        path = ROOT / relative_path
        if not path.is_file():
            problems.append(f"{relative_path}: missing")
            continue
        text = read_contract_source(path)
        for marker in markers:
            if marker not in text:
                problems.append(f"{relative_path}: lacks {marker}")
    if problems:
        _fail(checks, "knowledge_bundle.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "knowledge_bundle.contract",
            "Server/job_type=0 Bundle scope, hashes, authority, subtypes, and consumer registry binding are valid",
        )


def check_legacy_knowledge_retirement_contract(checks: List[dict]) -> None:
    """Keep retired sequence IDs and Markdown knowledge routes out of runtime."""
    problems: List[str] = []
    retired_paths = (
        "references/kb_faq.md",
        "references/errors/README.md",
        "references/errors/errors_by_migration_type.md",
        "references/errors/errors_general.md",
        "references/errors/errors_server.md",
        "references/errors/errors_os.md",
    )
    for relative_path in retired_paths:
        if (ROOT / relative_path).exists():
            problems.append(f"retired knowledge path still exists: {relative_path}")

    runtime_paths = [
        ROOT / "SKILL.md",
        ROOT / "scripts" / "smc_ops.py",
        ROOT / "scripts" / "command_registry.py",
        ROOT / "scripts" / "knowledge_resolver.py",
        *sorted((ROOT / "references").rglob("*.md")),
    ]
    legacy_sequence = re.compile(r"\b(?:FAQ|ERR)-\d{3}\b")
    for path in runtime_paths:
        text = read_contract_source(path)
        match = legacy_sequence.search(text)
        if match:
            problems.append(
                f"{path.relative_to(ROOT)}: contains retired sequence ID {match.group(0)}"
            )
        if "knowledge_route" in text:
            problems.append(
                f"{path.relative_to(ROOT)}: contains retired knowledge-file route"
            )

    test_path = ROOT / "tests" / "test_legacy_knowledge_retirement.py"
    required_tests = (
        "test_legacy_markdown_knowledge_files_are_removed",
        "test_runtime_surfaces_have_no_legacy_sequence_ids_or_routes",
        "test_server_bundle_is_the_only_runtime_knowledge_authority",
    )
    if not test_path.is_file():
        problems.append("tests/test_legacy_knowledge_retirement.py: missing")
    else:
        test_text = read_contract_source(test_path)
        for marker in required_tests:
            if marker not in test_text:
                problems.append(
                    f"tests/test_legacy_knowledge_retirement.py: lacks {marker}"
                )

    if problems:
        _fail(checks, "legacy_knowledge.retired", "; ".join(problems))
    else:
        _ok(
            checks,
            "legacy_knowledge.retired",
            "旧顺序编号、分类 Markdown 与 knowledge-file route 已退役，运行时仅使用验证 Bundle",
        )


def _read_frontmatter(path: Path) -> dict:
    raw = read_contract_source(path)
    parts = raw.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md 缺少 frontmatter")
    try:
        import yaml
    except ImportError:
        raise RuntimeError("缺少 pyyaml,请先 pip install pyyaml")
    return yaml.safe_load(parts[1])


def _validate_schema_value(
    value: Any,
    schema: dict,
    path: str,
) -> List[str]:
    """Validate the JSON Schema subset used by the platform profile."""
    problems: List[str] = []
    expected_type = schema.get("type")
    type_matches = {
        "object": isinstance(value, dict),
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
    }
    if expected_type and not type_matches.get(expected_type, False):
        return [f"{path}: 期望 {expected_type}，实际 {type(value).__name__}"]

    if "const" in schema and value != schema["const"]:
        problems.append(f"{path}: 必须为 {schema['const']!r}")

    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            problems.append(f"{path}: 长度小于 {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            problems.append(f"{path}: 长度超过 {schema['maxLength']}")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            problems.append(f"{path}: 不匹配 pattern {schema['pattern']}")
        forbidden_pattern = schema.get("not", {}).get("pattern")
        if forbidden_pattern and re.search(forbidden_pattern, value):
            problems.append(f"{path}: 命中禁止 pattern {forbidden_pattern}")

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for required_key in schema.get("required", []):
            if required_key not in value:
                problems.append(f"{path}: 缺少必填字段 {required_key}")
        if schema.get("additionalProperties") is False:
            extras = sorted(set(value) - set(properties))
            if extras:
                problems.append(f"{path}: 包含未声明字段 {', '.join(extras)}")
        for key, child_value in value.items():
            child_schema = properties.get(key)
            if child_schema is not None:
                problems.extend(
                    _validate_schema_value(
                        child_value,
                        child_schema,
                        f"{path}.{key}",
                    )
                )
    return problems


def check_frontmatter(checks: List[dict]) -> None:
    skill_md = ROOT / "SKILL.md"
    fm = _read_frontmatter(skill_md)

    name = fm.get("name", "")
    if not NAME_PATTERN.match(name):
        _fail(checks, "frontmatter.name",
              f"name '{name}' 不符合 alibabacloud-<kebab>(规范 §2.1)")
    else:
        _ok(checks, "frontmatter.name", name)

    desc = fm.get("description", "")
    if not desc:
        _fail(checks, "frontmatter.description", "description 缺失")
    elif len(desc) > DESCRIPTION_MAX:
        _fail(checks, "frontmatter.description",
              f"description {len(desc)} 字符,超过 {DESCRIPTION_MAX}")
    elif "<" in desc or ">" in desc:
        _fail(checks, "frontmatter.description", "description 含 < 或 > 占位符")
    else:
        _ok(checks, "frontmatter.description", f"{len(desc)} 字符")

    missing_scope_markers = [
        marker for marker in DISCOVERY_SCOPE_MARKERS if marker not in desc
    ]
    if missing_scope_markers:
        _fail(
            checks,
            "frontmatter.description_scope",
            "description 缺少明确的迁移领域触发边界: "
            + ", ".join(missing_scope_markers),
        )
    else:
        _ok(checks, "frontmatter.description_scope", "仅匹配明确的 SMC/服务器迁移意图")

    missing_intent_markers = [
        marker for marker in DISCOVERY_INTENT_MARKERS if marker not in desc
    ]
    if missing_intent_markers:
        _fail(
            checks,
            "frontmatter.description_intents",
            "description 缺少 SMC FAQ/故障诊断发现语义: "
            + ", ".join(missing_intent_markers),
        )
    else:
        _ok(
            checks,
            "frontmatter.description_intents",
            "服务器迁移、SMC FAQ、导入前后故障诊断意图均可发现",
        )

    missing_manual_route_markers = [
        marker for marker in MANUAL_REMOTE_ROUTE_MARKERS if marker not in desc
    ]
    if missing_manual_route_markers:
        _fail(
            checks,
            "frontmatter.description_manual_remote_route",
            "description 缺少无法 SSH/手动导入迁移源触发语义: "
            + ", ".join(missing_manual_route_markers),
        )
    else:
        _ok(
            checks,
            "frontmatter.description_manual_remote_route",
            "无法 SSH/手动导入场景可在 Skill 加载前被发现",
        )

    for key in ("license", "compatibility", "metadata"):
        if key not in fm:
            _fail(checks, f"frontmatter.{key}", f"缺少 {key} 字段")
        else:
            _ok(checks, f"frontmatter.{key}", "present")

    md = fm.get("metadata") or {}
    if "domain" not in md:
        _fail(checks, "frontmatter.metadata.domain", "metadata.domain 缺失")
    else:
        _ok(checks, "frontmatter.metadata.domain", md["domain"])


def check_platform_skill_schema(checks: List[dict]) -> None:
    """Check the AgentHub frontmatter and its published manifest."""
    problems: List[str] = []
    if not PLATFORM_SCHEMA_PATH.exists():
        _fail(
            checks,
            "frontmatter.platform_schema",
            f"缺少 {PLATFORM_SCHEMA_PATH.relative_to(ROOT)}",
        )
        return

    try:
        schema = json.loads(read_contract_source(PLATFORM_SCHEMA_PATH))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(checks, "frontmatter.platform_schema", f"schema 无法读取: {exc}")
        return

    frontmatter = _read_frontmatter(ROOT / "SKILL.md")
    problems.extend(
        _validate_schema_value(frontmatter, schema, "SKILL.md.frontmatter")
    )

    try:
        manifest = json.loads((ROOT / "references" / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"references/manifest.json 无法读取: {exc}")
    else:
        metadata = frontmatter.get("metadata")
        version = metadata.get("version") if isinstance(metadata, dict) else None
        if not isinstance(manifest, dict) or not version or manifest.get("version") != version:
            problems.append("references/manifest.json version 与 metadata.version 不一致")

    if problems:
        _fail(checks, "frontmatter.platform_schema", "; ".join(problems))
    else:
        _ok(
            checks,
            "frontmatter.platform_schema",
            "AgentHub frontmatter 和版本清单校验通过",
        )


def check_skill_md_lines(checks: List[dict]) -> None:
    lines = read_contract_source(ROOT / "SKILL.md").splitlines()
    if len(lines) > SKILL_MD_MAX_LINES:
        _fail(checks, "skill_md.lines",
              f"SKILL.md {len(lines)} 行 > {SKILL_MD_MAX_LINES}(规范 §3.2.1)")
    else:
        _ok(checks, "skill_md.lines", f"{len(lines)} 行")


def check_progressive_disclosure_contract(checks: List[dict]) -> None:
    """Keep the core Skill lean and route every detail to one direct reference."""
    skill_path = ROOT / "SKILL.md"
    text = read_contract_source(skill_path)
    lines = text.splitlines()
    words = text.split()
    problems: List[str] = []

    if len(lines) > SKILL_MD_PROGRESSIVE_MAX_LINES:
        problems.append(
            f"SKILL.md {len(lines)} 行 > 渐进披露上限 "
            f"{SKILL_MD_PROGRESSIVE_MAX_LINES}"
        )
    if len(words) > SKILL_MD_PROGRESSIVE_MAX_WORDS:
        problems.append(
            f"SKILL.md {len(words)} 词 > 渐进披露上限 "
            f"{SKILL_MD_PROGRESSIVE_MAX_WORDS}"
        )

    required = [
        "## Progressive Disclosure Read Gates",
        "Before a first command other than direct `prepare_smc_request`",
        "references/command-reference.md",
        "references/commands/<command>.md",
        "Never pre-read future cards",
        "command index only for unknown non-workflow commands",
        "require no additional read beyond their direct contract",
        "## SMC Request Entry Contract",
        "call `prepare_smc_request`",
        "Never search/list files",
        "one Exec, exact argv shape",
        "never use named flags, `--args-stdin`",
        "only unfinished records can resume",
        "probe, or run shell",
        "Call `initialize_migration_context`",
        "pass `next_step.arguments` unchanged",
        "stored continuation as `manual_source_id`",
        "Use code-owned terminal `message` fields",
        "Before a workflow stage, read its linked reference",
    ]
    for needle in required:
        if needle not in text:
            problems.append(f"SKILL.md 缺少渐进披露路由: {needle}")

    high_attention = text.split("## Runtime and Command Entry Points", 1)[0]
    if "scripts/smc_ops.py" in high_attention:
        problems.append("SKILL.md 高注意力入口仍暴露底层 smc_ops.py")

    forbidden = [
        "## Environment Setup",
        "## Core Script",
        "## Registry Script",
        "## Command Whitelist",
        "### Allowed Commands (Complete List)",
        "PowerShell compatibility rules:",
        "| `configure_credentials`",
        "| `registry_load`",
    ]
    for needle in forbidden:
        if needle in text:
            problems.append(f"SKILL.md 仍内嵌应下沉的细节: {needle}")

    command_reference = ROOT / "references" / "command-reference.md"
    if not command_reference.exists():
        problems.append("references/command-reference.md 不存在")
    else:
        command_text = read_contract_source(command_reference)
        for needle in (
            "# Launcher Core Contract",
            "## POSIX launcher selection",
            "## Platform execution",
            "## Universal safety boundary",
            "references/commands/<command>.md",
            "Do not read the",
            "card index, a workflow, or another card",
        ):
            if needle not in command_text:
                problems.append(f"command-reference.md 缺少: {needle}")
        if len(command_text.splitlines()) > 50:
            problems.append(
                f"command-reference.md {len(command_text.splitlines())} 行 > 50 行"
            )

    for reference in sorted((ROOT / "references").rglob("*.md")):
        rel = str(reference.relative_to(ROOT))
        if rel.startswith("references/commands/"):
            continue
        if rel not in text:
            problems.append(f"SKILL.md 未直接链接 reference: {rel}")

    if problems:
        _fail(checks, "progressive_disclosure.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "progressive_disclosure.contract",
            f"SKILL.md 已收敛至 {len(lines)} 行 / {len(words)} 词，"
            "命令卡按需路由且其余 reference 由主文件直接路由",
        )


def check_command_registry_contract(checks: List[dict]) -> None:
    """Keep dispatch, help, command docs, and the whitelist on one registry."""
    problems = validate_registry()
    command_reference = ROOT / "references" / "command-reference.md"

    if command_reference.exists():
        current = read_contract_source(command_reference)
        try:
            rendered = render_reference(current)
        except ValueError as exc:
            problems.append(str(exc))
        else:
            if rendered != current:
                problems.append(
                    "references/command-reference.md 生成区已过期；运行 "
                    "python3 scripts/generate_command_reference.py --write"
                )
            cards = expected_command_files()
            for path, expected in cards.items():
                if not path.exists() or read_contract_source(path) != expected:
                    problems.append(
                        f"{path.relative_to(ROOT)} 缺失或未从命令注册表更新"
                    )
            registry_cards = "\n".join(
                cards[path]
                for path in cards
                if path.name in {"registry_upsert.md", "registry_sync.md"}
            )
            if "additional workflow fields" in registry_cards:
                problems.append(
                    "Registry 命令卡错把 registry_upsert/registry_sync "
                    "附加参数描述为 workflow fields"
                )
            if (
                "additional validated record fields; direct checkpoint fields rejected"
                not in registry_cards
            ):
                problems.append(
                    "Registry 命令卡缺少附加记录字段的受控边界说明"
                )
    else:
        problems.append("references/command-reference.md 不存在")

    sources = {
        "smc": ROOT / "scripts" / "smc_ops.py",
        "registry": ROOT / "scripts" / "registry_ops.py",
    }
    for kind, path in sources.items():
        text = read_contract_source(path)
        namespace = "vars(registry_service)" if kind == "registry" else "_command_handlers()"
        if f'build_dispatch_map("{kind}", {namespace})' not in text:
            problems.append(f"{path.name} 未从 command registry 构造命令分发")
        if f'render_cli_command_help("{kind}")' not in text:
            problems.append(f"{path.name} 未从 command registry 生成 CLI help")
        if "func_map = {" in text:
            problems.append(f"{path.name} 仍维护静态 func_map")

        tree = ast.parse(text, filename=str(path))
        functions = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for spec in get_commands(kind):
            if spec.handler not in functions:
                problems.append(
                    f"{path.name} 缺少注册 handler: {spec.name} -> {spec.handler}"
                )

    if problems:
        _fail(checks, "command_registry.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "command_registry.contract",
            f"命令注册表统一管理 {len(command_names('smc'))} 个 SMC 命令和 "
            f"{len(command_names('registry'))} 个 Registry 命令",
        )


def check_cost_gate_prominence(checks: List[dict]) -> None:
    """费用 hard gate 必须位于 SKILL.md 前部，避免运行时摘要/截断后丢失。"""
    lines = read_contract_source(ROOT / "SKILL.md").splitlines()
    first_part = "\n".join(lines[:180])
    required = ["Cost hard gate", "estimate_cost", "message", "verbatim"]
    missing = [kw for kw in required if kw not in first_part]
    if missing:
        _fail(checks, "skill_md.cost_gate_prominence",
              f"费用 hard gate 必须位于 SKILL.md 前 180 行且包含关键词: {', '.join(missing)}")
    else:
        _ok(checks, "skill_md.cost_gate_prominence", "费用 hard gate 已位于 SKILL.md 前部")


def check_reference_toc(checks: List[dict]) -> None:
    refs_dir = ROOT / "references"
    bad: List[str] = []
    for md in refs_dir.rglob("*.md"):
        text = read_contract_source(md)
        n = len(text.splitlines())
        if n <= REFERENCE_FILE_SOFT_LIMIT:
            continue
        # TOC 的判定:文件含 "## 目录" 或 "<a id=" 锚点
        if "## 目录" in text or "<a id=" in text or "[" in text and "](#" in text:
            continue
        bad.append(f"{md.relative_to(ROOT)}({n} 行无 TOC)")
    if bad:
        _fail(checks, "reference.toc",
              f"以下文件 > {REFERENCE_FILE_SOFT_LIMIT} 行需带 TOC: {', '.join(bad)}")
    else:
        _ok(checks, "reference.toc", "所有长文件已带 TOC")


def check_no_cross_reference(checks: List[dict]) -> None:
    """references/ 内部禁止跨文件引用(规范 §3.2.6 单向引用)。"""
    refs_dir = ROOT / "references"
    # 任何 [..](xxx.md) 形式且目标位于 references/ 下另一个目录都是违规
    pat = re.compile(r"\]\((\.\./[^)]+\.md|workflows/[^)]+\.md|errors/[^)]+\.md|setup/[^)]+\.md|ram-policies\.md|notices\.md)\)")
    bad: List[str] = []
    for md in refs_dir.rglob("*.md"):
        text = read_contract_source(md)
        for m in pat.finditer(text):
            target = m.group(1)
            # 同目录内的文件(不带 ../)允许且非已知跨目录指向
            bad.append(f"{md.relative_to(ROOT)} → {target}")
    if bad:
        _fail(checks, "reference.unidirectional",
              f"references/ 内存在跨文件引用(规范 §3.2.6): {'; '.join(bad)}")
    else:
        _ok(checks, "reference.unidirectional", "0 跨文件引用")


def check_requirements_pin(checks: List[dict]) -> None:
    import bootstrap
    extra = sorted(p.name for p in SCRIPTS_DIR.glob("requirements*.txt") if p.name != "requirements.txt")
    if extra:
        _fail(checks, "requirements.pin", f"AgentHub §1.1.2: move extra requirements to assets/: {', '.join(extra)}")
        return
    try:
        for lock in ("scripts/requirements.txt", "assets/requirements-legacy.txt"):
            bootstrap._load_requirements(ROOT / lock)
    except bootstrap.BootstrapError as exc:
        _fail(checks, "requirements.pin", f"{exc} {exc.details}")
    else:
        _ok(checks, "requirements.pin", "全部依赖使用 == 锁版本")


def check_apis_vs_ram(checks: List[dict]) -> None:
    """related_apis.yaml 中声明的 apiName 必须出现在 references/ram-policies.md。"""
    try:
        import yaml
    except ImportError:
        _fail(checks, "apis_vs_ram", "缺少 pyyaml")
        return
    apis_path = ROOT / "related_apis.yaml"
    ram_path = ROOT / "references" / "ram-policies.md"
    if not apis_path.exists() or not ram_path.exists():
        _fail(checks, "apis_vs_ram", "related_apis.yaml 或 ram-policies.md 缺失")
        return
    # related_apis.yaml 用顶层 list,前面有注释
    docs = list(yaml.safe_load_all(read_contract_source(apis_path)))
    apis = []
    for d in docs:
        if isinstance(d, list):
            apis.extend(d)
        elif isinstance(d, dict):
            apis.append(d)
    api_names = {entry.get("apiName") for entry in apis if entry and entry.get("apiName")}

    disabled = api_names & {"DeleteSourceServer", "DeleteReplicationJob", "ModifyReplicationJobAttribute"}
    if disabled:
        _fail(checks, "apis_vs_ram", f"未开放的激活码操作不得申请授权: {sorted(disabled)}")
        return
    ram_text = read_contract_source(ram_path)
    missing = [api for api in sorted(api_names) if api not in ram_text]
    if missing:
        _fail(checks, "apis_vs_ram",
              f"related_apis.yaml 中以下 apiName 未在 ram-policies.md 出现: {', '.join(missing)}")
    else:
        _ok(checks, "apis_vs_ram", f"{len(api_names)} 条 API 均已在 RAM 策略中声明")


def check_license_file(checks: List[dict]) -> None:
    """LICENSE 文件不应签入 Skill 根目录(规范 §1.1.7:Skill 目录不允许的条目)。

    license 通过 frontmatter `license:` 字段声明,平台统一管理实际文件;
    本仓不内置 LICENSE,避免与平台 LICENSE 冲突。
    """
    license_path = ROOT / "LICENSE"
    if license_path.exists():
        _fail(checks, "license.file", "LICENSE 不应签入 Skill 根目录(§1.1.7)")
    else:
        _ok(checks, "license.file", "未签入 LICENSE 文件(§1.1.7 合规)")


def check_no_sshpass_p(checks: List[dict]) -> None:
    """sshpass 明文密码参数会让密码出现在 ps / /proc 进程列表(规范 §1.5)。

    要求所有 sshpass 调用使用 `-f tempfile`,密码写入 chmod 600 临时文件后再读。
    """
    bad: List[str] = []
    for path in sorted((ROOT / "scripts").rglob("*.py")):
        if path.name == "validate.py":
            continue
        for i, line in enumerate(read_contract_source(path).splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if '"sshpass"' in line and '"-p"' in line:
                bad.append(f"{path.relative_to(ROOT)}:{i}")
    if bad:
        _fail(checks, "sshpass.no_p_flag",
              f"sshpass 参数暴露密码: {'; '.join(bad)}")
    else:
        _ok(checks, "sshpass.no_p_flag", "未发现 sshpass 明文密码参数")


def check_client_token(checks: List[dict]) -> None:
    """关键云端写操作必须带可跨进程复用的 ClientToken。"""
    smc_ops = ROOT / "scripts" / "smc_ops.py"
    text = read_contract_source(smc_ops)
    # 简单启发式:这些函数体内必须出现 clientToken 或 client_token 字样
    targets = (
        "def create_job(",
        "def start_job(",
        "def retry_test_run(",
        "def retry_job(",
        "def modify_job(",
    )
    bad: List[str] = []
    for target in targets:
        idx = text.find(target)
        if idx < 0:
            bad.append(f"未找到 {target.rstrip('(')}")
            continue
        # 函数体到下一个顶级 def 之间
        rest = text[idx:]
        next_def = rest.find("\ndef ", 1)
        body = rest if next_def < 0 else rest[:next_def]
        if "client_token" not in body and "clientToken" not in body:
            bad.append(target.rstrip("("))
    if bad:
        _fail(checks, "client_token.idempotency",
              f"以下函数缺少 ClientToken 幂等(规范 §1.4.2): {', '.join(bad)}")
    else:
        _ok(checks, "client_token.idempotency",
            "create_job / start_job / retry_test_run / retry_job / modify_job 均带 ClientToken")


def check_mutation_receipt_contract(checks: List[dict]) -> None:
    """Registry receipt must own stable-token reuse and bounded reconciliation."""
    required = {
        "scripts/registry_ops.py": [
            '"mutation_receipts": {}',
            "MAX_MUTATION_RECEIPTS = 20",
            "def registry_prepare_mutation(",
            "def registry_submit_mutation(",
            "def registry_observe_mutation(",
            "def registry_reconcile_mutation(",
            "MUTATION_RECEIPT_RECONCILIATION_REQUIRED",
        ],
        "scripts/smc_ops.py": [
            "def _prepare_cloud_mutation_receipt(",
            "def _mutation_reconciliation_failure(",
            'mutation_params["clientToken"] = mutation_receipt["client_token"]',
        ],
        "tests/test_registry_ops.py": [
            "test_mutation_receipt_reuses_token_across_process_and_transitions",
            "test_mutation_receipt_rejects_parameter_change_before_reconciliation",
        ],
        "tests/test_smc_ops.py": [
            "test_mutation_receipt_reuses_client_token_after_crash_boundary",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")
    if problems:
        _fail(checks, "mutation_receipt.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "mutation_receipt.contract",
            "云端写操作在现有 Registry 内复用稳定 ClientToken 并有界对账",
        )


# 禁止在工作流文档代码块中出现的裸 shell 命令（命令白名单规范）
# 这些命令已被 smc_ops.py 的 analyze_source / repair_source / verify_target 替代
_RAW_CMD_PATTERNS = [
    # 禁止直接执行 df 获取磁盘使用（已由 analyze_source 替代）
    (r"(^|\s)df\s+-", "df 命令已被 analyze_source 替代"),
    # 禁止直接执行 lsblk（已由 analyze_source / verify_target 替代）
    (r"(^|\s)lsblk\s", "lsblk 命令已被 analyze_source / verify_target 替代"),
    # 禁止直接执行 yum/apt 安装包（已由 repair_source 替代）
    (r"(^|\s)(yum|apt|apt-get)\s+install\s", "yum/apt install 已被 repair_source 替代"),
    # 禁止修改系统 Python 选择或创建解释器替代链接
    (r"(^|\s)(alternatives|update-alternatives)\s+--set\s", "禁止修改系统 Python alternatives"),
    (r"(^|\s)ln\s+-s[fFn]*\s+\S*python", "禁止替换系统 Python 符号链接"),
    # 禁止直接执行 setenforce（已由 repair_source 替代）
    (r"(^|\s)setenforce\s", "setenforce 已被 repair_source 替代"),
    # 禁止直接执行 vssadmin（已由 repair_source 替代）
    (r"(^|\s)vssadmin\s+delete\s", "vssadmin delete 已被 repair_source 替代"),
    # 禁止直接执行 client_check --ssclear（已由 repair_source 替代）
    (r"client_check\s+--ssclear", "client_check --ssclear 已被 repair_source 替代"),
    # 禁止直接 sed 修改 /etc/resolv.conf（已由 repair_source 替代）
    (r"echo\s+'nameserver.*>>.*resolv\.conf", "手动修改 resolv.conf 已被 repair_source 替代"),
    # 禁止 Agent 直接 ssh 远程执行命令（已由 run_remote_cmd 替代）
    (r"(^|\s)ssh\s+\S+@\S+", "直接 ssh 已被 run_remote_cmd 替代"),
    # 禁止 Agent 直接 sshpass 执行命令（已由 run_remote_cmd 替代）
    (r"(^|\s)sshpass\s+-p\s", "直接使用 sshpass 传递密码已被 run_remote_cmd 替代"),
    # 禁止 Agent 直接 curl 下载（已由 download_file 替代）
    (r"(^|\s)curl\s+(-[oOsSL]|http)", "直接 curl 已被 download_file 替代"),
    # 禁止 Agent 直接 wget 下载（已由 download_file 替代）
    (r"(^|\s)wget\s+(-O|http)", "直接 wget 已被 download_file 替代"),
    # 禁止 Agent 直接调用 smc_ops.py / registry_ops.py / estimate_cost.py（Windows PowerShell 下 python/python3 与 JSON 引号不可靠）
    (r"python3?\s+scripts/(smc_ops|registry_ops|estimate_cost)\.py", "请使用 scripts/smc.sh / scripts/registry.sh launcher 或 smc estimate_cost 命令替代直接 python 调用"),
    (r"scripts\\(smc_ops|registry_ops|estimate_cost)\.py", "Windows 请使用 scripts\\smc.cmd / scripts\\registry.cmd launcher"),
    # 禁止 Agent 直接执行 PowerShell/CMD 诊断命令（已由 inspect_client / view_client_logs / diagnose_runtime 替代）
    (r"(^|\s)Get-ChildItem\s", "Get-ChildItem 已被 inspect_client 替代"),
    (r"(^|\s)Get-Content\s", "Get-Content 已被 inspect_client / view_client_logs 替代"),
    (r"(^|\s)Get-Command\s", "Get-Command 已被 diagnose_runtime 替代"),
    (r"(^|\s)where\.exe\s+python", "where.exe python 已被 diagnose_runtime 替代"),
    (r"(^|\s)Invoke-RestMethod\s+http://100\.100\.100\.200", "ECS 元数据查询已被 get_instance_metadata 替代"),
    (r"(^|\s)cmd\s+/c\s", "cmd /c 已被 launcher 或 diagnose_runtime 替代"),
    (r"(^|\s)head\s+-?\d*\s+scripts/", "直接 head 读脚本文件已被命令白名单禁止"),
    # 禁止 Agent 自行拼接等待命令；迁移源等待使用 wait_source，任务监控使用内置 cron
    (r"(^|\s)sleep\s+\d+", "迁移源等待请使用 wait_source；任务监控请使用内置 cron"),
    (r"(^|\s)Start-Sleep\s+", "迁移源等待请使用 wait_source；任务监控请使用内置 cron"),
    (r"(^|\s)timeout\s+/t\s+\d+", "迁移源等待请使用 wait_source；任务监控请使用内置 cron"),
    # 禁止把 Agent memory 当作 Migration Registry，或用裸命令手写迁移日志
    (r"(^|\s)mkdir\s+[^\n]*memory", "迁移状态必须写入 Migration Registry，禁止 mkdir 创建 Agent memory 日志"),
    (r"(^|\s)cat\s+>\s*[^\n]*memory", "迁移状态必须写入 Migration Registry，禁止 cat 重定向写 Agent memory 日志"),
    # 禁止 bash-only 串联语法诱导 Windows PowerShell 5.1 失败
    (r"&&\s+(python3?|scripts/|scripts\\)", "PowerShell 5.1 不支持 &&，请分步执行或使用 launcher"),
    # 禁止 Windows wrapper 外层包 cd/pushd/powershell/cmd，避免 SMCClaw safeBins 无法匹配 trusted .cmd
    (r"(^|\s)cd\s+[^`\n]*(;|&&)\s*scripts\\(smc|registry)\.cmd", "Windows wrapper 禁止用 cd/;/&& 包装，请用绝对路径或 exec.cwd"),
    (r"(^|\s)pushd\s+[^`\n]*scripts\\(smc|registry)\.cmd", "Windows wrapper 禁止用 pushd 包装，请用绝对路径或 exec.cwd"),
    (r"(^|\s)powershell\s+-Command\s+.*scripts\\(smc|registry)\.cmd", "Windows wrapper 禁止套 powershell -Command，请直接调用 trusted .cmd"),
]


# 受审 Bundle 答案会直接进入用户输出；行内代码同样不得泄露裸主机命令。
_GUIDANCE_RAW_CMD_PATTERNS = [
    (
        r"`[^`\n]*(?:\./go2aliyun_client(?:\.exe)?|client_check\s+--ssclear)[^`\n]*`",
        "客户端启动/快照清理必须通过受控 launcher",
    ),
    (
        r"`[^`\n]*(?:sudo\s+)?(?:df|lsblk|fdisk|free|nproc|dmesg|smartctl|uname)\s+[^`\n]*`",
        "系统诊断必须通过 analyze_source / verify_target / diagnose_client_logs",
    ),
    (
        r"`[^`\n]*(?:yum|apt|apt-get|zypper)\s+[^`\n]*`",
        "软件安装必须通过 repair_source",
    ),
    (
        r"`[^`\n]*(?:setenforce|vssadmin|mount|mkdir|modprobe|dracut|update-initramfs|grub-install|grub2-install|grub2-mkconfig|netstat|telnet|ping|iperf|iperf3|slmgr)\s+[^`\n]*`",
        "系统修改或网络诊断必须通过受控 launcher 或用户授权管理渠道",
    ),
    (
        r"`[^`\n]*(?:echo|cat)\s+[^`\n]*(?:>|/etc/|/sys/)[^`\n]*`",
        "禁止在错误建议中直接写系统配置",
    ),
]


def check_command_whitelist(checks: List[dict]) -> None:
    """检查工作流和受审 Bundle 输出是否存在未经封装的裸 shell 命令。

    扫描 references/workflows/ 下所有 .md 文件中的代码块，并扫描
    Server Bundle 中所有可直接渲染的受审本地化答案。
    """
    workflows_dir = ROOT / "references" / "workflows"
    if not workflows_dir.exists():
        _fail(
            checks,
            "command_whitelist",
            "缺少命令白名单扫描目录: references/workflows",
        )
        return

    bad: List[str] = []
    for md_file in sorted(workflows_dir.rglob("*.md")):
        text = read_contract_source(md_file)
        lines = text.splitlines()
        in_code_block = False
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            # 检测代码块开始/结束
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if not in_code_block:
                continue
            # 跳过注释行和以 # 开头的行
            if stripped.startswith("#") or stripped.startswith("//"):
                continue
            # 检查是否匹配禁止的裸命令
            for pattern, desc in _RAW_CMD_PATTERNS:
                if re.search(pattern, line):
                    rel_path = md_file.relative_to(ROOT)
                    bad.append(f"{rel_path}:{i}: {desc} — `{stripped[:80]}`")
                    break  # 每行只报一次

    for json_file in sorted(SERVER_KNOWLEDGE_BUNDLE.rglob("*.json")):
        payload = json.loads(read_contract_source(json_file))

        def scan_reviewed_answers(value: Any, location: str) -> None:
            if isinstance(value, dict):
                localized = value.get("localized_answer")
                if isinstance(localized, dict):
                    for language, answer in localized.items():
                        if not isinstance(answer, dict):
                            continue
                        if answer.get("status") not in {
                            "reviewed_source_excerpt",
                            "reviewed_translation",
                        }:
                            continue
                        for line_number, line in enumerate(
                            str(answer.get("text") or "").splitlines(),
                            start=1,
                        ):
                            for pattern, desc in _GUIDANCE_RAW_CMD_PATTERNS:
                                if re.search(pattern, line, flags=re.IGNORECASE):
                                    relative = json_file.relative_to(ROOT)
                                    bad.append(
                                        f"{relative}:{location}:{language}:"
                                        f"{line_number}: {desc} — `{line.strip()[:80]}`"
                                    )
                                    break
                for key, child in value.items():
                    scan_reviewed_answers(child, f"{location}.{key}")
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    scan_reviewed_answers(child, f"{location}[{index}]")

        scan_reviewed_answers(payload, "root")

    if bad:
        _fail(checks, "command_whitelist",
              f"Agent 文档中存在裸主机命令(应使用受控 launcher 替代): "
              + "; ".join(bad[:5])
              + (f" ... (+{len(bad)-5} more)" if len(bad) > 5 else ""))
    else:
        _ok(checks, "command_whitelist", "工作流和受审 Bundle 输出中无裸主机命令")


def check_silent_redaction_contract(checks: List[dict]) -> None:
    """Keep narrow output filtering in code and out of model orchestration."""
    problems: List[str] = []
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    tests_text = read_contract_source(ROOT / "tests" / "test_smc_ops.py")
    for needle in (
        "def _display_download_url(",
        '"url": display_url',
        "def _redact_sensitive(",
        "def _redact_client_config(",
        "def _redact_client_log_text(",
    ):
        if needle not in smc_text:
            problems.append(f"scripts/smc_ops.py: 缺少 {needle}")
    if "test_download_file_returns_only_narrow_display_url" not in tests_text:
        problems.append("tests/test_smc_ops.py: 缺少下载 URL 静默处理行为测试")
    if "test_client_config_filter_preserves_normal_code_fields" not in tests_text:
        problems.append("tests/test_smc_ops.py: 缺少客户端配置定点处理行为测试")
    if "safe_args = redaction._redact_sensitive(args)" not in smc_text:
        problems.append(
            "scripts/smc_ops.py: CLI 参数日志未使用 _redact_sensitive"
        )
    source_tree = ast.parse((ROOT / "scripts/source_operations.py").read_text(encoding="utf-8"))
    manual = next((node for node in source_tree.body if isinstance(node, ast.FunctionDef)
                   and node.name == "generate_import_script"), None)
    # Legacy parameters stay accepted, but their values must never feed the template.
    if manual is None or any(
        (isinstance(node, ast.Name) and node.id in {"access_token_id", "access_token_code", "credential_ops"})
        or (isinstance(node, ast.Attribute) and node.attr in {"environ", "getenv", "_read_credentials_file"})
        for node in ast.walk(manual)
    ):
        problems.append("generate_import_script: 手动导入模板不能使用宿主凭据")
    if "config = _redact_sensitive(" in smc_text:
        problems.append(
            "scripts/smc_ops.py: 客户端配置仍误用宽泛 CLI 参数处理函数"
        )

    forbidden = {
        "SKILL.md": "Never show raw ErrorCodes or technical stack traces",
        "references/workflows/stage-1-intent.md": (
            "Do not display an activation-code ID"
        ),
        "references/workflows/import-source.md": (
            "Copy only the launcher's safe"
        ),
    }
    for rel, phrase in forbidden.items():
        if phrase in read_contract_source(ROOT / rel):
            problems.append(f"{rel}: 仍把输出筛选交给模型: {phrase}")

    if problems:
        _fail(checks, "silent_redaction.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "silent_redaction.contract",
            "日志、CLI 参数与下载 URL 仅由代码在已确认暴露点静默处理",
        )


def check_repair_postcondition_contract(checks: List[dict]) -> None:
    """Require code-owned repair prechecks, postconditions, and regression tests."""
    problems: List[str] = []
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    tests_text = read_contract_source(ROOT / "tests" / "test_smc_ops.py")
    stage6_text = read_contract_source(ROOT / "references" / "workflows" / "stage-6-diagnosis.md")

    for needle in (
        '"precheck_states"',
        '"postcheck_marker"',
        '"postcondition_verified": True',
        '"REPAIR_PRECHECK_FAILED"',
        '"REPAIR_EXECUTION_FAILED"',
        '"REPAIR_POSTCHECK_FAILED"',
        '"REPAIR_NOT_APPLICABLE"',
        'platform_spec["mutate"]',
        'platform_spec["postcheck"]',
    ):
        if needle not in smc_text:
            problems.append(f"scripts/smc_ops.py: 缺少修复结果契约 {needle}")
    for forbidden in (
        '"NO_PACKAGE_MANAGER", "rsync"',
        "vssadmin delete shadows",
        '"CHECK_DIR_NOT_FOUND"',
        "returncode == 0 or has_success",
    ):
        if forbidden in smc_text:
            problems.append(f"scripts/smc_ops.py: 仍保留弱成功判定 {forbidden}")
    for test_name in (
        "test_repair_source_already_satisfied_is_idempotent",
        "test_repair_source_nonzero_exit_cannot_be_overridden_by_old_marker",
        "test_repair_source_requires_postcondition_after_zero_exit",
        "test_repair_source_missing_snapshot_tool_is_not_success",
        "test_repair_source_unsupported_os_is_not_applicable",
        "test_each_linux_repair_requires_its_postcondition",
        "test_repair_source_blocked_precondition_never_mutates",
    ):
        if test_name not in tests_text:
            problems.append(f"tests/test_smc_ops.py: 缺少修复行为测试 {test_name}")
    if 'postcondition_verified:true' not in stage6_text:
        problems.append("stage-6-diagnosis.md: 缺少代码后置条件成功边界")

    if problems:
        _fail(checks, "repair_postcondition.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "repair_postcondition.contract",
            "源端修复由代码完成前置检查、幂等判断、执行和后置条件验证",
        )


def check_shrink_evaluator_contract(checks: List[dict]) -> None:
    """Keep Stage 2 and create_job on one fingerprint-bound shrink evaluator."""
    problems: List[str] = []
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    tests_text = "\n".join(
        read_contract_source(ROOT / path)
        for path in (
            "tests/test_smc_ops.py",
            "tests/test_prepare_migration_plan.py",
        )
    )
    shrink_text = read_contract_source(ROOT / "references" / "workflows" / "shrink-scenario.md")
    for needle in (
        "def _evaluate_shrink_plan(",
        '"shrink_plan_fingerprint"',
        '"SHRINK_REQUIRES_ONLY_TEST',
        "target_system_disk_gb=system_disk_size",
        "target_system_disk_gb=system_disk_gb",
        'shrink_assessment["status"] == "blocked"',
        'test_run = "only_test"',
    ):
        if needle not in smc_text:
            problems.append(f"scripts/smc_ops.py: 缺少共享缩容契约 {needle}")
    for test_name in (
        "test_shared_shrink_evaluator_matches_real_disk_indexes",
        "test_shared_shrink_evaluator_returns_exact_required_capacity",
        "test_shared_shrink_evaluator_blocks_unrepresentable_partitions",
        "test_valid_shrink_is_code_bound_to_only_test_and_rechecked_on_create",
    ):
        if test_name not in tests_text:
            problems.append(f"缩容行为测试缺少 {test_name}")
    for phrase in (
        "shared code evaluator",
        "does not repeat these checks",
        "Render its `message` verbatim",
    ):
        if phrase not in shrink_text:
            problems.append(f"shrink-scenario.md: 缺少模型/代码边界 {phrase}")

    if problems:
        _fail(checks, "shrink_evaluator.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "shrink_evaluator.contract",
            "Stage 2 与创建前复用逐盘评估器，合法缩容强制 only_test 并绑定费用指纹",
        )


def check_prepare_diagnosis_contract(checks: List[dict]) -> None:
    """Require one code-owned Stage 6 evidence ladder and a mutation stop."""
    problems: List[str] = []
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    registry_text = read_contract_source(ROOT / "scripts" / "command_registry.py")
    tests_text = read_contract_source(ROOT / "tests" / "test_prepare_diagnosis.py")
    stage6_text = read_contract_source(ROOT / "references" / "workflows" / "stage-6-diagnosis.md")
    for needle in (
        "def prepare_diagnosis(",
        "def _resolve_diagnosis_knowledge(",
        "def _classify_diagnosis_evidence(",
        "def _diagnosis_requires_client_logs(",
        "def _prepare_diagnosis_identity_prompt(",
        "def _prepare_unbound_diagnosis(",
        '"resource_identity_status": "unavailable"',
        '"evidence_provenance": "user_provided"',
        '"cloud_evidence_verified": False',
        '"root_cause_confirmed": False',
        "job_snapshot=job",
        '"knowledge_evidence": knowledge_resolution',
        "client_status_result=client_status_result",
        '"kind": "render"',
        '"kind": "workflow_route"',
        '"kind": "user_input"',
        '"additional_launcher_operations_allowed": False',
        '"launcher_operation_budget_remaining": 0',
        '"message_contract": migration_common._terminal_message_contract(',
    ):
        if needle not in smc_text:
            problems.append(f"scripts/smc_ops.py: 缺少 Stage 6 聚合契约 {needle}")
    if '"prepare_diagnosis"' not in registry_text:
        problems.append("scripts/command_registry.py: 未注册 prepare_diagnosis")
    if "knowledge_route" in smc_text or "knowledge_route" in stage6_text:
        problems.append("Stage 6 仍包含未注册的 knowledge_route")
    for test_name in (
        "test_exact_code_returns_bundle_guidance_without_markdown_route",
        "test_server_error_loads_report_and_logs_but_never_repairs",
        "test_report_leaf_code_wins_before_parent_without_client_logs",
        "test_unknown_exact_code_never_falls_back_after_client_logs",
        "test_post_migration_keeps_server_scope_and_returns_to_verification",
        "test_cli_normalization_accepts_typed_diagnosis_route",
        "test_performance_kind_queries_report_without_client_logs",
        "test_running_stopped_client_stops_before_broad_logs",
        "test_client_status_failure_is_a_complete_registered_retry",
        "test_job_query_failure_is_a_complete_registered_retry",
        "test_unbound_unknown_identity_asks_once_without_registry_selection",
        "test_unbound_unavailable_identity_resolves_exact_user_code",
        "test_unbound_guestos_code_returns_official_image_check_reference",
        "test_unbound_missing_evidence_requests_logs_without_reasking_identity",
        "test_registry_without_job_can_continue_unbound_diagnosis",
        "test_source_only_registry_continues_without_identity_prompt",
    ):
        if test_name not in tests_text:
            problems.append(f"tests/test_prepare_diagnosis.py: 缺少 {test_name}")
    for phrase in (
        "Read the exact `prepare_diagnosis` command card",
        "Do not repeat or reorder that ladder",
        "mutating launcher operation is allowed in the same turn",
        "unknown exact code",
        "never falls back",
        "never returns a knowledge-file route",
        "Code-owned diagnosis output",
        "asked exactly once",
        "next_step.continuations.unavailable.next_step",
        'cloud_evidence_verified:false',
        "Never associate it with a recent",
    ):
        if phrase not in stage6_text:
            problems.append(f"stage-6-diagnosis.md: 缺少代码编排边界 {phrase}")

    if problems:
        _fail(checks, "prepare_diagnosis.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "prepare_diagnosis.contract",
            "Stage 6 有身份证据阶梯与无身份一次询问/继续诊断均由代码解析并返回标准边界",
        )


def check_smc_request_entry_contract(checks: List[dict]) -> None:
    """Require one tool-first entry before migration, FAQ, or diagnosis output."""
    problems: List[str] = []
    skill_text = read_contract_source(ROOT / "SKILL.md")
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    registry_text = read_contract_source(ROOT / "scripts" / "command_registry.py")
    workflow_text = read_contract_source(ROOT / "references" / "workflows" / "request-entry.md")
    tests_text = read_contract_source(ROOT / "tests" / "test_prepare_smc_request.py")

    for needle in (
        "## SMC Request Entry Contract",
        "call `prepare_smc_request`",
        "emit no Assistant text",
        "Exact user/attachment error evidence has priority",
        "Explicit no SourceId/JobId is code-detected as unavailable",
        "Never default uncertainty to migration",
        "pass explicit migration `source_access`/`target_region_id`",
        "Existing typed continuations take priority",
    ):
        if needle not in skill_text:
            problems.append(f"SKILL.md: 缺少统一请求入口边界 {needle}")
    if "Default to Guided Migration" in skill_text:
        problems.append("SKILL.md: 不确定意图仍默认进入迁移主线")
    if "call `registry_list` first" in skill_text:
        problems.append("SKILL.md: 历史查询仍直接调用 Registry，与统一请求入口冲突")
    for relative in (
        "scripts/command_registry.py",
        "references/commands/registry_list.md",
    ):
        text = read_contract_source(ROOT / relative)
        for needle in (
            "call prepare_smc_request with request_kind:history",
            "Do not call registry_list separately before or after request entry",
            "Direct registry_list is only for a code-named atomic fallback or typed continuation",
        ):
            if needle not in text:
                problems.append(f"{relative}: 缺少 Registry 统一入口边界 {needle}")
        for stale in (
            "This is the first migration operation in a new conversation and runs alone",
            "For a migration-record/history query, omit entry_mode",
        ):
            if stale in text:
                problems.append(f"{relative}: 仍含绕过统一请求入口的 Registry 指令 {stale}")
    if skill_text.find("## SMC Request Entry Contract") > skill_text.find(
        "## Core Automation Rules"
    ):
        problems.append("SKILL.md: 请求入口未位于核心编排规则之前")

    for needle in (
        "def prepare_smc_request(",
        "_SMC_REQUEST_KINDS",
        "_SMC_REQUEST_WORKFLOW_ROUTES",
        "def _request_matches_reviewed_faq(",
        "def _request_declares_identity_unavailable(",
        'resolved_identity_status = "unavailable"',
        'route_reason = "REVIEWED_FAQ_INTENT_MATCH"',
        'delegated_command = "inspect_migration_context"',
        'delegated_command = "answer_smc_faq"',
        'delegated_command = "prepare_diagnosis"',
        '"assistant_turn_terminal": True',
        '"additional_launcher_operations_allowed": False',
        '"message_contract": migration_common._terminal_message_contract(',
    ):
        if needle not in smc_text:
            problems.append(f"scripts/smc_ops.py: 缺少统一请求入口实现 {needle}")

    for needle in (
        '"prepare_smc_request": ("read", "write")',
        '"smc_request_kind_clarification"',
        '"renderer": "_render_smc_request_kind_clarification"',
        "mandatory first launcher command",
        "creates no second migration state machine",
    ):
        if needle not in registry_text:
            problems.append(f"scripts/command_registry.py: 缺少入口注册契约 {needle}")

    for needle in (
        "## Routing priority",
        "Exact error evidence has priority",
        "Owner: `code`",
        "## Fixed ambiguous-request output",
        "### Confirm the SMC Request Type",
    ):
        if needle not in workflow_text:
            problems.append(f"request-entry.md: 缺少入口或输出模板 {needle}")

    for test_name in (
        "test_migration_delegates_to_existing_stage_one_facade",
        "test_migration_missing_intent_returns_readonly_mapping_route",
        "test_explicit_new_migration_does_not_resume_matching_old_stage_three",
        "test_new_migration_intent_rejects_invalid_value",
        "test_faq_delegates_without_model_answer",
        "test_reviewed_speed_question_overrides_troubleshooting_hint",
        "test_exact_attachment_error_overrides_wrong_hint",
        "test_s4_105_no_id_reaches_reviewed_unbound_guidance",
        "test_guestos_image_check_code_overrides_faq_hint",
        "test_explicit_no_ids_skips_redundant_identity_question",
        "test_status_returns_one_silent_typed_route",
        "test_unknown_is_a_code_owned_terminal_clarification",
    ):
        if test_name not in tests_text:
            problems.append(f"tests/test_prepare_smc_request.py: 缺少 {test_name}")

    for relative, required in {
        "SKILL.md": ['migration_intent:"new"'],
        "scripts/command_registry.py": ['parameter("migration_intent", "auto|new")'],
        "references/workflows/status-query.md": ["_render_completed_job_query_message", "resume_stage:null"],
        "tests/test_monitor_tick_contract.py": [
            "test_readonly_job_query_does_not_sync_registry",
            "test_completed_record_query_returns_live_image_without_reopening_report",
            "test_completed_record_missing_image_and_api_failure_stay_readonly",
        ],
    }.items():
        content = read_contract_source(ROOT / relative)
        for needle in required:
            if needle not in content:
                problems.append(f"{relative}: 缺少新建意图/已完成只读查询契约 {needle}")

    if problems:
        _fail(checks, "smc_request_entry.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "smc_request_entry.contract",
            "新的 SMC 请求先统一分流，精确错误优先，FAQ/诊断输出与歧义确认均由代码拥有",
        )


def check_typed_next_step_contract(checks: List[dict]) -> None:
    """Keep executable next actions registered and all other boundaries typed."""
    required = {
        "scripts/command_registry.py": [
            "NEXT_STEP_KINDS = {",
            '"complete",',
            "class NextStepContractError(RuntimeError):",
            "def attach_typed_next_step(",
            'if kind == "command":',
            "Legacy ``next_operation`` fields remain unchanged for compatibility",
            '`next_operation` is compatibility-only',
        ],
        "scripts/smc_ops.py": [
            "except NextStepContractError as e:",
            '"NEXT_STEP_CONTRACT_INVALID"',
        ],
        "scripts/registry_ops.py": ["_registry_cli_success(result)"],
        "tests/test_command_registry.py": [
            "test_typed_next_step_classifies_registered_and_non_command_routes",
            "test_typed_next_step_accepts_terminal_complete_boundary",
            "test_typed_next_step_rejects_unregistered_executable_command",
        ],
        "tests/test_smc_ops.py": [
            "test_cli_adds_typed_next_step_without_removing_legacy_route",
            "test_cli_invalid_executable_next_step_is_fatal_result_contract_error",
        ],
        "SKILL.md": [
            "Obey top-level `next_step`",
            '`next_operation` is compatibility-only',
        ],
        "scripts/result_contract.py": [
            "return attach_typed_next_step(normalized), exit_code",
            "return attach_typed_next_step(normalized)",
            "return attach_typed_next_step({",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "typed_next_step.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "typed_next_step.contract",
            "SMC/Registry 结果统一返回类型化下一步，只有注册命令可执行且旧字段仍兼容",
        )


def check_command_effect_availability_contract(checks: List[dict]) -> None:
    """Require two-axis effects and fail-before-handler availability gates."""
    required = {
        "scripts/command_registry.py": [
            "_COMMAND_EFFECTS:",
            "_COMMAND_AVAILABILITY:",
            'cloud_effect: str = "none"',
            'registry_effect: str = "none"',
            "availability_reason_code: str =",
            "def evaluate_command_availability(",
            '"ACTIVATION_TOKEN_ACTION_UNSUPPORTED"',
            "'manual_boundary:' + spec.availability_reason_code",
        ],
        "scripts/smc_ops.py": [
            'availability_result = evaluate_command_availability(',
            '"smc",',
            "if availability_result is not None:",
        ],
        "scripts/registry_ops.py": [
            'availability_result = evaluate_command_availability(',
            '"registry",',
        ],
        "tests/test_command_registry.py": [
            "test_effect_metadata_separates_cloud_and_registry_writes",
            "test_unavailable_commands_return_manual_boundary_before_dispatch",
        ],
        "tests/test_smc_ops.py": [
            "test_cli_stops_unavailable_command_before_confirmation_and_handler",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "command_effect_availability.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "command_effect_availability.contract",
            "命令卡区分云端/Registry 副作用，不可用激活码动作在 handler 前返回手动边界",
        )


def check_registry_transaction_lock_contract(checks: List[dict]) -> None:
    """Require one short cross-process lock around every Registry mutation."""
    required = {
        "scripts/registry_ops.py": [
            "class RegistryBusyError(ValueError):",
            "def _registry_transaction_lock():",
            "def _registry_mutation(func):",
            '"REGISTRY_BUSY:',
            "@registry_store._registry_mutation\ndef registry_upsert",
            "@registry_store._registry_mutation\ndef registry_sync",
            "@registry_store._registry_mutation\ndef registry_checkpoint",
            "@registry_store._registry_mutation\ndef connection_save",
            "@registry_store._registry_mutation\ndef registry_delete",
        ],
        "scripts/file_lock.py": [
            "fcntl.LOCK_EX | fcntl.LOCK_NB",
            "msvcrt.LK_NBLCK",
        ],
        "scripts/monitor_guard.py": [
            "def monitor_tick_guard(",
            "locked = try_lock_file(fd)",
            "unlock_file(fd)",
            "MONITOR_CLAIM_NOT_OWNED:",
            "MONITOR_GUARD_UNAVAILABLE:",
        ],
        "tests/test_monitor_guard.py": [
            "test_expired_cache_has_only_one_concurrent_owner",
            "test_active_tick_outlives_replay_window_and_rejects_stale_owner",
            "test_process_exit_releases_lock_without_a_timeout",
        ],
        "tests/test_monitor_tick_contract.py": [
            "test_overlapping_scheduler_ticks_execute_only_one_monitor_decision",
            "test_guard_failure_cli_is_handled_without_monitor_execution",
        ],
        "tests/test_registry_ops.py": [
            "test_transaction_lock_timeout_returns_retryable_registry_busy",
            "test_cross_process_upserts_preserve_every_committed_field",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "registry_transaction_lock.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "registry_transaction_lock.contract",
            "Registry 全量读改写由短跨进程锁保护，竞争超时返回可重试 REGISTRY_BUSY",
        )


def check_monitoring_cron_contract(checks: List[dict]) -> None:
    """Version-2 monitoring keeps business state in code and adapters small."""
    paths = {
        "stage5": ROOT / "references" / "workflows" / "stage-5-monitoring.md",
        "routing": ROOT / "references" / "workflows" / "cron-session-delivery.md",
        "claw": ROOT / "references" / "workflows" / "claw-cron-templates.md",
    }
    missing_paths = [path for path in paths.values() if not path.exists()]
    if missing_paths:
        _fail(
            checks,
            "monitoring_cron.contract",
            "缺少监控契约文档: "
            + ", ".join(str(path.relative_to(ROOT)) for path in missing_paths),
        )
        return

    texts = {
        name: read_contract_source(path)
        for name, path in paths.items()
    }
    skill_text = read_contract_source(ROOT / "SKILL.md")
    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    registry_text = read_contract_source(ROOT / "scripts" / "command_registry.py")
    tests_text = read_contract_source(ROOT / "tests" / "test_monitor_tick_contract.py")
    cron_tests_text = read_contract_source(ROOT / "tests" / "test_cron_delivery_contract.py")

    required = {
        "stage5": [
            "prepare_monitor_plan",
            "monitor_tick",
            "MONITOR_CONTRACT_VERSION=2",
            "fully substituted `scheduler_prompt`",
            "exact `monitor_tick_invocation`",
            "launcher adapter, not by the model",
            "`cron_job_base`",
            'payload.toolsAllow:["exec","cron"]',
            "`payload.lightContext:true`",
            "An `add` response alone is not readback",
            "remove or pause that exact old task first",
            "persisted current-task ID",
            "next_interval_seconds",
            "cleanup_required:true",
            "Return only `message`",
            "finished_report_ready",
            "report_delivery_pending",
            "setup_output_contract",
            "apply_smc_monitor.message",
            'MonitorPlan.status:"manual_query"',
            "call `query_workflow_progress` once",
            "localized `### Migration Progress Update`",
            "only after a later user message",
            "exact localized reply phrase",
            "ASCII `#` / `-` only",
            "direct reply-language instruction",
            "`Reply in English.` for English",
        ],
        "routing": [
            "scheduling and delivery only",
            "never interprets SMC state",
            "exact bound transcript",
            "one complete live outbound target",
            "run history only",
            "version-2 legacy replacement order",
            "remove the current task by its persisted current-task ID",
            "No manual poll",
        ],
        "claw": [
            "`smcclaw` or `openclaw`",
            "persistent add, get, update, and remove operations",
            "verified external message",
            "verified visible transcript",
            "user-requested history only",
            "`formal_started_reschedule`",
            "Never create a second monitor",
            "persisted current-task ID",
            'payload.toolsAllow:["exec","cron"]',
            "`payload.lightContext:true`",
            '"action":"get"',
        ],
    }
    problems: List[str] = []
    for name, needles in required.items():
        for needle in needles:
            if needle not in texts[name]:
                problems.append(
                    f"{paths[name].relative_to(ROOT)} 缺少监控契约: {needle}"
                )

    total_lines = sum(len(text.splitlines()) for text in texts.values())
    if total_lines > 150:
        problems.append(
            f"Stage 5 + cron + 平台适配文档共 {total_lines} 行，超过 150 行"
        )

    for status in (
        "Finished",
        "InError",
        "TestNotPass",
        "TestSucceed",
        "TestRunning",
        "Stopped",
    ):
        if status in texts["stage5"] or status in texts["routing"] or status in texts["claw"]:
            problems.append(f"调度适配文档仍复制 SMC 状态枚举: {status}")

    for needle in (
        "def prepare_monitor_plan(",
        "def monitor_tick(",
        "def _monitor_tick_once(",
        "def _trusted_monitor_replay_enabled(",
        "with registry_store.registry_monitor_tick(execution_key) as claim:",
        "claim.complete(result)",
        "_MONITOR_CONTRACT_VERSION = 2",
        '"continue",',
        '"formal_cost_confirmation_required",',
        '"formal_cost_gate_failed",',
        '"formal_started_reschedule",',
        '"finished_report_ready",',
        '"error_stop",',
        '"paused_stop",',
        '"registry_repair_required",',
        '"next_interval_seconds": next_interval_seconds',
        '"cleanup_required": cleanup_required',
        '"message": message',
        '_terminal_message_contract("monitor_tick.message")',
        '"additional_launcher_operations_allowed": False',
        '"launcher_operation_budget_remaining": 0',
        '"assistant_turn_terminal": True',
        '"allow_reconstruction": False',
        "After FIRST ACTION, never use exec again",
        "with nothing before or after it",
        '"请用中文回复。"',
        '"Reply in English."',
        '"cron_job_base": cron_job_base',
        '"setup_output_contract": setup_output_contract',
        '"setup_output_contract_sha256"',
        '"toolsAllow": ["exec", "cron"]',
        '"lightContext": True',
        '"context_isolation_required": True',
        '"payload_light_context": True',
        '"readback_required": True',
        '"atomic_monitor_plan_source": "complete_monitor_plan_result"',
        '"atomic_monitor_plan_required_status": "success"',
        '"cron_job_base_is_monitor_plan": False',
        "select_posix_launcher(",
        '"monitor_tick",',
        'args_digest = hashlib.sha256(canonical_args.encode("utf-8")).hexdigest()',
        'f"monitor_tick_{safe_job_token}_{phase}_{args_digest}.json"',
    ):
        target = registry_text if needle == '"monitor_tick",' else smc_text
        if needle not in target:
            problems.append(f"代码缺少 version-2 监控契约: {needle}")

    args_text = read_contract_source(ROOT / "scripts" / "cli_args.py")
    if "--monitor-args-file 仅支持 monitor_tick" not in args_text:
        problems.append("cli_args.py: 缺少持久监控参数文件命令限制")

    for needle in (
        "calls only `monitor_tick`",
        "MONITOR_CONTRACT_VERSION=2",
        "persisted task ID",
        "never ask the user which task ID to delete",
        "replay equivalent ticks within 60 seconds",
    ):
        if needle not in skill_text:
            problems.append(f"SKILL.md 缺少监控核心规则: {needle}")

    for needle in (
        "test_plan_is_versioned_short_and_contains_no_smc_state_machine",
        "test_openclaw_plan_uses_the_required_bash_launcher_adapter",
        "test_monitor_plan_rejects_unverified_runtime_identity",
        "test_persistent_monitor_args_file_is_idempotent_not_overwritten",
        "test_phase_and_argument_changes_preserve_previous_monitor_files",
        "test_concurrent_monitor_file_creation_reuses_identical_content",
        "test_concurrent_monitor_file_creation_rejects_conflicting_content",
        "test_legacy_monitor_policy_requires_persisted_identity_before_removal",
        "test_finished_calls_completion_preparation_once",
        "test_deferred_report_survives_cache_write_failure_until_retry",
        "test_registry_sync_failure_returns_fixed_repair_action",
        "test_test_not_pass_offers_test_run_diagnosis_in_both_languages",
        "test_progress_message_is_ascii_and_gbk_encodable",
    ):
        if needle not in tests_text:
            problems.append(f"监控行为测试缺少 {needle}")
    if 'return "#" * filled + "-" * (10 - filled)' not in smc_text:
        problems.append("代码生成的监控进度条必须只使用 ASCII 字符")
    if (
        "test_claw_creation_keeps_minimal_tools_and_requires_get_readback"
        not in cron_tests_text
    ):
        problems.append("缺少 Claw 最小工具集和 get 回读契约测试")
    if (
        "test_claw_dashboard_binding_is_context_isolated_and_exact"
        not in cron_tests_text
    ):
        problems.append("缺少 Claw Dashboard 轻量上下文隔离与精确路由测试")

    if problems:
        _fail(checks, "monitoring_cron.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "monitoring_cron.contract",
            f"version-2 调度适配仅 {total_lines} 行，业务状态机已收敛到 monitor_tick",
        )


def check_no_job_wait_guidance(checks: List[dict]) -> None:
    """Agent-facing content must not expose task-status background waiting; wait_source remains valid."""
    paths = [ROOT / "SKILL.md", *sorted((ROOT / "references").rglob("*.md"))]
    leaked: List[str] = []
    for path in paths:
        text = read_contract_source(path)
        for line_no, line in enumerate(text.splitlines(), start=1):
            if "wait_job" in line:
                leaked.append(f"{path.relative_to(ROOT)}:{line_no}")

    smc_ops_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    if "def wait_job(" in smc_ops_text or re.search(
        r'^\s*"wait_job"\s*:', smc_ops_text, flags=re.MULTILINE
    ):
        leaked.append("scripts/smc_ops.py: command implementation/registration")

    skill_text = read_contract_source(ROOT / "SKILL.md")
    import_text = read_contract_source(ROOT / "references" / "workflows" / "import-source.md")
    missing_source_wait = []
    if "`wait_source`" not in skill_text:
        missing_source_wait.append("SKILL.md 缺少 wait_source")
    if "Do not call `wait_source` directly" not in import_text:
        missing_source_wait.append("import-source.md 缺少手动 SourceId 聚合续跑边界")
    manual_section = import_text.split(
        "**Step 3Rb — Unified Import Script", 1
    )[-1].split("**Step 5R —", 1)[0]
    if "<posix_smc_launcher> wait_source" in manual_section:
        missing_source_wait.append("手动正常路径仍暴露 wait_source launcher")

    if leaked or missing_source_wait:
        details = []
        if leaked:
            details.append("仍向 Agent 暴露任务后台等待: " + ", ".join(leaked))
        details.extend(missing_source_wait)
        _fail(checks, "job_wait_guidance.removed", "; ".join(details))
    else:
        _ok(checks, "job_wait_guidance.removed", "任务后台等待描述已移除，迁移源 wait_source 流程保留")


def check_windows_wrapper_guidance(checks: List[dict]) -> None:
    """Windows must use one-shot trusted wrappers with ordinary JSON args files."""
    command_reference = ROOT / "references" / "command-reference.md"
    if not command_reference.exists():
        _fail(
            checks,
            "windows_wrapper_guidance",
            "references/command-reference.md 不存在",
        )
        return

    text = read_contract_source(command_reference)
    required = [
        "Windows: execute the absolute installed `smc.cmd` or `registry.cmd` directly",
        "--args-file <trusted_workspace>\\<command>_<unique_id>.json",
        "Write and verify it, then execute the trusted wrapper as the very next action",
        "Never use device names, shared `args.json`, chaining, redirection",
        "monitor_tick_<job_id>_<phase>_<sha256>.json",
        "Exit `0` means complete JSON delivery",
        "system-level fatal failures",
        "Only version-2 `monitor_tick` may reuse",
        "`--monitor-args-file`",
    ]
    missing = [needle for needle in required if needle not in text]
    if missing:
        _fail(
            checks,
            "windows_wrapper_guidance",
            "command-reference.md 缺少 Windows trusted wrapper 规范: "
            + "; ".join(missing),
        )
    else:
        _ok(
            checks,
            "windows_wrapper_guidance",
            "Windows wrapper 单步调用、普通 JSON 参数文件与双重结果判定规范已固化",
        )


def check_posix_launcher_contract(checks: List[dict]) -> None:
    """POSIX launcher selection must be generated, fail closed, and mechanically tested."""
    required = {
        "scripts/launcher_contract.py": [
            "def select_posix_launcher(",
            "def validate_posix_command(",
            "def verify_scheduler_runtime_identity(",
            '"wrapper_permissions_unsafe"',
            '"wrapper_not_executable"',
            '"scheduler_identity_unverified"',
            '"SMCCLAW_CLI"',
            '"OPENCLAW_CLI"',
            "argv_prefix=(wrapper_path,)",
            'argv_prefix=("bash", wrapper_path)',
            "def render_posix_launcher_contract(",
            "def render_posix_entry_launcher_contract(",
        ],
        "scripts/generate_command_reference.py": [
            "render_posix_launcher_contract",
            "render_posix_entry_launcher_contract",
            "def render_initial_entry_card(",
            "BEGIN GENERATED POSIX LAUNCHER CONTRACT",
        ],
        "references/command-reference.md": [
            "BEGIN GENERATED POSIX LAUNCHER CONTRACT",
            "`smcclaw` | `<absolute_skill_root>/scripts/<smc.sh|registry.sh>`",
            "The absolute wrapper is token 1",
            "This is the only branch that permits the `bash` adapter",
            "`wrapper_permissions_unsafe`",
            "`wrapper_not_executable`",
        ],
        "SKILL.md": [
            "Resolve required launcher prefixes once and reuse them",
            "absolute executable wrapper as token 1",
            "rejects symlinks and `mode & 0o022 != 0`",
            "Other runtimes require a safe executable absolute wrapper",
        ],
        "references/setup/install-linux.md": [
            "directories and the five POSIX launchers are `0755`",
            "every other regular file is `0644`",
            "Every archive member must satisfy `mode & 0o022 == 0`",
            "Unsafe group/world-writable wrappers stop",
            "host-owned capabilities",
        ],
        "scripts/bootstrap.sh": [
            "require_safe_launcher_file",
            "wrapper_not_regular",
            "wrapper_not_executable",
            "wrapper_permissions_unsafe",
        ],
        "tests/test_launcher_contract.py": [
            "test_trusted_smcclaw_uses_direct_absolute_registry_wrapper",
            "test_trusted_smcclaw_rejects_bash_carrier",
            "test_trusted_openclaw_uses_only_supported_bash_adapter",
            "test_generic_runtime_uses_safe_executable_absolute_wrapper",
            "test_generic_runtime_non_executable_wrapper_fails_closed",
            "test_group_or_world_writable_wrapper_fails_closed",
            "test_scheduler_identity_requires_matching_host_marker",
            "test_bootstrap_rejects_actual_unsafe_wrapper_before_python",
            "test_bootstrap_keeps_openclaw_non_executable_bash_adapter",
            "test_key_workflows_use_symbolic_launcher_prefixes",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    key_workflows = {
        "references/workflows/stage-1-intent.md",
        "references/workflows/stage-2-feasibility.md",
        "references/workflows/import-source.md",
        "references/workflows/migration-registry.md",
    }
    for path in sorted((ROOT / "references").rglob("*.md")):
        rel = str(path.relative_to(ROOT))
        text = read_contract_source(path)
        if re.search(r"(?<!/)scripts/(?:smc|registry)\.sh\s", text):
            problems.append(f"{rel}: 仍包含未选择 adapter 的相对 POSIX 命令")
        if (
            rel in key_workflows
            and "<posix_smc_launcher>" not in text
            and "<posix_registry_launcher>" not in text
        ):
            problems.append(f"{rel}: 缺少生成式 POSIX launcher 占位符")

    if problems:
        _fail(checks, "posix_launcher.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "posix_launcher.contract",
            "SMCClaw/通用运行时使用安全绝对 wrapper、OpenClaw 使用唯一 bash adapter，调度身份独立校验",
        )


def check_output_templates(checks: List[dict]) -> None:
    """关键用户输出必须有固定模板，避免 Agent 自由发挥漏字段。"""
    required = {
        "references/workflows/stage-1-intent.md": [
            "## User visibility contract",
            "Non-terminal launcher results produce no Assistant narration",
            "code-owned missing-input",
            "Manual initialization stops at the script boundary",
        ],
        "references/workflows/import-source.md": [
            "Fixed import mode question template",
            "complete localized manual-import `message`",
            "Source registration success is not a user boundary",
            "Import Source Server [s-...] Successfully!",
            "Do not replace the success marker with `Client started`",
            "No-fabrication rule",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "code-owned combined feasibility/cost",
            'confirmation_purpose:"create_job"',
            'message_contract.render:"verbatim_terminal"',
            '"locked_language":"<zh-CN_or_en-US>"',
            "never prepend or append it",
        ],
        "references/workflows/shrink-scenario.md": [
            "Code-owned output",
            "localized `### Disk Shrink Assessment` heading",
            "Migration Registry `source_analysis`",
            "Missing evidence is represented by a stable `reason_code`",
        ],
        "references/workflows/stage-3-test-run.md": [
            "Performance evidence is part of the code-owned test-run result",
            "After successful Cron readback",
            "Do not add a `WorkflowProgress` line",
            "`formal_cost_confirmation_required`",
            "create_job.MonitorPlan",
            "create_job.message",
            'status:"manual_query"',
            "count all `ReportItems` by exact `Status`",
            "`normal` passes, `warn` passes with warnings",
            "`critical` fails",
            "official migration test-run item reference",
            '"system_disk_size":<resolved>',
            '"data_disks":[<resolved>]',
            '"auto_fill_data_disks":false',
            "Every `<resolved>` value comes directly from the preceding",
        ],
        "references/workflows/stage-4-migration.md": [
            "Fixed formal migration confirmation output contract",
            "localized formal-start heading",
            "estimate_cost.message",
            "restores `data_disks_gb`, network IDs/mode, and instance type",
            '"locked_language":"<zh-CN_or_en-US>"',
        ],
        "references/workflows/stage-5-monitoring.md": [
            "Code-owned setup output",
            "hashed `setup_output_contract`",
            "`apply_smc_monitor.message` is terminal",
            "Do not add `WorkflowProgress`",
            "`monitor_tick.message` is the only scheduled user-output authority",
            "localized `### Migration Progress Update`",
            'MonitorPlan.status:"manual_query"',
            "call `query_workflow_progress` once",
            "max(1, 5 - elapsed whole minutes)",
            "test-run progress template omits elapsed time, current speed, and the output/product row",
            "never calls `DescribeReplicationJobDetails`",
            "Only during active formal migration (`Running` / `Waiting`)",
            "`DescribeReplicationJobDetails.progressInfo.sync`",
            "`(sync.total - sync.size) / sync.speed`",
            "progress template omits the elapsed-time row in every phase",
            "each language has fixed labels",
            "Preparing(Resource preparation)",
            "Syncing(Data synchronization)",
            "Processing(Image creation)",
            "Cleaning(Resource cleanup)",
            "`BusinessStatus=Processing`",
            "Estimated remaining | Image creation time cannot currently be estimated",
            "Current speed | Image creation speed depends on the ECS snapshot service",
            "Image creation speed depends on the ECS snapshot service",
            "`normal` and `warn` pass",
        ],
        "references/workflows/cron-session-delivery.md": [
            "scheduling and delivery only",
            "never interprets SMC state",
            "version-2 legacy replacement order",
        ],
        "references/workflows/stage-6-diagnosis.md": [
            "Code-owned diagnosis output",
            "localized error or performance diagnosis",
            "prepare_diagnosis",
            "diagnosis_kind:performance",
            "slow-migration-diagnosis.md",
            "typed next boundary",
        ],
        "references/workflows/faq-quick.md": [
            "`answer_smc_faq` command card",
            "Render its complete",
            "Never read the packaged",
            "evidence gap from model memory",
        ],
        "references/workflows/slow-migration-diagnosis.md": [
            "Code-owned performance output",
            "renders the complete localized `message`",
            "relative bottleneck signal",
            "Render `message` verbatim",
        ],
        "references/workflows/client-log-diagnosis.md": [
            "Code-owned client log output",
            "complete localized",
            "Render that field",
            "assistant_turn_terminal:true",
            "required JSON including",
            "Missing values and language selection are code decisions",
        ],
        "references/workflows/stage-7-report.md": [
            "Required data sources",
            "`message` is the only user-visible report",
            "Terminal actions are order-sensitive",
            "localized, complete fixed report in `message`",
            "mechanically counts every item by exact status",
            "`Sync.DoNetPerf` is a benchmark",
            "report_delivery_pending",
            "report_delivered",
            "report_missing",
            "Do not add process analysis",
            "Post-migration ECS pricing is separate",
            "Do not make a price promise",
            "output nothing before or after it",
            "`Job.DisplayTimes`",
            "current Agent runtime",
            "Never convert, infer,",
            "rewrite report times in model prose",
        ],
        "references/workflows/status-query.md": [
            "Exact-job fixed status query output contract",
            "`query_workflow_progress`",
            "`Ready` is ambiguous cloud state",
            "message_contract.render:\"verbatim_terminal\"",
            "code renderer owns the localized title",
            "workflow contains no second copy",
        ],
        "references/workflows/post-migration-verify.md": [
            "Code-owned verification output",
            "prepare_post_migration_verification",
            "reads the exact cloud JobId",
            "Render `message` verbatim",
        ],
        "references/workflows/post-migration-cleanup.md": [
            "Each selected cleanup command owns its confirmation prompt",
            "without `confirmation_text`",
            "consumed one-shot args file",
            "Code-owned atomic cleanup results",
            "complete localized `message`",
            "must not aggregate selected",
            "No cleanup progress or state is persisted",
        ],
        "references/workflows/migration-registry.md": [
            "The code-owned history renderer owns",
            "second dynamic record template",
            "One exact matching unfinished record resumes",
            "`connection_save` is a non-terminal mainline operation",
            "owns the localized unsupported, success and failure shapes",
            "typed recovery boundary",
            "Never rebuild the table",
            "complete code-owned terminal `message`",
            "`display_times`",
        ],
        "scripts/time_display.py": [
            "def format_timestamp_for_display(",
            "parsed.astimezone()",
            "_utc_offset_label(localized)",
        ],
        "scripts/registry_ops.py": [
            "def _record_with_display_times(",
            "def _registry_history_message(",
            '"authority": "registry_list.history.message"',
        ],
        "scripts/estimate_cost.py": [
            'locked_language: str = "zh-CN"',
            'locked_language not in {"zh-CN", "en-US"}',
            '"### Migration Cost Estimate"',
        ],
        "scripts/smc_ops.py": [
            "def _render_smc_faq_message(",
            "def answer_smc_faq(",
            '"answer_smc_faq.message"',
            "def _render_prepare_diagnosis_message(",
            '"prepare_diagnosis.message"',
            "The resolver did not fall back to broad keywords or model memory.",
            "def _hydrate_formal_cost_parameters(",
            "FORMAL_COST_CONTEXT_REQUIRED:",
            "FORMAL_COST_CONTEXT_INCOMPLETE:",
            "FORMAL_COST_PARAMETER_MISMATCH:",
            '"### Formal Migration Start Confirmation"',
            "def _validate_creation_cost_subject(",
            "CREATION_COST_SOURCE_MISMATCH:",
            "**Windows licensing**:",
            "**Windows 授权**：",
            "is bound when the migration job is",
            "cannot be changed on that job",
            "当前迁移任务已绑定",
            "正式迁移不能切换地域",
        ],
        "scripts/command_registry.py": [
            'parameter("locked_language", "zh-CN|en-US", required=True)',
        ],
        "tests/test_smc_ops.py": [
            "test_estimate_cost_honors_english_language_lock",
            "test_formal_confirmation_honors_english_language_lock",
            "test_formal_estimate_requires_consumed_creation_cost_context",
            'estimate["message_contract"]["render"]',
            'for omitted in ("summary", "details", "cost_message")',
            "test_creation_estimate_rejects_record_id_as_gate_subject",
            "test_creation_estimate_requires_bound_registry_source",
            'result["DisplayTimes"]["StartTime"]',
            'report["DisplayTimes"]["EndTime"]',
        ],
        "tests/test_answer_smc_faq.py": [
            "test_billing_answer_is_code_owned_and_traceable",
            "test_natural_resumable_transfer_question_returns_reviewed_fact",
            "test_os_question_returns_scope_boundary_without_os_knowledge",
            "test_unknown_question_stops_without_model_fallback",
        ],
        "tests/test_prepare_diagnosis.py": [
            "test_exact_code_returns_bundle_guidance_without_markdown_route",
            "test_unknown_exact_code_never_falls_back_after_client_logs",
            "test_cli_normalization_accepts_typed_diagnosis_route",
        ],
        "tests/test_monitor_tick_contract.py": [
            "test_processing_message_uses_snapshot_service_copy",
            "test_formal_progress_message_omits_elapsed_row",
            "test_business_phase_includes_localized_description",
        ],
        "tests/test_prepare_migration_plan.py": [
            "test_windows_feasibility_adds_conditional_license_notice",
            "该任务不能再切换地域",
            'self.assertNotIn("Windows 授权", message)',
        ],
        "tests/test_registry_ops.py": [
            "test_list_and_guided_message_use_code_owned_display_times",
            "test_history_empty_message_is_code_owned_and_terminal",
        ],
        "tests/test_time_display.py": [
            "test_utc_timestamp_is_rendered_in_requested_timezone",
            "test_naive_legacy_timestamp_is_interpreted_as_utc",
        ],
        "tests/test_estimate_cost.py": [
            "test_english_message_and_details_follow_language_lock",
            "test_rejects_unknown_language_lock",
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            missing.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")
    stage7_text = read_contract_source(ROOT / "references/workflows/stage-7-report.md")
    localized_template_files = ("assets/import-mode.txt",)
    localized_token = re.compile(r"\{\{L:[^¦{}\n]+¦[^¦{}\n]+\}\}")
    for rel in localized_template_files:
        text = read_contract_source(ROOT / rel)
        token_count = text.count("{{L:")
        valid_count = len(localized_token.findall(text))
        if token_count == 0 or token_count != valid_count:
            missing.append(
                f"{rel}: 本地化模板 token 无效 ({valid_count}/{token_count})"
            )
    stage2_text = read_contract_source(ROOT / "references/workflows/stage-2-feasibility.md")
    if "### 费用预估（必须展示）" in stage2_text:
        missing.append(
            "references/workflows/stage-2-feasibility.md: "
            "费用 message 外仍存在附加标题"
        )
    for forbidden in (
        "just a few cents",
        "只需几分钱",
        "## 过程分析",
        "## 优化建议",
        "Full migration workflow complete!",
    ):
        if forbidden in stage7_text:
            missing.append(f"references/workflows/stage-7-report.md: 禁止未经实时定价的费用承诺 {forbidden}")
    if missing:
        _fail(checks, "output_templates.required", "; ".join(missing))
    else:
        _ok(checks, "output_templates.required", "关键用户输出模板齐全")


def check_user_output_ownership_contract(checks: List[dict]) -> None:
    """Dynamic workflow output must name one code/host/model owner."""
    problems = validate_user_output_contracts()
    required_scenarios = {
        "missing_information",
        "manual_import",
        "registry_entry_choice",
        "registry_history",
        "source_list",
        "job_list",
        "ssh_diagnosis",
        "client_log_diagnosis",
        "performance_diagnosis",
        "stage6_error_diagnosis",
        "faq_answer",
        "exact_progress_query",
        "completion_report",
        "post_migration_verification",
        "confirmed_atomic_operation",
        "scheduler_setup",
        "import_mode_choice",
    }
    missing = sorted(required_scenarios - set(USER_OUTPUT_CONTRACTS))
    if missing:
        problems.append("缺少用户输出所有权登记: " + ", ".join(missing))

    token_files = {
        str(path.relative_to(ROOT))
        for path in (ROOT / "references" / "workflows").glob("*.md")
        if "{{L:" in read_contract_source(path)
    }
    allowed_token_files = {
        "references/workflows/import-source.md",
    }
    unexpected = sorted(token_files - allowed_token_files)
    if unexpected:
        problems.append(
            "代码所有权 workflow 仍包含模型填充本地化模板: "
            + ", ".join(unexpected)
        )
    absent = sorted(allowed_token_files - token_files)
    if absent:
        problems.append("允许的静态/宿主模板缺失: " + ", ".join(absent))

    if problems:
        _fail(checks, "user_output_ownership.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "user_output_ownership.contract",
            "动态字段均绑定代码或宿主 renderer；仅语义选择保留文档模板",
        )


def check_registry_contract(checks: List[dict]) -> None:
    """Registry persistence and history routing must remain a code + prompt contract."""
    required = {
        "SKILL.md": [
            "迁移记录/迁移历史",
            "use `request_kind:history` at the mandatory request entry",
            "Never read or write Agent `memory/` files as migration records",
            "Migration record authority",
            "`inspect_migration_context` MUST invoke `registry_list` as the first Registry operation",
            "do not retry the already-successful cloud operation",
            "Stage checkpoint authority",
            "Resume only from Registry `resume_stage`",
            "Workflow-complete requires Stage 7",
            "Stage 7 is a two-turn delivery boundary",
            "registry_confirm_report_receipt",
            "generic checkpoint rejects `report_delivered`",
            "never place entry inspection in a parallel tool batch",
            "resume-versus-new choices use only code-owned continuations",
            "`resume_migration_record` adapter",
        ],
        "scripts/registry_ops.py": [
            "def registry_sync(",
            "source_id or job_id",
            "STAGE_DEFINITIONS = {",
            "VALID_CHECKPOINT_REASONS = {",
            "def registry_checkpoint(",
            "def registry_confirm_report_receipt(",
            "def _validate_report_receipt_confirmation(",
            "REPORT_RECEIPT_COMMAND_REQUIRED",
            "REPORT_RECEIPT_CONFIRMATION_REQUIRED",
            "def registry_reestimate(",
            "CLOUD_EVIDENCE_REQUIRED",
            "REGISTRY_DELETE_CONFIRMATION_REQUIRED",
            "REGISTRY_CLOUD_BINDING_CONFIRMATION_REQUIRED",
            "def _checkpoint_fields(",
            "def _workflow_event_fields(",
            "WORKFLOW_CHECKPOINT_FIELDS",
            "def _reject_direct_workflow_update(",
            "WORKFLOW_CHECKPOINT_REQUIRED",
            "REPORT_REOPEN_REQUIRED",
            "event_stage = {",
            "current_stage == 7 and event_stage < 7",
            'event_stage < current["return_stage"]',
            '"resume_stage": 1',
            '"stage_history": []',
            "def _guided_entry_route(",
            '"next_action": "start_stage_1"',
            '"next_action": "inspect_single_candidate"',
            '"history_count": len(sources)',
            '"next_action": "select_registry_record"',
            '"UNFINISHED_REGISTRY_SELECTION_CHANGED"',
            "def entry_context_matches_record_region(",
            "persisted_region_id == target_region_id",
            '"authority": "registry_list.entry_route.message"',
            "def _registry_history_message(",
            '"authority": "registry_list.history.message"',
        ],
        "scripts/command_registry.py": [
            '"registry_checkpoint"',
            '"registry_confirm_report_receipt"',
            '"registry_reestimate"',
            '"prepare_completion_report"',
            'parameter("entry_mode", "guided_migration")',
            'parameter("selected_registry_record_id", "registry-record-id")',
            'parameter("expected_registry_revision", "code-owned-sha256")',
            '"resume_migration_record"',
        ],
        "scripts/smc_ops.py": [
            "_SCRIPT_DIR = Path(__file__).resolve().parent",
            "sys.path.insert(0, str(_SCRIPT_DIR))",
            "def _sync_migration_registry(",
            "def prepare_migration_entry(",
            "def inspect_migration_context(",
            "def resume_migration_record(",
            "def _stage1_registry_selection_continuations(",
            'migration_record_decision="resume_existing"',
            "def initialize_migration_context(",
            "def _render_stage1_record_mismatch_choice(",
            '"provided": {',
            '"SENSITIVE_ARGS_FILE_REQUIRED"',
            "def _sync_registry_from_job(",
            'result["Registry"] = registry_bridge._sync_registry_from_job(result)',
            '"Registry": registry',
            'workflow_event="test_running"',
            'workflow_event="formal_started"',
            'workflow_event="job_finished"',
            'workflow_event="job_error"',
            "def prepare_completion_report(",
            "def _summarize_test_run_evidence(",
            '"report_ready": True',
            '"next_action": "remove_current_monitor"',
            'message = report_views._render_completion_report_message',
            'registry_service._checkpoint_report_delivery(job_id, message, language)',
            'result["message"] = checkpoint["report_message"]',
        ],
        "references/workflows/stage-7-report.md": [
            "Registry.status",
            '`resume_stage:null`',
            '`action:"block"`',
            '`reason:"report_delivery_pending"`',
            '`reason:"report_delivered"`',
            "registry_confirm_report_receipt",
            "generic `registry_checkpoint` rejects it",
            '`action:"reopen"`',
            '`reason:"report_missing"`',
            '`next_action:"remove_current_monitor"`',
            "Render exactly `message`",
        ],
        "references/workflows/migration-registry.md": [
            "first Registry operation",
            "Never retry an already-successful",
            "Stage Checkpoint Contract",
            "`resume_stage` not null",
            "One exact matching unfinished record resumes",
            "Do not infer",
            "Stage 7 is a two-turn delivery protocol",
            "`inspect_migration_context` invokes `registry_list` alone as the first Registry operation",
            "`registry_reestimate`",
            "`confirm_delete:true`",
            "`confirm_cloud_binding:true`",
            "`entry_route` has exactly these outcomes",
            "explicit history queries",
            "unfinished-only",
            "never add a readiness/continue question",
            "Choose How to Continue",
            "Both continuations carry the original request context and selected record ID",
            "persisted `region_id`",
            "stale entry context or record name",
            'resume_migration_record({"registry_record_id"',
            "Do not Read workflow/card files",
        ],
        "references/workflows/stage-1-intent.md": [
            "calls `registry_list` as the first Registry operation",
            "Stage 1/2 records may return directly",
            "Stage 3–7 always resume through the original workflow",
            "atomically creates or",
            "Completed Registry records are history",
            "Do not call inspection with the short reply as `request_text`",
            "Stage 3–7 always resume through the original workflow via the registered `resume_migration_record` command",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "pass that message verbatim to its single",
            "Do **not** call",
        ],
        "references/workflows/stage-3-test-run.md": [
            '`workflow_event:"test_running"`',
            "`skipped_stages`",
            "`return_stage`",
            "count all `ReportItems` by exact `Status`",
            "registry_reestimate",
            "Stage 3 completion is code-owned",
        ],
        "references/workflows/stage-4-migration.md": [
            '`workflow_event:"formal_started"`',
            "enters Stage 5",
        ],
        "references/workflows/stage-5-monitoring.md": [
            "`monitor_tick` owns the fixed `next_action`",
            "Registry progression",
            "report_delivery_pending",
            "only a later explicit receipt may complete Stage 7",
        ],
        "references/workflows/stage-6-diagnosis.md": [
            '`stage:6`, `action:"complete"`',
            "persisted `return_stage`",
        ],
        "references/workflows/status-query.md": [
            "reconciles it with the latest test-run report",
            "later new user message is required",
            "do not replace one with the other",
        ],
        "references/commands/registry_checkpoint.md": [
            "`registry_checkpoint`",
        ],
        "references/commands/registry_reestimate.md": [
            "`registry_reestimate`",
        ],
        "references/commands/registry_delete.md": [
            "`confirm_delete:boolean:true*`",
            "`confirm_cloud_binding:boolean:true`",
            "confirmation=destructive_double",
        ],
        "references/commands/prepare_completion_report.md": [
            "`prepare_completion_report`",
            "WORKFLOW_ALREADY_COMPLETED",
            "resume_stage:null",
        ],
        "tests/test_registry_ops.py": [
            "test_checkpoint_completes_stage_and_sets_exact_resume_stage",
            "test_checkpoint_diagnosis_returns_to_interrupted_stage",
            "test_cloud_owned_stages_reject_manual_completion",
            "test_reestimate_returns_uncreated_stage_three_record_to_stage_two",
            "test_reestimate_rejects_existing_cloud_job",
            "test_delete_requires_explicit_and_job_binding_confirmations",
            "test_checkpoint_stage_seven_completion_is_terminal",
            "test_report_receipt_rejects_generic_or_assistant_style_text",
            "test_report_receipt_cli_rejects_inline_confirmation",
            "test_report_receipt_cli_consumes_trusted_args_file",
            "test_checkpoint_rejects_stage_seven_completion_before_report_receipt",
            "test_checkpoint_reopens_legacy_terminal_report_when_user_reports_missing",
            "test_checkpoint_reopen_repairs_inconsistent_legacy_stage_list",
            "test_checkpoint_rejects_free_form_reason",
            "test_checkpoint_validates_identity_and_action_types",
            "test_public_updates_reject_direct_workflow_fields",
            "test_registry_sync_translates_cloud_lifecycle_to_checkpoint",
            "test_registry_sync_ignores_stale_lifecycle_events",
            "test_legacy_record_gets_compatible_checkpoint_view",
            "test_guided_entry_empty_registry_continues_to_stage_one",
            "test_guided_entry_single_unfinished_record_resumes_without_continue_gate",
            "test_guided_entry_completed_record_continues_without_choice",
            "test_guided_entry_completed_record_does_not_make_one_unfinished_ambiguous",
            "test_guided_entry_multiple_unfinished_returns_escaped_fixed_choice",
            "test_list_and_guided_message_use_code_owned_display_times",
            "test_history_empty_message_is_code_owned_and_terminal",
        ],
        "scripts/cli_args.py": [
            "def _read_and_consume_credential_args_file(",
            "configure_credentials 参数文件在读取期间发生变化",
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            missing.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")
    if missing:
        _fail(checks, "migration_registry.contract", "; ".join(missing))
    else:
        _ok(
            checks,
            "migration_registry.contract",
            "自动落库、阶段检查点、断点恢复、固定模板和评测已形成闭环",
        )


def check_workflow_fail_closed_contract(checks: List[dict]) -> None:
    """Identity, stage, cost, and one-shot args gates must stay code-enforced."""
    required = {
        "SKILL.md": [
            "Source identity is fail-closed",
            "Args files are consumed one-shot",
            "The checkpoint exec must be the immediate next action",
            "normal `prepare_migration_plan` continuation requires no Read",
            "Source import confirmation hard gate",
            "`prepare_migration_plan` owns the bounded path",
            "Stage 2 `prepare_migration_plan` owns creation estimation",
            "`registry_cost_confirm`",
            "`create_job_from_confirmed_plan` or `start_job_from_confirmed_plan` continuation once",
            "remain mode-`0600` args-file recovery fallbacks",
        ],
        "scripts/cost_confirmation.py": [
            "def validate_cost_confirmation(",
            "COST_CONFIRMATION_EVIDENCE_REQUIRED:",
            "COST_CONFIRMATION_INTENT_MISMATCH",
            "normalized.casefold() not in accepted",
        ],
        "tests/test_workflow_authorization.py": [
            "test_unbound_atomic_commands_never_reach_cloud_mutation",
            "test_unbound_cli_start_is_handled_without_cloud_call",
            "test_unbound_cli_create_is_handled_without_cloud_mutation",
            "test_negative_or_quoted_cost_confirmation_preserves_pending_gate",
            "test_formal_facade_rejects_refusal_before_refresh_or_start",
            "test_creation_facade_rejects_refusal_before_source_query_or_mutation",
        ],
        "scripts/registry_ops.py": [
            "VALID_SOURCE_IDENTITY_ORIGINS",
            "VALID_COST_GATE_STATUSES",
            "def _validate_source_identity_update(",
            "SOURCE_IDENTITY_CONFLICT:",
            "def registry_record_cost_estimate(",
            "def registry_cost_confirm(",
            "validate_cost_confirmation(",
            "COST_GATE_RECORD_REQUIRED:",
            '"confirmation_evidence": {',
            '"source": "role:user"',
            "def registry_require_cost_confirmation(",
            "def registry_consume_cost_confirmation(",
            "COST_CONFIRMATION_REQUIRED:",
            "WORKFLOW_CHECKPOINT_REQUIRED:",
            "CODE_OWNED_FIELD: registry_upsert 禁止直接写入 test_run_performance",
        ],
        "scripts/smc_ops.py": [
            "LOCAL_SOURCE_REQUIRES_GET_LOCAL_SOURCE_ID:",
            "LOCAL_SOURCE_ID_REQUIRES_LOCAL_CONNECTION:",
            "def _require_workflow_stage(",
            "def prepare_migration_plan(",
            "def create_job_from_confirmed_plan(",
            "return create_job(**arguments)",
            "def start_job_from_confirmed_plan(",
            "return start_job(**arguments)",
            "def prepare_source_import(",
            '"confirmation_owner": "launcher"',
            '"assistant_pre_prompt_allowed": False',
            '"import_local_source",',
            '"import_source_via_ssh",',
            '"analyze_source",',
            '"next_operation": "get_local_source_id"',
            '"next_operation": "analyze_source"',
            'result["next_operation"] = "wait_for_new_user_confirmation"',
            'result["assistant_turn_terminal"] = True',
            'result["requires_new_user_message"] = True',
            'result["prior_user_confirmation_valid"] = False',
            'result["status"] = "confirmation_required"',
            'next_action == "formal_cost_confirmation_required"',
            '"post_cleanup_next_operation": "wait_for_new_user_confirmation"',
            "def _build_formal_migration_confirmation(",
            "def _build_creation_cost_confirmation(",
            "def _prepare_monitor_formal_cost_confirmation(",
            "def _resolved_formal_start_parameters(",
            'result["resolved_start_parameters"]',
            'result["post_cleanup_next_step"]',
            'result["cost_confirmation_context"]["fingerprint_bound"] = True',
            '"formal_cost_confirmation_required"',
            '"formal_cost_gate_failed"',
            '"### 正式迁移启动确认"',
            '"**带宽提醒**:',
            '"**源端稳定性**:',
            '"请明确回复“确认启动”，确认后我才会启动正式迁移；"',
            '"formal migration; \\"okay/got it\\" does not count as confirmation."',
            "def _confirmation_args_file_error(",
            '"CONFIRMATION_ARGS_FILE_REQUIRED"',
            'guarded = command in {"create_job", "start_job"}',
            'requires_code_owned_confirmation("smc", command)',
            "_PERSISTENT_MONITOR_ARGS_COMMANDS",
            "registry_require_cost_confirmation",
            "registry_consume_cost_confirmation",
        ],
        "scripts/command_registry.py": [
            '"prepare_migration_plan"',
            '"prepare_source_import"',
            '"registry_cost_confirm"',
            'parameter("registry_record_id", "string")',
            'parameter("cost_confirmation_fingerprint", "sha256")',
            'parameter("confirmation_text", "string", required=True)',
            '"create_job_from_confirmed_plan"',
            '"start_job_from_confirmed_plan"',
            'parameter("gate_purpose", "create_job|start_job")',
            "resolved_start_parameters",
            "Never supply or reconstruct a cost fingerprint",
        ],
        "references/workflows/import-source.md": [
            "Mandatory subflow read gate",
            "source OS collected by its fixed missing-information message",
            "initialize_migration_context_<unique_id>.json",
            "not part of normal Stage 1 initialization",
            "owns the same code-generated confirmation",
            "Never call `import_local_source`",
            "Never call it without `confirmation_text`",
            "LOCAL_SOURCE_REQUIRES_GET_LOCAL_SOURCE_ID",
            "SOURCE_IDENTITY_CONFLICT",
            "source_identity.origin:\"local_client\"",
            "source_identity.origin:\"remote_client\"",
            "source_identity.origin:\"manual_user_report\"",
        ],
        "references/workflows/stage-1-intent.md": [
            "atomically creates or",
            "must not create a second",
            "original stage checkpoint",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "<posix_smc_launcher> prepare_migration_plan",
            '"registry_record_id":"<record_id>"',
            "never confirms cost, creates a job, starts migration",
            "A pending creation gate is replayed from Registry byte-for-byte",
            "pass that message verbatim to its single",
            "registry_cost_confirm",
        ],
        "references/workflows/stage-3-test-run.md": [
            "create_job_from_confirmed_plan",
            "Do not Read this workflow or a command card",
            "create_job --args-file <trusted_workspace>/create_job_<unique_id>.json",
            "Inline confirmation",
            "scheduled monitor turns must never create this file",
            "create_job.MonitorPlan",
            '`workflow_event:"test_passed"`',
            "`Registry.workflow_stage:4`",
            "do not call `registry_cost_confirm`",
        ],
        "references/workflows/stage-4-migration.md": [
            '"gate_purpose":"start_job"',
            "post_cleanup_next_step.continuations.confirmed.next_step",
            "start_job_from_confirmed_plan",
            "Do not Read this workflow or a command card",
            "do not Write an args file",
            "start_job --args-file <trusted_workspace>/start_job_<unique_id>.json",
            "Inline confirmation JSON remains rejected",
            "scheduled monitor turn must never create this",
            "start_job.MonitorPlan",
            "`Registry.workflow_stage:4`",
            "new `role:user` message",
            "end the assistant turn immediately",
            "never exposes internal launcher command or function names",
            "`resolved_start_parameters`",
            "Never pass or reconstruct `cost_confirmation_fingerprint`",
        ],
        "references/workflows/migration-registry.md": [
            "Source Identity Contract",
            "Persistent Cost Confirmation Contract",
            "`SOURCE_IDENTITY_CONFLICT`",
            "`cost_gate.status:\"estimated\"`",
        ],
        "tests/test_registry_ops.py": [
            "test_source_identity_conflict_is_fail_closed_until_explicit_repair",
            "test_stage_two_checkpoint_requires_matching_cost_confirmation",
            "test_cost_gate_invalidates_when_source_analysis_changes",
            "test_registry_args_file_is_consumed_on_invalid_json",
            "test_handled_cost_gate_failure_exit_zero_with_error_envelope",
            "test_corrupt_registry_remains_nonzero_integrity_failure",
            "test_upsert_rejects_code_owned_test_run_performance",
        ],
        "tests/test_smc_ops.py": [
            "test_analysis_rejects_stage_one_before_any_source_command",
            "test_wait_source_rejects_local_connection_before_listing_sources",
            "test_get_local_source_id_rejects_non_local_connection",
            "test_estimate_confirm_checkpoint_and_create_job_gate",
            "test_create_job_rejects_missing_confirmation_for_guided_record",
            "test_start_job_requires_and_consumes_formal_cost_confirmation",
            "test_prepare_completion_report_summarizes_and_blocks_delivery",
            "test_prepare_completion_report_rejects_completed_registry_before_cloud_query",
            "test_query_job_monitor_view_uses_detail_progress_info",
            "test_query_test_running_monitor_skips_detail_progress_api",
            "test_smc_args_file_is_consumed_on_invalid_json",
            "test_cli_start_job_rejects_inline_confirmation",
            "test_cli_create_job_rejects_inline_confirmation",
            "test_cli_start_job_accepts_consumed_confirmation_args_file",
            "test_cli_unknown_command_keeps_launcher_boundary",
            "test_formal_retry_restores_user_interval_from_registry",
            "test_auto_running_preserves_formal_interval_across_test_run",
        ],
        "tests/test_install_security.py": [
            "test_ssh_import_rechecks_environment_before_launch",
            "test_manual_linux_installer_disables_echo_before_prompting",
            "test_manual_linux_installer_reads_hidden_input_on_source",
        ],
        "tests/test_prepare_migration_plan.py": [
            "test_first_call_stops_at_source_import_confirmation",
            "test_import_confirmation_follows_the_configured_activation_pair",
            "test_confirmed_local_path_reaches_one_persisted_cost_gate",
            "test_pending_cost_gate_is_replayed_and_does_not_reimport",
            "test_advanced_registry_record_resumes_original_workflow",
            "test_auto_without_verified_scheduler_selects_manual_query",
        ],
        "scripts/cli_args.py": [
            "def _read_and_consume_registry_args_file(",
            "def _read_and_consume_operation_args_file(",
            "def _read_persistent_monitor_args_file(",
            "--monitor-args-file 仅支持 monitor_tick",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")
    if problems:
        _fail(checks, "workflow_fail_closed.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "workflow_fail_closed.contract",
            "迁移源身份、阶段顺序、费用确认与一次性参数文件均已代码级 fail closed",
        )


def check_connection_credential_contract(checks: List[dict]) -> None:
    """Reusable connection metadata and encrypted credentials must remain separated."""
    required = {
        "scripts/credential_store.py": [
            "AES-256-GCM",
            "HKDF-SHA256",
            "os.urandom(_MASTER_KEY_BYTES)",
            "def save_password(",
            "def load_password(",
            "def delete_password(",
            "_REDACTED_PASSWORDS",
            "def is_redacted_password(",
        ],
        "scripts/registry_ops.py": [
            "_SCRIPT_DIR = Path(__file__).resolve().parent",
            "sys.path.insert(0, str(_SCRIPT_DIR))",
            "def connection_save(",
            "def connection_status(",
            "def connection_delete_credential(",
            "def _is_windows_agent_host(",
            "def _is_remote_ssh_supported(",
            "def _ensure_ssh_source_supported(",
            "ssh_unsupported_on_windows",
            "ssh_unsupported_for_windows_source",
            "ssh_source_os_required",
            "Migration Registry 禁止保存 password/ciphertext/master_key",
            "O_NOFOLLOW",
            "credential_action",
            "reused_existing",
            "VALID_CREDENTIAL_INTENTS",
            "credential_intent",
            'credential_action = "updated" if old_ref else "saved_new"',
            "原有凭据保持不变",
            "confirm_delete is not True",
            "confirm_delete=true",
            "if not auth_type:",
            "credential_store.is_redacted_password(password)",
            '"reachability_checked": False',
            '"status_scope": "configuration_and_credential_only"',
            "def _normalize_connection_save_args(",
            "connection_save 参数冲突",
        ],
        "scripts/smc_ops.py": [
            "def _expand_connection_args(",
            "def _ensure_remote_ssh_supported(",
            "def _ensure_ssh_source_supported(",
            "ssh_unsupported_on_windows",
            "ssh_unsupported_for_windows_source",
            "ssh_source_os_required",
            'sys.platform == "win32"',
            '"connection_id"',
            "credential_store.load_password",
            'registry_fields["id"] = connection_id',
            "使用 connection_id 时禁止同时传入连接参数",
            "SSH 密码已被脱敏为占位符",
            "def _analysis_command_failure(",
            "def _classify_ssh_failure(",
            "def _ssh_dependency_missing_response(",
            "def diagnose_ssh_connection(",
            "_OS_TYPE_AWARE_COMMANDS",
            "命令返回已处理业务失败",
            '"ssh_connection_failed"',
            '"ssh_connection_refused"',
            '"ssh_authentication_failed"',
            '"raw_probe_allowed": False',
            '"source_analysis_incomplete"',
            'return "***"',
            'permission_status = "not_verified"',
            'permission_status = "windows_acl_not_verified"',
            'permission_status = "chmod_failed"',
            "_validate_token_and_url(access_token_id, access_token_code)",
            '"method": "invalid"',
        ],
        "scripts/requirements.txt": ["cryptography=="],
        "SKILL.md": [
            "Credential interaction note",
            "assets/credential-notice.zh-CN.txt",
            "Reusable connection authority",
            "Windows SSH boundary",
            "`connection_id`",
            "SSH identity recovery is code-owned",
            "SSH recovery boundary",
            "at most one SourceId-only retry",
            "ssh_client_dependency_missing",
        ],
        "references/commands/connection_save.md": [
            "Inline JSON is allowed only without password/private-key material",
            "consumed one-shot args file",
        ],
        "references/workflows/migration-registry.md": [
            "Reusable Connection Schema",
            "`connection_save` is a non-terminal mainline operation",
            "pending manual record keeps only",
            "has no source identity or machine facts",
            "backfill the new `source_id`",
            "localized unsupported, success and failure shapes",
            "For a password connection",
            "Inline sensitive JSON is rejected",
            "exact `connection_save`",
            "import workflow owns the concrete",
            "Later source operations pass only `connection_id`",
            "ssh_client_dependency_missing",
        ],
        "references/workflows/import-source.md": [
            "<posix_smc_launcher> configure_credentials",
            "<posix_registry_launcher> connection_save",
            '"connection_id":"<record_id>"',
            "pending record intentionally has no SourceId",
            "Current Agent runs on Windows",
            "Remote source is Windows",
            "diagnose_ssh_connection",
            "ssh_client_dependency_missing",
            'status:"confirmation_required"',
            "prior, generic, inferred, or Assistant-authored consent is invalid",
            "one SourceId-only",
            "Do not call `connection_status`, `diagnose_ssh_connection`, or `wait_source` around it",
            "do not replay the aggregate or reinstall the client",
            "The normal aggregate already owns this operation",
        ],
        "tests/test_registry_ops.py": [
            "test_connection_save_rejects_args_file_outside_trusted_dir",
            "test_connection_save_rejects_untrusted_filename_without_deleting",
            "test_connection_save_blocks_when_one_time_file_cannot_be_deleted",
            "test_windows_rejects_ssh_before_credential_storage",
            "test_macos_allows_automatic_ssh_to_linux_source",
            "test_windows_source_rejects_ssh_before_credential_storage",
            "test_windows_source_status_routes_manual_without_opening_credential_store",
            "test_isolated_python_can_import_sibling_credential_store",
            "test_registry_args_file_accepts_utf8_bom",
            "test_redacted_password_without_saved_credential_is_rejected",
            'password="***"',
            "test_connection_save_normalizes_output_shaped_connection",
            "test_nested_inline_password_is_rejected",
            "test_connection_save_rejects_password_in_command_line_json",
            "test_replace_intent_requires_real_password_and_preserves_existing",
            "test_replace_rolls_back_new_credential_when_registry_save_fails",
            "test_connection_delete_credential_requires_explicit_confirmation",
            "Updated@Password!",
            "stat.S_IMODE(args_file.stat().st_mode), 0o600",
        ],
        "tests/test_smc_ops.py": [
            "test_configure_credentials_consumes_trusted_one_time_args_file",
            "test_configure_credentials_rejects_args_file_outside_trusted_dir",
            "test_configure_credentials_cli_rejects_inline_json",
            "test_configure_credentials_accepts_default_openclaw_workspace",
            "test_cli_log_arguments_are_redacted",
            'self.assertEqual(redacted["password"], "***")',
            "test_windows_saved_ssh_is_rejected_before_password_decryption",
            "test_windows_direct_ssh_import_is_rejected_before_credentials",
            "test_macos_direct_ssh_to_linux_source_is_allowed",
            "test_windows_source_direct_ssh_is_rejected_before_credentials",
            "test_windows_source_saved_ssh_is_rejected_before_password_decryption",
            "test_direct_windows_source_command_is_rejected",
            "test_direct_windows_source_diagnosis_routes_code_owned_boundary",
            "test_smc_args_file_accepts_utf8_bom",
            "test_ssh_failure_is_not_reported_as_zero_value_success",
            "test_sshpass_auth_failure_is_classified_when_returncode_is_five",
            "test_missing_sshpass_does_not_suggest_raw_install_command",
            "test_cli_exits_zero_when_command_returns_structured_business_error",
            "test_empty_outputs_are_rejected_as_incomplete",
            "test_ssh_subprocess_timeout_is_classified",
            "test_refused_is_classified_before_authentication",
            "test_permission_denied_is_authentication_failure",
            "test_timeout_and_network_failures_are_distinct",
            "test_run_remote_cmd_nonzero_is_not_reported_as_success",
            "test_diagnose_connection_expansion_does_not_inject_mode",
            "test_failure_message_is_code_owned_and_escapes_fields",
            "test_retry_exhausted_routes_to_manual_import",
            "test_windows_source_returns_code_owned_unsupported_message_without_probe",
            "test_configure_credentials_reports_verified_permission_state",
            "test_configure_credentials_does_not_claim_permission_after_chmod_failure",
            "test_detect_credentials_reports_invalid_without_false_success",
            "test_get_roa_client_rejects_invalid_config_early",
            "test_source_import_requires_new_explicit_confirmation",
        ],
        "scripts/cli_args.py": [
            'decode("utf-8-sig")',
            "def _read_and_consume_registry_args_file(",
            "def _read_and_consume_connection_args_file(",
            "SMC_CONNECTION_ARGS_DIR",
            "_CONNECTION_ARGS_FILE_PATTERN",
            "O_NOFOLLOW",
            "st_nlink != 1",
            "无法删除一次性 connection_save 参数文件",
            "def _read_and_consume_operation_args_file(",
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            missing.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")

    smc_ops_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    for unsafe_guidance in ("apt install sshpass", "yum install sshpass"):
        if unsafe_guidance in smc_ops_text:
            missing.append(
                f"smc_ops.py 仍返回裸依赖安装提示 {unsafe_guidance!r}，"
                "必须改为 ssh_client_dependency_missing 固定指导"
            )

    if missing:
        _fail(checks, "connection_credentials.contract", "; ".join(missing))
    else:
        _ok(
            checks,
            "connection_credentials.contract",
            "连接方式、直接参数、connection_id 与固定输出已形成闭环",
        )


def check_job_mode_contract(checks: List[dict]) -> None:
    """One decision table must govern fail-safe mode selection and transitions."""
    required = {
        "SKILL.md": [
            "Map explicit intent through the decision table in [Stage 3 §3.0]",
            "Omission safely selects `only_test`",
            "an ordinary request to migrate never selects `auto_running`",
            "dedicated exact authorization",
            "Retain these phrases only as Stage 3 intent evidence",
            "Never call `start_job` for an `auto_running` job",
            "A bare `Running` or `Ready` status is not sufficient",
        ],
        "references/commands/create_job.md": [
            "Do not pass `target_type`",
            "Omitted `test_run` resolves to `only_test`",
        ],
        "scripts/smc_ops.py": [
            "def _resolve_test_run_mode(",
            "def _formal_migration_authorization(",
            '"authorized_after_test_pass"',
            "FORMAL_MIGRATION_AUTHORIZATION_REQUIRED",
            'test_run: str = "only_test"',
            "test_run 仅支持 only_test 或 auto_running",
            'target_type: str = "Image"',
            'if target_type != "Image"',
            "禁止 TargetInstance / ContainerImage",
            "def _normalize_cli_args(",
            "create_job 参数冲突",
            "def _derive_workflow_progress(",
            '"test_run_completed": False',
            'result["WorkflowProgress"] = registry_bridge._derive_workflow_progress(',
            '"phase": "running_unknown"',
        ],
        "scripts/cost_confirmation.py": [
            "FORMAL_MIGRATION_AUTHORIZATION_MISMATCH",
            "confirm cost and authorize automatic formal migration after test run",
        ],
        "scripts/registry_ops.py": [
            '"formal_migration_authorization"',
            '"authorized_after_test_pass"',
            "FORMAL_MIGRATION_AUTHORIZATION_REQUIRED",
        ],
        "references/workflows/stage-3-test-run.md": [
            "single authority",
            "Generic migration intent",
            "Large data volume alone never selects it",
            "Intent or risk classification is ambiguous",
            "confirm cost and authorize automatic formal migration after test run",
            "Never call `start_job` for an `auto_running` job",
            "Do not pass `target_type`",
            "do **not** retry `create_job`",
            "`TestRunning` always returns `phase:\"test_running\"`",
        ],
        "references/workflows/stage-4-migration.md": [
            "This stage is never entered when the [Stage 3 §3.0 decision table]",
            "Stage 3 §3.0 decision table explicitly selected `auto_running`",
            "do not retry `start_job`",
        ],
        "references/workflows/import-source.md": [
            "Return to Guided Migration Stage 2",
            "Stage 3 later owns the single mode decision",
            "Do not infer `auto_running` merely because import succeeded",
        ],
        "references/workflows/shrink-scenario.md": [
            "Never wrap them in `target_disk_size`",
            '"test_run": "only_test"',
            "Shrink never qualifies for `auto_running`",
        ],
        "tests/test_smc_ops.py": [
            "test_create_job_rejects_auto_running_without_registry_gate",
            "test_auto_running_requires_specific_cost_authorization",
            "test_create_job_rejects_unknown_test_run_before_api_calls",
            "test_legacy_test_only_forces_only_test_mode",
            "test_create_job_flattens_target_disk_size_wrapper",
            "test_create_job_rejects_conflicting_target_disk_size_wrapper",
            "test_query_test_running_keeps_test_stage_in_progress",
            "test_query_running_marks_test_passed_and_formal_started",
            "test_query_running_without_business_evidence_does_not_advance_registry",
            "test_test_succeed_does_not_claim_formal_migration_started",
        ],
        "references/workflows/stage-5-monitoring.md": [
            "`monitor_tick.message` is the only scheduled user-output authority",
            "Do not interpret SMC statuses",
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")

    combined = "\n".join(
        read_contract_source(ROOT / rel)
        for rel in (
            "SKILL.md",
            "scripts/smc_ops.py",
            "references/workflows/import-source.md",
            "references/workflows/stage-3-test-run.md",
            "references/workflows/stage-4-migration.md",
        )
    )
    if "skip test run" in combined:
        missing.append("快速迁移内容仍包含 skip test run")
    forbidden_defaults = (
        'defaults to `"auto_running"`',
        'default `auto_running`',
        '默认"auto_running"',
        '默认 "auto_running"',
    )
    for phrase in forbidden_defaults:
        if phrase in combined:
            missing.append(f"模式文档或代码仍将 auto_running 声明为默认值: {phrase}")

    if missing:
        _fail(checks, "job_mode.contract", "; ".join(missing))
    else:
        _ok(
            checks,
            "job_mode.contract",
            "单一决策表、only_test 安全默认值、auto_running 硬门禁与状态转换已形成闭环",
        )


def check_single_guided_migration_contract(checks: List[dict]) -> None:
    """All migration intent must route to one Guided Migration mainline."""
    problems: List[str] = []
    skill_path = ROOT / "SKILL.md"
    import_path = ROOT / "references" / "workflows" / "import-source.md"
    shrink_path = ROOT / "references" / "workflows" / "shrink-scenario.md"
    stage3_path = ROOT / "references" / "workflows" / "stage-3-test-run.md"
    stage1_path = ROOT / "references" / "workflows" / "stage-1-intent.md"
    removed_path = ROOT / "references" / "workflows" / "one-click-migration.md"

    if removed_path.exists():
        problems.append("references/workflows/one-click-migration.md 必须删除")

    skill_text = read_contract_source(skill_path)
    required_skill = (
        "# SMC Migration Assistant",
        "**One migration mainline**",
        "Every new migration intent enters Guided Migration at Stage 1",
        "→ Guided Migration Stage 1",
        "return to Guided Migration Stage 2",
        "do not select another workflow or authorize `auto_running`",
        "**Silent orchestration boundary**",
        "Non-terminal `read` / `exec` / `cron` steps emit no Assistant text",
        "Stage 1 never asks readiness/continue",
        "show `WorkflowProgress` only in required fixed outputs",
    )
    for needle in required_skill:
        if needle not in skill_text:
            problems.append(f"SKILL.md 缺少唯一主线路由: {needle}")

    stage1_text = read_contract_source(stage1_path)
    for needle in (
        "## Model-owned input mapping",
        "Do not ask again for a fact already present",
        "## User visibility contract",
        "Non-terminal launcher results produce no Assistant narration",
        "continue in the same turn",
        "The first visible response must be a code-owned",
        "missing-input",
    ):
        if needle not in stage1_text:
            problems.append(f"Stage 1 缺少静默编排契约: {needle}")
    for obsolete in ("Intent confirmation template", "Environment result template"):
        if obsolete in stage1_text:
            problems.append(f"Stage 1 仍保留正常路径冗余输出: {obsolete}")
    if "Select one progress line" in stage1_text:
        problems.append("Stage 1 正常路径仍要求输出独立进度行")

    main_headings = re.findall(
        r"^## Workflow: .+?\(Main Workflow\)$",
        skill_text,
        flags=re.MULTILINE,
    )
    if main_headings != ["## Workflow: Guided Migration (Main Workflow)"]:
        problems.append(
            "SKILL.md 必须且只能声明 Guided Migration 为 Main Workflow，当前为: "
            + ", ".join(main_headings)
        )

    runtime_content = [
        skill_path,
        *sorted((ROOT / "references").rglob("*.md")),
        ROOT / "scripts" / "smc_ops.py",
    ]
    forbidden_phrases = (
        "One-Click Migration Assistant",
        "Workflow: One-Click Migration",
        "进入 One-Click 流程",
        "One-Click Migration flow",
        "fast track workflow",
        "manual one-click script workflow",
        "unified one-click script",
        "Unified One-Click Script",
        "一键导入脚本",
        "一键脚本",
    )
    for path in runtime_content:
        text = read_contract_source(path)
        for phrase in forbidden_phrases:
            if phrase in text:
                problems.append(f"{path.relative_to(ROOT)}: 仍包含废弃独立流程文案 {phrase}")
        for line_no, line in enumerate(text.splitlines(), start=1):
            lower = line.lower()
            if "one-click migration" in lower:
                allowed = path == skill_path and (
                    "Trigger phrases" in line or "→ Guided Migration Stage 1" in line
                )
                if not allowed:
                    problems.append(
                        f"{path.relative_to(ROOT)}:{line_no}: one-click migration "
                        "只允许作为 SKILL.md 兼容触发词"
                    )
            if "一键迁移" in line:
                allowed = (
                    path == skill_path
                    and (
                        "**One migration mainline**" in line
                        or "Trigger phrases" in line
                        or line.lstrip().startswith("兼容触发词：")
                        or "→ Guided Migration Stage 1" in line
                    )
                ) or (
                    path == stage3_path and "Compatibility wording" in line
                )
                if not allowed:
                    problems.append(
                        f"{path.relative_to(ROOT)}:{line_no}: 一键迁移只允许作为兼容意图证据"
                    )

    import_text = read_contract_source(import_path)
    if import_text.count("Return to Guided Migration Stage 2") != 2:
        problems.append("Import Source 的本机/远程结束点必须都返回 Guided Migration Stage 2")
    for forbidden in ("create_job", "start_job"):
        if forbidden in import_text:
            problems.append(f"Import Source 不得复制后续主线命令: {forbidden}")
    for needle in (
        "manual import script workflow",
        "unified import script",
        "Local and remote import have the same endpoint: Guided Migration Stage 2",
    ):
        if needle not in import_text:
            problems.append(f"Import Source 缺少归并契约: {needle}")

    shrink_text = read_contract_source(shrink_path)
    for forbidden in (
        "create_job",
        "start_job",
        "**Step 3",
        "**Step 4",
        "**Step 5",
        "**Step 6",
        "**Step 7",
        "Stage 5",
        "Stage 7",
        "`Finished`",
    ):
        if forbidden in shrink_text:
            problems.append(f"Shrink 支线仍复制主线后续流程: {forbidden}")
    for needle in (
        "This bounded subflow runs inside Stage 2",
        '"test_run": "only_test"',
        "Shrink never qualifies for `auto_running`",
        "This file ends at the Stage 2/3 boundary",
    ):
        if needle not in shrink_text:
            problems.append(f"Shrink 支线缺少归并契约: {needle}")

    test_path = ROOT / "tests" / "test_workflow_simplification_contract.py"
    if not test_path.exists():
        problems.append("缺少 tests/test_workflow_simplification_contract.py")
    else:
        test_text = read_contract_source(test_path)
        for needle in (
            "test_one_click_workflow_removed_but_compatible_intent_remains",
            "test_import_returns_to_stage_two",
            "test_scope_review_does_not_duplicate_import_confirmation",
            "test_complete_stage_one_reaches_first_required_gate_without_chatter",
            "test_shrink_subflow_does_not_copy_mainline",
        ):
            if needle not in test_text:
                problems.append(f"工作流简化测试缺少 {needle}")

    if problems:
        _fail(checks, "single_guided_migration.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "single_guided_migration.contract",
            "One-Click 独立流程已移除，兼容意图、导入和缩容均收敛到七阶段主线",
        )


def check_generic_agent_bounded_orchestration_contract(checks: List[dict]) -> None:
    """Aggregate Stage 1-2 work without replacing Registry or Stage 3-7."""
    required = {
        "scripts/smc_ops.py": [
            "def inspect_migration_context(",
            "def resume_migration_record(",
            '"resume_migration_record.message"',
            'source_os_type: str = ""',
            'platform_field = "source_os_type" if recheck_manual else "os_type"',
            'required_inputs.append(platform_field)',
            'detect_platform() if source_access != "manual" else {}',
            '"authority": "manual_import_pending"',
            '"manual_context_id": f"manual-{uuid.uuid4().hex}"',
            "def initialize_migration_context(",
            '"fields": ["manual_source_id"]',
            "def prepare_migration_plan(",
            "registry_service.registry_checkpoint(",
            "_source_import_confirmation_result(",
            "import_local_source(**import_args)",
            "import_source_via_ssh(**import_args)",
            "def _connection_target_runtime_args(",
            "def _diagnose_saved_ssh_connection(",
            'completed_operations.append("diagnose_ssh_connection")',
            'completed_operations.append("wait_source:ssh_retry")',
            '"reason_code": "REMOTE_SOURCE_ID_RETRY_EXHAUSTED"',
            "analyze_source(**analysis_args)",
            "estimate = migration_costs.estimate_cost(",
            'confirmation_purpose="create_job"',
            "def _resolved_prepare_plan_creation_parameters(",
            "def _prepare_plan_cost_confirmation_next_step(",
            "def create_job_from_confirmed_plan(",
            "return create_job(**arguments)",
            "def _prepare_formal_start_confirmation_next_step(",
            "def start_job_from_confirmed_plan(",
            "return start_job(**arguments)",
            "recoverable_invalidated_formal_context",
            "authoritative = [",
            "The current reply cannot authorize a missing or invalidated estimate",
            'result["resolved_creation_parameters"]',
            "def _prepare_plan_source_confirmation_next_step(",
            '"confirmation_text": "exact_latest_user_message"',
            "def _prepare_plan_replay_arguments(",
            "def _resolve_guided_monitoring_mode(",
            'resolved = "scheduler" if identity_verified else "manual_query"',
            "def _attach_manual_monitor_handoff_contract(",
            '"query_command": "query_workflow_progress"',
        ],
        "scripts/command_registry.py": [
            'parameter("source_access", "local|ssh|manual", required=True)',
            'parameter("source_os_type", "linux|windows")',
            'parameter("manual_context_id", "manual-context-id")',
            'parameter("manual_reason", "windows_agent|windows_source")',
            "Registry concurrency is code-owned",
            "Never invent or calculate expected_registry_revision",
            'parameter("selected_registry_record_id", "registry-record-id")',
            'parameter("expected_registry_revision", "code-owned-sha256")',
            '"resume_migration_record"',
            "Every result is terminal for the current assistant turn",
            "Never rerun inspection from the short choice reply",
            '"prepare_migration_plan"',
            '"create_job_from_confirmed_plan"',
            '"start_job_from_confirmed_plan"',
            'confirmation="code_owned_boundaries"',
            'parameter("monitoring_mode", "auto|scheduler|manual_query")',
            "same Registry seven-stage authority",
            "one incomplete shadow record",
            "this same command performs one bounded mainline reconciliation",
            "reuse the exact same id previously passed to connection_save",
            "Persist the target region only as region_id",
            "next_step.continuations.confirmed.next_step",
            "add only the exact latest user message",
            "atomic fallback",
            "post_cleanup_next_step",
        ],
        "scripts/registry_ops.py": [
            'source_access not in {"local", "ssh", "manual"}',
            'expected_registry_revision: str = ""',
            '"UNFINISHED_REGISTRY_SELECTION_REQUIRED"',
            '"UNFINISHED_REGISTRY_SELECTION_CHANGED"',
            '"manual_context_id": manual_context_id',
            '"script_os_type": os_type',
            'if os_type and source_access != "manual"',
        ],
        "SKILL.md": [
            "Bounded Stage 1–2 orchestration",
            "SSH identity recovery is code-owned",
            "They never replace Stage 3–7",
            "Never rerun inspection from the short choice reply",
            "Registry choices never add `confirmation_text`",
            "Generic monitoring capability",
            "Scheduler availability never authorizes or blocks",
            "formal-start continuations require no Read or Write",
            "the current reply never authorizes a new estimate",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "This command is a bounded facade, not a new workflow",
            "Registry `resume_stage` remains the only resume authority",
            "Stage 3–7 always use the original workflow",
            "Atomic fallback and equivalence",
            "resolved_creation_parameters",
            "next_step.continuations.confirmed.next_step",
            "exact latest user message",
        ],
        "references/workflows/import-source.md": [
            "one SourceId-only",
            "Do not call `connection_status`, `diagnose_ssh_connection`, or `wait_source` around it",
            "do not replay the aggregate or reinstall the client",
            "The normal aggregate already owns this operation",
        ],
        "references/workflows/migration-registry.md": [
            "at most one SourceId-only retry",
            "do not call those atomic commands around it",
        ],
        "references/workflows/stage-1-intent.md": [
            "do not generate a Registry ID",
            "atomically creates or",
            "matching `next_step.continuations` entry",
            "must not create a second",
            "original stage checkpoint",
        ],
        "references/workflows/stage-3-test-run.md": [
            "prepare_migration_plan.next_step.continuations.confirmed.next_step",
            "create_job_from_confirmed_plan",
            "Do not Read this workflow or a command card",
            "Omitted `monitoring_mode` defaults to `auto`",
            "otherwise selects",
            "create_job.MonitorPlan",
            "Do not infer or supply a runtime brand",
        ],
        "references/workflows/stage-4-migration.md": [
            "post_cleanup_next_step.continuations.confirmed.next_step",
            "start_job_from_confirmed_plan",
            "Do not Read this workflow or a command card",
            "Omit `monitoring_mode`",
            "otherwise selects `manual_query`",
            "start_job.MonitorPlan",
            "The current confirmation is never reused",
        ],
        "references/workflows/stage-5-monitoring.md": [
            'MonitorPlan.status:"manual_query"',
            "verified SMCClaw/OpenClaw-compatible identity",
            "atomic `apply_smc_monitor` path",
            'including `status:"success"`',
            "never pass `cron_job_base` as `monitorPlan`",
            "call `query_workflow_progress` once",
        ],
        "tests/test_command_registry.py": [
            "test_guided_job_examples_leave_monitor_selection_to_host_auto",
            "test_registry_upsert_exposes_guided_initialization_fields",
            "test_prepare_plan_confirmation_uses_returned_continuation",
            "test_confirmed_plan_facade_has_only_context_confirmation_and_monitor_inputs",
            "test_formal_start_facade_has_only_context_confirmation_and_monitor_inputs",
        ],
        "tests/test_prepare_migration_plan.py": [
            "class PrepareMigrationPlanTests",
            "class GenericMonitoringModeTests",
            "leaked_continuation_field",
            '"exact_latest_user_message"',
            "test_manual_path_returns_script_boundary_without_guessing_source",
            "test_manual_source_id_resumes_without_repeating_install_confirmation",
            "test_manual_source_id_single_aggregate_call_reaches_cost_boundary",
            "test_ssh_path_uses_bound_import_wait_and_analysis_operations",
            "test_ssh_source_id_read_failure_is_diagnosed_and_retried_in_code",
            "test_ssh_source_id_retry_exhaustion_returns_fixed_manual_route",
            "test_ssh_source_id_diagnosis_failure_returns_its_non_command_boundary",
            "test_atomic_fallback_does_not_synthesize_bounded_disk_indexes",
            "test_confirmed_plan_facade_reconstructs_one_atomic_create_job_call",
            "test_formal_start_facade_reconstructs_one_atomic_start_job_call",
            "test_create_job_manual_query_mode_does_not_require_scheduler_identity",
            "test_start_job_manual_query_mode_does_not_require_scheduler_identity",
            "test_self_reported_smcclaw_without_host_marker_uses_manual_query",
            "test_auto_detects_host_verified_scheduler_without_model_identity",
            "test_invalid_registry_state_is_not_reported_as_successful_resume",
        ],
        "tests/test_manual_import_entry.py": [
            "test_legacy_manual_record_requires_explicit_resume_even_on_same_platform",
            "test_late_region_with_old_record_asks_before_initialization",
            "test_windows_agent_keeps_language_without_forwarding_first_request",
            "test_multiple_records_and_missing_intent_do_not_echo_request",
            "test_source_known_before_access",
            "test_windows_discovered_after_ssh_keeps_start_new_without_saving_host",
        ],
        "tests/test_smc_ops.py": [
            "test_inspect_manual_context_avoids_local_source_probes",
            "test_inspect_manual_context_collects_only_missing_script_platform",
            "test_manual_missing_information_continuation_initializes_in_one_call",
            "test_initialize_manual_context_returns_source_id_bound_continuation",
            "test_initialize_manual_context_does_not_persist_when_script_fails",
            "test_read_remote_last_source_id_returns_only_valid_id",
            'self.assertNotIn("connection_record_id", run.call_args.kwargs)',
            "test_cli_confirmed_plan_facade_accepts_minimal_inline_confirmation",
            "test_cli_formal_start_facade_accepts_minimal_inline_confirmation",
            "test_create_job_default_auto_uses_host_verified_scheduler",
            "test_start_job_default_auto_uses_host_verified_scheduler",
            "test_formal_estimate_recovers_strict_invalidated_start_context",
            "test_monitor_registry_ignores_one_incomplete_shadow_record",
            "test_monitor_registry_still_rejects_two_authoritative_records",
            "test_confirmed_plan_refreshes_invalid_plan_in_one_command",
        ],
        "tests/test_registry_ops.py": [
            "test_initialize_manual_migration_record_has_no_source_facts_before_import",
            "test_initialize_migration_record_owns_revision_when_omitted",
            "test_initialize_without_revision_preserves_new_registry_choice",
        ],
        "references/development/migration-registry-schema.md": [
            '"script_os_type":"linux"',
            "not authoritative source OS",
            "has no source identity or machine facts",
        ],
        "tests/validate_performance_trajectory.py": [
            "EXPECTED_STAGE1_MANUAL_CONTINUATION_SEQUENCE",
            "def validate_stage1_manual_continuation(",
            "STAGE1_MANUAL_CONTINUATION_SEQUENCE_MISMATCH",
            "STAGE1_MANUAL_CONTINUATION_ARGUMENTS_MISMATCH",
            "EXPECTED_RESUME_EXISTING_RECORD_SEQUENCE",
            "def validate_resume_existing_record(",
            "RESUME_EXISTING_RECORD_SEQUENCE_MISMATCH",
            "RESUME_EXISTING_RECORD_ARGUMENTS_MISMATCH",
            "EXPECTED_STAGE2_SOURCE_CONFIRMATION_SEQUENCE",
            "def validate_stage2_source_confirmation(",
            "STAGE2_SOURCE_CONFIRMATION_SEQUENCE_MISMATCH",
            "EXPECTED_STAGE3_COST_CONFIRMATION_SEQUENCE",
            "def validate_stage3_cost_confirmation(",
            "STAGE3_COST_CONFIRMATION_SEQUENCE_MISMATCH",
            "EXPECTED_STAGE4_FORMAL_CONFIRMATION_SEQUENCE",
            "def validate_stage4_formal_confirmation(",
            "STAGE4_FORMAL_CONFIRMATION_SEQUENCE_MISMATCH",
        ],
        "tests/test_performance_trajectory_contract.py": [
            "class Stage1ManualContinuationTrajectoryTests",
            "test_exact_manual_missing_information_continuation_passes",
            "test_manual_continuation_rejects_reads_and_extra_tools",
            "test_manual_continuation_rejects_model_owned_revision_and_alias",
            "class ResumeExistingRecordTrajectoryTests",
            "test_exact_record_resume_uses_two_wrapper_calls",
            "test_record_resume_rejects_reads_and_extra_tools",
            "test_record_resume_rejects_approval_and_extra_arguments",
            "class Stage2SourceConfirmationTrajectoryTests",
            "test_confirmation_uses_one_aggregate_exec_without_reads",
            "test_atomic_import_and_intermediate_read_are_rejected",
            "class Stage3CostConfirmationTrajectoryTests",
            "test_cost_confirmation_uses_one_facade_exec_and_one_cron_call",
            "class Stage4FormalConfirmationTrajectoryTests",
            "test_formal_confirmation_uses_one_facade_exec_and_one_cron_call",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少通用聚合契约 {needle}")

    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    for rel in (
        "scripts/command_registry.py",
        "references/commands/import_local_source.md",
        "references/commands/import_source_via_ssh.md",
    ):
        text = read_contract_source(ROOT / rel)
        if "call `prepare_source_import` first" in text:
            problems.append(
                f"{rel}: 正常聚合续调禁止回退为 prepare_source_import + 原子导入"
            )
    for rel in (
        "scripts/command_registry.py",
        "references/commands/create_job.md",
        "references/commands/start_job.md",
        "references/workflows/stage-3-test-run.md",
        "references/workflows/stage-4-migration.md",
    ):
        text = read_contract_source(ROOT / rel)
        if '"monitoring_mode":"manual_query"' in text:
            problems.append(
                f"{rel}: 正常 Guided Migration 示例禁止写死 manual_query"
            )
    terminal_helper = smc_text.split(
        "def _prepare_plan_terminal_result(", 1
    )[-1].split("def _render_prepare_plan_missing_information(", 1)[0]
    for forbidden in (
        '"operation_id"',
        '"post_confirmation_operation"',
        '"required_confirmation_phrase"',
    ):
        if forbidden in terminal_helper:
            problems.append(
                "prepare_migration_plan 确认结果禁止暴露后续执行线索 " + forbidden
            )
    try:
        aggregate_body = smc_text.split("def prepare_migration_plan(", 1)[1].split(
            "# ---------------------------------------------------------------------------\n# CLI 入口",
            1,
        )[0]
        if "guided_operation" in aggregate_body:
            problems.append("prepare_migration_plan 禁止持久化第二套 guided_operation 状态")
        if "create_job(" in aggregate_body or "start_job(" in aggregate_body:
            problems.append("prepare_migration_plan 禁止跨越费用门禁创建或启动任务")
    except IndexError:
        problems.append("无法定位 prepare_migration_plan 有界实现")

    if problems:
        _fail(checks, "generic_agent_bounded_orchestration.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "generic_agent_bounded_orchestration.contract",
            "Stage 1-2 聚合复用原子操作与 Registry，Stage 3-7 保持原主线，调度器能力已与迁移授权解耦",
        )


def check_terminal_delivery_order_contract(checks: List[dict]) -> None:
    """Check both scheduler cleanup orders and the independent user receipt."""
    problems: List[str] = []
    paths = {
        "stage5": ROOT / "references" / "workflows" / "stage-5-monitoring.md",
        "cron": ROOT / "references" / "workflows" / "cron-session-delivery.md",
        "claw": ROOT / "references" / "workflows" / "claw-cron-templates.md",
        "registry": ROOT / "references" / "workflows" / "migration-registry.md",
        "stage7": ROOT / "references" / "workflows" / "stage-7-report.md",
    }
    texts = {
        name: read_contract_source(path)
        for name, path in paths.items()
    }

    stage5_terminal = texts["stage5"].split(
        "For `finished_report_ready`",
        1,
    )[-1]
    stage5_positions = [
        stage5_terminal.find("prepare_completion_report"),
        stage5_terminal.find("report_delivery_pending"),
        stage5_terminal.find("Cleanup must occur before"),
        stage5_terminal.find("rendering that message"),
        stage5_terminal.find("later explicit receipt"),
    ]
    if (
        any(position < 0 for position in stage5_positions)
        or stage5_positions != sorted(stage5_positions)
    ):
        problems.append(
            "Stage 5 必须按 code prepare → pending → persisted-ID cleanup → render → receipt 排序"
        )

    for name, marker in (
        ("claw", "deferred_bound_transcript.cron_job_base"),
        ("stage5", "matching scheduler delivery receipt"),
        ("stage7", "deferred scheduled result"),
    ):
        if marker not in texts[name]:
            problems.append(f"{name} 缺少已投递后清理的定时任务契约")

    for name in ("cron", "claw"):
        adapter_text = texts[name]
        cleanup = adapter_text.find("remove the current task by its persisted current-task ID")
        render = adapter_text.find("returning `message`")
        if cleanup < 0 or render < 0 or cleanup > render:
            problems.append(
                f"{paths[name].relative_to(ROOT)} 必须先按当前持久化 ID 清理再输出 message"
            )
        for forbidden in (
            "query_test_run_reports",
            "registry_checkpoint",
            "Finished",
            "InError",
        ):
            if forbidden in adapter_text:
                problems.append(
                    f"{paths[name].relative_to(ROOT)} 不得复制终态业务逻辑: {forbidden}"
                )

    registry_rule = re.sub(r"\s+", " ", texts["registry"])
    registry_positions = [
        registry_rule.find("prepare_completion_report"),
        registry_rule.find(
            "Remove the current monitor by its persisted current-task ID"
        ),
        registry_rule.find("Render returned `message`"),
    ]
    if (
        any(position < 0 for position in registry_positions)
        or registry_positions != sorted(registry_positions)
    ):
        problems.append(
            "Migration Registry 必须按 prepare → persisted-ID cleanup → render 排序"
        )

    stage7_positions = [
        texts["stage7"].find("Call `prepare_completion_report`"),
        texts["stage7"].find(
            "Remove the current monitor by its persisted current-task ID"
        ),
        texts["stage7"].find("Render exactly `message`"),
    ]
    if (
        any(position < 0 for position in stage7_positions)
        or stage7_positions != sorted(stage7_positions)
    ):
        problems.append("Stage 7 必须按 prepare → persisted-ID cleanup → render 排序")

    for marker in (
        "Read this workflow only when Registry has `resume_stage:7`",
        "collect_delivered_report_messages",
        "attach_report",
        '`next_action:"finished_report_ready"`',
        '`stage_state:"completed"`, and `resume_stage:null` forbids this read',
    ):
        if marker not in texts["stage7"]:
            problems.append(f"Stage 7 缺少精确读取门禁: {marker}")

    skill_text = read_contract_source(ROOT / "SKILL.md")
    if (
        'Read only for `resume_stage:7` or `next_action:"finished_report_ready"`'
        not in skill_text
    ):
        problems.append("SKILL.md Stage 7 路由缺少精确读取门禁")

    smc_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    terminal_start = smc_text.find(
        'if status == "Finished":',
        smc_text.find("def _monitor_tick_once("),
    )
    terminal_end = smc_text.find(
        'if status in {"InError", "TestNotPass", "Expired"}:',
        terminal_start,
    )
    terminal_block = smc_text[terminal_start:terminal_end]
    code_positions = [
        terminal_block.find("prepare_completion_report("),
        terminal_block.find('message=str(prepared.get("message", ""))'),
    ]
    if (
        terminal_start < 0
        or terminal_end < 0
        or any(position < 0 for position in code_positions)
        or code_positions != sorted(code_positions)
    ):
        problems.append("monitor_tick Finished 分支必须只准备一次报告后生成固定 message")
    if "query_test_run_reports(" in terminal_block or "registry_checkpoint(" in terminal_block:
        problems.append("monitor_tick Finished 分支不得重复查询报告或单独写 checkpoint")

    tests_text = read_contract_source(ROOT / "tests" / "test_monitor_tick_contract.py")
    if "test_finished_calls_completion_preparation_once" not in tests_text:
        problems.append("缺少 Finished 仅准备一次完成报告的行为测试")

    if problems:
        _fail(checks, "terminal_delivery_order.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "terminal_delivery_order.contract",
            "监控按计划清理，延迟清理要求投递回执，归档仍要求用户确认",
        )


def check_phase_three_on_demand_contract(checks: List[dict]) -> None:
    """On-demand branches must stay bounded and out of the normal migration context."""
    problems: List[str] = []
    paths = {
        "troubleshooting": ROOT / "references" / "workflows" / "troubleshooting.md",
        "status": ROOT / "references" / "workflows" / "status-query.md",
        "stage6": ROOT / "references" / "workflows" / "stage-6-diagnosis.md",
        "client_logs": ROOT / "references" / "workflows" / "client-log-diagnosis.md",
        "post_verify": ROOT / "references" / "workflows" / "post-migration-verify.md",
        "post_cleanup": ROOT / "references" / "workflows" / "post-migration-cleanup.md",
    }
    texts: Dict[str, str] = {}
    for name, path in paths.items():
        if not path.exists():
            problems.append(f"{path.relative_to(ROOT)}: 文件不存在")
            continue
        texts[name] = read_contract_source(path)

    required = {
        "troubleshooting": [
            'next_route:"stage_6_diagnosis"',
            "Stage 6 alone decides",
        ],
        "status": [
            "one bounded task-list or exact-task query",
            "Never execute the returned route",
            'next_route:"stage_5_monitoring"',
        ],
        "stage6": [
            "Query the exact job once",
            "Resolve real cloud/report error codes",
            "invoke the canonical client-log diagnosis",
            "then resolve again",
            "unknown exact code",
            "never falls back",
            "persisted `return_stage`",
        ],
        "client_logs": [
            "## Evidence-insufficiency entry gate",
            "not a default error-stage read",
            "Load this entire file only when",
            "this workflow never advances or completes a migration stage itself",
        ],
        "post_verify": [
            "verify_target",
            "post_migration_cleanup",
            "Return exactly one `next_route`",
        ],
        "post_cleanup": [
            "owns its confirmation prompt and argument binding in code",
            "render its terminal `message` verbatim",
            "consumed one-shot args file",
            "Cleanup never changes the completed seven-stage migration checkpoint",
        ],
    }
    for name, needles in required.items():
        text = texts.get(name, "")
        for needle in needles:
            if needle not in text:
                problems.append(
                    f"{paths[name].relative_to(ROOT)}: 缺少按需分支契约 {needle}"
                )

    troubleshooting = texts.get("troubleshooting", "")
    if troubleshooting and len(troubleshooting.splitlines()) > 60:
        problems.append("troubleshooting.md 超过 60 行，不再是轻量 Stage 6 路由")
    for forbidden in (
        "<posix_smc_launcher>",
        "query_job",
        "query_test_run_reports",
        "diagnose_client_logs",
        "repair_source",
        "errors_general.md",
        "errors_server.md",
        "errors_os.md",
    ):
        if forbidden in troubleshooting:
            problems.append(f"troubleshooting.md 仍复制诊断实现: {forbidden}")

    status = texts.get("status", "")
    for forbidden in (
        "prepare_monitor_plan",
        "monitor_tick",
        "prepare_completion_report",
        "registry_checkpoint",
        "report_delivery_pending",
    ):
        if forbidden in status:
            problems.append(f"status-query.md 仍复制持续监控或终态实现: {forbidden}")

    post_verify = texts.get("post_verify", "")
    for forbidden in ("repair_source", "delete_job", "delete_source"):
        if forbidden in post_verify:
            problems.append(f"post-migration-verify.md 仍包含清理命令: {forbidden}")

    post_cleanup = texts.get("post_cleanup", "")
    for operation in ("repair_source", "delete_job", "delete_source"):
        if operation not in post_cleanup:
            problems.append(f"post-migration-cleanup.md 缺少受控清理操作: {operation}")

    stage6 = texts.get("stage6", "")
    evidence_order = [
        stage6.find("Query the exact job once"),
        stage6.find("Resolve real cloud/report error codes"),
        stage6.find("invoke the canonical client-log diagnosis"),
        stage6.find("then resolve again"),
    ]
    if (
        any(position < 0 for position in evidence_order)
        or evidence_order != sorted(evidence_order)
    ):
        problems.append("Stage 6 必须按 API → 精确码 Bundle → 条件日志 → 二次解析排序")

    for stage in range(1, 6):
        matches = sorted(
            (ROOT / "references" / "workflows").glob(f"stage-{stage}-*.md")
        )
        if len(matches) != 1:
            problems.append(f"Stage {stage} 主线文档数量不是 1")
            continue
        text = read_contract_source(matches[0])
        if "references/errors/" in text or re.search(
            r"errors_(?:general|server|os)\.md", text
        ):
            problems.append(
                f"{matches[0].relative_to(ROOT)}: 正常主线仍直接加载完整错误知识库"
            )

    test_path = ROOT / "tests" / "test_workflow_simplification_contract.py"
    if not test_path.exists():
        problems.append("缺少 tests/test_workflow_simplification_contract.py")
    else:
        test_text = read_contract_source(test_path)
        for needle in (
            "class PhaseThreeOnDemandBranchContractTests",
            "test_troubleshooting_is_only_a_stage_six_router",
            "test_status_query_is_one_shot_and_never_monitors",
            "test_client_logs_are_loaded_only_after_the_evidence_gate",
            "test_post_migration_verification_and_cleanup_are_separate",
            "test_stage_six_uses_verified_bundle_without_legacy_categories",
            "test_each_on_demand_branch_has_an_explicit_endpoint",
        ):
            if needle not in test_text:
                problems.append(f"Phase 3 工作流简化测试缺少 {needle}")

    if problems:
        _fail(checks, "phase_three_on_demand.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "phase_three_on_demand.contract",
            "诊断、日志、状态、验证、清理与错误知识库均按需加载并显式返回",
        )


def check_phase_four_progressive_command_contract(checks: List[dict]) -> None:
    """Command cards and runtime workflow context must remain small and non-duplicated."""
    problems: List[str] = []
    core_path = ROOT / "references" / "command-reference.md"
    card_dir = ROOT / "references" / "commands"
    workflow_dir = ROOT / "references" / "workflows"

    if not core_path.exists():
        problems.append("缺少 launcher 核心契约")
    else:
        core_lines = len(read_contract_source(core_path).splitlines())
        if core_lines > 50:
            problems.append(f"launcher 核心契约 {core_lines} 行 > 50 行")

    expected_cards = {
        f"{spec.name}.md"
        for kind in ("smc", "registry")
        for spec in get_commands(kind)
    }
    actual_cards = {
        path.name for path in card_dir.glob("*.md") if path.name != "README.md"
    }
    if actual_cards != expected_cards:
        problems.append(
            "命令卡集合与注册表不一致: "
            f"missing={sorted(expected_cards - actual_cards)}, "
            f"extra={sorted(actual_cards - expected_cards)}"
        )

    card_line_counts = {
        path.name: len(read_contract_source(path).splitlines())
        for path in card_dir.glob("*.md")
        if path.name != "README.md"
    }
    oversized_cards = {
        name: count
        for name, count in card_line_counts.items()
        if count > (40 if name == "prepare_migration_entry.md" else 20)
    }
    if oversized_cards:
        problems.append(f"单命令参数卡超过对应行数预算: {oversized_cards}")
    runtime_card_counts = {
        name: count
        for name, count in card_line_counts.items()
        if name != "prepare_migration_entry.md"
    }
    max_card_lines = max(runtime_card_counts.values(), default=20)

    for stage in range(1, 8):
        matches = sorted(workflow_dir.glob(f"stage-{stage}-*.md"))
        if len(matches) != 1:
            problems.append(f"Stage {stage} runtime card 数量不是 1")
            continue
        stage_lines = len(read_contract_source(matches[0]).splitlines())
        if stage_lines + max_card_lines > 120:
            problems.append(
                f"{matches[0].relative_to(ROOT)} + 单命令卡为 "
                f"{stage_lines + max_card_lines} 行 > 120 行"
            )

    headings: dict[str, list[str]] = {}
    invocations: dict[str, list[str]] = {}
    invocation_pattern = re.compile(
        r"<posix_(?:smc|registry)_launcher>\s+[a-z_]+"
    )
    for path in sorted(workflow_dir.glob("*.md")):
        for line_number, line in enumerate(
            read_contract_source(path).splitlines(),
            start=1,
        ):
            location = f"{path.name}:{line_number}"
            if line.startswith("## Workflow:"):
                headings.setdefault(line, []).append(location)
            if invocation_pattern.search(line):
                invocations.setdefault(line.strip(), []).append(location)
    duplicate_headings = {
        heading: locations
        for heading, locations in headings.items()
        if len(locations) > 1
    }
    duplicate_invocations = {
        invocation: locations
        for invocation, locations in invocations.items()
        if len(locations) > 1
    }
    if duplicate_headings:
        problems.append(f"重复 workflow 标题: {duplicate_headings}")
    if duplicate_invocations:
        problems.append(f"重复 launcher 示例: {duplicate_invocations}")

    registry_text = read_contract_source(ROOT / "scripts" / "registry_ops.py")
    try:
        event_map = registry_text.split("event_stage = {", 1)[1].split("}", 1)[0]
        event_positions = [
            event_map.index(event)
            for event in (
                '"test_running": 3',
                '"test_passed": 4',
                '"formal_started": 5',
                '"job_finished": 7',
            )
        ]
        if event_positions != sorted(event_positions):
            problems.append("workflow_event 状态顺序不是 Stage 3 → 4 → 5 → 7")
    except (IndexError, ValueError):
        problems.append("无法验证 registry_ops.py 的 workflow_event 状态顺序")

    deprecated = "references/workflows/one-click-migration.md"
    if (ROOT / deprecated).exists():
        problems.append(f"运行时仍存在已废弃 workflow: {deprecated}")
    required_packaging = {
        "tests/test_phase_four_contract.py": [
            "test_fixed_launcher_context_and_command_cards_stay_bounded",
            "test_each_runtime_stage_plus_one_exact_card_fits_120_lines",
            "test_handled_invocation_errors_have_bounded_recovery",
            "test_cross_document_status_order_is_monotonic",
            "test_workflow_titles_and_command_examples_are_not_duplicated",
        ],
    }
    for rel, needles in required_packaging.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 Phase 4 门禁 {needle}")

    if problems:
        _fail(checks, "phase_four_progressive_command.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "phase_four_progressive_command.contract",
            "组合入口卡、launcher 核心 50 行、运行时单命令卡、120 行阶段预算、状态顺序与打包排除均已固化",
        )


def check_performance_trajectory_contract(checks: List[dict]) -> None:
    """Execute behavior samples for performance-critical read/exec routes."""
    problems: List[str] = []
    validator_path = ROOT / "tests" / "validate_performance_trajectory.py"
    if not validator_path.exists():
        _fail(
            checks,
            "performance_trajectory.contract",
            "缺少 tests/validate_performance_trajectory.py",
        )
        return

    spec = importlib.util.spec_from_file_location(
        "validate_performance_trajectory",
        validator_path,
    )
    if spec is None or spec.loader is None:
        _fail(
            checks,
            "performance_trajectory.contract",
            "无法加载轨迹行为门禁",
        )
        return
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    expected_events = []
    for kind, target in module.EXPECTED_GUIDED_ENTRY_SEQUENCE:
        event = {"kind": kind, "target": target}
        if kind == "exec":
            expected_events.append(
                {
                    "kind": "write",
                    "target": "prepare_migration_entry_args_file",
                    "artifact_id": f"{target}-file",
                }
            )
            event.update(module.EXPECTED_ENTRY_EXEC_CONTRACTS[target])
            event["argument_equivalence_id"] = f"{target}-args"
        expected_events.append(event)
    guided_outcome = {
        "assistant_visible": True,
        "session_status": "completed",
        "unresolved_approval": False,
        "cloud_mutation_count": 0,
        "entry_route_kind": "ambiguous",
        "terminal_reply_contract": "registry_verbatim",
    }
    direct_stage1_sample = json.loads(
        read_contract_source(ROOT
            / "tests"
            / "fixtures"
            / "performance-trajectories"
            / "stage1-direct-local-contract-pass.json")
    )
    manual_continuation_sample = {
        "scenario": "stage1_manual_continuation",
        "events": [
            {
                "kind": "exec",
                "target": "initialize_migration_context",
                "launcher": "smc_wrapper",
                "transport": "inline_json",
                "argument_keys": [
                    "source_access",
                    "target_region_id",
                    "locked_language",
                    "manual_context_id",
                    "os_type",
                    "reason",
                ],
                "argument_equivalence_id": "manual-context-args-1",
                "approval_required": False,
                "outcome": "ok",
            }
        ],
        "turn_outcome": {
            "assistant_visible": True,
            "session_status": "completed",
            "unresolved_approval": False,
            "cloud_mutation_count": 0,
            "terminal_reply_contract": "registry_verbatim",
        },
    }
    stage3_confirmation_sample = json.loads(
        read_contract_source(ROOT
            / "tests"
            / "fixtures"
            / "performance-trajectories"
            / "stage3-cost-confirmation-contract-pass.json")
    )
    positive_samples = (
        {
            "scenario": "guided_entry",
            "events": expected_events,
            "turn_outcome": guided_outcome,
        },
        {"scenario": "generic_capability", "events": []},
        {
            "scenario": "stage_route",
            "events": [
                {
                    "kind": "read",
                    "target": "references/workflows/stage-7-report.md",
                }
            ],
            "registry": {"resume_stage": 7},
        },
        direct_stage1_sample,
        manual_continuation_sample,
        stage3_confirmation_sample,
    )
    for index, sample in enumerate(positive_samples):
        result = module.validate_contract(sample)
        if not result["ok"]:
            problems.append(f"正样例 {index} 被拒绝: {result['problems']}")

    index_read_events = list(expected_events)
    index_read_events.insert(
        2,
        {"kind": "read", "target": "references/commands/README.md"},
    )
    stage_seven_events = list(expected_events)
    stage_seven_events.insert(
        2,
        {"kind": "read", "target": "references/workflows/stage-7-report.md"},
    )
    entry_exec_index = next(
        index
        for index, event in enumerate(expected_events)
        if event["kind"] == "exec"
        and event["target"] == "prepare_migration_entry"
    )
    direct_python_events = [dict(event) for event in expected_events]
    direct_python_events[entry_exec_index]["launcher"] = "direct_python"
    help_events = [dict(event) for event in expected_events]
    help_events[entry_exec_index]["transport"] = "help_flag"
    wrong_parameter_events = [dict(event) for event in expected_events]
    wrong_parameter_events[entry_exec_index]["argument_keys"] = ["text"]
    approval_events = [dict(event) for event in expected_events]
    approval_events[entry_exec_index]["approval_required"] = True
    manual_model_owned_revision = json.loads(
        json.dumps(manual_continuation_sample)
    )
    manual_model_owned_revision["events"][0]["argument_keys"].extend(
        ["expected_registry_revision", "source_os_type"]
    )
    negative_samples = (
        {
            "scenario": "guided_entry",
            "events": index_read_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": stage_seven_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": direct_python_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": help_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": wrong_parameter_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": approval_events,
            "turn_outcome": guided_outcome,
        },
        {
            "scenario": "guided_entry",
            "events": expected_events,
            "turn_outcome": {
                **guided_outcome,
                "assistant_visible": False,
            },
        },
        {
            "scenario": "generic_capability",
            "events": [{"kind": "read", "target": "SKILL.md"}],
        },
        {
            "scenario": "stage_route",
            "events": [
                {
                    "kind": "read",
                    "target": "references/workflows/stage-7-report.md",
                }
            ],
            "registry": {
                "stage": 7,
                "stage_state": "completed",
                "resume_stage": None,
            },
        },
        manual_model_owned_revision,
    )
    for index, sample in enumerate(negative_samples):
        result = module.validate_contract(sample)
        if result["ok"]:
            problems.append(f"负样例 {index} 未被拦截")

    test_path = ROOT / "tests" / "test_performance_trajectory_contract.py"
    if not test_path.exists():
        problems.append("缺少 tests/test_performance_trajectory_contract.py")
    else:
        test_text = read_contract_source(test_path)
        for needle in (
            "test_direct_python_launcher_is_rejected",
            "test_help_transport_is_rejected",
            "test_wrong_entry_preflight_argument_key_is_rejected",
            "test_approval_and_tool_error_are_rejected",
            "test_visible_completed_read_only_turn_is_required",
            "test_registry_claim_without_entry_evidence_is_rejected",
            "test_successful_entry_preflight_cannot_repeat",
            "test_one_corrected_retry_after_handled_error_passes",
            "test_equivalent_retry_after_handled_error_is_rejected",
            "test_nonterminal_registry_routes_require_downstream_code_owned_reply",
            "test_choice_routes_require_registry_verbatim_reply",
            "test_terminal_route_forbids_stage_one_read_after_entry",
            "test_nonterminal_route_allows_stage_one_read_after_entry",
            "test_exact_manual_missing_information_continuation_passes",
            "test_manual_continuation_rejects_reads_and_extra_tools",
            "test_manual_continuation_rejects_model_owned_revision_and_alias",
        ):
            if needle not in test_text:
                problems.append(f"轨迹测试缺少 {needle}")

    smoke_path = ROOT / "tests" / "validate_performance_smoke.py"
    adapter_path = ROOT / "tests" / "normalize_smcclaw_trajectory.py"
    manifest_path = (
        ROOT
        / "tests"
        / "fixtures"
        / "performance-trajectories"
        / "manifest.json"
    )
    smoke_test_path = ROOT / "tests" / "test_performance_smoke_gate.py"
    if not smoke_path.exists():
        problems.append("缺少 tests/validate_performance_smoke.py")
    elif not manifest_path.exists():
        problems.append("缺少性能轨迹 smoke manifest")
    else:
        smoke_spec = importlib.util.spec_from_file_location(
            "validate_performance_smoke",
            smoke_path,
        )
        if smoke_spec is None or smoke_spec.loader is None:
            problems.append("无法加载性能轨迹 smoke 门禁")
        else:
            smoke_module = importlib.util.module_from_spec(smoke_spec)
            smoke_spec.loader.exec_module(smoke_module)
            for problem in smoke_module.validate_manifest(manifest_path):
                problems.append(f"性能轨迹 smoke 失败: {problem}")
    if not adapter_path.exists():
        problems.append("缺少 tests/normalize_smcclaw_trajectory.py")
    else:
        adapter_text = read_contract_source(adapter_path)
        for needle in (
            'TRACE_SCHEMA = "openclaw-trajectory"',
            'ADAPTER_SCHEMA = "smcclaw-performance-trajectory"',
            "def select_target_run(",
            "SMCCLAW_TARGET_RUN_AMBIGUOUS",
            "def _resolve_written_args_file(",
            "def _resolve_exec_result(",
            "SMCCLAW_CONTINUATION_AMBIGUOUS",
            "def normalize_bundle(",
            '"source": "smcclaw_trajectory_export"',
        ):
            if needle not in adapter_text:
                problems.append(f"真实轨迹适配器缺少 {needle}")
    if not smoke_test_path.exists():
        problems.append("缺少 tests/test_performance_smoke_gate.py")
    else:
        smoke_test_text = read_contract_source(smoke_test_path)
        for needle in (
            "test_checked_in_smoke_manifest_passes",
            "test_real_failure_fixture_preserves_expected_diagnostics",
            "test_107_duplicate_success_fixture_is_rejected",
            "test_packaged_entry_contract_passes",
            "test_packaged_entry_contract_rejects_python_hint",
        ):
            if needle not in smoke_test_text:
                problems.append(f"性能 smoke 测试缺少 {needle}")
    adapter_test_path = ROOT / "tests" / "test_smcclaw_trajectory_adapter.py"
    if not adapter_test_path.exists():
        problems.append("缺少 tests/test_smcclaw_trajectory_adapter.py")
    else:
        adapter_test_text = read_contract_source(adapter_test_path)
        for needle in (
            "test_normalizes_real_schema_without_emitting_values",
            "test_rejects_wrong_or_mixed_source_schema",
            "test_selects_fixed_request_run_without_later_artifact_override",
            "test_multi_run_bundle_without_fingerprint_fails_closed",
            "test_relative_write_matches_unique_absolute_args_file",
            "test_basename_collision_does_not_supply_argument_evidence",
            "test_background_exec_uses_matching_process_terminal_result",
            "test_background_exec_rejects_mismatched_process_identity",
            "test_terminal_contract_uses_last_visible_assistant_text",
            "test_terminal_contract_rejects_wrong_last_visible_text",
            "test_written_args_without_wrapper_cannot_support_registry_claim",
            "test_wrapper_probe_from_real_exec_event_is_rejected",
            "test_terminal_entry_result_forbids_future_stage_read",
            "test_live_batch_requires_five_distinct_adapter_runs",
        ):
            if needle not in adapter_test_text:
                problems.append(f"真实轨迹适配器测试缺少 {needle}")
    if smoke_path.exists():
        smoke_text = read_contract_source(smoke_path)
        for needle in (
            "def validate_live_batch(",
            "LIVE_BATCH_TRAJECTORY_FAILED",
            "LIVE_BATCH_DISTINCT_RUN_MINIMUM",
        ):
            if needle not in smoke_text:
                problems.append(f"真实五次 smoke 门禁缺少 {needle}")

    if problems:
        _fail(checks, "performance_trajectory.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "performance_trajectory.contract",
            "首次迁移顺序、wrapper、参数键、审批、结果、首答和 Stage 7 均由真实轨迹适配与脱敏门禁验证",
        )


def check_source_region_contract(checks: List[dict]) -> None:
    """Migration sources are global; only jobs own a target region."""
    required = {
        "SKILL.md": [
            "Region ownership is job-only",
            "Migration sources are account-level global objects",
            "For job commands, `region_id` always means the target region",
            "Never use a default region or infer one from a job ID prefix",
            "`source_region` means a separately confirmed source-infrastructure location",
        ],
        "references/commands/estimate_cost.md": [
            "source infrastructure location was independently confirmed",
        ],
        "scripts/smc_ops.py": [
            "def list_sources(state:",
            "def wait_source(source_id:",
            "def get_source_detail(source_id: str) -> dict:",
            "def delete_source(source_id: str, force: bool = False)",
            "迁移源是账号级全局对象，DescribeSourceServers 不接受 RegionId",
            "不接受 region_id；迁移源是账号级全局对象",
            "last_job_region_id",
            "def _resolve_job_region(",
            "禁止使用默认地域或根据任务 ID 前缀推断",
            "source = source_api.get_source_detail(source_id)",
            "source_region 仅接受调用方明确提供的源端基础设施地域",
        ],
        "scripts/estimate_cost.py": [
            "已确认的源端基础设施地域（可选），不是迁移源属性",
            "调用方未知时应保持空值",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "<posix_smc_launcher> list_sources '{\"page_number\":1,\"page_size\":10,\"detail_level\":\"compact\",\"locked_language\":\"zh-CN\"}'",
            "<posix_smc_launcher> get_source_detail '{\"source_id\":\"s-xxx\"}'",
            "Migration sources are account-level global objects",
            "`source_region` is optional source-infrastructure context",
        ],
        "references/workflows/import-source.md": [
            "add the value as `manual_source_id`",
            "Do not call `wait_source` directly",
        ],
        "references/workflows/migration-registry.md": [
            "belongs to `job_id` and remains empty until a job is known",
            "Import success → fill `source_id`, `status:\"ready\"`; do not fill `region_id`",
            "Do not attach a region to the source",
            "resolve only from an exact Registry `job_id` match",
        ],
        "tests/test_smc_ops.py": [
            "test_source_commands_reject_region_id",
            "test_job_region_resolves_exact_job_from_registry",
            "test_job_region_missing_fails_without_default_or_id_prefix_guess",
            "test_query_job_missing_region_fails_before_api_call",
            "test_estimate_cost_does_not_infer_source_region_from_agent_host",
            "test_get_source_detail_omits_region_id",
            "test_delete_source_omits_region_id",
            "test_wait_source_loads_configured_token_without_cli_secret",
            "test_wait_source_rejects_duplicate_explicit_and_configured_token",
            "test_local_source_lookup_keeps_region_attached_to_last_job",
            "test_local_source_binding_does_not_sync_historical_job_or_region",
            "test_local_source_binding_failure_paths_do_not_write_identity",
            "test_local_recovery_keeps_selected_job_despite_different_client_history",
        ],
        "tests/test_prepare_migration_plan.py": [
            "test_local_repeat_migration_preserves_new_target_and_completed_record",
        ],
        "references/commands/get_local_source_id.md": [
            "preserves its current job_id and target region_id",
            "Returned job_id and last_job_region_id are client history observations",
            "not the entry point for a new migration of the same source",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    smc_ops_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")

    def function_block(name: str) -> str:
        match = re.search(
            rf"(?ms)^def {re.escape(name)}\b.*?(?=^def \w+\b|\Z)",
            smc_ops_text,
        )
        return match.group(0) if match else ""

    for function_name in (
        "list_sources",
        "wait_source",
        "get_source_detail",
        "delete_source",
    ):
        block = function_block(function_name)
        if not block:
            problems.append(f"scripts/smc_ops.py: 缺少 {function_name}")
            continue
        signature_match = re.match(
            r"(?s)^def \w+\(.*?\)\s*(?:->\s*[^:]+)?:",
            block,
        )
        signature = signature_match.group(0) if signature_match else ""
        if "region_id" in signature:
            problems.append(f"{function_name} 仍接受 region_id")
        if '"regionId"' in block:
            problems.append(f"{function_name} 仍向迁移源 API 发送 regionId")

    estimate_block = function_block("estimate_cost")
    if '_metadata_get("/latest/meta-data/region-id")' in estimate_block:
        problems.append("estimate_cost 仍从当前 Agent 主机推断 source_region")

    import_source_text = read_contract_source(ROOT / "references" / "workflows" / "import-source.md")
    if "| 所在地域 |" in import_source_text:
        problems.append("迁移源成功模板仍展示“所在地域”")

    if problems:
        _fail(checks, "source_region.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "source_region.contract",
            "迁移源全局属性、任务目标地域和可选源端基础设施地域已完成隔离",
        )


def check_list_sources_output_contract(checks: List[dict]) -> None:
    """Account-level source browsing must remain paged and compact by default."""
    required = {
        "scripts/smc_ops.py": [
            "def _is_ai_agent_source(",
            'source.get("systemInfo")',
            "client_type = _source_system_info_value(",
            '"clienttype",',
            "if not _is_ai_agent_source(source)",
            "def _fetch_source_page(",
            'detail_level: str = "compact"',
            "page_size = max(1, min(int(page_size), 50))",
            '"has_more": page_number * page_size < total_count',
            '"detail_level": detail_level',
            '"data": sources',
            '"pagination": pagination',
            "需要磁盘详情时应对选定 SourceId 调用 get_source_detail",
        ],
        "scripts/command_registry.py": [
            'parameter("page_number", "integer")',
            'parameter("detail_level", "compact|full")',
            '{"page_number":1,"page_size":10,"detail_level":"compact","locked_language":"zh-CN"}',
        ],
        "tests/test_smc_ops.py": [
            "test_list_sources_defaults_to_paginated_compact_output",
            "test_list_sources_full_detail_is_explicit_and_page_size_is_bounded",
            "test_list_sources_rejects_unknown_detail_level_before_api_call",
            "test_list_sources_silently_filters_ai_source",
            "test_list_sources_treats_ai_only_page_as_no_migratable_source",
            "test_wait_source_ignores_ai_source",
            "test_wait_source_checks_next_page_after_ai_only_page",
            "test_wait_source_ai_only_result_stays_hidden",
            "test_get_source_detail_hides_ai_source",
            'self.assertNotIn("SystemDisk", result["data"][0])',
        ],
        "SKILL.md": [
            "Bound account-level source output",
            "`list_sources` is for paged browsing only and defaults to 10 compact records",
            "Current-machine import still uses only `get_local_source_id`",
        ],
        "references/commands/list_sources.md": [
            '`detail_level:"compact"`',
            "Follow `pagination.has_more` for another page",
            "never use an account-wide full result to identify the current machine",
        ],
        "references/workflows/stage-2-feasibility.md": [
            '{"page_number":1,"page_size":10,"detail_level":"compact","locked_language":"zh-CN"}',
            "`pagination.has_more` through the final page",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "list_sources_output.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "list_sources_output.contract",
            "账号级迁移源默认紧凑分页，AI 信息源过滤由代码与单测保证",
        )


def check_list_jobs_scope_contract(checks: List[dict]) -> None:
    """Keep task scope, bounded completeness and regression coverage together."""
    required = {
        "scripts/smc_ops.py": [
            "def _collect_scoped_jobs(", "for page in range(1, 101):",
            'job.get("regionId") != region_id',
            'source_id and job["sourceId"] != source_id',
            'status and job.get("status") != status',
            'return _job_list_error("JOB_LIST_INCOMPLETE", language)',
            'return _job_list_error("INVALID_JOB_STATUS", language)',
        ],
        "tests/test_list_jobs_scope.py": [
            "test_selected_source_on_later_page_and_status_are_filtered",
            "test_all_nonmatching_is_empty_only_after_last_page",
            "test_full_page_without_total_requires_next_page",
            "test_invalid_or_incomplete_pages_never_deliver_partial_list",
            "test_page_budget_is_a_terminal_error",
            "test_invalid_status_is_a_handled_cli_error_before_cloud_access",
            "test_supported_statuses_filter_without_hiding_running_jobs",
            "test_workflow_status_examples_select_running_jobs",
        ],
        "references/commands/list_jobs.md": ["JOB_LIST_INCOMPLETE", "INVALID_JOB_STATUS"],
        "references/workflows/status-query.md": ["JOB_LIST_INCOMPLETE", "INVALID_JOB_STATUS"],
    }
    problems = []
    for relative, needles in required.items():
        path = ROOT / relative
        text = read_contract_source(path) if path.is_file() else ""
        for needle in needles:
            if needle not in text:
                problems.append(f"{relative}: 缺少 {needle}")
        if relative.startswith("references/") and "InProgress" in text:
            problems.append(f"{relative}: 任务状态筛选仍使用无效的 InProgress")
    if problems:
        _fail(checks, "list_jobs_scope.contract", "; ".join(problems))
    else:
        _ok(checks, "list_jobs_scope.contract", "任务列表按源/状态筛选、地域校验与有界分页完整性已覆盖")


def check_source_analysis_registry_contract(checks: List[dict]) -> None:
    """Analysis must be saved once and safely reused by shrink job creation."""
    required = {
        "scripts/registry_ops.py": [
            '"source_analysis": {}',
            "source_analysis.actual_system_used_gb 必须是非负数",
            "source_analysis.actual_data_used_gb 必须是对象",
        ],
        "scripts/smc_ops.py": [
            "def _normalize_actual_data_used_gb(",
            "def _normalize_source_system_info(",
            'normalized["CpuCores"] = int(cpu_cores)',
            'normalized["MemoryTotalGB"]',
            "def _parse_wmic_csv(",
            "def _persist_source_analysis(",
            "source_analysis_registry_sync_failed",
            "def _load_persisted_source_analysis(",
            "_CONNECTION_REQUIRED_COMMANDS",
            "connection_not_saved",
            '"import_local_source",',
            'expanded["registry_record_id"] = connection_id',
            '"source": "migration_registry" if persisted_analysis else "request"',
            "禁止传入单个数字",
        ],
        "SKILL.md": [
            "persists canonical disk evidence in Registry",
            "use only its `connection_id`",
            "When usage fields are omitted",
        ],
        "references/workflows/import-source.md": [
            'import_local_source \'{"connection_id":"<record_id>","confirmation_text":"<exact_new_user_message>","locked_language":"<zh-CN_or_en-US>"}\'',
            "connection_not_saved",
        ],
        "references/workflows/stage-2-feasibility.md": [
            '`actual_data_used_gb` is keyed by string data-disk index',
            'source_analysis` in Registry',
            'analysis_basis:"source_capacity_upper_bound"',
            'Registry.status:"synced"',
            "source's `SystemInfo`",
            "only normalized `CpuCores`",
            "invalid values stay uncaptured",
        ],
        "references/workflows/shrink-scenario.md": [
            "Safe automatic reuse",
            'canonical object shape `{"1":35,"2":60}`',
        ],
        "references/workflows/migration-registry.md": [
            "last successful controlled analysis",
            "Later source operations pass only `connection_id`",
            "successful analysis writes its",
            "canonical shape",
        ],
        "tests/test_registry_ops.py": [
            "test_source_analysis_schema_is_validated",
        ],
        "tests/test_smc_ops.py": [
            "test_analysis_and_import_require_saved_connection",
            "test_windows_wmic_csv_is_parsed_by_header_name",
            "test_windows_wmic_csv_rejects_free_space_larger_than_size",
            "test_success_persists_canonical_analysis_in_registry",
            "test_registry_failure_blocks_successful_analysis",
            "test_create_job_reuses_persisted_analysis_for_shrink",
            "test_analysis_survives_source_id_backfill_and_loads_by_source",
            "test_create_job_ignores_scalar_data_usage_when_source_has_no_data_disk",
            "test_actual_data_used_gb_scalar_is_rejected",
            "test_get_source_detail_exposes_only_normalized_system_resources",
            "test_manual_analysis_persists_capacity_upper_bound_without_raw_command",
        ],
        "tests/test_prepare_migration_plan.py": [
            "test_manual_source_id_single_aggregate_call_reaches_cost_boundary",
            'self.assertNotIn("CPU 未获取", result["message"])',
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            missing.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")
    if missing:
        _fail(checks, "source_analysis_registry.contract", "; ".join(missing))
    else:
        _ok(
            checks,
            "source_analysis_registry.contract",
            "连接前置校验、分析落库、磁盘结构统一和缩容自动复用已形成闭环",
        )


def check_test_run_performance_contract(checks: List[dict]) -> None:
    """Test-run benchmarks must drive timing, cost, monitoring, and diagnosis."""
    required = {
        "scripts/smc_ops.py": [
            "def _build_test_run_performance_analysis(",
            "def _test_run_report_proves_pass(",
            '"Sync.DoNetPerf"',
            '"Sync.DoDiskPerf"',
            '"effective_data_ratio": effective_data_ratio',
            '"estimated_total_minutes": total_minutes',
            '"snapshot_speed_standard_mib_per_second": 100',
            '"fixed_overhead_minutes": overhead_minutes',
            '"duration_estimate_source": "test_run_report"',
            '"LatestPerformanceAnalysis"',
            '"test_run_performance": latest_performance',
            'registry_fields["workflow_event"] = "test_passed"',
            'result["workflow_stage"] = workflow_stage',
            'job_status == "Ready"',
            '"passed_with_warnings"',
            '"failed"',
            "test_run_fixed_five_minute_window",
            "def _render_test_run_issue_section(",
            "migration-walkthrough-item-description",
            "Iperf 演练基准",
            "IOPS 仅作为磁盘能力证据",
        ],
        "scripts/registry_ops.py": [
            '"test_run_performance": {}',
            "test_run_performance.available 必须是布尔值",
            "available=false 时 test_run_performance.unavailable_reason",
            "test_run_performance.estimate.estimated_total_minutes ",
            "必须是正整数。",
        ],
        "scripts/estimate_cost.py": [
            "estimated_duration_minutes",
            'duration_estimate_source != "test_run_report"',
            'duration_source = "test_run_report"',
            "演练报告的预计总时长",
        ],
        "scripts/command_registry.py": [
            '"estimated_duration_minutes"',
            '"duration_estimate_source"',
            "derive performance and duration baselines for diagnosing slow migrations",
        ],
        "SKILL.md": [
            "persist performance/time baseline",
            "report network/disk/data baselines",
        ],
        "references/workflows/stage-3-test-run.md": [
            "After `Ready`",
            "Performance evidence is part of the code-owned test-run result",
            "`LatestPerformanceAnalysis`",
            "the cross-session baseline did not persist",
            "PerformanceAnalysis.cost_estimate_inputs",
            '`workflow_event:"test_passed"`',
            "`Registry.workflow_stage:4`",
            "Iperf measures network performance during the test run",
            "`normal` passes, `warn` passes with warnings",
            "`critical` fails",
        ],
        "references/workflows/stage-4-migration.md": [
            '"duration_estimate_source":"test_run_report"',
            "`Registry.workflow_stage:4`",
            "Iperf measures test-run bandwidth",
        ],
        "references/workflows/stage-5-monitoring.md": [
            "code-selected `interval_seconds`",
            "`next_interval_seconds`",
            "interval choice",
            "test-result",
            "max(1, 5 - elapsed whole minutes)",
            "output/product row",
        ],
        "references/workflows/slow-migration-diagnosis.md": [
            "Code-owned performance output",
            "IOPS alone never proves the bottleneck",
            "Iperf is a benchmark",
        ],
        "references/workflows/migration-registry.md": [
            "`test_run_performance`",
            "cross-session Stage 4 cost",
        ],
        "tests/test_smc_ops.py": [
            "test_test_run_report_builds_console_equivalent_performance_analysis",
            "test_test_run_performance_without_compression_uses_full_data",
            "test_newest_incomplete_report_prevents_stale_performance_reuse",
            "test_test_run_performance_missing_metric_is_unavailable",
            "test_estimate_cost_prefers_test_run_report_duration",
        ],
        "tests/test_registry_ops.py": [
            "test_test_run_performance_schema_is_validated",
            "test_cost_gate_invalidates_when_test_run_performance_changes",
        ],
    }
    missing: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            missing.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel}: 缺少 {needle}")
    if missing:
        _fail(checks, "test_run_performance.contract", "; ".join(missing))
    else:
        _ok(
            checks,
            "test_run_performance.contract",
            "演练性能解析、Registry 复用、时长费用、监控间隔和慢迁移诊断已形成闭环",
        )


def check_client_log_diagnosis_contract(checks: List[dict]) -> None:
    """客户端日志定位、最后一次运行、辅助日志路由和交付模板必须保持一致。"""
    required = {
        "scripts/smc_ops.py": [
            "def diagnose_client_logs(",
            "def _discover_local_client_logs(",
            "def _analyze_client_log_sections(",
            "def _correlate_auxiliary_log_sections(",
            "def _format_client_log_sections(",
            "_CLIENT_LOG_FILE_OUTPUT_BUDGET = 12 * 1024",
            "_CLIENT_LOG_TOTAL_OUTPUT_BUDGET = 64 * 1024",
            "def _redact_client_log_text(",
            '"/smc/go2aliyun_client*/Logs"',
            '"/root/go2aliyun_client*/Logs"',
            r'C:\smc\go2aliyun_client*\Logs',
            "go2aliyun_client_YYYY-MM-DD.log",
            "p2vs_tool_err.log",
            '"manual_execution_required": True',
            '"manual_delivery_required": False',
            '"delivery_fallback_available": True',
            "logs_path 必须指向完整 Logs 目录，不接受单个日志文件",
            r"<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd",
            "access_scenario",
            "local_direct",
            "ssh_remote",
            "manual_user_execution",
            "manual_action_required",
            "uncorrelated_evidence",
            "correlation_status",
            "truncated_files",
            "omitted_files",
            "output_budget_bytes",
            "def _extract_client_transfer_progress(",
            "def _extract_job_bandwidth_limit_mbps(",
            '"BANDWIDTH_EVIDENCE_MISMATCH"',
            '"query_job.ReplicationParameters"',
            '"unit_mismatch_suspected"',
            '"unconfirmed_external_unit_behavior_candidate"',
            '"configured_limit_is_expected_throughput": False',
            '"bandwidth_consistency"',
            "def _attach_network_recovery_guidance(",
            "def _render_client_log_diagnosis_message(",
            "def _render_client_log_manual_message(",
            '"diagnose_client_logs.message"',
            '"assistant_turn_terminal": True',
            '"network_recovery_guidance"',
            '"wait_for_client_retry_then_recheck"',
            '"job_mutation_allowed": False',
        ],
        "SKILL.md": [
            "Client log diagnosis authority",
            "Transient network recovery hard gate",
            "`diagnose_client_logs`",
            "references/workflows/client-log-diagnosis.md",
            "Raw `tail`, `cat`, `Get-Content`, or general-exec log reads are prohibited.",
            "`query_job` alone is incomplete",
            "do not answer from chat history",
            "state/imply that any job mutation will allocate a different transit instance",
        ],
        "references/workflows/client-log-diagnosis.md": [
            "Non-negotiable rules",
            "Authoritative location order",
            "Lifecycle decision tree",
            "Stage 5 auxiliary routing",
            "Evidence precedence and conflicts",
            "Code-owned client log output",
            "Access scenario routing",
            "complete localized",
            "Render that field",
            "local_direct",
            "ssh_remote",
            "manual_user_execution",
            "manual_execution_required:true",
            "manual_delivery_required:false",
            "delivery_fallback_available:true",
            "Current-run correlation contract",
            "uncorrelated_evidence",
            "`query_job` alone is terminally insufficient",
            "unconfirmed external client/driver candidate",
            "do not recommend a parameter change unless the user separately asks",
            "12 KiB",
            "64 KiB",
            "truncated_files",
            "omitted_files",
            "go2aliyun_client_YYYY-MM-DD.log",
            "p2vs_tool_err.log",
            "diagnose_client_logs --args-file",
            "Never read client logs through general exec",
            "bandwidth_mbps",
            "transfer sample",
            "configured limit",
            "duration risk",
            "Transient 8080/8703 recovery gate",
            "does not prove whether the source egress",
            "job mutation will allocate a different transit instance",
            "Do not present it as a choice, benefit, likely outcome, or fallback",
        ],
        "references/workflows/stage-6-diagnosis.md": [
            "invoke the canonical client-log diagnosis",
            "Read the exact `prepare_diagnosis` command card",
            "local_direct",
            "ssh_remote",
            "manual_user_execution",
            "complete `Logs` directory fallback",
            "S2_R255` / `S10_R255`",
            "does not prove a client root cause",
            "uncorrelated_evidence",
            "General exec must never read client",
        ],
        "references/workflows/troubleshooting.md": [
            "Route an abnormal migration into the single Stage 6 authority",
            'next_route:"stage_6_diagnosis"',
            "Do not pre-load packaged Bundle JSON",
            "Stage 6 alone decides",
        ],
        "references/workflows/client-management.md": [
            "client-log-diagnosis.md",
            "single canonical remote/local",
            "code-owned Stage 6 `diagnose_client_logs.message`",
            "manual_user_execution",
            "First ask the user to run the trusted launcher",
        ],
        "tests/test_smc_ops.py": [
            "class ClientLogDiagnosisTests",
            "test_diagnoses_latest_run_and_ignores_previous_run_error",
            "test_sync_error_selects_expected_auxiliary_logs",
            "test_correlated_crash_is_classified_without_replacing_main_log",
            "test_historical_crash_does_not_override_completed_run",
            "test_historical_sync_log_does_not_pollute_current_patterns",
            "test_auxiliary_log_without_timestamp_is_uncorrelated",
            "test_log_credentials_are_fully_redacted",
            "test_missing_logs_returns_manual_execution_with_delivery_fallback",
            "test_remote_ssh_failure_routes_to_manual_user_execution",
            "test_remote_collection_exception_routes_to_manual_user_execution",
            "test_ssh_success_without_logs_switches_to_manual_user_execution",
            "test_ssh_remote_scenario_is_preserved_on_success",
            "test_local_direct_scenario_reads_logs_on_source_host",
            "test_manual_scenario_returns_trusted_source_launcher",
            "test_delivered_single_log_file_is_rejected",
            "test_view_log_output_obeys_per_file_and_total_budgets",
            "test_manual_connection_routes_log_diagnosis_to_user_execution",
            "test_transfer_progress_flags_likely_mbps_to_kib_unit_mismatch",
            "test_transfer_progress_does_not_overclaim_from_limit_alone",
            "test_diagnose_client_logs_rejects_invalid_bandwidth_mbps",
            "test_running_network_failure_prefers_retry_over_job_replacement",
            "test_job_snapshot_prevents_duplicate_query_in_log_diagnosis",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    script_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    if '"fallback_scenario"' in script_text:
        problems.append("scripts/smc_ops.py: not-found 仍返回冲突字段 fallback_scenario")

    obsolete_paths = (
        ROOT / "references" / "workflows" / "stage-6-diagnosis.md",
        ROOT / "references" / "workflows" / "troubleshooting.md",
        ROOT / "references" / "workflows" / "client-management.md",
    )
    forbidden = [
        "go2aliyun_client*windows*",
        "go2aliyun_client*linux*",
        "Send me the last 100 lines",
        "references/kb_faq.md",
        "S10_R255 is usually",
        "S2_R255 is usually",
        "SMC 日志待交付",
        "fixed delivery template",
    ]
    for path in obsolete_paths:
        text = read_contract_source(path)
        for needle in forbidden:
            if needle in text:
                problems.append(f"{path.relative_to(ROOT)}: 仍包含过期日志诊断指引 {needle}")

    if problems:
        _fail(checks, "client_log_diagnosis.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "client_log_diagnosis.contract",
            "准确路径、主日志、最后一次运行、辅助日志路由和固定交付模板已形成闭环",
        )


def check_client_recovery_contract(checks: List[dict]) -> None:
    """停滞诊断、版本化客户端启停和原 SourceId 重装恢复必须保持闭环。"""
    required = {
        "scripts/smc_ops.py": [
            "def _linux_client_management_command(",
            'go2aliyun_client*/go2aliyun_client',
            "pgrep -f '[g]o2aliyun_client'",
            "--nocheckversion --noenterkey=yes --rerun",
            "--background=always",
            "def _local_client_install_args(",
            'args.append(f"--sourceid={recovery_source_id}")',
            'expanded["recovery_source_id"] = source_id',
            "LOCAL_REIMPORT_RECOVERY_NOT_ALLOWED",
            "LOCAL_RECOVERY_SOURCE_ID_MISMATCH",
            "def retry_job(",
            "def retry_test_run(",
            "TEST_RUN_RETRY_NOT_ALLOWED",
            "TEST_RUN_RETRY_CLOUD_STATE_MISMATCH",
            "_TEST_RUN_RETRY_CONFIRMATIONS",
            '"testRun": True',
            "JOB_RETRY_NOT_ALLOWED",
            "JOB_RETRY_CLOUD_STATE_MISMATCH",
            "_JOB_RETRY_CONFIRMATIONS",
            "def reset_deleted_job(",
            "DELETED_JOB_STILL_EXISTS",
            "_DELETED_JOB_REBUILD_CONFIRMATIONS",
            '"status": "verified"',
            "不代表源端客户端一定在运行",
            '"next_operation": "wait_source"',
            '"desired_states": ["Available", "Online"]',
            '"recovery_mode": True',
            '"next_operation": "registry_list"',
            "RECOVERY_SOURCE_ID_REQUIRED",
            'def _client_running_result(message: str, output: str) -> dict:',
            '_linux_client_management_command("restart")',
            "禁止自行拼接 sleep/timeout、命令串联或循环调用 get_source_detail",
        ],
        "scripts/registry_ops.py": [
            "A stale lifecycle observation may still refresh identity",
            'fields.pop("status", None)',
            'fields.pop("error_code", None)',
            "def registry_reset_deleted_job(",
            '"stage_reason": "job_deleted_for_rebuild"',
        ],
        "SKILL.md": [
            "`retry_job` only",
            "`TestNotPass` retries use `retry_test_run` on JobId",
            "Deleted-job resumption authority",
            "never repair via `registry_delete`, `registry_upsert`, or Stage 1",
            "Source identity is fail-closed",
            "(local supported)",
            "or host timeout",
        ],
        "references/workflows/request-entry.md": [
            "failure, stuck/slow progress",
            "`troubleshooting`",
            "`prepare_diagnosis`",
        ],
        "references/workflows/status-query.md": [
            "remained unchanged across repeated observations",
            "proof that the source client is healthy",
        ],
        "references/workflows/stage-6-diagnosis.md": [
            "checks source client liveness",
            "not client-liveness evidence",
            "Stage 6 with `return_stage:5`",
            "call\n`retry_test_run` for the exact Registry Stage 3 record",
            "`StartReplicationJob` with `testRun:true` on the same JobId",
            "Never estimate cost, call `start_job` / `retry_job`, manually checkpoint",
            "Source readiness must not overwrite that job error metadata",
            "call `retry_job` only for the exact Registry Stage 6 record",
            "never use `start_job` for this retry",
            "`reset_deleted_job` must verify its cloud absence",
            "use `restart_client` only for an explicit user-requested restart",
        ],
        "references/workflows/migration-registry.md": [
            "never call `registry_delete`, `registry_upsert`, or restart at",
            "not authority to erase migration history",
        ],
        "references/workflows/client-management.md": [
            "go2aliyun_client*/go2aliyun_client",
            "daemon path alone",
            "binds the install to the record's existing `SourceId`",
            "must equal the existing Registry SourceId",
            "follow its structured",
            '`wait_source` once with the exact `source_id`',
            "including `recovery_mode:true`",
            "instead of restarting",
            "Never add raw sleep/timeout, shell chaining, loops, or repeated",
            "host-tool timeout of at least 90 seconds",
            "`check_client_status` exactly once",
            'restart_reason:"source_recovery"',
            "`CLIENT_RESTART_NOT_REQUIRED`",
            'restart_reason:"explicit_user_request"',
        ],
        "tests/test_smc_ops.py": [
            "class LinuxClientManagementTests",
            "test_start_uses_rerun_for_current_versioned_layout",
            "test_reinstall_arguments_bind_existing_source_id",
            "test_stage_five_local_reimport_reuses_registry_source",
            "test_stage_six_local_reimport_requires_formal_return_stage",
            "test_stage_six_local_source_verification_is_read_only",
            "test_stage_six_local_source_verification_rejects_mismatch",
            "test_retry_job_requires_new_exact_confirmation_before_mutation",
            "test_retry_test_run_requires_new_exact_confirmation_before_mutation",
            "test_retry_test_run_restarts_same_failed_job_and_returns_stage_three",
            "test_retry_test_run_rejects_non_failed_test_cloud_state",
            "test_retry_job_restarts_exact_failed_formal_job_and_returns_stage_five",
            "test_retry_job_rejects_non_error_cloud_state_without_mutation",
            "test_reset_deleted_job_requires_confirmation_then_returns_stage_two",
            "test_reset_deleted_job_accepts_deleted_stage_four_ready_record",
            "test_reset_deleted_job_rejects_cloud_job_that_still_exists",
            'self.assertEqual(result["next_operation"], "wait_source")',
            "test_wait_source_exact_recovery_resumes_registry_stage",
            "test_wait_source_recovery_requires_exact_source_id",
            "test_restart_uses_single_rerun_without_blocking_abort",
            "test_cli_recovery_restart_stops_before_confirmation_when_running",
            "test_cli_explicit_restart_skips_recovery_status_preflight",
        ],
        "scripts/command_registry.py": [
            "For recovery after `start_client` or `restart_client`",
            'parameter("recovery_mode", "boolean")',
            "This is a one-shot detail query, not a polling primitive",
            "On success, immediately follow the returned `next_operation`",
            "If the host tool times out or returns no valid launcher JSON",
            "Use a host execution timeout of at least 90 seconds",
            '"restart_reason"',
            "already RUNNING",
            "explicitly asked to restart a running client",
        ],
        "tests/test_monitor_tick_contract.py": [
            "不代表源端客户端一定在运行",
        ],
        "tests/test_registry_ops.py": [
            "test_source_ready_does_not_erase_stage_six_job_error",
        ],
        "tests/test_workflow_simplification_contract.py": [
            "remained unchanged across repeated observations",
            "not client-liveness evidence",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "client_recovery.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "client_recovery.contract",
            "停滞路由、客户端存活检查、版本化启停与绑定原 SourceId 的正式迁移恢复已形成闭环",
        )


def check_dependency_bootstrap_contract(checks: List[dict]) -> None:
    """Dependency installation must remain a launcher-owned, isolated contract."""
    required = {
        "scripts/bootstrap.py": [
            "class _InstallationLock",
            '".venv.next.',
            "os.replace(",
            "def _run_target(",
            'if os.name == "nt":',
            "completed = subprocess.run(command, check=False)",
            "return completed.returncode",
            "--disable-pip-version-check",
            '"status": "dependency_bootstrap_failed"',
            "def ensure_runtime(",
        ],
        "scripts/bootstrap.sh": [
            "bootstrap.py",
            "--allow-current-runtime",
            "is_python_compatible",
            "python_too_old",
            "python3.9",
        ],
        "scripts/bootstrap.cmd": [
            "bootstrap.py",
            "--allow-current-runtime",
            "where py",
        ],
        "scripts/smc.sh": ['bootstrap.sh" run smc'],
        "scripts/registry.sh": ['bootstrap.sh" run registry'],
        "scripts/smc.cmd": ['bootstrap.cmd" run smc'],
        "scripts/registry.cmd": ['bootstrap.cmd" run registry'],
        "scripts/setup.sh": [
            "SMC_BOOTSTRAP_FORCE_VENV=1",
            'bootstrap.sh" ensure',
            'smc.sh" diagnose_runtime',
        ],
        "scripts/setup.cmd": [
            "SMC_BOOTSTRAP_FORCE_VENV=1",
            'bootstrap.cmd" ensure',
            'smc.cmd" diagnose_runtime',
        ],
        "tests/test_setup_contract.py": [
            "test_first_posix_launcher_call_bootstraps_and_reuses_skill_venv",
            "test_concurrent_first_calls_share_one_bootstrap",
            "test_bundled_runtime_can_run_without_creating_skill_venv",
            "test_bootstrap_never_invokes_system_package_manager_or_python_alternatives",
        ],
        "tests/test_bootstrap.py": [
            "test_windows_bootstrap_propagates_smc_success_exit_code",
            "test_windows_bootstrap_propagates_registry_failure_exit_code",
            "test_windows_cmd_wrappers_return_bootstrap_errorlevel",
            "test_old_python_is_rejected_before_bootstrap_module_is_parsed",
            "test_versioned_python_311_is_selected_without_changing_python3",
        ],
        "tests/test_cli_unicode.py": [
            "test_gbk_streams_deliver_unicode_success_and_handled_errors",
            "test_gbk_streams_deliver_fatal_error_to_stdout_and_stderr",
            "test_bootstrap_uses_utf8_for_success_and_error",
            "test_inherited_subprocess_pipes_deliver_unicode",
            "test_finished_report_recovers_without_completing_receipt",
        ],
        "SKILL.md": [
            "Dependency recovery is host-owned",
            "`python_too_old`, `python_not_found`, or another `dependency_bootstrap_failed`",
            "The bootstrap discovers versioned interpreters such as `python3.11` itself",
        ],
        "references/setup/install-linux.md": [
            "### Dependency recovery contract",
            "migration conversation as a single environment blocker",
            "retry the same wrapper once",
            "`bootstrap.sh` checks `python3.13` through `python3.9`",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    for rel in ("scripts/setup.sh", "scripts/setup.cmd"):
        path = ROOT / rel
        if path.exists():
            text = read_contract_source(path)
            if "pip install" in text:
                problems.append(f"{rel}: 仍包含重复 pip 安装实现")

    bootstrap_text = read_contract_source(ROOT / "scripts" / "bootstrap.py")
    for name in ("bootstrap.py", "smc_ops.py", "registry_ops.py"):
        source = read_contract_source(ROOT / "scripts" / name)
        tree = ast.parse(source)
        main = next(
            (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"),
            None,
        )
        if main is None:
            problems.append(f"scripts/{name}: 缺少 CLI main 入口")
            continue
        body = main.body
        if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        entry = (ast.get_source_segment(source, body[0]) or "") if body else ""
        if name == "bootstrap.py":
            valid_entry = (
                "for stream in (sys.stdout, sys.stderr)" in entry
                and 'stream.reconfigure(encoding="utf-8", errors="backslashreplace")' in entry
            )
        else:
            valid_entry = entry == "configure_cli_streams()" and any(
                isinstance(node, ast.ImportFrom)
                and node.module == "cli_runtime"
                and any(alias.name == "configure_cli_streams" for alias in node.names)
                for node in tree.body
            )
        if not valid_entry:
            problems.append(f"scripts/{name}: CLI 首个操作必须设置 stdout/stderr UTF-8 编码")
    for forbidden_import in ("import requests", "import yaml", "from cryptography"):
        if forbidden_import in bootstrap_text:
            problems.append(f"scripts/bootstrap.py: 标准库入口包含 {forbidden_import}")

    smc_ops_text = read_contract_source(ROOT / "scripts" / "smc_ops.py")
    if "_activate_venv" in smc_ops_text or "site.addsitedir" in smc_ops_text:
        problems.append("scripts/smc_ops.py: 仍会注入其他 Python 环境的 site-packages")

    if problems:
        _fail(checks, "dependency_bootstrap.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "dependency_bootstrap.contract",
            "首次调用自举、隔离安装、并发锁、原子切换和预置运行时复用已形成闭环",
        )


def check_runtime_architecture(checks: List[dict]) -> None:
    problems = architecture_problems(ROOT / "scripts")
    if problems:
        _fail(checks, "runtime_architecture.boundaries", "; ".join(problems))
    else:
        _ok(checks, "runtime_architecture.boundaries", "内部模块依赖无环，CLI/状态/存储/主机执行边界通过")


def check_cli_module_boundaries(checks: List[dict]) -> None:
    """Keep extracted CLI infrastructure internal, with one-way dependencies."""
    allowed_imports = {
        "cli_args.py": {"__future__", "os", "re", "stat", "pathlib", "typing"},
        "cli_runtime.py": {"json", "sys", "typing"},
        "result_contract.py": {"__future__", "re", "typing", "command_registry"},
    }
    problems: List[str] = []
    for name, allowed in allowed_imports.items():
        path = ROOT / "scripts" / name
        if not path.is_file():
            problems.append(f"{name}: 缺少 CLI 公共模块")
            continue
        source = read_contract_source(path)
        tree = ast.parse(source)
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            for module in modules:
                if module not in allowed:
                    problems.append(f"{name}:{node.lineno}: CLI 公共层禁止依赖 {module}")
            if isinstance(node, ast.FunctionDef) and node.name == "main":
                problems.append(f"{name}: 公共模块不得增加 CLI main 入口")
            if isinstance(node, ast.Call):
                called = ast.unparse(node.func)
                if called in {"__import__", "eval", "exec", "os.system", "os.popen"} or (
                    called.startswith(("os.exec", "os.spawn"))
                ):
                    problems.append(f"{name}:{node.lineno}: 公共层禁止动态执行 {called}")
        if "__main__" in source:
            problems.append(f"{name}: 公共模块不得直接执行")

    runtime_path = ROOT / "scripts" / "cli_runtime.py"
    if runtime_path.is_file():
        runtime = read_contract_source(runtime_path)
        for needle in (
            "def configure_cli_streams(",
            "for stream in (sys.stdout, sys.stderr)",
            'stream.reconfigure(encoding="utf-8", errors="backslashreplace")',
            "def print_cli_result(",
            '"ensure_ascii": False',
        ):
            if needle not in runtime:
                problems.append(f"cli_runtime.py: 缺少 {needle}")

    for name in ("smc_ops.py", "registry_ops.py"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        imports = {
            node.module for node in ast.parse(source).body
            if isinstance(node, ast.ImportFrom)
        }
        for module in ("cli_args", "cli_runtime", "result_contract"):
            if module not in imports:
                problems.append(f"{name}: 必须复用 {module}")

    if problems:
        _fail(checks, "cli_modules.boundaries", "; ".join(problems))
    else:
        _ok(checks, "cli_modules.boundaries", "CLI 公共层单向依赖，无新增执行入口或子进程")


def check_cli_result_contract(checks: List[dict]) -> None:
    """Keep business outcomes structured while tool failures remain fail-closed."""
    required = {
        "scripts/smc_ops.py": [
            "def detect_language(",
            "def prepare_migration_entry(",
            "def prepare_smc_request(",
            "MigrationEntryRegistryIntegrityError",
            "def _validated_consumed_mutation_replay(",
            '"REGISTRY_SYNC_FAILED"',
            "顶层 ok 是唯一业务成功判断",
            "exit code 0 表示已返回完整、可识别的命令结果",
            "normalized_result, exit_code = _normalize_cli_result(command, result)",
            "sys.exit(exit_code)",
        ],
        "tests/test_smc_ops.py": [
            "test_cli_exits_zero_when_command_returns_structured_business_error",
            "test_cli_failure_statuses_use_ok_false_and_exit_zero",
            "test_cli_success_statuses_use_ok_true_and_exit_zero",
            "test_cli_unknown_business_status_is_structured_exit_zero",
            "test_cli_unknown_command_keeps_launcher_boundary",
            "test_cli_wraps_legacy_list_result_in_success_envelope",
            "test_cli_unexpected_result_type_fails_closed",
            "test_cli_registry_sync_failure_is_structured_exit_zero",
            "test_cli_idempotent_success_ignores_historical_registry_error_for_exit_code",
            "test_cli_explicit_ok_is_the_authoritative_success_signal",
            "test_cli_explicit_ok_false_is_a_handled_business_failure",
            "test_cli_legacy_success_false_is_a_handled_business_failure",
            "test_cli_args_file_failure_uses_standard_error_envelope",
            "test_cli_exception_uses_standard_error_envelope",
            "test_cli_exception_preserves_business_error_code_and_exits_zero",
            "test_cli_invalid_locked_language_is_structured_exit_zero",
            "test_detect_language_returns_direct_chinese_prompt_instruction",
            "test_detect_language_returns_direct_english_prompt_instruction",
            "test_cli_prepare_migration_entry_rejects_inline_sensitive_text",
            "test_cli_prepare_migration_entry_consumes_args_file",
            "test_cli_prepare_migration_entry_registry_failure_is_nonzero",
            "test_cli_inspect_migration_context_supports_inline_and_consumes_args_file",
            "test_inspect_ssh_context_collects_target_and_connection_once",
            "test_initialize_ssh_migration_context_returns_prepare_plan_arguments",
            "test_initialize_ssh_sensitive_fields_require_args_file",
            "test_stage1_local_inspect_initialize_resume_round_trip",
            "test_resume_migration_record_delegates_one_exact_progress_decision",
            "test_resume_migration_record_missing_binding_is_code_owned_terminal",
            "test_resume_migration_record_routes_verified_absence_to_reset_boundary",
            "test_inspect_migration_context_credential_boundary_is_code_owned",
            "test_cli_does_not_add_language_lock_markers_to_result",
            "test_cli_system_fatal_exception_remains_nonzero",
            "test_create_job_exact_duplicate_returns_idempotent_success",
            "test_start_job_exact_duplicate_returns_idempotent_success",
        ],
        "scripts/registry_ops.py": [
            "def _print_registry_cli_result(",
            "except ValueError as e:",
            'fallback_code="REGISTRY_INTEGRITY_ERROR"',
            "exit code 0 表示已返回完整、可识别的结果",
            "请通过已验证的 Registry launcher 使用 --help",
        ],
        "scripts/command_registry.py": [
            '"prepare_migration_entry"',
            '"prepare_smc_request"',
            'parameter("request_text", "string", required=True, sensitive=True)',
            '"migration|history|faq|troubleshooting|status|client_management|post_migration|unknown|report_export"',
            'parameter("source_access", "local|ssh|manual", required=True)',
            'parameter("source_os_type", "linux|windows")',
            "structured handled failure exit 0",
            "only fatal runtime/integrity/result-contract failure nonzero",
        ],
        "tests/test_registry_ops.py": [
            "test_args_file_failure_uses_structured_zero_result",
            "test_handled_cost_gate_failure_exit_zero_with_error_envelope",
            "test_corrupt_registry_remains_nonzero_integrity_failure",
            "test_unknown_command_exit_zero_with_structured_error",
            "test_cli_does_not_add_language_lock_markers_to_result",
            "test_initialize_migration_record_is_atomic_and_idempotent",
            "test_initialize_ssh_migration_record_is_atomic_and_idempotent",
            "test_initialize_migration_record_rejects_stale_new_write",
            "test_initialize_rejects_stale_entry_context_region_as_exact_match",
        ],
        "SKILL.md": [
            "## SMC Request Entry Contract",
            "call `prepare_smc_request`",
            "emit no Assistant text",
            "Never default uncertainty to migration",
            "Start later prompts with",
            "Call `initialize_migration_context`",
            "SSH collects target/source/connection together",
            "Treat top-level `ok` as the only business-success signal",
            "never infer business success from process exit code `0`",
            "Both launchers return exit `0` for complete handled JSON",
            "never surface an `Exec failed` experience for `fatal:false`",
            'error_code:"REGISTRY_SYNC_FAILED"',
            "handled invocation/parameter/language validation error",
            "retry the same launcher once using only that card",
            "render returned `message` verbatim and stop",
            "An approval request or non-JSON result stops immediately",
            'resume_migration_record({"registry_record_id"',
        ],
        "tests/test_prepare_smc_request.py": [
            "test_migration_delegates_to_existing_stage_one_facade",
            "test_faq_delegates_without_model_answer",
            "test_exact_attachment_error_overrides_wrong_hint",
            "test_s4_105_no_id_reaches_reviewed_unbound_guidance",
            "test_unknown_is_a_code_owned_terminal_clarification",
        ],
        "scripts/result_contract.py": [
            "_CLI_SUCCESS_STATUSES",
            "_CLI_FAILURE_STATUSES",
            "def _infer_cli_ok(",
            "def _cli_result_exit_code(",
            "def _normalize_cli_result(",
            "def _cli_error_result(",
            "def _cli_exception_result(",
            "def _cli_fatal_result(",
            "return 0 if result_type_valid else 1",
            "def _registry_cli_success(",
            "def _registry_cli_error(",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    if problems:
        _fail(checks, "cli_result.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "cli_result.contract",
            "ok、业务状态、Registry 失败与进程退出码已形成单一 fail-closed 契约",
        )


def check_activation_token_only_contract(checks: List[dict]) -> None:
    """Agent-facing migration content must expose activation-token authentication only."""
    problems: List[str] = []
    legacy = re.compile(
        r"AK/SK|Access[ _-]?Key|Secret[ _-]?Key",
        flags=re.IGNORECASE,
    )
    paths = [ROOT / "SKILL.md"]
    paths.extend(sorted((ROOT / "references").rglob("*.md")))
    for path in paths:
        for line_number, line in enumerate(
            read_contract_source(path).splitlines(),
            start=1,
        ):
            if legacy.search(line):
                problems.append(
                    f"{path.relative_to(ROOT)}:{line_number}: "
                    "仍包含旧云账号凭证模式"
                )

    required = {
        "references/workflows/import-source.md": [
            "activation token created by the user in the SMC Console",
            "`detect_credentials`",
            "`configure_credentials`",
            "SMC Console",
        ],
        "tests/test_activation_token_only_docs.py": [
            "test_agent_facing_markdown_has_no_legacy_cloud_credential_mode",
            "test_permission_error_routes_through_activation_token_commands",
            "test_runtime_guidance_has_no_raw_host_command_guidance",
        ],
    }
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少激活码唯一认证契约 {needle}")

    if problems:
        _fail(checks, "activation_token_only.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "activation_token_only.contract",
            "Agent 面向文档和错误处理仅保留 SMC 激活码认证路径",
        )


def check_document_drift_contract(checks: List[dict]) -> None:
    """Keep safety-critical parameters and FAQ ownership aligned across code/docs."""
    required = {
        "scripts/smc_ops.py": [
            "def _validate_net_mode(net_mode: int)",
            "net_mode 仅支持 0（公网）或 2（私网 VPC）",
            "def _validate_network_parameters(",
            "PRIVATE_NETWORK_PARAMETERS_REQUIRED",
            "PUBLIC_NETWORK_PARAMETER_CONFLICT",
            "_validate_network_parameters(net_mode, vpc_id, vswitch_id)",
            'normalized.setdefault("vpc_id", "")',
            '"vpc_id": vpc_id or ""',
        ],
        "tests/test_smc_ops.py": [
            "test_create_job_rejects_unknown_net_mode_before_api_calls",
            "test_create_job_requires_complete_private_network_before_api_calls",
            "test_create_job_rejects_private_fields_in_public_mode",
            "test_estimate_cost_requires_complete_private_network",
            "test_estimate_cost_binds_private_network_parameters",
            "test_modify_job_rejects_unknown_net_mode_before_api_calls",
            "test_modify_job_requires_mode_with_private_network_fields",
        ],
        "tests/test_registry_ops.py": [
            "test_cost_gate_rejects_required_parameter_missing_from_estimate",
        ],
        "references/workflows/stage-2-feasibility.md": [
            "Public transfer (`net_mode:0`) is the safe default",
            "both exact `vpc_id` and",
            "part of the cost-confirmation fingerprint",
            "never prepend or append it",
        ],
        "references/workflows/shrink-scenario.md": [
            'requires `"test_run": "only_test"` for this disk-shrink workflow',
            "return to Guided Migration Stage 2",
        ],
        "references/workflows/import-source.md": [
            "activation token created by the user in the SMC Console",
        ],
        "references/ram-policies.md": [
            "SMC Core Permissions (7 actions)",
            "The Skill does not call token lifecycle APIs",
        ],
        "references/notices.md": [
            "Alibaba Cloud ECS images",
            "physical machines / virtual machines / cloud servers from other platforms",
            "same-account cross-region ECS server migration",
            "cross-account ECS server migration",
            "The source remains independently available",
            "render only its returned",
            "Do not add hand-calculated duration or bandwidth claims",
        ],
        "references/workflows/stage-1-intent.md": [
            "Migrate Alibaba Cloud ECS servers across regions or accounts",
            "does not rewrite, replace, overwrite",
            "Alibaba Cloud same-account / cross-region migration",
            "Alibaba Cloud cross-account migration",
        ],
        "SKILL.md": [
            "Migration is copy, not move",
            "物理机、虚拟机、云主机或 ECS 迁移到阿里云",
            "支持跨平台、ECS 跨地域和跨账号迁移",
            "cross-platform, same-account cross-region, and cross-account ECS scenarios",
            "Never describe cross-region ECS server migration as unsupported cloning",
        ],
        "scripts/smc_ops.py": [
            "| 目标类型 | ECS 镜像（Image） |",
            "| Target type | ECS image (Image) |",
        ],
        "references/workflows/faq-quick.md": [
            "routing index only",
            "contains no authoritative FAQ answers",
            "`answer_smc_faq` command card",
            "natural-language `question`",
            "Never read the packaged",
        ],
    }
    problems: List[str] = []
    for rel, needles in required.items():
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: 文件不存在")
            continue
        text = read_contract_source(path)
        for needle in needles:
            if needle not in text:
                problems.append(f"{rel}: 缺少 {needle}")

    forbidden_by_path = {
        "references/workflows/shrink-scenario.md": [
            "NetMode: 1",
            "the only valid value",
            "auto_test_run",
        ],
        "references/workflows/import-source.md": ["by creating an access token"],
        "references/notices.md": [
            "few CNY",
            "0.8 CNY",
            "traffic is ~2%",
            "images or instances",
        ],
        "references/workflows/stage-4-migration.md": [
            "actual chargeable traffic ~2%",
            "actual cost is typically very low",
        ],
        "references/ram-policies.md": [
            '"smc:DeleteSourceServer"',
            '"smc:DeleteReplicationJob"',
            '"smc:ModifyReplicationJobAttribute"',
            '"smc:ListAccessTokens"',
            '"smc:CreateAccessToken"',
            '"smc:DisableAccessToken"',
            '"smc:DeleteAccessToken"',
            "target_type=Instance",
        ],
        "references/workflows/stage-7-report.md": ["<TargetType>"],
        "SKILL.md": ["跨地域 ECS 实例克隆"],
    }
    for rel, needles in forbidden_by_path.items():
        text = read_contract_source(ROOT / rel)
        for needle in needles:
            if needle in text:
                problems.append(f"{rel}: 仍包含漂移内容 {needle}")

    agent_docs = [
        ROOT / "SKILL.md",
        *sorted((ROOT / "references").rglob("*.md")),
    ]
    for path in agent_docs:
        text = read_contract_source(path)
        if re.search(r"\brehearsal\b", text, flags=re.IGNORECASE):
            problems.append(f"{path.relative_to(ROOT)}: 仍包含旧流程术语 rehearsal")

    if problems:
        _fail(checks, "document_drift.contract", "; ".join(problems))
    else:
        _ok(
            checks,
            "document_drift.contract",
            "NetMode、激活码、费用、目标类型与服务器复制概念已固化，FAQ 权威答案由 Bundle 提供",
        )


def main() -> int:
    checks: List[dict] = []
    check_frontmatter(checks)
    check_platform_skill_schema(checks)
    check_skill_md_lines(checks)
    check_progressive_disclosure_contract(checks)
    check_command_registry_contract(checks)
    check_cost_gate_prominence(checks)
    check_reference_toc(checks)
    check_no_cross_reference(checks)
    check_requirements_pin(checks)
    check_apis_vs_ram(checks)
    check_license_file(checks)
    check_no_sshpass_p(checks)
    check_client_token(checks)
    check_command_whitelist(checks)
    check_silent_redaction_contract(checks)
    check_repair_postcondition_contract(checks)
    check_shrink_evaluator_contract(checks)
    check_prepare_diagnosis_contract(checks)
    check_smc_request_entry_contract(checks)
    check_typed_next_step_contract(checks)
    check_command_effect_availability_contract(checks)
    check_registry_transaction_lock_contract(checks)
    check_mutation_receipt_contract(checks)
    check_monitoring_cron_contract(checks)
    check_no_job_wait_guidance(checks)
    check_windows_wrapper_guidance(checks)
    check_posix_launcher_contract(checks)
    check_output_templates(checks)
    check_user_output_ownership_contract(checks)
    check_registry_contract(checks)
    check_workflow_fail_closed_contract(checks)
    check_connection_credential_contract(checks)
    check_job_mode_contract(checks)
    check_single_guided_migration_contract(checks)
    check_generic_agent_bounded_orchestration_contract(checks)
    check_terminal_delivery_order_contract(checks)
    check_phase_three_on_demand_contract(checks)
    check_phase_four_progressive_command_contract(checks)
    check_performance_trajectory_contract(checks)
    check_source_region_contract(checks)
    check_list_sources_output_contract(checks)
    check_list_jobs_scope_contract(checks)
    check_source_analysis_registry_contract(checks)
    check_test_run_performance_contract(checks)
    check_client_log_diagnosis_contract(checks)
    check_client_recovery_contract(checks)
    check_dependency_bootstrap_contract(checks)
    check_cli_module_boundaries(checks)
    check_runtime_architecture(checks)
    check_cli_result_contract(checks)
    check_activation_token_only_contract(checks)
    check_knowledge_bundle_contract(checks)
    check_legacy_knowledge_retirement_contract(checks)
    check_document_drift_contract(checks)

    as_json = "--json" in sys.argv
    failed = [c for c in checks if not c["ok"]]

    if as_json:
        print(json.dumps({"checks": checks, "failed": len(failed)},
                         ensure_ascii=False, indent=2))
    else:
        for c in checks:
            mark = "✅" if c["ok"] else "❌"
            print(f"{mark} {c['name']}: {c['message']}")
        print()
        if failed:
            print(f"❌ FAIL: {len(failed)} / {len(checks)} 项不通过")
        else:
            print(f"✅ PASS: {len(checks)} / {len(checks)} 项全部通过")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
