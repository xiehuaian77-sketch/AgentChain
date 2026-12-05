import { baseSepolia } from "wagmi/chains";

export const DEFAULT_CHAIN = baseSepolia;
export const SUPPORTED_CHAINS = [baseSepolia] as const;

export const ACTIVE_CHAIN_ID = Number(
  process.env.NEXT_PUBLIC_ACTIVE_CHAIN_ID || String(DEFAULT_CHAIN.id)
);
export const ACTIVE_CHAIN_NAME = DEFAULT_CHAIN.name;
export const ACTIVE_BLOCK_EXPLORER_URL =
  DEFAULT_CHAIN.blockExplorers?.default.url || "https://sepolia.basescan.org";

export const KNOWN_CHAIN_NAMES: Record<number, string> = {
  1: "Ethereum Mainnet",
  8453: "Base Mainnet",
  11155111: "Ethereum Sepolia",
  84532: "Base Sepolia",
  137: "Polygon",
  42161: "Arbitrum One",
  10: "OP Mainnet",
};

/**
 * Returns optional user-configured RPC URL from env.
 * Returns undefined when unset so viem/wagmi avoids hardcoded volatile RPC URLs.
 */
export function getConfiguredRpcUrl(): string | undefined {
  const url = process.env.NEXT_PUBLIC_RPC_URL?.trim();
  return url ? url : undefined;
}

export function isSupportedChain(chainId?: number | null): boolean {
  if (typeof chainId !== "number" || Number.isNaN(chainId)) return false;
  return chainId === ACTIVE_CHAIN_ID;
}

export function getChainDisplayName(chainId?: number | null): string {
  if (typeof chainId !== "number" || Number.isNaN(chainId)) return "未连接网络";
  return KNOWN_CHAIN_NAMES[chainId] || `Unknown Network (Chain ${chainId})`;
}

export interface WalletGuardEvaluation {
  isConnected: boolean;
  isSupportedNetwork: boolean;
  isAuthenticated: boolean;
  canExecuteTransactions: boolean;
  blockReason: string | null;
}

export function evaluateWalletGuardState(params: {
  isConnected: boolean;
  address?: string | null;
  chainId?: number | null;
  isAuthenticated: boolean;
}): WalletGuardEvaluation {
  const connected = Boolean(params.isConnected && params.address);
  const supported = connected && isSupportedChain(params.chainId);

  if (!connected) {
    return {
      isConnected: false,
      isSupportedNetwork: false,
      isAuthenticated: false,
      canExecuteTransactions: false,
      blockReason: "请先连接 EVM 钱包（MetaMask 或兼容钱包）。",
    };
  }

  if (!supported) {
    return {
      isConnected: true,
      isSupportedNetwork: false,
      isAuthenticated: params.isAuthenticated,
      canExecuteTransactions: false,
      blockReason: `当前网络（Chain ID: ${params.chainId ?? "未知"}）不受支持，已禁止生成可执行交易，请切换至 ${ACTIVE_CHAIN_NAME}（${ACTIVE_CHAIN_ID}）。`,
    };
  }

  if (!params.isAuthenticated) {
    return {
      isConnected: true,
      isSupportedNetwork: true,
      isAuthenticated: false,
      canExecuteTransactions: false,
      blockReason: "请先完成钱包 SIWE 身份签名登录以开启独立工作空间。",
    };
  }

  return {
    isConnected: true,
    isSupportedNetwork: true,
    isAuthenticated: true,
    canExecuteTransactions: true,
    blockReason: null,
  };
}
