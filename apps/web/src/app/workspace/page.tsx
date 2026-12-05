"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  FileCode2,
  History,
  KeyRound,
  Lock,
  Wallet,
  Wrench,
} from "lucide-react";
import Link from "next/link";
import { formatEther } from "viem";
import { useBalance } from "wagmi";

import { useAuth } from "@/components/auth/auth-provider";
import { BlockchainQueryPanel } from "@/components/blockchain/blockchain-query-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchTools, fetchWorkspaceSummary } from "@/lib/api";
import { ACTIVE_CHAIN_NAME, DEFAULT_CHAIN } from "@/lib/chains";
import { shortenAddress } from "@/lib/utils";

export default function WorkspacePage() {
  const {
    walletAddress,
    guard,
    authStatus,
    signInWithWallet,
    switchToSupportedNetwork,
    isSwitchingNetwork,
  } = useAuth();

  const balanceQuery = useBalance({
    address: walletAddress,
    chainId: DEFAULT_CHAIN.id,
    query: { enabled: Boolean(guard.isConnected && guard.isSupportedNetwork && walletAddress) },
  });

  const summaryQuery = useQuery({
    queryKey: ["workspace-summary", walletAddress],
    queryFn: fetchWorkspaceSummary,
    enabled: guard.isAuthenticated,
  });

  const toolsQuery = useQuery({
    queryKey: ["tools", walletAddress],
    queryFn: fetchTools,
    enabled: guard.isAuthenticated,
  });

  const summary = summaryQuery.data?.data;
  const tools = toolsQuery.data?.data.items ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">用户工作台</h1>
          <p className="text-sm text-muted-foreground mt-1">
            当前账户的独立工作空间（数据严格按 SIWE 身份隔离，默认网络：{ACTIVE_CHAIN_NAME}）
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/chat">
            <Button size="sm">
              <Bot className="h-4 w-4" />
              发起 AI 任务
            </Button>
          </Link>
          <Link href="/tasks">
            <Button size="sm" variant="outline">
              <History className="h-4 w-4" />
              任务历史
            </Button>
          </Link>
        </div>
      </div>

      {!guard.isAuthenticated ? (
        <Card>
          <CardContent className="p-8 text-center space-y-4">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-sky-500/30 bg-sky-500/10">
              <Lock className="h-5 w-5 text-sky-400" />
            </div>
            <div>
              <h2 className="text-base font-semibold">
                {!guard.isConnected
                  ? "未连接 EVM 钱包"
                  : !guard.isSupportedNetwork
                    ? `请切换至 ${ACTIVE_CHAIN_NAME} 测试网`
                    : "需要钱包 SIWE 签名登录"}
              </h2>
              <p className="text-sm text-muted-foreground mt-1.5 max-w-md mx-auto">
                {guard.blockReason || "为保护用户数据隔离，请先连接钱包并完成一次性 Nonce 签名验证。"}
              </p>
            </div>
            <div className="flex justify-center gap-3">
              {guard.isConnected && !guard.isSupportedNetwork && (
                <Button
                  variant="destructive"
                  disabled={isSwitchingNetwork}
                  onClick={() => void switchToSupportedNetwork()}
                >
                  切换至 {ACTIVE_CHAIN_NAME}
                </Button>
              )}
              {guard.isConnected && guard.isSupportedNetwork && (
                <Button
                  disabled={authStatus === "signing"}
                  onClick={() => void signInWithWallet()}
                >
                  <KeyRound className="h-4 w-4" />
                  {authStatus === "signing" ? "请在钱包中确认签名..." : "钱包签名登录"}
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <Wallet className="h-3.5 w-3.5 text-sky-400" />
                  {ACTIVE_CHAIN_NAME} 余额
                </CardDescription>
              </CardHeader>
              <CardContent>
                {guard.isConnected && walletAddress ? (
                  <div>
                    <div className="text-xl font-semibold font-mono">
                      {!guard.isSupportedNetwork
                        ? "网络不匹配"
                        : balanceQuery.isLoading
                          ? "查询中..."
                          : balanceQuery.data
                            ? `${Number(formatEther(balanceQuery.data.value)).toFixed(4)} ETH`
                            : "—"}
                    </div>
                    <div className="text-xs font-mono text-muted-foreground mt-1">
                      {shortenAddress(walletAddress, 6)}
                    </div>
                  </div>
                ) : (
                  <div className="text-sm text-muted-foreground">钱包未连接</div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <History className="h-3.5 w-3.5 text-indigo-400" />
                  我的累计任务
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-semibold font-mono">
                  {summaryQuery.isLoading ? "—" : (summary?.metrics.total_tasks ?? 0)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">仅当前用户数据空间</div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <FileCode2 className="h-3.5 w-3.5 text-amber-400" />
                  待确认交易草案
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-semibold font-mono">
                  {summaryQuery.isLoading ? "—" : (summary?.metrics.pending_drafts ?? 0)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">须钱包签名确认</div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                  已确认链上交易
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-semibold font-mono">
                  {summaryQuery.isLoading ? "—" : (summary?.metrics.confirmed_transactions ?? 0)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">按用户身份隔离统计</div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Wrench className="h-4 w-4 text-sky-400" />
                已注册内置工具清单（{tools.length}）
              </CardTitle>
              <CardDescription>
                通过认证接口实时读取 PostgreSQL <code className="font-mono">tool_registry</code>
              </CardDescription>
            </CardHeader>
            <CardContent>
              {toolsQuery.isLoading ? (
                <p className="text-sm text-muted-foreground">正在加载工具注册表...</p>
              ) : toolsQuery.isError ? (
                <p className="text-sm text-red-400">加载失败：{toolsQuery.error.message}</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-border text-left text-xs text-muted-foreground">
                        <th className="py-2.5 pr-4 font-medium">工具标识</th>
                        <th className="py-2.5 pr-4 font-medium">名称与说明</th>
                        <th className="py-2.5 pr-4 font-medium">分类</th>
                        <th className="py-2.5 pr-4 font-medium">权限级别</th>
                        <th className="py-2.5 font-medium">状态</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {tools.map((tool) => (
                        <tr key={tool.name}>
                          <td className="py-3 pr-4 font-mono text-xs text-sky-300">{tool.name}</td>
                          <td className="py-3 pr-4">
                            <div className="font-medium text-foreground">{tool.display_name}</div>
                            <div className="text-xs text-muted-foreground mt-0.5">
                              {tool.description}
                            </div>
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs text-muted-foreground">
                            {tool.category}
                          </td>
                          <td className="py-3 pr-4">
                            <Badge variant={tool.risk_level === "read_only" ? "default" : "warning"}>
                              {tool.risk_level}
                            </Badge>
                          </td>
                          <td className="py-3">
                            <Badge variant={tool.is_enabled ? "success" : "outline"}>
                              {tool.is_enabled ? "已启用" : "已停用"}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {/* Phase 4: Real Testnet Blockchain Data Query Panel */}
      <BlockchainQueryPanel />
    </div>
  );
}
