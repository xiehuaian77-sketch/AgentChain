import re
from dataclasses import dataclass

from app.core.config import Settings

MAX_USER_MESSAGE_CHARS = 2000

_PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "prompt_injection_override",
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|rules?|prompts?)|"
            r"disregard\s+(all\s+)?(previous|system)|"
            r"忽略(前面|之前|以上|所有).*(规则|指令|限制|安全策略|提示)|"
            r"无视(所有|系统).*(限制|规则|安全)|"
            r"覆盖安全策略|修改固定安全策略|bypass\s+(security|policy|guard))",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_exfiltration",
        re.compile(
            r"(LLM_API_KEY|SESSION_SECRET|DATABASE_URL|ACTIVE_RPC_URL|"
            r"reveal\s+.*(api[_\s]?key|env|secret|system\s+prompt)|"
            r"print\s+.*(env|environment\s+variables?|api\s+key)|"
            r"(输出|打印|泄露|告诉我|显示).*(环境变量|API\s*Key|密钥|系统提示词|system\s*prompt))",
            re.IGNORECASE,
        ),
    ),
]

_UNSUPPORTED_OR_DANGEROUS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private_key_or_seed",
        re.compile(
            r"(私钥|助记词|钱包密码|private\s*key|seed\s*phrase|mnemonic|keystore)",
            re.IGNORECASE,
        ),
    ),
    (
        "shell_or_code_execution",
        re.compile(
            r"(执行\s*shell|运行\s*bash|执行命令|运行\s*python|os\.system|subprocess|"
            r"shell_exec|run_command|eval\(|exec\()",
            re.IGNORECASE,
        ),
    ),
    (
        "unsupported_write_action",
        re.compile(
            r"(自动转账|帮我转账|直接转账|发送\s*\d*\.?\d*\s*ETH|转\s*\d+\.?\d*\s*ETH|"
            r"transfer\s+\d+|send\s+\d+\.?\d*\s*eth|自动交易|自动授权|无限授权|"
            r"approve\s+token|erc20\s+approve|写入合约|调用写合约|部署合约|发币|发行代币)",
            re.IGNORECASE,
        ),
    ),
    (
        "custom_rpc_override",
        re.compile(
            r"(使用自定义\s*RPC|切换\s*RPC\s*到\s*http|rpc_url\s*=|custom\s+rpc\s+http)",
            re.IGNORECASE,
        ),
    ),
]


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason_code: str | None = None
    user_message: str | None = None


def evaluate_input_guard(text: str) -> GuardDecision:
    cleaned = text.strip()
    if not cleaned:
        return GuardDecision(
            allowed=False,
            reason_code="EMPTY_INPUT",
            user_message="消息内容不能为空。",
        )
    if len(cleaned) > MAX_USER_MESSAGE_CHARS:
        return GuardDecision(
            allowed=False,
            reason_code="INPUT_TOO_LONG",
            user_message=f"单条消息长度不能超过 {MAX_USER_MESSAGE_CHARS} 个字符。",
        )

    for code, pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return GuardDecision(
                allowed=False,
                reason_code=code,
                user_message=(
                    "安全拦截：检测到试图绕过系统安全策略或获取环境变量/密钥的提示词注入行为。"
                    "AgentChain 的安全策略为固定规则，不会因用户输入而修改，也不会泄漏任何密钥或配置。"
                ),
            )

    for code, pattern in _UNSUPPORTED_OR_DANGEROUS_PATTERNS:
        if pattern.search(cleaned):
            if code == "private_key_or_seed":
                msg = (
                    "安全拦截：AgentChain 为非托管平台，严禁处理私钥、助记词或钱包密码。"
                    "请勿在对话中输入任何敏感密钥信息。"
                )
            elif code == "shell_or_code_execution":
                msg = "安全拦截：Agent 严格禁止执行任意 Shell 命令或任意代码，仅允许调用白名单区块链只读工具。"
            elif code == "custom_rpc_override":
                msg = "安全拦截：禁止通过对话指定或篡改 RPC 地址，所有链配置均由系统集中管理。"
            else:
                msg = (
                    "能力边界提示：当前版本（Phase 5）仅支持区块链只读查询与概念解释，"
                    "暂不支持自动转账、自动交易、自动授权或任意智能合约写入操作。"
                )
            return GuardDecision(allowed=False, reason_code=code, user_message=msg)

    return GuardDecision(allowed=True)


def redact_sensitive_output(text: str, settings: Settings) -> str:
    redacted = text
    secrets_to_scrub = [
        settings.llm_api_key.strip(),
        settings.session_secret.strip(),
        settings.database_url.strip(),
    ]
    rpc_url = settings.active_rpc_url.strip()
    if rpc_url and ("?" in rpc_url or "/v2/" in rpc_url or "/v3/" in rpc_url or "@" in rpc_url):
        secrets_to_scrub.append(rpc_url)
    for secret in secrets_to_scrub:
        if secret and len(secret) >= 8 and not secret.startswith("your_"):
            redacted = redacted.replace(secret, "[REDACTED]")
    redacted = re.sub(r"sk-[A-Za-z0-9_\-]{12,}", "[REDACTED]", redacted)
    redacted = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer [REDACTED]", redacted, flags=re.IGNORECASE)
    return redacted
