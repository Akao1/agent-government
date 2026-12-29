# agent-government-core · 官制核心底座包

三省六部 AI 治理体系的核心包：开工三问分诊、六部管环节、四类批红红线、四级互斥路由、记忆活表与状态层钩子。纯 Python（3.8+，在 3.11 上测试）标准库，零第三方依赖，零 MCP 服务，零常驻进程——钩子只在事件发生时跑一下就退出。

完整制度见仓库首页 [agent-government](https://github.com/Akao1/agent-government#readme)；本包内的制度正文在 [`references/docs/`](../../docs/官制总纲.md)，衙门契约在 [`references/contracts/`](../../templates/grand-secretary.md)。

## 包里有什么

| 位置 | 内容 |
|---|---|
| `rules/AGENTS.md` | 常驻瘦母法（≤8KB）：三问、环节表、红线、四级路由、三选一对账 |
| `skills/gov-init/` | [一键初始化五表、治理配置与体检](skills/gov-init/SKILL.md) |
| `skills/gov-triage/` | [内阁三问分诊与重任务双复核](skills/gov-triage/SKILL.md) |
| `skills/gov-workflow/` | [受控程序八阶段](skills/gov-workflow/SKILL.md) |
| `skills/gov-wiki/` | [实录与史鉴（LLM-Wiki）](skills/gov-wiki/SKILL.md) |
| `skills/gov-audit/` | [御史巡按、周体检与周五节拍](skills/gov-audit/SKILL.md) |
| `runtime/governance/` | 八阶段调度、票拟校验、占用锁、监察案卷、回归绑定版本（[说明](../../reference/governance/README.md)） |
| `runtime/llm_wiki/` | LLM-Wiki 引擎：收原件、编专题页、查脉络、六项检查（[说明](../../reference/llm-wiki/README.md)） |
| `runtime/state_hooks/` | 状态层钩子与 `state_store.py` 命令行（[说明](../../reference/state-hooks/README.md)） |
| `runtime/workflows/` | 通用兜底办差流的定义文件（[说明](../../reference/workflows/README.md)） |
| `runtime/run_hook.py` | 钩子统一入口：解释器自举、三端载荷适配、失败放行 |
| `runtime/bootstrap.py` | `init` 建五表与配置 · `doctor` 联合体检 · `status` 看现状 |
| `references/` | 制度正文、契约、[衍生包接入规范](references/skill-pack-spec.md) |

三份清单并存：根目录 `plugin.json` 与 `hooks.json` 给 Antigravity（反重力），`.zcode-plugin/` 与 `hooks/zcode-hooks.json` 给 ZCode，`.claude-plugin/` 与 `hooks/claude-hooks.json` 给 Claude Code。

## 安装

**方式一：克隆即用。** 把本目录整个拖进宿主的插件目录（或用宿主"添加本地插件市场"的方式指向仓库），三端原生识别。

**方式二：一行命令。** 在仓库根目录：

```bash
python install.py install --core [--pack <短名|all>] --target <claude|zcode|antigravity|cursor|dsh|codex>
python install.py verify [--target <端>]
python install.py uninstall --core [--pack <短名|all>] --target <端>
```

ZCode 与 Claude Code 不会自动加载拷进去的目录：安装器会在同目录生成一份本地市场清单，并打印登记指引（它不改宿主自己的插件登记文件）；Antigravity 直接拷进插件目录，打印 `customization://<包名>` 启用指引，不改它的全局 `config.json`。

非插件系的宿主（Cursor、DSH、Codex）用同一条命令降级投递：核心规则写成规则文件、技能整目录拷入，不带钩子与运行时；宿主不自动加载规则目录时，按打印的指引在全局指令文件里加一行引用。卸载后原目录逐字节复原。

## 钩子做什么

| 事件 | 做什么 |
|---|---|
| 会话启动 | 注入偏好活表与现值活表全文，附三选一对账指引 |
| 用户发消息（每回合首次） | 命中"改了现值／立了规矩／纠了偏"的口语就写待处理标记并提醒对账；原话存档；别的窗口改过现行表就补注 |
| 回合结束 | 还有未处理标记就要求继续，催两次后结案转周体检 |

钩子**失败一律放行**（fail-open），公司隔离区不读不写。宿主只认标准输出上的 JSON；`run_hook.py` 把三端的载荷与输出格式分开适配。

解释器不写死路径：shell 型宿主的命令按 `python3 → python → py -3` 依次回退，都不行就输出 `{}` 静默放行（Windows 上 `python3` 常是商店空壳，会退出 9009）。ZCode 的钩子以进程方式启动，默认用 `python`；安装器会把运行它的解释器写进安装副本。检查钩子会落到哪个解释器：`python runtime/bootstrap.py doctor`。

## 初始化与体检

```bash
python -X utf8 runtime/bootstrap.py init   --workspace "<工作区根>" [--exclude "<公司区路径>"]
python -X utf8 runtime/bootstrap.py doctor  --workspace "<工作区根>" [--json]
python -X utf8 runtime/bootstrap.py status  --workspace "<工作区根>"
```

全局文件默认在 `~/.agent-government/`（`memory/` 下是偏好活表、现值活表、现值流水、坑表），环境变量 `AGENT_GOVERNMENT_HOME` 可改位置；两份活表与坑表的路径另有 `STATE_PREFS_FILE`、`STATE_STATUS_FILE`、`STATE_GOV_FILE` 等可单独覆盖，见[状态层说明](../../reference/state-hooks/README.md)。`init` 对已有文件只跳过不覆盖，重复运行安全。

## 衍生包

业务 SOP 不塞进核心包，按需另装 `gov-pack-*` 衍生包（画原型、思维导图、文案、Agent 规范等）。装上后宿主自动获得对应技能，官制分诊进第 3 级"命中业务技能规程直接按技能工序办"；`doctor` 会把各衍生包的体检结果一并汇总。规范见 [skill-pack-spec](references/skill-pack-spec.md)。

## 如实声明

- 钩子在真实宿主上的挂载效果取决于该宿主版本与权限设置，本包的测试覆盖的是"给定标准输入，输出合规 JSON"，不替代你在自己机器上的一次实测。
- `runtime/governance/` 旁的七份 `.md` 是程序查找"现行规则原件"用的占位骨架，不是正式条文；接入时换成你自己工作区的规则原件。
- 参考实现来自同一个在用环境，是"能跑的参考"，不是通用产品；换布局要显式传参或改配置。
