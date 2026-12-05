from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.blockchain.adapter import BlockchainAdapter
from app.core.responses import ok

router = APIRouter(prefix="/blockchain", tags=["blockchain"])


def get_blockchain_adapter() -> BlockchainAdapter:
    return BlockchainAdapter()


AdapterDep = Annotated[BlockchainAdapter, Depends(get_blockchain_adapter)]


@router.get("/health")
def blockchain_health(
    adapter: AdapterDep,
    chain_id: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    result = adapter.check_health(chain_id=chain_id)
    return ok(result.model_dump())


@router.get("/block-number")
def blockchain_block_number(
    adapter: AdapterDep,
    chain_id: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    result = adapter.get_block_number(chain_id=chain_id)
    return ok(result.model_dump())


@router.get("/balance/{address}")
def blockchain_balance(
    address: str,
    adapter: AdapterDep,
    chain_id: int | None = Query(default=None, ge=1),
    token_address: str | None = Query(
        default=None,
        description="Optional ERC-20 token contract address (0x...); omit for native ETH balance.",
    ),
) -> dict[str, Any]:
    if token_address is not None and token_address.strip():
        erc20_result = adapter.get_erc20_balance(
            address=address,
            token_address=token_address,
            chain_id=chain_id,
        )
        return ok(erc20_result.model_dump())

    native_result = adapter.get_native_balance(address=address, chain_id=chain_id)
    return ok(native_result.model_dump())


@router.get("/balance/{address}/erc20/{token_address}")
def blockchain_erc20_balance(
    address: str,
    token_address: str,
    adapter: AdapterDep,
    chain_id: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    result = adapter.get_erc20_balance(
        address=address,
        token_address=token_address,
        chain_id=chain_id,
    )
    return ok(result.model_dump())


@router.get("/transaction/{tx_hash}")
def blockchain_transaction(
    tx_hash: str,
    adapter: AdapterDep,
    chain_id: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    result = adapter.lookup_transaction(tx_hash=tx_hash, chain_id=chain_id)
    return ok(result.model_dump())
