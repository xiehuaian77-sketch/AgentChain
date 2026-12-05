---
marp: true
theme: default
paginate: true
backgroundColor: #090d16
color: #f8fafc
---

# AgentChain
### AI Agent 驱动的非托管 Web3 智能执行与协作平台

- **版本**：`v0.1.0-mvp`（Base Sepolia Testnet）
- **定位**：自然语言交互 × 可审计 AI 编排 × 钱包人工确认闭环

---

## 1. 行业痛点：AI 与 Web3 融合的两难

1. **Web3 使用门槛高**：用户需要理解 RPC、Gas、ABI、Calldata 与交易回执，普通用户难以安全操作。
2. **托管式 AI 钱包风险极高**：把私钥交给 Agent 会导致 Prompt Injection、越权转账和单点失窃。
3. **LLM 幻觉与不可审计**：传统聊天机器人经常编造余额或交易状态，缺乏可追溯的工具与任务轨迹。

---

## 2. AgentChain 核心理念

> **AI 负责理解、规划、只读查询与草案生成；人类与钱包始终掌握最终签名权。**

- **Zero Custody（零托管）**：后端绝不接触私钥与助记词，无 `eth_sendRawTransaction`。
- **Deterministic Boundaries（确定性边界）**：白名单只读工具 + 固定 ABI 交易草案，禁止任意 calldata。
- **Verifiable & Auditable（可验证可审计）**：所有节点、工具调用、交易草案与回执均落库留痕。

---

## 3. 核心功能全景（MVP v0.1.0）

| 模块 | 核心能力 |
| --- | --- |
| **身份与钱包** | MetaMask / EIP-1193 连接、SIWE 一次性 Nonce 签名登录、服务端可撤销会话、网络锁（Base Sepolia） |
| **链上只读查询** | 独立 Blockchain Adapter：原生 ETH、ERC-20 余额、区块高度、交易详情与回执 |
| **LangGraph AI Agent** | 7 节点有状态工作流、SSE 流式输出、白名单只读工具、实时停止任务 |
| **安全交易闭环** | `DemoRegistry.sol` 哈希存证、`eth_call` 预演、7 项确认单、钱包签名、回执参数强一致校验 |
| **多租户与审计** | 严格 `user_id` 隔离、任务历史追踪、交易记录、分级 API 速率限制与全量日志脱敏 |

---

## 4. 系统技术架构（模块化单体）

- **前端**：Next.js 15 + TypeScript + Tailwind CSS + shadcn/ui + `wagmi` / `viem`
- **后端**：Python 3.12 + FastAPI + SQLAlchemy 2.0 + Alembic + LangGraph
- **模型层**：DashScope / OpenAI 兼容流式 API
- **数据层**：PostgreSQL 16（12 张核心表，含 `user_sessions` 与 `audit_logs`）
- **合约层**：Solidity `0.8.26` + Foundry（`DemoRegistry.sol`）
- **运维层**：Docker Compose + Caddy 自动 HTTPS + GitHub Actions CI

---

## 5. LangGraph 7 节点安全编排

```text
Input Guard ──► Intent Classifier ──► Planner ──► Tool Selector ──► Tool Executor ──► Result Synthesizer ──► Audit Writer
    │                                                                     │
    └─ 拦截 Prompt Injection / 私钥 / 写操作                                └─ 仅执行白名单 6 个只读工具（禁止 rpc_url 注入）
```

- 用户输入与工具返回均以 `<untrusted_*>` 标签隔离；
- RPC 或 LLM 失败如实报错，绝不伪造 `0` 余额或虚假成功。

---

## 6. 安全交易闭环（Human-in-the-Loop）

1. **受控草案**：后端按 `DemoRegistry` 固定 ABI 编码 `registerNote(bytes32)`（仅上链 `keccak256` 哈希）。
2. **链上预演**：执行 `eth_call` 与 `eth_estimateGas`，生成防篡改 `draft_hash` 与 10 分钟 TTL。
3. **7 项人工确认**：前端展示网络、From、To、方法、参数、预估 Gas、风险说明。
4. **钱包签名**：由浏览器钱包直接签名广播；用户拒绝即记录 `rejected`。
5. **强一致回执核验**：后端 `/sync` 强制核对链上 `from`/`to`/`value`/`calldata` 与原草案一致，否则拒绝确认并写入 `tx.integrity_mismatch` 审计日志。

---

## 7. 安全审计与工程质量验证（Phase 7）

- **自动化测试**：后端 `38/38`（含真实 Base Sepolia RPC）、前端 `17/17`、合约 `8/8`、实跑路由 `6/6` —— **69/69 全绿**。
- **静态质量**：`ruff` 0 错、`mypy` 44 文件 0 错、`tsc --noEmit` 0 错、`eslint` 0 错、`next build` 8/8 页面通过。
- **安全闭环修复**：修复 P0 草案-链上交易一致性校验、P0 `session_id` 跨用户 IDOR、P1 分层 API 速率限制、P1 嵌套日志与 RPC URL 脱敏。

---

## 8. 生产安全与部署架构

- **三环境隔离**：`development` / `staging` / `production` 独立配置模板，严禁密钥入库。
- **启动强拦截**：生产模式强制校验 `SESSION_SECRET >= 32`、`SESSION_COOKIE_SECURE=true`、禁止 CORS `*`、强制 `MAINNET_WRITE_ENABLED=false`。
- **容器与 HTTPS**：非 Root 多阶段 Docker 镜像 + PostgreSQL 仅内网暴露 + Caddy 自动 TLS 与 HSTS 安全头。

---

## 9. 典型应用场景

1. **Web3 研发与测试团队**：通过自然语言快速排障链上交易、检查测试网状态并留存审计轨迹。
2. **安全存证与协作**：将文档/决策摘要哈希上链存证，原始机密文本保留链下。
3. **合规 AI 链上助手底座**：为企业级 DeFi/DAO 协作提供“AI 规划 + 多签/钱包审批”的标准化安全底座。

---

## 10. 后续演进路线（Roadmap）

- **v0.2**：接入 Playwright E2E 自动化测试、Redis 分布式限流、多合约白名单治理面板。
- **v0.3**：支持多测试网切换（Base Sepolia / Arbitrum Sepolia / Ethereum Sepolia）与只读组合资产分析。
- **v1.0**：引入 Safe 多签工作流集成、细粒度策略引擎与专业第三方智能合约审计。

---

## 11. 谢谢观看 · Q&A

- **项目版本**：`AgentChain v0.1.0-mvp`
- **完整文档**：`README.md` / `docs/PRD.md` / `docs/architecture.md` / `docs/phase7-security-audit.md` / `docs/deployment.md`
- **原则承诺**：非托管 · 可审计 · 不盲签 · 真实可验证
