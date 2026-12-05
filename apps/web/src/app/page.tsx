"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Bot,
  Database,
  History,
  KeyRound,
  LayoutDashboard,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Wallet,
} from "lucide-react";
import Link from "next/link";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchHealth } from "@/lib/api";
import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME, getChainDisplayName } from "@/lib/chains";
import { shortenAddress } from "@/lib/utils";

export default function HomePage() {
  const {
    walletAddress,
    walletChainId,
    guard,
    authStatus,
    signInWithWallet,
    switchToSupportedNetwork,
    isSwitchingNetwork,
  } = useAuth();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
  });

  const health = healthQuery.data?.data;

  return (
    <div className="space-y-6">
      {/* Hero */}
      <section className="rounded-2xl border border-border/80 bg-card/70 p-6 md:p-8">
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <Badge variant="default">Phase 3 · 用户系统与钱包连接</Badge>
          <Badge variant="outline">
            默认测试网：{ACTIVE_CHAIN_NAME} ({ACTIVE_CHAIN_ID})
          </Badge>
          <Badge variant={guard.isAuthenticated ? "success" : "warning"}>
            {guard.isAuthenticated ? "SIWE 会话已激活" : "待钱包签名登录"}
          </Badge>
        </div>
        <h1 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground">
          AgentChain — AI Agent 驱动的 Web3 智能执行与协作平台
        </h1>
        <p className="mt-3 max-w-2xl text-sm md:text-base text-muted-foreground leading-relaxed">
          通过 SIWE 钱包签名建立非托管独立用户空间；系统默认锁定{" "}
          <span className="font-mono text-foreground">{ACTIVE_CHAIN_NAME}</span>{" "}
          测试网，任何链上写操作均须由用户在自有钱包内显式确认。
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link href="/workspace">
            <Button>
              <LayoutDashboard className="h-4 w-4" />
              进入工作台
              <ArrowRight className="h-4 w-4" />
            </Button>
          </Link>
          <Link href="/chat">
            <Button variant="secondary">
              <Bot className="h-4 w-4" />
              AI Agent 对话
            </Button>
          </Link>
          <Link href="/tasks">
            <Button variant="outline">
              <History className="h-4 w-4" />
              查看任务历史
            </Button>
          </Link>
        </div>
      </section>

      {/* Wallet & Identity Session Card */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Wallet className="h-4 w-4 text-sky-400" />
              钱包连接与 SIWE 身份状态
            </CardTitle>
            <CardDescription className="mt-1">
              采用域名、链 ID、一次性 Nonce 与有效期绑定的标准钱包签名认证
            </CardDescription>
          </div>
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
          {guard.isConnected && guard.isSupportedNetwork && !guard.isAuthenticated && (
            <Button
              size="sm"
              disabled={authStatus === "signing"}
              onClick={() => void signInWithWallet()}
            >
              <KeyRound className="h-3.5 w-3.5" />
              {authStatus === "signing" ? "等待钱包签名..." : "发起 SIWE 签名登录"}
            </Button>
          )}
        </CardHeader>
        <CardContent>
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-lg border border-border/70 bg-background/60 p-4">
              <div className="text-xs text-muted-foreground">钱包连接状态</div>
              <div className="mt-2 text-sm font-mono text-foreground">
                {guard.isConnected && walletAddress
                  ? shortenAddress(walletAddress, 6)
                  : "未连接（请点击右上角连接钱包）"}
              </div>
            </div>

            <div className="rounded-lg border border-border/70 bg-background/60 p-4">
              <div className="text-xs text-muted-foreground">当前链 ID</div>
              <div className="mt-2 flex items-center gap-2 text-sm font-mono">
                <span>
                  {guard.isConnected
                    ? `${getChainDisplayName(walletChainId)} (${walletChainId ?? "-"})`
                    : "—"}
                </span>
              </div>
            </div>

            <div className="rounded-lg border border-border/70 bg-background/60 p-4">
              <div className="text-xs text-muted-foreground">可执行交易权限</div>
              <div className="mt-2">
                <Badge variant={guard.canExecuteTransactions ? "success" : "warning"}>
                  {guard.canExecuteTransactions ? "允许生成待确认草案" : "已拦截 / 待就绪"}
                </Badge>
              </div>
            </div>
          </div>
          {guard.blockReason && (
            <p className="mt-3 text-xs text-muted-foreground">{guard.blockReason}</p>
          )}
        </CardContent>
      </Card>

      {/* Live Backend Health Check Card */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-sky-400" />
              实时系统健康状态（GET /api/health）
            </CardTitle>
            <CardDescription className="mt-1">
              前端实时探测 FastAPI 后端与 PostgreSQL 数据库连通性
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={healthQuery.isFetching}
            onClick={() => healthQuery.refetch()}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${healthQuery.isFetching ? "animate-spin" : ""}`} />
            刷新检测
          </Button>
        </CardHeader>
        <CardContent>
          {healthQuery.isLoading ? (
            <p className="text-sm text-muted-foreground">正在连接后端健康检查接口...</p>
          ) : healthQuery.isError ? (
            <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">
              无法连接 FastAPI 后端（{healthQuery.error.message}）。请确认后端服务已在{" "}
              <code className="font-mono">localhost:8000</code> 启动。
            </div>
          ) : health ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-border/70 bg-background/60 p-4">
                <div className="text-xs text-muted-foreground">API 服务状态</div>
                <div className="mt-2 flex items-center gap-2">
                  <Badge variant={health.status === "ok" ? "success" : "destructive"}>
                    {health.status.toUpperCase()}
                  </Badge>
                  <span className="text-xs font-mono text-muted-foreground">
                    v{health.version}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-border/70 bg-background/60 p-4">
                <div className="text-xs text-muted-foreground">PostgreSQL 状态</div>
                <div className="mt-2 flex items-center gap-2">
                  <Database className="h-4 w-4 text-sky-400" />
                  <Badge
                    variant={health.database.status === "connected" ? "success" : "destructive"}
                  >
                    {health.database.status}
                  </Badge>
                </div>
              </div>

              <div className="rounded-lg border border-border/70 bg-background/60 p-4">
                <div className="text-xs text-muted-foreground">后端锁定测试网</div>
                <div className="mt-2 text-sm font-medium text-foreground">
                  {health.network.name}
                </div>
                <div className="text-xs font-mono text-muted-foreground">
                  Chain ID: {health.network.chain_id}
                </div>
              </div>

              <div className="rounded-lg border border-border/70 bg-background/60 p-4">
                <div className="text-xs text-muted-foreground">非托管安全状态</div>
                <div className="mt-2 flex items-center gap-1.5 text-xs text-emerald-300">
                  <ShieldCheck className="h-4 w-4" />
                  <span>后端零私钥 / SIWE 会话保护</span>
                </div>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
