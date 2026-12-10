# lib/ 开发者地图

灵骏节点运维 Skill 运行时库目录。Agent 在生产环境通过 `source lib/lj_init.sh` 一行完成所有初始化。

## 目录结构

```
lib/
├── lj_init.sh            # 一站式引导入口（Agent 唯一需要 source 的文件）
├── core/
│   ├── i18n.sh           # 中英双语公共层（_lj_t / _lj_state_t / _lj_format_elapsed_t）
│   ├── aliyun-call.sh    # safe_aliyun: 重试 + 审计 + 错误分类
│   ├── aliyun-guard.sh   # 白名单闸门 + CamelCase 拒绝 + Region lock
│   ├── mutate-runner.sh  # safe_mutate / safe_mutate_confirm / safe_mutate_oneshot
│   └── task-poll.sh      # poll_task: 异步任务轮询 + i18n 进度卡片
├── query/
│   └── query.sh          # query <region> <subcmd>: 统一查询入口（11 子命令）
└── README.md             # 本文件
```

## 加载顺序

```mermaid
graph TB
    A[lj_init.sh] --> B[i18n.sh]
    A --> C[aliyun-call.sh]
    A --> D[aliyun-guard.sh]
    A -->|lazy| E[mutate-runner.sh]
    A -->|lazy| F[task-poll.sh]
    A -->|lazy| G[query.sh]
    C --> B
    E --> B
    E --> C
    F --> B
```

## 命名约定

| 类型 | 命名 | 示例 |
|------|------|------|
| 公开函数 | snake_case | `safe_aliyun`, `poll_task`, `query` |
| 内部函数 | `_lj_` 或 `_safe_` 前缀 | `_lj_t`, `_safe_aliyun_classify` |
| 环境变量 | UPPER_SNAKE | `LJ_LANG`, `LJ_SKILL_DIR`, `SAFE_ALIYUN_MAX_RETRIES` |
| 加载守卫 | `*_LOADED=1` | `LJ_I18N_LOADED`, `SAFE_ALIYUN_LOADED` |

## 扩展指南

1. 新增核心 lib：放 `lib/core/`，添加加载守卫 + i18n 自愈
2. 新增查询子命令：在 `lib/query/query.sh` 的 case 分支追加
3. 新增 i18n key：在 `lib/core/i18n.sh` 对应 scope 段追加 zh/en 双行
4. 新增白名单 action：在 `lib/core/aliyun-guard.sh` 的 `LJ_GUARD_WHITELIST` 追加
