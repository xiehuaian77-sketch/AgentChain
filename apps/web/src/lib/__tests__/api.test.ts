import { describe, expect, it } from "vitest";

import { ACTIVE_CHAIN_ID, ACTIVE_CHAIN_NAME, getApiBaseUrl } from "@/lib/api";
import { getConfiguredRpcUrl } from "@/lib/chains";
import { shortenAddress } from "@/lib/utils";

describe("frontend api & centralized Base Sepolia config", () => {
  it("defaults active chain to Base Sepolia (84532)", () => {
    expect(ACTIVE_CHAIN_ID).toBe(84532);
    expect(ACTIVE_CHAIN_NAME).toBe("Base Sepolia");
  });

  it("does not hardcode volatile RPC URLs when NEXT_PUBLIC_RPC_URL is unset", () => {
    expect(getConfiguredRpcUrl()).toBeUndefined();
  });

  it("normalizes default backend API base URL without trailing slash", () => {
    expect(getApiBaseUrl()).toBe("http://localhost:8000");
  });

  it("shortens EVM addresses safely", () => {
    expect(shortenAddress("0x1234567890abcdef1234567890abcdef12345678")).toBe("0x1234...5678");
  });
});
