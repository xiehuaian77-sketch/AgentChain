# AgentChain 后端 API 接口设计文档

> **文档版本**：v1.0（Phase 1 接口契约基线）  
> **技术实现**：Python 3.12 + FastAPI + Pydantic v2  
> **接口前缀**：`/api/v1`  
> **协议规范**：RESTful JSON + Server-Sent Events（SSE，用于 AI 对话流式输出）

---

## 1. 通用约定

### 1.1 认证与鉴权机制
- **认证方式**：基于 SIWE（EIP-4361）钱包签名认证，校验通过后服务端签发 `HttpOnly; SameSite=Lax; Secure` 的会话 Cookie（`agentchain_session`，内含签名短周期 JWT，默认有效期 24 小时）。
- **开放接口**（无需登录即可访问）：`GET /api/v1/health`、`POST /api/v1/auth/nonce`、`POST /api/v1/auth/verify`、`GET /api/v1/chain/*`。
- **受保护接口**：其余全部接口必须校验有效会话，且后端严格按 `current_user.id` 做**行级数据隔离**（用户只能访问和操做自己的会话、任务、草案、交易和设置）。

### 1.2 统一响应体与分页格式

**成功响应（标准 JSON）**：
```json
{
  "request_id": "req_01J9X2K8A7B3...",
  "data": { }
}
```

**列表分页响应**：
```json
{
  "request_id": "req_01J9X2K8A7B3...",
  "data": {
    "items": [],
    "total": 42,
    "page": 1,
    "page_size": 20
  }
}
```

**统一错误响应**：
```json
{
  "request_id": "req_01J9X2K8A7B3...",
  "error": {
    "code": "DRAFT_EXPIRED",
    "message": "交易草案已超过 10 分钟有效期，请重新生成或重新模拟。",
    "details": {
      "draft_id": "8e1c...",
      "expires_at": "2026-12-05T06:00:00Z"
    }
  }
}
```

### 1.3 标准业务错误码表

| HTTP 状态码 | 业务错误码 `error.code` | 触发场景 |
| :---: | :--- | :--- |
| `400` | `VALIDATION_ERROR` | 参数格式错误（非法 EVM 地址、非法 `tx_hash`、金额为负等） |
| `400` | `UNSUPPORTED_CHAIN` | 请求链 ID 非当前锁定的单测试网（`11155111`） |
| `401` | `UNAUTHORIZED` | 未登录、Session 过期或 SIWE 签名校验失败 |
| `403` | `FORBIDDEN_RESOURCE` | 尝试访问/操作其他钱包用户的任务、草案或会话 |
| `403` | `POLICY_VIOLATION` | 超出 `max_tx_value_eth`、目标合约不在白名单、函数不在 `allowed_write_functions` 或命中越权拦截 |
| `404` | `RESOURCE_NOT_FOUND` | 会话、任务、草案、交易或合约不存在 |
| `409` | `DRAFT_STATE_CONFLICT` | 草案已被拒绝/已提交，重复操作冲突 |
| `409` | `DRAFT_EXPIRED` | 草案超过 `expires_at` 有效期 |
| `409` | `DRAFT_HASH_MISMATCH` | 提交校验时 `draft_hash` 不匹配或链上交易参数与草案不一致 |
| `422` | `SIMULATION_FAILED` | `eth_call` 预演回滚，阻止确认（当 `require_simulation=true`） |
| `429` | `RATE_LIMITED` | 触发接口限流（如对话、RPC 查询或登录尝试过频） |
| `502` | `RPC_UPSTREAM_ERROR` | 测试网 RPC 超时或上游节点异常 |
| `502` | `LLM_UPSTREAM_ERROR` | DashScope / OpenAI 兼容模型接口超时或异常 |

---

## 2. 完整后端 API 端点清单

### 2.1 系统健康检查

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/health` | 公开 | 检查 FastAPI、PostgreSQL、Sepolia RPC 与 LLM 配置就绪状态（绝不返回任何密钥） |

### 2.2 钱包认证模块（`auth`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `POST` | `/api/v1/auth/nonce` | 公开 | 为指定 `wallet_address` 生成一次性 SIWE `nonce`（5 分钟有效） |
| `POST` | `/api/v1/auth/verify` | 公开 | 验证 SIWE 消息与钱包签名，签发 HttpOnly Cookie 并返回用户信息 |
| `GET` | `/api/v1/auth/me` | 需登录 | 获取当前登录钱包地址、用户信息与生效链 ID |
| `POST` | `/api/v1/auth/logout` | 需登录 | 清除会话 Cookie 并记录审计日志 |

**示例：`POST /api/v1/auth/verify`**
```json
// Request
{
  "message": "agentchain.local wants you to sign in with your Ethereum account:\n0x71C7...\n\nSign in to AgentChain (Sepolia Testnet)\n\nURI: http://localhost:3000\nVersion: 1\nChain ID: 11155111\nNonce: a8f3c91d...\nIssued At: 2026-12-05T05:30:00Z",
  "signature": "0x..."
}

// Response (200)
{
  "request_id": "req_...",
  "data": {
    "user_id": "550e8400-e29b-41d4-a716-446655440000",
    "wallet_address": "0x71c7...",
    "active_chain_id": 11155111
  }
}
```

### 2.3 用户工作台模块（`workspace`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/workspace/summary` | 需登录 | 返回当前钱包余额、待确认草案数、近 7 天任务统计、最近 5 条任务与最近 5 笔交易 |

### 2.4 AI Agent 对话模块（`chat`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `POST` | `/api/v1/chat/sessions` | 需登录 | 创建新对话会话 |
| `GET` | `/api/v1/chat/sessions` | 需登录 | 分页获取当前用户会话列表（支持按 `status` 过滤） |
| `GET` | `/api/v1/chat/sessions/{session_id}` | 需登录 | 获取会话详情与完整历史消息（含关联工具调用摘要与草案卡片状态） |
| `DELETE` | `/api/v1/chat/sessions/{session_id}` | 需登录 | 软归档会话（将 `status` 置为 `archived`，保留审计数据） |
| `POST` | `/api/v1/chat/sessions/{session_id}/messages` | 需登录 | 发送自然语言消息并触发 LangGraph 工作流，返回 **SSE 流（`text/event-stream`）** |

**`POST /api/v1/chat/sessions/{session_id}/messages` 请求体**：
```json
{
  "content": "帮我查一下我当前钱包在 Sepolia 的余额，如果足够就起草一笔给 0x1234...5678 转 0.01 ETH 并附带备注 Phase1Demo 的交易",
  "wallet_address": "0x71c7..."
}
```

**SSE 事件流协议规范（`Content-Type: text/event-stream`）**：

| SSE `event` 名称 | `data` JSON 结构示例 | 含义 |
| :--- | :--- | :--- |
| `task_started` | `{"task_id": "...", "status": "planning"}` | 已创建任务并启动工作流 |
| `status` | `{"task_id": "...", "stage": "running_tools", "message": "正在查询链上余额..."}` | 节点阶段推进提示 |
| `tool_start` | `{"invocation_id": "...", "tool_name": "get_eth_balance", "input_args": {...}}` | 开始执行内置工具 |
| `tool_end` | `{"invocation_id": "...", "tool_name": "get_eth_balance", "status": "succeeded", "latency_ms": 320, "output_summary": {...}}` | 工具执行结束 |
| `token` | `{"delta": "您当前 Sepolia 钱包余额为 0.482 ETH..."}` | Assistant 文本流式增量分片 |
| `draft_created` | `{"task_id": "...", "draft": { ...tx_draft完整对象... }}` | 已生成待用户钱包确认的交易草案 |
| `done` | `{"task_id": "...", "message_id": "...", "task_status": "awaiting_confirmation"}` | 本轮对话流结束 |
| `error` | `{"code": "POLICY_VIOLATION", "message": "..."}` | 发生策略阻断或异常 |

### 2.5 区块链只读查询模块（`chain`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/chain/network` | 公开 | 获取锁定测试网信息（`chain_id`、名称、最新区块高度、Base Fee、RPC 健康与延迟） |
| `GET` | `/api/v1/chain/balance/{address}` | 公开 | 查询指定 EVM 地址的 ETH 余额（Wei + ETH）、是否为合约地址、查询区块号 |
| `GET` | `/api/v1/chain/tx/{tx_hash}` | 公开 | 查询指定交易哈希的详情、回执状态、Gas 消耗、事件数量与 Sepolia Etherscan 链接 |

### 2.6 Agent 工具注册中心模块（`tools`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/tools` | 需登录 | 获取全部内置工具列表、风险级别、Schema、启用状态与调用统计 |
| `GET` | `/api/v1/tools/{name}` | 需登录 | 获取单个工具的详细定义与近期调用指标 |
| `PATCH` | `/api/v1/tools/{name}` | 需登录 | 仅允许切换内置工具的 `is_enabled` 开关（禁止新增/上传外部第三方插件代码） |

### 2.7 智能合约交互模块（`contracts`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/contracts` | 需登录 | 获取当前测试网的白名单合约列表（`is_active = true`） |
| `GET` | `/api/v1/contracts/{contract_id}` | 需登录 | 获取合约完整 ABI、只读函数列表与允许写函数白名单 |
| `POST` | `/api/v1/contracts/{contract_id}/read` | 需登录 | 执行白名单合约的只读函数（`eth_call`），返回解码结果 |
| `POST` | `/api/v1/contracts/{contract_id}/draft` | 需登录 | 手动发起白名单合约写函数调用，经策略校验与预演后生成 `tx_draft`（不广播） |

**示例：`POST /api/v1/contracts/{contract_id}/draft`**
```json
// Request
{
  "function_name": "recordNote",
  "args": {
    "taskId": "0x550e8400e29b41d4a71644665544000000000000000000000000000000000000",
    "note": "AgentChain MVP on-chain verification"
  },
  "value_wei": "0"
}
```

### 2.8 交易草案与确认模块（`tx_drafts`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/tx-drafts/{draft_id}` | 需登录 | 获取单个交易草案详情（含模拟结果、`draft_hash` 与过期倒计时） |
| `POST` | `/api/v1/tx-drafts/{draft_id}/simulate` | 需登录 | 对草案重新执行 `eth_call` 预演与 Gas 估算并刷新预演结果 |
| `POST` | `/api/v1/tx-drafts/{draft_id}/reject` | 需登录 | 用户主动拒绝草案或钱包取消签名；原子更新草案与关联任务状态为 `rejected` |
| `POST` | `/api/v1/tx-drafts/{draft_id}/submit` | 需登录 | 用户在钱包签名广播成功后上报 `tx_hash` 与 `draft_hash`；创建 `transactions` 记录并将任务推进至 `executing` |

**示例：`POST /api/v1/tx-drafts/{draft_id}/submit`**
```json
// Request
{
  "tx_hash": "0x9b7f4c2e1a...64hex",
  "draft_hash": "0x3c1d88a2..."
}

// Response (201)
{
  "request_id": "req_...",
  "data": {
    "transaction_id": "7b2a...",
    "draft_id": "8e1c...",
    "task_id": "4d9f...",
    "tx_hash": "0x9b7f4c2e1a...",
    "status": "submitted",
    "explorer_url": "https://sepolia.etherscan.io/tx/0x9b7f4c2e1a..."
  }
}
```

### 2.9 任务历史模块（`tasks`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/tasks` | 需登录 | 分页查询当前用户的任务历史（支持 `status`、`q` 关键词筛选） |
| `GET` | `/api/v1/tasks/{task_id}` | 需登录 | 获取任务完整详情（含 `plan_json`、`tool_invocations[]`、`tx_drafts[]`、`transactions[]`） |
| `POST` | `/api/v1/tasks/{task_id}/cancel` | 需登录 | 取消处于 `pending` / `awaiting_confirmation` 状态的任务（同步将关联未提交草案置为 `expired`） |

### 2.10 交易记录模块（`transactions`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/transactions` | 需登录 | 分页查询当前用户的链上交易记录（支持按 `status` 筛选） |
| `GET` | `/api/v1/transactions/{tx_id}` | 需登录 | 获取单笔交易完整详情、回执、关联草案与任务信息 |
| `POST` | `/api/v1/transactions/{tx_id}/sync` | 需登录 | 触发后端从 Sepolia RPC 拉取最新交易/回执状态，校验链上参数与草案一致，更新交易与任务终态 |

### 2.11 系统设置模块（`settings`）

| 方法 | 路径 | 鉴权 | 说明 |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/settings` | 需登录 | 获取当前用户设置 + 系统只读配置摘要（锁定链 ID、可选模型白名单、硬限额上限、LLM 密钥是否已配置布尔值） |
| `PATCH` | `/api/v1/settings` | 需登录 | 更新 `preferred_model`、`max_tx_value_eth`（不得高于系统硬上限）、`require_simulation`、`auto_refresh_tx`、`language` |

---

## 3. 速率限制与防滥用基线

| 接口分组 | 默认限流策略（按用户/IP） | 说明 |
| :--- | :--- | :--- |
| `POST /api/v1/auth/*` | `10 req / min` | 防止 Nonce 泛洪与暴力尝试 |
| `POST /api/v1/chat/sessions/*/messages` | `15 req / min` | 控制 LLM Token 消耗与并发 Agent 执行 |
| `GET /api/v1/chain/*` & `POST .../sync` | `60 req / min` | 保护测试网 RPC 配额，并叠加短缓存（区块信息 6s、已确认回执永久缓存） |
| `POST /api/v1/tx-drafts/*` | `20 req / min` | 防止恶意批量生成垃圾草案 |
