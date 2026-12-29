# -*- coding: utf-8 -*-
"""初始化、体检与现状（核心包命令行）。纯标准库，只读外部软件，不安装、不改系统设置。

用法：
    python -X utf8 bootstrap.py init   [--workspace 目录] [--exclude 目录 ...] [--home 目录] [--register-runtime] [--json]
    python -X utf8 bootstrap.py doctor [--workspace 目录] [--packs 目录 ...] [--json]
    python -X utf8 bootstrap.py status [--workspace 目录] [--json]
    python -X utf8 bootstrap.py probe  [--json]

init   建五表与目录：全局活表（偏好、现值、现值流水、坑表）落在家目录，台账与现行卡落在工作区根，
       再建 .workspace-memory/ 的四个子目录；--exclude 把公司或共享目录登记为隔离区（钩子对它不读不写）。
       已有文件一律跳过，重复运行安全。治理登记只增不删。
       --register-runtime 另把工作区登记进 runtime/governance/（八阶段调度程序读它）；这会改插件目录里的
       文件，所以只在需要跑八阶段、且插件目录可写时加。
doctor 核心五表是否就位、Python 版本、钩子解释器与三端挂载状态，再调用已装衍生包的 doctor.py --json 汇总。
status 看现状：家目录、五表、隔离区、已装衍生包与挂载。
probe  解释器探测：python3 / python / py -3 哪个真能跑（Windows 上 python3 常是商店空壳）。

家目录默认 ~/.agent-government，环境变量 AGENT_GOVERNMENT_HOME 或 --home 可改。
退出码：init/status 0 成功、2 用法错误；doctor 0 没有红牌、1 有红牌（黄牌不算）、2 用法错误。
文件读写一律经 open_under(根目录, 相对路径)：相对路径任何一段是 .. 或空都拒绝，规范化后必须仍落在根目录内；
init 只用独占模式 x 新建，绝不覆盖已有文件。"""
import datetime
import glob
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True

HOME_ENV = "AGENT_GOVERNMENT_HOME"
MIN_PYTHON = (3, 11)
CORE_NAME = "agent-government-core"
GLOBAL_TABLES = ("preferences.md", "status.md", "status-log.md", "pitfalls.md")  # 偏好活表、现值活表、现值流水、坑表
WORKSPACE_TABLES = ("PROGRESS.md", "MEMORY.md")                                    # 台账、现行卡
FIVE_TABLES = ("preferences.md", "status.md", "pitfalls.md", "PROGRESS.md", "MEMORY.md")
WORKSPACE_DIRS = ("workflow", "protocol-runs", "backups", "knowledge")
MOUNT_HINTS = {
    "antigravity": "插件管理里启用 customization://agent-government-core",
    "zcode": "设置 → 插件 里启用 agent-government-core",
    "claude": "/plugin 启用 agent-government-core",
}


def today():
    return datetime.date.today().isoformat()


def emit(obj):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def gov_home(explicit=None):
    return os.path.abspath(os.path.expanduser(explicit or os.environ.get(HOME_ENV)
                                              or os.path.join("~", ".agent-government")))


def runtime_dir():
    """本包的 runtime 目录（governance 登记文件就在它下面）。"""
    return os.path.dirname(os.path.abspath(__file__))


# ---------- 起始内容 ----------

STARTERS = {
    "preferences.md": "# 个人核心事实与偏好（全局活表，≤80 行；一行一条，同名原地覆盖）\n\n"
                      "## 个人核心事实·必读层\n\n"
                      "格式：- 规则名：现行口径｜YYYY-MM-DD｜依据。一律通过 state_store.py rule 写入，不手写长篇。\n",
    "status.md": "# 客观现值活表（全局，≤120 行；只存现在的值，旧值退入流水）\n\n"
                 "格式：- 事项：现值｜YYYY-MM-DD｜依据｜已确认或待确认。一律通过 state_store.py set 写入。\n",
    "status-log.md": "# 现值变更流水（state_store.py set / rule 自动追加，只追加）\n",
    "pitfalls.md": "# 坑表（全局技术坑账，只追加；一次记录，永久复用）\n\n"
                   "条目格式：- YYYY-MM-DD（工具，主题）：现象一句话＋根因＋已验证的解法（含替代路径或命令）。\n",
}


def workspace_starters(workspace):
    name = os.path.basename(os.path.normpath(workspace)) or workspace
    progress = (
        "# 任务台账（%s，只追加，不改旧行；单行 ≤500 字，细节落单独文件）\n\n"
        "| 日期（北京时间） | 工具 | 任务 | 结果 |\n|---|---|---|---|\n"
        "| %s | 官制初始化 | bootstrap init 建立本区台账、现行卡与工作目录 | 已建：PROGRESS.md、MEMORY.md、"
        ".workspace-memory/ 下四个子目录；已有文件未动 |\n" % (name, today()))
    memory = (
        "# 本工作区共享记忆（现行卡：原地维护，≤60 行）\n\n"
        "工作区：%s\n\n"
        "只存本区当前仍然有效的架构、路径、项目定案和本区专属约束；过程细节留台账。"
        "跨区现值查全局现值活表，长期红线查偏好活表。\n\n"
        "## 本区现行架构与事实\n\n- （待补）\n\n"
        "## 待办与交接\n\n- 任务明细查本区台账末尾与 `.workspace-memory/continuity.json`。\n\n"
        "<!-- continuity-index-v1 -->\n"
        "当前事项的就地定位索引：`.workspace-memory/continuity.json`。先核对索引中的来源散列，再回读原文；"
        "候选事项不等于已确认未完成，索引不代替原件。\n"
        "<!-- /continuity-index-v1 -->\n" % os.path.abspath(workspace))
    return {"PROGRESS.md": progress, "MEMORY.md": memory}


# ---------- 受控文件操作：校验与打开写在同一个函数里 ----------

def open_under(root, rel, mode):
    """在 root 之下打开一个文件。相对路径任何一段是 .. 或空、或本身是绝对路径，直接拒绝；
    再规范化并确认结果仍落在 root 里面，才打开。本文件所有读写都走这里。"""
    parts = str(rel).replace("\\", "/").split("/")
    if os.path.isabs(rel) or any(p in ("..", "") for p in parts):
        raise ValueError("非法相对路径：%r" % (rel,))
    base = os.path.realpath(os.path.expanduser(str(root)))
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise ValueError("路径越出 %s：%s" % (base, rel))
    if "w" in mode or "x" in mode:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    return open(target, mode, encoding="utf-8", newline="\n")


def resolve_under(root, rel):
    """只解析不打开：同 open_under 的校验，返回规范化后的绝对路径。"""
    parts = str(rel).replace("\\", "/").split("/")
    if os.path.isabs(rel) or any(p in ("..", "") for p in parts):
        raise ValueError("非法相对路径：%r" % (rel,))
    base = os.path.realpath(os.path.expanduser(str(root)))
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise ValueError("路径越出 %s：%s" % (base, rel))
    return target


def create_file(root, name, text):
    """root 下 name 不存在才新建，用独占模式 x 创建（存在即报错，绝不会覆盖）。返回是否新建。"""
    try:
        with open_under(root, name, "r"):
            return False
    except FileNotFoundError:
        pass
    with open_under(root, name, "x") as f:
        f.write(text)
    return True


def read_json(root, name, default):
    """读 root 下一个 JSON 对象；文件不存在返回 default 的副本。"""
    try:
        with open_under(root, name, "r") as f:
            data = json.load(f)
    except FileNotFoundError:
        return json.loads(json.dumps(default))
    return data if isinstance(data, dict) else json.loads(json.dumps(default))


def write_json_merged(root, name, default, merge):
    """读出 JSON（没有就按 default），交给 merge 增补条目；有变化才原子写回。返回是否写了。"""
    data = read_json(root, name, default)
    if not merge(data):
        return False
    with open_under(root, name + ".tmp", "w") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(resolve_under(root, name + ".tmp"), resolve_under(root, name))
    return True


def file_info(root, name):
    """文件是否存在、行数、字节数、修改时间。"""
    target = resolve_under(root, name)
    if not os.path.isfile(target):
        return {"path": target, "exists": False, "lines": 0, "bytes": 0, "modified": None}
    with open_under(root, name, "r") as f:
        text = f.read()
    return {"path": target, "exists": True, "lines": text.count("\n"), "bytes": len(text.encode("utf-8")),
            "modified": datetime.datetime.fromtimestamp(os.path.getmtime(target)).strftime("%Y-%m-%d %H:%M")}


def same_path(a, b):
    return os.path.normcase(os.path.realpath(os.path.expanduser(str(a)))) == \
        os.path.normcase(os.path.realpath(os.path.expanduser(str(b))))


def append_unique(items, item, key="path"):
    """列表里没有同路径的条目才追加；返回是否有变化。"""
    for old in items:
        if isinstance(old, dict) and same_path(old.get(key, ""), item[key]):
            return False
    items.append(item)
    return True


EXCLUDED_REASON = "公司或共享工作区：保持原体系，不接入个人治理"


# ---------- init ----------

def register_gov(home, workspace, excludes):
    """治理配置：家目录下的 governance-workspaces.json（钩子读它判隔离区）；只增不删。"""
    def merge(data):
        changed = False
        data.setdefault("schema", 1)
        data.setdefault("workspaces", [])
        data.setdefault("excluded", [])
        if workspace:
            changed = append_unique(data["workspaces"], {"path": workspace, "name": os.path.basename(os.path.normpath(workspace))}) or changed
        for exc in excludes:
            changed = append_unique(data["excluded"], {"path": exc, "reason": EXCLUDED_REASON}) or changed
        return changed
    wrote = write_json_merged(home, "governance-workspaces.json", {"schema": 1, "workspaces": [], "excluded": []}, merge)
    return {"home/governance-workspaces.json": "registered" if wrote else "kept"}


def register_runtime(workspace, excludes):
    """八阶段调度程序读的登记文件在 runtime/governance/ 下：工作区进 workspaces.json，隔离区进接入策略。
    插件目录只读或文件损坏时如实记下，不影响其余步骤。"""
    report = {}

    def merge_ws(data):
        data.setdefault("workspaces", [])
        return append_unique(data["workspaces"], {"path": workspace, "name": os.path.basename(os.path.normpath(workspace))})

    def merge_ex(data):
        data.setdefault("schema", 1)
        data.setdefault("workspaces", [])
        data.setdefault("excluded", [])
        changed = False
        for exc in excludes:
            changed = append_unique(data["excluded"], {"path": exc, "reason": EXCLUDED_REASON}) or changed
        return changed

    for name, default, merge in (("workspaces.json", {"workspaces": [], "global_rules": [], "memory_root": ""}, merge_ws),
                                 ("governance-workspaces.json", {"schema": 1, "workspaces": [], "excluded": []}, merge_ex)):
        try:
            wrote = write_json_merged(runtime_dir(), "governance/" + name, default, merge)
            report["runtime/governance/" + name] = "registered" if wrote else "kept"
        except (OSError, ValueError) as exc:
            report["runtime/governance/" + name] = "skipped: %s" % type(exc).__name__
    return report


def do_init(workspace, excludes, home, register=False):
    workspace = os.path.abspath(os.path.expanduser(workspace)) if workspace else None
    excludes = [os.path.abspath(os.path.expanduser(x)) for x in excludes]
    created, kept, made = [], [], []
    for name in GLOBAL_TABLES:
        (created if create_file(home, "memory/" + name, STARTERS[name]) else kept).append("memory/" + name)
    if workspace:
        for name, text in workspace_starters(workspace).items():
            (created if create_file(workspace, name, text) else kept).append(name)
        for sub in WORKSPACE_DIRS:
            path = resolve_under(workspace, ".workspace-memory/" + sub)
            if not os.path.isdir(path):
                os.makedirs(path, exist_ok=True)
                made.append(".workspace-memory/" + sub)
    registered = {}
    if workspace or excludes:
        registered.update(register_gov(home, workspace, excludes))
    # 八阶段调度程序的登记文件在插件目录里：只有用户明确要求（--register-runtime）才写，免得一跑就把克隆的仓库弄脏
    if register and workspace:
        registered.update(register_runtime(workspace, excludes))
    return {"ok": True, "home": home, "workspace": workspace, "created": created, "kept": kept,
            "directories_created": made, "excluded": excludes, "registered": registered}


# ---------- 体检 ----------

def installed_registry(home):
    """install.py 写的安装登记：{端: {packages: {包名: 安装路径}}}。没有就空。"""
    return read_json(home, "installs.json", {})


def manifest_of(host):
    return {"antigravity": "plugin.json", "zcode": ".zcode-plugin/plugin.json", "claude": ".claude-plugin/plugin.json"}[host]


def mounts(home):
    """三端各自装了核心包没有：先看安装登记，再探各端的默认插件位置。"""
    reg = installed_registry(home)
    user = os.path.expanduser("~")
    patterns = {
        "antigravity": [os.path.join(user, ".gemini", "config", "plugins", CORE_NAME)],
        "zcode": [os.path.join(user, ".zcode", "plugins", "agent-government", CORE_NAME),
                  os.path.join(user, ".zcode", "cli", "plugins", "cache", "*", CORE_NAME, "*"),
                  os.path.join(user, ".zcode", "cli", "plugins", "cache", "*", "*", CORE_NAME)],
        "claude": [os.path.join(user, ".claude", "plugins", "agent-government", CORE_NAME),
                   os.path.join(user, ".claude", "plugins", "cache", "*", CORE_NAME, "*"),
                   os.path.join(user, ".claude", "plugins", "*", CORE_NAME)],
    }
    out = {}
    for host in ("zcode", "claude", "antigravity"):
        found = [p for p in (reg.get(host, {}).get("packages") or {}).values()
                 if isinstance(p, str) and os.path.isfile(os.path.join(p, manifest_of(host)))]
        if not found:
            for pattern in patterns[host]:
                found = [p for p in sorted(glob.glob(pattern)) if os.path.isfile(os.path.join(p, manifest_of(host)))]
                if found:
                    break
        out[host] = {"installed": bool(found), "path": found[0] if found else None,
                     "hint": None if found else MOUNT_HINTS[host]}
    return out, reg


def discover_packs(home, extra):
    """已装衍生包目录（都带 pack-meta.json）：安装登记 → 核心包旁边的 gov-pack-* → --packs → 环境变量。"""
    found = []

    def add(path):
        path = os.path.abspath(os.path.expanduser(path))
        if os.path.isfile(os.path.join(path, "pack-meta.json")) and path not in found:
            found.append(path)

    for host in installed_registry(home).values():
        for name, path in (host.get("packages") or {}).items():
            if isinstance(path, str) and name.startswith("gov-pack-"):
                add(path)
    for path in sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(runtime_dir())), "gov-pack-*"))):
        add(path)
    bases = list(extra) + [p for p in os.environ.get("AGENT_GOVERNMENT_PACKS", "").split(os.pathsep) if p.strip()]
    for base in bases:
        base = os.path.abspath(os.path.expanduser(base))
        add(base)
        for path in sorted(glob.glob(os.path.join(base, "gov-pack-*"))):
            add(path)
    return found


def run_pack_doctor(pack):
    """调用衍生包的 doctor.py --json；缺可选依赖是黄牌，脚本自身出错记 error，不让它崩掉体检。"""
    meta = read_json(pack, "pack-meta.json", {})
    base = {"pack": meta.get("name") or os.path.basename(pack), "version": meta.get("version"),
            "path": pack, "status": "ok", "checks": [], "error": None}
    try:
        script = resolve_under(pack, "doctor.py")
        if not os.path.isfile(script):
            base["note"] = "无体检脚本（纯 Markdown 包）"
            return base
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", script, "--json"], cwd=pack,
                              capture_output=True, text=True, encoding="utf-8", timeout=15)
        lines = proc.stdout.strip().splitlines()
        data = json.loads(lines[-1]) if lines else {}
        if not isinstance(data, dict) or not data.get("status"):
            tail = proc.stderr.strip().splitlines()
            raise ValueError("输出里没有带 status 的 JSON%s" % ("；stderr 末行：" + tail[-1][:200] if tail else ""))
        base.update({"status": data["status"], "checks": data.get("checks") or [],
                     "error": data.get("error") or (None if proc.returncode == 0 else "退出码 %d" % proc.returncode)})
    except subprocess.TimeoutExpired:
        base.update({"status": "error", "error": "超过 15 秒未返回"})
    except (OSError, ValueError) as exc:
        base.update({"status": "error", "error": "%s: %s" % (type(exc).__name__, exc)})
    return base


def python_check():
    sys.path.insert(0, runtime_dir())
    import run_hook
    probe = run_hook.probe_report()
    version = probe["current"]["version"]
    return {"version": version, "path": sys.executable, "min": "%d.%d" % MIN_PYTHON,
            "ok": run_hook.version_tuple(version) >= MIN_PYTHON, "probe": probe}


def table_infos(workspace, home):
    missing = {"path": None, "exists": None, "lines": 0, "bytes": 0, "modified": None}
    tables = {name: file_info(home, "memory/" + name) for name in GLOBAL_TABLES}
    for name in WORKSPACE_TABLES:
        tables[name] = file_info(workspace, name) if workspace else dict(missing)
    return tables


def do_doctor(workspace, home, extra_packs):
    workspace = os.path.abspath(os.path.expanduser(workspace)) if workspace else None
    tables = table_infos(workspace, home)
    py = python_check()
    mount, _ = mounts(home)
    packs = [run_pack_doctor(p) for p in discover_packs(home, extra_packs)]
    problems, warnings = [], []
    if not py["ok"]:
        problems.append("Python %s 低于 %s" % (py["version"], py["min"]))
    if py["probe"]["resolved"] is None:
        problems.append("python3 / python / py -3 都跑不起来：钩子会静默放行；请装 Python，或用 install.py 指定解释器")
    for name in GLOBAL_TABLES + WORKSPACE_TABLES:
        if tables[name]["exists"] is False:
            problems.append("缺 %s（跑 bootstrap.py init）" % name)
        elif tables[name]["exists"] is None:
            warnings.append("未指定工作区，%s 未检" % name)
    if not any(m["installed"] for m in mount.values()):
        warnings.append("三端都没发现核心包：技能可用，钩子未挂（启动注入与收尾对账不生效）")
    for pack in packs:
        if pack["status"] in ("fail", "error"):
            problems.append("%s 体检 %s%s" % (pack["pack"], pack["status"], "：" + str(pack["error"]) if pack["error"] else ""))
        elif pack["status"] == "warn":
            missing = [c.get("name") for c in pack["checks"] if c.get("status") in ("warn", "fail")]
            warnings.append("%s 缺可选依赖：%s" % (pack["pack"], "、".join(str(x) for x in missing) or "见明细"))
        for check in pack["checks"]:
            if check.get("kind") == "required" and check.get("status") == "fail":
                problems.append("%s 缺必需项 %s" % (pack["pack"], check.get("name")))
    return {"ok": not problems, "home": home, "workspace": workspace, "python": py, "tables": tables,
            "hooks": {"mounts": mount, "resolved_interpreter": py["probe"]["resolved"]},
            "packs": packs, "problems": problems, "warnings": warnings}


# ---------- 现状 ----------

def do_status(workspace, home):
    workspace = os.path.abspath(os.path.expanduser(workspace)) if workspace else None
    gov = read_json(home, "governance-workspaces.json", {})
    mount, reg = mounts(home)

    def paths(key):
        return [x.get("path") if isinstance(x, dict) else x for x in gov.get(key) or []]

    return {"home": home, "workspace": workspace, "tables": table_infos(workspace, home),
            "excluded": paths("excluded"), "workspaces": paths("workspaces"),
            "mounts": mount, "installs": sorted(reg.keys()),
            "packs": [os.path.basename(p) for p in discover_packs(home, [])]}


# ---------- 输出 ----------

def mark(ok):
    return "√" if ok else "×"


def print_init(r):
    print("家目录：%s" % r["home"])
    print("工作区：%s" % (r["workspace"] or "（未指定，只建全局活表）"))
    for name in r["created"]:
        print("  新建 %s" % name)
    for name in r["kept"]:
        print("  已有 %s（未动）" % name)
    for name in r["directories_created"]:
        print("  新建目录 %s" % name)
    for exc in r["excluded"]:
        print("  隔离区 %s" % exc)
    for path, state in sorted(r["registered"].items()):
        print("  登记 %s：%s" % (path, state))
    if r["kept"]:
        print("重复运行安全：已有文件一律跳过。")


def print_doctor(r):
    print("Python %s（需 %s+）%s｜钩子解释器：%s" % (
        r["python"]["version"], r["python"]["min"], mark(r["python"]["ok"]),
        r["hooks"]["resolved_interpreter"] or "无"))
    for host, m in sorted(r["hooks"]["mounts"].items()):
        print("  %-11s %s %s" % (host, mark(m["installed"]), m["path"] or m["hint"]))
    for name in FIVE_TABLES:
        t = r["tables"][name]
        print("  %-16s %s" % (name, "未检" if t["exists"] is None else ("有 %d 行" % t["lines"] if t["exists"] else "缺")))
    for pack in r["packs"]:
        print("  衍生包 %s：%s%s" % (pack["pack"], pack["status"], ("（%s）" % pack["error"]) if pack["error"] else ""))
        for c in pack["checks"]:
            print("      [%s/%s] %s %s" % (c.get("kind", "?"), c.get("status", "?"), c.get("name", ""), c.get("detail", "") or ""))
    for w in r["warnings"]:
        print("  黄牌 " + w)
    for p in r["problems"]:
        print("  红牌 " + p)
    print("体检：%s（红牌 %d，黄牌 %d）" % ("通过" if r["ok"] else "有问题", len(r["problems"]), len(r["warnings"])))


def print_status(r):
    print("家目录：%s｜工作区：%s" % (r["home"], r["workspace"] or "（未指定）"))
    for name in FIVE_TABLES:
        t = r["tables"][name]
        print("  %-16s %s" % (name, ("%d 行，改于 %s" % (t["lines"], t["modified"])) if t["exists"] else "缺"))
    print("  隔离区：%s" % ("、".join(r["excluded"]) or "无"))
    print("  已装衍生包：%s" % ("、".join(r["packs"]) or "无"))
    print("  钩子挂载：%s" % "，".join("%s %s" % (h, mark(m["installed"])) for h, m in sorted(r["mounts"].items())))


USAGE = __doc__.split("用法：", 1)[1].split("家目录默认", 1)[0].strip()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, args = argv[0], argv[1:]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]

    def opt(name):
        """取一个选项的值；选项后面缺值或紧跟另一个选项，按用法错误处理，不把选项名吞成路径。"""
        if name in args:
            i = args.index(name)
            if i + 1 >= len(args) or args[i + 1].startswith("--"):
                raise ValueError("%s 后面要给目录" % name)
            return args[i + 1]
        return None

    def opt_all(name):
        return [args[i + 1] for i, a in enumerate(args) if a == name and i + 1 < len(args) and not args[i + 1].startswith("--")]

    try:
        home = gov_home(opt("--home"))
        if cmd == "probe":
            result = python_check()["probe"]
            if as_json:
                emit(result)
            else:
                print("当前 %s %s" % (result["current"]["version"], result["current"]["path"]))
                for info in result["candidates"]:
                    print("  %-6s %s %s" % (info["cmd"], mark(info["ok"]), info["version"] or ("退出码 %s" % info["code"])))
                print("钩子可用解释器：%s" % (result["resolved"] or "无（钩子将静默放行）"))
            return 0
        if cmd == "init":
            result = do_init(opt("--workspace"), opt_all("--exclude"), home, "--register-runtime" in args)
            if as_json:
                emit(result)
            else:
                print_init(result)
            return 0
        if cmd == "doctor":
            result = do_doctor(opt("--workspace"), home, opt_all("--packs"))
            if as_json:
                emit(result)
            else:
                print_doctor(result)
            return 0 if result["ok"] else 1
        if cmd == "status":
            result = do_status(opt("--workspace"), home)
            if as_json:
                emit(result)
            else:
                print_status(result)
            return 0
    except (ValueError, OSError) as exc:
        if as_json:
            emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        else:
            print("[用法或环境] %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
            print(USAGE, file=sys.stderr)
        return 2
    print("未知命令：%s" % cmd, file=sys.stderr)
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
