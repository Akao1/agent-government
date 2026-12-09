# workflows —— 总纲工作流定义

## 收录文件与职责

`standard-protocol.dwf.ts`：全任务类型通用的总纲工作流定义（ZCode 工作流 DSL：文件头部 `zcode-workflow` 注释块声明 description/whenToUse/args，正文用 `phase()/agent().ask()/files.glob/log/report/artifact` 这些宿主注入的原语编排）。角色全部内联（开工分诊员、勘察员-N、核对员-N、主办员、独立审读员），不引用本仓库其他目录的文件。

拓扑：开工分诊（读当前工作区规则并按七类任务×轻/中/重三档路由）→ 按角度勘察取证 → 关键论断按证据文件分组独立核对（仅重任务）→ 主办按类型执行并起草交付物 → 独立审读挑毛病（仅重任务）→ 修订定稿交付。

## 怎么用

- 会话注册了工作流工具时：按名调用 `standard-protocol`，入参 `task`（必填）、`focus`（可选）、`approvedPlan`（方案获批后续跑，可选）。
- 会话没有工作流工具时：按本文件同一拓扑用子智能体执行，工序与数据结构（Triage/Survey/Claim/GroupConfirmation/Deliverable/Critique/WorkflowReport）以文件为准。

本目录只有定义、没有可执行测试；验证方式是在宿主工具里实际跑一次（文件内每阶段有 log/report 产物可对账）。

## 配置点

- 分诊与勘察阶段的「知识库检索」提示只写「用本工作区配置的检索入口（见本区规则）」，没有配置就跳过检索，不影响流程。
- 分诊的 `needsApproval` 依赖本区规则是否要求方案先批；主办按分诊结果决定是否停在 `pendingApproval`。
- `workspace_control/task_finalize` 等收尾链不在工作流内：工作流只提示主会话按本区规则收尾。

## 与作者在用版本的差别（只列类别，逻辑未动）

1. 去掉写死的本机知识库检索命令行（含解释器绝对路径），改为「见本区规则」。
2. 个人称呼（昵称）改为「用户」；个人批复备注精简。
3. 两处作者内部项目/小组名、内部治理角色名改为通用说法。
