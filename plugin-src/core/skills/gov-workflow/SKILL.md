---
name: gov-workflow
description: 受控公共程序与规则改造的八阶段流程（需求分析→检索审计→方案设计→体验设计→实施→回归测试→独立审读→发布），用 runtime/governance/workflow_runner.py 逐阶段登记、绑定票拟与授权、回归绑定被测版本。当任务命中四级路由的第 1 级（改受控公共程序或规则）、或用户说"走八阶段""建单开工""登记阶段""接着上次的流程编号"时使用。
---

# gov-workflow：受控程序八阶段

`<插件根>` 指本文件所在目录的上两级。调度程序在 `<插件根>/runtime/governance/`，纯标准库；它只核记录和范围，不代替智能体执行，也不从外部资料推断用户批准。各阶段角色契约在 `<插件根>/runtime/governance/agents/`，工序全文见[开发与验收流程](../../../../docs/开发与验收流程.md)，配置说明见[治理参考实现说明](../../../../reference/governance/README.md)。

## 开工前

1. 工作区须已登记：`<插件根>/runtime/governance/workspaces.json` 的 `workspaces[].path` 填**绝对路径**（没登记的先用 [gov-init](../gov-init/SKILL.md)）。
2. 分诊已完成（见 [gov-triage](../gov-triage/SKILL.md)）：牵头部、介入部、规模都定了。

## 八阶段与登记命令

```bash
G="<插件根>/runtime/governance/workflow_runner.py"
python -X utf8 "$G" start --workspace "<工作区根>" --task "<用户原问>" --owner <Codex|ZCode|DSH|Antigravity> [--ui]
python -X utf8 "$G" next    --workspace "<工作区根>" --run <编号>
python -X utf8 "$G" complete --workspace "<工作区根>" --run <编号> --stage <角色> --result "<本区结果JSON文件>"
```

| 序 | 阶段（`--stage`） | 官制对应 | 过关要交什么 |
|---|---|---|---|
| 1 | requirement-analyst | 中书令 | 需求文件：事实基准、失败样本、验收标准、红线 |
| 2 | retrieval-auditor | 户部 | 检索文件：原件回核，列没取到或存疑的 |
| 3 | solution-architect | 中书舍人 | 方案文件：做法、分工、验证方式、回退办法 |
| — | 票拟与批红 | 内阁→用户 | `govern --record <票拟JSON>`：决定、级别、牵头与介入、规程、文件清单、授权原话与出处 |
| 4 | experience-designer | 礼部 | 设计文件（无界面变更记"不适用"） |
| 5 | implementer | 牵头部主办 | 实施记录；**票拟未就绪不得开工** |
| 6 | regression-tester | 给事中（刑部） | 质量报告，报告记的版本等于现场现值 |
| 7 | independent-reviewer | 侍中 | 审读记录，标 `independent` 或 `same_tool` |
| 8 | release-keeper | 尚书省 | 发布报告（现场实测），回归后版本没再变 |

## 六条硬规则

1. **逐阶段登记，不能跳**：`complete` 的证据文件必须是工作区里真实存在的文件，程序算散列。要退回用 `reopen`。
2. **票拟先于实施**：`govern` 绑定用户授权的原话、适用范围与出处；`veto` 登记门下省正式封驳。
3. **回归报告绑定版本**：报告里的校验修订号必须等于现场现值；回归之后被测文件不许再动，动了先 `reopen` 回归阶段。用 `bind-project` 显式绑定本项目自己的源码、测试与必需检查，不拿别的项目的报告代验。
4. **发布要现场实测**：离线通过、接口通过、界面通过、正在运行是四件事，分别报告。
5. **独立要如实**：条件不足就标 `same_tool`。
6. **驳回与重开**：任何阶段都可带理由重开；旧结果不沿用。

## 正式受理与交付核对

已纳管的正式事项先 `intake --record <记录JSON>` 留受理编号，再 `start --intake <编号>` 关联执行编号；交付前 `delivery-check --intake <编号>` 核对，按结果区分在办、待核或完成。周报与周五自检的到期检查也在这里：`weekly-check`／`audit-check` 由程序判期，办理口径见 [gov-audit](../gov-audit/SKILL.md)。

## 状态查询

```bash
python -X utf8 "$G" status --workspace "<工作区根>" --run <编号>
```

三个工具可用同一编号接续同一任务；调度器不代替执行，也不通过脚本接口外包给别的模型。
