"""Source groups for development checks after splitting CLI implementation.

These groups are used only by validation and source-contract tests. Runtime
dispatch imports implementation modules directly and never assembles source.
"""

from pathlib import Path


IMPLEMENTATION_MODULES = {
    "command_registry.py": (
        "operation_confirmation.py",
    ),
    "registry_ops.py": (
        "registry_service.py",
        "registry_store.py",
        "workflow_state.py",
    ),
    "smc_ops.py": (
        "client_logs.py",
        "client_operations.py",
        "completion_report.py",
        "connection_runtime.py",
        "credential_ops.py",
        "display_helpers.py",
        "entry_views.py",
        "faq_operations.py",
        "host_execution.py",
        "host_validation.py",
        "job_queries.py",
        "job_views.py",
        "migration_common.py",
        "migration_constants.py",
        "migration_costs.py",
        "migration_diagnosis.py",
        "migration_entry.py",
        "migration_jobs.py",
        "migration_monitor.py",
        "migration_plan.py",
        "migration_policy.py",
        "monitor_planning.py",
        "monitor_views.py",
        "mutation_receipts.py",
        "redaction.py",
        "registry_bridge.py",
        "report_views.py",
        "roa_client.py",
        "runtime_logging.py",
        "source_analysis.py",
        "source_api.py",
        "source_identity.py",
        "source_operations.py",
        "source_views.py",
        "target_verification.py",
    ),
}


def read_contract_source(path: Path, encoding: str = "utf-8") -> str:
    """Read an entry and its explicit implementation files for static checks."""
    source = path.read_text(encoding=encoding)
    if path.parent.name != "scripts":
        return source
    for name in IMPLEMENTATION_MODULES.get(path.name, ()):
        implementation = path.with_name(name)
        source += f"\n\n# Implementation: {name}\n"
        source += implementation.read_text(encoding=encoding)
    return source
