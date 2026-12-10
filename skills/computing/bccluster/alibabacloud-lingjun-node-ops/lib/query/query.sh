# shellcheck shell=bash
# lib/query/query.sh
#
# query: 灵骏节点运维资源查询统一入口（i18n 双语包装器）
#   将 eflo-controller JSON 响应转换为中英 KV 表输出。
#   Agent 执行查询后仅将 query 的 stdout 展示给用户，禁止贴原始 JSON。
#
# 用法（region 必填，作为第一个参数显式传入）：
#   query <region> cluster-nodes <cluster-id>
#   query <region> node-describe <node-id>
#   query <region> hyper-nodes <cluster-id>
#   query <region> hyper-node-describe <hyper-node-id>
#   query <region> node-groups <cluster-id>
#   query <region> node-group-describe <group-id>
#   query <region> images
#   query <region> tag-resources [--resource-id <id>]
#   query <region> task <task-id>
#   query <region> invocations <invoke-id>

if [ "${LJ_QUERY_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
LJ_QUERY_LOADED=1

# 自愈：如未经 lj_init.sh 加载
if ! command -v _lj_t >/dev/null 2>&1; then
  _LQ_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
  if [ -f "$_LQ_LIB_DIR/../core/i18n.sh" ]; then
    # shellcheck disable=SC1091
    source "$_LQ_LIB_DIR/../core/i18n.sh" 2>/dev/null || true
  fi
  unset _LQ_LIB_DIR
fi

# 单次 eflo-controller 调用
_lj_eflo() {
  local region="${1:?_lj_eflo 需要 region}"; shift
  safe_aliyun aliyun eflo-controller "$@" --region "$region"
}

# 分页穷尽
_lj_eflo_paginated() {
  local region="$1"; shift
  local jq_field="$1"; shift
  local result_key="$1"; shift
  local action="$1"; shift
  local next_token="" page_count=0 max_pages=50
  local pages_json="[]" page_resp rc arr_len
  while :; do
    page_count=$(( page_count + 1 ))
    if [ -n "$next_token" ]; then
      page_resp=$(_lj_eflo "$region" "$action" "$@" --next-token "$next_token")
    else
      page_resp=$(_lj_eflo "$region" "$action" "$@")
    fi
    rc=$?
    if [ $rc -ne 0 ] || [ -z "$page_resp" ]; then
      { _lj_t err.query_page_failed "$action" "$page_count" "$rc"; echo; } >&2
      return $rc
    fi
    pages_json=$(jq -c --argjson acc "$pages_json" \
      "$jq_field as \$arr | \$acc + (\$arr // [])" <<<"$page_resp" 2>/dev/null) || {
      { _lj_t err.query_page_parse_failed "$action" "$page_count"; echo; } >&2
      return 4
    }
    next_token=$(jq -r '.NextToken // ""' <<<"$page_resp" 2>/dev/null)
    arr_len=$(jq -r "($jq_field // []) | length" <<<"$page_resp" 2>/dev/null)
    if [ -z "$next_token" ] || [ "$next_token" = "null" ] || [ "$arr_len" = "0" ]; then
      break
    fi
    if [ "$page_count" -ge "$max_pages" ]; then
      local total_so_far
      total_so_far=$(jq 'length' <<<"$pages_json")
      { _lj_t err.query_pagination_softcap "$action" "$max_pages" "$total_so_far"; echo; } >&2
      return 4
    fi
  done
  jq -c --argjson merged "$pages_json" --arg key "$result_key" \
    '{($key): $merged, TotalCount: ($merged | length)}' <<<'{}'
}

# ====== 子命令实现 ======

_query_cluster_nodes() {
  local region="$1" cid="$2"
  if [ -z "$cid" ]; then _lj_t err.cluster_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo_paginated "$region" '.Nodes' 'Nodes' list-cluster-nodes --cluster-id "$cid") || return $?
  local count
  count=$(jq -r '.TotalCount' <<<"$raw")
  _lj_t query.summary_node_count "$count"; echo
  echo ""
  # 渲染层翻译：中文会话按权威对照表（references/node-state-i18n.md）转中文
  jq -r '.Nodes[] | [.NodeId, (.Hostname // "-"), (.MachineType // "-"), (.OperatingState // "-")] | @tsv' <<<"$raw" 2>/dev/null | \
  while IFS=$'\t' read -r _id _hn _mt _st; do
    printf '  %s  %s  %s  %s\n' "$_id" "$_hn" "$_mt" "$(_lj_state_t "$_st")"
  done
}

_query_node_describe() {
  local region="$1" nid="$2"
  if [ -z "$nid" ]; then _lj_t err.node_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo "$region" describe-node --node-id "$nid") || return $?
  local _st
  _st=$(jq -r '.OperatingState // "-"' <<<"$raw")
  jq -r --arg st "$(_lj_state_t "$_st")" '
    "Node ID:        \(.NodeId // "-")",
    "Hostname:       \(.Hostname // "-")",
    "Machine Type:   \(.MachineType // "-")",
    "State:          \($st)",
    "Image:          \(.ImageId // "-")",
    "Cluster ID:     \(.ClusterId // "-")",
    "Node Group ID:  \(.NodeGroupId // "-")",
    "Charge Type:    \(.ChargeType // "-")",
    "Expired Time:   \(.ExpiredTime // "-")",
    "Create Time:    \(.CreateTime // "-")",
    "Resource Group: \(.ResourceGroupId // "-")"
  ' <<<"$raw" 2>/dev/null
}

_query_hyper_nodes() {
  local region="$1" cid="$2"
  if [ -z "$cid" ]; then _lj_t err.cluster_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo_paginated "$region" '.HyperNodes' 'HyperNodes' list-cluster-hyper-nodes --cluster-id "$cid") || return $?
  local count
  count=$(jq -r '.TotalCount' <<<"$raw")
  _lj_t query.summary_hyper_count "$count"; echo
  echo ""
  jq -r '.HyperNodes[] | [.HyperNodeId, (.HyperNodeName // "-"), (.OperatingState // "-")] | @tsv' <<<"$raw" 2>/dev/null | \
  while IFS=$'\t' read -r _id _nm _st; do
    printf '  %s  %s  %s\n' "$_id" "$_nm" "$(_lj_state_t "$_st")"
  done
}

_query_hyper_node_describe() {
  local region="$1" hid="$2"
  if [ -z "$hid" ]; then echo "❌ --hyper-node-id 必填" >&2; return 2; fi
  local raw
  raw=$(_lj_eflo "$region" describe-hyper-node --hyper-node-id "$hid") || return $?
  local _st
  _st=$(jq -r '.OperatingState // "-"' <<<"$raw")
  jq -r --arg st "$(_lj_state_t "$_st")" '
    "Hyper Node ID:   \(.HyperNodeId // "-")",
    "Hyper Node Name: \(.HyperNodeName // "-")",
    "State:           \($st)",
    "Cluster ID:      \(.ClusterId // "-")",
    "Create Time:     \(.CreateTime // "-")"
  ' <<<"$raw" 2>/dev/null
}

_query_node_groups() {
  local region="$1" cid="$2"
  if [ -z "$cid" ]; then _lj_t err.cluster_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo_paginated "$region" '(.Groups // .NodeGroups)' 'NodeGroups' list-node-groups --cluster-id "$cid") || return $?
  local count
  count=$(jq -r '.TotalCount' <<<"$raw")
  _lj_t query.summary_ng_count "$count"; echo
  echo ""
  jq -r '.NodeGroups[] | "  \(.NodeGroupId)  \(.NodeGroupName // "-")  \(.MachineType // "-")  \(.NodeCount // 0) nodes"' <<<"$raw" 2>/dev/null
}

_query_node_group_describe() {
  local region="$1" gid="$2"
  if [ -z "$gid" ]; then _lj_t err.node_group_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo "$region" describe-node-group --node-group-id "$gid") || return $?
  local _st
  _st=$(jq -r '.OperatingState // "-"' <<<"$raw")
  jq -r --arg st "$(_lj_state_t "$_st")" '
    "Node Group ID:   \(.NodeGroupId // "-")",
    "Node Group Name: \(.NodeGroupName // "-")",
    "Cluster ID:      \(.ClusterId // "-")",
    "Machine Type:    \(.MachineType // "-")",
    "Image:           \(.ImageId // "-")",
    "Node Count:      \(.NodeCount // 0)",
    "State:           \($st)",
    "Create Time:     \(.CreateTime // "-")"
  ' <<<"$raw" 2>/dev/null
}

_query_images() {
  local region="$1"
  local raw
  raw=$(_lj_eflo_paginated "$region" '.Images' 'Images' list-images) || return $?
  local count
  count=$(jq -r '.TotalCount' <<<"$raw")
  _lj_t query.summary_image_count "$count"; echo
  echo ""
  jq -r '.Images[] | "  \(.ImageId)  \(.ImageName // "-")  \(.Platform // "-")  \(.Arch // "-")"' <<<"$raw" 2>/dev/null
}

_query_tag_resources() {
  local region="$1"; shift
  local extra_args=("$@")
  # list-tag-resources 必填 --biz-region-id（== region）与 --resource-type，用户未显式提供时自动注入
  # （本 skill F9 范围为节点标签，resource-type 默认 node）
  local has_biz_region=0 has_res_type=0 a
  for a in "${extra_args[@]}"; do
    [ "$a" = "--biz-region-id" ] && has_biz_region=1
    [ "$a" = "--resource-type" ] && has_res_type=1
  done
  if [ "$has_biz_region" = "0" ]; then
    extra_args+=(--biz-region-id "$region")
  fi
  if [ "$has_res_type" = "0" ]; then
    extra_args+=(--resource-type node)
  fi
  local raw
  # 读接口是 list-tag-resources（tag-resources 为写接口 TagResources），元素嵌套在 .TagResources.TagResource[]
  raw=$(_lj_eflo_paginated "$region" '.TagResources.TagResource' 'TagResources' list-tag-resources "${extra_args[@]}") || return $?
  local count
  count=$(jq -r '.TotalCount' <<<"$raw")
  echo "Tags: $count"
  echo ""
  jq -r '.TagResources[] | "  \(.ResourceId // "-")  \(.TagKey // "-")=\(.TagValue // "-")"' <<<"$raw" 2>/dev/null
}

_query_task() {
  local region="$1" tid="$2"
  if [ -z "$tid" ]; then _lj_t err.task_id_required >&2; echo >&2; return 2; fi
  local raw
  raw=$(_lj_eflo "$region" describe-task --task-id "$tid") || return $?
  jq -r '
    "Task ID:     \(.TaskId // "-")",
    "State:       \(.TaskState // .State // "-")",
    "Create Time: \(.CreateTime // "-")",
    "Update Time: \(.UpdateTime // "-")"
  ' <<<"$raw" 2>/dev/null
}

_query_invocations() {
  local region="$1" iid="$2"
  if [ -z "$iid" ]; then echo "❌ invoke-id 必填" >&2; return 2; fi
  local raw
  raw=$(_lj_eflo "$region" describe-invocations --invoke-id "$iid") || return $?
  jq -r '
    "Invoke ID:     \(.InvokeId // "-")",
    "Command Type:  \(.CommandType // "-")",
    "Status:        \(.InvocationStatus // "-")",
    "Create Time:   \(.CreateTime // "-")"
  ' <<<"$raw" 2>/dev/null
}

# ====== 主入口 ======
query() {
  local region="$1"
  local subcmd="$2"
  shift 2 2>/dev/null || true

  if [ -z "$region" ]; then
    _lj_t err.region_required >&2; echo >&2; return 2
  fi
  if [ -z "$subcmd" ]; then
    _lj_t err.query_unknown_subcmd ""; echo >&2
    echo "  $(_lj_t query.subcmd_available "cluster-nodes node-describe hyper-nodes hyper-node-describe node-groups node-group-describe images tag-resources task invocations")" >&2
    return 2
  fi

  case "$subcmd" in
    cluster-nodes)        _query_cluster_nodes "$region" "$@" ;;
    node-describe)        _query_node_describe "$region" "$@" ;;
    hyper-nodes)          _query_hyper_nodes "$region" "$@" ;;
    hyper-node-describe)  _query_hyper_node_describe "$region" "$@" ;;
    node-groups)          _query_node_groups "$region" "$@" ;;
    node-group-describe)  _query_node_group_describe "$region" "$@" ;;
    images)               _query_images "$region" "$@" ;;
    tag-resources)        _query_tag_resources "$region" "$@" ;;
    task)                 _query_task "$region" "$@" ;;
    invocations)          _query_invocations "$region" "$@" ;;
    *)
      { _lj_t err.query_unknown_subcmd "$subcmd"; echo; } >&2
      echo "  $(_lj_t query.subcmd_available "cluster-nodes node-describe hyper-nodes hyper-node-describe node-groups node-group-describe images tag-resources task invocations")" >&2
      return 2
      ;;
  esac
}

export -f query _lj_eflo _lj_eflo_paginated \
  _query_cluster_nodes _query_node_describe _query_hyper_nodes \
  _query_hyper_node_describe _query_node_groups _query_node_group_describe \
  _query_images _query_tag_resources _query_task \
  _query_invocations
