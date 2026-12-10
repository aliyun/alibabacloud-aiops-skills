# shellcheck shell=bash
# lib/core/i18n.sh
#
# 中英双语自适应（i18n）公共层
#
# 核心函数：
#   _lj_t  key [arg1 arg2 ...]   按 $LJ_LANG 取译文，支持 printf 风格参数插值
#   _lj_state_t  raw             状态枚举翻译（Running → 运行中 / Running）
#   _lj_format_elapsed_t  sec    时长格式化（90 → "1分30秒" / "1m30s"）
#
# 字典约定：
#   key 命名：<scope>.<name>，scope ∈ err / poll / state / query
#   缺译 fallback：① zh 兜底  ② 直接输出 key 自身（便于排错）
#
# LJ_LANG 取值：zh|en，未设/无效一律 fallback zh（保护既有中文用户）

if [ "${LJ_I18N_LOADED:-0}" = "1" ]; then
  return 0 2>/dev/null || exit 0
fi
LJ_I18N_LOADED=1

# ============================================================
# 主翻译函数
# 用法：
#   echo "$(_lj_t err.region_required)" >&2
#   echo "$(_lj_t poll.terminal_success "$label" "$elapsed")"
# ============================================================
_lj_t() {
  local key="$1"; shift
  local lang="${LJ_LANG:-zh}"
  case "$lang" in zh|en) ;; *) lang=zh ;; esac

  local val=""
  case "${lang}::${key}" in
    # ---------- err.* （错误消息） ----------
    zh::err.region_required)             val="❌ --region 必填" ;;
    en::err.region_required)             val="❌ --region is required" ;;
    zh::err.node_id_required)            val="❌ --node-id 必填" ;;
    en::err.node_id_required)            val="❌ --node-id is required" ;;
    zh::err.cluster_id_required)         val="❌ --cluster-id 必填" ;;
    en::err.cluster_id_required)         val="❌ --cluster-id is required" ;;
    zh::err.node_group_id_required)      val="❌ --node-group-id 必填" ;;
    en::err.node_group_id_required)      val="❌ --node-group-id is required" ;;
    zh::err.task_id_required)            val="❌ --task-id 必填" ;;
    en::err.task_id_required)            val="❌ --task-id is required" ;;
    zh::err.env_not_init)                val="❌ 环境未初始化" ;;
    en::err.env_not_init)                val="❌ Environment not initialized" ;;
    zh::err.unknown_arg)                 val="❌ 未知参数 %s" ;;
    en::err.unknown_arg)                 val="❌ Unknown argument %s" ;;
    zh::err.missing_token)               val="❌ 确认提交失败：缺少确认令牌" ;;
    en::err.missing_token)               val="❌ Confirm failed: missing approval token" ;;
    zh::err.invalid_token)               val="❌ 确认提交失败：令牌无效或已过期" ;;
    en::err.invalid_token)               val="❌ Confirm failed: token invalid or expired" ;;
    zh::err.confirm_env_not_ready)       val="❌ 确认提交失败：执行环境未就绪" ;;
    en::err.confirm_env_not_ready)       val="❌ Confirm failed: execution environment not ready" ;;
    zh::err.safe_mutate_form)            val="❌ safe_mutate <action> [--intent \"...\"] aliyun ...  形参错误: %s" ;;
    en::err.safe_mutate_form)            val="❌ safe_mutate <action> [--intent \"...\"] aliyun ...  malformed args: %s" ;;
    zh::err.intent_required)             val="❌ safe_mutate: --intent 后必须紧跟用户原话（非空字符串）" ;;
    en::err.intent_required)             val="❌ safe_mutate: --intent must be followed by the user's original utterance (non-empty string)" ;;
    zh::err.safe_mutate_not_loaded)      val="❌ safe_mutate_oneshot: safe_aliyun 未加载且无法自愈 source（lib_dir=%s）" ;;
    en::err.safe_mutate_not_loaded)      val="❌ safe_mutate_oneshot: safe_aliyun not loaded and self-heal source failed (lib_dir=%s)" ;;

    # ---------- err.* safe_aliyun ----------
    zh::err.safe_aliyun_audit_dir)       val="⚠ safe_aliyun: 审计日志目录创建失败（%s），后续审计写入将丢失" ;;
    en::err.safe_aliyun_audit_dir)       val="⚠ safe_aliyun: failed to create audit log directory (%s); subsequent audit writes will be lost" ;;
    zh::err.safe_aliyun_first_arg)       val="❌ safe_aliyun: 第一个参数必须是 aliyun，当前: %s" ;;
    en::err.safe_aliyun_first_arg)       val="❌ safe_aliyun: the first argument must be 'aliyun', got: %s" ;;
    zh::err.safe_aliyun_retry_exhausted) val="❌ safe_aliyun: 重试 %s 次仍失败 (category=%s)" ;;
    en::err.safe_aliyun_retry_exhausted) val="❌ safe_aliyun: still failing after %s retries (category=%s)" ;;
    zh::err.api_original_message)        val="错误原始信息为：%s" ;;
    en::err.api_original_message)        val="Original error message: %s" ;;

    # ---------- err.* poll_task ----------
    zh::err.poll_region_empty)           val="❌ poll_task: 空 region" ;;
    en::err.poll_region_empty)           val="❌ poll_task: empty region" ;;
    zh::err.poll_taskid_empty)           val="❌ poll_task: 空 task_id" ;;
    en::err.poll_taskid_empty)           val="❌ poll_task: empty task_id" ;;
    zh::err.poll_safe_aliyun_missing)    val="❌ poll_task: safe_aliyun 未加载" ;;
    en::err.poll_safe_aliyun_missing)    val="❌ poll_task: safe_aliyun not loaded" ;;

    # ---------- err.* query ----------
    zh::err.query_page_failed)           val="❌ %s 第 %s 页失败（rc=%s）" ;;
    en::err.query_page_failed)           val="❌ %s page %s failed (rc=%s)" ;;
    zh::err.query_page_parse_failed)     val="❌ %s 第 %s 页响应解析失败" ;;
    en::err.query_page_parse_failed)     val="❌ %s page %s response parse failed" ;;
    zh::err.query_pagination_softcap)    val="❌ %s 分页 soft cap (%s 页) 触发，已扫描 %s 条" ;;
    en::err.query_pagination_softcap)    val="❌ %s pagination soft cap (%s pages) triggered, scanned %s items" ;;
    zh::err.query_unknown_subcmd)        val="❌ 未知子命令: %s" ;;
    en::err.query_unknown_subcmd)        val="❌ Unknown subcommand: %s" ;;
    zh::query.subcmd_available)          val="可用: %s" ;;
    en::query.subcmd_available)          val="Available: %s" ;;

    # ---------- poll.* （task-poll 状态卡片 / 终态行） ----------
    zh::poll.label_default)              val="异步任务" ;;
    en::poll.label_default)              val="async task" ;;
    zh::poll.card_status_update)         val="状态更新" ;;
    en::poll.card_status_update)         val="Status Update" ;;
    zh::poll.card_task_id)               val="任务 ID" ;;
    en::poll.card_task_id)               val="Task ID" ;;
    zh::poll.card_state)                 val="状态" ;;
    en::poll.card_state)                 val="State" ;;
    zh::poll.card_elapsed)               val="已耗时" ;;
    en::poll.card_elapsed)               val="Elapsed" ;;
    zh::poll.terminal_success)           val="✅ %s · 完成（耗时 %s）" ;;
    en::poll.terminal_success)           val="✅ %s · completed (took %s)" ;;
    zh::poll.terminal_fail)              val="❌ %s · 失败（耗时 %s）" ;;
    en::poll.terminal_fail)              val="❌ %s · failed (took %s)" ;;
    zh::poll.terminal_fail_with_reason)  val="❌ %s · 失败（耗时 %s）：%s" ;;
    en::poll.terminal_fail_with_reason)  val="❌ %s · failed (took %s): %s" ;;
    zh::poll.terminal_soft_timeout)      val="⏳ %s · 超时（已等待 %s，任务仍在执行中）" ;;
    en::poll.terminal_soft_timeout)      val="⏳ %s · soft timeout (waited %s, task still running)" ;;
    zh::poll.terminal_query_failed)      val="❌ %s · 查询失败（safe_aliyun 已用尽内置重试，rc=%s）" ;;
    en::poll.terminal_query_failed)      val="❌ %s · query failed (safe_aliyun exhausted built-in retries, rc=%s)" ;;
    zh::poll.fetching)                   val="正在获取任务状态..." ;;
    en::poll.fetching)                   val="Fetching task status..." ;;
    zh::poll.banner_start)               val="▶ %s · 开始轮询（任务 %s，每 %s 秒刷新，前台上限 %s）" ;;
    en::poll.banner_start)               val="▶ %s · polling started (task %s, refresh every %ss, foreground cap %s)" ;;
    zh::poll.heartbeat)                  val="  ⏳ 已耗时 %s · %s" ;;
    en::poll.heartbeat)                  val="  ⏳ elapsed %s · %s" ;;
    zh::poll.unknown_reason)             val="未知原因" ;;
    en::poll.unknown_reason)             val="unknown reason" ;;
    zh::poll.state.completed)            val="✅ 已完成" ;;
    en::poll.state.completed)            val="✅ Completed" ;;
    zh::poll.state.failed)               val="❌ 已失败" ;;
    en::poll.state.failed)               val="❌ Failed" ;;
    zh::poll.state.running)              val="⏳ 执行中" ;;
    en::poll.state.running)              val="⏳ Running" ;;
    zh::poll.state.pending)              val="⏳ 等待中" ;;
    en::poll.state.pending)              val="⏳ Pending" ;;
    zh::poll.state.queued)               val="⏳ 排队中" ;;
    en::poll.state.queued)               val="⏳ Queued" ;;
    zh::poll.state.unknown_prefix)       val="⏳ %s" ;;
    en::poll.state.unknown_prefix)       val="⏳ %s" ;;

    # ---------- state.* （状态枚举翻译） ----------
    # cluster / node OperatingState
    zh::state.Running)        val="运行中" ;;
    en::state.Running)        val="Running" ;;
    zh::state.Creating)       val="创建中" ;;
    en::state.Creating)       val="Creating" ;;
    zh::state.Deleting)       val="删除中" ;;
    en::state.Deleting)       val="Deleting" ;;
    zh::state.Extending)      val="扩容中" ;;
    en::state.Extending)      val="Extending" ;;
    zh::state.Operating)      val="操作中" ;;
    en::state.Operating)      val="Operating" ;;
    zh::state.Stopped)        val="已停止" ;;
    en::state.Stopped)        val="Stopped" ;;
    zh::state.Stopping)       val="停止中" ;;
    en::state.Stopping)       val="Stopping" ;;
    zh::state.Starting)       val="启动中" ;;
    en::state.Starting)       val="Starting" ;;
    zh::state.Rebooting)      val="重启中" ;;
    en::state.Rebooting)      val="Rebooting" ;;
    zh::state.Reimaging)      val="重装中" ;;
    en::state.Reimaging)      val="Reimaging" ;;
    zh::state.Failed)         val="已失败" ;;
    en::state.Failed)         val="Failed" ;;
    zh::state.Pending)        val="待处理" ;;
    en::state.Pending)        val="Pending" ;;
    # node usage state
    zh::state.Using)          val="使用中" ;;
    en::state.Using)          val="Using" ;;
    zh::state.Unused)         val="未使用" ;;
    en::state.Unused)         val="Unused" ;;
    # node OperatingState 对客状态全量（钉钉对照表，2026-08-21）
    # 停服（到期/欠费）
    zh::state.ClusterNodeStopping)    val="集群节点停服中" ;;
    en::state.ClusterNodeStopping)    val="ClusterNodeStopping" ;;
    zh::state.ClusterNodeStopped)     val="集群节点已停服" ;;
    en::state.ClusterNodeStopped)     val="ClusterNodeStopped" ;;
    zh::state.UnusedNodeStopping)     val="未使用节点停服中" ;;
    en::state.UnusedNodeStopping)     val="UnusedNodeStopping" ;;
    zh::state.UnusedNodeStopped)      val="未使用节点已停服" ;;
    en::state.UnusedNodeStopped)      val="UnusedNodeStopped" ;;
    zh::state.ClusterNodeRecovering)  val="集群节点续费恢复中" ;;
    en::state.ClusterNodeRecovering)  val="ClusterNodeRecovering" ;;
    zh::state.UnusedNodeRecovering)   val="未使用节点续费恢复中" ;;
    en::state.UnusedNodeRecovering)   val="UnusedNodeRecovering" ;;
    # 关机
    zh::state.ClusterNodeShuttingDown) val="集群节点关机中" ;;
    en::state.ClusterNodeShuttingDown) val="ClusterNodeShuttingDown" ;;
    zh::state.ClusterNodeShutdown)     val="集群节点已关机" ;;
    en::state.ClusterNodeShutdown)     val="ClusterNodeShutdown" ;;
    # 维修（故障处理链路）
    zh::state.ClusterNodeRepairPendingApproval)     val="集群节点维修待审批" ;;
    en::state.ClusterNodeRepairPendingApproval)     val="ClusterNodeRepairPendingApproval" ;;
    zh::state.PreparationForRepairingClusterNode)   val="集群节点维修下线中" ;;
    en::state.PreparationForRepairingClusterNode)   val="PreparationForRepairingClusterNode" ;;
    zh::state.ClusterNodeRepairing)                 val="集群节点维修中" ;;
    en::state.ClusterNodeRepairing)                 val="ClusterNodeRepairing" ;;
    zh::state.RecoveringClusterNode)                val="集群节点维修上线中" ;;
    en::state.RecoveringClusterNode)                val="RecoveringClusterNode" ;;
    zh::state.UnusedNodeRepairPendingApproval)      val="未使用节点维修待审批" ;;
    en::state.UnusedNodeRepairPendingApproval)      val="UnusedNodeRepairPendingApproval" ;;
    zh::state.UnusedNodeRepairing)                  val="未使用节点维修中" ;;
    en::state.UnusedNodeRepairing)                  val="UnusedNodeRepairing" ;;
    zh::state.RecoveringUnusedNode)                 val="未使用节点维修上线中" ;;
    en::state.RecoveringUnusedNode)                 val="RecoveringUnusedNode" ;;
    zh::state.ClusterNodeApprovalPendingRenew)      val="集群节点维修待审批已停服" ;;
    en::state.ClusterNodeApprovalPendingRenew)      val="ClusterNodeApprovalPendingRenew" ;;
    zh::state.ClusterNodeRepairingPendingRenew)     val="集群节点维修中已停服" ;;
    en::state.ClusterNodeRepairingPendingRenew)     val="ClusterNodeRepairingPendingRenew" ;;
    # 重启修复（自愈）
    zh::state.ClusterNodeRebootPendingApproval)     val="集群节点重启待审批" ;;
    en::state.ClusterNodeRebootPendingApproval)     val="ClusterNodeRebootPendingApproval" ;;
    zh::state.UnusedNodeRebootPendingApproval)      val="未使用节点重启待审批" ;;
    en::state.UnusedNodeRebootPendingApproval)      val="UnusedNodeRebootPendingApproval" ;;
    zh::state.ClusterNodeRebooting)                 val="集群节点重启修复中" ;;
    en::state.ClusterNodeRebooting)                 val="ClusterNodeRebooting" ;;
    zh::state.UnusedNodeRebooting)                  val="未使用节点重启修复中" ;;
    en::state.UnusedNodeRebooting)                  val="UnusedNodeRebooting" ;;
    # 释放 / 替换 / 变配 / 升级
    zh::state.ReleaseLocking)               val="待释放" ;;
    en::state.ReleaseLocking)               val="ReleaseLocking" ;;
    zh::state.Releasing)                    val="释放中" ;;
    en::state.Releasing)                    val="Releasing" ;;
    zh::state.Replacing)                    val="节点替换中" ;;
    en::state.Replacing)                    val="Replacing" ;;
    zh::state.ClusterNodeReconfiguring)     val="集群节点变配中" ;;
    en::state.ClusterNodeReconfiguring)     val="ClusterNodeReconfiguring" ;;
    zh::state.ClusterNodeUpgradePendingApproval) val="集群节点升级待审批" ;;
    en::state.ClusterNodeUpgradePendingApproval) val="ClusterNodeUpgradePendingApproval" ;;
    zh::state.UnusedNodeUpgradePendingApproval)  val="未使用节点升级待审批" ;;
    en::state.UnusedNodeUpgradePendingApproval)  val="UnusedNodeUpgradePendingApproval" ;;
    zh::state.ClusterNodeUpgrading)         val="集群节点升级中" ;;
    en::state.ClusterNodeUpgrading)         val="ClusterNodeUpgrading" ;;
    zh::state.UnusedNodeUpgrading)          val="未使用节点升级中" ;;
    en::state.UnusedNodeUpgrading)          val="UnusedNodeUpgrading" ;;
    zh::state.SoftwareRestoring)            val="软件恢复中" ;;
    en::state.SoftwareRestoring)            val="SoftwareRestoring" ;;
    # hyper-node OperatingState
    zh::state.HealthyUnused)     val="健康未使用" ;;
    en::state.HealthyUnused)     val="HealthyUnused" ;;
    zh::state.SubhealthyUnused)  val="亚健康未使用" ;;
    en::state.SubhealthyUnused)  val="SubhealthyUnused" ;;
    zh::state.AbnormalUnused)    val="异常未使用" ;;
    en::state.AbnormalUnused)    val="AbnormalUnused" ;;
    zh::state.HealthyUsing)      val="健康使用中" ;;
    en::state.HealthyUsing)      val="HealthyUsing" ;;
    zh::state.SubhealthyUsing)   val="亚健康使用中" ;;
    en::state.SubhealthyUsing)   val="SubhealthyUsing" ;;
    zh::state.AbnormalUsing)     val="异常使用中" ;;
    en::state.AbnormalUsing)     val="AbnormalUsing" ;;
    # task execution state
    zh::state.execution_running)  val="⏳ 执行中" ;;
    en::state.execution_running)  val="⏳ Running" ;;
    zh::state.execution_success)  val="✅ 已完成" ;;
    en::state.execution_success)  val="✅ Completed" ;;
    zh::state.execution_fail)     val="❌ 已失败" ;;
    en::state.execution_fail)     val="❌ Failed" ;;
    zh::state.execution_pending)  val="🕒 等待中" ;;
    en::state.execution_pending)  val="🕒 Pending" ;;
    zh::state.Success)            val="✅ 已完成" ;;
    en::state.Success)            val="✅ Completed" ;;
    # repair status
    zh::state.Repairing)          val="维修中" ;;
    en::state.Repairing)          val="Repairing" ;;
    zh::state.WaitingRepair)      val="等待维修" ;;
    en::state.WaitingRepair)      val="Waiting Repair" ;;

    # ---------- query.* （查询模块表头 / 字段名） ----------
    zh::query.col_node_id)             val="节点 ID" ;;
    en::query.col_node_id)             val="Node ID" ;;
    zh::query.col_node_name)           val="节点名称" ;;
    en::query.col_node_name)           val="Hostname" ;;
    zh::query.col_node_group)          val="节点组" ;;
    en::query.col_node_group)          val="Node Group" ;;
    zh::query.col_machine_type)        val="机型" ;;
    en::query.col_machine_type)        val="Machine Type" ;;
    zh::query.col_state)               val="状态" ;;
    en::query.col_state)               val="State" ;;
    zh::query.col_zone)                val="可用区" ;;
    en::query.col_zone)                val="Zone" ;;
    zh::query.col_image)               val="镜像" ;;
    en::query.col_image)               val="Image" ;;
    zh::query.col_image_id)            val="镜像ID" ;;
    en::query.col_image_id)            val="Image ID" ;;
    zh::query.col_image_name)          val="镜像名称" ;;
    en::query.col_image_name)          val="Image Name" ;;
    zh::query.col_platform)            val="操作系统" ;;
    en::query.col_platform)            val="Platform" ;;
    zh::query.col_arch)                val="架构" ;;
    en::query.col_arch)                val="Arch" ;;
    zh::query.col_type)                val="类型" ;;
    en::query.col_type)                val="Type" ;;
    zh::query.col_charge)              val="计费方式" ;;
    en::query.col_charge)              val="Charge Type" ;;
    zh::query.col_expired_time)        val="到期时间" ;;
    en::query.col_expired_time)        val="Expired Time" ;;
    zh::query.col_create_time)         val="创建时间" ;;
    en::query.col_create_time)         val="Create Time" ;;
    zh::query.col_hyper_node_id)       val="超节点ID" ;;
    en::query.col_hyper_node_id)       val="Hyper Node ID" ;;
    zh::query.col_hyper_node_name)     val="超节点名称" ;;
    en::query.col_hyper_node_name)     val="Hyper Node Name" ;;
    zh::query.col_node_count)          val="节点数" ;;
    en::query.col_node_count)          val="Node Count" ;;
    zh::query.col_ng_id)               val="节点组 ID" ;;
    en::query.col_ng_id)               val="Node Group ID" ;;
    zh::query.col_ng_name)             val="名称" ;;
    en::query.col_ng_name)             val="Name" ;;
    zh::query.col_cluster_id)          val="集群ID" ;;
    en::query.col_cluster_id)          val="Cluster ID" ;;
    zh::query.col_cluster_name)        val="集群名称" ;;
    en::query.col_cluster_name)        val="Cluster Name" ;;
    zh::query.col_hpn_zone)            val="集群编号" ;;
    en::query.col_hpn_zone)            val="HpnZone" ;;
    zh::query.col_run_state)           val="运行状态" ;;
    en::query.col_run_state)           val="Run State" ;;
    zh::query.col_resource_group_id)   val="资源组 ID" ;;
    en::query.col_resource_group_id)   val="Resource Group ID" ;;
    zh::query.col_tag_key)             val="标签键" ;;
    en::query.col_tag_key)             val="Tag Key" ;;
    zh::query.col_tag_value)           val="标签值" ;;
    en::query.col_tag_value)           val="Tag Value" ;;
    # node detail fields
    zh::query.field_node_id)           val="节点 ID" ;;
    en::query.field_node_id)           val="Node ID" ;;
    zh::query.field_node_name)         val="节点名称" ;;
    en::query.field_node_name)         val="Hostname" ;;
    zh::query.field_node_group)        val="节点组" ;;
    en::query.field_node_group)        val="Node Group" ;;
    zh::query.field_machine_type)      val="机型" ;;
    en::query.field_machine_type)      val="Machine Type" ;;
    zh::query.field_image)             val="镜像" ;;
    en::query.field_image)             val="Image" ;;
    zh::query.field_run_state)         val="运行状态" ;;
    en::query.field_run_state)         val="Run State" ;;
    zh::query.field_cluster_id)        val="集群 ID" ;;
    en::query.field_cluster_id)        val="Cluster ID" ;;
    zh::query.field_charge)            val="计费方式" ;;
    en::query.field_charge)            val="Charge Type" ;;
    zh::query.field_expired_time)      val="到期时间" ;;
    en::query.field_expired_time)      val="Expired Time" ;;
    zh::query.field_create_time)       val="创建时间" ;;
    en::query.field_create_time)       val="Create Time" ;;
    zh::query.field_resource_group_id) val="资源组 ID" ;;
    en::query.field_resource_group_id) val="Resource Group ID" ;;
    # task detail fields
    zh::query.task_id)                 val="任务 ID：" ;;
    en::query.task_id)                 val="Task ID: " ;;
    zh::query.task_state)              val="任务状态：" ;;
    en::query.task_state)              val="Task State: " ;;
    zh::query.task_progress)           val="任务进度：" ;;
    en::query.task_progress)           val="Task Progress: " ;;
    zh::query.task_update_time)        val="更新时间：" ;;
    en::query.task_update_time)        val="Update Time: " ;;
    # summary headers
    zh::query.summary_node_count)      val="共 %s 个节点：" ;;
    en::query.summary_node_count)      val="%s node(s) total:" ;;
    zh::query.summary_hyper_count)     val="共 %s 个超节点：" ;;
    en::query.summary_hyper_count)     val="%s hyper-node(s) total:" ;;
    zh::query.summary_ng_count)        val="共 %s 个节点组：" ;;
    en::query.summary_ng_count)        val="%s node group(s) total:" ;;
    zh::query.summary_image_count)     val="共 %s 个镜像：" ;;
    en::query.summary_image_count)     val="%s image(s) total:" ;;
    # empty data
    zh::query.empty_generic)           val="（空）" ;;
    en::query.empty_generic)           val="(empty)" ;;
    zh::query.empty_nodes)             val="（无节点）" ;;
    en::query.empty_nodes)             val="(no nodes)" ;;
    zh::query.empty_images)            val="（无可用镜像）" ;;
    en::query.empty_images)            val="(no images available)" ;;

    # ---------- render.* （zh 用户面规范措辞，.md 文档英文化后唯一权威信源） ----------
    zh::render.feat.F1)  val="节点关机" ;;
    en::render.feat.F1)  val="Node Stop" ;;
    zh::render.feat.F2)  val="节点重启" ;;
    en::render.feat.F2)  val="Node Reboot" ;;
    zh::render.feat.F3)  val="节点重装系统" ;;
    en::render.feat.F3)  val="Node Reimage" ;;
    zh::render.feat.F4)  val="节点续费" ;;
    en::render.feat.F4)  val="Node Renew" ;;
    zh::render.feat.F5)  val="节点规格修改" ;;
    en::render.feat.F5)  val="Node Spec Change" ;;
    zh::render.feat.F6)  val="故障报修" ;;
    en::render.feat.F6)  val="Repair" ;;
    zh::render.feat.F7)  val="远程执行命令" ;;
    en::render.feat.F7)  val="Run Command" ;;
    zh::render.feat.F8)  val="节点组配置更新" ;;
    en::render.feat.F8)  val="Node Group Update" ;;
    zh::render.feat.F9)  val="标签与资源组" ;;
    en::render.feat.F9)  val="Tag & Resource Group" ;;
    zh::render.confirm_prompt)  val="请核对以上参数，回复“确认”后执行。" ;;
    en::render.confirm_prompt)  val="Please review the parameters above and reply 'confirm' to execute." ;;
    zh::render.confirm_word)    val="确认" ;;
    en::render.confirm_word)    val="confirm" ;;
    zh::render.cancel_word)     val="取消" ;;
    en::render.cancel_word)     val="cancel" ;;
    zh::render.danger_reimage)  val="重装会重新格式化系统盘，系统盘数据将被清除；数据盘默认保留不动" ;;
    en::render.danger_reimage)  val="Reimage reformats the system disk; system-disk data will be wiped. Data disks are left untouched by default." ;;
    zh::render.danger_reimage_tail) val="以上操作不可逆、系统盘数据将被清除（数据盘默认保留不动）。请核对参数，回复“确认”后执行。" ;;
    en::render.danger_reimage_tail) val="The above is irreversible; system-disk data will be wiped (data disks untouched by default). Review and reply 'confirm' to execute." ;;
    zh::render.danger_renew_tail)   val="以上操作会立即产生付费订单且不可撤销。请核对参数，回复“确认”后执行。" ;;
    en::render.danger_renew_tail)   val="The above creates a paid order immediately and cannot be revoked. Review and reply 'confirm' to execute." ;;
    zh::render.progress_ondemand)   val="随时回复“查进度”，我会立即查询并汇报" ;;
    en::render.progress_ondemand)   val="Reply \"check progress\" anytime and I will query and report immediately" ;;
    zh::render.receipt_action)      val="操作" ;;
    en::render.receipt_action)      val="Action" ;;
    zh::render.receipt_eta)         val="预计耗时" ;;
    en::render.receipt_eta)         val="ETA" ;;

    # ---------- pname.* （zh 确认表参数名对照，.md 文档英文化后唯一权威信源） ----------
    zh::pname.Action) val="操作" ;;            en::pname.Action) val="Action" ;;
    zh::pname.Region) val="地域" ;;            en::pname.Region) val="Region" ;;
    zh::pname.ClusterId) val="集群 ID" ;;      en::pname.ClusterId) val="Cluster ID" ;;
    zh::pname.ClusterName) val="集群名" ;;     en::pname.ClusterName) val="Cluster Name" ;;
    zh::pname.NodeGroupId) val="节点组 ID" ;;  en::pname.NodeGroupId) val="Node Group ID" ;;
    zh::pname.NodeGroupName) val="节点组名" ;; en::pname.NodeGroupName) val="Node Group Name" ;;
    zh::pname.NodeId) val="节点 ID" ;;         en::pname.NodeId) val="Node ID" ;;
    zh::pname.HyperNodeId) val="超节点 ID" ;;  en::pname.HyperNodeId) val="Hyper Node ID" ;;
    zh::pname.Hostname) val="主机名" ;;        en::pname.Hostname) val="Hostname" ;;
    zh::pname.Nodes) val="节点列表" ;;         en::pname.Nodes) val="Nodes" ;;
    zh::pname.OperatingState) val="当前状态" ;; en::pname.OperatingState) val="Current State" ;;
    zh::pname.MachineType) val="机型" ;;       en::pname.MachineType) val="Machine Type" ;;
    zh::pname.ImageId) val="镜像 ID" ;;        en::pname.ImageId) val="Image ID" ;;
    zh::pname.LoginPassword) val="登录密码" ;; en::pname.LoginPassword) val="Login Password" ;;
    zh::pname.UserData) val="自定义数据" ;;    en::pname.UserData) val="User Data" ;;
    zh::pname.NodeType) val="节点规格类型" ;;  en::pname.NodeType) val="Node Type" ;;
    zh::pname.InstanceId) val="实例 ID" ;;     en::pname.InstanceId) val="Instance ID" ;;
    zh::pname.ProductCode) val="产品代码" ;;   en::pname.ProductCode) val="Product Code" ;;
    zh::pname.ProductType) val="产品类型" ;;   en::pname.ProductType) val="Product Type" ;;
    zh::pname.RenewPeriod) val="续费时长" ;;   en::pname.RenewPeriod) val="Renew Period" ;;
    zh::pname.ClientToken) val="幂等令牌" ;;   en::pname.ClientToken) val="Client Token" ;;
    zh::pname.ExpiredTime) val="到期时间" ;;   en::pname.ExpiredTime) val="Expired Time" ;;
    zh::pname.Reason) val="报修原因" ;;        en::pname.Reason) val="Reason" ;;
    zh::pname.IssueCategory) val="故障类别" ;; en::pname.IssueCategory) val="Issue Category" ;;
    zh::pname.TimeWindow) val="故障时间窗口" ;; en::pname.TimeWindow) val="Time Window" ;;
    zh::pname.Description) val="故障描述" ;;   en::pname.Description) val="Description" ;;
    zh::pname.OperationType) val="运维操作类型" ;; en::pname.OperationType) val="Operation Type" ;;
    zh::pname.Name) val="命令名称" ;;          en::pname.Name) val="Name" ;;
    zh::pname.Username) val="执行用户" ;;      en::pname.Username) val="Username" ;;
    zh::pname.WorkingDir) val="工作目录" ;;    en::pname.WorkingDir) val="Working Dir" ;;
    zh::pname.ContentEncoding) val="内容编码" ;; en::pname.ContentEncoding) val="Content Encoding" ;;
    zh::pname.Timeout) val="超时时间" ;;       en::pname.Timeout) val="Timeout" ;;
    zh::pname.RepeatMode) val="执行模式" ;;    en::pname.RepeatMode) val="Repeat Mode" ;;
    zh::pname.Command) val="命令内容" ;;       en::pname.Command) val="Command" ;;
    zh::pname.NewName) val="新名称" ;;         en::pname.NewName) val="New Name" ;;
    zh::pname.FileSystemMountEnabled) val="文件系统挂载" ;; en::pname.FileSystemMountEnabled) val="File System Mount" ;;
    zh::pname.BizRegionId) val="业务地域" ;;   en::pname.BizRegionId) val="Biz Region" ;;
    zh::pname.ResourceType) val="资源类型" ;;  en::pname.ResourceType) val="Resource Type" ;;
    zh::pname.ResourceId) val="资源 ID" ;;     en::pname.ResourceId) val="Resource ID" ;;
    zh::pname.Tags) val="标签" ;;              en::pname.Tags) val="Tags" ;;
    zh::pname.ResourceRegionId) val="资源地域" ;; en::pname.ResourceRegionId) val="Resource Region" ;;
    zh::pname.ResourceGroupId) val="资源组 ID" ;; en::pname.ResourceGroupId) val="Resource Group ID" ;;
    zh::pname.Cluster) val="集群" ;;           en::pname.Cluster) val="Cluster" ;;
    zh::pname.TaskId) val="任务 ID" ;;         en::pname.TaskId) val="Task ID" ;;

    # ---------- 默认 fallback ----------
    *)
      if [ "$lang" = "en" ]; then
        LJ_LANG=zh _lj_t "$key" "$@"
        return $?
      fi
      val="$key"
      ;;
  esac

  if [ "$#" -gt 0 ]; then
    # shellcheck disable=SC2059
    printf "$val" "$@"
  else
    printf '%s' "$val"
  fi
}

# ============================================================
# 状态枚举翻译
# 用法： _lj_state_t Running   →  "运行中" / "Running"
#        _lj_state_t Unknown   →  "Unknown" (fallback 原值)
# ============================================================
_lj_state_t() {
  local raw="$1"
  local lang="${LJ_LANG:-zh}"
  case "$lang" in zh|en) ;; *) lang=zh ;; esac

  local key="state.$raw"
  case "${lang}::${key}" in
    zh::state.Running|en::state.Running|\
    zh::state.Creating|en::state.Creating|\
    zh::state.Deleting|en::state.Deleting|\
    zh::state.Extending|en::state.Extending|\
    zh::state.Operating|en::state.Operating|\
    zh::state.Stopped|en::state.Stopped|\
    zh::state.Stopping|en::state.Stopping|\
    zh::state.Starting|en::state.Starting|\
    zh::state.Rebooting|en::state.Rebooting|\
    zh::state.Reimaging|en::state.Reimaging|\
    zh::state.Failed|en::state.Failed|\
    zh::state.Pending|en::state.Pending|\
    zh::state.Using|en::state.Using|\
    zh::state.Unused|en::state.Unused|\
    zh::state.ClusterNodeStopping|en::state.ClusterNodeStopping|\
    zh::state.ClusterNodeStopped|en::state.ClusterNodeStopped|\
    zh::state.UnusedNodeStopping|en::state.UnusedNodeStopping|\
    zh::state.UnusedNodeStopped|en::state.UnusedNodeStopped|\
    zh::state.ClusterNodeRecovering|en::state.ClusterNodeRecovering|\
    zh::state.UnusedNodeRecovering|en::state.UnusedNodeRecovering|\
    zh::state.ClusterNodeShuttingDown|en::state.ClusterNodeShuttingDown|\
    zh::state.ClusterNodeShutdown|en::state.ClusterNodeShutdown|\
    zh::state.ClusterNodeRepairPendingApproval|en::state.ClusterNodeRepairPendingApproval|\
    zh::state.PreparationForRepairingClusterNode|en::state.PreparationForRepairingClusterNode|\
    zh::state.ClusterNodeRepairing|en::state.ClusterNodeRepairing|\
    zh::state.RecoveringClusterNode|en::state.RecoveringClusterNode|\
    zh::state.UnusedNodeRepairPendingApproval|en::state.UnusedNodeRepairPendingApproval|\
    zh::state.UnusedNodeRepairing|en::state.UnusedNodeRepairing|\
    zh::state.RecoveringUnusedNode|en::state.RecoveringUnusedNode|\
    zh::state.ClusterNodeApprovalPendingRenew|en::state.ClusterNodeApprovalPendingRenew|\
    zh::state.ClusterNodeRepairingPendingRenew|en::state.ClusterNodeRepairingPendingRenew|\
    zh::state.ClusterNodeRebootPendingApproval|en::state.ClusterNodeRebootPendingApproval|\
    zh::state.UnusedNodeRebootPendingApproval|en::state.UnusedNodeRebootPendingApproval|\
    zh::state.ClusterNodeRebooting|en::state.ClusterNodeRebooting|\
    zh::state.UnusedNodeRebooting|en::state.UnusedNodeRebooting|\
    zh::state.ReleaseLocking|en::state.ReleaseLocking|\
    zh::state.Releasing|en::state.Releasing|\
    zh::state.Replacing|en::state.Replacing|\
    zh::state.ClusterNodeReconfiguring|en::state.ClusterNodeReconfiguring|\
    zh::state.ClusterNodeUpgradePendingApproval|en::state.ClusterNodeUpgradePendingApproval|\
    zh::state.UnusedNodeUpgradePendingApproval|en::state.UnusedNodeUpgradePendingApproval|\
    zh::state.ClusterNodeUpgrading|en::state.ClusterNodeUpgrading|\
    zh::state.UnusedNodeUpgrading|en::state.UnusedNodeUpgrading|\
    zh::state.SoftwareRestoring|en::state.SoftwareRestoring|\
    zh::state.HealthyUnused|en::state.HealthyUnused|\
    zh::state.SubhealthyUnused|en::state.SubhealthyUnused|\
    zh::state.AbnormalUnused|en::state.AbnormalUnused|\
    zh::state.HealthyUsing|en::state.HealthyUsing|\
    zh::state.SubhealthyUsing|en::state.SubhealthyUsing|\
    zh::state.AbnormalUsing|en::state.AbnormalUsing|\
    zh::state.Success|en::state.Success|\
    zh::state.Repairing|en::state.Repairing|\
    zh::state.WaitingRepair|en::state.WaitingRepair|\
    zh::state.execution_running|en::state.execution_running|\
    zh::state.execution_success|en::state.execution_success|\
    zh::state.execution_fail|en::state.execution_fail|\
    zh::state.execution_pending|en::state.execution_pending)
      _lj_t "$key"
      return 0
      ;;
  esac

  # 无映射 → 原样返回
  printf '%s' "$raw"
}

# ============================================================
# 时长格式化
# 用法： _lj_format_elapsed_t 90    →  "1分30秒" / "1m30s"
# ============================================================
_lj_format_elapsed_t() {
  local s="${1:-0}"
  local lang="${LJ_LANG:-zh}"
  case "$lang" in zh|en) ;; *) lang=zh ;; esac

  if [ "$s" -lt 60 ] 2>/dev/null; then
    if [ "$lang" = "en" ]; then
      printf '%ss' "$s"
    else
      printf '%s秒' "$s"
    fi
  else
    local m=$((s / 60))
    local sec=$((s % 60))
    if [ "$lang" = "en" ]; then
      printf '%dm%ds' "$m" "$sec"
    else
      printf '%d分%d秒' "$m" "$sec"
    fi
  fi
}

export -f _lj_t _lj_state_t _lj_format_elapsed_t
