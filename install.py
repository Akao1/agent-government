#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent-government 一键安装 / 校验 / 卸载（纯标准库，不需要任何第三方包）。

从仓库里已构建好的 plugins/agent-government-core/ 与 packs/gov-pack-*/ 出发，按宿主投递：

  python install.py install --core [--pack <短名|all>] --target <端> [--home <目录>] [--with-native-agents] [--dry-run]
  python install.py verify [--target <端>] [--home <目录>]
  python install.py uninstall --core [--pack <短名|all>] --target <端> [--home <目录>] [--dry-run]
  python install.py list

六端（--target）：
  claude       插件拷到 ~/.claude/plugins/agent-government/<包名>/，同目录出 .claude-plugin/marketplace.json；
               由用户按打印的指引登记本地市场（本脚本不改宿主自己的插件登记文件）
  zcode        插件拷到 ~/.zcode/plugins/agent-government/<包名>/（钩子改用当前解释器的绝对路径），
               同目录出 marketplace.json；由用户在界面里添加市场后安装
  antigravity  插件拷到 ~/.gemini/config/plugins/<包名>/，打印 customization://<包名> 启用指引；不改 config.json
  cursor       降级投递：核心规则与各技能写成 ~/.cursor/rules/*.mdc（不带钩子、脚本与参考文件）
  dsh          降级投递：核心规则写到 ~/.dsh/rules/，技能整目录拷到 ~/.dsh/skills/
  codex        降级投递：核心规则写到 ~/.codex/rules/，技能整目录拷到 ~/.agents/skills/

--home 默认取当前用户主目录（测试时覆写 HOME / USERPROFILE 即隔离）。安装登记写在
<home>/.agent-government/installs.json。被覆盖的既有文件先备份到 <home>/.agent-government/backups/<时间戳>/，
uninstall 逐字节复原；本脚本创建的空目录卸载时一并移除。
只写上面列到的位置，不碰宿主自身的任何配置文件与插件登记。
退出码：0 成功；1 校验有不一致；2 用法错误、环境不全或写入失败。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

CORE = "agent-government-core"
TARGETS = ("claude", "zcode", "antigravity", "cursor", "dsh", "codex")
PLUGIN_HOSTS = ("claude", "zcode", "antigravity")
MARKET = "agent-government-local"
SKIP_DIRS = ("__pycache__", ".mimosa", ".git")
SKIP_SUFFIX = (".pyc", ".pyo")
AGENT_CONTRACTS = ("grand-secretary", "investigator", "reviewer", "censor", "dali-reviewer", "historian", "case-recheck")
# --with-native-agents 写进 agents/*.md 的工具名。Claude Code / ZCode 是逗号分隔的字符串；
# 反重力是 YAML 列表，且只认它自己的工具名（Read/Glob/Grep→read_file，Bash→run_command 与 manage_task，
# WebSearch/WebFetch→search_web），并要求 subagent: true 与 mainAgent: false 才留在子代理侧。都是起点，可按宿主当前版本调整。
NATIVE_TOOLS = {"claude": "Read, Grep, Glob, Bash", "zcode": "Read, Grep, Glob, Bash"}
ANTIGRAVITY_TOOLS = ["read_file", "run_command", "manage_task", "search_web"]
CATALOG = "__catalog__"


class UnsafePath(Exception):
    pass


class Usage(Exception):
    pass


# ---------- 受控读写：一律先校验落在根目录内，再开文件 ----------

def under(root, path):
    """规范化后的 path 必须仍在 root 之内（root 本身不算）。"""
    root = os.path.realpath(root)
    target = os.path.realpath(os.path.abspath(path))
    try:
        inside = os.path.commonpath([root, target]) == root and target != root
    except ValueError:  # 不同盘符
        inside = False
    if not inside:
        raise UnsafePath("越界：%s 不在 %s 之内" % (path, root))
    return target


def open_under(root, path, mode):
    target = under(root, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    return open(target, mode)


def read_under(root, path):
    target = under(root, path)
    with open(target, "rb") as f:
        return f.read()


def remove_under(root, path):
    target = under(root, path)
    os.remove(target)


# ---------- 仓库里的包 ----------

def repo_root():
    return os.path.dirname(os.path.abspath(__file__))


def package_dir(name):
    """核心包或衍生包的源目录。--pack 接受 短名 / pack-短名 / gov-pack-短名。"""
    if name == CORE:
        cand = os.path.join(repo_root(), "plugins", CORE)
        ok = os.path.isfile(os.path.join(cand, ".zcode-plugin", "plugin.json"))
    else:
        short = re.sub(r"^(gov-)?pack-", "", name)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", short):
            raise Usage("衍生包名只能用小写字母、数字和连字符：%s" % name)
        cand = os.path.join(repo_root(), "packs", "gov-pack-" + short)
        ok = os.path.isfile(os.path.join(cand, "pack-meta.json"))
    if not ok:
        raise Usage("仓库里没有这个包（先跑 python tools/build_plugin.py 构建）：%s" % name)
    return cand


def package_name(src):
    return os.path.basename(src)


def available_packs():
    base = os.path.join(repo_root(), "packs")
    out = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        if name.startswith("gov-pack-") and os.path.isfile(os.path.join(base, name, "pack-meta.json")):
            out.append(name[len("gov-pack-"):])
    return out


def package_meta(src):
    """包名、版本、说明、展示名：衍生包看 pack-meta.json，核心包看 .claude-plugin/plugin.json。"""
    meta = {}
    for rel in (".claude-plugin/plugin.json", "pack-meta.json"):
        path = os.path.join(src, *rel.split("/"))
        if os.path.isfile(path):
            try:
                data = json.loads(read_under(src, path).decode("utf-8"))
            except ValueError:
                data = {}
            if isinstance(data, dict):
                meta.update({k: data[k] for k in ("name", "version", "description", "displayName") if data.get(k)})
    meta.setdefault("name", package_name(src))
    return meta


def files_of(src):
    """源目录下的全部文件（相对路径，正斜杠），跳过缓存与扫描器目录。"""
    out = []
    for base, dirs, names in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for n in sorted(names):
            if not n.endswith(SKIP_SUFFIX):
                out.append(os.path.relpath(os.path.join(base, n), src).replace("\\", "/"))
    return out


def copy_actions(src, dest_dir, package):
    return [{"dest": os.path.join(dest_dir, *rel.split("/")), "data": read_under(src, os.path.join(src, *rel.split("/"))),
             "package": package} for rel in files_of(src)]


# ---------- 各端投递计划 ----------

def rewrite_zcode_hooks(data):
    """ZCode 进程型钩子默认用 PATH 上的 python；改成运行本脚本的解释器绝对路径，PATH 里没有 python 也能起。"""
    try:
        doc = json.loads(data.decode("utf-8"))
        for groups in (doc.get("hooks") or {}).values():
            for group in groups or []:
                for hook in (group.get("hooks") or []):
                    if isinstance(hook, dict) and hook.get("type") == "process":
                        hook["command"] = sys.executable
    except (ValueError, AttributeError, TypeError):
        return data
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def first_paragraph(text):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)  # 说明里只留链接文字
            return plain[:200]
    return ""


def relocate_contract_links(body):
    """契约从 references/contracts/ 挪到 agents/ 后，把相对链接改到新位置仍然指对。"""
    body = re.sub(r"\]\(\.\./docs/", "](../references/docs/", body)
    body = re.sub(r"\]\(\.\./\.\./runtime/", "](../runtime/", body)
    body = re.sub(r"\]\((risk-canon\.md|records-template\.md)\)", r"](../references/contracts/\1)", body)
    return body


def native_agent(host, name, body):
    desc = first_paragraph(body)
    if host == "antigravity":
        front = "---\nname: %s\ndescription: %s\nsubagent: true\nmainAgent: false\ntools: [%s]\n---\n\n" % (
            name, json.dumps(desc, ensure_ascii=False), ", ".join(ANTIGRAVITY_TOOLS))
    else:
        front = "---\nname: %s\ndescription: %s\ntools: %s\n---\n\n" % (
            name, json.dumps(desc, ensure_ascii=False), NATIVE_TOOLS[host])
    return (front + relocate_contract_links(body)).encode("utf-8")


def plugin_dest(home, target, name):
    if target == "antigravity":
        return os.path.join(home, ".gemini", "config", "plugins", name)
    sub = ".claude" if target == "claude" else ".zcode"
    return os.path.join(home, sub, "plugins", "agent-government", name)


def plan_plugin(home, target, src, with_agents):
    name = package_name(src)
    dest_dir = plugin_dest(home, target, name)
    actions = copy_actions(src, dest_dir, name)
    if target == "zcode":
        for act in actions:
            if os.path.basename(act["dest"]) == "zcode-hooks.json":
                act["data"] = rewrite_zcode_hooks(act["data"])
    if with_agents and name == CORE:
        for contract in AGENT_CONTRACTS:
            path = os.path.join(src, "references", "contracts", contract + ".md")
            if os.path.isfile(path):
                actions.append({"dest": os.path.join(dest_dir, "agents", contract + ".md"),
                                "data": native_agent(target, contract, read_under(src, path).decode("utf-8")),
                                "package": name})
    return actions, dest_dir


FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)


def split_skill(data):
    """SKILL.md → (frontmatter 里的 description, 正文)。只切最外层的 frontmatter，正文里的 --- 不动。"""
    text = data.decode("utf-8")
    desc = ""
    m = FRONTMATTER.match(text)
    if m:
        for line in m.group(1).splitlines():
            if line.strip().startswith("description:"):
                desc = line.strip()[len("description:"):].strip()
        text = m.group(2).lstrip("\n")
    return desc, text


def plan_downgrade(home, target, src):
    name = package_name(src)
    actions = []
    rules = os.path.join(src, "rules", "AGENTS.md")
    if os.path.isfile(rules):
        body = read_under(src, rules).decode("utf-8")
        if target == "cursor":
            actions.append({"dest": os.path.join(home, ".cursor", "rules", "agent-government-core.mdc"),
                            "data": ("---\nalwaysApply: true\n---\n\n" + body).encode("utf-8"), "package": name})
        else:
            sub = ".dsh" if target == "dsh" else ".codex"
            actions.append({"dest": os.path.join(home, sub, "rules", "agent-government-core.md"),
                            "data": body.encode("utf-8"), "package": name})
    skills = os.path.join(src, "skills")
    if not os.path.isdir(skills):
        return actions
    for skill in sorted(os.listdir(skills)):
        skill_src = os.path.join(skills, skill)
        entry = os.path.join(skill_src, "SKILL.md")
        if not os.path.isfile(entry) or not os.path.isdir(skill_src):
            continue
        if target == "cursor":
            desc, body = split_skill(read_under(skill_src, entry))
            front = "---\ndescription: %s\nglobs:\nalwaysApply: false\n---\n\n" % json.dumps(desc, ensure_ascii=False)
            actions.append({"dest": os.path.join(home, ".cursor", "rules", "agent-government-%s.mdc" % skill),
                            "data": (front + body).encode("utf-8"), "package": name})
        else:
            base = os.path.join(home, ".dsh", "skills") if target == "dsh" else os.path.join(home, ".agents", "skills")
            actions += copy_actions(skill_src, os.path.join(base, skill), name)
    return actions


def catalog_bytes(target, packages):
    """本地市场目录：ZCode 与 Claude Code 各自的清单格式，条目来自同一主目录下已装的包。"""
    entries = []
    for meta in packages:
        entry = {"name": meta["name"], "source": "./" + meta["name"], "version": str(meta.get("version") or ""),
                 "description": meta.get("description") or ""}
        if target == "zcode":
            entry["displayName"] = meta.get("displayName") or meta["name"]
            entry["category"] = "productivity"
        entries.append(entry)
    doc = {"name": MARKET, "plugins": entries}
    if target == "claude":
        doc["owner"] = {"name": "Akao1"}
    else:
        doc["displayName"] = "Agent Government 本地插件市场"
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def catalog_path(home, target):
    if target == "claude":
        return os.path.join(home, ".claude", "plugins", "agent-government", ".claude-plugin", "marketplace.json")
    return os.path.join(home, ".zcode", "plugins", "agent-government", "marketplace.json")


# ---------- 安装登记 ----------

def registry_path(home):
    return os.path.join(home, ".agent-government", "installs.json")


def load_registry(home):
    path = registry_path(home)
    if not os.path.isfile(path):
        return {}
    try:
        reg = json.loads(read_under(home, path).decode("utf-8"))
    except (ValueError, UnsafePath):
        return {}
    return reg if isinstance(reg, dict) else {}


def save_registry(home, reg):
    """登记有内容就原子写入；空了就删掉登记文件并清掉自己建的空目录，卸载后主目录回到原样。"""
    path = registry_path(home)
    if not reg:
        if os.path.isfile(path):
            remove_under(home, path)
        data_dir = os.path.dirname(path)
        backups = os.path.join(data_dir, "backups")
        stamps = [os.path.join(backups, n) for n in os.listdir(backups)] if os.path.isdir(backups) else []
        for d in sorted(stamps + [backups, data_dir], key=lambda p: -len(p)):
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        return
    tmp = path + ".tmp"
    with open_under(home, tmp, "wb") as f:
        f.write((json.dumps(reg, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    os.replace(tmp, path)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def missing_dirs(path):
    """path 的祖先里还不存在的目录，由近到远。"""
    out = []
    p = os.path.dirname(path)
    while p and not os.path.isdir(p):
        out.append(p)
        p = os.path.dirname(p)
    return out


def restore_mode(path, mode):
    if os.name != "nt" and mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def apply(home, target, actions, package_names, dry_run):
    """先撤掉同一批包的旧记录（重装＝复原旧文件再写新的），再逐个写文件；被覆盖的既有文件先备份。"""
    remove(home, target, package_names, dry_run, quiet=True)
    reg = load_registry(home)
    host_rec = reg.setdefault(target, {"packages": {}, "files": {}})
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = os.path.join(home, ".agent-government", "backups", stamp)
    created = set(host_rec.get("dirs") or [])
    written = overwritten = 0
    for act in actions:
        dest = act["dest"]
        under(home, dest)  # 写之前先确认落在 home 里
        existed = os.path.isfile(dest)
        old = read_under(home, dest) if existed else b""
        same = existed and old == act["data"]
        if dry_run:
            print("  %s %s%s" % ("不变" if same else ("覆盖" if existed else "新增"), dest,
                                 "" if same else "（%d 字节）" % len(act["data"])))
            continue
        if same:
            host_rec["files"][dest] = {"package": act["package"], "sha256": sha256(old), "existed": True, "same": True,
                                       "backup": None, "mode": None}
            continue
        if existed:
            backup = os.path.join(backup_dir, "%03d-%s" % (overwritten, os.path.basename(dest)))
            with open_under(home, backup, "wb") as f:
                f.write(old)
            overwritten += 1
            mode = os.stat(dest).st_mode & 0o777
        else:
            backup, mode = None, None
            for d in missing_dirs(dest):
                created.add(d)
        with open_under(home, dest, "wb") as f:
            f.write(act["data"])
        restore_mode(dest, mode)
        written += 1
        host_rec["files"][dest] = {"package": act["package"], "sha256": sha256(act["data"]), "existed": existed,
                                   "same": False, "backup": backup, "mode": mode}
    if dry_run:
        return written, overwritten
    host_rec["dirs"] = sorted(created)
    save_registry(home, reg)
    return written, overwritten


def sync_catalog(home, target):
    """ZCode / Claude Code 的本地市场清单：按登记里还在的包重写；一个包都不剩就撤掉清单。
    清单会被反复重写。existed / backup 只记「第一次接手之前用户有没有这个文件、原字节在哪」，
    之后沿用，绝不把自己上次写的清单当成用户的既有文件去备份、再在卸载时复原回来。"""
    path = catalog_path(home, target)
    reg = load_registry(home)
    host_rec = reg.get(target) or {}
    files = host_rec.setdefault("files", {}) if host_rec else {}
    packages = []
    for pkg_path in sorted((host_rec.get("packages") or {}).values()):
        if os.path.isdir(pkg_path):
            packages.append(package_meta(pkg_path))
    rec = files.pop(path, None) or {}
    present = os.path.isfile(path)
    old = read_under(home, path) if present else b""
    ours = bool(rec) and present and sha256(old) == rec.get("sha256")  # 现在的文件就是登记里自己写的那份
    existed = bool(rec.get("existed")) if ours else present
    backup = rec.get("backup") if ours else None
    if not packages:
        if present:
            if existed and backup and os.path.isfile(backup):
                with open_under(home, path, "wb") as f:
                    f.write(read_under(home, backup))
                os.remove(backup)
            elif not existed:
                remove_under(home, path)
        if host_rec and not files and not (host_rec.get("packages") or {}):
            reg.pop(target, None)  # 这一端什么都不剩了，登记里也不再留空壳
        save_registry(home, reg)
        return
    data = catalog_bytes(target, packages)
    if not ours and existed and not (backup and os.path.isfile(backup)):
        backup = os.path.join(home, ".agent-government", "backups",
                              datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), "marketplace.json")
        with open_under(home, backup, "wb") as f:
            f.write(old)
    if old != data:
        with open_under(home, path, "wb") as f:
            f.write(data)
        for d in missing_dirs(path):
            host_rec.setdefault("dirs", []).append(d)
        host_rec["dirs"] = sorted(set(host_rec["dirs"]))
    files[path] = {"package": CATALOG, "sha256": sha256(data), "existed": existed,
                   "same": existed and old == data, "backup": backup, "mode": None}
    save_registry(home, reg)


def remove(home, target, package_names, dry_run, quiet=False):
    """按登记卸载：没动的既有文件留着，备份过的写回原字节，本脚本新建的删掉，再清掉自己建的空目录。"""
    reg = load_registry(home)
    host_rec = reg.get(target) or {}
    files = host_rec.get("files") or {}
    touched = 0
    for dest in sorted(files):
        rec = files[dest]
        if rec.get("package") not in package_names:
            continue
        touched += 1
        if not os.path.isfile(dest):
            if not quiet:
                print("  缺失（不用处理）%s" % dest)
        elif dry_run:
            print("  %s %s" % ("复原" if rec.get("existed") else "删除", dest))
        elif rec.get("existed"):
            if rec.get("backup") and os.path.isfile(rec["backup"]):
                with open_under(home, dest, "wb") as f:
                    f.write(read_under(home, rec["backup"]))
                restore_mode(dest, rec.get("mode"))
                os.remove(rec["backup"])  # 已写回原字节，备份不再需要
                if not quiet:
                    print("  复原 %s" % dest)
            # 安装时就已同内容的既有文件：原样保留
        else:
            remove_under(home, dest)
            if not quiet:
                print("  删除 %s" % dest)
        if not dry_run:
            del files[dest]
    if not dry_run:
        for d in sorted(host_rec.get("dirs") or [], key=lambda p: -len(p)):
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        host_rec["dirs"] = [d for d in host_rec.get("dirs") or [] if os.path.isdir(d)]
        for name in package_names:
            (host_rec.get("packages") or {}).pop(name, None)
        if not (host_rec.get("files") or {}) and not (host_rec.get("packages") or {}):
            reg.pop(target, None)
        save_registry(home, reg)
    return touched


# ---------- 子命令 ----------

def resolve_names(args, known=()):
    """--core / --pack → 包名列表（核心包全名，衍生包 gov-pack-短名）。
    all 取 known（登记里有的）里的衍生包，一个都没有时退回仓库里有的。"""
    names = []
    if args.core:
        names.append(CORE)
    known = [n for n in known if n.startswith("gov-pack-")] or ["gov-pack-" + s for s in available_packs()]
    for pack in getattr(args, "pack", None) or []:
        if pack == "all":
            names += known
        else:
            short = re.sub(r"^(gov-)?pack-", "", pack)
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", short):
                raise Usage("衍生包名只能用小写字母、数字和连字符：%s" % pack)
            names.append("gov-pack-" + short)
    if not names:
        raise Usage("至少指定 --core 或 --pack <短名|all>")
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def check_home(home):
    home = os.path.realpath(os.path.abspath(home))
    if not os.path.isdir(home) or os.path.dirname(home) == home:
        raise Usage("--home 必须是一个已存在的目录（不是盘符根）：%s" % home)
    return home


def guidance(target, home, names, with_agents):
    if target == "claude":
        root = os.path.join(home, ".claude", "plugins", "agent-government")
        print("Claude Code 不会自动加载这个目录。按本地市场登记（本脚本不改它的插件登记文件）：")
        print("  claude plugin marketplace add \"%s\"" % root)
        for n in names:
            print("  claude plugin install %s@%s" % (n, MARKET))
    elif target == "zcode":
        root = os.path.join(home, ".zcode", "plugins", "agent-government")
        print("ZCode 不会自动加载这个目录。在界面里登记（本脚本不改它的插件登记文件）：")
        print("  Plugin Marketplace → Add → Add Plugin Marketplace，粘贴目录：%s" % root)
        print("  然后 Personal → %s → 选插件 → Install" % MARKET)
        print("  钩子已改为用 \"%s\" 启动；换了 Python 位置时重新运行本脚本" % sys.executable)
    elif target == "antigravity":
        print("Antigravity：已拷入插件目录，config.json 没有改。启用指引：在插件管理里添加本地插件，")
        for n in names:
            print("  地址填 customization://%s" % n)
    elif target == "cursor":
        print("Cursor：规则已写入 ~/.cursor/rules/*.mdc（核心规则 alwaysApply，技能按描述按需加载）。降级投递不含钩子、脚本与参考文件。")
    else:
        sub = "~/.dsh/rules/ 与 ~/.dsh/skills/" if target == "dsh" else "~/.codex/rules/ 与 ~/.agents/skills/"
        print("降级投递：核心规则与技能目录已写入 %s。宿主不自动加载规则目录时，在全局指令文件里加一行引用该规则文件。" % sub)
    if with_agents:
        print("已按 %s 方言生成 agents/*.md（工具名见 install.py 的 NATIVE_TOOLS）。" % target)


def command_install(args):
    home = check_home(args.home or os.path.expanduser("~"))
    if args.target not in TARGETS:
        raise Usage("--target 只能是 %s" % "、".join(TARGETS))
    if args.with_native_agents and args.target not in PLUGIN_HOSTS:
        raise Usage("--with-native-agents 只对 %s 有意义" % "、".join(PLUGIN_HOSTS))
    srcs = [package_dir(n) for n in resolve_names(args)]
    names, actions, where = [], [], {}
    for src in srcs:
        if args.target in PLUGIN_HOSTS:
            acts, dest_dir = plan_plugin(home, args.target, src, args.with_native_agents)
            where[package_name(src)] = dest_dir
        else:
            acts = plan_downgrade(home, args.target, src)
        names.append(package_name(src))
        actions += acts
    print("%s：%s → %s" % ("演练" if args.dry_run else "安装", "、".join(names), args.target))
    written, overwritten = apply(home, args.target, actions, names, args.dry_run)
    if args.dry_run:
        print("演练结束，没有写任何文件。")
        return 0
    reg = load_registry(home)
    if where:  # 插件系宿主登记安装路径，供核心包 doctor 识别；降级投递只有文件记录
        reg[args.target].setdefault("packages", {}).update(where)
    save_registry(home, reg)
    if args.target in ("claude", "zcode"):
        sync_catalog(home, args.target)
    print("写入 %d 个文件%s。" % (written, "，其中覆盖既有文件 %d 个（已备份）" % overwritten if overwritten else ""))
    guidance(args.target, home, names, args.with_native_agents)
    return 0


def command_uninstall(args):
    home = check_home(args.home or os.path.expanduser("~"))
    if args.target not in TARGETS:
        raise Usage("--target 只能是 %s" % "、".join(TARGETS))
    reg = load_registry(home)
    host_rec = reg.get(args.target) or {}
    known = set(host_rec.get("packages") or {}) | {f.get("package") for f in (host_rec.get("files") or {}).values()}
    names = resolve_names(args, known)
    print("%s：%s ← %s" % ("演练" if args.dry_run else "卸载", "、".join(names), args.target))
    touched = remove(home, args.target, names, args.dry_run)
    if not args.dry_run:
        if args.target in ("claude", "zcode"):
            sync_catalog(home, args.target)
        print("处理 %d 个登记文件，完成。" % touched)
    return 0


def command_verify(args):
    home = check_home(args.home or os.path.expanduser("~"))
    if args.target is not None and args.target not in TARGETS:
        raise Usage("--target 只能是 %s" % "、".join(TARGETS))
    reg = load_registry(home)
    hosts = [args.target] if args.target else [t for t in TARGETS if t in reg]
    problems = 0
    if not hosts:
        print("没有安装记录。")
        return 0
    for host in hosts:
        rec = reg.get(host) or {}
        for name, path in sorted((rec.get("packages") or {}).items()):
            if host in PLUGIN_HOSTS:
                manifest = {"claude": ".claude-plugin", "zcode": ".zcode-plugin", "antigravity": ""}[host]
                mpath = os.path.join(path, manifest, "plugin.json") if manifest else os.path.join(path, "plugin.json")
                try:
                    ok = os.path.isfile(mpath) and (json.loads(read_under(home, mpath).decode("utf-8")).get("name") == name)
                except (ValueError, UnsafePath):
                    ok = False
                print("%s %-12s %-24s %s" % ("OK " if ok else "坏 ", host, name, path))
                problems += 0 if ok else 1
        for dest, f in sorted((rec.get("files") or {}).items()):
            if not os.path.isfile(dest):
                status = "缺失"
            elif sha256(read_under(home, dest)) != f.get("sha256"):
                status = "被改动"
            else:
                continue
            problems += 1
            print("坏 %s %s %s" % (host, status, dest))
    print("校验 %d 个端，问题 %d 处。%s" % (len(hosts), problems, "全部一致。" if not problems else ""))
    return 1 if problems else 0


def command_list(args):
    print("可安装的包（仓库：%s）：" % repo_root())
    print("  %s  %s" % (CORE, "核心底座（--core）"))
    for short in available_packs():
        meta = package_meta(package_dir(short))
        print("  %-22s %s（--pack %s）" % (meta["name"], meta.get("displayName") or "", short))
    home = check_home(args.home or os.path.expanduser("~"))
    reg = load_registry(home)
    if reg:
        print("已安装（登记在 %s）：" % registry_path(home))
        for host in sorted(reg):
            for name, path in sorted((reg[host].get("packages") or {}).items()):
                print("  %-12s %s" % (host, name))
            others = {f["package"] for f in (reg[host].get("files") or {}).values()} - set(reg[host].get("packages") or {})
            for name in sorted(others - {CATALOG}):
                print("  %-12s %s（降级投递）" % (host, name))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="agent-government 一键安装 / 校验 / 卸载")
    sub = ap.add_subparsers(dest="cmd")
    for name, helper in (("install", "安装或重装"), ("uninstall", "按登记卸载并复原")):
        p = sub.add_parser(name, help=helper)
        p.add_argument("--core", action="store_true", help="核心包")
        p.add_argument("--pack", action="append", default=[], help="衍生包：短名，或 all")
        p.add_argument("--target", required=True, help="、".join(TARGETS))
        p.add_argument("--home", help="用户主目录（默认当前用户；测试时指向临时目录）")
        p.add_argument("--dry-run", action="store_true", help="只列出要写的文件，不落盘")
        if name == "install":
            p.add_argument("--with-native-agents", action="store_true",
                           help="插件系宿主：把核心包的七份衙门契约按宿主方言生成 agents/*.md")
        p.set_defaults(func=command_install if name == "install" else command_uninstall)
    p = sub.add_parser("verify", help="按登记核对已装文件")
    p.add_argument("--target", help="只核这一端")
    p.add_argument("--home")
    p.set_defaults(func=command_verify)
    p = sub.add_parser("list", help="列出可装与已装")
    p.add_argument("--home")
    p.set_defaults(func=command_list)
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except Usage as exc:
        print("[用法] %s" % exc, file=sys.stderr)
        return 2
    except (UnsafePath, OSError) as exc:
        print("[失败] %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
