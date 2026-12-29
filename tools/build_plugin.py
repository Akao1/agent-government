# -*- coding: utf-8 -*-
"""同源构建器：从权威源（docs/、templates/、reference/）与 plugin-src/ 单向组装 plugins/ 与 packs/，
并可另出 dist 压缩包。产物不要手改——改源，再重建。

用法：
    python tools/build_plugin.py                         生成 plugins/agent-government-core/ 与 packs/*
    python tools/build_plugin.py --check                 只核对：磁盘产物与构建结果逐字节一致，否则退出码 1
    python tools/build_plugin.py --out-root <目录>        构建到别的目录（测试用），不动仓库
    python tools/build_plugin.py --release-zips [--out-dir <目录>]
                                                        另出独立压缩包与 SHA256SUMS.txt（默认 dist/，不入库）
    python tools/build_plugin.py --list                  列出全部包名与版本

构建规则（与 GP-01 同源无分叉）：
  - 包内文件只有两个来源：plugin-src/（薄壳源，原样取用）与 docs/、templates/、reference/（权威源）。
  - 从 reference/<套>/ 取运行时代码时不带测试文件、.gitignore 与缓存（RUNTIME_SKIP）。
  - 权威源里的跨目录相对链接按「解析到仓库路径 → 映射到包内路径 → 重算相对路径」改写，包内链接不断；
    映射不到的链接原样保留并计数，--check 时打印出来供人核对。
  - 文本文件一律 LF、UTF-8，JSON 键序固定，所以连续构建幂等、跨平台一致。
  - 三端清单与钩子定义由 manifest.json / pack-meta.json 生成，字段按各宿主白名单校验（validate）。
  - 所有产物读写都经 open_under：相对路径先拒绝 .. 与绝对路径，再规范化并确认仍落在目标目录内。"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from collections import OrderedDict

sys.dont_write_bytecode = True

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "plugin-src")
CORE = os.path.join(SRC, "core")
PACKS_SRC = os.path.join(SRC, "packs")

CORE_DIR = "agent-government-core"
PLUGIN_OUT = "plugins"
PACKS_OUT = "packs"

# reference/<套目录> → runtime/<目录>；llm-wiki、state-hooks 的连字符改成下划线
SUITES = OrderedDict([("governance", "governance"), ("llm-wiki", "llm_wiki"),
                      ("state-hooks", "state_hooks"), ("workflows", "workflows")])
RUNTIME_SKIP = re.compile(r"(^test_.*\.py$|^\.gitignore$|^__pycache__$|\.pyc$)")
TEXT_EXT = {".md", ".py", ".json", ".svg", ".ts", ".mjs", ".txt", ".gitkeep"}
LINK = re.compile(r"\]\(([^)\s]+)\)")
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)

HOOK_EVENTS = {  # 宿主 → 钩子事件
    "zcode": ["SessionStart", "UserPromptSubmit", "Stop"],
    "claude": ["SessionStart", "UserPromptSubmit", "Stop"],
    "antigravity": ["SessionStart", "PreInvocation", "Stop"],
}
INTERPRETERS = ["python3", "python", "py -3"]  # 依次回退；Windows 上 python3 常是商店空壳
RULE_LIMIT = 8192
MAX_PROMPTS = 3  # 反重力 suggestedPrompts 上限
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# 各宿主清单允许的顶层字段（GP-02）
ALLOWED = {
    "antigravity": {"name", "displayName", "version", "description", "logo", "suggestedPrompts",
                    "author", "homepage", "repository", "disabled"},
    "zcode": {"name", "version", "description", "description_i18n", "author", "license", "keywords",
              "skills", "commands", "hooks", "mcpServers", "userConfig"},
    "claude": {"name", "version", "description", "author", "homepage", "repository", "license", "keywords",
               "skills", "hooks", "agents", "mcpServers", "commands", "rules"},
}


# ---------- 路径 ----------

def posix(*parts):
    return "/".join(p.replace("\\", "/") for p in parts)


def norm_rel(path):
    """把可能带 ../ 的相对路径折成规范形式（不出仓库根时）。只用于比较链接目标，不用于打开文件。"""
    out = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
            continue
        out.append(part)
    return "/".join(out)


def open_under(root, rel, mode):
    """在 root 之下打开一个文件。相对路径的任何一段是 .. 或空、或本身就是绝对路径，直接拒绝；
    再规范化并确认结果仍落在 root 里面，才打开。仓库里所有按相对路径读写产物的地方都走这里。"""
    parts = str(rel).replace("\\", "/").split("/")
    if os.path.isabs(rel) or any(p in ("..", "") for p in parts):
        raise ValueError("非法相对路径：%r" % rel)
    base = os.path.realpath(root)
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise ValueError("路径越出 %s：%s" % (base, rel))
    if "w" in mode:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    return open(target, mode)


def write_under(root, rel, data):
    """在 root 下写一个文件（字节），内容相同就不写。返回是否真的写了。"""
    try:
        with open_under(root, rel, "rb") as f:
            if f.read() == data:
                return False
    except FileNotFoundError:
        pass
    with open_under(root, rel, "wb") as f:
        f.write(data)
    return True


def source_to_plugin(rel):
    """仓库相对路径 → 核心包内相对路径；不认识的返回 None。
    plugin-src/core/ 下的薄壳源在包内位置不变，但源文件里的链接按仓库位置写，构建时同样重定位。"""
    if rel.startswith("plugin-src/core/"):
        return rel[len("plugin-src/core/"):]
    if rel.startswith("docs/"):
        return "references/" + rel
    if rel.startswith("templates/"):
        return "references/contracts/" + rel[len("templates/"):]
    if rel == "reference/README.md":
        return "references/README.md"
    for src, dst in SUITES.items():
        if rel == "reference/" + src:  # 链接到整套目录（原文带尾斜杠）
            return "runtime/" + dst
        if rel.startswith("reference/" + src + "/"):
            return "runtime/" + dst + "/" + rel[len("reference/" + src + "/"):]
    return None


def relocate_links(text, src_rel, dst_rel, mapper):
    """改写 Markdown 里的仓内相对链接。mapper 给出目标在包内的新位置，再按 dst 所在目录重算相对路径。
    只处理链接文字，不碰文件。返回 (新文本, 改写条数, 映射不到的链接列表)。"""
    src_dir = posix(os.path.dirname(src_rel))
    dst_dir = posix(os.path.dirname(dst_rel))
    moved, unknown = 0, []

    def repl(m):
        nonlocal moved
        target = m.group(1)
        if SCHEME.match(target) or target.startswith("#"):
            return m.group(0)
        path, _, anchor = target.partition("#")
        if not path:
            return m.group(0)
        mapped = mapper(norm_rel(src_dir + "/" + path))
        if mapped is None:
            if norm_rel(src_dir + "/" + path) != dst_rel:
                unknown.append(target)
            return m.group(0)
        new = posix(os.path.relpath(mapped, dst_dir or "."))
        moved += 1
        return "](" + new + ("#" + anchor if anchor else "") + ")"

    return LINK.sub(repl, text), moved, unknown


def lf(text):
    return text.replace("\r\n", "\n")


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    return lf(read_bytes(path).decode("utf-8"))


# ---------- 清单与钩子 ----------

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=OrderedDict)


def chain(host, event, root_expr):
    """shell 型宿主的钩子命令：依次试三个解释器，都不行就输出 {} 放行。"""
    script = root_expr + "/runtime/run_hook.py"
    tries = ['{} -X utf8 "{}" {} {}'.format(py, script, host, event) for py in INTERPRETERS]
    return " || ".join(tries) + " || echo {}"


def agy_plugin_json(meta):
    out = OrderedDict()
    out["name"] = meta["name"]
    out["displayName"] = meta["displayName"]
    out["version"] = meta["version"]
    out["description"] = meta["description"]
    if meta.get("logo"):
        out["logo"] = meta["logo"]
    if meta.get("suggestedPrompts"):
        out["suggestedPrompts"] = list(meta["suggestedPrompts"])
    out["author"] = OrderedDict(meta["author"])
    if meta.get("homepage"):
        out["homepage"] = meta["homepage"]
    if meta.get("repository"):
        out["repository"] = meta["repository"]
    return out


def zcode_plugin_json(meta, with_hooks):
    out = OrderedDict()
    out["name"] = meta["name"]
    out["version"] = meta["version"]
    out["description"] = meta["description"]
    if meta.get("description_i18n"):
        out["description_i18n"] = OrderedDict(meta["description_i18n"])
    out["author"] = OrderedDict(meta["author"])
    out["license"] = meta.get("license", "MIT")
    if meta.get("keywords"):
        out["keywords"] = list(meta["keywords"])
    out["skills"] = "./skills"
    if with_hooks:
        out["hooks"] = "./hooks/zcode-hooks.json"
    return out


def claude_plugin_json(meta, with_hooks):
    out = OrderedDict()
    out["name"] = meta["name"]
    out["version"] = meta["version"]
    out["description"] = meta["description"]
    out["author"] = OrderedDict(meta["author"])
    if meta.get("homepage"):
        out["homepage"] = meta["homepage"]
    if meta.get("repository"):
        out["repository"] = meta["repository"]
    out["license"] = meta.get("license", "MIT")
    if meta.get("keywords"):
        out["keywords"] = list(meta["keywords"])
    out["skills"] = "./skills"
    if with_hooks:
        out["hooks"] = "./hooks/claude-hooks.json"
    return out


def agy_hooks_json():
    hooks = OrderedDict()
    for event in HOOK_EVENTS["antigravity"]:
        hooks[event] = [OrderedDict([("type", "command"),
                                     ("command", chain("antigravity", event, ".")), ("timeout", 10)])]
    return OrderedDict([("agent-government-core", hooks)])


def zcode_hooks_json():
    hooks = OrderedDict()
    for event in HOOK_EVENTS["zcode"]:
        run = OrderedDict([("type", "process"), ("command", "python"),
                           ("args", ["-X", "utf8", "${ZCODE_PLUGIN_ROOT}/runtime/run_hook.py", "zcode", event]),
                           ("timeoutMs", 5000), ("onError", "allow")])
        hooks[event] = [OrderedDict([("hooks", [run])])]
    return OrderedDict([
        ("description", "agent-government-core: SessionStart 注入活表 / UserPromptSubmit 抓话对账 / Stop 收尾催办。"
                        "进程以 python 启动；起不来或非零退出一律放行（fail-open）。"),
        ("hooks", hooks)])


def claude_hooks_json():
    hooks = OrderedDict()
    for event in HOOK_EVENTS["claude"]:
        run = OrderedDict([("type", "command"),
                           ("command", chain("claude", event, "${CLAUDE_PLUGIN_ROOT}")), ("timeout", 10)])
        entry = OrderedDict()
        if event == "SessionStart":
            entry["matcher"] = "startup|resume|clear|compact"
        entry["hooks"] = [run]
        hooks[event] = [entry]
    return OrderedDict([("hooks", hooks)])


def manifests(meta, with_hooks):
    """三端清单与钩子定义：路径 → 字节。"""
    out = OrderedDict()
    out["plugin.json"] = json_bytes(agy_plugin_json(meta))
    out[".zcode-plugin/plugin.json"] = json_bytes(zcode_plugin_json(meta, with_hooks))
    out[".claude-plugin/plugin.json"] = json_bytes(claude_plugin_json(meta, with_hooks))
    if with_hooks:
        out["hooks.json"] = json_bytes(agy_hooks_json())
        out["hooks/zcode-hooks.json"] = json_bytes(zcode_hooks_json())
        out["hooks/claude-hooks.json"] = json_bytes(claude_hooks_json())
    return out


# ---------- 组装 ----------

SKIP_DIRS = (".mimosa", "__pycache__")  # 安全钩子的状态缓存、Python 运行缓存，任何时候都不是产物


def copy_tree(src_root, skip=None):
    """遍历目录，产出 (相对路径, 绝对路径)。"""
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not (skip and skip.match(d)))
        for name in sorted(filenames):
            if skip and skip.match(name):
                continue
            full = os.path.join(dirpath, name)
            yield posix(os.path.relpath(full, src_root)), full


def encode(path, rel, text=None):
    """文本统一 LF、UTF-8；二进制原样。"""
    ext = os.path.splitext(rel)[1].lower()
    if text is not None:
        return text.encode("utf-8")
    data = read_bytes(path)
    if ext in TEXT_EXT:
        return lf(data.decode("utf-8")).encode("utf-8")
    return data


def put(tree, rel, data, problems):
    if rel in tree and tree[rel] != data:
        problems.append(rel)
        return
    tree[rel] = data


def build_core(problems):
    meta = load_json(os.path.join(CORE, "manifest.json"))
    tree, unknown = OrderedDict(), []

    def mapper(src_rel):
        return source_to_plugin(src_rel)

    # 薄壳源：位置不变；Markdown 里的仓内相对链接按仓库位置解析，再重算成包内相对路径
    for rel, full in copy_tree(CORE):
        if rel == "manifest.json":
            continue
        if rel.lower().endswith(".md"):
            src_rel = "plugin-src/core/" + rel
            text, _, unk = relocate_links(read_text(full), src_rel, rel, mapper)
            unknown += [(src_rel, u) for u in unk]
            put(tree, rel, encode(full, rel, text), problems)
            continue
        put(tree, rel, encode(full, rel), problems)
    for rel, data in manifests(meta, True).items():
        put(tree, rel, data, problems)

    # 权威源：制度正文、契约、参考实现（不带测试）
    for folder in ("docs", "templates"):
        for rel, full in copy_tree(os.path.join(REPO, folder)):
            src_rel = folder + "/" + rel
            dst = source_to_plugin(src_rel)
            text, _, unk = relocate_links(read_text(full), src_rel, dst, mapper)
            unknown += [(src_rel, u) for u in unk]
            put(tree, dst, encode(full, dst, text), problems)
    for src, dst in SUITES.items():
        for rel, full in copy_tree(os.path.join(REPO, "reference", src), RUNTIME_SKIP):
            src_rel = "reference/" + src + "/" + rel
            out = "runtime/" + dst + "/" + rel
            text = read_text(full) if rel.lower().endswith(".md") else None
            if text is not None:
                text, _, unk = relocate_links(text, src_rel, out, mapper)
                unknown += [(src_rel, u) for u in unk]
            put(tree, out, encode(full, out, text), problems)
    readme_src = "reference/README.md"
    text, _, unk = relocate_links(read_text(os.path.join(REPO, readme_src)), readme_src,
                                  source_to_plugin(readme_src), mapper)
    unknown += [(readme_src, u) for u in unk]
    put(tree, source_to_plugin(readme_src), text.encode("utf-8"), problems)
    return meta, tree, unknown


def pack_dirs():
    if not os.path.isdir(PACKS_SRC):
        return []
    return sorted(d for d in os.listdir(PACKS_SRC)
                  if os.path.isfile(os.path.join(PACKS_SRC, d, "pack-meta.json")))


def pack_meta(pack):
    meta = load_json(os.path.join(PACKS_SRC, pack, "pack-meta.json"))
    meta.setdefault("author", OrderedDict([("name", "Akao1"), ("url", "https://github.com/Akao1")]))
    meta.setdefault("homepage", "https://github.com/Akao1/agent-government")
    meta.setdefault("repository", "https://github.com/Akao1/agent-government")
    meta.setdefault("license", "MIT")
    return meta


def build_pack(pack, problems):
    meta = pack_meta(pack)
    tree = OrderedDict()
    root = os.path.join(PACKS_SRC, pack)
    for rel, full in copy_tree(root):
        if rel == "pack-meta.json":
            continue
        put(tree, rel, encode(full, rel), problems)
    put(tree, "pack-meta.json", json_bytes(meta), problems)
    for rel, data in manifests(meta, False).items():
        put(tree, rel, data, problems)
    return meta, tree


def build_all():
    """返回 (核心包 meta, 核心包树, {包目录名: (meta, tree)}, 未映射链接, 重复路径问题)。"""
    problems, unknown = [], []
    core_meta, core_tree, unk = build_core(problems)
    unknown += unk
    packs = OrderedDict()
    for pack in pack_dirs():
        meta, tree = build_pack(pack, problems)
        packs[pack] = (meta, tree)
    return core_meta, core_tree, packs, unknown, problems


def flatten(core_tree, packs):
    tree = OrderedDict()
    for rel, data in core_tree.items():
        tree[PLUGIN_OUT + "/" + CORE_DIR + "/" + rel] = data
    for pack, (_, ptree) in packs.items():
        for rel, data in ptree.items():
            tree[PACKS_OUT + "/" + pack + "/" + rel] = data
    return tree


# ---------- 校验（GP-02～GP-04） ----------

def frontmatter(text):
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    data = {}
    for line in text[4:end].split("\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip()
    return data


def exists_in(tree, rel):
    """包内树里有没有这个文件，或者以它为前缀的目录。"""
    return rel in tree or any(k.startswith(rel.rstrip("/") + "/") for k in tree)


def validate_package(name, tree, with_hooks):
    """一个包的树（相对包根）→ 问题列表。"""
    errors = []
    if NAME_RE.match(name) is None or len(name) > 64:
        errors.append("%s: 包名不合规 %r" % (name, name))
    files = {"antigravity": "plugin.json", "zcode": ".zcode-plugin/plugin.json",
             "claude": ".claude-plugin/plugin.json"}
    hooked = set()
    for host, rel in sorted(files.items()):
        if rel not in tree:
            errors.append("%s: 缺清单 %s" % (name, rel))
            continue
        try:
            doc = json.loads(tree[rel].decode("utf-8"))
        except ValueError as exc:
            errors.append("%s: %s 不是合法 JSON（%s）" % (name, rel, exc))
            continue
        extra = sorted(set(doc) - ALLOWED[host])
        if extra:
            errors.append("%s: %s 有白名单外字段 %s" % (name, rel, extra))
        if doc.get("name") != name:
            errors.append("%s: %s 的 name=%r 与目录名不一致" % (name, rel, doc.get("name")))
        if not str(doc.get("version", "")).strip() or not str(doc.get("description", "")).strip():
            errors.append("%s: %s 缺 version 或 description" % (name, rel))
        # 反重力规范：logo 写相对插件目录的路径、不带 ./ 前缀；suggestedPrompts 最多 3 条（多的会被静默丢弃）
        if "logo" in doc:
            logo = str(doc["logo"])
            if logo.startswith("./") or os.path.isabs(logo):
                errors.append("%s: %s 的 logo %r 要写成相对插件目录的路径，不带 ./ 前缀" % (name, rel, logo))
            if not exists_in(tree, logo):
                errors.append("%s: %s 引用的 logo 不存在：%s" % (name, rel, logo))
        prompts = doc.get("suggestedPrompts")
        if prompts is not None:
            if not isinstance(prompts, list) or not all(isinstance(p, str) and p.strip() for p in prompts):
                errors.append("%s: %s 的 suggestedPrompts 要是非空字符串列表" % (name, rel))
            elif len(prompts) > MAX_PROMPTS:
                errors.append("%s: %s 的 suggestedPrompts 有 %d 条，超过上限 %d" % (name, rel, len(prompts), MAX_PROMPTS))
        for key in ("skills", "hooks"):
            ref = doc.get(key)
            if isinstance(ref, str) and ref.startswith("./") and not exists_in(tree, ref[2:]):
                errors.append("%s: %s 引用的 %s 不存在" % (name, rel, ref))
        # 反重力按约定读插件根目录的 hooks.json，清单里没有 hooks 字段
        if ("hooks.json" if host == "antigravity" else doc.get("hooks")):
            hooked.add(host)
    if with_hooks and hooked != set(files):
        errors.append("%s: 有宿主未挂钩子 %s" % (name, sorted(set(files) - hooked)))
    skills = sorted(r for r in tree if r.startswith("skills/") and r.endswith("/SKILL.md"))
    if not skills:
        errors.append("%s: 没有任何技能" % name)
    for rel in skills:
        fm = frontmatter(tree[rel].decode("utf-8"))
        folder = posix(os.path.dirname(rel)).rsplit("/", 1)[-1]
        if fm is None:
            errors.append("%s: %s 缺 frontmatter" % (name, rel))
            continue
        if fm.get("name") != folder:
            errors.append("%s: %s 的 name=%r 与目录 %r 不同名" % (name, rel, fm.get("name"), folder))
        if not fm.get("description"):
            errors.append("%s: %s 的 description 为空" % (name, rel))
    for rel in sorted(r for r in tree if r.endswith(".md")):
        base = posix(os.path.dirname(rel))
        for m in LINK.finditer(tree[rel].decode("utf-8", "replace")):
            target = m.group(1)
            if SCHEME.match(target) or target.startswith("#"):
                continue
            path = target.split("#")[0]
            if not path:
                continue
            want = norm_rel(base + "/" + path)
            if not exists_in(tree, want.rstrip("/")):
                errors.append("%s: %s 断链 %s" % (name, rel, target))
    if with_hooks:
        rule = tree.get("rules/AGENTS.md")
        if rule is None:
            errors.append("%s: 缺 rules/AGENTS.md" % name)
        elif rule.decode("utf-8").startswith("---") or len(rule) > RULE_LIMIT:
            errors.append("%s: rules/AGENTS.md 带 frontmatter 或超过 %d 字节（%d）" % (name, RULE_LIMIT, len(rule)))
    else:
        for rel in sorted(tree):
            if rel.startswith("rules/") or rel.startswith("hooks"):
                errors.append("%s: 衍生包不应带常驻规则或钩子 %s" % (name, rel))
    return errors


def validate(core_tree, packs):
    errors = validate_package(CORE_DIR, core_tree, True)
    names = {CORE_DIR}
    for pack, (meta, tree) in packs.items():
        if meta.get("name") != pack:
            errors.append("%s: pack-meta.json 的 name=%r 与目录名不一致" % (pack, meta.get("name")))
        skills = sorted(posix(os.path.dirname(r)).rsplit("/", 1)[-1]
                        for r in tree if r.startswith("skills/") and r.endswith("/SKILL.md"))
        if sorted(meta.get("skills", [])) != skills:
            errors.append("%s: pack-meta.json 的 skills=%r 与 skills/ 目录 %r 不一致" % (pack, meta.get("skills"), skills))
        errors += validate_package(pack, tree, False)
        if pack in names:
            errors.append("包名碰撞 %s" % pack)
        names.add(pack)
    return errors


# ---------- 写出、核对、压缩 ----------

def disk_tree(root, subdirs):
    """磁盘上 plugins/ 与 packs/ 下的现有文件（相对路径 → 绝对路径，跳过缓存）。subdirs 是本文件里的常量。"""
    out = OrderedDict()
    for sub in subdirs:
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", ".mimosa"))
            for name in sorted(filenames):
                if name.endswith(".pyc"):
                    continue
                full = os.path.join(dirpath, name)
                out[posix(os.path.relpath(full, root))] = full
    return out


def check(root, tree):
    """磁盘产物 vs 构建结果：返回 (缺失, 多出, 内容不同)。"""
    disk = disk_tree(root, [PLUGIN_OUT, PACKS_OUT])
    missing = sorted(set(tree) - set(disk))
    extra = sorted(set(disk) - set(tree))
    differ = []
    for rel in sorted(set(tree) & set(disk)):
        with open_under(root, rel, "rb") as f:
            if f.read() != tree[rel]:
                differ.append(rel)
    return missing, extra, differ


def zip_bytes(prefix, tree):
    """固定时间戳、按名排序，同样的输入得到同样的压缩包。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(tree):
            info = zipfile.ZipInfo(prefix + "/" + rel, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, tree[rel])
    return buf.getvalue()


def release_tag(version):
    parts = version.split(".")
    return "v" + ".".join(parts[:2])


def release_zips(out_dir, core_tree, packs, core_version):
    """每个包一个压缩包（顶层是单一包名目录）加一份 SHA256SUMS.txt。返回文件名列表。"""
    items = [(CORE_DIR, "agent-government-core-" + release_tag(core_version) + ".zip", core_tree)]
    for pack, (meta, tree) in packs.items():
        short = pack[len("gov-pack-"):] if pack.startswith("gov-pack-") else pack
        items.append((pack, "agent-government-pack-" + short + "-" + release_tag(meta["version"]) + ".zip", tree))
    sums = OrderedDict()
    for prefix, filename, tree in items:
        data = zip_bytes(prefix, tree)
        write_under(out_dir, filename, data)
        sums[filename] = hashlib.sha256(data).hexdigest()
    lines = ["%s  %s" % (sums[k], k) for k in sorted(sums)]
    write_under(out_dir, "SHA256SUMS.txt", ("\n".join(lines) + "\n").encode("utf-8"))
    return list(sums)


# ---------- 入口 ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="只核对磁盘产物与构建结果")
    ap.add_argument("--out-root", help="构建到这个目录（默认仓库根）")
    ap.add_argument("--repo", help="对另一份仓库副本做构建或核对（测试用；默认脚本所在的仓库）")
    ap.add_argument("--release-zips", action="store_true", help="生成独立压缩包与 SHA256SUMS.txt")
    ap.add_argument("--out-dir", default=None, help="压缩包输出目录（默认仓库根下 dist/，不入库）")
    ap.add_argument("--list", action="store_true", help="列出包名与版本")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.repo:
        global REPO, SRC, CORE, PACKS_SRC
        REPO = os.path.abspath(a.repo)
        SRC, CORE, PACKS_SRC = os.path.join(REPO, "plugin-src"), os.path.join(REPO, "plugin-src", "core"), \
            os.path.join(REPO, "plugin-src", "packs")

    core_meta, core_tree, packs, unknown, dupes = build_all()
    errors = validate(core_tree, packs) + ["重复路径 " + r for r in dupes]
    tree = flatten(core_tree, packs)
    if a.list:
        print(CORE_DIR + " " + core_meta["version"])
        for pack, (meta, _) in packs.items():
            print(pack + " " + meta["version"])
        return 0
    for src, target in unknown:
        print("[未映射链接] %s -> %s" % (src, target))
    for e in errors:
        print("[校验] " + e)
    if errors:
        return 1
    if a.check:
        missing, extra, differ = check(REPO, tree)
        for r in missing:
            print("[缺产物] " + r)
        for r in extra:
            print("[多出文件] " + r)
        for r in differ:
            print("[与构建结果不同] " + r)
        ok = not (missing or extra or differ)
        print("--check：%s｜产物 %d 个文件｜核心包 %d｜衍生包 %d" % (
            "一致" if ok else "不一致", len(tree), len(core_tree), len(packs)))
        return 0 if ok else 1
    root = os.path.abspath(a.out_root) if a.out_root else REPO
    written = sum(1 for rel, data in tree.items() if write_under(root, rel, data))
    print("已构建 %d 个文件到 %s（实际写入 %d）｜核心包 %d｜衍生包 %s" % (
        len(tree), root, written, len(core_tree),
        ", ".join(pack + "(" + str(len(t)) + ")" for pack, (_, t) in packs.items()) or "无"))
    if a.release_zips:
        out_dir = a.out_dir or os.path.join(REPO, "dist")
        files = release_zips(out_dir, core_tree, packs, core_meta["version"])
        print("压缩包 %d 个 → %s" % (len(files), os.path.abspath(out_dir)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
