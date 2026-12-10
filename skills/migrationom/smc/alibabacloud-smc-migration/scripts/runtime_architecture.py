"""Development-only checks for the launcher implementation dependency graph."""

from __future__ import annotations

import ast
import builtins
import symtable
from pathlib import Path

from validation_sources import IMPLEMENTATION_MODULES


ENTRY_MODULES = {"smc_ops", "registry_ops"}
FOUNDATION_DEPENDENCIES = {
    "command_registry": set(),
    "workflow_state": set(),
    "migration_constants": set(),
    "migration_common": set(),
    "runtime_logging": set(),
    "redaction": set(),
    "cli_args": set(),
    "cli_runtime": set(),
    "result_contract": {"command_registry"},
    "operation_confirmation": {"command_registry"},
    "registry_store": {"file_lock", "monitor_guard"},
    "registry_service": {
        "registry_store", "workflow_state", "credential_store",
        "cost_confirmation", "time_display",
    },
    "roa_client": {"runtime_logging"},
    "credential_ops": {"roa_client", "host_validation", "runtime_logging"},
    "host_validation": {"migration_constants"},
    "host_execution": {"host_validation", "migration_constants", "runtime_logging"},
}


def _imports(tree: ast.AST) -> set:
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
    return modules


def _undefined_globals(source: str, filename: str) -> set:
    table = symtable.symtable(source, filename, "exec")
    defined = {
        symbol.get_name() for symbol in table.get_symbols()
        if symbol.is_assigned() or symbol.is_imported()
    } | set(dir(builtins)) | {"__file__", "__name__", "__package__", "__doc__"}
    missing = set()

    def visit(scope):
        missing.update(
            symbol.get_name() for symbol in scope.get_symbols()
            if symbol.is_global() and symbol.is_referenced()
            and symbol.get_name() not in defined
        )
        for child in scope.get_children():
            visit(child)

    visit(table)
    return missing


def architecture_problems(scripts: Path) -> list:
    """Inspect actual files without importing runtime code or accessing state."""
    sources = {path.stem: path.read_text(encoding="utf-8") for path in scripts.glob("*.py")}
    trees = {name: ast.parse(source) for name, source in sources.items()}
    graph = {name: _imports(tree) & sources.keys() for name, tree in trees.items()}
    problems = []
    visited = set()
    stack = []

    def visit(name):
        if name in stack:
            problems.append("循环依赖: " + " -> ".join(stack + [name]))
            return
        if name in visited:
            return
        visited.add(name)
        stack.append(name)
        for dependency in sorted(graph.get(name, ())):
            visit(dependency)
        stack.pop()

    for name in sorted(ENTRY_MODULES):
        if name not in sources:
            problems.append(f"缺少 CLI 入口: {name}")
        visit(name)

    extracted = {
        Path(filename).stem
        for files in IMPLEMENTATION_MODULES.values() for filename in files
    }
    for name in sorted(extracted - visited):
        problems.append(f"实现模块未被入口导入或不存在: {name}")

    for name in sorted(visited & sources.keys()):
        dependencies = graph[name]
        if name not in ENTRY_MODULES and dependencies & ENTRY_MODULES:
            problems.append(f"{name}: 实现模块禁止反向导入 CLI")
        if name in FOUNDATION_DEPENDENCIES:
            unexpected = dependencies - FOUNDATION_DEPENDENCIES[name]
            if unexpected:
                problems.append(f"{name}: 基础层依赖越界 {sorted(unexpected)}")
        if name == "workflow_state":
            unexpected = _imports(trees[name]) - {"__future__", "hashlib", "json", "re", "typing"}
            if unexpected:
                problems.append(f"{name}: 纯状态规则禁止 IO/时钟依赖 {sorted(unexpected)}")
        if name in extracted | ENTRY_MODULES:
            for missing in sorted(_undefined_globals(sources[name], name)):
                problems.append(f"{name}: 未定义全局引用 {missing}")

        aliases = {}
        for node in ast.walk(trees[name]):
            if isinstance(node, ast.Import):
                aliases.update((item.asname or item.name, item.name) for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                aliases.update((item.asname or item.name, f"{node.module}.{item.name}") for item in node.names)
        for node in ast.walk(trees[name]):
            if name in extracted and isinstance(node, ast.FunctionDef) and node.name == "main":
                problems.append(f"{name}: 内部模块禁止新增 CLI main")
            if name in extracted and isinstance(node, ast.Compare) and any(
                isinstance(part, ast.Constant) and part.value == "__main__"
                for part in node.comparators
            ):
                problems.append(f"{name}: 内部模块禁止直接执行入口")
            if not isinstance(node, ast.Call):
                continue
            called = ast.unparse(node.func)
            root, separator, tail = called.partition(".")
            called = aliases.get(root, root) + (separator + tail if separator else "")
            process_call = called in {"os.system", "os.popen"} or called.startswith(
                ("subprocess.", "os.exec", "os.spawn")
            ) and called not in {"subprocess.TimeoutExpired", "subprocess.CalledProcessError"}
            if process_call and name != "host_execution":
                problems.append(f"{name}:{node.lineno}: 进程执行必须通过 host_execution ({called})")
    return problems
