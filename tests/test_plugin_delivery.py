# -*- coding: utf-8 -*-
"""GP-09：install.py 六端投递、按需选装衍生包、校验与干净卸载。

在仓库根运行：python -X utf8 -B -m unittest discover -s tests -t tests -p "test_*.py"
每个用例都把 HOME 与 USERPROFILE 指到临时家目录、把 --home 指到同一个临时目录：不碰真实的用户目录。
宿主自己的配置文件（反重力 config.json、各家插件登记、全局指令文件）用例里专门造几份带哨兵内容的，
校验安装与卸载前后逐字节不变。"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORE = "agent-government-core"
TARGETS = ("claude", "zcode", "antigravity", "cursor", "dsh", "codex")
PLUGIN_HOSTS = ("claude", "zcode", "antigravity")
PACKS = ("gov-pack-agent-spec", "gov-pack-prose-craft", "gov-pack-mindmap-sop", "gov-pack-ui-prototype")
# 宿主自己的文件：安装器不许碰（哨兵内容，前后逐字节比对）
HOST_OWN = (".gemini/config/config.json", ".zcode/cli/plugins/installed_plugins.json", ".zcode/cli/plugins/known_marketplaces.json",
           ".claude/plugins/installed_plugins.json", ".claude/settings.json", ".codex/AGENTS.md", ".dsh/AGENTS.md", ".cursor/argv.json")
# 每端允许出现的顶层目录（安装器只写这些地方）
ROOTS = {"claude": {".claude", ".agent-government"}, "zcode": {".zcode", ".agent-government"}, "antigravity": {".gemini", ".agent-government"},
         "cursor": {".cursor", ".agent-government"}, "dsh": {".dsh", ".agent-government"}, "codex": {".codex", ".agents", ".agent-government"}}


def load_installer():
    spec = importlib.util.spec_from_file_location("ag_delivery", str(REPO / "install.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_core_bootstrap():
    path = REPO / "plugins" / CORE / "runtime" / "bootstrap.py"
    spec = importlib.util.spec_from_file_location("ag_bootstrap", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


I = load_installer()


def snapshot(root):
    """目录 → {相对路径: 字节}。"""
    out = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and not set(path.parts) & {"__pycache__", ".mimosa"}:
            out[path.relative_to(root).as_posix()] = path.read_bytes()
    return out


def top_dirs(files):
    return {f.split("/", 1)[0] for f in files}


class Home(unittest.TestCase):
    """每个用例一个临时家目录；HOME / USERPROFILE 一并指过去。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self._saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
        self.point_home(self.home)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def point_home(self, home):
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)

    def cli(self, *args, home=None):
        """在进程内跑 install.py 的 main()，--home 固定指到临时家目录。返回 (退出码, 输出)。
        不叫 run：TestCase.run 是测试框架自己的入口，同名会把框架的调用接走。"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = I.main(list(args) + ["--home", str(home or self.home)])
        return rc, out.getvalue()

    def write(self, rel, data):
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def fresh(self, name):
        home = self.base / name
        home.mkdir()
        self.home = home
        self.point_home(home)
        return home


class GP09RoundTrip(Home):
    def test_all_targets_install_verify_uninstall_leave_home_byte_identical(self):
        for target in TARGETS:
            with self.subTest(target=target):
                home = self.fresh(target)
                self.write(".gemini/config/config.json", b'{"sentinel": true}\n')
                self.write(".codex/AGENTS.md", b"# user's own global instructions\n")
                before = snapshot(home)
                rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                installed = snapshot(home)
                self.assertEqual(top_dirs(installed), ROOTS[target] | top_dirs(before), "安装器写到了约定之外的地方")
                self.assertGreater(len(installed), len(before))
                rc, out = self.cli("verify", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                self.assertIn("问题 0 处", out)
                rc, out = self.cli("uninstall", "--core", "--pack", "all", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                self.assertEqual(snapshot(home), before, "卸载后主目录应逐字节回到安装前")
                rc, out = self.cli("verify", home=home)
                self.assertEqual(rc, 0, out)
                self.assertIn("没有安装记录", out)

    def test_dry_run_touches_nothing(self):
        home = self.fresh("dry")
        for target in TARGETS:
            rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, "--dry-run", home=home)
            self.assertEqual(rc, 0, out)
            self.assertIn("演练结束", out)
            self.assertIn("新增", out)
        self.assertEqual(snapshot(home), {})

    def test_host_own_files_are_never_listed_or_changed(self):
        home = self.fresh("own")
        sentinel = {rel: ("sentinel:" + rel + "\n").encode("utf-8") for rel in HOST_OWN}
        for rel, data in sentinel.items():
            (home / rel).parent.mkdir(parents=True, exist_ok=True)
            (home / rel).write_bytes(data)
        for target in TARGETS:
            rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
            for rel in HOST_OWN:
                self.assertNotIn(rel, out.replace("\\", "/"), "安装器不该动宿主自己的文件：%s" % rel)
            for rel, data in sentinel.items():
                self.assertEqual((home / rel).read_bytes(), data)
            rc, out = self.cli("uninstall", "--core", "--pack", "all", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
        self.assertEqual(snapshot(home), {rel: data for rel, data in sentinel.items()})

    def test_reinstall_restores_preexisting_files_and_keeps_identical_ones(self):
        home = self.fresh("pre")
        core = home / ".claude" / "plugins" / "agent-government" / CORE
        readme = core / "README.md"
        readme.parent.mkdir(parents=True)
        readme.write_bytes(b"user's own readme\n")
        rules = core / "rules" / "AGENTS.md"
        rules.parent.mkdir(parents=True)
        rules.write_bytes((REPO / "plugins" / CORE / "rules" / "AGENTS.md").read_bytes())
        before = snapshot(home)
        rc, out = self.cli("install", "--core", "--target", "claude", home=home)
        self.assertEqual(rc, 0, out)
        self.assertIn("覆盖既有文件 1 个", out)
        self.assertEqual(readme.read_bytes(), (REPO / "plugins" / CORE / "README.md").read_bytes())
        self.assertNotIn("config.json", out)
        rc, out = self.cli("verify", home=home)
        self.assertEqual(rc, 0, out)
        rc, out = self.cli("install", "--core", "--target", "claude", home=home)  # 重装：先复原再写
        self.assertEqual(rc, 0, out)
        rc, out = self.cli("uninstall", "--core", "--target", "claude", home=home)
        self.assertEqual(rc, 0, out)
        self.assertEqual(snapshot(home), before, "被覆盖的应写回原字节，原本就同内容的应原样保留")


class GP09Placement(Home):
    def test_users_own_marketplace_catalog_is_restored_after_repeated_syncs(self):
        home = self.fresh("cat-own")
        rel = ".zcode/plugins/agent-government/marketplace.json"
        sentinel = b'{"name": "my-own-market", "plugins": []}\n'
        (home / rel).parent.mkdir(parents=True)
        (home / rel).write_bytes(sentinel)
        before = snapshot(home)
        self.cli("install", "--core", "--target", "zcode", home=home)
        self.cli("install", "--pack", "mindmap-sop", "--target", "zcode", home=home)   # 第二次重写清单
        self.cli("install", "--pack", "ui-prototype", "--target", "zcode", home=home)  # 第三次
        catalog = json.loads((home / rel).read_text(encoding="utf-8"))
        self.assertEqual({p["name"] for p in catalog["plugins"]}, {CORE, "gov-pack-mindmap-sop", "gov-pack-ui-prototype"})
        rc, out = self.cli("verify", home=home)
        self.assertEqual(rc, 0, out)
        self.cli("uninstall", "--core", "--pack", "all", "--target", "zcode", home=home)
        self.assertEqual(snapshot(home), before, "反复重写清单后卸载，用户自己的清单要逐字节复原")

    def test_plugin_hosts_land_where_documented(self):
        expectations = {
            "claude": [".claude/plugins/agent-government/%s/.claude-plugin/plugin.json" % CORE,
                       ".claude/plugins/agent-government/gov-pack-mindmap-sop/.claude-plugin/plugin.json",
                       ".claude/plugins/agent-government/.claude-plugin/marketplace.json"],
            "zcode": [".zcode/plugins/agent-government/%s/.zcode-plugin/plugin.json" % CORE,
                      ".zcode/plugins/agent-government/gov-pack-ui-prototype/.zcode-plugin/plugin.json",
                      ".zcode/plugins/agent-government/marketplace.json"],
            "antigravity": [".gemini/config/plugins/%s/plugin.json" % CORE, ".gemini/config/plugins/%s/hooks.json" % CORE,
                            ".gemini/config/plugins/gov-pack-agent-spec/plugin.json"],
        }
        for target, rels in expectations.items():
            with self.subTest(target=target):
                home = self.fresh(target)
                rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                files = snapshot(home)
                for rel in rels:
                    self.assertIn(rel, files)
                for name in (CORE,) + PACKS:
                    self.assertIn("customization://" + name if target == "antigravity" else name, out)
                if target == "antigravity":
                    self.assertIn("config.json 没有改", out)
                    self.assertNotIn(".gemini/config/plugins/.claude-plugin", " ".join(files))

    def test_marketplace_catalogs_list_installed_packages_and_follow_uninstalls(self):
        for target, rel in (("claude", ".claude/plugins/agent-government/.claude-plugin/marketplace.json"),
                            ("zcode", ".zcode/plugins/agent-government/marketplace.json")):
            with self.subTest(target=target):
                home = self.fresh("cat-" + target)
                rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                catalog = json.loads((home / rel).read_text(encoding="utf-8"))
                names = {p["name"]: p for p in catalog["plugins"]}
                self.assertEqual(set(names), {CORE} | set(PACKS))
                self.assertEqual(names[CORE]["source"], "./" + CORE)
                self.assertEqual(names["gov-pack-mindmap-sop"]["version"], "0.5.0")
                self.assertEqual(catalog["name"], "agent-government-local")
                rc, out = self.cli("uninstall", "--pack", "mindmap-sop", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                catalog = json.loads((home / rel).read_text(encoding="utf-8"))
                self.assertEqual({p["name"] for p in catalog["plugins"]}, ({CORE} | set(PACKS)) - {"gov-pack-mindmap-sop"})
                self.assertFalse((home / rel).parent.joinpath("gov-pack-mindmap-sop").exists())
                rc, out = self.cli("uninstall", "--core", "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                rc, out = self.cli("uninstall", "--pack", "agent-spec", "--pack", "prose-craft", "--pack", "ui-prototype",
                                   "--target", target, home=home)
                self.assertEqual(rc, 0, out)
                self.assertFalse((home / rel).exists(), "一个包都不剩时清单应撤掉")
                self.assertEqual(snapshot(home), {})

    def test_downgrade_targets_deliver_rules_and_skills_without_hooks(self):
        home = self.fresh("down")
        rc, out = self.cli("install", "--core", "--pack", "all", "--target", "cursor", home=home)
        self.assertEqual(rc, 0, out)
        files = snapshot(home)
        self.assertTrue(all(f.startswith(".cursor/rules/") or f.startswith(".agent-government/") for f in files), sorted(files))
        self.assertTrue(files[".cursor/rules/agent-government-core.mdc"].startswith(b"---\nalwaysApply: true\n---\n"))
        skill = files[".cursor/rules/agent-government-mindmap-sop.mdc"].decode("utf-8")
        self.assertIn("description:", skill.split("---")[1])
        self.assertIn("alwaysApply: false", skill)
        self.assertIn("# 思维导图制作 SOP", skill)
        self.assertFalse([f for f in files if f.endswith("hooks.json") or "/scripts/" in f], "降级投递不带钩子与脚本")
        rc, out = self.cli("uninstall", "--core", "--pack", "all", "--target", "cursor", home=home)
        self.assertEqual(rc, 0, out)
        for target, rule, skill_root in (("dsh", ".dsh/rules/agent-government-core.md", ".dsh/skills"),
                                         ("codex", ".codex/rules/agent-government-core.md", ".agents/skills")):
            rc, out = self.cli("install", "--core", "--pack", "mindmap-sop", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
            files = snapshot(home)
            self.assertEqual(files[rule], (REPO / "plugins" / CORE / "rules" / "AGENTS.md").read_bytes())
            for rel in ("gov-triage/SKILL.md", "mindmap-sop/scripts/build_xmind.py", "mindmap-sop/references/checklist.md"):
                self.assertIn(skill_root + "/" + rel, files)
            self.assertFalse([f for f in files if f.endswith("hooks.json")])
            rc, out = self.cli("uninstall", "--core", "--pack", "mindmap-sop", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
            self.assertEqual(snapshot(home), {})


class GP09Details(Home):
    def test_zcode_hook_command_is_the_installing_interpreter_and_others_are_verbatim(self):
        home = self.fresh("hooks")
        hooks_rel = "hooks/zcode-hooks.json"
        for target in PLUGIN_HOSTS:
            rc, out = self.cli("install", "--core", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
        zbase = home / ".zcode" / "plugins" / "agent-government" / CORE
        doc = json.loads((zbase / hooks_rel).read_text(encoding="utf-8"))
        commands = {h["command"] for groups in doc["hooks"].values() for group in groups for h in group["hooks"]}
        self.assertEqual(commands, {sys.executable})
        for rel in ("hooks/zcode-hooks.json", "hooks/claude-hooks.json", "hooks.json", "runtime/run_hook.py", "rules/AGENTS.md"):
            self.assertEqual((home / ".claude" / "plugins" / "agent-government" / CORE / rel).read_bytes(),
                             (REPO / "plugins" / CORE / rel).read_bytes(), "claude 副本应与仓库产物逐字节相同：%s" % rel)
            self.assertEqual((home / ".gemini" / "config" / "plugins" / CORE / rel).read_bytes(),
                             (REPO / "plugins" / CORE / rel).read_bytes(), "antigravity 副本应与仓库产物逐字节相同：%s" % rel)
        self.assertEqual((zbase / "runtime" / "run_hook.py").read_bytes(), (REPO / "plugins" / CORE / "runtime" / "run_hook.py").read_bytes())

    def test_verify_reports_tampered_and_missing_files(self):
        home = self.fresh("verify")
        rc, out = self.cli("install", "--core", "--target", "zcode", home=home)
        self.assertEqual(rc, 0, out)
        base = home / ".zcode" / "plugins" / "agent-government" / CORE
        (base / "rules" / "AGENTS.md").write_bytes(b"tampered\n")
        (base / "README.md").unlink()
        rc, out = self.cli("verify", home=home)
        self.assertEqual(rc, 1, out)
        self.assertIn("被改动", out)
        self.assertIn("缺失", out)
        self.assertIn("问题 2 处", out)

    def test_installed_copy_passes_host_manifest_check(self):
        home = self.fresh("manifest")
        for target in PLUGIN_HOSTS:
            rc, out = self.cli("install", "--core", "--pack", "all", "--target", target, home=home)
            self.assertEqual(rc, 0, out)
            files = snapshot(home)
            root = {"claude": ".claude/plugins/agent-government/", "zcode": ".zcode/plugins/agent-government/",
                    "antigravity": ".gemini/config/plugins/"}[target]
            files = {k: v for k, v in files.items() if k.startswith(root)}
            for name in (CORE,) + PACKS:
                stems = {".claude-plugin/plugin.json", ".zcode-plugin/plugin.json", "plugin.json"}
                for stem in stems:
                    rel = [f for f in files if f.endswith("/%s/%s" % (name, stem))]
                    self.assertEqual(len(rel), 1, (target, name, stem))
                    self.assertEqual(json.loads(files[rel[0]])["name"], name)

    def test_with_native_agents_generates_dialect_contracts_with_resolving_links(self):
        # 反重力：YAML 列表工具名（只认它自己的工具名）＋ subagent/mainAgent 两行；Claude Code / ZCode：逗号分隔字符串
        tools = {"claude": "tools: Read, Grep, Glob, Bash\n", "zcode": "tools: Read, Grep, Glob, Bash\n",
                 "antigravity": "tools: [read_file, run_command, manage_task, search_web]\n"}
        for target, dialect in tools.items():
            with self.subTest(target=target):
                home = self.fresh("agents-" + target)
                rc, out = self.cli("install", "--core", "--target", target, "--with-native-agents", home=home)
                self.assertEqual(rc, 0, out)
                root = {"claude": ".claude/plugins/agent-government/", "zcode": ".zcode/plugins/agent-government/",
                        "antigravity": ".gemini/config/plugins/"}[target]
                base = home / (root + CORE)
                agents = sorted(p.name for p in (base / "agents").glob("*.md"))
                self.assertEqual(len(agents), 7)
                for path in (base / "agents").glob("*.md"):
                    text = path.read_text(encoding="utf-8")
                    self.assertTrue(text.startswith("---\nname: " + path.stem + "\n"), path)
                    self.assertIn(dialect, text)
                    self.assertIn("description: ", text)
                    front = text.split("---\n")[1]
                    if target == "antigravity":
                        self.assertIn("subagent: true\n", front)
                        self.assertIn("mainAgent: false\n", front)
                        self.assertNotIn("grep_search", front)
                        self.assertNotIn("list_dir", front)
                    else:
                        self.assertNotIn("subagent", front)
                    import re
                    for link in re.findall(r"\]\(([^)\s]+)\)", text):
                        if link.startswith("http"):
                            continue
                        self.assertTrue((path.parent / link).resolve().exists(), "断链：%s → %s" % (path.name, link))
        rc, out = self.cli("install", "--core", "--target", "cursor", "--with-native-agents", home=self.fresh("agents-down"))
        self.assertEqual(rc, 2)
        self.assertIn("只对", out)

    def test_registry_feeds_core_bootstrap_doctor(self):
        home = self.fresh("reg")
        rc, out = self.cli("install", "--core", "--pack", "all", "--target", "zcode", home=home)
        self.assertEqual(rc, 0, out)
        boot = load_core_bootstrap()
        gov_home = str(home / ".agent-government")
        reg = boot.installed_registry(gov_home)
        self.assertEqual(set(reg["zcode"]["packages"]), {CORE} | set(PACKS))
        self.assertEqual(reg["zcode"]["packages"][CORE], str(home / ".zcode" / "plugins" / "agent-government" / CORE))
        mounts, _ = boot.mounts(gov_home)
        self.assertTrue(mounts["zcode"]["installed"])
        self.assertEqual(mounts["zcode"]["path"], reg["zcode"]["packages"][CORE])
        self.assertFalse(mounts["claude"]["installed"])
        found = boot.discover_packs(gov_home, [])
        self.assertEqual({os.path.basename(p) for p in found}, set(PACKS))


class GP09Usage(Home):
    def test_usage_errors_exit_two_without_writing(self):
        home = self.fresh("usage")
        cases = [["install", "--core", "--target", "vscode"], ["install", "--target", "zcode"],
                 ["install", "--pack", "../escape", "--target", "zcode"], ["install", "--pack", "no-such-pack", "--target", "zcode"],
                 ["verify", "--target", "zcode2"], ["uninstall", "--core", "--target", "nope"]]
        for argv in cases:
            with self.subTest(argv=argv):
                rc, out = self.cli(*argv, home=home)
                self.assertEqual(rc, 2, out)
                self.assertIn("[用法]", out)
        marker = self.base / "not-a-dir"
        marker.write_bytes(b"x")
        rc, out = self.cli("install", "--core", "--target", "zcode", home=marker)
        self.assertEqual(rc, 2, out)
        self.assertEqual(snapshot(home), {})
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            I.main(["install", "--core", "--home", str(home)])
        self.assertEqual(ctx.exception.code, 2)

    def test_list_shows_available_packages_and_installed_ones(self):
        home = self.fresh("list")
        rc, out = self.cli("list", home=home)
        self.assertEqual(rc, 0, out)
        for name in (CORE, "gov-pack-mindmap-sop", "gov-pack-ui-prototype", "gov-pack-prose-craft", "gov-pack-agent-spec"):
            self.assertIn(name, out)
        self.assertNotIn("已安装", out)
        rc, out = self.cli("install", "--core", "--target", "antigravity", home=home)
        self.assertEqual(rc, 0, out)
        rc, out = self.cli("list", home=home)
        self.assertEqual(rc, 0, out)
        self.assertIn("已安装", out)
        self.assertIn("antigravity  " + CORE, out)


if __name__ == "__main__":
    unittest.main()
