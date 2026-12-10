#!/usr/bin/env bash
# lib/lj_poll.sh — 异步任务前台轮询启动器（交互式会话专用）
#
# 目的：把「export LJ_SKILL_DIR=... && source lj_init.sh && LJ_TASK_LABEL=... poll_task ...」
#      的长命令收敛为一行短命令，终端回显干净可读：
#
#   bash "$HOME/.qoder/skills/alibabacloud-lingjun-node-ops/lib/lj_poll.sh" <region> <task_id> [中文操作名] [cap] [interval]
#
# 输出：进度全部走 stderr（启动横幅 → 卡片 → 逐轮心跳 → 终态摘要行），终端实时滚动；
#      终态 JSON 默认丢弃（LJ_POLL_JSON=1 时输出到 stdout）。
# rc：透传 poll_task（0=成功 1=失败 2=软超时 3=查询失败/入参错）。

set -u
_SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export LJ_SKILL_DIR="${LJ_SKILL_DIR:-$(dirname "$_SELF_DIR")}"
export LJ_LANG="${LJ_LANG:-zh}"
# shellcheck disable=SC1091
source "$LJ_SKILL_DIR/lib/lj_init.sh" >/dev/null 2>&1

region="${1:?用法: lj_poll.sh <region> <task_id> [中文操作名] [cap] [interval]}"
tid="${2:?缺少 task_id}"
label="${3:-}"
cap="${4:-1200}"
interval="${5:-10}"

if [ -n "$label" ]; then
  export LJ_TASK_LABEL="$label"
fi

if [ "${LJ_POLL_JSON:-0}" = "1" ]; then
  poll_task "$region" "$tid" "$cap" "$interval"
else
  poll_task "$region" "$tid" "$cap" "$interval" >/dev/null
fi
