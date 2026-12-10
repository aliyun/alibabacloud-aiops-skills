# shellcheck shell=bash
# lib/core/task-poll.sh
#
# poll_task <region> <task_id> [cap_seconds] [interval_seconds]
#   轮询 eflo-controller describe-task 直到 execution_success / execution_fail / 超时
#   stdout：最后一次 describe-task 的 JSON 响应（成功或失败终态均输出）
#   rc=0  execution_success
#   rc=1  execution_fail
#   rc=2  超出 cap_seconds（INCOMPLETE，不视为 FAIL）
#   rc=3  非法入参或 describe-task 失败
#
# 标准化进度输出（默认行为，交互式会话的法定轮询方式）：
#   到 stderr 输出结构化卡片，IDE 前台终端实时滚动可见。
#   - 首次拿到非空 state 时打印完整卡片
#   - state 变化时打印「状态更新」卡片
#   - 其余每轮（默认 10s）心跳一行：耗时 + 状态
#   - 终态打印一行 ✅ / ❌ / ⏳ 摘要
#
# 业务上下文（环境变量，调用方按需传入）：
#   LJ_TASK_LABEL  — 业务标题。未设则退化为 "异步任务"
#
# 模式控制：
#   LJ_QUIET=1     — 完全静默（CI / 自动化脚本用）
#
# Retry 语义（信任底层）：
#   safe_aliyun 已内置 3 次 transient retry + fatal 立即 fail。
#   poll_task 拿到 rc != 0 一律视作"底层重试已用尽"，立即 return 3。

if [ "${TASK_POLL_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
TASK_POLL_LOADED=1

# 自愈：如未经 lj_init.sh 加载，可能缺少 i18n
if ! command -v _lj_t >/dev/null 2>&1; then
  _TP_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
  if [ -f "$_TP_LIB_DIR/i18n.sh" ]; then
    # shellcheck disable=SC1091
    source "$_TP_LIB_DIR/i18n.sh" 2>/dev/null || true
  fi
  unset _TP_LIB_DIR
fi

# 内部：格式化耗时
_poll_format_elapsed() {
  _lj_format_elapsed_t "$1"
}

# 内部：格式化耗时为 mm:ss 短形式
_poll_format_mmss() {
  local s="$1"
  printf '%d:%02d' "$((s / 60))" "$((s % 60))"
}

# 内部：原始 TaskState → 本地化名称
_poll_state_cn() {
  case "$1" in
    execution_success|success|Success)   _lj_t poll.state.completed ;;
    execution_fail|fail|Failed)          _lj_t poll.state.failed ;;
    execution_running|running|Running)   _lj_t poll.state.running ;;
    execution_pending|pending|Pending)   _lj_t poll.state.pending ;;
    waiting_to_run|waiting|Waiting)      _lj_t poll.state.queued ;;
    *)                                   _lj_t poll.state.unknown_prefix "$1" ;;
  esac
}

# 内部：打印完整卡片到 stderr
_poll_print_card() {
  local header="$1" tid="$2" state_text="$3" elapsed="$4"
  local label="${LJ_TASK_LABEL:-$(_lj_t poll.label_default)}"
  {
    echo ""
    if [ "$header" = "更新" ]; then
      printf '[ %s ]\n' "$(_lj_t poll.card_status_update)"
    else
      printf '[ %s ]\n' "${label}"
      echo "  $(_lj_t poll.card_task_id)  ${tid}"
    fi
    echo "  $(_lj_t poll.card_state)     ${state_text}"
    echo "  $(_lj_t poll.card_elapsed)   $(_poll_format_mmss "$elapsed")"
  } >&2
}

# 内部：打印心跳行到 stderr（逐轮一行，自解释格式）
_poll_print_heartbeat() {
  local state_text="$1" elapsed="$2"
  { _lj_t poll.heartbeat "$(_poll_format_mmss "$elapsed")" "$state_text"; echo; } >&2
}

poll_task() {
  local region="$1"
  local tid="$2"
  local cap="${3:-1200}"        # 默认 20 min 软上限（到限 HITL 继续/停止）
  local interval="${4:-10}"     # 默认 10s 一次
  local quiet="${LJ_QUIET:-0}"
  local label="${LJ_TASK_LABEL:-$(_lj_t poll.label_default)}"

  if [ -z "$region" ]; then
    _lj_t err.poll_region_empty >&2; echo >&2
    return 3
  fi
  if [ -z "$tid" ]; then
    _lj_t err.poll_taskid_empty >&2; echo >&2
    return 3
  fi
  if ! command -v safe_aliyun >/dev/null 2>&1; then
    _lj_t err.poll_safe_aliyun_missing >&2; echo >&2
    return 3
  fi

  local start now elapsed rc state resp last_resp=""
  local last_state="" last_output_ts=0 first_card_done=0
  start=$(date +%s)

  # 启动横幅：命令一跑起来终端立刻有可读输出，不等首次响应
  if [ "$quiet" != "1" ]; then
    { _lj_t poll.banner_start "$label" "$tid" "$interval" "$(_poll_format_mmss "$cap")"; echo; } >&2
  fi

  while :; do
    now=$(date +%s); elapsed=$((now - start))
    if [ "$elapsed" -ge "$cap" ]; then
      { _lj_t poll.terminal_soft_timeout "$label" "$(_poll_format_elapsed "$elapsed")"; echo; } >&2
      if [ -z "$last_resp" ]; then
        printf '{"TaskState":"unknown","TaskId":"%s","Note":"poll_task soft timeout with no successful describe-task response"}' "$tid"
      else
        printf '%s' "$last_resp"
      fi
      return 2
    fi

    resp=$(safe_aliyun aliyun eflo-controller describe-task \
      --endpoint "eflo-controller.${region}.aliyuncs.com" \
      --region "$region" \
      --task-id "$tid" 2>/dev/null)
    rc=$?

    if [ $rc -ne 0 ] || [ -z "$resp" ]; then
      { _lj_t poll.terminal_query_failed "$label" "$rc"; echo; } >&2
      if [ -z "$last_resp" ]; then
        printf '{"TaskState":"unknown","TaskId":"%s","Note":"poll_task describe-task failed; safe_aliyun retries exhausted"}' "$tid"
      else
        printf '%s' "$last_resp"
      fi
      return 3
    fi
    last_resp="$resp"

    state=$(printf '%s' "$resp" | jq -r '.TaskState // .State // empty' 2>/dev/null)

    case "$state" in
      execution_success|success|Success)
        { _lj_t poll.terminal_success "$label" "$(_poll_format_elapsed "$elapsed")"; echo; } >&2
        printf '%s' "$resp"
        return 0
        ;;
      execution_fail|fail|Failed)
        local fail_reason
        fail_reason=$(printf '%s' "$resp" | jq -r --arg fb "$(_lj_t poll.unknown_reason)" '.TaskResult // .Message // $fb' 2>/dev/null)
        if [ -z "$fail_reason" ]; then fail_reason="$(_lj_t poll.unknown_reason)"; fi
        { _lj_t poll.terminal_fail_with_reason "$label" "$(_poll_format_elapsed "$elapsed")" "$fail_reason"; echo; } >&2
        printf '%s' "$resp"
        return 1
        ;;
    esac

    # 中间状态：标准模式逐轮输出（卡片或心跳，每轮至少一行）
    if [ "$quiet" != "1" ] && [ -n "$state" ]; then
      # describe-task 可能耗时较长（重装期间实测 ~20s），重算耗时避免显示滞后
      now=$(date +%s); elapsed=$((now - start))
      local state_text
      state_text=$(_poll_state_cn "$state")
      if [ "$first_card_done" = "0" ]; then
        _poll_print_card "首次" "$tid" "$state_text" "$elapsed"
        first_card_done=1
        last_state="$state"
        last_output_ts="$now"
      elif [ "$state" != "$last_state" ]; then
        _poll_print_card "更新" "$tid" "$state_text" "$elapsed"
        last_state="$state"
        last_output_ts="$now"
      else
        _poll_print_heartbeat "$state_text" "$elapsed"
        last_output_ts="$now"
      fi
    fi

    sleep "$interval"
  done
}

export -f poll_task \
  _poll_format_elapsed _poll_format_mmss _poll_state_cn \
  _poll_print_card _poll_print_heartbeat
