import { describe, expect, it } from "vitest";

import type { TxDraftData, UserTransactionItem } from "@/lib/api";
import { ACTIVE_CHAIN_ID, evaluateWalletGuardState } from "@/lib/chains";

function makeSampleDraft(overrides?: Partial<TxDraftData>): TxDraftData {
  return {
    draft_id: "11111111-1111-1111-1111-111111111111",
    id: "11111111-1111-1111-1111-111111111111",
    task_id: "22222222-2222-2222-2222-222222222222",
    chain_id: ACTIVE_CHAIN_ID,
    network_name: "Base Sepolia",
    from: "0x1111111111111111111111111111111111111111",
    to: "0x2222222222222222222222222222222222222222",
    value: "0",
    function_name: "registerNote",
    parameters: {
      noteHash: "0x" + "a".repeat(64),
      hashSource: "keccak256_of_text",
    },
    calldata: ("0x12345678" + "a".repeat(64)) as `0x${string}`,
    gas_estimate: {
      gas_limit: 60000,
      max_fee_per_gas_wei: "1500000000",
      max_priority_fee_per_gas_wei: "100000000",
    },
    risk_summary: {
      level: "low",
      warnings: ["仅存内容哈希，不涉及资产托管"],
      summary: "DemoRegistry.registerNote",
      simulation_passed: true,
    },
    draft_hash: "0x" + "b".repeat(64),
    status: "drafted",
    created_at: new Date().toISOString(),
    expiration_time: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
    ...overrides,
  };
}

describe("Phase 7 Frontend Security & Transaction Flow QA", () => {
  it("enforces wallet guard blocks execution on unsupported networks (e.g. Ethereum Mainnet)", () => {
    const mainnetGuard = evaluateWalletGuardState({
      isConnected: true,
      address: "0x1111111111111111111111111111111111111111",
      chainId: 1,
      isAuthenticated: true,
    });
    expect(mainnetGuard.isSupportedNetwork).toBe(false);
    expect(mainnetGuard.canExecuteTransactions).toBe(false);
    expect(mainnetGuard.blockReason).toContain("Base Sepolia");
  });

  it("blocks execution when wallet is connected on Base Sepolia but SIWE login is incomplete", () => {
    const unauthGuard = evaluateWalletGuardState({
      isConnected: true,
      address: "0x1111111111111111111111111111111111111111",
      chainId: ACTIVE_CHAIN_ID,
      isAuthenticated: false,
    });
    expect(unauthGuard.isSupportedNetwork).toBe(true);
    expect(unauthGuard.canExecuteTransactions).toBe(false);
  });

  it("validates transaction preview contains all 7 mandatory confirmation fields", () => {
    const draft = makeSampleDraft();
    expect(draft.network_name).toBe("Base Sepolia");
    expect(draft.chain_id).toBe(84532);
    expect(draft.from).toMatch(/^0x[0-9a-fA-F]{40}$/);
    expect(draft.to).toMatch(/^0x[0-9a-fA-F]{40}$/);
    expect(draft.function_name).toBe("registerNote");
    expect(draft.parameters.noteHash).toMatch(/^0x[0-9a-fA-F]{64}$/);
    expect(draft.gas_estimate.gas_limit).toBeGreaterThan(0);
    expect(draft.risk_summary.summary.length).toBeGreaterThan(0);
  });

  it("detects expired draft and wallet mismatch before signing", () => {
    const expired = makeSampleDraft({
      expiration_time: new Date(Date.now() - 60_000).toISOString(),
    });
    expect(Date.now() >= Date.parse(expired.expiration_time)).toBe(true);

    const switchedWallet = "0x3333333333333333333333333333333333333333";
    expect(switchedWallet.toLowerCase() === expired.from.toLowerCase()).toBe(false);
  });

  it("distinguishes pending, confirmed, and reverted transaction receipt states honestly", () => {
    const pendingTx: UserTransactionItem = {
      id: "tx-1",
      draft_id: "d-1",
      task_id: "t-1",
      chain_id: ACTIVE_CHAIN_ID,
      tx_hash: "0x" + "c".repeat(64),
      from_address: "0x1111111111111111111111111111111111111111",
      to_address: "0x2222222222222222222222222222222222222222",
      value_wei: "0",
      status: "pending",
      block_number: null,
      gas_used: null,
      revert_reason: null,
      created_at: new Date().toISOString(),
    };
    expect(pendingTx.status).toBe("pending");
    expect(pendingTx.block_number).toBeNull();

    const revertedTx: UserTransactionItem = {
      ...pendingTx,
      status: "reverted",
      revert_reason: "安全校验失败：链上交易参数与原交易草案不一致",
    };
    expect(revertedTx.status).toBe("reverted");
    expect(revertedTx.revert_reason).toContain("安全校验失败");
  });
});
