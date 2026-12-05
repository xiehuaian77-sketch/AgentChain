<p align="center">
  <img src="docs/assets/agentchain-logo.svg" alt="AgentChain Logo" width="640" />
</p>

<p align="center">
  <strong>AI Agent 驱动的非托管 Web3 智能执行与协作平台</strong><br/>
  Modular Monolith · Base Sepolia (Chain ID: 84532) · LangGraph 7-Node Agent · Human-in-the-Loop Signing
</p>

---

## 项目简介

**AgentChain** 让用户通过自然语言安全地使用区块链服务：由受权限约束的 AI Agent 负责需求理解、任务规划、链上只读查询与受控交易草案生成，而**私钥与最终交易签名权始终完全保留在用户浏览器钱包中**。

### 核心设计原则
- **绝对非托管（Zero Custody）**：后端永不读取、存储或传输私钥/助记词，不存在服务端自动广播交易逻辑。
- **单测试网安全锁定**：MVP 默认锁定 **Base Sepolia（`chain_id = 84532`）**，主网写操作默认关闭（`MAINNET_WRITE_ENABLED=false`）。
- **确定性边界与防篡改**：Agent 仅可调用白名单只读工具；交易草案仅允许按 `DemoRegistry` 固定 ABI 编码，并在回执同步时强校验链上 `from`/`to`/`value`/`calldata` 与原草案完全一致。
- **全链路可审计**：SIWE 登录、工具调用、Prompt Injection 拦截、交易草案确认/拒绝与链上回执均持久化至 PostgreSQL 审计表。

---

## 技术架构图

```mermaid
flowchart TB
    subgraph Client["前端层 (apps/web · Next.js 15 + TypeScript + wagmi/viem)"]
        UI["首页 / 工作台 / AI 对话 / 安全交易 / 任务历史"]
        Wallet["MetaMask / EIP-1193 钱包\n(SIWE 签名 & 交易最终确认)"]
    end

    subgraph Proxy["HTTPS 网关 (infra/reverse-proxy/Caddyfile)"]
        Caddy["Caddy 2 (TLS + Security Headers)"]
    end

    subgraph Backend["模块化单体后端 (services/api · Python 3.12 + FastAPI)"]
        MW["请求上下文 · 分层速率限制 · JSON 脱敏日志"]
        Auth["SIWE 认证与多租户隔离\n(HttpOnly Cookie + user_sessions)"]
        Agent["LangGraph 7 节点 AI Agent\nInput Guard → Intent → Planner → Tool Selector\n→ Tool Executor → Synthesizer → Audit Writer"]
        Draft["受控交易草案引擎\n(DemoRegistry 固定 ABI + eth_call 预演 + 一致性校验)"]
        Adapter["Blockchain Adapter\n(超时/退避重试/严格校验)"]
    end

    subgraph DataAndExternal["存储与外部依赖"]
        PG[("PostgreSQL 16\n12 张核心表 + Alembic")]
        RPC["Base Sepolia EVM RPC\n(Chain ID: 84532)"]
        Contract["DemoRegistry.sol\n(Solidity 0.8.26 · 仅存 bytes32 哈希)"]
        LLM["DashScope / OpenAI 兼容 LLM API"]
    end

    UI <--> Wallet
    UI --> Caddy
    Caddy --> MW
    MW --> Auth
    MW --> Agent
    MW --> Draft
    MW --> Adapter
    Agent --> LLM
    Agent --> Adapter
    Draft --> Adapter
    Adapter --> RPC
    Wallet -. "用户确认后直接广播" .-> RPC
    RPC --> Contract
    Auth & Agent & Draft --> PG
```

---

## 核心功能模块

1. **用户工作台 (`/workspace`)**：展示 SIWE 身份、Base Sepolia 链状态、多租户统计指标及实时链上数据查询面板（ETH 余额、ERC-20 余额、区块高度、交易回执）。
2. **AI Agent 对话系统 (`/chat`)**：基于 LangGraph 7 节点状态机与 SSE 流式推送，实时展示推理步骤、白名单只读工具调用卡片、任务停止按钮及 Prompt Injection 拦截提示。
3. **钱包连接与网络守卫**：基于 `wagmi` + `viem` 支持 MetaMask 与 EIP-1193 钱包，自动监听账户/网络切换，非 Base Sepolia 自动弹出红色告警并禁止生成交易。
4. **安全交易草案与人工确认 (`/transactions`)**：针对 `DemoRegistry.registerNote(bytes32)` 生成 12 字段交易草案，完成 `eth_call` 预演与 Gas 估算，展示 7 项确认单，支持拒绝签名、钱包签名、每 4 秒回执轮询及链上参数一致性校验。
5. **任务历史与审计追踪 (`/tasks`)**：按用户严格隔离展示历史任务状态、执行步骤、工具记录与错误信息。

---

## 产品界面预览

| 首页 (`/`) | 工作台 (`/workspace`) |
| :---: | :---: |
| ![Home](docs/assets/screenshots/01-home.png) | ![Workspace](docs/assets/screenshots/02-workspace.png) |

| AI 对话 (`/chat`) | 安全交易 (`/transactions`) |
| :---: | :---: |
| ![Chat](docs/assets/screenshots/03-chat.png) | ![Transactions](docs/assets/screenshots/04-transactions.png) |

---

## 项目目录结构

```text
AgentChain/
├── apps/web/                     # Next.js 15 + Tailwind + shadcn/ui + wagmi/viem 前端
├── services/api/                 # FastAPI + SQLAlchemy 2.0 + Alembic + LangGraph 后端
├── contracts/                    # Solidity 0.8.26 + Foundry 智能合约工程 (DemoRegistry)
├── docs/                         # 完整产品、架构、API、DB、合约、安全、测试、部署与路演文档
│   ├── assets/                   # SVG Logo 与界面截图
│   └── showcase/                 # 演示脚本、PPT、3分钟路演稿与 Release Notes
├── infra/                        # PostgreSQL 初始化脚本与 Caddy HTTPS 反向代理配置
├── .github/workflows/ci.yml      # GitHub Actions 自动化 CI（后端/前端/合约/密钥扫描）
├── docker-compose.yml            # 本地开发编排（PostgreSQL + FastAPI）
├── docker-compose.prod.yml       # 生产环境编排（PostgreSQL + API + Web + Caddy HTTPS）
├── .env.example                  # 开发环境变量模板（不含真实密钥）
├── .env.staging.example          # 测试环境变量模板
├── .env.production.example       # 生产环境变量模板
└── CHANGELOG.md                  # 版本变更记录
```

---

## 环境安装与本地启动教程

### 1. 前置依赖
- **Python**: `3.12+`（推荐配合 `uv`）
- **Node.js**: `20+` & `npm 10+`
- **Foundry**: `forge` / `cast` / `anvil`（用于合约编译与测试）
- **Docker & Docker Compose**: 用于运行 PostgreSQL 16（或使用本机 PostgreSQL）

### 2. 配置环境变量
```bash
cp .env.example .env
# 按需填入 LLM_API_KEY、DEMO_REGISTRY_ADDRESS（切勿提交 .env 到 Git！）
```

### 3. 启动数据库与后端
```bash
# 方式 A：Docker Compose 一键启动 PostgreSQL + FastAPI
docker compose up -d --build
docker compose exec api alembic upgrade head

# 方式 B：本机虚拟环境启动后端（需 PostgreSQL 已运行）
cd services/api
python -m venv .venv
# Windows: .\.venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 4. 启动前端
```bash
cd apps/web
npm ci --legacy-peer-deps
npm run dev
```

### 5. 访问地址
- 前端应用：`http://localhost:3000`
- 后端健康检查：`http://localhost:8000/api/health`
- API 文档（非生产模式）：`http://localhost:8000/docs`

### 6. 运行全套自动化测试
```bash
# 后端（静态检查 + 类型检查 + 单元测试）
cd services/api
ruff check app tests && mypy app tests && pytest -v

# 前端（类型检查 + ESLint + Vitest + 生产构建）
cd apps/web
npm run typecheck && npm run lint && npm test && npm run build

# 智能合约（Foundry）
cd contracts
forge build && forge test -vv
```

---

## 文档导航

| 文档 | 说明 |
| --- | --- |
| [PRD.md](docs/PRD.md) | 产品需求文档（功能边界、用户故事与验收指标） |
| [architecture.md](docs/architecture.md) | 系统架构设计、模块边界与前端路由设计 |
| [api.md](docs/api.md) | 后端 REST / SSE API 接口规范与错误码 |
| [database.md](docs/database.md) | PostgreSQL ER 图、12 张数据表结构与索引说明 |
| [agent-workflow.md](docs/agent-workflow.md) | LangGraph 7 节点 Agent 工作流与工具权限规范 |
| [contracts.md](docs/contracts.md) | `DemoRegistry.sol` 智能合约接口、安全不变量与部署指南 |
| [security.md](docs/security.md) | 安全威胁模型与防御矩阵 |
| [phase7-security-audit.md](docs/phase7-security-audit.md) | Phase 7 全面测试与安全审计报告（69/69 自动化用例通过） |
| [deployment.md](docs/deployment.md) | 开发 / 测试 / 生产部署与运维教程（Docker + Caddy HTTPS + PaaS） |
| [CHANGELOG.md](CHANGELOG.md) | 版本演进历史 |
| [docs/showcase/](docs/showcase/release-notes-v0.1.0-mvp.md) | 演示视频脚本、项目 PPT、3 分钟路演稿与 `v0.1.0-mvp` 发布说明 |
