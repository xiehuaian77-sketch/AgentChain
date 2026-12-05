import { describe, expect, it } from "vitest";

import {
  ACTIVE_CHAIN_ID,
  evaluateWalletGuardState,
  getChainDisplayName,
  isSupportedChain,
} from "@/lib/chains";
import {
  clearStorageByPrefixes,
  detectAccountChange,
  detectNetworkChange,
  type StorageLike,
} from "@/lib/wallet-state";

function createMemoryStorage(initial: Record<string, string>): StorageLike & {
  snapshot: () => Record<string, string>;
} {
  const map = new Map<string, string>(Object.entries(initial));
  return {
    get length() {
      return map.size;
    },
    key(index: number) {
      return Array.from(map.keys())[index] ?? null;
    },
    removeItem(key: string) {
      map.delete(key);
    },
    snapshot() {
      return Object.fromEntries(map.entries());
    },
  };
}

describe("Phase 3 wallet connection, account/network transitions & guard checks", () => {
  const walletA = "0x1111111111111111111111111111111111111111";
  const walletB = "0x2222222222222222222222222222222222222222";

  it("Test 1: normal wallet connect on Base Sepolia + SIWE auth unlocks execution", () => {
    expect(detectAccountChange(null, walletA)).toBe("connected");
    const guard = evaluateWalletGuardState({
      isConnected: true,
      address: walletA,
      chainId: ACTIVE_CHAIN_ID,
      isAuthenticated: true,
    });
    expect(guard.isConnected).toBe(true);
    expect(guard.isSupportedNetwork).toBe(true);
    expect(guard.isAuthenticated).toBe(true);
    expect(guard.canExecuteTransactions).toBe(true);
    expect(guard.blockReason).toBeNull();
  });

  it("Test 2: wallet disconnect detects disconnection and clears sensitive frontend keys", () => {
    expect(detectAccountChange(walletA, null)).toBe("disconnected");

    const storage = createMemoryStorage({
      agentchain_last_session: "sess-123",
      siwe_nonce_cache: "nonce-xyz",
      "wagmi.recentConnectorId": "metaMask",
      theme_preference: "dark",
    });

    const removed = clearStorageByPrefixes(storage);
    expect(removed).toContain("agentchain_last_session");
    expect(removed).toContain("siwe_nonce_cache");
    expect(removed).toContain("wagmi.recentConnectorId");
    expect(storage.snapshot()).toEqual({ theme_preference: "dark" });
  });

  it("Test 3: account switch detects switched accounts (case-insensitive)", () => {
    expect(detectAccountChange(walletA, walletA.toUpperCase())).toBe("unchanged");
    expect(detectAccountChange(walletA, walletB)).toBe("switched");
  });

  it("Test 4: network switch to Base Sepolia (84532) reports supported transition", () => {
    const toSupported = detectNetworkChange(1, 84532);
    expect(toSupported).toEqual({
      changed: true,
      fromChainId: 1,
      toChainId: 84532,
      isSupported: true,
    });
    expect(isSupportedChain(84532)).toBe(true);
    expect(getChainDisplayName(84532)).toBe("Base Sepolia");
  });

  it("Test 5: unsupported networks (Mainnet 1, Base Mainnet 8453, Sepolia 11155111) block execution", () => {
    for (const badChain of [1, 8453, 11155111]) {
      const transition = detectNetworkChange(84532, badChain);
      expect(transition.changed).toBe(true);
      expect(transition.isSupported).toBe(false);

      const guard = evaluateWalletGuardState({
        isConnected: true,
        address: walletA,
        chainId: badChain,
        isAuthenticated: true,
      });
      expect(guard.isSupportedNetwork).toBe(false);
      expect(guard.canExecuteTransactions).toBe(false);
      expect(guard.blockReason).toContain("Base Sepolia");
      expect(guard.blockReason).toContain("84532");
    }
  });

  it("Test 6: disconnected wallet state blocks execution and provides clear guidance", () => {
    const guard = evaluateWalletGuardState({
      isConnected: false,
      address: undefined,
      chainId: undefined,
      isAuthenticated: false,
    });
    expect(guard.isConnected).toBe(false);
    expect(guard.isSupportedNetwork).toBe(false);
    expect(guard.isAuthenticated).toBe(false);
    expect(guard.canExecuteTransactions).toBe(false);
    expect(guard.blockReason).toContain("连接 EVM 钱包");
  });
});
