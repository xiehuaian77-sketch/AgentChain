"use client";

import {
  AlertTriangle,
  Check,
  ChevronDown,
  Copy,
  KeyRound,
  LogOut,
  ShieldCheck,
  Unplug,
  Wallet,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useConnect } from "wagmi";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME, getChainDisplayName } from "@/lib/chains";
import { shortenAddress } from "@/lib/utils";

export function WalletConnectButton() {
  const [mounted, setMounted] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const { connectors, connect, isPending: isConnecting, error: connectError } = useConnect();
  const {
    walletAddress,
    walletChainId,
    connectionStatus,
    authStatus,
    authError,
    guard,
    isSwitchingNetwork,
    signInWithWallet,
    signOut,
    switchToSupportedNetwork,
  } = useAuth();

  useEffect(() => {
    setMounted(true);
  }, []);

  const uniqueConnectors = useMemo(() => {
    const seen = new Set<string>();
    return connectors.filter((c) => {
      const key = `${c.id}:${c.name}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [connectors]);

  if (!mounted) {
    return (
      <Button variant="outline" size="sm" disabled>
        <Wallet className="h-4 w-4" />
        连接钱包
      </Button>
    );
  }

  async function handleCopy() {
    if (!walletAddress || typeof navigator === "undefined" || !navigator.clipboard) return;
    await navigator.clipboard.writeText(walletAddress);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  if (guard.isConnected && walletAddress) {
    return (
      <div className="relative flex flex-wrap items-center justify-end gap-2">
        {/* Network Pill + Chain ID */}
        {!guard.isSupportedNetwork ? (
          <Button
            variant="destructive"
            size="sm"
            disabled={isSwitchingNetwork}
            onClick={() => void switchToSupportedNetwork()}
          >
            <AlertTriangle className="h-3.5 w-3.5" />
            {isSwitchingNetwork
              ? "切换中..."
              : `链 ${walletChainId ?? "?"} 不支持 · 切至 ${ACTIVE_CHAIN_NAME}`}
          </Button>
        ) : (
          <Badge variant="success" className="hidden sm:inline-flex font-mono">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            {ACTIVE_CHAIN_NAME} ({walletChainId})
          </Badge>
        )}

        {/* SIWE Login Status / Trigger */}
        {guard.isAuthenticated ? (
          <Badge variant="default" className="hidden md:inline-flex">
            <ShieldCheck className="h-3 w-3" />
            SIWE 已登录
          </Badge>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            disabled={!guard.isSupportedNetwork || authStatus === "signing"}
            onClick={() => void signInWithWallet()}
          >
            <KeyRound className="h-3.5 w-3.5" />
            {authStatus === "signing" ? "请在钱包签名..." : "钱包签名登录"}
          </Button>
        )}

        {/* Address & Account Actions */}
        <div className="flex items-center gap-1 rounded-md border border-border bg-secondary/70 px-2.5 py-1 text-xs font-mono text-foreground">
          <Wallet className="h-3.5 w-3.5 text-sky-400" />
          <span title={walletAddress}>{shortenAddress(walletAddress)}</span>
          <span className="hidden lg:inline text-[11px] text-muted-foreground">
            · #{walletChainId ?? "-"}
          </span>
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="ml-1 p-0.5 text-muted-foreground hover:text-foreground"
            title="复制钱包地址"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          </button>
        </div>

        {guard.isAuthenticated && (
          <Button
            variant="ghost"
            size="icon"
            title="安全退出登录（保留钱包连接）"
            onClick={() => void signOut({ disconnectWallet: false })}
          >
            <LogOut className="h-4 w-4 text-muted-foreground" />
          </Button>
        )}

        <Button
          variant="ghost"
          size="icon"
          title="断开钱包连接并清理状态"
          onClick={() => void signOut({ disconnectWallet: true })}
        >
          <Unplug className="h-4 w-4 text-muted-foreground" />
        </Button>

        {authError && (
          <div className="absolute right-0 top-11 z-40 w-80 rounded-lg border border-red-500/40 bg-card p-2.5 text-xs text-red-300 shadow-lg">
            {authError}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="relative flex flex-col items-end">
      <div className="flex items-center gap-2">
        <Badge variant="outline" className="hidden sm:inline-flex font-mono text-[11px]">
          {connectionStatus === "connecting" || isConnecting
            ? "连接中..."
            : `目标链: ${getChainDisplayName(ACTIVE_CHAIN_ID)} (${ACTIVE_CHAIN_ID})`}
        </Badge>
        <Button
          size="sm"
          disabled={isConnecting}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <Wallet className="h-4 w-4" />
          {isConnecting ? "连接中..." : "连接 EVM 钱包"}
          <ChevronDown className="h-3.5 w-3.5" />
        </Button>
      </div>

      {menuOpen && (
        <div className="absolute right-0 top-11 z-40 w-64 rounded-xl border border-border bg-card p-2 shadow-xl space-y-1">
          <div className="px-2 py-1.5 text-[11px] text-muted-foreground border-b border-border/70">
            选择浏览器钱包（非托管，绝不索取私钥或助记词）
          </div>
          {uniqueConnectors.map((connector) => (
            <button
              key={connector.uid}
              type="button"
              disabled={isConnecting}
              onClick={() => {
                setMenuOpen(false);
                connect({ connector, chainId: ACTIVE_CHAIN_ID });
              }}
              className="w-full flex items-center justify-between rounded-lg px-3 py-2 text-left text-sm hover:bg-accent transition-colors"
            >
              <span className="font-medium text-foreground">
                {connector.name === "Injected" ? "其他 EVM 兼容钱包" : connector.name}
              </span>
              <span className="text-[11px] text-muted-foreground">EIP-1193</span>
            </button>
          ))}
        </div>
      )}

      {connectError && (
        <span className="mt-1 text-[11px] text-red-400">
          未检测到可用 EVM 钱包插件（请安装 MetaMask 或兼容浏览器钱包）
        </span>
      )}
    </div>
  );
}
