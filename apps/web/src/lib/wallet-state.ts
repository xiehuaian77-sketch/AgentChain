import { isSupportedChain } from "@/lib/chains";

export type AccountTransition = "unchanged" | "connected" | "disconnected" | "switched";

export function detectAccountChange(
  previousAddress: string | null | undefined,
  currentAddress: string | null | undefined
): AccountTransition {
  const prev = previousAddress?.toLowerCase() || null;
  const curr = currentAddress?.toLowerCase() || null;

  if (prev === curr) return "unchanged";
  if (!prev && curr) return "connected";
  if (prev && !curr) return "disconnected";
  return "switched";
}

export interface NetworkTransition {
  changed: boolean;
  fromChainId: number | null;
  toChainId: number | null;
  isSupported: boolean;
}

export function detectNetworkChange(
  previousChainId: number | null | undefined,
  currentChainId: number | null | undefined
): NetworkTransition {
  const prev = typeof previousChainId === "number" ? previousChainId : null;
  const curr = typeof currentChainId === "number" ? currentChainId : null;
  return {
    changed: prev !== curr,
    fromChainId: prev,
    toChainId: curr,
    isSupported: isSupportedChain(curr),
  };
}

const SENSITIVE_KEY_PREFIXES = ["agentchain_", "siwe_", "wagmi.recentConnectorId"];

export interface StorageLike {
  length: number;
  key(index: number): string | null;
  removeItem(key: string): void;
}

export function clearStorageByPrefixes(storage: StorageLike | null | undefined): string[] {
  if (!storage) return [];
  const keysToRemove: string[] = [];
  for (let i = 0; i < storage.length; i += 1) {
    const k = storage.key(i);
    if (k && SENSITIVE_KEY_PREFIXES.some((prefix) => k.startsWith(prefix))) {
      keysToRemove.push(k);
    }
  }
  for (const k of keysToRemove) {
    storage.removeItem(k);
  }
  return keysToRemove;
}

export function clearFrontendSensitiveState(): void {
  if (typeof window === "undefined") return;
  try {
    clearStorageByPrefixes(window.sessionStorage);
    clearStorageByPrefixes(window.localStorage);
  } catch {
    // Ignore restricted storage environments
  }
}
