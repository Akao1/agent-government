# gov-pack-agent-spec · Agent 行为规范撰写

官制核心包的官方衍生包之一。装上后宿主多一个技能 `agent-behavior-spec`：给 AI Agent 写结构化、可落地的行为规范（角色定位、能力清单、行为准则、红线、语气、降级策略、安全合规、评价指标八段），把规范转成 System Prompt，或按 P0/P1/P2 给已有规范挑问题。对应售前方案里的智能体设计章节、智能体产品规划与内部 Agent 开发规范。

| 项 | 内容 |
|---|---|
| 官制环节 | 吏部牵头（规则与角色职权梳理），礼部介入（表达成文） |
| 外部依赖 | 无。纯 Markdown |
| 体检脚本 | 无（`doctor` 显示"无需体检"） |
| 验收目录 | `_核验/` |

## 安装

```bash
python install.py install --pack agent-spec --target <claude|zcode|antigravity>
```

或克隆仓库后把 `packs/gov-pack-agent-spec/` 拖进宿主的插件目录；非插件系宿主（Cursor、DSH、Codex）用同一条 `install.py` 降级投递。

## 用法

对宿主说"写一份客服 Agent 的行为规范""把这个 prompt 按 P0/P1/P2 审一遍""设计 agent 的权限边界"即可触发。产出是 Markdown 规范文档，或可直接使用的 System Prompt 代码块加配套说明。
