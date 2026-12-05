# AgentChain 数据库设计文档

> **文档版本**：v1.0（Phase 1 数据库基线）  
> **数据库引擎**：PostgreSQL 16（Docker Compose 官方镜像 `postgres:16-alpine`）  
> **ORM 与迁移工具**：SQLAlchemy 2.0 (Async) + psycopg 3 / asyncpg + Alembic  
> **设计约定**：所有主键使用 `UUID`（应用层或 `gen_random_uuid()` 生成）；时间字段统一使用 `TIMESTAMPTZ`（UTC 存储）；链上金额 Wei 字段统一使用 `NUMERIC(78, 0)`（完整覆盖 `uint256` 精度，杜绝浮点精度丢失）；EVM 地址统一小写规范化存储（`VARCHAR(42)`）。

---

## 1. 数据库 ER 图（Entity-Relationship Diagram）

```mermaid
erDiagram
    users ||--|| user_settings : "has"
    users ||--o{ chat_sessions : "owns"
    users ||--o{ tasks : "initiates"
    users ||--o{ tx_drafts : "owns"
    users ||--o{ transactions : "submits"
    users ||--o{ audit_logs : "triggers"

    chat_sessions ||--o{ chat_messages : "contains"
    chat_sessions ||--o{ tasks : "spawns"

    tasks ||--o{ chat_messages : "linked_to"
    tasks ||--o{ tool_invocations : "executes"
    tasks ||--o{ tx_drafts : "produces"
    tasks ||--o{ transactions : "results_in"

    tool_registry ||--o{ tool_invocations : "defines"
    contract_registry ||--o{ tx_drafts : "targets"
    tx_drafts ||--o| transactions : "confirmed_as"

    users {
        uuid id PK
        varchar wallet_address UK
        varchar ens_name
        varchar display_name
        varchar nonce
        timestamptz nonce_expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    user_settings {
        uuid id PK
        uuid user_id FK
        varchar preferred_model
        numeric max_tx_value_eth
        boolean require_simulation
        boolean auto_refresh_tx
        varchar language
        timestamptz updated_at
    }

    chat_sessions {
        uuid id PK
        uuid user_id FK
        varchar title
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }

    chat_messages {
        uuid id PK
        uuid session_id FK
        uuid task_id FK
        varchar role
        text content
        jsonb metadata
        timestamptz created_at
    }

    tasks {
        uuid id PK
        uuid user_id FK
        uuid session_id FK
        text user_intent
        jsonb plan_json
        varchar status
        text error_message
        timestamptz started_at
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    tool_registry {
        uuid id PK
        varchar name UK
        varchar display_name
        text description
        varchar category
        varchar risk_level
        jsonb input_schema
        boolean is_enabled
        boolean is_builtin
        varchar version
        timestamptz created_at
        timestamptz updated_at
    }

    tool_invocations {
        uuid id PK
        uuid task_id FK
        varchar tool_name FK
        jsonb input_args
        jsonb output_data
        varchar status
        integer latency_ms
        text error_message
        timestamptz created_at
    }

    contract_registry {
        uuid id PK
        integer chain_id
        varchar address
        varchar name
        jsonb abi_json
        jsonb allowed_write_functions
        boolean is_verified
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    tx_drafts {
        uuid id PK
        uuid task_id FK
        uuid user_id FK
        integer chain_id
        varchar from_address
        varchar to_address
        numeric value_wei
        text data_hex
        bigint gas_limit
        numeric max_fee_per_gas_wei
        numeric max_priority_fee_per_gas_wei
        uuid contract_id FK
        varchar function_name
        jsonb decoded_args
        text human_summary
        varchar risk_level
        jsonb risk_warnings
        boolean simulation_passed
        jsonb simulation_result
        varchar draft_hash
        varchar status
        timestamptz expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    transactions {
        uuid id PK
        uuid draft_id FK
        uuid task_id FK
        uuid user_id FK
        integer chain_id
        varchar tx_hash UK
        varchar from_address
        varchar to_address
        numeric value_wei
        bigint nonce
        varchar status
        bigint block_number
        varchar block_hash
        bigint gas_used
        numeric effective_gas_price_wei
        jsonb receipt_json
        text revert_reason
        timestamptz submitted_at
        timestamptz confirmed_at
        timestamptz created_at
        timestamptz updated_at
    }

    audit_logs {
        uuid id PK
        uuid user_id FK
        varchar action
        varchar resource_type
        varchar resource_id
        inet ip_address
        jsonb details
        timestamptz created_at
    }
```

---

## 2. 核心表清单总览（共 11 张表）

| 序号 | 表名 | 所属领域 | 用途说明 |
| :---: | :--- | :--- | :--- |
| 1 | `users` | 认证与用户 | 钱包地址身份与 SIWE Nonce 管理 |
| 2 | `user_settings` | 系统设置 | 个人安全阈值、模型偏好与 UI 开关 |
| 3 | `chat_sessions` | 对话系统 | 多轮对话会话容器 |
| 4 | `chat_messages` | 对话系统 | 对话消息流水（含工具/草案元数据引用） |
| 5 | `tasks` | 任务编排 | 每次 Agent 执行任务的生命周期与计划 |
| 6 | `tool_registry` | 工具注册 | 官方内置工具目录、Schema 与风险分级 |
| 7 | `tool_invocations` | 工具审计 | 任务执行过程中每次工具调用的入参、出参与耗时 |
| 8 | `contract_registry` | 智能合约 | 白名单测试网合约 ABI 与允许写函数清单 |
| 9 | `tx_drafts` | 交易草案 | 未签名交易草案、预演结果、防篡改哈希与有效期 |
| 10 | `transactions` | 交易追踪 | 用户钱包广播后的链上交易哈希、状态与回执 |
| 11 | `audit_logs` | 安全审计 | 关键安全事件（登录、草案确认/拒绝、策略阻断、配置变更） |

---

## 3. 数据表结构与字段详细说明

### 3.1 `users`（用户与钱包身份表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK, DEFAULT gen_random_uuid()` | 用户唯一主键 |
| `wallet_address` | `VARCHAR(42)` | `UNIQUE, NOT NULL` | 小写 EVM 地址（`^0x[0-9a-f]{40}$`） |
| `ens_name` | `VARCHAR(128)` | `NULL` | 可选 ENS 名称缓存 |
| `display_name` | `VARCHAR(64)` | `NULL` | 展示昵称 |
| `nonce` | `VARCHAR(64)` | `NULL` | 当前有效 SIWE 一次性随机挑战值（登录成功后立即清空） |
| `nonce_expires_at` | `TIMESTAMPTZ` | `NULL` | Nonce 过期时间（默认 5 分钟） |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

- **索引**：`ux_users_wallet_address (wallet_address)`。

### 3.2 `user_settings`（用户系统设置表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 主键 |
| `user_id` | `UUID` | `UNIQUE, NOT NULL, FK -> users.id ON DELETE CASCADE` | 关联用户（1:1） |
| `preferred_model` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'qwen-plus'` | 用户选择的 LLM 白名单模型名（具体默认值可随 `.env` 配置） |
| `max_tx_value_eth` | `NUMERIC(36, 18)` | `NOT NULL, DEFAULT 0.1` | 单笔交易草案允许的最高 ETH 限额（受系统硬上限约束） |
| `require_simulation` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | 是否强制要求 `eth_call` 模拟通过才允许确认草案 |
| `auto_refresh_tx` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | 前端是否自动轮询未确认交易 |
| `language` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'zh-CN'` | 界面与回复偏好语言（`zh-CN` / `en-US`） |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

### 3.3 `chat_sessions`（对话会话表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 会话唯一 ID |
| `user_id` | `UUID` | `NOT NULL, FK -> users.id ON DELETE CASCADE` | 会话所属用户 |
| `title` | `VARCHAR(120)` | `NOT NULL, DEFAULT '新对话'` | 会话标题（首轮提问自动摘要生成） |
| `status` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'active'` | 枚举：`active` / `archived` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 最近活跃时间 |

- **索引**：`ix_chat_sessions_user_updated (user_id, updated_at DESC)`。

### 3.4 `chat_messages`（对话消息表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 消息唯一 ID |
| `session_id` | `UUID` | `NOT NULL, FK -> chat_sessions.id ON DELETE CASCADE` | 所属会话 |
| `task_id` | `UUID` | `NULL, FK -> tasks.id ON DELETE SET NULL` | 关联的任务 ID（用户指令及其生成的回复共享同一 `task_id`） |
| `role` | `VARCHAR(16)` | `NOT NULL` | 枚举：`user` / `assistant` / `tool` / `system` |
| `content` | `TEXT` | `NOT NULL` | 消息正文（Markdown 文本） |
| `metadata` | `JSONB` | `NOT NULL, DEFAULT '{}'::jsonb` | 扩展数据（如 `draft_id`、`tool_invocation_ids`、`token_usage`、`citations`） |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |

- **索引**：`ix_chat_messages_session_created (session_id, created_at ASC)`、`ix_chat_messages_task_id (task_id)`。

### 3.5 `tasks`（Agent 任务记录表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 任务唯一 ID（亦作为合约 `bytes32 taskId` 映射来源） |
| `user_id` | `UUID` | `NOT NULL, FK -> users.id` | 发起用户 |
| `session_id` | `UUID` | `NULL, FK -> chat_sessions.id ON DELETE SET NULL` | 来源会话（若从 `/contracts` 手动发起可为 NULL） |
| `user_intent` | `TEXT` | `NOT NULL` | 用户原始需求描述 |
| `plan_json` | `JSONB` | `NULL` | LangGraph Planner 输出的结构化步骤计划 |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'pending'` | 状态枚举：`pending` / `planning` / `running_tools` / `awaiting_confirmation` / `executing` / `succeeded` / `failed` / `rejected` / `cancelled` |
| `error_message` | `TEXT` | `NULL` | 失败或阻断原因（脱敏后可读信息） |
| `started_at` | `TIMESTAMPTZ` | `NULL` | 开始执行时间 |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | 进入终态时间 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

- **索引**：`ix_tasks_user_created (user_id, created_at DESC)`、`ix_tasks_user_status (user_id, status)`。

### 3.6 `tool_registry`（Agent 工具注册表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 主键 |
| `name` | `VARCHAR(64)` | `UNIQUE, NOT NULL` | 工具唯一标识（如 `get_eth_balance`、`build_contract_call_draft`） |
| `display_name` | `VARCHAR(128)` | `NOT NULL` | 工具展示名称 |
| `description` | `TEXT` | `NOT NULL` | 工具功能描述（同时用于 LLM Tool Calling 提示） |
| `category` | `VARCHAR(32)` | `NOT NULL` | 枚举：`chain_read` / `contract_read` / `tx_draft` / `utility` |
| `risk_level` | `VARCHAR(16)` | `NOT NULL` | 枚举：`read_only` / `draft_write`（MVP 无自动广播级工具） |
| `input_schema` | `JSONB` | `NOT NULL` | 工具入参 JSON Schema（严格校验） |
| `is_enabled` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | 当前是否允许被 Agent 路由调用 |
| `is_builtin` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | 是否官方内置（MVP 强制全部为 `TRUE`，禁止动态第三方插件） |
| `version` | `VARCHAR(32)` | `NOT NULL, DEFAULT '1.0.0'` | 工具版本号 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

### 3.7 `tool_invocations`（工具调用追踪表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 调用记录 ID |
| `task_id` | `UUID` | `NOT NULL, FK -> tasks.id ON DELETE CASCADE` | 关联任务 |
| `tool_name` | `VARCHAR(64)` | `NOT NULL, FK -> tool_registry.name` | 调用工具名 |
| `input_args` | `JSONB` | `NOT NULL` | 经过 Schema 校验的入参快照 |
| `output_data` | `JSONB` | `NULL` | 结构化返回结果（超长内容截断保护） |
| `status` | `VARCHAR(16)` | `NOT NULL` | 枚举：`running` / `succeeded` / `failed` / `blocked` |
| `latency_ms` | `INTEGER` | `NULL` | 调用耗时（毫秒） |
| `error_message` | `TEXT` | `NULL` | 异常或策略拦截说明 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 调用时间 |

- **索引**：`ix_tool_invocations_task_created (task_id, created_at ASC)`、`ix_tool_invocations_tool_name (tool_name)`。

### 3.8 `contract_registry`（白名单智能合约表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 合约记录主键 |
| `chain_id` | `INTEGER` | `NOT NULL` | 所属链 ID（MVP 锁定 `11155111`） |
| `address` | `VARCHAR(42)` | `NOT NULL` | 合约小写地址 |
| `name` | `VARCHAR(128)` | `NOT NULL` | 合约名称（如 `AgentActionRegistry`） |
| `abi_json` | `JSONB` | `NOT NULL` | 合约完整标准 ABI JSON 数组 |
| `allowed_write_functions` | `JSONB` | `NOT NULL, DEFAULT '[]'::jsonb` | 允许生成交易草案的写函数白名单（如 `["recordNote", "transferWithMemo"]`） |
| `is_verified` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | 是否在区块浏览器源码验证 |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | 是否处于白名单启用状态 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

- **唯一约束**：`ux_contract_registry_chain_addr UNIQUE (chain_id, address)`。

### 3.9 `tx_drafts`（交易草案表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 草案唯一 ID |
| `task_id` | `UUID` | `NOT NULL, FK -> tasks.id ON DELETE CASCADE` | 关联任务 |
| `user_id` | `UUID` | `NOT NULL, FK -> users.id` | 草案归属用户 |
| `chain_id` | `INTEGER` | `NOT NULL` | 目标链 ID（必须等于 `ACTIVE_CHAIN_ID`） |
| `from_address` | `VARCHAR(42)` | `NOT NULL` | 预期签名钱包地址（必须等于当前登录用户地址） |
| `to_address` | `VARCHAR(42)` | `NOT NULL` | 交易目标地址（收款人或白名单合约） |
| `value_wei` | `NUMERIC(78, 0)` | `NOT NULL, DEFAULT 0` | 转账金额（Wei，精确整数） |
| `data_hex` | `TEXT` | `NOT NULL, DEFAULT '0x'` | ABI 编码后的 Calldata（原生转账为 `0x`） |
| `gas_limit` | `BIGINT` | `NULL` | 模拟估算并加安全冗余后的 Gas Limit |
| `max_fee_per_gas_wei` | `NUMERIC(78, 0)` | `NULL` | EIP-1559 建议最大单价（Wei） |
| `max_priority_fee_per_gas_wei` | `NUMERIC(78, 0)` | `NULL` | EIP-1559 建议优先小费（Wei） |
| `contract_id` | `UUID` | `NULL, FK -> contract_registry.id` | 若为合约调用则指向白名单合约 ID |
| `function_name` | `VARCHAR(128)` | `NULL` | 调用函数名（原生转账为 NULL） |
| `decoded_args` | `JSONB` | `NULL` | 人类可读的解码后函数参数对象 |
| `human_summary` | `TEXT` | `NOT NULL` | 面向用户审阅的自然语言操作摘要 |
| `risk_level` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'low'` | 枚举：`low` / `medium` / `high` |
| `risk_warnings` | `JSONB` | `NOT NULL, DEFAULT '[]'::jsonb` | 风险提示列表（字符串数组） |
| `simulation_passed` | `BOOLEAN` | `NULL` | `eth_call` 预演是否成功 |
| `simulation_result` | `JSONB` | `NULL` | 预演返回数据、错误解码或估算详情 |
| `draft_hash` | `VARCHAR(66)` | `NOT NULL` | 核心交易字段的 `keccak256` 完整性指纹，用于提交前防篡改校验 |
| `status` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'drafted'` | 枚举：`drafted` / `confirmed` / `rejected` / `expired` / `submitted` |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | 草案过期时间（默认 `created_at + 10 minutes`） |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

- **索引**：`ix_tx_drafts_user_status (user_id, status, created_at DESC)`、`ix_tx_drafts_task_id (task_id)`。

### 3.10 `transactions`（链上交易记录表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 交易记录主键 |
| `draft_id` | `UUID` | `UNIQUE, NOT NULL, FK -> tx_drafts.id` | 关联的唯一交易草案（防同一草案重复提交多笔交易） |
| `task_id` | `UUID` | `NOT NULL, FK -> tasks.id` | 关联任务 |
| `user_id` | `UUID` | `NOT NULL, FK -> users.id` | 提交用户 |
| `chain_id` | `INTEGER` | `NOT NULL` | 交易所在链 ID |
| `tx_hash` | `VARCHAR(66)` | `UNIQUE, NOT NULL` | 链上交易哈希（小写 `0x` + 64 hex） |
| `from_address` | `VARCHAR(42)` | `NOT NULL` | 发送方地址 |
| `to_address` | `VARCHAR(42)` | `NOT NULL` | 接收方地址 |
| `value_wei` | `NUMERIC(78, 0)` | `NOT NULL` | 交易金额（Wei） |
| `nonce` | `BIGINT` | `NULL` | 链上实际 Nonce（从 RPC 交易详情回填） |
| `status` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'submitted'` | 枚举：`submitted` / `pending` / `confirmed` / `reverted` / `dropped` |
| `block_number` | `BIGINT` | `NULL` | 打包区块高度 |
| `block_hash` | `VARCHAR(66)` | `NULL` | 打包区块哈希 |
| `gas_used` | `BIGINT` | `NULL` | 实际消耗 Gas |
| `effective_gas_price_wei` | `NUMERIC(78, 0)` | `NULL` | 实际生效 Gas 价格（Wei） |
| `receipt_json` | `JSONB` | `NULL` | 链上回执与解析事件日志快照 |
| `revert_reason` | `TEXT` | `NULL` | 交易回滚时的错误解析文本 |
| `submitted_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 用户上报广播时间 |
| `confirmed_at` | `TIMESTAMPTZ` | `NULL` | 链上确认时间 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 更新时间 |

- **索引**：`ux_transactions_tx_hash (tx_hash)`、`ux_transactions_draft_id (draft_id)`、`ix_transactions_user_created (user_id, created_at DESC)`、`ix_transactions_status (status)`。

### 3.11 `audit_logs`（安全审计日志表）
| 字段名 | 类型 | 约束 | 说明 |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | 审计记录主键 |
| `user_id` | `UUID` | `NULL, FK -> users.id ON DELETE SET NULL` | 操作用户（匿名失败尝试可为 NULL） |
| `action` | `VARCHAR(64)` | `NOT NULL` | 事件类型（如 `auth.login`, `draft.created`, `draft.rejected`, `draft.submitted`, `policy.blocked`, `settings.updated`, `tool.toggled`） |
| `resource_type` | `VARCHAR(64)` | `NOT NULL` | 资源类型（`user` / `task` / `tx_draft` / `transaction` / `tool` / `settings`） |
| `resource_id` | `VARCHAR(64)` | `NULL` | 资源 ID |
| `ip_address` | `INET` | `NULL` | 来源 IP |
| `details` | `JSONB` | `NOT NULL, DEFAULT '{}'::jsonb` | 结构化脱敏详情 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT now()` | 发生时间 |

- **索引**：`ix_audit_logs_user_created (user_id, created_at DESC)`、`ix_audit_logs_action_created (action, created_at DESC)`。

---

## 4. 状态机一致性与数据完整性规则

1. **三表联动状态一致性**：
   - 草案创建成功：`tx_drafts.status = 'drafted'` → `tasks.status = 'awaiting_confirmation'`。
   - 用户拒绝草案或钱包取消签名：`tx_drafts.status = 'rejected'` → `tasks.status = 'rejected'`（写入 `completed_at`）。
   - 草案超时未确认：`tx_drafts.status = 'expired'` → `tasks.status = 'cancelled'`。
   - 用户钱包签名广播并上报 `tx_hash`：`tx_drafts.status = 'submitted'` + 插入 `transactions(status='submitted')` → `tasks.status = 'executing'`（在同一数据库事务内原子更新）。
   - 链上回执确认成功：`transactions.status = 'confirmed'` → `tasks.status = 'succeeded'`。
   - 链上回执失败/丢弃：`transactions.status IN ('reverted', 'dropped')` → `tasks.status = 'failed'`。
2. **防重放与幂等保障**：
   - `transactions.draft_id` 设 `UNIQUE` 约束，保证一份交易草案只能绑定一笔链上交易。
   - `transactions.tx_hash` 设 `UNIQUE` 约束，防止重复上报或冒用已有交易哈希顶替新草案（同时后端同步时会向 Sepolia RPC 核验该 `tx_hash` 的 `from`、`to`、`value` 与草案一致）。
3. **只读迁移策略**：生产及测试环境一律通过 Alembic 版本化迁移脚本变更表结构，启动时执行预置 Seed（写入 7 个内置 `tool_registry` 记录与 Sepolia `AgentActionRegistry` 合约记录）。
