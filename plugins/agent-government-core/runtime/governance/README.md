# agent-government / reference / governance

一套以"官制"（古代官署命名）组织多智能体协作治理的参考实现：登记、占用锁、票拟授权、
独立复核、监察案卷、八阶段工作流、周报与周五自检凭据。所有状态都落在各工作区自己的
`.workspace-memory/` 下，程序本身不联网、不提权、不修改系统设置。

本目录是从作者在用版本整理出的公开副本：逻辑保持一致，个人信息已替换为通用说法，
本机路径改为可配置项。

## 收录模块

| 文件 | 职责 |
|---|---|
| `workspace_control.py` | 工作区登记（workspaces.json）、跨工具文件占用锁、待同步队列、共用入口部署与散列校验 |
| `workspace_governance.py` | 个人官制接入：策略校验（governance-workspaces.json + 授权依据 + sha256）、prepare/apply 散列计划 |
| `government_controls.py` | 票拟/授权/封驳/案件的最小可核对记录；executor 身份校验 |
| `oversight.py` | 受理编号、察院上报、大理寺核证、台院销案的监察案卷 |
| `officer_records.py` | 共享官员方法档案的归属区入口（写入锁 + 方法记忆 + 国史准入） |
| `project_validation.py` | 把验收绑定到被测项目：证据散列、版本指纹、报告核对 |
| `workflow_runner.py` | 八阶段调度与证据台账；受理/监察、周报、自检的 CLI 汇总入口 |
| `weekly_report.py` | 周报到期检查、认领、完成凭据（只登记，成稿由当值会话处理） |
| `friday_audit.py` | 周五自检回读的到期检查、认领、完成凭据 |
| `knowledge-base/runtime_version.py` | 通用版本指纹替身：knowledge_base 适配器与接入计划用它绑定"当前实现" |
| `agents/*.md` | 八个阶段的角色契约 + 主栈审查检查表；`agents/records/` 是按官员分档的旧式档案目录（`officer_records.py` 写入）。现行记忆制度已改为合一的单线，见仓库 [`docs/官员记忆规范.md`](../../references/docs/官员记忆规范.md)；这里保留该模块，只因 `government_controls.py` 的复核检查引用了它 |
| `COMMON.md` 等 7 份 .md | 制度文档占位骨架（COMMON、WORKFLOW、官制执行说明、官制总纲、职能分区、风险条例、工作区官制接入）。程序按这七个文件名查找"现行规则原件"，所以必须存在；它们不是正式条文，正式制度以仓库 `docs/` 与 `templates/` 为准，接入时请换成你自己工作区的规则原件 |

八阶段从需求分析起。开工分诊（一次答完问环节、问授权、问规模）在建单之前，不在这套程序里，见[任务承载流程](../../references/docs/任务承载流程.md)第一节。这套程序只承载四级路由里的第 1 级——受控公共程序与规则的改造；命中周期专规、业务技能规程或兜底办差流的任务不走它。

不收录：作者个人的收尾入库与备份发布程序（`task_finalize.py`、`gitee_sync.py`）及其
专属测试；仅被它们引用的模块（如 `occupancy_alert.py`、`run_weekly_audit.py`、
`workspace_maintenance.py`）与作者真实官员档案。

## 跑测试

依赖：Python 3.11+（仅标准库）。在任意目录执行：

```bash
python -X utf8 -B -m unittest discover -s <本目录> -t <本目录> -p "test_workflow_runner.py"
```

六个测试文件（把 `-p` 换成对应文件名）：`test_workspace_control.py`、
`test_workspace_governance.py`、`test_government_controls.py`、`test_officer_records.py`、
`test_oversight.py`、`test_workflow_runner.py`。测试会在本目录下创建并自动清理临时子目录。

一次跑全部：

```bash
python -X utf8 -B -m unittest discover -s <本目录> -t <本目录> -p "test_*.py"
```

## 配置点

| 配置 | 位置 | 说明 |
|---|---|---|
| 工作区登记 | `workspaces.json`（模块旁） | `workspace_control.py` 定位工作区根、部署入口与全局索引；`path` 请填绝对路径 |
| 接入策略 | `governance-workspaces.json`（模块旁） | `workspace_governance.py` 校验接入/排除范围；`authorization.path` 相对**本目录的父目录**解析，且必须与授权文件 sha256 一致 |
| 授权依据 | `governance-authorization-example.json` | 示例文件；替换为本人真实授权原话后重算 sha256 填入策略文件 |
| 知识库目录 | 环境变量 `AGENT_GOVERNANCE_KB` | 默认取模块旁 `knowledge-base/`；`project_validation.py` 与 `workspace_governance.py` 的版本指纹都用它 |
| 周报/自检中心区 | 调用参数 `center`（默认模块父目录） | 按 `<center>/development/governance-workspaces.json` 与 `<center>/output/…` 定位；沿用作者布局（模块放在 `development/`）时开箱即用，其他布局请显式传 `center` |

仓库内自带的示例配置可以直接让全部测试通过（示例中的 `~/...` 占位路径不参与测试断言）。
正式启用时：把 `workspaces.json` / `governance-workspaces.json` 里的占位路径换成自己的
绝对路径，替换授权示例并更新 sha256。

两条已知限制：

- 有一条测试断言"规则原件不指向含 `output` 字样的路径"。如果你的目录路径里正好带 `output`，
  这一条会误报，把目录拷到别的路径下跑即可。
- `governance-workspaces.json` 里的 `authorization.path` 相对**本目录的父目录**解析。本目录改名后，
  要同步改这个字段，否则会报"用户接入依据缺失"。

## 与作者在用版本的差别（按类别）

1. **人名/称呼**：对特定人物（含昵称）的指称改为"用户"。
2. **本机路径**：硬编码的盘符绝对路径改为"模块旁默认值 + 环境变量 `AGENT_GOVERNANCE_KB`"
   或通用描述；示例配置使用占位路径。
3. **私有程序引用**：收尾入库与备份发布程序及其测试用例未收录；`workspace_governance.py`
   的 apply 命令不再调用收尾程序，改为提示性注释。
4. **制度文档**：7 份 .md 由作者个人现行细则改为通用骨架，保留章节结构与术语。
5. **角色契约**：8 份 agents 文档保留原文结构，其中涉及私有程序名、全局坑表路径与
   业务专名的句子改为通用说法；另有 6 份仅供作者人工流程使用的监察角色文档未收录。
6. **状态输出值**：接入结果里的收尾占位值由私有程序名改为 `pending_finalization`。

除以上类别外，模块与测试逻辑与作者在用版本一致；删减的测试用例共 3 个（2 个测私有收尾
程序、1 个测未被收录的周报入口程序），另有 1 个用例剪去对未收录程序的断言段。
