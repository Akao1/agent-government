# 衍生包接入规范（skill-pack-spec）

核心包只带制度底座。业务 SOP（画原型、做思维导图、写文案……）以**衍生包**的形式选装：一个衍生包就是一个结构完整、可独立安装的三端插件包，装哪个用哪个，互不污染上下文。本文件规定衍生包长什么样、官制怎么认它、`doctor.py` 怎么对接。

## 一、目录与命名

```text
gov-pack-<名>/                 目录名＝清单 name，小写加连字符，全局唯一
├── plugin.json                Antigravity 清单（构建器生成）
├── .zcode-plugin/plugin.json  ZCode 清单（构建器生成）
├── .claude-plugin/plugin.json Claude Code 清单（构建器生成）
├── pack-meta.json             衍生包元数据（唯一手写源）
├── doctor.py                  可选：环境体检
├── README.md
└── skills/<技能名>/SKILL.md    一个或多个技能；name 与目录同名
```

衍生包**不带** `rules/`、不带钩子、不带 MCP 服务：没有常驻上下文开销，也没有常驻进程。技能按需渐进披露。

## 二、`pack-meta.json`

```json
{
  "name": "gov-pack-example",
  "version": "0.5.0",
  "displayName": "示例 SOP",
  "description": "一句话说明。",
  "stages": { "lead": "工部", "join": ["礼部", "刑部"] },
  "skills": ["example-sop"],
  "verify_dir": "_核验/",
  "doctor": true,
  "requires": { "python": "3.11", "optional": ["Pillow"] }
}
```

| 字段 | 含义 |
|---|---|
| `name` / `version` | 与三份清单一致；`version` 跟核心包同步升 |
| `stages.lead` / `stages.join` | 交付物落在哪一环（牵头）、哪些部介入——见核心包瘦规则第二节的环节表 |
| `skills` | 包含的技能名，须与 `skills/` 下的目录名一一对应 |
| `verify_dir` | 验收产物目录约定，默认 `_核验/`；过程产物放这里，不算交付物 |
| `doctor` | 是否带 `doctor.py` |
| `requires` | Python 版本下限与可选外部依赖（只作提示，不自动安装） |

## 三、官制怎么用衍生包（四级路由第 3 级）

1. 分诊时若任务命中某衍生包的技能（宿主已把它的 `SKILL.md` 当普通技能加载），直接走该技能的标准工序与自带门禁，**不叠套兜底办差流**，留痕在项目交付与 `verify_dir`。
2. 台账任务行按"承载路径·牵头部·介入部"标注，牵头部与介入部取 `pack-meta.json` 的 `stages`。
3. 重任务不管走哪个技能，办完仍过事实回核与独立盲审（见 `gov-triage`）。

## 四、`doctor.py` 契约

核心包 `bootstrap.py doctor` 会自动发现已装的衍生包并调用其 `doctor.py --json`，约定如下：

```bash
python -X utf8 doctor.py --json
```

输出一行 JSON：

```json
{
  "pack": "gov-pack-example",
  "status": "ok",
  "python": "3.11.9",
  "checks": [
    {"name": "Pillow", "kind": "optional", "status": "ok", "detail": "12.2.0"},
    {"name": "XMind 桌面端", "kind": "optional", "status": "warn", "detail": "未找到；装 XMind 后实测脚本才可用", "hint": "https://xmind.app/"}
  ]
}
```

- `status`：`ok`（全绿）、`warn`（缺**可选**依赖，黄牌）、`fail`（缺**必需**依赖，红牌）、`error`（脚本自身异常）。
- `checks[].kind`：`required` 或 `optional`；`status`：`ok` / `warn` / `fail` / `skip`。
- 退出码：0＝ok 或 warn，1＝fail，2＝用法或环境错误。**缺可选外部软件时报黄牌，不得崩溃**；任何异常都要接住并以 `status: error` 返回。
- 只读：不安装、不改配置、不联网、不弹窗；探测外部软件只查路径或导入模块，不启动它。
- 单次运行应在两秒内完成；核心包调用时有超时，超时按 `error` 记。

## 五、去敏与版权红线

- 包里只放纯原创内容。外部开源社区的技能、品牌库本体与第三方技能文件一律不收；外部依赖只在说明和 `doctor.py` 里标为"可选"或"核验依赖"。
- 不写本机绝对路径：用相对路径、`sys.executable`、环境变量或用户主目录拼接。
- 不出现账户名、真实姓名、公司名、昵称、邮箱、手机号与密钥样式。

## 六、构建与分发

衍生包的源在仓库 `plugin-src/packs/gov-pack-<名>/`，由 `tools/build_plugin.py` 生成到 `packs/` 并出独立压缩包 `agent-government-pack-<名>-v<版本>.zip`。用 `install.py --pack <名|all>` 安装；克隆仓库后也可以直接把 `packs/gov-pack-<名>/` 拖进宿主的插件目录。
