# -*- coding: utf-8 -*-
"""记忆状态层公共库：路径、公司区排除、词表、钩子输入输出、待处理标记读写。

设计要点：
- 钩子脚本全部失败放行（fail-open），错误只写错误日志，不影响会话；
- 公司工作区（governance-workspaces.json 的 excluded）一律跳过，不读不写；
- 钩子输出必须是 JSON（ZCode 按严格校验解析标准输出）；
- 只做文件读写，不联网、不调模型、不起子进程；
- 路径可用环境变量覆盖，供测试使用。
"""
import hashlib
import io
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime

# 记忆文件与配置的默认位置：用户主目录下的通用位置，全部可用环境变量覆盖。
_DATA_DIR = os.path.join(os.path.expanduser("~"), ".agent-government", "memory")


def _cfg_file(key, default):
    """环境变量给出的文件路径：展开 ~ 并规范化成绝对路径（消掉 ..），规范化后仍不是绝对路径就退回默认值。
    只整理路径字符串，不打开文件；默认值本身也走同一道整理。"""
    value = os.environ.get(key) or default
    try:
        path = os.path.abspath(os.path.expanduser(value))
    except (TypeError, ValueError, OSError):
        path = ""
    if path and os.path.isabs(path) and ".." not in path.replace("/", os.sep).split(os.sep):
        return path
    return os.path.abspath(os.path.expanduser(default))


STATUS_FILE = _cfg_file("STATE_STATUS_FILE", os.path.join(_DATA_DIR, "status.md"))
LOG_FILE = _cfg_file("STATE_LOG_FILE", os.path.join(_DATA_DIR, "status-log.md"))
PREFS_FILE = _cfg_file("STATE_PREFS_FILE", os.path.join(_DATA_DIR, "preferences.md"))
GOV_FILE = _cfg_file("STATE_GOV_FILE",
                     os.path.join(os.path.expanduser("~"), ".agent-government", "governance-workspaces.json"))
ERR_LOG = _cfg_file("STATE_ERR_LOG", os.path.join(_DATA_DIR, ".state-hooks-errors.log"))

# 注入给模型的 state_store 命令行：解释器与脚本路径都走配置（STATE_PYTHON / STATE_STORE_SCRIPT），
# 默认按当前解释器与本目录的 state_store.py 现拼，不写死任何本机路径。
PYTHON = os.environ.get("STATE_PYTHON") or sys.executable
STORE_SCRIPT = os.environ.get("STATE_STORE_SCRIPT") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "state_store.py").replace("\\", "/")
STORE_CMD = '"{}" -X utf8 "{}"'.format(PYTHON, STORE_SCRIPT)

PREF_MARKER = "## 个人核心事实·必读层"
MAX_STATUS_LINES = 120
MAX_PREF_LINES = 100   # 2026-12-06 起 preferences.md 是单行键值活表、全文注入；目标 ≤80 非空行，100 是硬上限
MAX_NUDGES = 2
# 用户原话存档：2026-12-06 起由状态层钩子写（取代旧插件），环境变量供测试隔离。
SAID_FILE = _cfg_file("STATE_SAID_FILE", os.path.join(_DATA_DIR, "user-said.md"))
SAID_MAX_CHARS = 50000
SAID_HEAD = "# 用户说过的话（全量存档）"
# 固定说法必须带冒号，避免“让我记一下这个教训”这类口语触发。
EXPLICIT_PATTERN = re.compile(r"记一下\s*[:：]")
# 钩子上线时刻：此前的存档命中属历史句，周体检单独归类，不算漏办。
HOOK_LIVE_TS = "2026-12-04 16:30"
# 公司区兜底排除目录：默认空，靠 governance-workspaces.json 的 excluded 配置；也可用环境变量分号分隔注入。
FALLBACK_EXCLUDED = tuple(x for x in os.environ.get("STATE_EXCLUDED_ROOTS", "").split(";") if x.strip())

# 词表（首版，按 2026-12-04 真实存档 79 条校准）：以具体动词为主；“已经”“离职”误报多，不单列。
KEYWORDS = (
    "已购", "已买", "买了", "买好", "订了", "订好", "下单", "付了", "付款",
    "换成", "改成了", "改成", "改为", "决定了", "定下", "到期", "过期", "续费", "退订",
    "停用", "禁用", "启用", "升级到", "降级", "不再", "换号", "新号", "入职", "签约",
)
# 模式1：不…了（排除“是不是”“差不多”“不过”“不堪”“不了”等）；模式2：已经／已＋完成类动词。
PATTERNS = (
    r"不(?!是|过|多|少|错|堪|了|要紧|好意|见得|用说|碍|妨)[^\s，。,.?！!？]{1,5}了",
    r"已(?:经)?[^，。,\s]{0,6}(?:完|好|办|买|订|换|改|签|付|升|退|停|删)",
)
# 2026-12-06 记忆体系 2.0：用户定规矩、纠偏、划边界时多半不是“已购买”这类账单动词，补三类真实口语。
# 每类只返回第一个命中片段，标签形如「纠偏:搞反了」。
# 2026-12-08 补两种口语：认知纠偏的「不是…，是…」（原来只认「不是…而是」）与禁令的「别再」；
# 真实存档 137 句上没有新增命中的句子（新句式碰到的那一句原词表已经命中）。
SPOKEN_RULES = (
    ("纠偏", re.compile(r"搞反了|理解反了|理解错了|说反了|弄反了|你搞错|不对[，,：:]|不是[^。！？\n]{1,24}而是"
                        r"|不是[^。！？\n，,]{1,24}[，,]\s*(?:而)?是")),
    ("禁令", re.compile(r"不要(?:改动|去动|乱动|碰|删|改|直接编辑)|别(?:动|改|碰|删|再)|一律不|禁止|(?<![拿说吃保看猜摸测定判准能怕许])不准(?![确，。！？,.\s]|而)|不允许")),
    ("定规", re.compile(r"以后(?:都|一律|凡|先)|统一按|默认(?:用|按|走)|保留最优|作为(?:一个)?标准|打通|对其开放|记住[，,：:\s]")),
)
RULE_LABELS = tuple(label for label, _ in SPOKEN_RULES)
KIND_RULE = "rule"              # 命中规矩类口语的待处理标记：resolve 不能放跑，只能 rule 登记或 dismiss 误判撤销


def now_stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def log_err(msg):
    try:
        d = os.path.dirname(ERR_LOG)
        if d and not os.path.isdir(d):
            return
        with io.open(ERR_LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
        with io.open(ERR_LOG, "r", encoding="utf-8", errors="replace") as f:
            tail = f.readlines()[-50:]
        with io.open(ERR_LOG, "w", encoding="utf-8") as f:
            f.writelines(tail)
    except Exception:
        pass


def read_input():
    """读钩子的标准输入 JSON；读不到返回空字典。"""
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def emit(obj):
    """按 ZCode 钩子契约输出 JSON。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


def event_name(data, default):
    return data.get("hook_event_name") or data.get("hookEventName") or default


def session_id(data):
    return str(data.get("session_id") or data.get("sessionId") or "")[:64]


def project_dir(data):
    for key in ("CLAUDE_PROJECT_DIR", "ZCODE_PROJECT_DIR"):
        v = os.environ.get(key)
        if v:
            return v
    v = data.get("cwd")
    return v if isinstance(v, str) and v else os.getcwd()


def _norm(p):
    return str(p).replace("/", "\\").rstrip("\\").lower()


def excluded_roots():
    roots = list(FALLBACK_EXCLUDED)
    try:
        with io.open(GOV_FILE, "r", encoding="utf-8") as f:
            gov = json.load(f)
        for item in gov.get("excluded") or []:
            if isinstance(item, dict) and item.get("path"):
                roots.append(item["path"])
            elif isinstance(item, str):
                roots.append(item)
    except Exception as e:
        log_err(f"governance file unreadable: {type(e).__name__}")
    return roots


def in_company(project):
    """公司工作区及其子路径：钩子不读不写。"""
    try:
        p = _norm(project)
        for root in excluded_roots():
            r = _norm(root)
            if p == r or p.startswith(r + "\\"):
                return True
    except Exception as e:
        log_err(f"in_company failed: {type(e).__name__}")
    return False


def company_zone_names():
    """公司区目录的裸名列表（原话存档里的区名就是工作区目录名），供周体检按区名跳过。"""
    names = []
    for root in excluded_roots():
        name = str(root).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if name:
            names.append(name)
    return names


def find_hits(text):
    """返回命中的词与模式名；空列表表示未命中。原关键词仍是词本身，新增三类口语返回「标签:命中片段」。"""
    hits = [k for k in KEYWORDS if k in text]
    for i, pat in enumerate(PATTERNS):
        if re.search(pat, text):
            hits.append(f"模式{i + 1}")
    for label, rx in SPOKEN_RULES:
        m = rx.search(text)
        if m:
            hits.append(f"{label}:{m.group(0)}")
    return hits


def is_explicit(text):
    return bool(EXPLICIT_PATTERN.search(text))


def rule_like(hits):
    """命中里带规矩类标签（纠偏／禁令／定规）即规矩类标记。"""
    return any(str(hit).split(":", 1)[0] in RULE_LABELS for hit in hits)


def is_rule_item(item):
    """一条待处理标记是不是规矩类：新标记看 kind，旧标记（当时一律记 keyword）回看命中标签。"""
    return item.get("kind") == KIND_RULE or rule_like(item.get("hits") or [])


def clean_field(text):
    """节点行用“｜”与“：”分字段，自由文本里的全角竖线换成斜杠，避免静默错位。"""
    return str(text).replace("｜", "／").strip()


def digest(session, prompt):
    """与 user-said 存档对账用的摘要：会话号统一取前 40 位（存档钩子即如此截取）。"""
    return hashlib.sha256((session[:40] + "\x00" + prompt).encode("utf-8")).hexdigest()[:16]


@contextmanager
def exclusive_lock(path, timeout=8.0, stale=15.0):
    """跨进程独占锁（锁文件用 O_EXCL 创建）；拿不到就退避重试，超时抛 TimeoutError。"""
    lock = path + ".lock"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    deadline = time.time() + timeout
    fd = None
    while fd is None:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) > stale:
                    os.remove(lock)
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise TimeoutError("status file is locked by another writer")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            os.remove(lock)
        except OSError:
            pass


# ---------- 待处理标记：各区 .workspace-memory/state-pending/<会话号>.json ----------
def pending_dir(project):
    return os.path.join(project, ".workspace-memory", "state-pending")


def _read_json(path, default):
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, obj):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def pending_path(project, session):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session) or "unknown"
    return os.path.join(pending_dir(project), safe + ".json")


def add_flag(session, project, prompt, hits, kind):
    """给本会话追加一条待处理标记；同会话同文本去重。返回标记文件路径。"""
    path = pending_path(project, session)
    pend = _read_json(path, {"session": session, "workspace": project, "items": [], "nudges": 0})
    dg = digest(session, prompt)
    if any(it.get("digest") == dg for it in pend.get("items", [])):
        return path
    pend.setdefault("items", []).append({
        "ts": now_stamp(), "digest": dg, "kind": kind, "hits": hits[:8],
        "excerpt": prompt.strip().replace("\n", " ")[:120],
    })
    with exclusive_lock(path):
        latest = _read_json(path, {"session": session, "workspace": project, "items": [], "nudges": 0})
        if any(it.get("digest") == dg for it in latest.get("items", [])):
            return path
        latest.setdefault("items", []).append(pend["items"][-1])
        _write_json(path, latest)
    return path


def load_pending(project, session):
    """有会话号读该会话；没有就取最新的标记文件。"""
    if session:
        return _read_json(pending_path(project, session), None)
    d = pending_dir(project)
    if not os.path.isdir(d):
        return None
    files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".json") and not n.startswith(".seen-")]
    if not files:
        return None
    return _read_json(max(files, key=os.path.getmtime), None)


def append_resolved(project, session, kind, note, items):
    """处理结果留痕：resolved.jsonl（各区本地，不入库），供周体检对账。"""
    try:
        os.makedirs(pending_dir(project), exist_ok=True)
        with io.open(os.path.join(pending_dir(project), "resolved.jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"ts": now_stamp(), "session": session, "kind": kind, "note": clean_field(note),
                                "items": items}, ensure_ascii=False) + "\n")
    except Exception as e:
        log_err(f"append_resolved failed: {type(e).__name__}")


def clear_pending(project, session, kind, note):
    """把该会话的待处理标记结案并删除标记文件。返回结案的条数；没有标记也留痕。"""
    path = pending_path(project, session)
    pend = _read_json(path, None)
    items = (pend or {}).get("items", [])
    append_resolved(project, session, kind, note, items)
    try:
        if pend:
            os.remove(path)
    except Exception as e:
        log_err(f"remove pending failed: {type(e).__name__}")
    return len(items)


# ---------- 用户原话存档（2026-12-06 起由状态层钩子写，读写都放在这里，钩子脚本本身不碰文件） ----------
def archive_said(session, project, tool, prompt):
    """把用户的一句话原样追加到 user-said.md。公司工作区或空文本直接返回；同一会话同一句话只存一次；
    单条超过 SAID_MAX_CHARS 截断并加标记。任何失败只记错误日志、不抛出（钩子失败放行）。返回是否写了新条目。"""
    try:
        prompt = str(prompt or "").strip()
        if not prompt or in_company(project):
            return False
        zone = os.path.basename(str(project).replace("\\", "/").rstrip("/")) or str(project)
        head_tail = " · %s · %s" % (session[:40], digest(session, prompt)[:8])
        with exclusive_lock(SAID_FILE):
            text = read_text(SAID_FILE)
            if text is None:
                text = SAID_HEAD + "\n"
            if re.search(r"^### \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · .+?" + re.escape(head_tail) + r"\s*$", text, re.M):
                return False
            body = prompt if len(prompt) <= SAID_MAX_CHARS else "[超长截断：原文超过 %d 字符]" % SAID_MAX_CHARS + prompt[:SAID_MAX_CHARS]
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            write_text_atomic(SAID_FILE, text.rstrip("\n") + "\n\n### %s · %s%s\n%s\n" % (stamp, zone, head_tail, body))
        return True
    except Exception as e:
        log_err(f"archive_said failed: {type(e).__name__}: {e}")
        return False


# ---------- 现行表全文与跨窗口热刷新快照（2026-12-06） ----------
def file_stamp(path):
    """文件的 (修改时间纳秒, 大小)；不存在返回 None。纯 os.stat，不起进程。"""
    try:
        st = os.stat(path)
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return None


def whole_file(path, max_lines, label):
    """整份现行表（去掉首尾空行）；超行截断并附瘦身提示。文件不存在返回 None。注入、热刷新与 summary 共用。"""
    text = read_text(path)
    if text is None:
        return None
    lines = text.strip().splitlines()
    notice = ""
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        notice = f"\n[{label}超 {max_lines} 行已截断，请提示瘦身，全文见 {path}]"
    return "\n".join(lines) + notice


def current_seen():
    return {"prefs": file_stamp(PREFS_FILE), "status": file_stamp(STATUS_FILE)}


def seen_path(project, session):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session) or "unknown"
    return os.path.join(pending_dir(project), ".seen-" + safe + ".json")


def read_seen(project, session):
    return _read_json(seen_path(project, session), None)


def write_seen(project, session, seen=None):
    """记下本会话已经看过的两份现行表的样子。失败只记错误日志。"""
    try:
        _write_json(seen_path(project, session), seen or current_seen())
    except Exception as e:
        log_err(f"write_seen failed: {type(e).__name__}")


REFRESH_TITLE = "[状态层跨窗口热刷新 · 检测到共享记忆已在其他会话更新]"
REFRESH_FILES = (("prefs", "preferences.md", "MAX_PREF_LINES"), ("status", "status.md", "MAX_STATUS_LINES"))


def refresh_output(project, session, event="UserPromptSubmit"):
    """老会话跨窗口热刷新：比较本会话快照与两份现行表的 (mtime_ns, size)。
    没有快照（钩子升级前就开着的会话）补注一次并建快照；有变化就附上变了的那份或两份现行表全文。没变化返回 None。"""
    if not session:
        return None
    try:
        now = current_seen()
        old = read_seen(project, session)
        first = old is None
        changed = [key for key, _name, _cap in REFRESH_FILES if first or (old or {}).get(key) != now[key]]
        if not changed:
            return None
        write_seen(project, session, now)
        parts = [REFRESH_TITLE, "原因：" + ("本会话还没有快照，补注一次现行表" if first
                                          else "以下现行表在本会话上次看到之后被其他窗口或工具改过：" + "、".join(changed))]
        for key, label, cap in REFRESH_FILES:
            if key in changed:
                path = PREFS_FILE if key == "prefs" else STATUS_FILE
                body = whole_file(path, globals()[cap], label)
                parts.append(f"--- {path} 现行全文 ---\n" + (body if body is not None else "（文件不存在）"))
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n\n".join(parts)}}
    except Exception as e:
        log_err(f"refresh failed: {type(e).__name__}: {e}")
        return None


# ---------- 文本读取 ----------
def read_text(path):
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        return text[1:] if text.startswith("\ufeff") else text
    except Exception:
        return None


def read_section(path, marker, max_lines):
    """取 path 里以 marker 开头的一节，到下一个二级标题或文件尾；超行截断并提示。"""
    text = read_text(path)
    if text is None:
        return None, ""
    i = text.find(marker)
    if i < 0:
        return None, ""
    j = text.find("\n## ", i + len(marker))
    section = text[i:j if j > 0 else len(text)].strip()
    lines = section.splitlines()
    notice = ""
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        notice = f"\n[本节超 {max_lines} 行已截断，请提示瘦身，全文见 {path}]"
    return "\n".join(lines), notice


def write_text_atomic(path, text):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)
