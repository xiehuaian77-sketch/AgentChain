from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import status

from app.core.errors import AppError


@dataclass(frozen=True)
class ChainConfig:
    chain_id: int
    name: str
    short_name: str
    native_symbol: str
    explorer_url: str
    is_testnet: bool


# Centralized chain registry (no hardcoded volatile third-party RPC URLs)
SUPPORTED_TESTNETS: dict[int, ChainConfig] = {
    84532: ChainConfig(
        chain_id=84532,
        name="Base Sepolia",
        short_name="base-sepolia",
        native_symbol="ETH",
        explorer_url="https://sepolia.basescan.org",
        is_testnet=True,
    ),
}

DEFAULT_TESTNET_CHAIN_ID = 84532


def get_chain_config(chain_id: int) -> ChainConfig:
    chain = SUPPORTED_TESTNETS.get(chain_id)
    if chain is None:
        raise ValueError(
            f"Unsupported or disallowed chain_id={chain_id}. "
            f"MVP only allows configured testnets: {sorted(SUPPORTED_TESTNETS.keys())}"
        )
    return chain


def is_supported_chain(chain_id: int, active_chain_id: int) -> bool:
    return chain_id == active_chain_id and chain_id in SUPPORTED_TESTNETS


def assert_supported_chain(chain_id: int, active_chain_id: int) -> ChainConfig:
    if not is_supported_chain(chain_id, active_chain_id):
        active = get_chain_config(active_chain_id)
        raise AppError(
            code="UNSUPPORTED_CHAIN",
            message=(
                f"当前网络不受支持（chain_id={chain_id}），"
                f"请切换至 {active.name}（{active.chain_id}）。"
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            details={
                "received_chain_id": chain_id,
                "required_chain_id": active.chain_id,
                "required_chain_name": active.name,
            },
        )
    return get_chain_config(chain_id)


def resolve_rpc_url(
    chain_id: int | None,
    active_chain_id: int,
    active_rpc_url: str,
) -> tuple[ChainConfig, str]:
    target_chain_id = active_chain_id if chain_id is None else chain_id
    chain = assert_supported_chain(target_chain_id, active_chain_id)
    rpc_url = active_rpc_url.strip()
    if not rpc_url:
        raise AppError(
            code="RPC_NOT_CONFIGURED",
            message=(
                f"未配置 {chain.name}（{chain.chain_id}）的 RPC 地址，"
                "请在环境变量中设置 ACTIVE_RPC_URL。"
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"chain_id": chain.chain_id, "network_name": chain.name},
        )
    return chain, rpc_url


def describe_rpc_source(chain: ChainConfig, rpc_url: str, method: str) -> str:
    parsed = urlparse(rpc_url)
    host = parsed.hostname or "configured-rpc"
    return f"{chain.name} EVM RPC ({host} · {method})"
