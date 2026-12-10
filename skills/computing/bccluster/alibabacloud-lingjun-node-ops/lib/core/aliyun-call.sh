# shellcheck shell=bash
# lib/core/aliyun-call.sh
#
# safe_aliyun: 阿里云 CLI 通用包装，落地 SKILL.md 「Transient Failure Retry (MANDATORY)」硬规则。
#   - 白名单（瞬时错误）：网络/5xx/Throttling -> 指数退避重试，最多 3 次
#   - 黑名单（业务/认证/参数错）：立即返回非 0
#   - cn-wulanchabu-test-6 测试地域：自动为 aliyun 命令注入 --insecure（如未显式给出）
#   - 审计日志：每次 mutating action 记录到 $HOME/.lingjun/audit.log
#   - i18n：错误消息走 _lj_t（如已加载）
#
# 用法：
#   safe_aliyun aliyun eflo-controller list-clusters --region cn-wulanchabu \
#     --endpoint eflo-controller.cn-wulanchabu.aliyuncs.com

if [ "${SAFE_ALIYUN_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
SAFE_ALIYUN_LOADED=1

# 自愈：如未经 lj_init.sh 加载，可能缺少 i18n
_SAFE_ALIYUN_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
if ! command -v _lj_t >/dev/null 2>&1; then
  if [ -f "$_SAFE_ALIYUN_LIB_DIR/i18n.sh" ]; then
    # shellcheck disable=SC1091
    source "$_SAFE_ALIYUN_LIB_DIR/i18n.sh" 2>/dev/null || true
  fi
fi

SAFE_ALIYUN_MAX_RETRIES="${SAFE_ALIYUN_MAX_RETRIES:-3}"
SAFE_ALIYUN_BASE_DELAY="${SAFE_ALIYUN_BASE_DELAY:-2}"
SAFE_ALIYUN_THROTTLE_DELAY="${SAFE_ALIYUN_THROTTLE_DELAY:-60}"
SAFE_ALIYUN_TEST_REGION="${SAFE_ALIYUN_TEST_REGION:-cn-wulanchabu-test-6}"
SAFE_ALIYUN_AUDIT_DIR="${SAFE_ALIYUN_AUDIT_DIR:-$HOME/.lingjun}"
SAFE_ALIYUN_AUDIT_LOG="${SAFE_ALIYUN_AUDIT_DIR}/audit.log"

# 10 个变更 action（对应 node-ops 9 大场景；change-node-group 节点转移分组归属 scaling skill，send-file 已移除）
_SAFE_ALIYUN_MUTATING_ACTIONS="stop-nodes reboot-nodes reimage-nodes \
change-node-types report-node-status approve-operation \
run-command stop-invocation \
update-node-group \
tag-resources untag-resources change-resource-group"

# 初始化审计日志目录
if [ ! -d "$SAFE_ALIYUN_AUDIT_DIR" ]; then
  mkdir -p "$SAFE_ALIYUN_AUDIT_DIR" 2>/dev/null || {
    if command -v _lj_t >/dev/null 2>&1; then
      _lj_t err.safe_aliyun_audit_dir "$SAFE_ALIYUN_AUDIT_DIR" >&2
      echo >&2
    fi
  }
fi

# 内部：判定是否为 mutating action
_safe_aliyun_is_mutating() {
  local action="$1"
  case " $_SAFE_ALIYUN_MUTATING_ACTIONS " in
    *" $action "*) return 0 ;;
    *) return 1 ;;
  esac
}

# 内部：写审计日志
_safe_aliyun_audit() {
  local action="$1" rc="$2"; shift 2
  [ -w "$SAFE_ALIYUN_AUDIT_DIR" ] || return 0
  local ts intent
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date +%s)
  intent="${LJ_LAST_INTENT:-}"
  printf '%s | action=%s | rc=%s | intent=%s | args=%s\n' \
    "$ts" "$action" "$rc" "$intent" "$*" \
    >> "$SAFE_ALIYUN_AUDIT_LOG" 2>/dev/null || true
}

# 内部：判断给定参数列表里是否已包含 --insecure
_safe_aliyun_has_insecure() {
  local a
  for a in "$@"; do
    if [ "$a" = "--insecure" ]; then return 0; fi
  done
  return 1
}

# 内部：判断给定参数列表里是否已包含 --user-agent（Observability UA 注入去重）
_safe_aliyun_has_ua() {
  local a
  for a in "$@"; do
    if [ "$a" = "--user-agent" ]; then return 0; fi
  done
  return 1
}

# 内部：判断给定参数列表里是否包含测试地域
_safe_aliyun_targets_test_region() {
  local a
  for a in "$@"; do
    if [ "$a" = "$SAFE_ALIYUN_TEST_REGION" ]; then return 0; fi
  done
  return 1
}

# 内部：提取 action（第二个参数为 namespace 后的 action 名）
_safe_aliyun_extract_action() {
  # argv: aliyun <namespace> <action> ...
  # 第3个位置就是 action
  local i=0
  for a in "$@"; do
    i=$((i + 1))
    if [ $i -eq 3 ]; then echo "$a"; return 0; fi
  done
  echo ""
}

# 内部：根据错误体判断分类
#   返回值: "throttle" | "transient" | "fatal" | "unknown"
_safe_aliyun_classify() {
  local body="$1"
  # guard 拒绝 → fatal (不重试)
  if echo "$body" | grep -q "❌ guard:"; then
    echo "fatal"; return
  fi
  # 限流
  if echo "$body" | grep -qE '"Code"\s*:\s*"Throttling[^"]*"|HTTP[/ ]?[0-9.]*\s*429|status code: 429'; then
    echo "throttle"; return
  fi
  # 网络/瞬时
  if echo "$body" | grep -qiE 'connection refused|timeout|TLS handshake|EOF|i/o timeout|no such host|temporary failure in name resolution|connection reset|status code: 50[234]|InternalError|ServiceUnavailable|RequestTimeout|SystemBusy'; then
    echo "transient"; return
  fi
  # 黑名单：认证/权限/业务 4xx
  if echo "$body" | grep -qE '"Code"\s*:\s*"(InvalidAccessKeyId|SignatureDoesNotMatch|InvalidSecurityToken|NoPermission|Forbidden|AccessDenied|InvalidParameter[^"]*|Invalid[A-Za-z]+\.NotFound|EntityNotExist[^"]*|MissingParameter[^"]*|OperationConflict|NodeGroupNotEmpty|ClusterNotFound|InstanceNotFound|TaskNotFound|ProductNotFind|ProductNotExist)"'; then
    echo "fatal"; return
  fi
  # CLI 本身参数错 -> fatal
  if echo "$body" | grep -qE 'unknown flag|Did you mean:|unrecognized arguments|cli error|unknown subcommand|is not a valid parameter or flag|See `aliyun help'; then
    echo "fatal"; return
  fi
  if echo "$body" | grep -qE 'status code: 40[0-9]|HTTP/1\.[01] 40[0-9]'; then
    echo "fatal"; return
  fi
  echo "unknown"
}

# 内部：格式化用户友好错误（提取 RequestId + Message）
_safe_aliyun_format_user_error() {
  local body="$1"
  local msg reqid
  msg=$(printf '%s' "$body" | grep -oE '"Message"\s*:\s*"[^"]*"' | head -1 | sed 's/"Message"\s*:\s*"//;s/"$//')
  reqid=$(printf '%s' "$body" | grep -oE '"RequestId"\s*:\s*"[^"]*"' | head -1 | sed 's/"RequestId"\s*:\s*"//;s/"$//')
  if [ -n "$msg" ]; then
    if [ -n "$reqid" ]; then
      printf '%s (RequestId: %s)' "$msg" "$reqid"
    else
      printf '%s' "$msg"
    fi
  else
    printf '%s' "$body"
  fi
}

safe_aliyun() {
  if [ "$#" -lt 2 ] || [ "$1" != "aliyun" ]; then
    if command -v _lj_t >/dev/null 2>&1; then
      { _lj_t err.safe_aliyun_first_arg "$*"; echo; } >&2
    else
      echo "❌ safe_aliyun: 第一个参数必须是 aliyun，当前: $*" >&2
    fi
    return 2
  fi

  local -a argv=("$@")
  local action
  action=$(_safe_aliyun_extract_action "${argv[@]}")

  # 测试地域自动注入 --insecure
  if _safe_aliyun_targets_test_region "${argv[@]}" && ! _safe_aliyun_has_insecure "${argv[@]}"; then
    argv+=("--insecure")
  fi

  # Observability: 会话级 UA 统一注入（LJ_USER_AGENT 由 lj_init.sh 导出，含 session-id）
  if [ -n "${LJ_USER_AGENT:-}" ] && ! _safe_aliyun_has_ua "${argv[@]}"; then
    argv+=("--user-agent" "$LJ_USER_AGENT")
  fi

  local attempt=1
  local out rc category sleep_s
  while : ; do
    out=$("${argv[@]}" 2>&1)
    rc=$?

    # 兜底：部分 CLI 插件（如 bssopenapi）业务错误时仍 exit 0。
    # 响应体含错误 Code（"Recommend" 为 OpenAPI 错误体特征字段）→ 归一为 fatal，
    # 否则 RenewInstance/QueryOrders 等失败会被误判为成功。
    # 例外：bssopenapi 成功响应本身带 "Code": "Success"，不得误判为失败。
    if [ $rc -eq 0 ] && printf '%s' "$out" | grep -qE '"Code"\s*:|"Recommend"\s*:' \
       && ! printf '%s' "$out" | grep -qE '"Code"\s*:\s*"Success"'; then
      rc=1
    fi

    if [ $rc -eq 0 ]; then
      # mutating action 审计
      if [ -n "$action" ] && _safe_aliyun_is_mutating "$action"; then
        _safe_aliyun_audit "$action" "0" "${argv[*]}"
      fi
      printf '%s\n' "$out"
      return 0
    fi

    category=$(_safe_aliyun_classify "$out")

    # mutating action 审计（失败时也记录）
    if [ -n "$action" ] && _safe_aliyun_is_mutating "$action"; then
      _safe_aliyun_audit "$action" "$rc" "${argv[*]}"
    fi

    case "$category" in
      throttle)
        sleep_s=$SAFE_ALIYUN_THROTTLE_DELAY
        ;;
      transient|unknown)
        sleep_s=$(( SAFE_ALIYUN_BASE_DELAY * (2 ** (attempt - 1)) ))
        sleep_s=$(( sleep_s + RANDOM % SAFE_ALIYUN_BASE_DELAY ))
        ;;
      fatal)
        printf '%s\n' "$out" >&2
        local _err_rc=$rc; [ "$_err_rc" -eq 0 ] && _err_rc=1
        return $_err_rc
        ;;
    esac

    if [ $attempt -ge "$SAFE_ALIYUN_MAX_RETRIES" ]; then
      printf '%s\n' "$out" >&2
      if command -v _lj_t >/dev/null 2>&1; then
        { _lj_t err.safe_aliyun_retry_exhausted "$SAFE_ALIYUN_MAX_RETRIES" "$category"; echo; } >&2
      else
        echo "❌ safe_aliyun: 重试 $SAFE_ALIYUN_MAX_RETRIES 次仍失败 (category=$category)" >&2
      fi
      return $rc
    fi

    echo "retry #$attempt after $category sleeping ${sleep_s}s" >&2
    sleep "$sleep_s"
    attempt=$(( attempt + 1 ))
  done
}

export -f safe_aliyun \
  _safe_aliyun_classify _safe_aliyun_is_mutating _safe_aliyun_audit \
  _safe_aliyun_has_insecure _safe_aliyun_has_ua _safe_aliyun_targets_test_region \
  _safe_aliyun_extract_action _safe_aliyun_format_user_error
