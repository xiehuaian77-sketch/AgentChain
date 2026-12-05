"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bot,
  Cpu,
  FileCode2,
  History,
  Home,
  Info,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { WalletConnectButton } from "@/components/wallet/wallet-connect-button";
import { fetchHealth } from "@/lib/api";
import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME, getChainDisplayName } from "@/lib/chains";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/", label: "首页", icon: Home },
  { href: "/workspace", label: "工作台", icon: LayoutDashboard },
  { href: "/chat", label: "AI 对话", icon: Bot },
  { href: "/transactions", label: "合约交易", icon: FileCode2 },
  { href: "/tasks", label: "任务历史", icon: History },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const {
    guard,
    walletChainId,
    notice,
    dismissNotice,
    isSwitchingNetwork,
    switchToSupportedNetwork,
  } = useAuth();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
  });

  const apiHealthy = healthQuery.data?.data.status === "ok";
  const dbConnected = healthQuery.data?.data.database.status === "connected";

  return (
    <div className="min-h-screen flex bg-background text-foreground">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col border-r border-border/80 bg-card/50 backdrop-blur">
        <div className="flex h-16 items-center gap-2.5 border-b border-border/80 px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/15 border border-sky-400/30">
            <Cpu className="h-4 w-4 text-sky-400" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-wide text-foreground">AgentChain</div>
            <div className="text-[11px] text-muted-foreground">AI × Web3 Execution</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                    : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
                )}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-border/80 p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              非托管模式
            </span>
            <span className="font-mono text-[11px]">Chain {ACTIVE_CHAIN_ID}</span>
          </div>
          <p className="text-[11px] leading-relaxed text-muted-foreground">
            默认锁定单测试网（{ACTIVE_CHAIN_NAME}），私钥仅留存用户钱包，所有写操作均须显式确认。
          </p>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="w-64 bg-card border-r border-border p-4 flex flex-col">
            <div className="flex items-center justify-between pb-4 border-b border-border">
              <span className="font-semibold text-sm">AgentChain</span>
              <Button variant="ghost" size="icon" onClick={() => setMobileOpen(false)}>
                <X className="h-4 w-4" />
              </Button>
            </div>
            <nav className="mt-4 space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active =
                  item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={cn(
                      "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium",
                      active
                        ? "bg-sky-500/15 text-sky-300"
                        : "text-muted-foreground hover:bg-accent"
                    )}
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex-1 bg-black/60" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="sticky top-0 z-30 flex min-h-16 flex-wrap items-center justify-between gap-2 border-b border-border/80 bg-background/80 px-4 py-2 md:px-6 backdrop-blur">
          <div className="flex items-center gap-2.5">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            <Badge variant="outline" className="hidden sm:inline-flex font-mono">
              {ACTIVE_CHAIN_NAME} · {ACTIVE_CHAIN_ID}
            </Badge>
            <Badge
              variant={
                healthQuery.isLoading
                  ? "outline"
                  : apiHealthy && dbConnected
                    ? "success"
                    : "destructive"
              }
            >
              <Activity className="h-3 w-3" />
              {healthQuery.isLoading
                ? "检测后端中..."
                : apiHealthy && dbConnected
                  ? "API & DB 正常"
                  : "后端未连接"}
            </Badge>
          </div>

          <WalletConnectButton />
        </header>

        {/* Global Unsupported Network Guard Banner */}
        {guard.isConnected && !guard.isSupportedNetwork && (
          <div
            role="alert"
            className="border-b border-red-500/40 bg-red-500/15 px-4 py-3 md:px-6"
          >
            <div className="max-w-6xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="flex items-start gap-2.5 text-sm text-red-200">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-red-400" />
                <div>
                  <span className="font-semibold">当前网络不受支持：</span>
                  检测到钱包连接在{" "}
                  <code className="font-mono">
                    {getChainDisplayName(walletChainId)} (Chain ID: {walletChainId ?? "未知"})
                  </code>
                  。系统已自动禁止生成可执行交易，请切换至{" "}
                  <code className="font-mono">
                    {ACTIVE_CHAIN_NAME} ({ACTIVE_CHAIN_ID})
                  </code>
                  。
                </div>
              </div>
              <Button
                size="sm"
                variant="destructive"
                disabled={isSwitchingNetwork}
                onClick={() => void switchToSupportedNetwork()}
              >
                {isSwitchingNetwork ? "切换中..." : `立即切换至 ${ACTIVE_CHAIN_NAME}`}
              </Button>
            </div>
          </div>
        )}

        {/* Account Switch / Auth Status Notice Banner */}
        {notice && (
          <div className="border-b border-sky-500/30 bg-sky-500/10 px-4 py-2.5 md:px-6">
            <div className="max-w-6xl mx-auto flex items-center justify-between gap-3 text-xs text-sky-200">
              <span className="flex items-center gap-2">
                <Info className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                {notice}
              </span>
              <button
                type="button"
                onClick={dismissNotice}
                className="text-sky-300/80 hover:text-sky-100"
              >
                关闭
              </button>
            </div>
          </div>
        )}

        <main className="flex-1 p-4 md:p-6 max-w-6xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
