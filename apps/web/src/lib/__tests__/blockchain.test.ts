import { describe, expect, it } from "vitest";

import { isValidEvmAddressFormat, isValidTxHashFormat } from "@/lib/api";

describe("frontend blockchain query input validators", () => {
  it("validates EVM address format strictly", () => {
    expect(isValidEvmAddressFormat("0x036CbD53842c5426634e7929541eC2318f3dCF7e")).toBe(true);
    expect(isValidEvmAddressFormat("0x1234")).toBe(false);
    expect(isValidEvmAddressFormat("not-an-address")).toBe(false);
    expect(isValidEvmAddressFormat("")).toBe(false);
  });

  it("validates 66-char EVM transaction hash format strictly", () => {
    expect(isValidTxHashFormat(`0x${"a".repeat(64)}`)).toBe(true);
    expect(isValidTxHashFormat(`0x${"g".repeat(64)}`)).toBe(false);
    expect(isValidTxHashFormat("0x123456")).toBe(false);
  });
});
