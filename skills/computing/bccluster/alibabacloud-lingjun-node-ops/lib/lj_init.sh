#!/usr/bin/env bash
# lib/lj_init.sh
# B-1 Pre-Execution Self-Check 一站式启动器
#
# 用法（agent 每次 bash 调用 prefix）:
#   source "$LJ_SKILL_DIR/lib/lj_init.sh" && <你的命令>
#
# 一行完成 3 件事：
#   ① source 核心 lib（i18n / aliyun-call / aliyun-guard）
#   ② lazy stubs（query / safe_mutate / safe_mutate_oneshot / poll_task）
#   ③ type 自检 + AI-mode enable + set-user-agent + HITL 状态输出
#
# Shell 兼容：bash / zsh / POSIX sh（多 fallback 探测 lib 路径）
# 失败模式：任一环节 fail → stderr 输出 `❌ B-1 init failure: <原因>` + return 1

# 1. 多 fallback 探测 lib 目录
_lj_resolve_lib_dir() {
  # Try 1: LJ_SKILL_DIR env var
  if [ -n "${LJ_SKILL_DIR:-}" ] && [ -r "$LJ_SKILL_DIR/lib/core/aliyun-call.sh" ]; then
    echo "$LJ_SKILL_DIR/lib"; return 0
  fi
  # Try 2: BASH_SOURCE
  if [ -n "${BASH_SOURCE:-}" ] && [ -n "${BASH_SOURCE[0]:-}" ] && [ -r "${BASH_SOURCE[0]}" ]; then
    (cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); return 0
  fi
  # Try 3: zsh %N
  if [ -n "${ZSH_VERSION:-}" ]; then
    _lj_zsh_script="$(eval 'printf "%s" "${(%):-%N}"' 2>/dev/null)"
    if [ -n "$_lj_zsh_script" ] && [ -r "$_lj_zsh_script" ]; then
      (cd "$(dirname "$_lj_zsh_script")" && pwd)
      unset _lj_zsh_script
      return 0
    fi
    unset _lj_zsh_script
  fi
  # Try 4: cwd 有 lib/core/aliyun-call.sh
  if [ -r "./lib/core/aliyun-call.sh" ]; then
    (cd "./lib" && pwd); return 0
  fi
  # Try 5: cwd 就是 lib 目录
  if [ -r "./core/aliyun-call.sh" ] && [ -r "./lj_init.sh" ]; then
    pwd; return 0
  fi
  return 1
}

_lj_lib_dir="$(_lj_resolve_lib_dir)"
unset -f _lj_resolve_lib_dir 2>/dev/null

if [ -z "$_lj_lib_dir" ]; then
  echo "❌ B-1 init failure: 无法定位 lib 目录" >&2
  echo "    候选探测全部失败：LJ_SKILL_DIR / BASH_SOURCE / ZSH / ./lib / ." >&2
  echo "    解决方法：export LJ_SKILL_DIR=/path/to/skill 或 cd 到 skill 根目录后再 source" >&2
  unset _lj_lib_dir
  return 1 2>/dev/null || exit 1
fi

# Export LJ_SKILL_DIR
export LJ_SKILL_DIR="${LJ_SKILL_DIR:-$(dirname "$_lj_lib_dir")}"

# 清除所有 *_LOADED 守卫，确保 terminal 复用时可幂等 re-source
unset SAFE_ALIYUN_LOADED LJ_ALIYUN_GUARD_LOADED \
      LJ_QUERY_LOADED SAFE_MUTATE_LOADED TASK_POLL_LOADED \
      LJ_I18N_LOADED 2>/dev/null

# Eager source: i18n → aliyun-call → aliyun-guard（guard 必须最后，定义 aliyun() wrapper）
for _f in lib/core/i18n.sh \
          lib/core/aliyun-call.sh \
          lib/core/aliyun-guard.sh; do
  if [ ! -r "$LJ_SKILL_DIR/$_f" ]; then
    echo "❌ B-1 init failure: $_f 不可读 → $LJ_SKILL_DIR/$_f" >&2
    unset _lj_lib_dir _f
    return 1 2>/dev/null || exit 1
  fi
  . "$LJ_SKILL_DIR/$_f" >/dev/null 2>&1
done
unset _f

# Lazy stubs: 首次调用时 source 对应 lib 并执行
_lj_lazy_lib() {
  local f="$1"; shift
  local _root="${LJ_SKILL_DIR:-}"
  if [ ! -r "$_root/$f" ]; then
    echo "❌ lazy load: $f 不可读 → $_root/$f" >&2; return 1
  fi
  . "$_root/$f"
}

# query stub
if ! type query >/dev/null 2>&1; then
  query() { _lj_lazy_lib lib/query/query.sh && query "$@"; }
fi

safe_mutate() { _lj_lazy_lib lib/core/mutate-runner.sh && safe_mutate "$@"; }
safe_mutate_oneshot() { _lj_lazy_lib lib/core/mutate-runner.sh && safe_mutate_oneshot "$@"; }
poll_task() { _lj_lazy_lib lib/core/task-poll.sh && poll_task "$@"; }

# Type 自检
for _fn in _lj_t _lj_state_t safe_aliyun query safe_mutate safe_mutate_oneshot poll_task aliyun; do
  if ! type "$_fn" >/dev/null 2>&1; then
    echo "❌ B-1 init failure: 函数 $_fn 未定义" >&2
    unset _lj_lib_dir _fn
    return 1 2>/dev/null || exit 1
  fi
done
unset _fn

# 额外严判: aliyun 必须是 bash function (guard 生效), 不是 PATH binary
case "$(command -v aliyun)" in
  */*)
    echo "❌ B-1 init failure: aliyun guard wrapper 未生效 (检测到 PATH binary 直通)" >&2
    unset _lj_lib_dir
    return 1 2>/dev/null || exit 1
    ;;
esac

# Observability: session-id + UA template (2026-08-25, replaces the deprecated configure-level mode; aligns with platform static-scan SA-2.11)
#   SESSION_ID: 32 lowercase hex chars, no hyphen, no prefix; generated once per session;
#   UA template: AlibabaCloud-Agent-Skills/alibabacloud-lingjun-node-ops/<SESSION_ID>;
#   safe_aliyun injects --user-agent into every aliyun command (lib/core/aliyun-call.sh).
if [ -z "${LJ_SESSION_ID:-}" ]; then
  LJ_SESSION_ID=$(openssl rand -hex 16 2>/dev/null | tr 'A-F' 'a-f')
  if [ -z "$LJ_SESSION_ID" ]; then
    LJ_SESSION_ID=$(uuidgen 2>/dev/null | tr -d '-' | tr 'A-F' 'a-f' | cut -c1-32)
  fi
fi
export LJ_SESSION_ID
export LJ_USER_AGENT="AlibabaCloud-Agent-Skills/alibabacloud-lingjun-node-ops/${LJ_SESSION_ID}"

# 清理
unset _lj_lib_dir

# 平台探测 (LJ_PLATFORM)
if [ -z "${LJ_PLATFORM:-}" ]; then
  case "$LJ_SKILL_DIR" in
    */.qoder/skills/*)  LJ_PLATFORM="qoder" ;;
    *)                  LJ_PLATFORM="text"  ;;
  esac
  export LJ_PLATFORM
fi

# 语言探测 (LJ_LANG)
if [ -z "${LJ_LANG:-}" ]; then
  LJ_LANG=zh
fi
case "$LJ_LANG" in zh|en) ;; *) LJ_LANG=zh ;; esac
export LJ_LANG

# 自动输出 HITL 状态
_lj_hitl_file="$HOME/.lingjun/hitl-required.json"
echo "===HITL_STATUS==="
if [ -f "$_lj_hitl_file" ]; then
  _lj_hitl_size=$(wc -c < "$_lj_hitl_file" 2>/dev/null | tr -d ' ')
  if [ -n "$_lj_hitl_size" ] && [ "$_lj_hitl_size" -gt 2 ]; then
    echo "EXISTS file=$_lj_hitl_file size=${_lj_hitl_size}B"
    echo "----- content -----"
    cat "$_lj_hitl_file" 2>/dev/null
    echo "----- end -----"
  else
    echo "NONE (file empty)"
  fi
else
  echo "NONE"
fi
echo "===END_HITL_STATUS==="
unset _lj_hitl_file _lj_hitl_size

return 0 2>/dev/null || exit 0
