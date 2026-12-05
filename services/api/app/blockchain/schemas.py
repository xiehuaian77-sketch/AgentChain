from typing import Literal

from pydantic import BaseModel


class AddressValidationResult(BaseModel):
    is_valid: bool
    input_address: str
    normalized_address: str | None = None
    checksum_address: str | None = None
    is_zero_address: bool = False
    error: str | None = None


class BlockchainHealthResult(BaseModel):
    status: Literal["ok", "degraded"]
    chain_id: int
    network_name: str
    latest_block_number: int | None = None
    latency_ms: float | None = None
    source: str
    queried_at: str
    error: str | None = None


class BlockNumberResult(BaseModel):
    chain_id: int
    network_name: str
    block_number: int
    block_number_hex: str
    source: str
    queried_at: str


class NativeBalanceResult(BaseModel):
    asset_type: Literal["native"] = "native"
    chain_id: int
    network_name: str
    address: str
    checksum_address: str
    symbol: str
    decimals: int = 18
    balance_wei: str
    balance_eth: str
    block_number: int
    source: str
    queried_at: str


class Erc20BalanceResult(BaseModel):
    asset_type: Literal["erc20"] = "erc20"
    chain_id: int
    network_name: str
    address: str
    checksum_address: str
    token_address: str
    token_checksum_address: str
    symbol: str
    decimals: int
    raw_balance: str
    formatted_balance: str
    block_number: int
    source: str
    queried_at: str


class TransactionDetail(BaseModel):
    tx_hash: str
    from_address: str | None = None
    to_address: str | None = None
    value_wei: str
    value_eth: str
    nonce: int
    gas: int
    gas_price_wei: str | None = None
    max_fee_per_gas_wei: str | None = None
    max_priority_fee_per_gas_wei: str | None = None
    block_number: int | None = None
    block_hash: str | None = None
    transaction_index: int | None = None
    input_hex: str = "0x"
    input_data_bytes: int = 0


class TransactionReceiptDetail(BaseModel):
    tx_hash: str
    status: Literal["confirmed", "reverted", "unknown"]
    status_code: int | None = None
    block_number: int
    block_hash: str
    gas_used: int
    effective_gas_price_wei: str | None = None
    cumulative_gas_used: int | None = None
    contract_address: str | None = None
    logs_count: int


class TransactionLookupResult(BaseModel):
    chain_id: int
    network_name: str
    tx_hash: str
    found: bool
    status: Literal["confirmed", "reverted", "pending", "not_found"]
    explorer_url: str
    transaction: TransactionDetail | None = None
    receipt: TransactionReceiptDetail | None = None
    source: str
    queried_at: str
