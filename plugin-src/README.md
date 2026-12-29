# plugin-src/ —— 插件薄壳源

这里放只属于插件层的东西：三端清单的元数据、常驻瘦规则、五个制度技能、衍生包规范、钩子与初始化脚本的源码，以及四个原创衍生包的去敏源。制度正文、衙门契约与参考实现不在这里，仍在仓库的 `docs/`、`templates/`、`reference/`，由构建器按需取用。

`plugins/` 与 `packs/` 是**构建产物**，不要手改：改这里的源（或权威源），再跑 `python tools/build_plugin.py` 重新生成；`--check` 会核对磁盘产物与构建结果是否逐字节一致。

| 位置 | 放什么 |
|---|---|
| `core/manifest.json` | 核心包元数据，三端 `plugin.json` 都由它生成 |
| `core/rules/AGENTS.md` | 常驻瘦母法（纯 Markdown，≤8KB） |
| `core/skills/<名>/SKILL.md` | 五个制度技能 |
| `core/references/skill-pack-spec.md` | 衍生包接入规范与 doctor 契约 |
| `core/runtime/` | 钩子入口 `run_hook.py` 与初始化/体检 `bootstrap.py`；三套参考实现在构建时从 `reference/` 取 |
| `core/assets/logo.svg` | 插件图标 |
| `core/README.md` | 核心包说明（随包分发） |
| `packs/gov-pack-<名>/` | 四个原创衍生包的去敏源：`pack-meta.json`、技能、可选的 `doctor.py` |
| `provenance.md` | 衍生包来源与去敏映射 |

## 构建

```bash
python tools/build_plugin.py                 # 生成 plugins/ 与 packs/
python tools/build_plugin.py --check         # 只核对，不一致返回非 0
python tools/build_plugin.py --release-zips --out-dir dist   # 另出独立压缩包与 SHA256SUMS.txt
```

## 安装（产物就绪后）

```bash
python install.py install --core [--pack <短名|all>] --target <claude|zcode|antigravity|cursor|dsh|codex>
python install.py verify [--target <端>]
python install.py uninstall --core [--pack <短名|all>] --target <端>
```

`install.py` 在仓库根，纯标准库：三端原生插件按宿主目录投递并打印登记指引，非插件系宿主降级投递规则与技能；不碰宿主自己的配置文件，卸载按登记逐字节复原。

## 取用规则

- 从 `reference/<套>/` 取运行时代码时，不带测试文件、各套 README 之外的说明照搬规则见构建器顶部的 `RUNTIME_SKIP`；文档里的跨目录链接按"解析到仓库路径 → 映射到包内路径 → 重算相对路径"改写，保证包内链接不断。
- 衍生包里只放纯原创内容。外部开源社区的技能、品牌库本体、第三方技能文件一律不收；外部依赖只在说明和 `doctor.py` 里标为"可选"或"核验依赖"。
- 所有进包文件过仓库外的发布门禁扫描：账户名、本机盘符路径、真实姓名或公司名、昵称、邮箱、手机号、密钥样式都必须为 0。
