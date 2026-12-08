# DemoRegistry Base Sepolia 部署与回滚操作手册

- **合约文件**：[DemoRegistry.sol](../contracts/src/DemoRegistry.sol)
- **部署脚本**：[DeployDemoRegistry.s.sol](../contracts/script/DeployDemoRegistry.s.sol)（`DeployDemoRegistryScript`，内置 `block.chainid == 84532` 强校验）
- **目标网络**：Base Sepolia Testnet（`chain_id = 84532`，RPC: `https://sepolia.base.org`）
- **构造函数参数**：无（零参数、`ownerless`、完全非托管，部署后无需额外初始化交易）

---

## 0. 已验证正式测试网部署记录

| 字段 | 值 |
| --- | --- |
| **Network** | Base Sepolia |
| **Chain ID** | `84532` |
| **Contract** | `0xeD751070AbDF02b6Cce845E2228DCd6bbAbc91F3` |
| **Deployment TX** | `0x16c7502f6e5f16f7ba72168799d3355f0602bec6110f6f86faa22330f6865cde` |
| **Block** | `68982768` |
| **Explorer** | https://sepolia.basescan.org/address/0xeD751070AbDF02b6Cce845E2228DCd6bbAbc91F3 |

### 环境变量配置说明（后端 & 前端必须保持一致）
- **后端（`.env` / Render）**：`DEMO_REGISTRY_ADDRESS=0xeD751070AbDF02b6Cce845E2228DCd6bbAbc91F3`
- **前端（`.env` / Vercel）**：`NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS=0xeD751070AbDF02b6Cce845E2228DCd6bbAbc91F3`
- 说明：公开链上合约地址非敏感密钥，但**切勿**将 `.env`、部署私钥、助记词或 `LLM_API_KEY` 提交至 Git 仓库。

---

## 1. 部署前安全检查

1. 确认仅使用 **Base Sepolia 测试网专用钱包**（仅含少量测试 ETH，禁止使用主网资金钱包）。
2. 推荐使用 Foundry Keystore 加密存储私钥（避免明文出现在环境变量或 shell 历史中）：
   ```bash
   cast wallet import base-sepolia-deployer --interactive
   ```
3. 检查部署钱包测试网 ETH 余额（建议 `>= 0.0005 ETH`）：
   ```bash
   cast balance <DEPLOYER_ADDRESS> --rpc-url https://sepolia.base.org --ether
   ```
4. 先执行干跑模拟（不加 `--broadcast`）：
   ```bash
   cd contracts
   forge script script/DeployDemoRegistry.s.sol:DeployDemoRegistryScript \
     --rpc-url https://sepolia.base.org
   ```

---

## 2. 正式广播部署命令（需人工确认后执行）

```bash
cd contracts
forge script script/DeployDemoRegistry.s.sol:DeployDemoRegistryScript \
  --rpc-url https://sepolia.base.org \
  --account base-sepolia-deployer \
  --broadcast
```
> 若需同步在 BaseScan 开源验证合约，可附加 `--verify --etherscan-api-key $BASESCAN_API_KEY`（勿将 Key 写入代码）。

---

## 3. 部署后验证命令

将脚本输出的 `Contract Address` 记为 `<DEMO_REGISTRY_ADDRESS>`：

```bash
# 1. 验证链上存在合约字节码（非 EOA）
cast code <DEMO_REGISTRY_ADDRESS> --rpc-url https://sepolia.base.org

# 2. 验证只读视图调用正常（未注册哈希应返回 false）
cast call <DEMO_REGISTRY_ADDRESS> "isRegistered(bytes32)(bool)" \
  0x1111111111111111111111111111111111111111111111111111111111111111 \
  --rpc-url https://sepolia.base.org

# 3. 验证后端健康与合约信息接口
# 在 .env / Render / Vercel 填入 DEMO_REGISTRY_ADDRESS 与 NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS 后：
curl -fsS http://127.0.0.1:8000/api/v1/contracts/demo-registry
```

---

## 4. 部署回滚与故障处理

- **不可变合约说明**：`DemoRegistry` 无管理员权限、无资金托管、无升级代理。若部署后发现配置错误或需废弃旧地址：
  1. 在后端与前端环境变量中清空 `DEMO_REGISTRY_ADDRESS` / `NEXT_PUBLIC_DEMO_REGISTRY_ADDRESS`（或替换为新部署的合约地址）并重启/重新部署服务即可立即切断流量。
  2. 原合约地址不持有任何 ETH 或资产，无资金滞留风险。
- **常见故障处理**：
  - `UnsupportedChainId(actual, 84532)`：RPC URL 非 Base Sepolia，已安全拦截，核对 `--rpc-url`。
  - `insufficient funds for gas * price + value`：测试网 ETH 余额不足，请通过 Base Sepolia Faucet 领水后重试。
  - RPC 超时或 429：更换备选 Base Sepolia RPC 或稍后重试（`--slow`）。
