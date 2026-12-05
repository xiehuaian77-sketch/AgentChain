# AgentChain 部署与运维教程

本指南涵盖 **开发（development）**、**测试（staging）** 与 **生产（production）** 三套环境的标准部署流程、安全基线、HTTPS/CORS 配置与回滚检查。

> **安全红线**：
> 1. 严禁将任何真实 `LLM_API_KEY`、`SESSION_SECRET`、`POSTGRES_PASSWORD` 或钱包私钥提交至 Git 仓库。
> 2. MVP 阶段强制锁定 **Base Sepolia（`chain_id=84532`）**，`MAINNET_WRITE_ENABLED=false` 默认关闭且不可在 MVP 生产开启。

---

## 1. 环境区分矩阵

| 配置项 | Development (`.env`) | Staging (`.env.staging`) | Production (`.env.production`) |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | `staging` | `production`（触发启动强校验） |
| `APP_DEBUG` | `true` | `false` | `false`（自动关闭 `/docs` 与 `/redoc`） |
| `SESSION_COOKIE_SECURE` | `false`（HTTP localhost） | `true`（强制 HTTPS） | `true`（强制 HTTPS + HSTS） |
| `CORS_ORIGINS` | `http://localhost:3000` | `https://staging.<domain>` | `https://<domain>`（禁止 `*`） |
| `SIWE_ALLOWED_DOMAINS` | `localhost:3000,127.0.0.1:3000` | `staging.<domain>` | `<domain>` |
| `ACTIVE_CHAIN_ID` | `84532` | `84532` | `84532` |
| `MAINNET_WRITE_ENABLED` | `false` | `false` | `false` |
| `RATE_LIMIT_AUTH_PER_MINUTE` | `30` | `20` | `15` |

---

## 2. 生产部署架构（推荐方案）

### 方案 A：单机 Docker Compose + Caddy 自动 HTTPS（MVP 首选）

```text
User Browser (MetaMask / EVM Wallet)
       │ HTTPS (443)
       ▼
  Caddy 2 (TLS Auto-Cert + Security Headers)
   ├── /api/*  ──► FastAPI (services/api, 2 workers, non-root, port 8000 internal)
   │                 ├──► PostgreSQL 16 (internal network only, no public port 5432)
   │                 ├──► External Base Sepolia RPC (ACTIVE_RPC_URL)
   │                 └──► External DashScope / OpenAI Compatible LLM API
   └── /*      ──► Next.js 15 Standalone (apps/web, non-root, port 3000 internal)
```

#### 部署步骤
1. **准备生产环境变量**（仅在目标服务器配置，严禁入库）：
   ```bash
   cp .env.production.example .env.production
   # 生成 >= 32 字符随机 SESSION_SECRET
   openssl rand -hex 32
   # 编辑 .env.production：填入 APP_DOMAIN, POSTGRES_PASSWORD, SESSION_SECRET,
   # ACTIVE_RPC_URL, DEMO_REGISTRY_ADDRESS, LLM_API_KEY
   ```
2. **构建并启动全栈服务**：
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
   ```
3. **执行 PostgreSQL 数据库迁移**：
   ```bash
   docker compose -f docker-compose.prod.yml exec api alembic upgrade head
   ```
4. **上线后健康验收**：
   ```bash
   # 1) 后端健康检查（status=ok, database.status=connected, chain_id=84532）
   curl -fsS https://<APP_DOMAIN>/api/health
   # 2) Base Sepolia RPC 连通性检查
   curl -fsS https://<APP_DOMAIN>/api/blockchain/health
   # 3) 前端首页访问检查
   curl -fsSI https://<APP_DOMAIN>/
   ```

### 方案 B：托管 PaaS 拆分部署（Vercel + Render/Fly.io + Neon/Supabase Postgres）
- **前端（Vercel）**：Root Directory 设为 `apps/web`，配置环境变量 `NEXT_PUBLIC_API_BASE_URL=https://api.<domain>`、`NEXT_PUBLIC_ACTIVE_CHAIN_ID=84532`、`NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS=<addr>`。
- **后端（Render / Fly.io / Cloud Run）**：使用 `services/api/Dockerfile`，挂载托管 PostgreSQL `DATABASE_URL`，配置 `APP_ENV=production`、`SESSION_COOKIE_SECURE=true`、`CORS_ORIGINS=https://<vercel-domain>`、`SIWE_ALLOWED_DOMAINS=<vercel-domain>`。
- **迁移**：在发布命令（Release Command）中执行 `alembic upgrade head`。

---

## 3. 生产启动安全自检（Fail-Fast）

当 `APP_ENV=production` 时，FastAPI 启动前会自动执行 `Settings.validate_production_safety()`，以下任一条件不满足将直接阻止启动：
- `SESSION_SECRET` 长度不足 32 字符或仍为占位值；
- `SESSION_COOKIE_SECURE` 未开启（`false`）；
- `CORS_ORIGINS` 包含通配符 `*`；
- `MAINNET_WRITE_ENABLED` 为 `true`。

---

## 4. 日志、监控与回滚

- **结构化日志**：后端所有日志均以 JSON 输出至 `stdout`，包含 `timestamp`、`level`、`request_id`、`message`，且自动对 `sk-*`、`Bearer`、`private_key`、`cookie`、数据库密码与 RPC URL 密钥脱敏。
- **容器健康检查**：`postgres` (`pg_isready`)、`api` (`/api/health`)、`web` (`http://127.0.0.1:3000/`) 均配置 Docker `HEALTHCHECK`。
- **回滚策略**：
  1. 镜像/代码回滚至上一个稳定 Git Tag（如 `v0.1.0-mvp`）；
  2. 如需回滚最近一次表结构变更，先备份数据库后执行 `alembic downgrade -1`。
