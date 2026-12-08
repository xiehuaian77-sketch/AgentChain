# AgentChain 公网部署逐步手册（Vercel + Render + Base Sepolia）

本手册面向 **Vercel（Next.js 前端） + Render（FastAPI 后端 + PostgreSQL 16）** 的免自建服务器公网部署方案，严格区分生产安全配置，**不涉及任何付费资源的自动创建**。

---

## 一、部署前必须准备的外部条件（前置清单）

1. **GitHub 仓库**：`https://github.com/xiehuaian77-sketch/AgentChain`（`main` 分支，合并 `phase9/ci-and-deploy-prep` 修复跨站 Cookie 与 CI 误报后即可部署）。
2. **Base Sepolia 已部署合约地址（`DEMO_REGISTRY_ADDRESS`）**：需使用含少量 Base Sepolia 测试 ETH 的钱包执行：
   ```bash
   cd contracts
   forge script script/DeployDemoRegistry.s.sol:DeployDemoRegistry --rpc-url https://sepolia.base.org --broadcast
   ```
3. **LLM API Key**：DashScope 或 OpenAI 兼容 API Key（仅在 Render 控制台填入，绝不入库）。
4. **平台账号**：Vercel 账号（绑定 GitHub）、Render 账号（绑定 GitHub）。

---

## 二、第一步：部署后端与 PostgreSQL（Render）

1. 登录 [Render Dashboard](https://dashboard.render.com/) → **New +** → **Blueprint** → 选择 `AgentChain` 仓库。
2. Render 会自动读取根目录 [render.yaml](../../render.yaml)，创建：
   - `agentchain-postgres`（PostgreSQL 16）
   - `agentchain-api`（基于 `services/api/Dockerfile`）
3. 在创建向导或 Service **Environment** 中补齐以下手动变量（标记 `sync: false` 项）：
   - `LLM_API_KEY`：填入真实 DashScope / OpenAI 兼容 Key
   - `DEMO_REGISTRY_ADDRESS`：填入 Base Sepolia 已部署的 `DemoRegistry` 地址（如无，保留空串，交易草案将安全拦截并提示未配置）
   - `CORS_ORIGINS`：先填临时占位（待 Vercel 域名生成后改为 `https://<your-app>.vercel.app`）
   - `SIWE_ALLOWED_DOMAINS`：先填临时占位（待 Vercel 域名生成后改为 `<your-app>.vercel.app`）
4. **数据库迁移**：`render.yaml` 已配置 `preDeployCommand: alembic upgrade head`，每次部署前自动在 PostgreSQL 16 执行迁移至 `0003_add_agent_task_columns`。
5. 记录 Render 分配的后端公网 HTTPS 地址，例如：`https://agentchain-api.onrender.com`。
6. 验证后端健康检查：
   ```bash
   curl -fsS https://agentchain-api.onrender.com/api/health
   # 期望返回: {"data":{"status":"ok","database":{"status":"connected"},"network":{"chain_id":84532}}}
   ```

---

## 三、第二步：部署前端（Vercel）

1. 登录 [Vercel Dashboard](https://vercel.com/) → **Add New...** → **Project** → 导入 `AgentChain` 仓库。
2. **关键构建设置**：
   - **Framework Preset**：`Next.js`
   - **Root Directory**：`apps/web`
   - **Install Command**：`npm ci --legacy-peer-deps`
   - **Build Command**：`npm run build`
3. **配置 Environment Variables**：
   - `NEXT_PUBLIC_API_BASE_URL` = `https://agentchain-api.onrender.com`（末尾不要加 `/`）
   - `NEXT_PUBLIC_ACTIVE_CHAIN_ID` = `84532`
   - `NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS` = `<与后端一致的 DemoRegistry 地址>`
4. 点击 **Deploy**，记录 Vercel 分配的 HTTPS 域名，例如：`https://agentchain-web.vercel.app`。

---

## 四、第三步：回填 CORS、SIWE 域名与跨站 Cookie 检查

1. 回到 Render → `agentchain-api` → **Environment**，更新：
   - `CORS_ORIGINS` = `https://agentchain-web.vercel.app`（**禁止 `*`**）
   - `SIWE_ALLOWED_DOMAINS` = `agentchain-web.vercel.app`
   - 确认 `SESSION_COOKIE_SECURE` = `true`
   - 确认 `SESSION_COOKIE_SAMESITE` = `none`（因 Vercel 与 Render 属于跨站不同主域，必须为 `none` 且配合 `Secure=true` 才能携带 `HttpOnly` 会话 Cookie；若后续绑定同一主域下的 `app.domain.com` 与 `api.domain.com`，可改为 `lax`）
   - 确认 `MAINNET_WRITE_ENABLED` = `false`
   - 确认 `APP_ENV` = `production`、`APP_DEBUG` = `false`
2. 触发 Render **Manual Deploy** 使新环境变量生效。

---

## 五、第四步：上线后 8 项验收清单

| 编号 | 验收项 | 验证方法 |
| --- | --- | --- |
| 1 | 前端访问正常 | 打开 `https://agentchain-web.vercel.app`，检查 5 个页面均正常渲染且无控制台报错 |
| 2 | 后端健康检查 & HTTPS 安全头 | `curl -fsSI https://agentchain-api.onrender.com/api/health` 确认 HTTP 200 且含 `Strict-Transport-Security`、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`，且 `/docs` 返回 404（生产关闭） |
| 3 | 数据库连接正常 | `/api/health` 返回 `database.status == "connected"` |
| 4 | 钱包连接 & SIWE 登录 | MetaMask 切至 Base Sepolia（84532），签名登录后刷新页面，`/api/v1/auth/me` 仍保持登录态（验证跨站 Cookie 生效） |
| 5 | 链上只读查询正常 | 在 `/workspace` 查询任意 Base Sepolia 地址原生 ETH / USDC 余额，确认返回真实区块高度 |
| 6 | AI Agent 对话与流式 SSE | 在 `/chat` 发送余额查询，确认流式回复与工具调用卡片正常；发送提示词注入确认被拦截 |
| 7 | 测试网交易草案与签名闭环 | 在 `/transactions` 生成 `registerNote` 草案，核对 7 项信息后钱包签名，等待 `pending -> confirmed` |
| 8 | 日志脱敏检查 | 在 Render Logs 检索确认无 `sk-`、`Bearer`、Cookie 或私钥片段明文输出 |
