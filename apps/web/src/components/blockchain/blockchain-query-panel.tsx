"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertCircle,
  Coins,
  ExternalLink,
  Hash,
  RefreshCw,
  Search,
  Wallet,
} from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  ApiClientError,
  type Erc20BalanceData,
  fetchBlockchainHealth,
  fetchBlockchainTransaction,
  fetchErc20Balance,
  fetchNativeBalance,
  isValidEvmAddressFormat,
  isValidTxHashFormat,
  type NativeBalanceData,
  type TransactionLookupData,
} from "@/lib/api";
import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME } from "@/lib/chains";

// Official Circle USDC contract on Base Sepolia for quick testing
const BASE_SEPOLIA_USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e";

type BalanceResult = NativeBalanceData | Erc20BalanceData;

export function BlockchainQueryPanel() {
  const { walletAddress } = useAuth();

  // Balance query state
  const [addressInput, setAddressInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [balanceLoading, setBalanceLoading] = useState(false);
  const [balanceResult, setBalanceResult] = useState<BalanceResult | null>(null);
  const [balanceError, setBalanceError] = useState<{ code: string; message: string } | null>(null);

  // Transaction query state
  const [txHashInput, setTxHashInput] = useState("");
  const [txLoading, setTxLoading] = useState(false);
  const [txResult, setTxResult] = useState<TransactionLookupData | null>(null);
  const [txError, setTxError] = useState<{ code: string; message: string } | null>(null);

  const rpcHealthQuery = useQuery({
    queryKey: ["blockchain-health"],
    queryFn: () => fetchBlockchainHealth(ACTIVE_CHAIN_ID),
    retry: 0,
  });

  function formatError(err: unknown): { code: string; message: string } {
    if (err instanceof ApiClientError) {
      return { code: err.code, message: err.message };
    }
    return {
      code: "CLIENT_NETWORK_ERROR",
      message: err instanceof Error ? err.message : "链上查询请求失败，请检查后端服务状态。",
    };
  }

  async function handleQueryNativeBalance() {
    setBalanceError(null);
    setBalanceResult(null);
    const addr = addressInput.trim();
    if (!isValidEvmAddressFormat(addr)) {
      setBalanceError({
        code: "INVALID_ADDRESS",
        message: "请输入合法的 EVM 钱包地址（0x 开头的 40 位十六进制字符）。",
      });
      return;
    }

    setBalanceLoading(true);
    try {
      const res = await fetchNativeBalance(addr, ACTIVE_CHAIN_ID);
      setBalanceResult(res.data);
    } catch (err) {
      setBalanceError(formatError(err));
    } finally {
      setBalanceLoading(false);
    }
  }

  async function handleQueryErc20Balance() {
    setBalanceError(null);
    setBalanceResult(null);
    const addr = addressInput.trim();
    const token = tokenInput.trim();
    if (!isValidEvmAddressFormat(addr)) {
      setBalanceError({
        code: "INVALID_ADDRESS",
        message: "请输入合法的钱包地址（0x 开头的 40 位十六进制字符）。",
      });
      return;
    }
    if (!isValidEvmAddressFormat(token)) {
      setBalanceError({
        code: "INVALID_TOKEN_ADDRESS",
        message: "请输入合法的 ERC-20 代币合约地址（0x 开头的 40 位十六进制字符）。",
      });
      return;
    }

    setBalanceLoading(true);
    try {
      const res = await fetchErc20Balance(addr, token, ACTIVE_CHAIN_ID);
      setBalanceResult(res.data);
    } catch (err) {
      setBalanceError(formatError(err));
    } finally {
      setBalanceLoading(false);
    }
  }

  async function handleQueryTransaction() {
    setTxError(null);
    setTxResult(null);
    const hash = txHashInput.trim();
    if (!isValidTxHashFormat(hash)) {
      setTxError({
        code: "INVALID_TX_HASH",
        message: "请输入合法的交易哈希（0x 开头的 64 位十六进制字符）。",
      });
      return;
    }

    setTxLoading(true);
    try {
      const res = await fetchBlockchainTransaction(hash, ACTIVE_CHAIN_ID);
      setTxResult(res.data);
    } catch (err) {
      setTxError(formatError(err));
    } finally {
      setTxLoading(false);
    }
  }

  const rpcHealth = rpcHealthQuery.data?.data;

  return (
    <section className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">链上数据读取（Real Testnet RPC）</h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            通过后端独立 Blockchain Adapter 实时查询 {ACTIVE_CHAIN_NAME}（Chain ID:{" "}
            {ACTIVE_CHAIN_ID}）链上数据，绝不伪造结果或将错误当作零余额
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge
            variant={
              rpcHealthQuery.isLoading
                ? "outline"
                : rpcHealth?.status === "ok"
                  ? "success"
                  : "destructive"
            }
          >
            <Activity className="h-3 w-3" />
            {rpcHealthQuery.isLoading
              ? "探测 RPC..."
              : rpcHealth?.status === "ok"
                ? `${rpcHealth.network_name} · #${rpcHealth.latest_block_number} (${rpcHealth.latency_ms}ms)`
                : "RPC 异常或未配置"}
          </Badge>
          <Button
            variant="outline"
            size="sm"
            disabled={rpcHealthQuery.isFetching}
            onClick={() => void rpcHealthQuery.refetch()}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${rpcHealthQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新区块
          </Button>
        </div>
      </div>

      {rpcHealthQuery.isError && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300 flex items-start gap-2">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">RPC 健康检查失败：</span>
            {formatError(rpcHealthQuery.error).message}
          </div>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Card 1: Native ETH & ERC-20 Balance Lookup */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Coins className="h-4 w-4 text-sky-400" />
              地址余额查询（ETH / ERC-20）
            </CardTitle>
            <CardDescription>
              输入任意 EVM 地址查询原生 ETH 余额，或附加代币合约地址查询 ERC-20 余额
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs text-muted-foreground">钱包地址</label>
                {walletAddress && (
                  <button
                    type="button"
                    onClick={() => setAddressInput(walletAddress)}
                    className="text-xs text-sky-400 hover:underline flex items-center gap-1"
                  >
                    <Wallet className="h-3 w-3" />
                    填入当前钱包
                  </button>
                )}
              </div>
              <Input
                value={addressInput}
                onChange={(e) => setAddressInput(e.target.value)}
                placeholder="0x..."
                className="font-mono text-xs"
              />
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs text-muted-foreground">
                  ERC-20 代币合约地址（查询代币余额时填写）
                </label>
                <button
                  type="button"
                  onClick={() => setTokenInput(BASE_SEPOLIA_USDC)}
                  className="text-xs text-sky-400 hover:underline"
                >
                  填入 Base Sepolia USDC
                </button>
              </div>
              <Input
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="可选：0x036CbD53842c5426634e7929541eC2318f3dCF7e"
                className="font-mono text-xs"
              />
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={balanceLoading}
                onClick={() => void handleQueryNativeBalance()}
              >
                <Search className="h-3.5 w-3.5" />
                {balanceLoading ? "查询中..." : "查询 ETH 余额"}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={balanceLoading}
                onClick={() => void handleQueryErc20Balance()}
              >
                <Coins className="h-3.5 w-3.5" />
                {balanceLoading ? "查询中..." : "查询代币余额"}
              </Button>
            </div>

            {balanceError && (
              <div
                role="alert"
                className="rounded-lg border border-red-500/40 bg-red-500/10 p-3.5 text-xs text-red-200 space-y-1"
              >
                <div className="flex items-center gap-1.5 font-semibold text-red-300">
                  <AlertCircle className="h-4 w-4" />
                  错误状态：{balanceError.code}
                </div>
                <p>{balanceError.message}</p>
              </div>
            )}

            {balanceResult && (
              <div className="rounded-lg border border-border/80 bg-background/70 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between border-b border-border/60 pb-2">
                  <span className="text-muted-foreground">查询结果</span>
                  <span className="text-base font-bold font-mono text-emerald-300">
                    {balanceResult.asset_type === "native"
                      ? `${balanceResult.balance_eth} ${balanceResult.symbol}`
                      : `${balanceResult.formatted_balance} ${balanceResult.symbol}`}
                  </span>
                </div>
                <div className="grid gap-1.5 pt-1">
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">网络名称</span>
                    <span className="font-mono text-foreground">
                      {balanceResult.network_name} ({balanceResult.chain_id})
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">查询地址</span>
                    <span className="font-mono text-foreground break-all text-right">
                      {balanceResult.checksum_address}
                    </span>
                  </div>
                  {balanceResult.asset_type === "erc20" && (
                    <div className="flex justify-between gap-2">
                      <span className="text-muted-foreground">代币合约</span>
                      <span className="font-mono text-foreground break-all text-right">
                        {balanceResult.token_checksum_address} (decimals={balanceResult.decimals})
                      </span>
                    </div>
                  )}
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">原始精度值</span>
                    <span className="font-mono text-muted-foreground">
                      {balanceResult.asset_type === "native"
                        ? `${balanceResult.balance_wei} wei`
                        : `${balanceResult.raw_balance} raw`}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">快照区块</span>
                    <span className="font-mono text-foreground">#{balanceResult.block_number}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">查询时间</span>
                    <span className="font-mono text-muted-foreground">
                      {balanceResult.queried_at}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">数据来源</span>
                    <span className="font-mono text-sky-300 text-right">{balanceResult.source}</span>
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Card 2: Transaction Lookup */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Hash className="h-4 w-4 text-sky-400" />
              交易哈希状态查询
            </CardTitle>
            <CardDescription>
              输入 {ACTIVE_CHAIN_NAME} 交易哈希，实时获取交易详情、回执状态与 Gas 消耗
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <label className="text-xs text-muted-foreground">交易哈希（Transaction Hash）</label>
              <Input
                value={txHashInput}
                onChange={(e) => setTxHashInput(e.target.value)}
                placeholder="0x...（64 位十六进制字符）"
                className="font-mono text-xs"
              />
            </div>

            <Button
              size="sm"
              disabled={txLoading}
              onClick={() => void handleQueryTransaction()}
            >
              <Search className="h-3.5 w-3.5" />
              {txLoading ? "查询中..." : "查询交易状态"}
            </Button>

            {txError && (
              <div
                role="alert"
                className="rounded-lg border border-red-500/40 bg-red-500/10 p-3.5 text-xs text-red-200 space-y-1"
              >
                <div className="flex items-center gap-1.5 font-semibold text-red-300">
                  <AlertCircle className="h-4 w-4" />
                  错误状态：{txError.code}
                </div>
                <p>{txError.message}</p>
              </div>
            )}

            {txResult && (
              <div className="rounded-lg border border-border/80 bg-background/70 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between border-b border-border/60 pb-2">
                  <span className="text-muted-foreground">交易状态</span>
                  <div className="flex items-center gap-2">
                    <Badge
                      variant={
                        txResult.status === "confirmed"
                          ? "success"
                          : txResult.status === "reverted"
                            ? "destructive"
                            : txResult.status === "pending"
                              ? "warning"
                              : "outline"
                      }
                    >
                      {txResult.status}
                    </Badge>
                    <a
                      href={txResult.explorer_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-sky-400 hover:underline inline-flex items-center gap-1"
                    >
                      BaseScan <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                </div>

                <div className="grid gap-1.5 pt-1">
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">网络名称</span>
                    <span className="font-mono text-foreground">
                      {txResult.network_name} ({txResult.chain_id})
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">交易哈希</span>
                    <span className="font-mono text-foreground break-all text-right">
                      {txResult.tx_hash}
                    </span>
                  </div>
                  {txResult.transaction ? (
                    <>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">发送地址 (From)</span>
                        <span className="font-mono text-foreground break-all text-right">
                          {txResult.transaction.from_address || "—"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">目标地址 (To)</span>
                        <span className="font-mono text-foreground break-all text-right">
                          {txResult.transaction.to_address || "合约创建交易"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">交易金额</span>
                        <span className="font-mono text-foreground">
                          {txResult.transaction.value_eth} ETH
                        </span>
                      </div>
                    </>
                  ) : (
                    <div className="text-amber-300">
                      未在 {txResult.network_name} 链上找到该交易哈希。
                    </div>
                  )}
                  {txResult.receipt && (
                    <>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">确认区块</span>
                        <span className="font-mono text-foreground">
                          #{txResult.receipt.block_number}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">Gas 消耗 / 事件数</span>
                        <span className="font-mono text-foreground">
                          {txResult.receipt.gas_used} gas · {txResult.receipt.logs_count} logs
                        </span>
                      </div>
                    </>
                  )}
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">查询时间</span>
                    <span className="font-mono text-muted-foreground">{txResult.queried_at}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">数据来源</span>
                    <span className="font-mono text-sky-300 text-right">{txResult.source}</span>
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </section>
  );
}
