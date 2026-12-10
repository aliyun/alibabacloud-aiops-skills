# shellcheck shell=bash
# lib/core/aliyun-guard.sh
#
# B+C 闸门: wrap `aliyun` 命令, 拦截 agent 裸调 eflo-controller 时的两类违规
#   B. API 白名单 + 拒绝 CamelCase action name
#   C. 单 session 单 Region lock (mtime 失效)
#
# 仅拦截 `aliyun eflo-controller <action>` 形态; 其他命名空间 (configure / bssopenapi /
# resourcemanager / help / --list / --help) 透传不影响.
#
# 失败模式: 拒绝时 return 3 + stderr 含 "❌ guard:" + 写 hitl-required.json.
# safe-aliyun classify 识别 "❌ guard:" 为 fatal, 不重试.
#
# Region lock 切换: rm $HOME/.lingjun/session-region.lock 或等待 1h 自动失效.

if [ "${LJ_ALIYUN_GUARD_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
LJ_ALIYUN_GUARD_LOADED=1

# 25 个 action 白名单（只读 13 + 变更 12）
# 只读: list-clusters describe-cluster list-cluster-nodes describe-node
#        list-cluster-hyper-nodes describe-hyper-node list-node-groups describe-node-group
#        list-images describe-task describe-regions describe-invocations list-tag-resources
# 变更: stop-nodes reboot-nodes reimage-nodes change-node-types report-node-status
#        approve-operation run-command stop-invocation
#        update-node-group tag-resources untag-resources change-resource-group
#        （change-node-group 节点转移分组归属 scaling skill；send-file 已移除，均不在本白名单）
LJ_GUARD_WHITELIST="list-clusters describe-cluster list-cluster-nodes describe-node \
list-cluster-hyper-nodes describe-hyper-node list-node-groups describe-node-group \
list-images describe-task describe-regions describe-invocations list-tag-resources \
stop-nodes reboot-nodes reimage-nodes change-node-types report-node-status \
approve-operation run-command stop-invocation \
update-node-group tag-resources untag-resources change-resource-group"

LJ_REGION_LOCK_FILE="${LJ_REGION_LOCK_FILE:-$HOME/.lingjun/session-region.lock}"
LJ_REGION_LOCK_TTL="${LJ_REGION_LOCK_TTL:-3600}"

# 写 hitl-required.json
_lj_guard_write_hitl() {
  local code="$1" detail="$2"
  local hitl_file="$HOME/.lingjun/hitl-required.json"
  mkdir -p "$(dirname "$hitl_file")" 2>/dev/null || return 0
  printf '{"schema_version":1,"violation_code":"%s","created_at":"%s","detail":"%s","hitl_required":"Agent 必须立即向用户披露并请用户决策"}\n' \
    "$code" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$detail" \
    > "$hitl_file" 2>/dev/null || true
}

_lj_guard_is_whitelisted() {
  case " $LJ_GUARD_WHITELIST " in
    *" $1 "*) return 0 ;;
    *) return 1 ;;
  esac
}

_lj_guard_is_camelcase() {
  case "$1" in
    *[A-Z]*) return 0 ;;
    *) return 1 ;;
  esac
}

# CamelCase → kebab-case (例 ListClusters → list-clusters)
_lj_guard_camel_to_kebab() {
  printf '%s' "$1" | sed -E 's/([a-z0-9])([A-Z])/\1-\2/g' | tr '[:upper:]' '[:lower:]'
}

_lj_guard_extract_region() {
  local prev="" arg
  for arg in "$@"; do
    if [ "$prev" = "--region" ]; then echo "$arg"; return 0; fi
    prev="$arg"
  done
  return 1
}

# 读 lock (mtime 失效则清掉返回空); 兼容 macOS (-f %m) 与 Linux (-c %Y)
_lj_guard_read_region_lock() {
  [ -r "$LJ_REGION_LOCK_FILE" ] || return 1
  local now mtime age
  now=$(date +%s)
  mtime=$(stat -f %m "$LJ_REGION_LOCK_FILE" 2>/dev/null || stat -c %Y "$LJ_REGION_LOCK_FILE" 2>/dev/null)
  [ -n "$mtime" ] || return 1
  age=$(( now - mtime ))
  if [ "$age" -gt "$LJ_REGION_LOCK_TTL" ]; then
    rm -f "$LJ_REGION_LOCK_FILE" 2>/dev/null
    return 1
  fi
  cat "$LJ_REGION_LOCK_FILE" 2>/dev/null
}

_lj_guard_lock_region() {
  mkdir -p "$(dirname "$LJ_REGION_LOCK_FILE")" 2>/dev/null || return 0
  printf '%s' "$1" > "$LJ_REGION_LOCK_FILE" 2>/dev/null || true
}

# ========== 主 wrapper ==========
aliyun() {
  # 非 eflo-controller 命名空间一律透传 (bssopenapi / resourcemanager / configure / help ...)
  if [ "${1:-}" != "eflo-controller" ]; then
    command aliyun "$@"
    return $?
  fi

  local action="${2:-}"
  # 形如 `aliyun eflo-controller --help` 或空 → 透传给 CLI 自己处理
  if [ -z "$action" ] || [ "${action#--}" != "$action" ]; then
    command aliyun "$@"
    return $?
  fi

  # B-1: CamelCase 拒绝
  if _lj_guard_is_camelcase "$action"; then
    local kebab; kebab=$(_lj_guard_camel_to_kebab "$action")
    _lj_guard_write_hitl "GUARD_CAMELCASE_ACTION" \
      "agent 调 CamelCase action 'aliyun eflo-controller $action ...'; 应使用 kebab-case ($kebab)."
    {
      echo "❌ guard: action '$action' 是 CamelCase, API 使用 kebab-case"
      echo "   正确形式: $kebab"
      echo "   推荐用 wrapper: query <region> <subcmd>"
    } >&2
    return 3
  fi

  # B-2: 白名单检查
  if ! _lj_guard_is_whitelisted "$action"; then
    _lj_guard_write_hitl "GUARD_ACTION_NOT_IN_WHITELIST" \
      "agent 调白名单外 action: 'aliyun eflo-controller $action ...'."
    {
      echo "❌ guard: action '$action' 不在白名单内"
      echo "   合法 action 见 SKILL.md 白名单定义"
      echo "   推荐用 wrapper: query <region> <subcmd>"
    } >&2
    return 3
  fi

  # C: Region lock
  local region; region=$(_lj_guard_extract_region "$@")
  if [ -n "$region" ]; then
    local locked; locked=$(_lj_guard_read_region_lock)
    if [ -z "$locked" ]; then
      _lj_guard_lock_region "$region"
    elif [ "$locked" != "$region" ]; then
      _lj_guard_write_hitl "GUARD_REGION_MISMATCH" \
        "agent 试图切换 region: 本 session 已锁定 '$locked', 当前调用 '$region'."
      {
        echo "❌ guard: region mismatch"
        echo "   本 session 已锁定: $locked"
        echo "   当前请求 region:  $region"
        echo "   如需切换地域: rm $LJ_REGION_LOCK_FILE"
        echo "   或等待 ${LJ_REGION_LOCK_TTL}s 自动失效后重试."
      } >&2
      return 3
    fi
  fi

  command aliyun "$@"
}

export -f aliyun \
  _lj_guard_is_whitelisted _lj_guard_is_camelcase _lj_guard_camel_to_kebab \
  _lj_guard_extract_region _lj_guard_read_region_lock _lj_guard_lock_region \
  _lj_guard_write_hitl
