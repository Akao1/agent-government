# -*- coding: utf-8 -*-
"""GP-05～GP-08：跨平台钩子解释器自举与 fail-open、三端六条钩子链路、bootstrap 的 init / doctor / status。

在仓库根运行：python -X utf8 -B -m unittest discover -s tests -t tests -p "test_*.py"
每个用例都把核心包构建到临时目录、把 HOME 与 USERPROFILE 指到临时家目录、把工作区指到临时目录，
不碰仓库里的产物，不碰真实的用户目录。测试自己写文件一律经 open_under(临时根, 相对路径)。"""
import importlib.util
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-X", "utf8", "-B"]
PREFS = "# 偏好\n\n## 个人核心事实·必读层\n\n- 测试规矩：不要动测试目录\n"
STATUS = "# 现值\n\n- 套餐：测试值｜2026-12-29｜冒烟｜已确认\n"
PROMPT_HIT = "记一下：以后测试都走这个目录"  # 固定说法，必抓
# 与构建器 chain("antigravity", "SessionStart", ".") 的输出逐字相同；用于在真实 shell 里跑一遍回退链
AGY_SESSIONSTART_CMD = ('python3 -X utf8 "./runtime/run_hook.py" antigravity SessionStart'
                        ' || python -X utf8 "./runtime/run_hook.py" antigravity SessionStart'
                        ' || py -3 -X utf8 "./runtime/run_hook.py" antigravity SessionStart || echo {}')


def load_builder():
    spec = importlib.util.spec_from_file_location("build_plugin", str(REPO / "tools" / "build_plugin.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load_builder()


def open_under(root, rel, mode, newline="\n"):
    """在临时根之下打开一个文件。相对路径任何一段是 .. 或空、或本身是绝对路径，直接拒绝；
    再规范化并确认结果仍落在根里面，才打开。测试里所有自己写文件的地方都走这里。"""
    parts = str(rel).replace("\\", "/").split("/")
    if os.path.isabs(rel) or any(p in ("..", "") for p in parts):
        raise ValueError("非法相对路径：%r" % (rel,))
    base = os.path.realpath(str(root))
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise ValueError("路径越出 %s：%s" % (base, rel))
    if "w" in mode:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    return open(target, mode, encoding="utf-8", newline=newline)


def write_under(root, rel, text, newline="\n"):
    with open_under(root, rel, "w", newline) as f:
        f.write(text)
    return os.path.realpath(os.path.join(str(root), *str(rel).split("/")))


class Sandbox(unittest.TestCase):
    """临时家目录 + 临时工作区 + 临时隔离区 + 从构建结果落盘的核心包副本。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.ws = self.tmp / "ws"
        self.company = self.tmp / "company-zone"
        self.market = self.tmp / "market"
        for d in (self.home / ".agent-government" / "memory", self.ws, self.company, self.market):
            d.mkdir(parents=True)
        write_under(self.tmp, "home/.agent-government/memory/preferences.md", PREFS)
        write_under(self.tmp, "home/.agent-government/memory/status.md", STATUS)
        _, core, _, _, _ = B.build_all()
        for rel, data in core.items():
            B.write_under(str(self.market / B.CORE_DIR), rel, data)
        self.plugin = self.market / B.CORE_DIR

    def tearDown(self):
        self._tmp.cleanup()

    def env(self, bin_dir=None, only_bin=False, **extra):
        e = {k: v for k, v in os.environ.items() if not k.startswith("STATE_") and k != "AGENT_GOVERNMENT_PACKS"}
        e.update({"HOME": str(self.home), "USERPROFILE": str(self.home), "AGENT_GOVERNMENT_HOME": str(self.home / ".agent-government"),
                  "CLAUDE_PROJECT_DIR": str(self.ws), "ZCODE_PROJECT_DIR": str(self.ws),
                  "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"})
        path = os.environ.get("PATH", "")
        if bin_dir is not None:
            e["PATH"] = str(bin_dir) + (os.pathsep + path if not only_bin else "")
        e.update({k: str(v) for k, v in extra.items()})
        return e

    def run_py(self, script, args, env, payload=None, cwd=None):
        proc = subprocess.run(PY + [str(script)] + list(args), cwd=str(cwd or self.tmp), env=env,
                              input=json.dumps(payload).encode("utf-8") if payload is not None else b"",
                              capture_output=True, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8", "replace").strip(), proc.stderr.decode("utf-8", "replace")

    def hook(self, host, event, env, payload):
        return self.run_py(self.plugin / "runtime" / "run_hook.py", [host, event], env, payload)

    def stubs(self, with_python=True):
        """临时 bin：python3 是退出 9009 的空壳占位；with_python 时 python 指向当前解释器。"""
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        if os.name == "nt":
            write_under(self.tmp, "bin/python3.cmd", "@echo off\r\necho Python was not found; run without arguments to install from the "
                        "Microsoft Store, or disable this shortcut from Settings 1>&2\r\nexit /b 9009\r\n", newline="")
            if with_python:
                shutil.copy2(sys.executable, bin_dir / "python.exe")
        else:
            stub = Path(write_under(self.tmp, "bin/python3", "#!/bin/sh\necho 'python3: not usable' >&2\nexit 9009\n"))
            stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            if with_python:
                os.symlink(sys.executable, bin_dir / "python")
        return bin_dir


SESSION = "s-chain-1"  # 一条链路里三个事件用同一个会话编号，待处理标记才对得上


def zcode_payload(event, ws, **extra):
    return dict({"session_id": SESSION, "cwd": str(ws), "hook_event_name": event}, **extra)


def agy_payload(event, ws, **extra):
    return dict({"conversationId": SESSION, "workspacePaths": [str(ws)], "cwd": str(ws), "hookEventName": event}, **extra)


def run_chain(command, env, cwd, payload):
    """按 shell 的 || 语义逐段尝试：前一段非零退出才试下一段，都不行落到最后的 echo {}。
    不经真实 shell（跨平台、也不让测试依赖机器上的 shell 方言），每一段用参数列表直接起进程。
    可执行文件按 PATH 解析：Windows 上 CreateProcess 会先搜调用方程序所在目录，不显式解析就藏不住机器上的 python；
    解析到 .cmd/.bat 这类没有 shell 跑不起来的占位脚本，按失败处理。"""
    for alt in command.split(" || "):
        if alt.strip() == "echo {}":
            return 0, "{}"
        args = shlex.split(alt)
        exe = shutil.which(args[0], path=env.get("PATH", os.defpath))
        if exe is None or exe.lower().endswith((".cmd", ".bat")):
            continue
        try:
            proc = subprocess.run([exe] + args[1:], cwd=str(cwd), env=env, input=json.dumps(payload).encode("utf-8"),
                                  capture_output=True, timeout=120)
        except OSError:
            continue
        if proc.returncode == 0:
            return 0, proc.stdout.decode("utf-8", "replace").strip()
    return 1, ""


def host_command(sb, file, event):
    """从钩子定义里取出某个事件的命令串。反重力的 hooks.json 顶层是包名，ZCode/Claude 的顶层是 hooks。"""
    doc = json.loads((sb.plugin / file).read_text(encoding="utf-8"))
    if file == "hooks.json":
        return doc[B.CORE_DIR][event][0]["command"]
    return doc["hooks"][event][0]["hooks"][0]["command"]


def zcode_spec(sb, event):
    doc = json.loads((sb.plugin / "hooks" / "zcode-hooks.json").read_text(encoding="utf-8"))
    run = doc["hooks"][event][0]["hooks"][0]
    return run["command"], [a.replace("${ZCODE_PLUGIN_ROOT}", sb.plugin.as_posix()) for a in run["args"]]


def cmd_chain(sb, command, env, payload):
    """在真实的 cmd 里执行一条钩子命令串（Windows 专用）。
    整行作为原始命令行交给 cmd /c，不走参数列表——列表形式会把命令串里的双引号转义成 \\"，python 就打不开脚本了。"""
    cmdline = '"%s" /c "%s"' % (os.environ.get("COMSPEC", "cmd.exe"), command)
    proc = subprocess.run(cmdline, cwd=str(sb.plugin), env=env,
                          input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=120)
    return proc.returncode, proc.stdout.decode("utf-8", "replace").strip(), proc.stderr.decode("utf-8", "replace")


# ---------- GP-05 跨平台钩子解释器自举与 Fail-Open ----------

class GP05Interpreter(Sandbox):
    def test_probe_reports_three_candidates(self):
        code, out, _ = self.run_py(self.plugin / "runtime" / "run_hook.py", ["--probe"], self.env())
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual([c["cmd"] for c in report["candidates"]], ["python3", "python", "py -3"])
        self.assertTrue(report["current"]["ok"])
        self.assertIn("resolved", report)

    def test_stub_python3_falls_back_to_python_in_cmd_chain(self):
        """Windows：python3 是退出 9009 的商店空壳占位，真实 cmd 里跑 hooks.json 的整条命令串，回退到 python。"""
        if os.name != "nt":
            self.skipTest("只在 Windows 上模拟商店空壳")
        self.assertEqual(host_command(self, "hooks.json", "SessionStart"), AGY_SESSIONSTART_CMD)
        bin_dir = self.stubs()
        env = self.env(bin_dir)
        code, out, err = cmd_chain(self, AGY_SESSIONSTART_CMD, env, agy_payload("SessionStart", self.ws))
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"].startswith("[状态层自动注入"), err)

    def test_stub_python3_falls_back_to_python_in_sh_chain(self):
        """POSIX：python3 是退出 9009 的占位脚本，真实 sh 里跑 hooks.json 的整条命令串，回退到 python。"""
        if os.name == "nt":
            self.skipTest("POSIX 专用")
        bin_dir = self.stubs()
        proc = subprocess.run(["/bin/sh", "-c", AGY_SESSIONSTART_CMD], cwd=str(self.plugin), env=self.env(bin_dir),
                              input=json.dumps(agy_payload("SessionStart", self.ws)).encode("utf-8"),
                              capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("injectSteps", json.loads(proc.stdout.decode("utf-8")))

    def test_chain_emulation_falls_back_from_stub(self):
        bin_dir = self.stubs()
        code, out = run_chain(host_command(self, "hooks.json", "SessionStart"), self.env(bin_dir), self.plugin,
                              agy_payload("SessionStart", self.ws))
        self.assertEqual(code, 0)
        self.assertIn("injectSteps", json.loads(out))

    def test_chain_silent_when_no_interpreter_at_all(self):
        """PATH 里只有退出 9009 的 python3 占位、没有 python 也没有 py：整条链以 0 退出并输出 {}。"""
        bin_dir = self.stubs(with_python=False)
        if os.name == "nt":
            env = self.env(bin_dir, only_bin=True)
            system32 = os.path.join(os.environ.get("SystemRoot") or os.environ.get("WINDIR") or "", "System32")
            env["PATH"] = str(bin_dir) + os.pathsep + system32  # cmd 在 System32 下；找不到就让链路自己以 {} 收尾
            code, out, _ = cmd_chain(self, AGY_SESSIONSTART_CMD, env, agy_payload("SessionStart", self.ws))
            self.assertEqual((code, out), (0, "{}"))
        code, out = run_chain(AGY_SESSIONSTART_CMD, self.env(bin_dir, only_bin=True), self.plugin,
                              agy_payload("SessionStart", self.ws))
        self.assertEqual((code, out), (0, "{}"))

    def test_zcode_process_hook_with_stub_python3(self):
        bin_dir = self.stubs()
        command, args = zcode_spec(self, "SessionStart")
        proc = subprocess.run([command] + args, cwd=str(self.plugin), env=self.env(bin_dir),
                              input=json.dumps(zcode_payload("SessionStart", self.ws)).encode("utf-8"),
                              capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("additionalContext", json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"])

    def test_empty_run_under_half_second(self):
        env = self.env()
        payload = agy_payload("PreInvocation", self.ws, lastUserInput=PROMPT_HIT, invocationNum=3)
        samples = []
        for _ in range(3):
            started = time.perf_counter()
            code, out, _ = self.hook("antigravity", "PreInvocation", env, payload)
            samples.append(time.perf_counter() - started)
            self.assertEqual((code, out), (0, "{}"))
        self.assertLess(sorted(samples)[1], 0.5, "空载耗时 %.3fs" % sorted(samples)[1])

    def test_misuse_garbage_and_broken_runtime_fail_open(self):
        env = self.env()
        for args in ([], ["nope", "SessionStart"], ["zcode", "No_event"]):
            code, out, _ = self.run_py(self.plugin / "runtime" / "run_hook.py", args, env, {})
            self.assertEqual((code, out), (0, "{}"), args)
        proc = subprocess.run(PY + [str(self.plugin / "runtime" / "run_hook.py"), "zcode", "SessionStart"], env=env,
                              input=b"\xff\xfe not json", capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, "载荷不是 UTF-8 JSON 也要放行")
        json.loads(proc.stdout.decode("utf-8"))  # 输出必须是合法 JSON；读不懂的载荷按空载荷处理
        code, out, _ = self.hook("zcode", "SessionStart", env, {})  # 空载荷：没有会话编号，仍按环境里的工作区注入
        self.assertEqual(code, 0)
        self.assertIn("hookSpecificOutput", json.loads(out))
        shutil.rmtree(self.plugin / "runtime" / "state_hooks")
        code, out, _ = self.hook("zcode", "SessionStart", env, zcode_payload("SessionStart", self.ws))
        self.assertEqual((code, out), (0, "{}"), "状态层脚本丢了也要放行")

    def test_hook_never_leaves_cache_in_plugin(self):
        env = self.env()
        self.hook("zcode", "SessionStart", env, zcode_payload("SessionStart", self.ws))
        self.assertEqual([p for p in self.plugin.rglob("__pycache__")], [])


# ---------- GP-06 双形状钩子载荷端到端 ----------

class GP06Chains(Sandbox):
    def test_zcode_three_events(self):
        env = self.env()
        code, out, _ = self.hook("zcode", "SessionStart", env, zcode_payload("SessionStart", self.ws))
        doc = json.loads(out)
        self.assertEqual((code, doc["hookSpecificOutput"]["hookEventName"]), (0, "SessionStart"))
        self.assertIn("测试规矩：不要动测试目录", doc["hookSpecificOutput"]["additionalContext"])
        self.assertIn("套餐：测试值", doc["hookSpecificOutput"]["additionalContext"])
        code, out, _ = self.hook("zcode", "UserPromptSubmit", env, zcode_payload("UserPromptSubmit", self.ws, prompt=PROMPT_HIT))
        doc = json.loads(out)
        self.assertEqual(doc["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn("状态对账·程序提醒", doc["hookSpecificOutput"]["additionalContext"])
        self.assertIn("resolve --project", doc["hookSpecificOutput"]["additionalContext"])
        self.assertIn(SESSION, doc["hookSpecificOutput"]["additionalContext"], "提醒里要带会话编号")
        code, out, _ = self.hook("zcode", "Stop", env, zcode_payload("Stop", self.ws))
        doc = json.loads(out)
        self.assertTrue(doc["continue"])
        self.assertIn("尚未处理", doc["hookSpecificOutput"]["additionalContext"])

    def claude_chain(self, event, env, payload):
        command = host_command(self, os.path.join("hooks", "claude-hooks.json"), event)
        self.assertIn('"${CLAUDE_PLUGIN_ROOT}/runtime/run_hook.py"', command)
        return run_chain(command.replace("${CLAUDE_PLUGIN_ROOT}", self.plugin.as_posix()), env, self.plugin, payload)

    def test_claude_three_events_via_shell_chain(self):
        bin_dir = self.stubs()
        env = self.env(bin_dir, CLAUDE_PLUGIN_ROOT=self.plugin.as_posix())
        code, out = self.claude_chain("SessionStart", env, zcode_payload("SessionStart", self.ws))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["hookEventName"], "SessionStart")
        code, out = self.claude_chain("UserPromptSubmit", env, zcode_payload("UserPromptSubmit", self.ws, prompt=PROMPT_HIT))
        self.assertIn("状态对账", json.loads(out)["hookSpecificOutput"]["additionalContext"])
        code, out = self.claude_chain("Stop", env, zcode_payload("Stop", self.ws))
        doc = json.loads(out)
        self.assertEqual(doc["decision"], "block", "Claude Code 的 Stop 要用 decision:block 拦回")
        self.assertEqual(doc["hookSpecificOutput"]["hookEventName"], "Stop")
        code, out, _ = self.hook("claude", "Stop", env, zcode_payload("Stop", self.ws, stop_hook_active=True))
        self.assertEqual(out, "{}", "stop_hook_active 为真时不得再拦，防死循环")

    def test_antigravity_three_events_with_debounce_and_loop_guard(self):
        bin_dir = self.stubs()
        env = self.env(bin_dir)
        code, out = run_chain(host_command(self, "hooks.json", "SessionStart"), env, self.plugin,
                              agy_payload("SessionStart", self.ws))
        self.assertTrue(json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"].startswith("[状态层自动注入"))
        code, out = run_chain(host_command(self, "hooks.json", "PreInvocation"), env, self.plugin,
                              agy_payload("PreInvocation", self.ws, lastUserInput=PROMPT_HIT, invocationNum=0))
        self.assertIn("injectSteps", json.loads(out))
        code, out, _ = self.hook("antigravity", "PreInvocation", env,
                                 agy_payload("PreInvocation", self.ws, lastUserInput=PROMPT_HIT, invocationNum=3))
        self.assertEqual(out, "{}", "invocationNum > 0 不抓话")
        code, out = run_chain(host_command(self, "hooks.json", "Stop"), env, self.plugin,
                              agy_payload("Stop", self.ws, fullyIdle=True, terminationReason="NO_TOOL_CALL", continuationActive=False))
        self.assertEqual(json.loads(out)["decision"], "continue")
        code, out, _ = self.hook("antigravity", "Stop", env,
                                 agy_payload("Stop", self.ws, fullyIdle=True, terminationReason="NO_TOOL_CALL", continuationActive=True))
        self.assertEqual(out, "{}", "continuationActive 为真时不得再拦，防死循环")

    def test_antigravity_output_has_only_known_keys(self):
        env = self.env()
        for event, extra in (("SessionStart", {}), ("PreInvocation", {"lastUserInput": PROMPT_HIT, "invocationNum": 0}),
                             ("Stop", {"fullyIdle": True, "continuationActive": False})):
            _, out, _ = self.hook("antigravity", event, env, agy_payload(event, self.ws, **extra))
            doc = json.loads(out)
            self.assertFalse(set(doc) - {"injectSteps", "decision", "reason"}, "protojson 不认的键会让整个输出失效")
            for step in doc.get("injectSteps", []):
                self.assertEqual(set(step), {"systemMessage"})
                self.assertTrue(set(step["systemMessage"]) <= {"systemMessage", "metadata"})

    def test_plain_prompt_and_no_pending_pass_silently(self):
        env = self.env()
        self.hook("zcode", "SessionStart", env, zcode_payload("SessionStart", self.ws))  # 先有快照，后面才不补注现行表
        _, out, _ = self.hook("zcode", "UserPromptSubmit", env, zcode_payload("UserPromptSubmit", self.ws, prompt="帮我把这段话翻成英文"))
        self.assertEqual(out, "{}", "没命中词表不提醒")
        _, out, _ = self.hook("zcode", "Stop", env, zcode_payload("Stop", self.ws))
        self.assertEqual(out, "{}", "没有待处理标记不拦")

    def test_first_turn_without_session_start_refills_tables_once(self):
        env = self.env()
        _, out, _ = self.hook("zcode", "UserPromptSubmit", env, zcode_payload("UserPromptSubmit", self.ws, prompt="帮我翻一段话"))
        self.assertIn("跨窗口热刷新", json.loads(out)["hookSpecificOutput"]["additionalContext"], "没有快照的第一轮补注一次现行表")
        _, out, _ = self.hook("zcode", "UserPromptSubmit", env, zcode_payload("UserPromptSubmit", self.ws, prompt="再翻一段"))
        self.assertEqual(out, "{}", "快照已有，不再重复注入")


# ---------- GP-07 init 冷启动与幂等 ----------

class GP07Init(Sandbox):
    def bootstrap(self, args, env=None, payload=None):
        return self.run_py(self.plugin / "runtime" / "bootstrap.py", args, env or self.env(), payload, cwd=self.tmp)

    def home_arg(self):
        return ["--home", str(self.home / ".agent-government")]

    def test_init_creates_five_tables_and_directories_within_30s(self):
        started = time.perf_counter()
        code, out, err = self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        self.assertLess(time.perf_counter() - started, 30)
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        memory = self.home / ".agent-government" / "memory"
        for name in ("status-log.md", "pitfalls.md"):
            self.assertTrue((memory / name).is_file(), name)
            self.assertIn("memory/" + name, report["created"])
        self.assertEqual(sorted(report["kept"]), sorted(["memory/preferences.md", "memory/status.md"]), "预置的两份活表不能被动")
        self.assertTrue((self.ws / "PROGRESS.md").is_file())
        self.assertTrue((self.ws / "MEMORY.md").is_file())
        self.assertEqual(sorted(report["created"]), sorted(["memory/status-log.md", "memory/pitfalls.md", "PROGRESS.md", "MEMORY.md"]))
        self.assertIn("## 个人核心事实·必读层", (memory / "preferences.md").read_text(encoding="utf-8"))
        for sub in ("workflow", "protocol-runs", "backups", "knowledge"):
            self.assertTrue((self.ws / ".workspace-memory" / sub).is_dir(), sub)
        gov = json.loads((self.home / ".agent-government" / "governance-workspaces.json").read_text(encoding="utf-8"))
        self.assertEqual([w["path"] for w in gov["workspaces"]], [str(self.ws)])
        self.assertTrue(all(b"\r" not in p.read_bytes() for p in memory.glob("*.md")), "一律 LF")

    def test_init_never_overwrites_and_is_idempotent(self):
        write_under(self.tmp, "ws/MEMORY.md", "# 我自己的现行卡\n")
        write_under(self.tmp, "home/.agent-government/memory/status.md", STATUS)
        code, out, _ = self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertIn("MEMORY.md", report["kept"])
        self.assertIn("memory/status.md", report["kept"])
        self.assertNotIn("MEMORY.md", report["created"])
        self.assertEqual((self.ws / "MEMORY.md").read_text(encoding="utf-8"), "# 我自己的现行卡\n")
        self.assertEqual((self.home / ".agent-government" / "memory" / "status.md").read_text(encoding="utf-8"), STATUS)
        before = {p: p.read_bytes() for p in self.ws.rglob("*") if p.is_file()}
        code, out, _ = self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(report["created"], [], "第二次运行不该再建任何文件")
        self.assertEqual(report["directories_created"], [])
        self.assertEqual({p: p.read_bytes() for p in self.ws.rglob("*") if p.is_file()}, before)
        self.assertTrue(all(state == "kept" for state in report["registered"].values()), report["registered"])

    def test_exclude_registers_isolated_zone_and_hooks_skip_it(self):
        code, out, err = self.bootstrap(["init", "--workspace", str(self.ws), "--exclude", str(self.company)] + self.home_arg() + ["--json"])
        self.assertEqual(code, 0, err)
        gov = json.loads((self.home / ".agent-government" / "governance-workspaces.json").read_text(encoding="utf-8"))
        self.assertEqual([x["path"] for x in gov["excluded"]], [str(self.company)])
        env = self.env()
        for key in ("CLAUDE_PROJECT_DIR", "ZCODE_PROJECT_DIR"):  # 环境里的工作区优先于载荷，这里要让载荷说话
            env.pop(key, None)
        _, out, _ = self.hook("zcode", "UserPromptSubmit", env, {"session_id": "c1", "cwd": str(self.company),
                                                                 "hook_event_name": "UserPromptSubmit", "prompt": PROMPT_HIT})
        self.assertEqual(out, "{}", "隔离区不抓话")
        self.assertFalse((self.company / ".workspace-memory").exists(), "隔离区里不该落任何文件")
        self.assertFalse((self.home / ".agent-government" / "memory" / "user-said.md").exists(), "隔离区的原话不存档")
        _, out, _ = self.hook("antigravity", "SessionStart", env, {"conversationId": "c9", "workspacePaths": [str(self.company)],
                                                                  "cwd": str(self.company), "hookEventName": "SessionStart"})
        self.assertEqual(out, "{}", "隔离区不注入")

    def test_runtime_registry_only_on_flag(self):
        reg = self.plugin / "runtime" / "governance" / "workspaces.json"
        original = reg.read_bytes()
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        self.assertEqual(reg.read_bytes(), original, "默认不碰插件目录里的登记文件")
        code, out, _ = self.bootstrap(["init", "--workspace", str(self.ws), "--register-runtime"] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(report["registered"]["runtime/governance/workspaces.json"], "registered")
        data = json.loads(reg.read_text(encoding="utf-8"))
        self.assertIn(str(self.ws), [w["path"] for w in data["workspaces"]])
        self.assertEqual(len(data["workspaces"]), len({w["path"] for w in data["workspaces"]}), "重复登记不重复追加")
        code, out, _ = self.bootstrap(["init", "--workspace", str(self.ws), "--register-runtime"] + self.home_arg() + ["--json"])
        self.assertEqual(json.loads(out)["registered"]["runtime/governance/workspaces.json"], "kept")
        self.assertEqual([w["path"] for w in json.loads(reg.read_text(encoding="utf-8"))["workspaces"]].count(str(self.ws)), 1)

    def test_path_escape_is_rejected_and_usage_error_reported(self):
        """用户给的 --workspace 带 .. 会被规范化成绝对路径（这是合法用法）；但 bootstrap 内部所有按相对路径
        打开文件的地方都拒绝 .. 与绝对路径，不许越出家目录或工作区。"""
        spec = importlib.util.spec_from_file_location("bootstrap", str(self.plugin / "runtime" / "bootstrap.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        home = str(self.home / ".agent-government")
        for bad in ("../escape.md", "memory/../../escape.md", "/escape.md", "memory//escape.md"):
            with self.assertRaises(ValueError, msg=bad):
                mod.open_under(home, bad, "w")
            with self.assertRaises(ValueError, msg=bad):
                mod.create_file(home, bad, "x")
        self.assertEqual([p.name for p in self.tmp.rglob("escape.md")], [])
        code, out, err = self.bootstrap(["init", "--workspace"] + self.home_arg())
        self.assertEqual(code, 2)
        self.assertIn("后面要给目录", err)

    def test_init_without_workspace_only_builds_global_tables(self):
        code, out, _ = self.bootstrap(["init"] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertIsNone(report["workspace"])
        self.assertEqual(sorted(report["created"]), sorted("memory/" + n for n in ("status-log.md", "pitfalls.md")))


# ---------- GP-08 doctor 核心与衍生包联合体检 ----------

class GP08Doctor(Sandbox):
    def bootstrap(self, args, env=None):
        return self.run_py(self.plugin / "runtime" / "bootstrap.py", args, env or self.env(), cwd=self.tmp)

    def home_arg(self):
        return ["--home", str(self.home / ".agent-government")]

    def fake_pack(self, name, doctor_body=None):
        base = "market/" + name
        write_under(self.tmp, base + "/pack-meta.json", json.dumps({"name": name, "version": "0.5.0", "skills": ["x"]}, indent=1))
        write_under(self.tmp, base + "/skills/x/SKILL.md", "---\nname: x\ndescription: 示例\n")
        if doctor_body is not None:
            write_under(self.tmp, base + "/doctor.py", doctor_body)
        return self.tmp / base

    def test_doctor_before_init_is_red_after_init_is_green(self):
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertTrue(any("缺 PROGRESS.md" in p for p in report["problems"]))
        self.assertTrue(report["python"]["ok"])
        self.assertEqual(set(report["hooks"]["mounts"]), {"zcode", "claude", "antigravity"})
        self.assertTrue(any("钩子未挂" in w for w in report["warnings"]), "没装钩子只是黄牌")
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(code, 0, report)
        self.assertTrue(report["ok"])
        for name in ("preferences.md", "status.md", "pitfalls.md", "PROGRESS.md", "MEMORY.md"):
            self.assertTrue(report["tables"][name]["exists"], name)
        self.assertTrue(report["python"]["version"].startswith("3."))

    def test_doctor_merges_pack_doctors_and_yellows_for_missing_optional(self):
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        self.fake_pack("gov-pack-ok", 'import json\nprint(json.dumps({"pack": "gov-pack-ok", "status": "ok", "checks": []}))\n')
        self.fake_pack("gov-pack-warn", 'import json\nprint(json.dumps({"pack": "gov-pack-warn", "status": "warn", "checks": '
                       '[{"name": "XMind 桌面端", "kind": "optional", "status": "warn", "detail": "未找到", "hint": "装 XMind"}]}))\n')
        self.fake_pack("gov-pack-plain")
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(code, 0, "缺可选依赖是黄牌，不该让体检变红")
        packs = {p["pack"]: p for p in report["packs"]}
        self.assertEqual(set(packs), {"gov-pack-ok", "gov-pack-warn", "gov-pack-plain"})
        self.assertEqual(packs["gov-pack-warn"]["status"], "warn")
        self.assertEqual(packs["gov-pack-warn"]["checks"][0]["name"], "XMind 桌面端")
        self.assertIn("无体检脚本", packs["gov-pack-plain"]["note"])
        self.assertTrue(any("XMind 桌面端" in w for w in report["warnings"]))

    def test_doctor_pack_crash_or_missing_required_is_red(self):
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        self.fake_pack("gov-pack-crash", 'raise RuntimeError("boom")\n')
        self.fake_pack("gov-pack-need", 'import json\nprint(json.dumps({"pack": "gov-pack-need", "status": "fail", "checks": '
                       '[{"name": "Playwright", "kind": "required", "status": "fail", "detail": "未安装"}]}))\n')
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(code, 1)
        packs = {p["pack"]: p for p in report["packs"]}
        self.assertEqual(packs["gov-pack-crash"]["status"], "error")
        self.assertIn("RuntimeError", packs["gov-pack-crash"]["error"])
        self.assertTrue(any("缺必需项 Playwright" in p for p in report["problems"]))

    def test_doctor_finds_packs_via_flag_and_env(self):
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        pack = self.fake_pack("gov-pack-movable", 'import json\nprint(\'{"pack": "gov-pack-movable", "status": "ok"}\')\n')
        elsewhere = self.tmp / "installed-packs" / "gov-pack-movable"
        elsewhere.parent.mkdir()
        shutil.move(str(pack), str(elsewhere))
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws), "--packs", str(elsewhere.parent)] + self.home_arg() + ["--json"])
        self.assertEqual([p["pack"] for p in json.loads(out)["packs"]], ["gov-pack-movable"])
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"],
                                      env=self.env(AGENT_GOVERNMENT_PACKS=str(elsewhere)))
        self.assertEqual([p["pack"] for p in json.loads(out)["packs"]], ["gov-pack-movable"])

    def test_doctor_and_status_see_install_registry(self):
        self.bootstrap(["init", "--workspace", str(self.ws), "--exclude", str(self.company)] + self.home_arg() + ["--json"])
        pack = self.fake_pack("gov-pack-x", 'import json\nprint(\'{"pack": "gov-pack-x", "status": "ok"}\')\n')
        write_under(self.tmp, "home/.agent-government/installs.json", json.dumps({
            "zcode": {"packages": {B.CORE_DIR: str(self.plugin), "gov-pack-x": str(pack)}}}, indent=1))
        code, out, _ = self.bootstrap(["status", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        report = json.loads(out)
        self.assertEqual(report["installs"], ["zcode"])
        self.assertTrue(report["mounts"]["zcode"]["installed"])
        self.assertFalse(report["mounts"]["claude"]["installed"])
        self.assertEqual(report["excluded"], [str(self.company)])
        self.assertIn("gov-pack-x", report["packs"])
        code, out, _ = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg() + ["--json"])
        self.assertTrue(json.loads(out)["hooks"]["mounts"]["zcode"]["installed"])

    def test_text_output_mentions_core_and_packs(self):
        self.bootstrap(["init", "--workspace", str(self.ws)] + self.home_arg())
        self.fake_pack("gov-pack-ok", 'import json\nprint(json.dumps({"pack": "gov-pack-ok", "status": "ok", "checks": []}))\n')
        code, out, err = self.bootstrap(["doctor", "--workspace", str(self.ws)] + self.home_arg())
        self.assertEqual(code, 0, err)
        for word in ("Python", "钩子解释器", "preferences.md", "MEMORY.md", "gov-pack-ok", "黄牌", "体检：通过"):
            self.assertIn(word, out)
        code, out, _ = self.bootstrap(["status", "--workspace", str(self.ws)] + self.home_arg())
        self.assertIn("已装衍生包：gov-pack-ok", out)
        code, out, _ = self.bootstrap(["probe"])
        self.assertEqual(code, 0)
        self.assertIn("钩子可用解释器", out)


if __name__ == "__main__":
    unittest.main()
