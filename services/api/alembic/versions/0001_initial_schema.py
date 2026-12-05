"""Initial schema for AgentChain (11 core tables + built-in tool registry seed)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05 05:40:00
"""
from typing import Sequence, Union
import json
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("wallet_address", sa.String(42), nullable=False, unique=True),
        sa.Column("ens_name", sa.String(128), nullable=True),
        sa.Column("display_name", sa.String(64), nullable=True),
        sa.Column("nonce", sa.String(64), nullable=True),
        sa.Column("nonce_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "user_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("preferred_model", sa.String(64), nullable=False, server_default="qwen-plus"),
        sa.Column("max_tx_value_eth", sa.Numeric(36, 18), nullable=False, server_default="0.1"),
        sa.Column("require_simulation", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("auto_refresh_tx", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("language", sa.String(16), nullable=False, server_default="zh-CN"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "chat_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(120), nullable=False, server_default="新对话"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chat_sessions_user_updated", "chat_sessions", ["user_id", "updated_at"])

    op.create_table(
        "tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("user_intent", sa.Text(), nullable=False),
        sa.Column("plan_json", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tasks_user_created", "tasks", ["user_id", "created_at"])
    op.create_index("ix_tasks_user_status", "tasks", ["user_id", "status"])

    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chat_messages_session_created", "chat_messages", ["session_id", "created_at"])
    op.create_index("ix_chat_messages_task_id", "chat_messages", ["task_id"])

    op.create_table(
        "tool_registry",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("risk_level", sa.String(16), nullable=False),
        sa.Column("input_schema", postgresql.JSONB(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("version", sa.String(32), nullable=False, server_default="1.0.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "tool_invocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(64), sa.ForeignKey("tool_registry.name"), nullable=False),
        sa.Column("input_args", postgresql.JSONB(), nullable=False),
        sa.Column("output_data", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tool_invocations_task_created", "tool_invocations", ["task_id", "created_at"])
    op.create_index("ix_tool_invocations_tool_name", "tool_invocations", ["tool_name"])

    op.create_table(
        "contract_registry",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("address", sa.String(42), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("abi_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "allowed_write_functions",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("chain_id", "address", name="ux_contract_registry_chain_addr"),
    )

    op.create_table(
        "tx_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("from_address", sa.String(42), nullable=False),
        sa.Column("to_address", sa.String(42), nullable=False),
        sa.Column("value_wei", sa.Numeric(78, 0), nullable=False, server_default="0"),
        sa.Column("data_hex", sa.Text(), nullable=False, server_default="0x"),
        sa.Column("gas_limit", sa.BigInteger(), nullable=True),
        sa.Column("max_fee_per_gas_wei", sa.Numeric(78, 0), nullable=True),
        sa.Column("max_priority_fee_per_gas_wei", sa.Numeric(78, 0), nullable=True),
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contract_registry.id"),
            nullable=True,
        ),
        sa.Column("function_name", sa.String(128), nullable=True),
        sa.Column("decoded_args", postgresql.JSONB(), nullable=True),
        sa.Column("human_summary", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(16), nullable=False, server_default="low"),
        sa.Column(
            "risk_warnings",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("simulation_passed", sa.Boolean(), nullable=True),
        sa.Column("simulation_result", postgresql.JSONB(), nullable=True),
        sa.Column("draft_hash", sa.String(66), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="drafted"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tx_drafts_user_status", "tx_drafts", ["user_id", "status", "created_at"])
    op.create_index("ix_tx_drafts_task_id", "tx_drafts", ["task_id"])

    op.create_table(
        "transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "draft_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tx_drafts.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("tx_hash", sa.String(66), nullable=False, unique=True),
        sa.Column("from_address", sa.String(42), nullable=False),
        sa.Column("to_address", sa.String(42), nullable=False),
        sa.Column("value_wei", sa.Numeric(78, 0), nullable=False),
        sa.Column("nonce", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="submitted"),
        sa.Column("block_number", sa.BigInteger(), nullable=True),
        sa.Column("block_hash", sa.String(66), nullable=True),
        sa.Column("gas_used", sa.BigInteger(), nullable=True),
        sa.Column("effective_gas_price_wei", sa.Numeric(78, 0), nullable=True),
        sa.Column("receipt_json", postgresql.JSONB(), nullable=True),
        sa.Column("revert_reason", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_transactions_user_created", "transactions", ["user_id", "created_at"])
    op.create_index("ix_transactions_status", "transactions", ["status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_logs_user_created", "audit_logs", ["user_id", "created_at"])
    op.create_index("ix_audit_logs_action_created", "audit_logs", ["action", "created_at"])

    # Seed 7 built-in controlled tools matching docs/agent-workflow.md
    builtin_tools = [
        ("get_network_status", "网络状态查询", "查询当前锁定 Sepolia 测试网区块高度、Base Fee 与 RPC 健康状态", "chain_read", "read_only", {"type": "object", "properties": {}}),
        ("get_eth_balance", "地址余额查询", "查询指定 EVM 地址在 Sepolia 上的 ETH 余额与账户类型", "chain_read", "read_only", {"type": "object", "properties": {"address": {"type": "string"}}, "required": ["address"]}),
        ("get_transaction_detail", "交易详情查询", "按交易哈希查询 Sepolia 链上交易基础信息", "chain_read", "read_only", {"type": "object", "properties": {"tx_hash": {"type": "string"}}, "required": ["tx_hash"]}),
        ("get_transaction_receipt", "交易回执查询", "按交易哈希查询链上确认状态、Gas 消耗与事件数量", "chain_read", "read_only", {"type": "object", "properties": {"tx_hash": {"type": "string"}}, "required": ["tx_hash"]}),
        ("read_contract_function", "白名单合约只读调用", "执行白名单合约只读视图函数（eth_call）", "contract_read", "read_only", {"type": "object", "properties": {"contract_address": {"type": "string"}, "function_name": {"type": "string"}, "args": {"type": "object"}}, "required": ["contract_address", "function_name"]}),
        ("build_eth_transfer_draft", "构建 ETH 转账草案", "生成未签名 EIP-1559 原生 ETH 转账草案（须用户钱包确认）", "tx_draft", "draft_write", {"type": "object", "properties": {"to_address": {"type": "string"}, "amount_eth": {"type": "string"}, "reason": {"type": "string"}}, "required": ["to_address", "amount_eth"]}),
        ("build_contract_call_draft", "构建合约调用草案", "针对白名单合约允许写函数生成未签名交易草案（须用户钱包确认）", "tx_draft", "draft_write", {"type": "object", "properties": {"contract_address": {"type": "string"}, "function_name": {"type": "string"}, "args": {"type": "object"}, "value_eth": {"type": "string"}}, "required": ["contract_address", "function_name"]}),
    ]
    conn = op.get_bind()
    for name, display_name, desc, cat, risk, schema in builtin_tools:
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
    op.drop_table("audit_logs")
    op.drop_table("transactions")
    op.drop_table("tx_drafts")
    op.drop_table("contract_registry")
    op.drop_table("tool_invocations")
    op.drop_table("tool_registry")
    op.drop_table("chat_messages")
    op.drop_table("tasks")
    op.drop_table("chat_sessions")
    op.drop_table("user_settings")
    op.drop_table("users")
