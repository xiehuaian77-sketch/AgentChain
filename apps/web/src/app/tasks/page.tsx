"use client";

import { useQuery } from "@tanstack/react-query";
import { History, KeyRound, Lock, RefreshCw } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchTasks } from "@/lib/api";

const STATUS_FILTERS = [
  { key: "all", label: "全部" },
  { key: "running", label: "执行中" },
  { key: "succeeded", label: "已成功" },
  { key: "failed", label: "已失败" },
  { key: "rejected", label: "已拦截" },
  { key: "cancelled", label: "已停止" },
];

export default function TasksPage() {
  const { walletAddress, guard, authStatus, signInWithWallet } = useAuth();
  const [statusFilter, setStatusFilter] = useState("all");

  const tasksQuery = useQuery({
    queryKey: ["tasks", walletAddress, statusFilter],
    queryFn: () => fetchTasks(statusFilter),
    enabled: guard.isAuthenticated,
  });

  const items = tasksQuery.data?.data.items ?? [];
  const total = tasksQuery.data?.data.total ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">任务历史</h1>
          <p className="text-sm text-muted-foreground mt-1">
            完整追踪当前钱包用户的 Agent 意图、LangGraph 执行步骤、工具调用与最终摘要
          </p>
        </div>
        {guard.isAuthenticated && (
          <Button
            variant="outline"
            size="sm"
            disabled={tasksQuery.isFetching}
            onClick={() => tasksQuery.refetch()}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${tasksQuery.isFetching ? "animate-spin" : ""}`} />
            刷新列表
          </Button>
        )}
      </div>

      {!guard.isAuthenticated ? (
        <Card>
          <CardContent className="p-8 text-center space-y-4">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-sky-500/30 bg-sky-500/10">
              <Lock className="h-5 w-5 text-sky-400" />
            </div>
            <div>
              <h2 className="text-base font-semibold">需要身份验证才能查看任务历史</h2>
              <p className="text-sm text-muted-foreground mt-1.5">
                {guard.blockReason || "请先连接钱包并完成 SIWE 签名登录。"}
              </p>
            </div>
            {guard.isConnected && guard.isSupportedNetwork && (
              <Button disabled={authStatus === "signing"} onClick={() => void signInWithWallet()}>
                <KeyRound className="h-4 w-4" />
                {authStatus === "signing" ? "请在钱包签名..." : "钱包签名登录"}
              </Button>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {STATUS_FILTERS.map((f) => (
              <Button
                key={f.key}
                size="sm"
                variant={statusFilter === f.key ? "default" : "outline"}
                onClick={() => setStatusFilter(f.key)}
              >
                {f.label}
              </Button>
            ))}
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <History className="h-4 w-4 text-sky-400" />
                我的 Agent 任务记录（共 {total} 条）
              </CardTitle>
              <CardDescription>
                按 <code className="font-mono">user_id</code> 严格隔离，记录{" "}
                <code className="font-mono">intent / execution_steps / tool_calls / result_summary</code>
              </CardDescription>
            </CardHeader>
            <CardContent>
              {tasksQuery.isLoading ? (
                <p className="text-sm text-muted-foreground">正在加载任务历史...</p>
              ) : tasksQuery.isError ? (
                <p className="text-sm text-red-400">加载失败：{tasksQuery.error.message}</p>
              ) : items.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-10 text-center">
                  <p className="text-sm font-medium text-foreground">暂无任务记录</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    在 AI 对话页面发送问题后，完整任务轨迹将自动落库并展示在此处。
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  {items.map((task) => (
                    <div
                      key={task.id}
                      className="rounded-lg border border-border/80 bg-background/60 p-4 space-y-2 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-muted-foreground">
                            {task.id.slice(0, 8)}...
                          </span>
                          {task.intent && (
                            <Badge variant="default" className="font-mono">
                              {task.intent}
                            </Badge>
                          )}
                          <Badge
                            variant={
                              task.status === "succeeded"
                                ? "success"
                                : task.status === "failed" || task.status === "rejected"
                                  ? "destructive"
                                  : "warning"
                            }
                          >
                            {task.status}
                          </Badge>
                        </div>
                        <span className="font-mono text-muted-foreground">{task.created_at}</span>
                      </div>

                      <div className="text-sm font-medium text-foreground">{task.user_intent}</div>

                      {task.result_summary && (
                        <div className="text-muted-foreground line-clamp-3">
                          {task.result_summary}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-3 pt-1 text-[11px] font-mono text-muted-foreground">
                        <span>steps: {task.execution_steps?.length ?? 0}</span>
                        <span>tools: {task.tool_calls?.length ?? 0}</span>
                        {task.conversation_id && (
                          <span>conv: {task.conversation_id.slice(0, 8)}...</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
