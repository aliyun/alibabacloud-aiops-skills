"""Runtime logging: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import sys
import logging
from pathlib import Path


def _setup_logging() -> logging.Logger:
    """
    配置日志系统，输出到文件和控制台。
    日志文件位置：
        Linux/macOS: ~/.smc/logs/smc-migration.log
        Windows: %USERPROFILE%\\.smc\\logs\\smc-migration.log
    """
    logger = logging.getLogger("smc_migration")
    logger.setLevel(logging.DEBUG)

    # 避免重复添加 handler
    if logger.handlers:
        return logger

    # 日志文件路径（跨平台）
    if sys.platform == "win32":
        log_dir = Path(os.environ.get("USERPROFILE", "~")) / ".smc" / "logs"
    else:
        log_dir = Path.home() / ".smc" / "logs"

    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "smc-migration.log"

    # 日志格式
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # 文件 Handler（DEBUG 级别，记录所有信息）
    try:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception as e:
        # 文件日志失败时仅用控制台
        pass

    # 控制台仅输出真正的 CLI / runtime 错误；正常结果和已处理业务失败
    # 由 stdout 的单个 JSON envelope 表达，详细日志保留在文件中。
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.ERROR)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


log = _setup_logging()
