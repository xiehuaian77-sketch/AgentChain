# AgentChain 智能合约说明

## 1. MVP 核心合约：`DemoRegistry.sol`

- **源码路径**: `contracts/src/DemoRegistry.sol`
- **测试路径**: `contracts/test/DemoRegistry.t.sol`
- **部署脚本**: `contracts/script/DeployDemoRegistry.s.sol`
- **编译器版本**: `Solidity ^0.8.26`（Foundry `forge 1.10.1`）
- **目标测试网**: Base Sepolia（`chain_id = 84532`）
- **已部署合约地址**: `0xeD751070AbDF02b6Cce845E2228DCd6bbAbc91F3`（Block `68982768`，TX: `0x16c7502f6e5f16f7ba72168799d3355f0602bec6110f6f86faa22330f6865cde`）

### 设计定位
`DemoRegistry` 是一个极简、**完全非托管（Non-Custodial）** 的链上内容哈希存证合约，用于演示 AgentChain「受控固定 ABI 生成交易草案 → 链上 `eth_call` 预演 → 用户钱包人工核对与签名 → 链上回执强一致性核验」的安全闭环。

### 关键安全不变量
1. **只存哈希，不存原始文本**：合约仅接收并存储 `bytes32 noteHash`，用户原始文本永远不写入链上公开状态。
2. **零资金托管**：无任何 `payable` 业务函数，`receive()` 与 `fallback()` 显式 `revert DirectEthRejected()`。
3. **无外部调用（结构性免疫重入）**：`registerNote` 仅写本地 mapping 并发出事件，不调用任何外部合约。
4. **防零值与防覆盖**：`noteHash == bytes32(0)` 回滚 `EmptyNoteHash()`；重复哈希回滚 `NoteAlreadyRegistered(noteHash)`，禁止任何账户篡改他人已登记记录。
5. **固定白名单调用**：后端交易草案生成器仅允许向已配置的 `DEMO_REGISTRY_ADDRESS` 编码 `registerNote(bytes32)` calldata，明确禁止 `approve`、任意合约写入与自定义 calldata。

### 核心接口（ABI）

| 方法 / 事件 | 签名 | 权限与行为 |
| --- | --- | --- |
| `registerNote` | `registerNote(bytes32 noteHash) external` | 登记非零、未注册的 `bytes32` 哈希，归属 `msg.sender` 并记录 `block.timestamp` |
| `getNote` | `getNote(bytes32 noteHash) external view returns (address creator, uint256 createdAt, bool exists)` | 查询哈希对应的创建者、时间戳与存在标记 |
| `isRegistered` | `isRegistered(bytes32 noteHash) external view returns (bool)` | 判断哈希是否已登记 |
| `getCreatorNoteCount` | `getCreatorNoteCount(address creator) external view returns (uint256)` | 查询某地址累计登记数量 |
| `NoteRegistered` | `event NoteRegistered(bytes32 indexed noteHash, address indexed creator, uint256 createdAt)` | 登记成功时发出的索引事件 |

---

## 2. 本地测试与 Base Sepolia 部署命令

### 运行全部 Foundry 测试
```bash
cd contracts
forge build
forge test -vv
```

### 部署至 Base Sepolia（需测试网 ETH，切勿将私钥写入代码或提交 Git）
```bash
cd contracts
# 推荐使用 Foundry keystore（cast wallet import）或仅在当前终端会话导出临时测试网私钥
forge script script/DeployDemoRegistry.s.sol:DeployDemoRegistryScript \
  --rpc-url https://sepolia.base.org \
  --account <your-base-sepolia-keystore> \
  --broadcast \
  --verify
```
部署完成后，将合约地址填入对应环境文件（`.env` / `.env.production`）的 `DEMO_REGISTRY_ADDRESS` 与 `NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS`。

---

## 3. 遗留脚手架合约说明
`contracts/src/AgentActionRegistry.sol` 为 Phase 2 工程初始化阶段创建的脚手架合约（3 项单元测试通过，已有 `nonReentrant` 与 CEI 保护），**未接入 MVP 后端交易草案执行路径**。MVP 唯一授权交互合约为 `DemoRegistry.sol`。
