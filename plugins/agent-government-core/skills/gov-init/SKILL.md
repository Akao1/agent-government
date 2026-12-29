---
name: gov-init
description: 一键初始化官制的记忆文件与治理配置，并做环境体检。当用户说"初始化官制""接入官制""建记忆文件""建五表""跑官制体检""看看官制装好没有"，或第一次在某个工作区启用官制时使用。会建全局活表（偏好、现值、坑表）、本区台账与现行卡、登记工作区与公司隔离区；已有文件绝不覆盖。
---

# gov-init：初始化五表、治理配置与环境体检

`<插件根>` 指本文件所在目录的上两级（`skills/gov-init/` → 插件根）。所有命令用 `python -X utf8`，解释器就用当前会话能调到的那个；脚本本身只用标准库。

## 第 1 步 定工作区与隔离区

- 工作区根＝用户当前的工作目录（或用户点名的目录）。先问清一次，不要猜。
- 公司区、共享区或不想接入个人治理的目录，用 `--exclude` 逐个登记；登记后钩子对这些目录不读不写。
- 全局文件默认落在用户主目录下的 `~/.agent-government/`，可用环境变量 `AGENT_GOVERNMENT_HOME` 改位置。

## 第 2 步 一键初始化

```bash
python -X utf8 "<插件根>/runtime/bootstrap.py" init --workspace "<工作区根>" [--exclude "<公司区路径>"] [--register-runtime]
```

它做三件事，**已有文件一律跳过、不改写**：

| 层 | 建什么 |
|---|---|
| 全局活表 | `~/.agent-government/memory/preferences.md`（偏好活表）、`status.md`（现值活表）、`status-log.md`（现值流水）、`pitfalls.md`（坑表） |
| 本区台账与现行卡 | `<工作区根>/PROGRESS.md`（只追加）、`<工作区根>/MEMORY.md`（原地覆盖，≤60 行） |
| 本区目录 | `<工作区根>/.workspace-memory/` 下的 `workflow/`、`protocol-runs/`、`backups/`、`knowledge/` |
| 治理配置 | `~/.agent-government/governance-workspaces.json` 登记工作区与 `--exclude` 的隔离目录（钩子据此跳过） |

`--register-runtime`（可选）再把工作区登记进 `<插件根>/runtime/governance/workspaces.json` 与 `governance-workspaces.json`——八阶段调度程序读这两份文件；它会改插件目录里的文件，克隆仓库直接用时不要加，除非确实要跑八阶段。

重复运行是安全的：第二次只会报告"已存在"。输出是一份 JSON 清单（`created` / `kept` / `registered`），把结果念给用户。

## 第 3 步 体检

```bash
python -X utf8 "<插件根>/runtime/bootstrap.py" doctor --workspace "<工作区根>" [--json]
```

看四块：核心五表是否就位、Python 版本（需 3.11+）、钩子解释器与挂载状态（三端各自装了没有）、已装衍生包的联合体检结果。缺**可选**外部软件（某衍生包的 Pillow、XMind、Playwright 之类）只是黄牌提示，不影响核心包使用；红牌才需要处理。

## 第 4 步 向用户说明

1. 五份文件各管一类知识，一类只写一处：台账记做过什么（只追加），现行卡记本区现行规则（原地覆盖），偏好活表记规矩与禁令，现值活表记客观现值，坑表记解法。行格式见[记忆文件格式规范](../../references/docs/记忆文件格式规范.md)。
2. 钩子只在装了插件的三端生效；没装钩子的端，开工先跑 `state_store.py summary`。
3. 要接入八阶段流程，工作区还需登记进 `runtime/governance/workspaces.json`（上一步加 `--register-runtime` 才会写；路径是绝对路径）。
4. 看一眼现状：`python -X utf8 "<插件根>/runtime/bootstrap.py" status --workspace "<工作区根>"`。

## 不做的事

不改用户已有的任何入口文件（`AGENTS.md`、`CLAUDE.md` 等），不动系统设置、权限或网络配置；初始化只创建与登记，不删除。
