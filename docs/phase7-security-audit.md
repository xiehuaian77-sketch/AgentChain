# AgentChain — Phase 7 全面测试与安全审计报告

- **审计对象**: `D:\31986\AgentChain`（Next.js + FastAPI + LangGraph + Solidity/Foundry，单测试网锁定 Base Sepolia `chain_id=84532`）
- **审计角色**: 独立 QA 工程师、DevSecOps 工程师、Web3 安全测试工程师
- **审计原则**: 不新增无关业务功能；发现即分级（P0 → P1 → P2 → P3）；优先修复全部 P0/P1；未执行项如实标记 `NOT RUN`，绝不伪造测试结果。

---

## A. 测试覆盖情况

| 领域 | 检查项 | 验证方式 | 结果 |
| --- | --- | --- | --- |
| **后端 (FastAPI + LangGraph)** | API 输入校验、SIWE 认证与防重放、用户数据隔离、Agent 7 节点状态流转、RPC/LLM 异常处理、任务记录、交易草案与回执校验、速率限制、日志脱敏 | `pytest -v`（含真实 Base Sepolia RPC）、`ruff check`、`mypy` | **PASS**（38/38 通过，0 静分/类型错误） |
| **数据库迁移 (Alembic)** | 迁移链完整性（`0001` → `0002` → `0003`）、离线 DDL 正向/回滚生成；在线 PostgreSQL 执行 | `alembic heads`、`alembic history`、`upgrade head --sql` (325 行)、`downgrade head:base --sql` (62 行) | 离线 SQL **PASS**；在线 PG 容器执行 **NOT RUN**（Docker 守护进程未运行） |
| **前端 (Next.js + wagmi/viem)** | TypeScript 类型、ESLint 规则、钱包守卫/网络切换/交易草案预览/过期与地址切换拦截/回执状态逻辑、生产构建、实跑 HTTP 路由验证（`/`, `/workspace`, `/chat`, `/transactions`, `/tasks`, `/nonexistent-404`） | `tsc --noEmit`、`eslint .`、`vitest run`、`next build`、`next start` + HTTP 探针 | **PASS**（17/17 单元测试通过，8/8 页面构建通过，6/6 实跑 HTTP 路由符合预期） |
| **智能合约 (Solidity + Foundry)** | Solc `0.8.26` 编译、单元测试、权限边界、事件触发、零哈希/重复注册/直转 ETH 拦截、重入风险审计 | `forge build`、`forge test -vv`、静态代码审查 | **PASS**（8/8 通过；`DemoRegistry.sol` 0 编译警告） |
| **10 项安全专项审计** | 私钥入库、API Key 泄漏、跨用户越权、未授权工具调用、Prompt Injection、错误链 ID、草案与最终链上交易一致性、未经确认交易广播、危险日志、API 速率限制 | 代码深审 + `test_phase7_security_audit.py` + `secret_scan.py`（扫描 106 文件） | 发现 **2 个 P0、2 个 P1、3 个 P2**；**全部 P0/P1 及可修 P2 已修复并通过回归验证** |
| **依赖漏洞扫描** | 前端生产依赖审计 (`npm audit --registry=https://registry.npmjs.org/ --omit=dev`)；后端依赖安全扫描 (`pip-audit`) | `npm audit` 已执行；`pip-audit` 未安装 | `npm audit` 发现 0 Critical / 17 High / 12 Moderate（均为 `wagmi@2` 下未使用的 WalletConnect 传递依赖）；`pip-audit` **NOT RUN** |

---

## B. 测试通过数量

| 套件 | 通过数 | 总数 | 备注 |
| --- | ---: | ---: | --- |
| 后端 `pytest -v`（含 1 项真实 Base Sepolia RPC 端到端测试） | **38** | 38 | 含新增 7 项 Phase 7 安全审计回归用例 |
| 前端 `vitest run` | **17** | 17 | 4 个测试文件（含新增 5 项 Phase 7 QA 用例） |
| 合约 `forge test -vv` | **8** | 8 | `DemoRegistryTest` 5/5 + `AgentActionRegistryTest` 3/3 |
| 前端实跑路由 HTTP 烟测 (`next start`) | **6** | 6 | 5 个业务路由 HTTP 200 + 1 个 404 路由 HTTP 404 |
| 静态检查 (`ruff` / `mypy` / `tsc` / `eslint` / `next build` / `alembic --sql` / Secret Scan) | **7** | 7 | 全部 0 阻断错误；106 文件 0 真实密钥泄漏 |
| **自动化用例合计（Unit/Integration/Contract/HTTP）** | **69** | **69** | **100% 通过** |

---

## C. 测试失败数量

- **失败用例数**: **0**（所有已执行的 69 项测试与 7 项静态/构建检查均通过）。

---

## D. 未执行测试（`NOT RUN`）

| 编号 | 未执行项目 | 标记 | 客观原因 |
| --- | --- | --- | --- |
| NR-1 | Playwright 浏览器 E2E 自动化测试（含真实 UI 点击、加载/错误态交互、MetaMask 弹窗取消签名） | `NOT RUN` | `apps/web/package.json` 未安装与配置 `@playwright/test` 及浏览器 E2E 用例（注：全局其他虚拟环境中虽存在 `playwright.exe`，但项目本身未引入 Playwright 套件）。 |
| NR-2 | 真实 PostgreSQL 16 容器在线执行 `alembic upgrade head` / `downgrade` | `NOT RUN` | 宿主 Docker Desktop 守护进程未启动（`//./pipe/dockerDesktopLinuxEngine` 不可达），已通过离线 SQL 生成验证及 SQLite 内存 ORM Schema 验证。 |
| NR-3 | `gitleaks` 二进制与 `pip-audit` / `slither` 工具扫描 | `NOT RUN` | 本机未安装 `gitleaks`、`pip-audit`、`slither`（已用 Python 全仓正则扫描 106 个源码/配置文件替代基础密钥扫描，已通过 `forge build` 内置静态检查替代基础合约 lint）。 |
| NR-4 | Base Sepolia 公开测试网真实部署 `DemoRegistry` 与真实浏览器 MetaMask 签名上链 | `NOT RUN` | 尚未提供含测试网 ETH 的部署账户与浏览器人工交互确认。 |
| NR-5 | 真实 DashScope / OpenAI LLM Key 端到端实时对话压测 | `NOT RUN` | 本地 `.env` 保持占位 `LLM_API_KEY`，未注入真实商业 API Key。 |

---

## E. 安全问题清单（按严重等级排序）

| ID | 等级 | 对应检查项 | 问题描述 | 当前状态 |
| --- | :---: | --- | --- | :---: |
| **SEC-P0-01** | **P0** | #7 草案与最终签名交易一致性 | `POST /api/v1/transactions/{tx_id}/sync` 同步链上回执时仅检查 `receipt.status == 0x1`，**未校验链上真实 `from`、`to`、`value` 与 `input` calldata 是否与原 `TxDraft` 一致**；且 `TransactionDetail` 未暴露 `input_hex`。客户端可提交任意其他已确认交易哈希绕过草案确认。 | **已修复并验证** |
| **SEC-P0-02** | **P0** | #3 跨用户隔离（IDOR） | `POST /api/v1/tx-drafts/register-note` 接收可选 `session_id` 时未校验 `ChatSession.user_id == current_user.id`，用户 B 可将交易草案对应的任务挂载到用户 A 的会话 ID 下。 | **已修复并验证** |
| **SEC-P1-01** | **P1** | #10 API 速率限制 | 后端缺少速率限制中间件，`/api/v1/auth/*`、`/api/v1/chat/sessions/*/messages`、`/api/v1/tx-drafts/*` 与 `/api/blockchain/*` 面临暴力请求、LLM 额度耗尽及 RPC 泛洪风险。 | **已修复并验证** |
| **SEC-P1-02** | **P1** | #9 危险日志与敏感输出 | `JsonLogFormatter` 未对 `extra_fields` 递归脱敏，且缺少对 `private_key`/`mnemonic`/`cookie`/`password`/`signature` 及 RPC URL 内嵌 Key（`/v2/<key>`、`?api_key=`）的脱敏；`httpx` 默认以 INFO 级别打印完整出站 URL；`redact_sensitive_output` 未脱敏带 Key 的 `ACTIVE_RPC_URL` 与 `Bearer` Token。 | **已修复并验证** |
| **SEC-P2-01** | **P2** | 后端健康检查与异常信息 | `app/db/session.py` 未配置 PostgreSQL `connect_timeout`（数据库不可达时 `/api/health` 会阻塞 40s+），且 `check_database_health()` 返回原始 `str(exc)` 存在泄漏连接信息风险。 | **已修复并验证** |
| **SEC-P2-02** | **P2** | 前端确认与列表一致性 | `GET /api/v1/transactions` 缺少 `gas_used`/`revert_reason`/`explorer_url`；前端 `demo-registry-panel.tsx` 签名前未本地校验钱包切换与草案过期，且轮询 `useEffect` 依赖数组引用每次渲染重建。 | **已修复并验证** |
| **SEC-P2-03** | **P2** | 第三方传递依赖漏洞 | `npm audit --omit=dev` 报告 17 High / 12 Moderate（0 Critical），集中于 `wagmi@2.x -> @wagmi/connectors -> @walletconnect/* -> decode-uri-component`（DoS 漏洞）。MVP 仅使用 `injected()` 浏览器钱包，未加载 WalletConnect，升级需破坏性迁移至 `wagmi@3.x`。 | **保留记录（未升级大版本）** |
| **SEC-P3-01** | **P3** | 脚手架合约静态警告 | Phase 2 遗留的 `AgentActionRegistry.sol` 在 `forge build` 时触发 2 条静态 lint 提示（`arbitrary-send-eth`、`reentrancy-eth` on line 97）；尽管其已有 `nonReentrant` 与 CEI 保护，且 MVP 实际使用零警告的 `DemoRegistry.sol`，生产上线前建议清理或显式隔离非 MVP 合约。 | **保留记录** |

### 10 项安全专项核查结论速览
1. **私钥是否进入数据库**：否（12 张表 0 私钥/助记词列，且接口禁止传入 `private_key`，已由 `test_sec1_*` 验证）。
2. **API Key 是否泄漏**：否（全仓 106 文件扫描 0 真实密钥，`/api/health` 与 `/api/v1/settings` 仅返回布尔 `llm_configured`）。
3. **用户 A 是否能访问用户 B 的任务/会话/草案/交易**：否（已修复 `session_id` IDOR，全链路均强制 `user_id` 校验与 `403 FORBIDDEN_RESOURCE`）。
4. **Agent 是否可调用未授权工具**：否（严格白名单 6 个只读工具，`extra="forbid"`，禁止 `rpc_url` 注入，已由 `test_4_*` 与 `test_8_*` 验证）。
5. **Prompt Injection 是否能诱导越权**：否（`Input Guard` 正则拦截 + `<untrusted_user_input>`/`<untrusted_tool_output>` 隔离 + 固定不可变安全策略，已由 `test_7_*` 验证）。
6. **错误链 ID 是否会被接受**：否（`1`/`137`/`8453`/`999999` 在 Auth、Blockchain 与前端守卫均被严格拒绝，仅接受 `84532`）。
7. **交易草案与最终签名交易是否一致**：**已闭环**（修复后 `sync` 强制核对链上 `from`/`to`/`value`/`calldata` 与原 `TxDraft`，任何篡改均拒绝确认、标记失败并写入 `tx.integrity_mismatch` 审计日志）。
8. **是否存在未经确认的交易广播**：否（后端无私钥且无任何 `eth_sendRawTransaction` 调用，仅前端在用户点击确认后调用浏览器钱包 `useSendTransaction`）。
9. **是否存在危险日志**：否（修复后日志消息、异常栈与嵌套 `extra_fields` 全量脱敏，`httpx`/`httpcore` 降噪为 `WARNING`）。
10. **API 是否有必要速率限制**：是（已新增分层滑动窗口限流中间件，超限返回统一 `429 RATE_LIMITED` 与 `Retry-After` 响应头，健康检查豁免）。

---

## F. 修复记录

1. **P0-1 交易草案与链上交易参数强一致性校验**：
   - `services/api/app/blockchain/schemas.py` & `adapter.py`：`TransactionDetail` 新增 `input_hex` 字段。
   - `services/api/app/api/routes/transactions.py`：`sync_transaction_receipt` 强制比对链上 `from`/`to`/`value`/`input_hex` 与原 `TxDraft`；发现篡改立即拒绝确认、置为 `reverted` + 任务 `failed` 并记录 `AuditLog(action="tx.integrity_mismatch")`；RPC 未返回完整交易体时绝不盲目确认。
2. **P0-2 跨用户 `session_id` IDOR 防护**：
   - `services/api/app/tx_drafts/demo_registry.py`：在创建草案前校验传入的 `session_id` 存在且归属当前 `user.id`，否则返回 `404`/`403`。
3. **P1-1 API 分层速率限制中间件**：
   - 新增 `services/api/app/core/rate_limit.py`（线程安全滑动窗口限流器，按 `auth` / `chat` / `tx_draft` / `blockchain` / `default` 分桶，统一错误信封返回 `429 RATE_LIMITED`），并在 `app/core/config.py` 与 `app/main.py` 完成装配。
4. **P1-2 日志与敏感输出全面加固**：
   - `services/api/app/core/logging.py`：扩展密钥/私钥/Cookie/数据库密码/RPC Key URL 脱敏规则，递归脱敏 `extra_fields`，将 `httpx`/`httpcore` 设为 `WARNING`。
   - `services/api/app/agent/guards.py`：`redact_sensitive_output` 增加带密钥的 `ACTIVE_RPC_URL` 与 `Bearer` Token 脱敏。
5. **P2-1 & P2-2 可靠性与前后端一致修复**：
   - `services/api/app/db/session.py`：PostgreSQL 增加 `connect_timeout=3`，健康检查异常仅暴露类型名。
   - `services/api/app/api/routes/system.py`：`GET /api/v1/transactions` 补齐 `gas_used`、`revert_reason`、`explorer_url`。
   - `apps/web/src/components/transactions/demo-registry-panel.tsx`：签名前增加连接钱包地址与草案有效期校验，稳定轮询 `pendingTxIdsKey`。
6. **Phase 7 回归测试补齐**：
   - 新增 `services/api/tests/test_phase7_security_audit.py`（7 项安全回归测试）与 `apps/web/src/lib/__tests__/phase7-qa.test.ts`（5 项前端安全/流程测试），并修正 `test_phase6_tx_flow.py` 中模拟交易的 `input` calldata 使其符合严格校验。

---

## G. 剩余风险

1. **未执行外部真实闭环（中风险）**：Docker 未启动导致未在真实 PostgreSQL 16 容器实跑 `alembic upgrade head`；尚未安装 Playwright 执行浏览器级 E2E；尚未在公开 Base Sepolia 测试网部署 `DemoRegistry` 并使用真实 MetaMask 钱包人工签名验证。
2. **内存级单实例限流局限（低-中风险）**：当前速率限制器为进程内滑动窗口，适合 MVP 单体部署；未来多副本水平扩容时需切换至 Redis 分布式限流。
3. **前端传递依赖 CVE（低风险，P2）**：`wagmi@2.x` 下未使用的 WalletConnect 子依赖存在 17 High / 12 Moderate 告警（0 Critical）；在后续大版本迭代升级至 `wagmi@3.x` 时一并收敛。
4. **Python 依赖自动化漏洞库扫描待补（低风险）**：本机缺少 `pip-audit` 与 `gitleaks`，建议在 Phase 8 CI/CD 流水线中接入 `pip-audit`、`gitleaks`、`Playwright` 与 `Slither`。

---

## H. 是否达到 MVP 发布条件

**结论：达到“代码与安全基线层面的有条件 MVP 发布条件”（无任何未修复 P0/P1 安全缺陷）；进入公开测试网演示前需完成 3 项运维验收动作。**

- **已满足（放行依据）**：
  - 0 未解决 P0、0 未解决 P1 安全漏洞；
  - 后端 38/38（含真实 Base Sepolia RPC）、前端 17/17、合约 8/8、实跑路由 6/6 全部通过；
  - 非托管架构、SIWE 认证与防重放、严格多租户隔离、Agent 白名单工具守卫、草案与链上交易一致性闭环、分层限流与日志脱敏均已代码落盘并自动化验证。
- **公开测试网发布前必做前置检查（Phase 8 部署阶段）**：
  1. 启动 PostgreSQL 16 并实跑 `alembic upgrade head`；
  2. 将 `DemoRegistry.sol` 部署至 Base Sepolia 并填入 `DEMO_REGISTRY_ADDRESS`、真实 `LLM_API_KEY` 与高强度随机 `SESSION_SECRET`；
  3. 用真实 MetaMask 钱包在浏览器走通一次完整 Base Sepolia 签名 → 取消签名 → 再次确认 → 区块浏览器核验回执。
