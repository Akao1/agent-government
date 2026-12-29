# state-hooks —— 状态层钩子：个人记忆文件 × 会话钩子的双向桥

一套纯标准库的钩子脚本：把用户的两份「现行表」（`preferences.md` 长期规矩、`status.md` 客观现值）在会话启动时注入上下文，在用户消息里按词表抓「改了现值/立了规矩/纠了偏」的句子写成待处理标记并提醒模型对账，回合结束时还有未处理标记就拦回；另配一个读写两份现行表的命令行和一个只读周体检。所有钩子失败放行（fail-open），公司工作区（配置里的 excluded 目录）不读不写。

本目录自包含：钩子只互相 import（`state_common` 等）加标准库，不依赖仓库里其他目录的任何模块或文件。

## 收录文件与职责

| 文件 | 职责 |
| --- | --- |
| `state_common.py` | 公共库：路径与环境变量配置、公司区排除、抓话词表与三类口语规则（纠偏/禁令/定规）、钩子输入输出契约、待处理标记读写、原话存档、跨窗口热刷新快照、跨进程文件锁。 |
| `state_inject.py` | SessionStart 钩子：注入两份现行表全文＋三选一对账指引，并记本会话快照。 |
| `state_flag.py` | UserPromptSubmit 钩子：消息命中词表或「记一下：」时写待处理标记、注入对账提醒、原话存档；顺带做跨窗口热刷新（别的窗口改过现行表就补注全文）。 |
| `state_stop.py` | Stop 钩子：本会话仍有待处理标记时输出 `continue:true` 拦回，催 `MAX_NUDGES`（默认 2）次后结案放行。 |
| `state_store.py` | 命令行：`set / get / list / rule / resolve / dismiss / pending / summary`。规矩类标记不能拿 resolve 放跑（程序拦截），明确指令（「记一下：」）不能 dismiss。 |
| `state_sweep.py` | 周体检（只读）：扫近 N 天 user-said 存档，按词表命中对账 resolved.jsonl 与待处理标记，报告未处理/已结案/历史句/超长截断。 |
| `agy_state.py` | Antigravity 适配器：把它的钩子载荷转成 ZCode 形状复用上面三个钩子（inject/flag/stop 三模式）。 |
| `test_state_hooks.py` | 行为测试 76 条：临时目录＋模拟钩子输入，跑真实脚本（含「提醒文字里的命令逐字执行」用例）。 |

## 跑测试

在本目录：

```bash
python -X utf8 -m unittest test_state_hooks -v
```

或在仓库上层：

```bash
python -X utf8 -m unittest discover -s <本目录> -p "test_state_hooks.py"
```

预期：`Ran 76 tests ... OK (skipped=1)`（跳过的一条是「在默认存档上调词表」的校准用例，默认存档不存在时自动跳过，不作断言）。

## 配置点（全部走环境变量，默认在用户主目录）

| 环境变量 | 含义 | 默认 |
| --- | --- | --- |
| `STATE_STATUS_FILE` | 客观现值表 | `~/.agent-government/memory/status.md` |
| `STATE_LOG_FILE` | 变更留痕 | `~/.agent-government/memory/status-log.md` |
| `STATE_PREFS_FILE` | 长期规矩表 | `~/.agent-government/memory/preferences.md` |
| `STATE_GOV_FILE` | 工作区治理配置 | `~/.agent-government/governance-workspaces.json` |
| `STATE_ERR_LOG` | 错误日志 | `~/.agent-government/memory/.state-hooks-errors.log` |
| `STATE_SAID_FILE` | 用户原话存档 | `~/.agent-government/memory/user-said.md` |
| `STATE_PYTHON` / `STATE_STORE_SCRIPT` | 注入给模型的 state_store 命令行的解释器/脚本路径 | 当前解释器 ＋ 本目录 `state_store.py` |
| `STATE_EXCLUDED_ROOTS` | 公司区兜底排除目录（分号分隔） | 空（靠治理配置的 excluded） |
| `AGY_STATE_FALLBACK` | 反重力无工作区会话的回退目录 | `~/.gemini` |
| `CLAUDE_PROJECT_DIR` / `ZCODE_PROJECT_DIR` | 当前工作区根（钩子载荷 cwd 兜底） | — |
| `CLAUDE_SESSION_ID` | state_store 各子命令 `--session` 的默认值 | — |

治理配置 `governance-workspaces.json` 格式：

```json
{
  "excluded": [{"path": "/公司区根目录"}],
  "workspaces": [{"path": "/个人工作区根"}]
}
```

## 接入宿主工具的钩子事件

只写源码与测试里能读到的事实。钩子从标准输入读 JSON，向标准输出写 JSON；ZCode 形状的载荷字段是 `hook_event_name`、`session_id`、`cwd`、`prompt`（驼峰别名也认），输出形如 `{"hookSpecificOutput": {"hookEventName": ..., "additionalContext": ...}}`，Stop 钩子另含 `{"continue": true, "reason": ...}`。

- SessionStart → `state_inject.py`（整个载荷原样喂给标准输入）
- UserPromptSubmit → `state_flag.py`
- Stop → `state_stop.py`

宿主命令行模板（解释器与脚本路径可用 `STATE_PYTHON`/`STATE_STORE_SCRIPT` 覆盖）：

```bash
"<解释器>" -X utf8 "<本目录>/state_inject.py"
"<解释器>" -X utf8 "<本目录>/state_flag.py"
"<解释器>" -X utf8 "<本目录>/state_stop.py"
```

反重力（Antigravity）接法按 `agy_state.py` 文档串：`~/.gemini/config/hooks.json` 三个事件各挂一条命令，载荷字段为 `conversationId`、`rootConversationId`、`workspacePaths`、`cwd`、`lastUserInput`、`invocationNum`、`fullyIdle`、`terminationReason`：

- SessionStart → `agy_state.py inject`
- PreInvocation → `agy_state.py flag`（每回合 invocationNum=0 时抓一次）
- Stop → `agy_state.py stop`

没有任何启动钩子的端，开工先手动跑 `state_store.py summary` 拉齐两份现行表。

## 与作者在用版本的差别（只列类别，逻辑未动）

1. 全部默认路径从作者本机绝对路径改为 `~/.agent-government/` 下通用位置（环境变量可覆盖）。
2. 注入提醒里的「某解释器跑某脚本」完整命令行从写死改为按 `STATE_PYTHON`/`STATE_STORE_SCRIPT`（或当前解释器＋脚本同目录）现拼。
3. 公司区兜底排除列表从硬编码一个真实目录改为默认空＋`STATE_EXCLUDED_ROOTS`；周体检跳过公司区从匹配写死的目录名改为匹配治理配置里的目录裸名。
4. 称呼与文件名通用化：昵称改「用户」；原话存档文件（按作者昵称命名的那个存档文件）改名 `user-said.md`（`SAID_HEAD` 标题同步）。
5. 反重力回退目录从作者本机 `~/.gemini` 的盘符位置改为用户主目录下的 `~/.gemini`。
6. 路径类环境变量（`STATE_STATUS_FILE` 等）在导入时展开 `~` 并规范化成绝对路径、消掉 `..`；规范化后仍不是绝对路径的退回默认值。只整理路径字符串，不改读写逻辑。
