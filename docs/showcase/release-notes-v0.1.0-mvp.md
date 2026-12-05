# AgentChain `v0.1.0-mvp` Release Notes

**Release Tag**: `v0.1.0-mvp`  
**Target Network**: Base Sepolia Testnet (`chain_id = 84532`) — Mainnet writes disabled by default.

## Highlights

AgentChain `v0.1.0-mvp` delivers the complete non-custodial **AI Agent × Web3** execution and collaboration platform:

1. **Wallet & Multi-Tenant Auth (Phase 3)**
   - MetaMask / EIP-1193 wallet connection via `wagmi` + `viem`, with automatic account/network switch detection and unsupported-network blocking.
   - Standard EIP-4361 SIWE authentication (domain whitelist, `chain_id=84532`, 5-min TTL, atomic single-use nonce, server-side revocable `user_sessions` via `HttpOnly` cookie).
   - Strict `user_id` isolation across sessions, tasks, drafts, transactions, workspace metrics, and settings.
2. **Real Base Sepolia Blockchain Adapter (Phase 4)**
   - Centralized RPC adapter with timeout, exponential backoff retry, EIP-55 address validation, and strict response parsing.
   - Supports native ETH balance, ERC-20 balance, block number, transaction details, and transaction receipts without ever fabricating data or treating failures as zero balances.
3. **Stateful 7-Node LangGraph AI Agent (Phase 5)**
   - `input_guard` → `intent_classifier` → `planner` → `tool_selector` → `tool_executor` → `result_synthesizer` → `audit_writer`.
   - Whitelisted 6 read-only blockchain tools (`extra="forbid"`, blocks unregistered tools & `rpc_url` overrides), DashScope/OpenAI-compatible SSE streaming, cooperative task cancellation, and Prompt Injection defense.
4. **Non-Custodial Smart Contract & Safe Tx Flow (Phase 6)**
   - `DemoRegistry.sol` (Solidity `0.8.26`, Foundry) storing only `bytes32` note hashes, creator, and timestamp; rejects zero hash, duplicates, and direct ETH.
   - Fixed-ABI transaction draft builder with `eth_call` simulation, gas estimation, 10-min TTL, `draft_hash`, 7-item confirmation UI, user rejection handling, wallet signing via `useSendTransaction`, and 4-second receipt polling.
5. **Security Audit & Production Hardening (Phases 7–8)**
   - Strict on-chain transaction integrity verification (`from`/`to`/`value`/`calldata` vs approved `TxDraft`) during `/sync`.
   - Cross-user `session_id` IDOR protection, tiered sliding-window API rate limiting (`429 RATE_LIMITED`), recursive JSON log redaction, HTTP security headers, fail-fast production config validation, non-root Dockerfiles, Caddy HTTPS reverse proxy, and GitHub Actions CI.

## Verification Summary
- Backend (`pytest` incl. live Base Sepolia RPC): **38 / 38 passed** (`ruff` 0 errors, `mypy` 0 errors)
- Frontend (`vitest` + `tsc` + `eslint` + `next build` + HTTP route check): **17 / 17 unit tests passed**, **8/8 pages built**, **6/6 live routes verified**
- Smart Contracts (`forge test -vv`): **8 / 8 passed** (`DemoRegistry.sol` 0 compiler warnings)
- Secret Scan (106 repo files): **0 real secrets detected**

## Known Limitations (MVP)
- Public cloud hosting, HTTPS domain, live PostgreSQL container migration, real LLM API key, and public Base Sepolia `DemoRegistry` deployment require environment-specific credentials and infrastructure (see `docs/deployment.md`).
- In-memory sliding-window rate limiting targets single-instance MVP; multi-replica production deployments should migrate to Redis.
