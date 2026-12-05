"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileCode2,
  KeyRound,
  Lock,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useSendTransaction } from "wagmi";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  ApiClientError,
  createRegisterNoteDraft,
  fetchDemoRegistryInfo,
  fetchUserTransactions,
  rejectTxDraft,
  submitSignedTxDraft,
  syncUserTransaction,
  type TxDraftData,
} from "@/lib/api";
import { ACTIVE_BLOCK_EXPLORER_URL, ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME } from "@/lib/chains";

export function DemoRegistryPanel() {
  const queryClient = useQueryClient();
  const {
    walletAddress,
    guard,
    authStatus,
    signInWithWallet,
    switchToSupportedNetwork,
    isSwitchingNetwork,
  } = useAuth();
  const { sendTransactionAsync, isPending: isWalletSigning } = useSendTransaction();

  const [noteText, setNoteText] = useState("");
  const [activeDraft, setActiveDraft] = useState<TxDraftData | null>(null);
  const [actionError, setActionError] = useState<{ code: string; message: string } | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [syncingTxId, setSyncingTxId] = useState<string | null>(null);

  const contractQuery = useQuery({
    queryKey: ["demo-registry-info"],
    queryFn: fetchDemoRegistryInfo,
  });

  const txListQuery = useQuery({
    queryKey: ["user-transactions", walletAddress],
    queryFn: fetchUserTransactions,
    enabled: guard.isAuthenticated,
  });

  const transactions = txListQuery.data?.data.items ?? [];
  const pendingTxIdsKey = transactions
    .filter((t) => t.status === "pending" || t.status === "submitted")
    .map((t) => t.id)
    .join(",");

  // Automatic receipt polling while any transaction is still pending
  useEffect(() => {
    if (!guard.isAuthenticated || !pendingTxIdsKey) return;
    const ids = pendingTxIdsKey.split(",");
    const timer = setInterval(() => {
      for (const id of ids) {
        void syncUserTransaction(id).then(() => {
          void queryClient.invalidateQueries({ queryKey: ["user-transactions"] });
          void queryClient.invalidateQueries({ queryKey: ["tasks"] });
        });
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [guard.isAuthenticated, pendingTxIdsKey, queryClient]);

  const draftMutation = useMutation({
    mutationFn: (text: string) => createRegisterNoteDraft({ note_text: text }),
    onSuccess: (res) => {
      setActionError(null);
      setActionNotice("已按固定 ABI 生成未签名交易草案，请在下方核对后决定确认或拒绝。");
      setActiveDraft(res.data);
      void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    },
    onError: (err) => {
      setActionNotice(null);
      if (err instanceof ApiClientError) {
        setActionError({ code: err.code, message: err.message });
      } else {
        setActionError({
          code: "DRAFT_ERROR",
          message: err instanceof Error ? err.message : "生成交易草案失败。",
        });
      }
    },
  });

  async function handleRejectDraft(reason = "用户在确认页面主动拒绝签名") {
    if (!activeDraft) return;
    setActionError(null);
    try {
      const res = await rejectTxDraft(activeDraft.draft_id, reason);
      setActiveDraft(res.data);
      setActionNotice("已拒绝该交易草案，未向区块链广播任何交易。");
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setActionError({ code: err.code, message: err.message });
      }
    }
  }

  async function handleConfirmAndSign() {
    if (!activeDraft) return;
    setActionError(null);
    setActionNotice(null);

    if (!guard.canExecuteTransactions) {
      setActionError({
        code: "WALLET_GUARD_BLOCKED",
        message: guard.blockReason || "请先连接 Base Sepolia 钱包并完成 SIWE 登录。",
      });
      return;
    }

    if (activeDraft.risk_summary.simulation_passed === false) {
      setActionError({
        code: "SIMULATION_FAILED",
        message: "该草案链上预演未通过，已禁止确认签名。",
      });
      return;
    }

    if (!walletAddress || walletAddress.toLowerCase() !== activeDraft.from.toLowerCase()) {
      setActionError({
        code: "WALLET_MISMATCH",
        message: "当前连接的钱包地址与交易草案发送方不一致，请重新生成交易草案。",
      });
      return;
    }

    const expiresAtMs = Date.parse(activeDraft.expiration_time);
    if (!Number.isNaN(expiresAtMs) && Date.now() >= expiresAtMs) {
      setActionError({
        code: "DRAFT_EXPIRED",
        message: "该交易草案已超过有效期，请重新生成后再确认签名。",
      });
      return;
    }

    let txHash: `0x${string}`;
    try {
      // Wallet Provider signs and broadcasts directly — backend NEVER touches private keys!
      txHash = await sendTransactionAsync({
        to: activeDraft.to,
        data: activeDraft.calldata,
        value: BigInt(activeDraft.value),
        chainId: activeDraft.chain_id,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "用户在钱包弹窗中取消签名。";
      await handleRejectDraft(`钱包取消或拒绝签名：${msg.slice(0, 120)}`);
      return;
    }

    try {
      const submitted = await submitSignedTxDraft(activeDraft.draft_id, {
        tx_hash: txHash,
        draft_hash: activeDraft.draft_hash,
      });
      setActiveDraft({ ...activeDraft, status: "submitted" });
      setActionNotice(
        `交易已广播（${submitted.data.tx_hash}），状态为 pending，正在自动轮询链上回执...`
      );
      await queryClient.invalidateQueries({ queryKey: ["user-transactions"] });
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setActionError({ code: err.code, message: err.message });
      }
    }
  }

  async function handleManualSync(txId: string) {
    setSyncingTxId(txId);
    try {
      await syncUserTransaction(txId);
      await queryClient.invalidateQueries({ queryKey: ["user-transactions"] });
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    } finally {
      setSyncingTxId(null);
    }
  }

  const contractInfo = contractQuery.data?.data;

  return (
    <div className="space-y-6">
      {/* DemoRegistry Pre-configured Contract Status */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileCode2 className="h-4 w-4 text-sky-400" />
              DemoRegistry 安全交易草案生成器（仅存内容哈希 · 非托管）
            </CardTitle>
            <CardDescription className="mt-1">
              仅允许向预配置的 DemoRegistry 合约调用固定 ABI 方法{" "}
              <code className="font-mono">registerNote(bytes32)</code>，禁止任意 calldata 与无限授权
            </CardDescription>
          </div>
          <Badge variant={contractInfo?.configured ? "success" : "warning"}>
            {contractInfo?.configured ? "DemoRegistry 已配置" : "待配置合约地址"}
          </Badge>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <div className="rounded-lg border border-border/70 bg-background/60 p-3">
              <div className="text-muted-foreground">目标网络</div>
              <div className="mt-1 font-mono text-foreground">
                {ACTIVE_CHAIN_NAME} (Chain ID: {ACTIVE_CHAIN_ID})
              </div>
            </div>
            <div className="rounded-lg border border-border/70 bg-background/60 p-3 sm:col-span-2">
              <div className="text-muted-foreground">预配置 DemoRegistry 合约地址</div>
              <div className="mt-1 font-mono text-foreground break-all">
                {contractInfo?.contract_address ||
                  "尚未在服务端 .env 设置 DEMO_REGISTRY_ADDRESS（部署合约后填入即可）"}
              </div>
            </div>
          </div>

          {!guard.isAuthenticated ? (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="flex items-start gap-2 text-xs text-amber-200">
                <Lock className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                <span>{guard.blockReason || "请先连接钱包并完成 SIWE 登录以生成交易草案。"}</span>
              </div>
              <div className="flex gap-2">
                {guard.isConnected && !guard.isSupportedNetwork && (
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={isSwitchingNetwork}
                    onClick={() => void switchToSupportedNetwork()}
                  >
                    切换至 {ACTIVE_CHAIN_NAME}
                  </Button>
                )}
                {guard.isConnected && guard.isSupportedNetwork && (
                  <Button
                    size="sm"
                    disabled={authStatus === "signing"}
                    onClick={() => void signInWithWallet()}
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    钱包签名登录
                  </Button>
                )}
              </div>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row gap-2">
              <Input
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="输入要存证的摘要文本（系统将计算 keccak256 哈希，原始文本不会上链）..."
                maxLength={1000}
              />
              <Button
                disabled={
                  draftMutation.isPending || !noteText.trim() || !guard.canExecuteTransactions
                }
                onClick={() => draftMutation.mutate(noteText.trim())}
              >
                <ShieldCheck className="h-4 w-4" />
                {draftMutation.isPending ? "生成与预演中..." : "生成交易草案"}
              </Button>
            </div>
          )}

          {actionError && (
            <div
              role="alert"
              className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-200 flex items-start gap-2"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
              <div>
                <span className="font-semibold">操作受阻（{actionError.code}）：</span>
                {actionError.message}
              </div>
            </div>
          )}

          {actionNotice && (
            <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs text-sky-200">
              {actionNotice}
            </div>
          )}
        </CardContent>
      </Card>

      {/* User Confirmation Card (Displays all 7 required items) */}
      {activeDraft && (
        <Card className="border-sky-500/40">
          <CardHeader className="border-b border-border/70">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="text-base">交易草案人工确认单（Human-in-the-Loop）</CardTitle>
                <CardDescription className="text-xs mt-1">
                  请逐项核对以下 7 项交易要素，再由您的钱包决定签名或拒绝
                </CardDescription>
              </div>
              <Badge
                variant={
                  activeDraft.status === "submitted"
                    ? "success"
                    : activeDraft.status === "rejected" || activeDraft.status === "expired"
                      ? "destructive"
                      : "warning"
                }
              >
                草案状态：{activeDraft.status}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="p-5 space-y-4 text-xs">
            <div className="grid gap-2.5 sm:grid-cols-2">
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">1. 目标网络</div>
                <div className="mt-1 font-mono text-foreground">
                  {activeDraft.network_name} (Chain ID: {activeDraft.chain_id})
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">2. 钱包地址 (From)</div>
                <div className="mt-1 font-mono text-foreground break-all">{activeDraft.from}</div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">3. 合约地址 (To)</div>
                <div className="mt-1 font-mono text-foreground break-all">{activeDraft.to}</div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">4. 调用方法 & 转账金额</div>
                <div className="mt-1 font-mono text-sky-300">
                  {activeDraft.function_name}(bytes32) · value = {activeDraft.value} wei
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3 sm:col-span-2">
                <div className="text-muted-foreground">5. 参数（仅存哈希） & 固定 ABI Calldata</div>
                <div className="mt-1 font-mono text-foreground break-all">
                  noteHash: {activeDraft.parameters.noteHash}
                </div>
                <div className="mt-1 font-mono text-[11px] text-muted-foreground break-all">
                  calldata: {activeDraft.calldata}
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">6. 预估 Gas</div>
                <div className="mt-1 font-mono text-foreground">
                  gas_limit: {activeDraft.gas_estimate.gas_limit ?? "未估算"}
                </div>
                <div className="font-mono text-[11px] text-muted-foreground">
                  maxFeePerGas: {activeDraft.gas_estimate.max_fee_per_gas_wei ?? "由钱包自动建议"} wei
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/60 p-3">
                <div className="text-muted-foreground">有效期与防篡改指纹</div>
                <div className="mt-1 font-mono text-[11px] text-foreground">
                  过期时间：{activeDraft.expiration_time}
                </div>
                <div className="font-mono text-[10px] text-muted-foreground break-all">
                  draft_hash: {activeDraft.draft_hash}
                </div>
              </div>
            </div>

            {/* 7. Risk Summary */}
            <div
              className={`rounded-lg border p-3.5 space-y-1.5 ${
                activeDraft.risk_summary.level === "high" ||
                activeDraft.risk_summary.simulation_passed === false
                  ? "border-red-500/40 bg-red-500/10 text-red-200"
                  : "border-emerald-500/30 bg-emerald-500/10 text-emerald-100"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold flex items-center gap-1.5">
                  {activeDraft.risk_summary.simulation_passed ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 text-red-400" />
                  )}
                  7. 风险说明（风险级别：{activeDraft.risk_summary.level.toUpperCase()}）
                </span>
                <Badge
                  variant={activeDraft.risk_summary.simulation_passed ? "success" : "destructive"}
                >
                  {activeDraft.risk_summary.simulation_passed ? "eth_call 预演通过" : "预演未通过"}
                </Badge>
              </div>
              <p>{activeDraft.risk_summary.summary}</p>
              <ul className="list-disc pl-4 space-y-0.5 opacity-90">
                {activeDraft.risk_summary.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>

            {activeDraft.status === "drafted" && (
              <div className="flex flex-wrap gap-3 pt-1">
                <Button
                  disabled={
                    isWalletSigning ||
                    !guard.canExecuteTransactions ||
                    activeDraft.risk_summary.simulation_passed === false
                  }
                  onClick={() => void handleConfirmAndSign()}
                >
                  <ShieldCheck className="h-4 w-4" />
                  {isWalletSigning ? "请在钱包弹窗中确认签名..." : "确认并在钱包签名"}
                </Button>
                <Button
                  variant="destructive"
                  disabled={isWalletSigning}
                  onClick={() => void handleRejectDraft()}
                >
                  <XCircle className="h-4 w-4" />
                  拒绝签名
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Transaction History & Live Receipt Tracking */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle className="text-base">
              我的链上交易记录与回执追踪（{transactions.length}）
            </CardTitle>
            <CardDescription className="mt-1">
              待确认交易保持 <code className="font-mono">pending</code>{" "}
              并每 4 秒自动轮询链上回执，绝不提前标记成功
            </CardDescription>
          </div>
          {guard.isAuthenticated && (
            <Button
              size="sm"
              variant="outline"
              disabled={txListQuery.isFetching}
              onClick={() => void txListQuery.refetch()}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${txListQuery.isFetching ? "animate-spin" : ""}`}
              />
              刷新列表
            </Button>
          )}
        </CardHeader>
        <CardContent>
          {!guard.isAuthenticated ? (
            <p className="text-sm text-muted-foreground">登录后查看您的链上交易历史与回执状态。</p>
          ) : transactions.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border p-8 text-center text-xs text-muted-foreground">
              暂无链上交易记录。生成草案并在钱包签名确认后，交易哈希与回执追踪将显示在此处。
            </div>
          ) : (
            <div className="space-y-3">
              {transactions.map((tx) => {
                const explorer =
                  tx.explorer_url || `${ACTIVE_BLOCK_EXPLORER_URL}/tx/${tx.tx_hash}`;
                return (
                  <div
                    key={tx.id}
                    className="rounded-lg border border-border/80 bg-background/60 p-4 space-y-2 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge
                          variant={
                            tx.status === "confirmed"
                              ? "success"
                              : tx.status === "reverted"
                                ? "destructive"
                                : "warning"
                          }
                        >
                          {tx.status}
                        </Badge>
                        <a
                          href={explorer}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-sky-400 hover:underline inline-flex items-center gap-1 break-all"
                        >
                          {tx.tx_hash} <ExternalLink className="h-3 w-3 shrink-0" />
                        </a>
                      </div>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={syncingTxId === tx.id}
                        onClick={() => void handleManualSync(tx.id)}
                      >
                        <RefreshCw
                          className={`h-3 w-3 ${syncingTxId === tx.id ? "animate-spin" : ""}`}
                        />
                        查询回执
                      </Button>
                    </div>
                    <div className="grid gap-1 sm:grid-cols-3 font-mono text-[11px] text-muted-foreground">
                      <span>区块：{tx.block_number ? `#${tx.block_number}` : "等待打包"}</span>
                      <span>Gas：{tx.gas_used ?? "—"}</span>
                      <span>合约：{tx.to_address.slice(0, 12)}...</span>
                    </div>
                    {tx.revert_reason && (
                      <div className="text-red-300">失败原因：{tx.revert_reason}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
