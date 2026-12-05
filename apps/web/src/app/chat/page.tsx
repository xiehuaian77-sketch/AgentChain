"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  KeyRound,
  Loader2,
  Plus,
  Send,
  ShieldAlert,
  Square,
  Wallet,
  Wrench,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  type AgentExecutionStep,
  type AgentToolCallRecord,
  ApiClientError,
  cancelAgentTask,
  type ChatMessageItem,
  createChatSession,
  fetchChatSessions,
  fetchSessionMessages,
  streamAgentMessage,
} from "@/lib/api";
import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME } from "@/lib/chains";
import { shortenAddress } from "@/lib/utils";

const QUICK_PROMPTS = [
  "查询 Base Sepolia 当前最新区块高度",
  "查询 0x4200000000000000000000000000000000000006 的 ETH 余额",
  "解释什么是以太坊 EIP-1559 的 Base Fee 与 Priority Fee",
];

function StepTraceBlock({
  steps,
  toolCalls,
}: {
  steps?: AgentExecutionStep[];
  toolCalls?: AgentToolCallRecord[];
}) {
  const hasSteps = Boolean(steps && steps.length > 0);
  const hasTools = Boolean(toolCalls && toolCalls.length > 0);
  if (!hasSteps && !hasTools) return null;

  return (
    <div className="mt-3 space-y-2 border-t border-border/60 pt-2.5 text-xs">
      {hasSteps && (
        <div className="space-y-1">
          <div className="text-[11px] font-medium text-muted-foreground">
            LangGraph 执行步骤（{steps!.length}）
          </div>
          <div className="flex flex-wrap gap-1.5">
            {steps!.map((s, idx) => (
              <span
                key={`${s.node}-${idx}`}
                title={s.summary}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] ${
                  s.status === "blocked" || s.status === "failed"
                    ? "border-red-500/40 bg-red-500/10 text-red-300"
                    : s.status === "cancelled"
                      ? "border-amber-500/40 bg-amber-500/10 text-amber-300"
                      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                }`}
              >
                <CheckCircle2 className="h-3 w-3" />
                {s.node}
              </span>
            ))}
          </div>
        </div>
      )}

      {hasTools && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-muted-foreground flex items-center gap-1">
            <Wrench className="h-3 w-3 text-sky-400" />
            工具调用记录（{toolCalls!.length}）
          </div>
          {toolCalls!.map((tc, idx) => (
            <div
              key={`${tc.tool_name}-${idx}`}
              className="rounded-md border border-border/70 bg-background/70 p-2 font-mono text-[11px] space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sky-300 font-semibold">{tc.tool_name}</span>
                <div className="flex items-center gap-1.5">
                  <Badge
                    variant={
                      tc.status === "succeeded"
                        ? "success"
                        : tc.status === "blocked"
                          ? "destructive"
                          : "warning"
                    }
                  >
                    {tc.status}
                  </Badge>
                  <span className="text-muted-foreground">{tc.latency_ms}ms</span>
                </div>
              </div>
              <div className="text-muted-foreground break-all">
                args: {JSON.stringify(tc.input_args)}
              </div>
              {tc.error_message ? (
                <div className="text-red-300">
                  error ({tc.error_code}): {tc.error_message}
                </div>
              ) : tc.output_data ? (
                <div className="text-emerald-200/90 break-all">
                  output: {JSON.stringify(tc.output_data).slice(0, 260)}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ChatPage() {
  const queryClient = useQueryClient();
  const {
    walletAddress,
    walletChainId,
    guard,
    authStatus,
    signInWithWallet,
    switchToSupportedNetwork,
    isSwitchingNetwork,
  } = useAuth();

  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [liveSteps, setLiveSteps] = useState<AgentExecutionStep[]>([]);
  const [liveToolCalls, setLiveToolCalls] = useState<AgentToolCallRecord[]>([]);
  const [liveReply, setLiveReply] = useState("");
  const [pendingUserMessage, setPendingUserMessage] = useState<string | null>(null);
  const [chatError, setChatError] = useState<{ code: string; message: string } | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const sessionsQuery = useQuery({
    queryKey: ["chat-sessions", walletAddress],
    queryFn: fetchChatSessions,
    enabled: guard.isAuthenticated,
  });

  const sessions = useMemo(() => sessionsQuery.data?.data.items ?? [], [sessionsQuery.data]);

  useEffect(() => {
    if (!guard.isAuthenticated) {
      setSelectedSessionId(null);
      return;
    }
    if (!selectedSessionId && sessions.length > 0) {
      setSelectedSessionId(sessions[0].id);
    }
  }, [guard.isAuthenticated, selectedSessionId, sessions]);

  const messagesQuery = useQuery({
    queryKey: ["chat-messages", selectedSessionId],
    queryFn: () => fetchSessionMessages(selectedSessionId!),
    enabled: Boolean(guard.isAuthenticated && selectedSessionId),
  });

  const persistedMessages: ChatMessageItem[] = messagesQuery.data?.data.items ?? [];

  const createSessionMutation = useMutation({
    mutationFn: (title: string) => createChatSession(title),
    onSuccess: (res) => {
      setSelectedSessionId(res.data.id);
      void queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
    },
  });

  async function ensureSession(): Promise<string> {
    if (selectedSessionId) return selectedSessionId;
    const created = await createChatSession("新对话");
    setSelectedSessionId(created.data.id);
    await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
    return created.data.id;
  }

  async function handleStopTask() {
    abortRef.current?.abort();
    if (activeTaskId) {
      try {
        await cancelAgentTask(activeTaskId);
      } catch {
        // Ignore if already finalized
      }
    }
    setIsStreaming(false);
    setActiveTaskId(null);
    setPendingUserMessage(null);
    await queryClient.invalidateQueries({ queryKey: ["chat-messages", selectedSessionId] });
    await queryClient.invalidateQueries({ queryKey: ["tasks"] });
  }

  async function sendPrompt(text: string) {
    const trimmed = text.trim();
    if (!trimmed || !guard.isAuthenticated || isStreaming) return;

    setChatError(null);
    setLiveSteps([]);
    setLiveToolCalls([]);
    setLiveReply("");
    setPendingUserMessage(trimmed);
    setInput("");
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const sid = await ensureSession();
      await streamAgentMessage(
        sid,
        trimmed,
        {
          onTaskStarted: (d) => setActiveTaskId(d.task_id),
          onStep: (step) => setLiveSteps((prev) => [...prev, step]),
          onToolCall: (tc) => setLiveToolCalls((prev) => [...prev, tc]),
          onToken: (delta) => setLiveReply((prev) => prev + delta),
          onErrorEvent: (err) => setChatError(err),
          onDone: (done) => {
            if (done.error_code && done.error_message) {
              setChatError({ code: done.error_code, message: done.error_message });
            }
          },
        },
        controller.signal
      );
      await queryClient.invalidateQueries({ queryKey: ["chat-messages", sid] });
      await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        if (err instanceof ApiClientError) {
          setChatError({ code: err.code, message: err.message });
        } else {
          setChatError({
            code: "STREAM_ERROR",
            message: err instanceof Error ? err.message : "流式对话请求失败。",
          });
        }
      }
    } finally {
      setIsStreaming(false);
      setActiveTaskId(null);
      setPendingUserMessage(null);
      setLiveReply("");
      setLiveSteps([]);
      setLiveToolCalls([]);
      abortRef.current = null;
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void sendPrompt(input);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Agent 对话（LangGraph）</h1>
          <p className="text-sm text-muted-foreground mt-1">
            受权限控制的 7 节点有状态 AI Agent · 白名单只读链上工具 · {ACTIVE_CHAIN_NAME}（
            {ACTIVE_CHAIN_ID}）
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={guard.isConnected ? "success" : "warning"}>
            <Wallet className="h-3 w-3" />
            {guard.isConnected && walletAddress
              ? `${shortenAddress(walletAddress)} · Chain ${walletChainId ?? "?"}`
              : "未连接钱包"}
          </Badge>
          {guard.isAuthenticated && (
            <Button
              size="sm"
              variant="outline"
              disabled={createSessionMutation.isPending || isStreaming}
              onClick={() => createSessionMutation.mutate("新对话")}
            >
              <Plus className="h-3.5 w-3.5" />
              新建会话
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-4">
        {/* Session Sidebar */}
        <Card className="lg:col-span-1">
          <CardHeader className="py-4 border-b border-border/70">
            <CardTitle className="text-sm">对话历史（{sessions.length}）</CardTitle>
            <CardDescription className="text-xs">仅当前钱包身份可见</CardDescription>
          </CardHeader>
          <CardContent className="p-3 space-y-1.5 max-h-[540px] overflow-y-auto">
            {!guard.isAuthenticated ? (
              <p className="text-xs text-muted-foreground p-2">
                请先连接钱包并完成 SIWE 签名登录以访问您的专属对话历史。
              </p>
            ) : sessions.length === 0 ? (
              <p className="text-xs text-muted-foreground p-2">
                暂无会话，直接发送问题将自动为您创建新会话。
              </p>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  disabled={isStreaming}
                  onClick={() => setSelectedSessionId(s.id)}
                  className={`w-full text-left rounded-lg border px-3 py-2 text-xs transition-colors ${
                    selectedSessionId === s.id
                      ? "border-sky-500/40 bg-sky-500/15 text-foreground"
                      : "border-border/70 bg-background/60 text-muted-foreground hover:bg-accent/50"
                  }`}
                >
                  <div className="font-medium truncate">{s.title}</div>
                  <div className="font-mono text-[10px] opacity-70 mt-1">{s.id.slice(0, 8)}...</div>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        {/* Main Chat Panel */}
        <Card className="lg:col-span-3 flex flex-col min-h-[580px]">
          <CardHeader className="border-b border-border/70 py-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Bot className="h-4 w-4 text-sky-400" />
                  AgentChain LangGraph 执行终端
                </CardTitle>
                <CardDescription className="text-xs mt-1">
                  只读链上工具白名单（6 工具）· 禁止写合约 / 自动转账 / Shell / 私钥操作
                </CardDescription>
              </div>
              {isStreaming ? (
                <Button size="sm" variant="destructive" onClick={() => void handleStopTask()}>
                  <Square className="h-3.5 w-3.5" />
                  停止任务
                </Button>
              ) : (
                <Badge variant={guard.isAuthenticated ? "success" : "warning"}>
                  {guard.isAuthenticated ? "Agent 已就绪" : "待登录"}
                </Badge>
              )}
            </div>
          </CardHeader>

          <CardContent className="flex-1 flex flex-col justify-between p-5 gap-4">
            <div className="flex-1 space-y-4 overflow-y-auto max-h-[440px] pr-1">
              {!guard.isAuthenticated && (
                <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 space-y-3">
                  <div className="flex items-start gap-2.5 text-xs text-amber-200">
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                    <span>{guard.blockReason}</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {guard.isConnected && !guard.isSupportedNetwork && (
                      <Button
                        size="sm"
                        variant="destructive"
                        disabled={isSwitchingNetwork}
                        onClick={() => void switchToSupportedNetwork()}
                      >
                        切换至 {ACTIVE_CHAIN_NAME} ({ACTIVE_CHAIN_ID})
                      </Button>
                    )}
                    {guard.isConnected && guard.isSupportedNetwork && (
                      <Button
                        size="sm"
                        disabled={authStatus === "signing"}
                        onClick={() => void signInWithWallet()}
                      >
                        <KeyRound className="h-3.5 w-3.5" />
                        {authStatus === "signing" ? "请在钱包签名..." : "钱包签名登录"}
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {chatError && (
                <div
                  role="alert"
                  className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-200 flex items-start gap-2"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                  <div>
                    <span className="font-semibold">错误（{chatError.code}）：</span>
                    {chatError.message}
                  </div>
                </div>
              )}

              {persistedMessages.length === 0 && !pendingUserMessage ? (
                <div className="py-8 flex flex-col items-center justify-center text-center max-w-lg mx-auto space-y-4">
                  <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-sky-500/10 border border-sky-500/30">
                    <Bot className="h-6 w-6 text-sky-400" />
                  </div>
                  <div>
                    <h2 className="text-base font-semibold">通过自然语言查询 Base Sepolia 链上数据</h2>
                    <p className="text-xs text-muted-foreground mt-1.5">
                      支持查询 ETH/ERC-20 余额、交易详情与状态解释、区块高度及区块链基础知识。
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-2">
                    {QUICK_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={!guard.isAuthenticated || isStreaming}
                        onClick={() => void sendPrompt(prompt)}
                        className="rounded-lg border border-border bg-secondary/60 px-3 py-1.5 text-xs text-foreground hover:bg-accent disabled:opacity-50"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>切勿输入私钥或助记词；提示词注入与未授权工具调用将被自动拦截。</span>
                  </div>
                </div>
              ) : (
                <>
                  {persistedMessages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                    >
                      <div
                        className={`max-w-[88%] rounded-xl px-4 py-3 text-sm leading-relaxed ${
                          msg.role === "user"
                            ? "bg-sky-500/20 border border-sky-500/30 text-foreground"
                            : "bg-secondary/70 border border-border text-foreground"
                        }`}
                      >
                        <div className="whitespace-pre-wrap">{msg.content}</div>
                        {msg.role === "assistant" && (
                          <StepTraceBlock
                            steps={msg.metadata?.execution_steps}
                            toolCalls={msg.metadata?.tool_calls}
                          />
                        )}
                      </div>
                    </div>
                  ))}

                  {pendingUserMessage && (
                    <div className="flex justify-end">
                      <div className="max-w-[88%] rounded-xl px-4 py-3 text-sm bg-sky-500/20 border border-sky-500/30">
                        {pendingUserMessage}
                      </div>
                    </div>
                  )}

                  {isStreaming && (
                    <div className="flex justify-start">
                      <div className="w-full max-w-[88%] rounded-xl px-4 py-3 text-sm bg-secondary/70 border border-sky-500/30">
                        <div className="flex items-center gap-2 text-xs text-sky-300 mb-2">
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          <span>
                            Agent 正在执行 LangGraph 工作流
                            {activeTaskId ? ` (task ${activeTaskId.slice(0, 8)}...)` : ""}...
                          </span>
                        </div>
                        {liveReply && <div className="whitespace-pre-wrap">{liveReply}</div>}
                        <StepTraceBlock steps={liveSteps} toolCalls={liveToolCalls} />
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>

            <form onSubmit={handleSubmit} className="flex gap-2 pt-3 border-t border-border/70">
              <Input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={!guard.isAuthenticated || isStreaming}
                placeholder={
                  guard.isAuthenticated
                    ? `输入自然语言问题（如查询 Base Sepolia 余额、交易哈希或区块高度）...`
                    : "请先完成钱包连接与 SIWE 签名登录..."
                }
                maxLength={2000}
              />
              {isStreaming ? (
                <Button type="button" variant="destructive" onClick={() => void handleStopTask()}>
                  <Square className="h-4 w-4" />
                  停止
                </Button>
              ) : (
                <Button type="submit" disabled={!guard.isAuthenticated || !input.trim()}>
                  <Send className="h-4 w-4" />
                  发送
                </Button>
              )}
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
