# AgentChain 系统架构设计文档

> **文档版本**：v1.0（Phase 1 架构基线）  
> **架构模式**：模块化单体架构（Modular Monolith）  
> **核心技术栈**：Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui + wagmi/viem ｜ Python 3.12 + FastAPI + LangGraph + SQLAlchemy ｜ PostgreSQL 16 ｜ Solidity + Foundry ｜ Docker Compose

---

## 1. 架构设计原则

1. **模块化单体优先（Modular Monolith）**：第一版 MVP 严格禁止拆分微服务。后端所有业务域（认证、对话、Agent 编排、工具注册、链上只读、合约草案、任务与交易追踪）内聚在单一 FastAPI 进程内，通过清晰的 Python 包边界与 Service/Repository 分层解耦，降低运维与联调复杂度，为未来演进保留拆边界能力。
2. **非托管执行分离（Control Plane vs Signing Plane）**：
   - 后端（Control Plane）只负责理解意图、只读查询、构造未签名交易草案、执行 `eth_call` 预演、策略审计与回执追踪，**永远不持有私钥，永远不发起 `eth_sendRawTransaction`**。
   - 钱包与浏览器前端（Signing Plane）是唯一拥有私钥与签名权限的实体，负责展示草案、核验 `draft_hash` 与网络 ID，并在用户显式批准后签名广播。
3. **单一测试网强约束**：服务端启动时强制绑定唯一测试网配置（`ACTIVE_CHAIN_ID=11155111`，Ethereum Sepolia），拒绝一切跨链或主网交易草案请求。
4. **全链路可验证性**：每一轮对话关联 `session_id` → `task_id` → `tool_invocations` → `tx_drafts` → `transactions`，确保 AI 输出的每一个链上结论与执行结果都可追溯到真实区块与交易哈希。

---

## 2. 系统总体架构图

```mermaid
flowchart TB
    subgraph Client["客户端层 (Browser / Next.js 15 App Router)"]
        UI["UI 视图层<br/>Tailwind CSS + shadcn/ui"]
        State["客户端状态层<br/>TanStack Query + SSE Stream"]
        WalletSDK["Web3 钱包层<br/>wagmi + viem (EIP-1193/6963)"]
        ExtWallet["用户外部 EVM 钱包<br/>MetaMask / Rabby (私钥驻留)"]
        UI --> State
        UI --> WalletSDK
        WalletSDK <--> ExtWallet
    end

    subgraph Backend["模块化单体后端 (FastAPI + Python 3.12)"]
        APIRouter["API 网关层 (/api/v1 REST + SSE)<br/>CORS / Auth / RateLimit / Schema校验"]
        subgraph Modules["领域模块层"]
            AuthMod["auth 模块<br/>SIWE Nonce & Session"]
            ChatMod["chat & tasks 模块<br/>会话/任务状态机"]
            AgentMod["agent 模块 (LangGraph)<br/>Guard / Planner / Router / Synthesizer"]
            ToolMod["tools 模块<br/>内置工具注册中心"]
            ChainMod["web3_client 模块<br/>只读 RPC / 模拟预演 / 回执同步"]
            DraftMod["tx_drafts & contracts 模块<br/>白名单 ABI / 策略校验 / 草案签名哈希"]
            SettingsMod["settings & audit 模块<br/>安全阈值 / 审计日志"]
        end
        APIRouter --> AuthMod & ChatMod & ToolMod & ChainMod & DraftMod & SettingsMod
        ChatMod --> AgentMod
        AgentMod --> ToolMod
        ToolMod --> ChainMod & DraftMod
    end

    subgraph External["外部基础设施与链上环境"]
        PG[("PostgreSQL 16<br/>业务数据 + 任务/草案/交易 + 审计日志")]
        LLM["LLM 服务<br/>DashScope / OpenAI 兼容 API"]
        RPC["Ethereum Sepolia RPC<br/>(Alchemy / Infura / 公共只读节点)"]
        Contract["Solidity MVP 合约<br/>AgentActionRegistry (Foundry 部署)"]
    end

    State <-->|"HTTPS REST / SSE"| APIRouter
    ExtWallet -->|"签名并广播 Raw Tx"| RPC
    Modules <-->|"SQLAlchemy Async + Alembic"| PG
    AgentMod <-->|"OpenAI Compatible HTTPS"| LLM
    ChainMod <-->|"JSON-RPC (只读 / eth_call / receipt)"| RPC
    RPC <--> Contract
```

---

## 3. 后端模块化单体分层与代码组织

后端位于 `apps/api/`，采用标准四层职责分离：**Router（接口层） → Service（应用服务层） → Domain/Agent（领域与编排层） → Repository（数据访问层）**。

```text
apps/api/app/
├── main.py                  # FastAPI 应用装配、生命周期、异常处理、中间件
├── core/
│   ├── config.py            # pydantic-settings 强类型环境变量配置
│   ├── security.py          # Session Cookie / JWT / SIWE 签名验证 / 策略限额校验
│   ├── logging.py           # 结构化日志与脱敏过滤器（屏蔽任何 Key/Token）
│   └── errors.py            # 统一业务错误码与 HTTP 映射
├── db/
│   ├── session.py           # AsyncEngine & AsyncSession 工厂
│   ├── models/              # SQLAlchemy 2.0 ORM 模型（对应 database.md 11 张表）
│   └── migrations/          # Alembic 数据库迁移脚本
├── modules/
│   ├── auth/                # SIWE Nonce 生成、签名登录、当前用户信息
│   ├── workspace/           # 工作台聚合指标查询
│   ├── chat/                # 会话与消息管理、SSE 流式响应编排
│   ├── tasks/               # 任务状态机与历史查询
│   ├── tools/               # 内置工具注册表管理与调用日志记录
│   ├── contracts/           # 白名单合约管理、ABI 编码/解码与只读调用
│   ├── tx_drafts/           # 草案生成、策略校验、模拟预演、draft_hash 计算、拒绝与提交
│   ├── transactions/        # 链上交易追踪与回执同步服务
│   └── settings/            # 用户偏好与安全阈值管理
├── agent/
│   ├── state.py             # LangGraph AgentState 定义
│   ├── graph.py             # LangGraph StateGraph 编排与条件路由
│   ├── llm.py               # DashScope / OpenAI 兼容客户端工厂
│   ├── guards.py            # Prompt Injection 与越权意图拦截规则
│   └── tools_impl/          # 7 个内置受控工具的具体实现
└── web3_client/
    ├── provider.py          # 只读 Web3 AsyncHTTPProvider（带超时、重试与链 ID 强校验）
    ├── queries.py           # 余额、交易详情、回执、区块与 Gas 价格查询
    └── simulator.py         # eth_call 模拟预演与 EIP-1559 费用估算
```

---

## 4. 前端页面与路由设计（Next.js App Router）

前端位于 `apps/web/`，基于 Next.js App Router + TypeScript + Tailwind CSS + shadcn/ui + `wagmi` + `viem` 构建。

### 4.1 全局布局框架
- **左侧导航栏（Sidebar）**：工作台、AI 对话、链上查询、智能合约、工具中心、任务历史、交易记录、系统设置。
- **顶部栏（Topbar）**：Sepolia 测试网状态指示灯（含链 ID 校验警告）、当前钱包连接按钮（`Connect Wallet` / 地址与余额下拉菜单）、登录态（SIWE 已认证标识）。
- **全局 Provider 嵌套顺序**：`WagmiProvider` → `QueryClientProvider` → `AuthProvider (SIWE)` → `ToastProvider`。

### 4.2 页面与路由清单

| 路由路径 | 页面名称 | 所属产品模块 | 核心组件与功能 | 依赖后端 API |
| :--- | :--- | :--- | :--- | :--- |
| `/` | 用户工作台 | 模块 1 | 资产概览、待确认草案提醒、快捷 Prompt 卡片、最近任务与交易 | `GET /workspace/summary`, `GET /chain/network` |
| `/chat` | AI 对话入口 | 模块 2 | 会话列表、快速开启新会话、示例提示词 | `GET/POST /chat/sessions` |
| `/chat/[sessionId]` | AI 对话详情 | 模块 2、7 | SSE 流式对话流、工具调用轨迹折叠卡片、交易草案审阅与钱包签名确认卡片 | `GET /chat/sessions/{id}`, `POST .../messages`, `POST /tx-drafts/{id}/*` |
| `/explorer` | 区块链数据查询 | 模块 4 | 地址余额查询器、交易哈希详情面板、网络 Gas 与最新区块状态 | `GET /chain/network`, `GET /chain/balance/{address}`, `GET /chain/tx/{tx_hash}` |
| `/contracts` | 智能合约交互 | 模块 6、7 | 白名单合约卡片、Read 函数调用表单、Write 函数草案生成与确认抽屉 | `GET /contracts`, `POST /contracts/{id}/read`, `POST /contracts/{id}/draft` |
| `/tools` | 工具注册中心 | 模块 5 | 内置 7 工具清单、风险等级徽章、Schema 查看弹窗、启用/停用开关、统计指标 | `GET /tools`, `PATCH /tools/{name}` |
| `/tasks` | 任务历史列表 | 模块 8 | 状态筛选器、分页表格、状态徽章（规划/待确认/执行中/成功/失败/拒绝） | `GET /tasks` |
| `/tasks/[taskId]` | 任务执行详情 | 模块 8 | 意图与计划 JSON 视图、工具调用时间线、关联草案快照、交易回执链接 | `GET /tasks/{id}`, `POST /tasks/{id}/cancel` |
| `/transactions` | 交易记录列表 | 模块 9 | 交易哈希列表、状态过滤、Sepolia Etherscan 外链、一键同步链上回执 | `GET /transactions`, `POST /transactions/{id}/sync` |
| `/settings` | 系统设置 | 模块 10 | 锁定网络只读信息、模型偏好选择、单笔金额上限（`max_tx_value_eth`）与模拟开关 | `GET /settings`, `PATCH /settings` |

### 4.3 前端状态管理策略
- **服务端数据缓存**：统一使用 `@tanstack/react-query` 管理 REST 数据与轮询（如对 `pending`/`submitted` 交易每 5 秒轮询同步一次，进入终态后停止）。
- **流式对话状态**：使用原生 `fetch` + `ReadableStream` 解析后端 SSE 事件（`token`、`status`、`tool_start`、`tool_end`、`draft_created`、`done`、`error`）。
- **链上钱包状态**：完全交由 `wagmi` Hooks（`useAccount`、`useChainId`、`useSwitchChain`、`useSignMessage`、`useSendTransaction`、`useWaitForTransactionReceipt`）管理，不自建冗余钱包状态机。

---

## 5. 智能合约设计与交互流程（Solidity + Foundry）

### 5.1 MVP 智能合约：`AgentActionRegistry.sol`
为了在遵循“不发币、不托管、不做杠杆/跨链”边界的同时完整验证 AI 智能合约交互能力，MVP 在 `contracts/src/` 中开发并部署一个轻量级、可验证、开源审计友好的核心合约 `AgentActionRegistry.sol`（基于 Foundry 编译测试，部署至 Ethereum Sepolia）：

- **只读函数（Read）**：
  - `getNote(bytes32 taskId) external view returns (address author, string memory note, uint256 timestamp)` — 按任务 ID 查询链上存证内容。
  - `getUserActionCount(address user) external view returns (uint256)` — 查询某地址累计执行的链上协作动作次数。
- **白名单写函数（Write，必须经草案确认与钱包签名）**：
  - `recordNote(bytes32 taskId, string calldata note) external` — 将任务 ID 与简短存证说明写入链上并触发 `NoteRecorded(bytes32 indexed taskId, address indexed author, string note, uint256 timestamp)` 事件。
  - `transferWithMemo(address payable recipient, bytes32 taskId, string calldata memo) external payable` — 非托管原子转账：合约本身**不留存用户资金**，在单笔交易内将 `msg.value` 立即转发给 `recipient` 并触发 `MemoTransferExecuted` 事件（配合 `ReentrancyGuard` 与非零地址校验）。

### 5.2 智能合约交易草案生成与执行全链路时序图

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户 & 浏览器钱包 (wagmi)
    participant W as Next.js 前端
    participant A as FastAPI + LangGraph 后端
    participant DB as PostgreSQL
    participant RPC as Sepolia RPC / 合约

    U->>W: 输入“帮我向 0xAbc... 转 0.01 ETH 并附上备注 Demo”
    W->>A: POST /api/v1/chat/sessions/{id}/messages (SSE)
    A->>DB: 创建 task (status=planning) & 记录 user message
    A->>DB: 校验 contract_registry 白名单 & user_settings.max_tx_value_eth
    A->>A: 编码 calldata (transferWithMemo) 并构造未签名交易参数
    A->>RPC: eth_call 模拟执行 + eth_estimateGas + 获取 EIP-1559 费率
    RPC-->>A: simulation_passed=true, gas_limit, maxFeePerGas
    A->>A: 计算 draft_hash = keccak256(chainId, from, to, value, data, expiresAt)
    A->>DB: 写入 tx_drafts (status=drafted, TTL=10min), 更新 task=awaiting_confirmation
    A-->>W: SSE 推送 draft_created 事件 (完整草案 JSON)
    W-->>U: 渲染交易草案确认卡片 (金额/目标/函数/参数/Gas/风险)

    U->>W: 点击“确认并在钱包签名”
    W->>W: 校验当前钱包地址==draft.from_address, chainId==11155111, 未过期
    W->>U: 调用 wagmi sendTransaction(to, value, data, gas)
    U->>RPC: 用户在钱包弹窗确认签名并直接广播 Raw Tx
    RPC-->>U: 返回 tx_hash
    U-->>W: 回调获得 tx_hash

    W->>A: POST /api/v1/tx-drafts/{draft_id}/submit { tx_hash }
    A->>DB: 校验草案归属与状态, 更新 draft=submitted, 创建 transactions(status=submitted), task=executing
    A-->>W: 返回 transaction 记录

    loop 链上回执追踪 (后端同步 / 前端轮询)
        W->>A: POST /api/v1/transactions/{tx_id}/sync
        A->>RPC: eth_getTransactionReceipt(tx_hash)
        RPC-->>A: 返回回执 (status=1, blockNumber, gasUsed, logs)
        A->>DB: 更新 transactions=confirmed, 更新 task=succeeded
        A-->>W: 返回已确认回执与 Etherscan 链接
    end
```

---

## 6. 部署与本地开发拓扑（Docker Compose）

MVP 本地与单机测试环境采用统一的 `docker-compose.yml` 编排，实现零手工建库一键启动：

| 服务名 | 镜像 / 构建源 | 端口映射 | 持久化 / 依赖 | 职责 |
| :--- | :--- | :---: | :--- | :--- |
| `postgres` | `postgres:16-alpine` | `5432:5432` | 命名卷 `agentchain_pgdata` + `pg_isready` 健康检查 | 核心关系数据库 |
| `api` | `./apps/api/Dockerfile`（Python 3.12 + uv） | `8000:8000` | `depends_on: postgres (healthy)` | 模块化单体后端 + LangGraph Agent |
| `web` | `./apps/web/Dockerfile`（Node.js + Next.js） | `3000:3000` | `depends_on: api` | 前端 Web 应用 |
| `anvil` *(profile: dev)* | Foundry `anvil` | `8545:8545` | 仅开发/自动化测试按 `--profile dev` 启动 | 本地 EVM 测试节点（可选） |

> **配置隔离要求**：所有敏感配置（`LLM_API_KEY`、`SEPOLIA_RPC_URL`、`SESSION_SECRET`、`DATABASE_URL`）一律通过根 `.env` 注入容器环境变量，代码仓库仅提交不含真实凭据的 `.env.example`。
