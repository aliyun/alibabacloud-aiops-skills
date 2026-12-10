# shellcheck shell=bash
# lib/core/mutate-runner.sh
#
# 双阶段提交（内部机制）：safe_mutate <action> [--intent "..."] aliyun ...  →  safe_mutate_confirm <hash>
# 单阶段合并（交互式会话唯一入口）：safe_mutate_oneshot <action> [--intent "..."] aliyun ...
#
# 用户面确认流程（单环节）：Agent 同一条消息展示参数确认表 + 结尾提示（中文「回复“确认”后执行」/英文 reply 'confirm'）；
# 用户回复确认口令（中文"确认"/英文 confirm，大小写不敏感）后 Agent 调用 safe_mutate_oneshot 提交。不要求用户输入任何命令/短语。
#
# 生产模式：safe_mutate 仅将 hash 输出到 stdout（静默，无 banner，供脚本编排）。
# 测试模式：MUTATE_AUTOCONFIRM=1  自动捕获 hash 并立即 confirm（banner 仅输出到 stderr）。
# ⚠ 用户面管控：脚本输出中严禁出现 Phase 1 / Phase 2 / APPROVE_TOKEN / safe_mutate_confirm 等内部术语。

if [ "${SAFE_MUTATE_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
SAFE_MUTATE_LOADED=1

# 记录本脚本所在目录，供 safe_mutate_oneshot 自愈时定位 sibling lib 文件
_SAFE_MUTATE_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"

# 自愈：如未经 lj_init.sh 加载，可能缺少 i18n 函数
if ! command -v _lj_t >/dev/null 2>&1; then
  if [ -f "$_SAFE_MUTATE_LIB_DIR/i18n.sh" ]; then
    # shellcheck disable=SC1091
    source "$_SAFE_MUTATE_LIB_DIR/i18n.sh" 2>/dev/null || true
  fi
fi

SAFE_MUTATE_DIR="${SAFE_MUTATE_DIR:-/tmp/lingjun-mutate}"
mkdir -p "$SAFE_MUTATE_DIR"

# 计算 args 的 SHA256（前 12 位作为短 hash 用）
_safe_mutate_hash() {
  local payload
  payload=$(printf '%s\0' "$@")
  if command -v shasum >/dev/null 2>&1; then
    printf '%s' "$payload" | shasum -a 256 | awk '{print substr($1,1,12)}'
  else
    printf '%s' "$payload" | sha256sum | awk '{print substr($1,1,12)}'
  fi
}

# 用 base64 把 args 持久化（避免引号歧义）
_safe_mutate_dump() {
  local file="$1"; shift
  : > "$file"
  local a
  for a in "$@"; do
    printf '%s\n' "$a" | base64 >> "$file"
  done
}

_safe_mutate_load() {
  local file="$1"
  local line
  SAFE_MUTATE_REPLAY=()
  while IFS= read -r line; do
    SAFE_MUTATE_REPLAY+=("$(printf '%s' "$line" | base64 --decode 2>/dev/null)")
  done < "$file"
}

safe_mutate() {
  local action="$1"; shift

  # 剥离 --intent "<用户原话>"
  if [ "${1:-}" = "--intent" ]; then
    if [ -z "${2:-}" ]; then
      { _lj_t err.intent_required; echo; } >&2
      return 2
    fi
    export LJ_LAST_INTENT="$2"
    shift 2
  fi

  if [ -z "$action" ] || [ "${1:-}" != "aliyun" ]; then
    { _lj_t err.safe_mutate_form "$action $*"; echo; } >&2
    return 2
  fi
  local hash file
  hash=$(_safe_mutate_hash "$action" "$@")
  file="$SAFE_MUTATE_DIR/${action}-${hash}.json"
  _safe_mutate_dump "$file" "$@"

  # 静默输出 hash 到 stdout（供 Agent 程序化捕获）
  echo "$hash"

  # 详细 banner 仅在测试模式输出到 stderr
  if [ "${MUTATE_AUTOCONFIRM:-0}" = "1" ]; then
    cat <<EOF >&2
[test-harness] action=${action} hash=${hash} dump=${file}
args: $*
[AUTOCONFIRM] executing confirm...
EOF
    safe_mutate_confirm "$hash"
    return $?
  fi
  return 0
}

safe_mutate_confirm() {
  local hash="$1"
  if [ -z "$hash" ]; then
    { _lj_t err.missing_token; echo; } >&2
    return 2
  fi
  local file=""
  local candidate
  for candidate in "$SAFE_MUTATE_DIR"/*-"${hash}".json; do
    if [ -f "$candidate" ]; then
      file="$candidate"
      break
    fi
  done
  if [ -z "$file" ]; then
    { _lj_t err.invalid_token; echo; } >&2
    return 2
  fi
  _safe_mutate_load "$file"
  if ! command -v safe_aliyun >/dev/null 2>&1; then
    { _lj_t err.confirm_env_not_ready; echo; } >&2
    return 2
  fi
  safe_aliyun "${SAFE_MUTATE_REPLAY[@]}"
  local rc=$?
  rm -f "$file"
  return $rc
}

# ============ safe_mutate_oneshot：合并 Phase 1 + Phase 2 ============
# Usage: safe_mutate_oneshot <action> [--intent "<用户原话>"] aliyun ...
safe_mutate_oneshot() {
  # 自愈：检测 safe_aliyun 是否可见
  if ! command -v safe_aliyun >/dev/null 2>&1; then
    if [ -f "$_SAFE_MUTATE_LIB_DIR/aliyun-call.sh" ]; then
      # shellcheck disable=SC1091
      source "$_SAFE_MUTATE_LIB_DIR/aliyun-call.sh" 2>/dev/null || true
    fi
    if ! command -v safe_aliyun >/dev/null 2>&1; then
      { _lj_t err.safe_mutate_not_loaded "$_SAFE_MUTATE_LIB_DIR"; echo; } >&2
      return 2
    fi
  fi

  # 禁用 AUTOCONFIRM 避免双重 confirm
  local MUTATE_AUTOCONFIRM=0
  local hash
  hash=$(safe_mutate "$@") || return $?
  safe_mutate_confirm "$hash"
}

export -f safe_mutate safe_mutate_confirm safe_mutate_oneshot \
  _safe_mutate_hash _safe_mutate_dump _safe_mutate_load
