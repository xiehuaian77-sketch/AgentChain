# Changelog

All notable changes to **AgentChain** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [0.1.0-mvp] - 2026-12-06

### Added
- **Phase 0–1 (Architecture & Product Specs)**: Complete PRD, Modular Monolith Architecture, PostgreSQL ER/Schema design, REST/SSE API specification, LangGraph Agent workflow design, and Security Threat Model (`docs/`).
- **Phase 2 (Full-Stack Monorepo Scaffold)**:
  - Next.js 15 + TypeScript + Tailwind CSS + shadcn/ui dark Web3 SaaS frontend (`apps/web`).
  - FastAPI + SQLAlchemy 2.0 + Alembic + structured JSON logging + unified error envelope (`services/api`).
  - Solidity 0.8.26 + Foundry contract workspace (`contracts/`) and Docker Compose PostgreSQL 16 setup.
- **Phase 3 (SIWE Auth, Multi-Tenant Isolation & Base Sepolia Wallet)**:
  - EIP-4361 SIWE authentication with domain whitelist, chain ID lock (`84532`), 5-minute TTL, atomic single-use nonce consumption, and server-side revocable `user_sessions` (`HttpOnly` cookie).
  - Strict `user_id` isolation across sessions, tasks, drafts, transactions, workspace summary, and settings.
  - `wagmi` + `viem` MetaMask / EIP-1193 wallet integration, account/network change listeners, and global unsupported-network guard banner.
- **Phase 4 (Read-Only Blockchain Adapter)**:
  - Centralized Base Sepolia (`84532`) RPC adapter with timeout, exponential backoff retry, EIP-55 address validation, and strict response parsing.
  - Endpoints for health, block number, native ETH balance, ERC-20 balance, and transaction/receipt lookup, plus live query panel on `/workspace`.
- **Phase 5 (LangGraph 7-Node AI Agent)**:
  - Stateful 7-node `StateGraph`: `input_guard` → `intent_classifier` → `planner` → `tool_selector` → `tool_executor` → `result_synthesizer` → `audit_writer`.
  - Whitelisted 6 read-only blockchain tools (`extra="forbid"`, blocks unregistered tools and `rpc_url` injection), DashScope/OpenAI-compatible SSE streaming, cooperative task cancellation, and Prompt Injection guardrails.
- **Phase 6 (DemoRegistry & Safe Human-in-the-Loop Transaction Flow)**:
  - Non-custodial `DemoRegistry.sol` storing only `bytes32` content hashes, creator address, and timestamp (rejects zero hash, duplicates, and direct ETH).
  - Controlled fixed-ABI transaction draft generator with `eth_call` simulation, `eth_estimateGas`, 10-minute TTL, `draft_hash` fingerprint, 7-item frontend confirmation panel, wallet signing via `useSendTransaction`, user rejection flow, and 4-second receipt polling.
- **Phase 7 (Security Audit & Hardening)**:
  - Strict on-chain transaction integrity verification (`from`/`to`/`value`/`calldata` vs approved `TxDraft`) during `/sync` with `tx.integrity_mismatch` audit logging.
  - Cross-user `session_id` IDOR check on draft creation.
  - Tiered sliding-window API rate-limiting middleware (`429 RATE_LIMITED`).
  - Recursive sensitive-data redaction across JSON logs (`extra_fields`, private keys, cookies, RPC URL keys) and LLM output scrubbing.
- **Phase 8 (Production Packaging, CI & Showcase)**:
  - Production fail-fast startup guards (`SESSION_SECRET`, `SESSION_COOKIE_SECURE`, wildcard CORS, `MAINNET_WRITE_ENABLED=false`), HTTP security headers, hardened non-root Dockerfiles (`api` & `web`), `docker-compose.prod.yml`, Caddy HTTPS reverse proxy config, environment templates (`.env.{staging,production}.example`), GitHub Actions CI, and complete release/showcase documentation.
