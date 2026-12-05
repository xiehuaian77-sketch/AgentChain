"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAccount, useDisconnect, useSignMessage, useSwitchChain } from "wagmi";

import {
  type AuthUser,
  fetchCurrentUser,
  logoutSession,
  requestAuthNonce,
  verifySiweSignature,
} from "@/lib/api";
import {
  ACTIVE_CHAIN_ID,
  ACTIVE_CHAIN_NAME,
  evaluateWalletGuardState,
  type WalletGuardEvaluation,
} from "@/lib/chains";
import {
  clearFrontendSensitiveState,
  detectAccountChange,
  detectNetworkChange,
} from "@/lib/wallet-state";

export type AuthStatus = "checking" | "unauthenticated" | "signing" | "authenticated";

export interface AuthContextValue {
  user: AuthUser | null;
  authStatus: AuthStatus;
  authError: string | null;
  notice: string | null;
  walletAddress: `0x${string}` | undefined;
  walletChainId: number | undefined;
  connectionStatus: "connected" | "reconnecting" | "connecting" | "disconnected";
  guard: WalletGuardEvaluation;
  isSwitchingNetwork: boolean;
  signInWithWallet: () => Promise<boolean>;
  signOut: (options?: { disconnectWallet?: boolean }) => Promise<void>;
  switchToSupportedNetwork: () => Promise<void>;
  dismissNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { address, chainId, isConnected, status: connectionStatus } = useAccount();
  const { disconnect } = useDisconnect();
  const { signMessageAsync } = useSignMessage();
  const { switchChainAsync, isPending: isSwitchingNetwork } = useSwitchChain();

  const [user, setUser] = useState<AuthUser | null>(null);
  const [authStatus, setAuthStatus] = useState<AuthStatus>("checking");
  const [authError, setAuthError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const prevAddressRef = useRef<string | null>(null);
  const prevChainIdRef = useRef<number | null>(null);

  const purgeSensitiveClientState = useCallback(() => {
    setUser(null);
    setAuthStatus("unauthenticated");
    clearFrontendSensitiveState();
    queryClient.removeQueries({
      predicate: (query) => query.queryKey[0] !== "health",
    });
  }, [queryClient]);

  const signOut = useCallback(
    async (options?: { disconnectWallet?: boolean }) => {
      setAuthError(null);
      try {
        await logoutSession();
      } catch {
        // Proceed with client cleanup even if backend session was already expired
      }
      purgeSensitiveClientState();
      if (options?.disconnectWallet) {
        disconnect();
        setNotice("已断开钱包连接并清理本地敏感会话状态。");
      } else {
        setNotice("已安全退出当前登录会话。");
      }
    },
    [disconnect, purgeSensitiveClientState]
  );

  // Restore existing backend session on initial mount
  useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then((res) => {
        if (!active) return;
        setUser(res.data);
        setAuthStatus("authenticated");
      })
      .catch(() => {
        if (!active) return;
        setUser(null);
        setAuthStatus("unauthenticated");
      });
    return () => {
      active = false;
    };
  }, []);

  // Listen for account changes & wallet disconnects
  useEffect(() => {
    const current = isConnected && address ? address.toLowerCase() : null;
    const prev = prevAddressRef.current;
    const transition = detectAccountChange(prev, current);
    prevAddressRef.current = current;

    if (transition === "switched") {
      void logoutSession().catch(() => undefined);
      purgeSensitiveClientState();
      setNotice("检测到钱包账户已切换，已安全清理上一账户会话，请使用新账户重新签名登录。");
      return;
    }

    if (transition === "disconnected") {
      void logoutSession().catch(() => undefined);
      purgeSensitiveClientState();
      setNotice("钱包已断开连接，前端敏感会话状态已清理。");
      return;
    }

    // If a persisted server session belongs to a different wallet than the newly connected one
    if (
      current &&
      user &&
      user.wallet_address.toLowerCase() !== current
    ) {
      void logoutSession().catch(() => undefined);
      purgeSensitiveClientState();
      setNotice("当前连接钱包与已登录会话不一致，请使用当前钱包重新签名登录。");
    }
  }, [address, isConnected, purgeSensitiveClientState, user]);

  // Listen for network changes
  useEffect(() => {
    if (!isConnected || typeof chainId !== "number") {
      prevChainIdRef.current = null;
      return;
    }
    const transition = detectNetworkChange(prevChainIdRef.current, chainId);
    prevChainIdRef.current = chainId;

    if (transition.changed && transition.fromChainId !== null) {
      if (transition.isSupported) {
        setNotice(`网络已切换至 ${ACTIVE_CHAIN_NAME}（Chain ID: ${ACTIVE_CHAIN_ID}）。`);
      } else {
        setNotice(
          `检测到网络切换至不支持的链（Chain ID: ${chainId}），已禁止生成可执行交易。`
        );
      }
    }
  }, [chainId, isConnected]);

  const switchToSupportedNetwork = useCallback(async () => {
    setAuthError(null);
    try {
      await switchChainAsync({ chainId: ACTIVE_CHAIN_ID });
      setNotice(`已切换至 ${ACTIVE_CHAIN_NAME}（Chain ID: ${ACTIVE_CHAIN_ID}）。`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "网络切换失败，请在钱包中手动切换。";
      setAuthError(msg);
    }
  }, [switchChainAsync]);

  const signInWithWallet = useCallback(async (): Promise<boolean> => {
    setAuthError(null);
    if (!isConnected || !address) {
      setAuthError("请先连接 EVM 钱包。");
      return false;
    }
    if (chainId !== ACTIVE_CHAIN_ID) {
      setAuthError(
        `当前链 ID (${chainId ?? "未知"}) 不受支持，请先切换至 ${ACTIVE_CHAIN_NAME} (${ACTIVE_CHAIN_ID})。`
      );
      return false;
    }

    setAuthStatus("signing");
    try {
      const domain = typeof window !== "undefined" ? window.location.host : "localhost:3000";
      const uri = typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";

      const nonceRes = await requestAuthNonce({
        wallet_address: address,
        domain,
        uri,
      });

      // Signature is ALWAYS performed inside the user's wallet (EIP-191 personal_sign)
      const signature = await signMessageAsync({
        message: nonceRes.data.message,
      });

      const verifyRes = await verifySiweSignature({
        message: nonceRes.data.message,
        signature,
      });

      setUser(verifyRes.data);
      setAuthStatus("authenticated");
      setNotice("SIWE 钱包签名验证通过，已进入当前账户的独立工作空间。");
      await queryClient.invalidateQueries();
      return true;
    } catch (err) {
      setUser(null);
      setAuthStatus("unauthenticated");
      const msg = err instanceof Error ? err.message : "钱包签名登录已取消或验证失败。";
      setAuthError(msg);
      return false;
    }
  }, [address, chainId, isConnected, queryClient, signMessageAsync]);

  const guard = useMemo(
    () =>
      evaluateWalletGuardState({
        isConnected,
        address,
        chainId,
        isAuthenticated: authStatus === "authenticated" && Boolean(user),
      }),
    [address, authStatus, chainId, isConnected, user]
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      authStatus,
      authError,
      notice,
      walletAddress: address,
      walletChainId: chainId,
      connectionStatus,
      guard,
      isSwitchingNetwork,
      signInWithWallet,
      signOut,
      switchToSupportedNetwork,
      dismissNotice: () => setNotice(null),
    }),
    [
      address,
      authError,
      authStatus,
      chainId,
      connectionStatus,
      guard,
      isSwitchingNetwork,
      notice,
      signInWithWallet,
      signOut,
      switchToSupportedNetwork,
      user,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
