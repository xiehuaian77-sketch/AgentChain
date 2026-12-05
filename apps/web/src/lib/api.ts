import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME } from "@/lib/chains";

export { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME };

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL;
  return (configured || "http://localhost:8000").replace(/\/+$/, "");
}

export interface ApiEnvelope<T> {
  request_id: string;
  data: T;
}

export interface ApiErrorEnvelope {
  request_id: string;
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export interface HealthData {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: {
    status: "connected" | "disconnected";
    error: string | null;
  };
  network: {
    chain_id: number;
    name: string;
    explorer_url: string;
    rpc_configured: boolean;
  };
  llm_configured: boolean;
  timestamp: string;
}

export interface AuthUser {
  user_id: string;
  wallet_address: string;
  display_name?: string | null;
  active_chain_id: number;
  active_chain_name: string;
  expires_at?: string;
}

export interface NonceResponse {
  nonce: string;
  domain: string;
  chain_id: number;
  chain_name: string;
  issued_at: string;
  expires_at: string;
  message: string;
}

export interface WorkspaceSummaryData {
  user: {
    user_id: string;
    wallet_address: string;
  };
  network: {
    chain_id: number;
    name: string;
    explorer_url: string;
  };
  metrics: {
    total_sessions: number;
    total_tasks: number;
    pending_drafts: number;
    confirmed_transactions: number;
    enabled_tools: number;
  };
  llm_configured: boolean;
}

export interface ToolItem {
  name: string;
  display_name: string;
  description: string;
  category: string;
  risk_level: string;
  is_enabled: boolean;
  is_builtin: boolean;
  version: string;
}

export interface ChatSessionItem {
  id: string;
  title: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AgentExecutionStep {
  node: string;
  status: string;
  summary: string;
  timestamp: string;
}

export interface AgentToolCallRecord {
  tool_name: string;
  permission_level: string;
  input_args: Record<string, unknown>;
  status: "succeeded" | "failed" | "blocked";
  latency_ms: number;
  output_data?: Record<string, unknown> | null;
  error_code?: string | null;
  error_message?: string | null;
}

export interface ChatMessageItem {
  id: string;
  conversation_id: string;
  task_id: string | null;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  metadata?: {
    intent?: string;
    status?: string;
    execution_steps?: AgentExecutionStep[];
    tool_calls?: AgentToolCallRecord[];
    error_code?: string | null;
  };
  created_at: string;
}

export interface TaskItem {
  id: string;
  task_id?: string;
  user_id?: string;
  conversation_id?: string | null;
  user_intent: string;
  intent?: string | null;
  status: string;
  execution_steps?: AgentExecutionStep[];
  tool_calls?: AgentToolCallRecord[];
  result_summary?: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedList<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {}
): Promise<ApiEnvelope<T>> {
  const url = `${getApiBaseUrl()}${path}`;
  const res = await fetch(url, {
    ...options,
    cache: "no-store",
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });

  const text = await res.text();
  const parsed = text ? (JSON.parse(text) as unknown) : null;

  if (!res.ok) {
    const errBody = parsed as ApiErrorEnvelope | null;
    throw new ApiClientError(
      res.status,
      errBody?.error?.code || "HTTP_ERROR",
      errBody?.error?.message || `API ${path} failed with HTTP ${res.status}`
    );
  }
  return parsed as ApiEnvelope<T>;
}

export function fetchHealth(): Promise<ApiEnvelope<HealthData>> {
  return requestJson<HealthData>("/api/health");
}

export function requestAuthNonce(params: {
  wallet_address: string;
  domain: string;
  uri: string;
}): Promise<ApiEnvelope<NonceResponse>> {
  return requestJson<NonceResponse>("/api/v1/auth/nonce", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function verifySiweSignature(params: {
  message: string;
  signature: string;
}): Promise<ApiEnvelope<AuthUser>> {
  return requestJson<AuthUser>("/api/v1/auth/verify", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function fetchCurrentUser(): Promise<ApiEnvelope<AuthUser>> {
  return requestJson<AuthUser>("/api/v1/auth/me");
}

export function logoutSession(): Promise<ApiEnvelope<{ logged_out: boolean; session_revoked: boolean }>> {
  return requestJson<{ logged_out: boolean; session_revoked: boolean }>("/api/v1/auth/logout", {
    method: "POST",
  });
}

export function fetchWorkspaceSummary(): Promise<ApiEnvelope<WorkspaceSummaryData>> {
  return requestJson<WorkspaceSummaryData>("/api/v1/workspace/summary");
}

export function fetchTools(): Promise<ApiEnvelope<{ items: ToolItem[]; total: number }>> {
  return requestJson<{ items: ToolItem[]; total: number }>("/api/v1/tools");
}

export function fetchChatSessions(): Promise<ApiEnvelope<PaginatedList<ChatSessionItem>>> {
  return requestJson<PaginatedList<ChatSessionItem>>("/api/v1/chat/sessions");
}

export function createChatSession(title: string): Promise<ApiEnvelope<ChatSessionItem>> {
  return requestJson<ChatSessionItem>("/api/v1/chat/sessions", {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

export function fetchSessionMessages(
  sessionId: string
): Promise<ApiEnvelope<{ items: ChatMessageItem[]; total: number }>> {
  return requestJson<{ items: ChatMessageItem[]; total: number }>(
    `/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/messages`
  );
}

export function cancelAgentTask(
  taskId: string
): Promise<ApiEnvelope<{ task_id: string; status: string; cancelled: boolean }>> {
  return requestJson<{ task_id: string; status: string; cancelled: boolean }>(
    `/api/v1/tasks/${encodeURIComponent(taskId)}/cancel`,
    { method: "POST" }
  );
}

export interface StreamAgentHandlers {
  onTaskStarted?: (data: { task_id: string; conversation_id: string; status: string }) => void;
  onStep?: (step: AgentExecutionStep) => void;
  onToolCall?: (tc: AgentToolCallRecord) => void;
  onToken?: (delta: string) => void;
  onErrorEvent?: (err: { code: string; message: string }) => void;
  onDone?: (data: {
    task_id: string;
    intent: string;
    status: string;
    execution_steps: AgentExecutionStep[];
    tool_calls: AgentToolCallRecord[];
    result_summary: string;
    error_code?: string | null;
    error_message?: string | null;
  }) => void;
}

export async function streamAgentMessage(
  sessionId: string,
  content: string,
  handlers: StreamAgentHandlers,
  signal?: AbortSignal
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/messages?stream=true`;
  const res = await fetch(url, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({ content }),
    signal,
  });

  if (!res.ok) {
    const text = await res.text();
    const parsed = text ? (JSON.parse(text) as ApiErrorEnvelope) : null;
    throw new ApiClientError(
      res.status,
      parsed?.error?.code || "HTTP_ERROR",
      parsed?.error?.message || `Chat request failed with HTTP ${res.status}`
    );
  }

  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error("浏览器不支持流式响应读取。");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex = buffer.indexOf("\n\n");
    while (sepIndex !== -1) {
      const rawBlock = buffer.slice(0, sepIndex).trim();
      buffer = buffer.slice(sepIndex + 2);
      sepIndex = buffer.indexOf("\n\n");

      if (!rawBlock) continue;
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of rawBlock.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) continue;
      const data = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
      if (eventName === "task_started") {
        handlers.onTaskStarted?.(data as { task_id: string; conversation_id: string; status: string });
      } else if (eventName === "step") {
        handlers.onStep?.(data as unknown as AgentExecutionStep);
      } else if (eventName === "tool_call") {
        handlers.onToolCall?.(data as unknown as AgentToolCallRecord);
      } else if (eventName === "token" && typeof data.delta === "string") {
        handlers.onToken?.(data.delta);
      } else if (eventName === "error") {
        handlers.onErrorEvent?.(data as { code: string; message: string });
      } else if (eventName === "done") {
        handlers.onDone?.(
          data as unknown as {
            task_id: string;
            intent: string;
            status: string;
            execution_steps: AgentExecutionStep[];
            tool_calls: AgentToolCallRecord[];
            result_summary: string;
            error_code?: string | null;
            error_message?: string | null;
          }
        );
      }
    }
  }
}

export function fetchTasks(status?: string): Promise<ApiEnvelope<PaginatedList<TaskItem>>> {
  const query = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
  return requestJson<PaginatedList<TaskItem>>(`/api/v1/tasks${query}`);
}

export interface BlockchainHealthData {
  status: "ok" | "degraded";
  chain_id: number;
  network_name: string;
  latest_block_number: number | null;
  latency_ms: number | null;
  source: string;
  queried_at: string;
  error: string | null;
}

export interface BlockNumberData {
  chain_id: number;
  network_name: string;
  block_number: number;
  block_number_hex: string;
  source: string;
  queried_at: string;
}

export interface NativeBalanceData {
  asset_type: "native";
  chain_id: number;
  network_name: string;
  address: string;
  checksum_address: string;
  symbol: string;
  decimals: number;
  balance_wei: string;
  balance_eth: string;
  block_number: number;
  source: string;
  queried_at: string;
}

export interface Erc20BalanceData {
  asset_type: "erc20";
  chain_id: number;
  network_name: string;
  address: string;
  checksum_address: string;
  token_address: string;
  token_checksum_address: string;
  symbol: string;
  decimals: number;
  raw_balance: string;
  formatted_balance: string;
  block_number: number;
  source: string;
  queried_at: string;
}

export interface TransactionLookupData {
  chain_id: number;
  network_name: string;
  tx_hash: string;
  found: boolean;
  status: "confirmed" | "reverted" | "pending" | "not_found";
  explorer_url: string;
  transaction: {
    tx_hash: string;
    from_address: string | null;
    to_address: string | null;
    value_wei: string;
    value_eth: string;
    nonce: number;
    gas: number;
    block_number: number | null;
    input_data_bytes: number;
  } | null;
  receipt: {
    tx_hash: string;
    status: "confirmed" | "reverted" | "unknown";
    status_code: number | null;
    block_number: number;
    block_hash: string;
    gas_used: number;
    effective_gas_price_wei: string | null;
    logs_count: number;
  } | null;
  source: string;
  queried_at: string;
}

export function isValidEvmAddressFormat(value: string): boolean {
  return /^0x[0-9a-fA-F]{40}$/.test(value.trim());
}

export function isValidTxHashFormat(value: string): boolean {
  return /^0x[0-9a-fA-F]{64}$/.test(value.trim());
}

export function fetchBlockchainHealth(
  chainId?: number
): Promise<ApiEnvelope<BlockchainHealthData>> {
  const qs = chainId ? `?chain_id=${chainId}` : "";
  return requestJson<BlockchainHealthData>(`/api/blockchain/health${qs}`);
}

export function fetchBlockNumber(chainId?: number): Promise<ApiEnvelope<BlockNumberData>> {
  const qs = chainId ? `?chain_id=${chainId}` : "";
  return requestJson<BlockNumberData>(`/api/blockchain/block-number${qs}`);
}

export function fetchNativeBalance(
  address: string,
  chainId?: number
): Promise<ApiEnvelope<NativeBalanceData>> {
  const qs = chainId ? `?chain_id=${chainId}` : "";
  return requestJson<NativeBalanceData>(
    `/api/blockchain/balance/${encodeURIComponent(address.trim())}${qs}`
  );
}

export function fetchErc20Balance(
  address: string,
  tokenAddress: string,
  chainId?: number
): Promise<ApiEnvelope<Erc20BalanceData>> {
  const params = new URLSearchParams({ token_address: tokenAddress.trim() });
  if (chainId) params.set("chain_id", String(chainId));
  return requestJson<Erc20BalanceData>(
    `/api/blockchain/balance/${encodeURIComponent(address.trim())}?${params.toString()}`
  );
}

export function fetchBlockchainTransaction(
  txHash: string,
  chainId?: number
): Promise<ApiEnvelope<TransactionLookupData>> {
  const qs = chainId ? `?chain_id=${chainId}` : "";
  return requestJson<TransactionLookupData>(
    `/api/blockchain/transaction/${encodeURIComponent(txHash.trim())}${qs}`
  );
}

export interface DemoRegistryInfo {
  name: string;
  chain_id: number;
  network_name: string;
  contract_address: string | null;
  configured: boolean;
  allowed_functions: string[];
  explorer_url: string;
  non_custodial: boolean;
}

export interface TxDraftData {
  draft_id: string;
  id: string;
  task_id: string;
  chain_id: number;
  network_name: string;
  from: `0x${string}`;
  to: `0x${string}`;
  value: string;
  function_name: string;
  parameters: Record<string, string>;
  calldata: `0x${string}`;
  gas_estimate: {
    gas_limit: number | null;
    max_fee_per_gas_wei: string | null;
    max_priority_fee_per_gas_wei: string | null;
  };
  risk_summary: {
    level: "low" | "medium" | "high";
    warnings: string[];
    summary: string;
    simulation_passed: boolean | null;
    simulation_detail?: Record<string, unknown>;
  };
  draft_hash: string;
  status: "drafted" | "confirmed" | "rejected" | "expired" | "submitted";
  created_at: string;
  expiration_time: string;
}

export interface UserTransactionItem {
  id: string;
  draft_id: string;
  task_id: string;
  chain_id: number;
  tx_hash: string;
  from_address: string;
  to_address: string;
  value_wei: string;
  status: "submitted" | "pending" | "confirmed" | "reverted" | "dropped";
  block_number: number | null;
  block_hash?: string | null;
  gas_used?: number | null;
  effective_gas_price_wei?: string | null;
  revert_reason?: string | null;
  explorer_url?: string;
  created_at: string;
}

export function fetchDemoRegistryInfo(): Promise<ApiEnvelope<DemoRegistryInfo>> {
  return requestJson<DemoRegistryInfo>("/api/v1/contracts/demo-registry");
}

export function createRegisterNoteDraft(params: {
  note_text?: string;
  note_hash?: string;
}): Promise<ApiEnvelope<TxDraftData>> {
  return requestJson<TxDraftData>("/api/v1/tx-drafts/register-note", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function fetchTxDrafts(): Promise<ApiEnvelope<PaginatedList<TxDraftData>>> {
  return requestJson<PaginatedList<TxDraftData>>("/api/v1/tx-drafts");
}

export function rejectTxDraft(
  draftId: string,
  reason = "用户拒绝签名"
): Promise<ApiEnvelope<TxDraftData>> {
  return requestJson<TxDraftData>(`/api/v1/tx-drafts/${encodeURIComponent(draftId)}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function submitSignedTxDraft(
  draftId: string,
  params: { tx_hash: string; draft_hash: string }
): Promise<ApiEnvelope<UserTransactionItem>> {
  return requestJson<UserTransactionItem>(
    `/api/v1/tx-drafts/${encodeURIComponent(draftId)}/submit`,
    {
      method: "POST",
      body: JSON.stringify(params),
    }
  );
}

export function fetchUserTransactions(): Promise<ApiEnvelope<PaginatedList<UserTransactionItem>>> {
  return requestJson<PaginatedList<UserTransactionItem>>("/api/v1/transactions");
}

export function syncUserTransaction(txId: string): Promise<ApiEnvelope<UserTransactionItem>> {
  return requestJson<UserTransactionItem>(
    `/api/v1/transactions/${encodeURIComponent(txId)}/sync`,
    { method: "POST" }
  );
}
