"""Add Phase 5 agent task tracking columns and Phase 4 blockchain tools seed

Revision ID: 0003_add_agent_task_columns
Revises: 0002_add_user_sessions
Create Date: 2026-12-05 12:48:00
"""
from typing import Sequence, Union
import json
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_add_agent_task_columns"
down_revision: Union[str, None] = "0002_add_user_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("intent", sa.String(64), nullable=True))
    op.add_column(
        "tasks",
        sa.Column(
            "execution_steps",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "tasks",
        sa.Column(
            "tool_calls",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("tasks", sa.Column("result_summary", sa.Text(), nullable=True))

    # Seed Phase 4/5 read-only blockchain adapter tools into tool_registry
    phase5_tools = [
        (
            "get_native_balance",
            "查询原生 ETH 余额",
            "查询指定 EVM 地址在 Base Sepolia 上的原生 ETH 余额与区块快照",
            "chain_read",
            "read_only",
            {"type": "object", "properties": {"address": {"type": "string"}, "chain_id": {"type": "integer"}}, "required": ["address"]},
        ),
        (
            "get_erc20_balance",
            "查询 ERC-20 代币余额",
            "查询指定 EVM 地址持有某个 ERC-20 代币合约的余额、精度与符号",
            "chain_read",
            "read_only",
            {"type": "object", "properties": {"address": {"type": "string"}, "token_address": {"type": "string"}, "chain_id": {"type": "integer"}}, "required": ["address", "token_address"]},
        ),
        (
            "get_block_number",
            "查询最新区块高度",
            "查询 Base Sepolia 当前最新链上区块高度",
            "chain_read",
            "read_only",
            {"type": "object", "properties": {"chain_id": {"type": "integer"}}},
        ),
        (
            "get_transaction",
            "查询链上交易详情",
            "按交易哈希查询 Base Sepolia 交易详情（发送方、接收方、金额、Nonce 等）",
            "chain_read",
            "read_only",
            {"type": "object", "properties": {"tx_hash": {"type": "string"}, "chain_id": {"type": "integer"}}, "required": ["tx_hash"]},
        ),
        (
            "get_transaction_receipt",
            "查询交易回执与状态",
            "按交易哈希查询链上确认状态、区块高度、Gas 消耗与事件日志数量",
            "chain_read",
            "read_only",
            {"type": "object", "properties": {"tx_hash": {"type": "string"}, "chain_id": {"type": "integer"}}, "required": ["tx_hash"]},
        ),
        (
            "validate_wallet_address",
            "校验 EVM 钱包地址",
            "验证 EVM 钱包地址格式与 EIP-55 校验和",
            "utility",
            "read_only",
            {"type": "object", "properties": {"address": {"type": "string"}}, "required": ["address"]},
        ),
    ]
    conn = op.get_bind()
    for name, display_name, desc, cat, risk, schema in phase5_tools:
        conn.execute(
            sa.text(
                """
                INSERT INTO tool_registry (id, name, display_name, description, category, risk_level, input_schema, is_enabled, is_builtin, version)
                VALUES (:id, :name, :display_name, :description, :category, :risk_level, CAST(:input_schema AS jsonb), true, true, '1.0.0')
                ON CONFLICT (name) DO NOTHING
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "name": name,
                "display_name": display_name,
                "description": desc,
                "category": cat,
                "risk_level": risk,
                "input_schema": json.dumps(schema),
            },
        )


def downgrade() -> None:
    op.drop_column("tasks", "result_summary")
    op.drop_column("tasks", "tool_calls")
    op.drop_column("tasks", "execution_steps")
    op.drop_column("tasks", "intent")
