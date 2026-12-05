import { DemoRegistryPanel } from "@/components/transactions/demo-registry-panel";

export default function TransactionsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">智能合约与安全交易</h1>
        <p className="text-sm text-muted-foreground mt-1">
          演示 DemoRegistry 交易草案生成、用户钱包显式确认/拒绝与链上回执全流程追踪
        </p>
      </div>
      <DemoRegistryPanel />
    </div>
  );
}
