# -*- coding: utf-8 -*-
"""跨工作区共用的 LLM-Wiki 轻量维护 CLI（纯标准库，零常驻进程；2026-12-08 起九个个人工作区一处维护）。

    wiki_ops.py clip --url 网址 | --text 正文 | --file 本地文件 | --from-inbox   剪藏入 raw/ 并锁 SHA-256
    wiki_ops.py lint [--json]                                                   六项门禁（防幻觉）
    wiki_ops.py status [--json] | decide --query 原话 [--summary 产出] [--json]       现状摘要 | 收不收的判定

操作哪个工作区由 --root 指定（指向该区的 llm-wiki 目录），写在子命令前后都认；不给时按当前目录推断，
推断不出退 2。用 python -X utf8 运行。退出码：0 成功；1 lint 有违规、内容命中隐私红线或运行失败；
2 参数用法错误；3 目标页面受登录或反爬保护（不绕过）。
raw/ 写入后只读不改；wiki/ 每篇专题页必挂真实存在的 file:/// 原件锚点。家规见各工作区 llm-wiki/AGENTS.md。
"""
import argparse
import datetime as dt
import hashlib
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

def default_root():
    """没给 --root 时操作哪个 llm-wiki：当前目录是工作区根就取它的 llm-wiki，当前目录就在 llm-wiki 里就取当前目录；
    都不是就不猜——宁可退 2，也不把原件写进不相干的目录。"""
    cwd = Path.cwd()
    if (cwd / "llm-wiki" / "AGENTS.md").is_file():
        return cwd / "llm-wiki"
    if (cwd / "AGENTS.md").is_file() and (cwd / "wiki" / "index.md").is_file():
        return cwd
    return None


# 宿主工作区的转发模块（若有）加载完本文件后会把 ROOT 改写成它自己那个工作区，
# 所以旧的无参调用照常指回宿主区；直接调用本文件时按当前目录推断。
ROOT = default_root()
# 收件箱目录可用环境变量 WIKI_INBOX_DIR 覆盖；默认放在用户主目录下的通用位置。
INBOX_DIR = Path(os.environ.get("WIKI_INBOX_DIR") or (Path.home() / ".agent-government" / "wiki-inbox"))
# 本地代理地址可用环境变量 WIKI_PROXY_URL 覆盖；留空表示不探测代理、始终直连。
PROXY_URL = os.environ.get("WIKI_PROXY_URL", "http://127.0.0.1:7890").strip()
PROXY = tuple(PROXY_URL.split("//", 1)[-1].rsplit(":", 1)) if PROXY_URL else ("127.0.0.1", 7890)
TIMEOUT = 15
MAX_BYTES = 5 * 1024 * 1024
MAX_LINES = 200
MIN_BODY_CHARS = 150
USER_AGENT = "llm-wiki-clip/1.0 (personal knowledge clip; python-urllib)"
INFRA = {"index.md", "log.md"}                    # wiki/ 根下的基础设施页，不算专题页
WIKI_MARKS = ("http://", "https://", "[wiki]", "#wiki")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")      # 与图谱解析器同一写法
FILELINK_RE = re.compile(r"\]\((file:///[^)\s]+)\)")
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
H1_RE = re.compile(r"^# \S", re.MULTILINE)
LOG_ENTRY_RE = re.compile(r"^##\s+\[(\d{4}-\d{2}-\d{2})\]\s+(\w+)\s*\|\s*(.+)$", re.MULTILINE)
CATEGORY_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)
EXIT_FAIL, EXIT_BLOCKED, EXIT_USAGE = 1, 3, 2
BLOCKED_HINT = "目标页面受登录或反爬保护，不执行绕过；请复制文字后用 `--text` 投喂"

# 反爬与登录墙特征。挑战类特征命中即拦；登录付费类只在标题、正文开头或短正文里命中才拦，避免误伤提到「登录」的正常文章。
CHALLENGE_MARKS = (
    "verify you are human", "verifying you are human", "human verification", "are you a robot",
    "人机验证", "完成安全验证", "滑块验证", "拖动滑块", "访问过于频繁", "操作过于频繁",
    "just a moment", "attention required", "checking your browser", "enable javascript and cookies to continue",
    "cf-chl", "cf_chl_", "challenge-platform", "g-recaptcha", "recaptcha/api", "hcaptcha.com",
)
LOGIN_MARKS = (
    "登录后查看", "登录后继续", "登录后阅读", "登录后才能", "请登录后", "请先登录", "登录即可查看",
    "sign in to continue", "log in to continue", "login to continue", "please sign in", "please log in",
    "subscribe to continue", "订阅后继续", "订阅后阅读", "解锁全文", "购买后阅读",
)
WEAK_MARKS = ("captcha", "turnstile", "paywall", "付费墙")
LOGIN_PATHS = {"login", "signin", "sign-in", "log-in", "passport"}

# ⑥ 隐私红线。密钥类规则扫全目录；客户报价与联系方式类规则只扫内容层（tools/ 是规则字面量本身）。
# 客户名录不做硬编码：从环境变量 WIKI_PRIVACY_TERMS（JSON：规则名 → 正则）或模块旁 wiki_privacy_terms.json
# 读取，未配置时为空匹配，只靠下面的通用模式；配置里可用 (?!后缀) 负向断言放行特定路径（如紧跟「做视频」的自己的视频区）。
def _org_rules():
    raw = os.environ.get("WIKI_PRIVACY_TERMS")
    config = Path(__file__).with_name("wiki_privacy_terms.json")
    if not raw and config.is_file():
        raw = config.read_text(encoding="utf-8")
    if not raw:
        return ()
    try:
        table = json.loads(raw)
    except json.JSONDecodeError:
        return ()
    rules = []
    for name, pattern in table.items():
        try:
            rules.append((str(name), re.compile(str(pattern))))
        except re.error:
            continue
    return tuple(rules)


ORG_RULES = _org_rules()
SECRET_RULES = (
    # 含密钥样式的字面量一律运行时拼出来，避免隐私扫描把本文件自己判成泄露（编译出的正则与原写法一致）
    ("密钥-OpenAI", re.compile(r"\bsk" + "-" + r"[A-Za-z0-9_-]{20,}")),
    ("密钥-GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("密钥-AWS", re.compile(r"AK" + "IA" + r"[0-9A-Z]{16}\b")),
    ("密钥-私钥块", re.compile("-" * 5 + r"BEGIN [A-Z ]*PRIVATE KEY" + "-" * 5)),
    ("密钥-智谱格式", re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b")),
    ("密钥-JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("密钥-Slack回调", re.compile(r"hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]+")),
    ("凭据赋值", re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|secret|password|passwd"
                            r"|client[_-]?secret|private[_-]?token|auth[_-]?token)\b\s*[:=：]\s*"
                            r"[\"']?([A-Za-z0-9_\-./+=]{8,})(?![\w.(])")),
)
CONTENT_RULES = ORG_RULES + (
    ("报价", re.compile(r"报价单|报价明细|含税报价|成交价|合同金额|付款条件|单价表|折扣率")),
    # 手机号两侧加十六进制字符守卫：避免把 manifest 里的 SHA-256 哈希串偶现的连续数字误报成手机号
    ("手机号", re.compile(r"(?<![0-9A-Fa-f])1[3-9]\d{9}(?![0-9A-Fa-f])")),
    ("座机号", re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)")),
    ("身份证号", re.compile(r"(?<!\d)[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
                            r"\d{3}[\dXx](?!\d)")),
    ("邮箱", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("即时通讯号", re.compile(r"(?:微信|wechat|wx|QQ|钉钉|飞书)\s*[:：#=]\s*[A-Za-z0-9_-]{5,}", re.IGNORECASE)),
)
TEXT_SUFFIXES = {".md", ".txt", ".json", ".jsonl", ".py", ".pyw", ".html", ".htm", ".csv", ".log",
                 ".rst", ".yaml", ".yml", ""}


class Blocked(Exception):
    """目标页面受登录墙、付费墙或反爬挑战保护：停止抓取，不绕过。"""


class PrivacyHit(Exception):
    """待写入内容命中隐私红线：不落盘。"""

    def __init__(self, hits):
        super().__init__("内容命中隐私红线")
        self.hits = hits


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def now_stamp():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(text):
    """标题转小写字母数字连字符；纯中文等取不出字符时用 note-加标题散列前 8 位。"""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].rstrip("-")
    return slug or "note-" + sha256_bytes(text.encode("utf-8"))[:8]


def slug_argument(value):
    if not SLUG_RE.match(value):
        raise argparse.ArgumentTypeError("只能用小写字母、数字和连字符，如 llm-wiki-pattern-notes")
    return value


# ---------------------------------------------------------------- 网页抓取（场景一）

def check_public_url(url):
    """只允许 http/https；按解析出的地址校验，拒绝本机、环回、私有、链路本地、组播与保留地址。"""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError("只支持 http/https 网址")
    host = parts.hostname
    if not host:
        raise ValueError("网址缺少主机名")
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        raise ValueError("不允许请求本机地址")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    for info in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP):
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if (address.is_private or address.is_loopback or address.is_reserved or address.is_link_local
                or address.is_multicast or address.is_unspecified):
            raise ValueError(f"目标主机 {host} 解析到非公网地址 {address}，拒绝请求")


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """每一跳重定向都先校验目标主机，防止公开网址跳回本机或内网地址。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(request, timeout):
    """配置的本地代理在监听就走代理；没配置或没监听则直连，不读环境变量里写死的代理设置。"""
    try:
        if not PROXY_URL:
            raise OSError("no proxy configured")
        with socket.create_connection(PROXY, timeout=1):
            handler = urllib.request.ProxyHandler({"http": PROXY_URL, "https": PROXY_URL})
    except OSError:
        handler = urllib.request.ProxyHandler({})
    return urllib.request.build_opener(CheckedRedirect(), handler).open(request, timeout=timeout)


def decode_html(data, charset):
    meta = re.search(rb"charset=[\"']?([A-Za-z0-9_-]+)", data[:4096])
    for candidate in (charset, meta.group(1).decode("ascii") if meta else None, "utf-8", "gb18030"):
        if not candidate:
            continue
        try:
            return data.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")


class TextExtractor(HTMLParser):
    """把网页正文提成干净 Markdown：丢 script/style/nav/footer 等，标题转 #，列表转 -，pre 转代码围栏。"""
    SKIP = {"script", "style", "nav", "footer", "noscript", "svg", "template", "iframe"}
    BLOCK = {"p", "div", "section", "article", "main", "header", "aside", "blockquote", "table", "thead",
             "tbody", "tr", "ul", "ol", "figure", "figcaption", "address", "dl", "dt", "dd", "details", "summary"}
    HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts, self.out = [], []
        self._skipping, self._pre, self._in_title = [], 0, False

    def handle_starttag(self, tag, attrs):
        if self._skipping:
            if tag in self.SKIP:
                self._skipping.append(tag)
            return
        if tag in self.SKIP:
            self._skipping.append(tag)
        elif tag == "title":
            self._in_title = True
        elif tag == "br":
            self.out.append("\n")
        elif tag in self.HEADINGS:
            self.out.append("\n\n" + "#" * self.HEADINGS[tag] + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "pre":
            self._pre += 1
            self.out.append("\n\n```\n")
        elif tag == "code" and not self._pre:
            self.out.append("`")
        elif tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if self._skipping:
            if tag in self._skipping:          # 连同它里面未闭合的子标签一起出栈
                del self._skipping[self._skipping.index(tag):]
            return
        if tag == "title":
            self._in_title = False
        elif tag in self.HEADINGS:
            self.out.append("\n\n")
        elif tag == "li":
            self.out.append("\n")
        elif tag == "pre":
            self._pre = max(self._pre - 1, 0)
            self.out.append("\n```\n\n")
        elif tag == "code" and not self._pre:
            self.out.append("`")
        elif tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if self._skipping:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.out.append(data)


def html_to_markdown(html):
    """返回 (页面标题, 正文 Markdown)。围栏外逐行折叠空白，围栏内保留缩进。"""
    parser = TextExtractor()
    parser.feed(html)
    parser.close()
    title = re.sub(r"\s+", " ", "".join(parser.title_parts)).strip()
    text = "".join(parser.out).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines, in_fence = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            lines.append(line.rstrip())
        elif in_fence:
            lines.append(line)
        else:
            lines.append(re.sub(r"[ \t]{2,}", " ", line).strip())
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    return title, body


def detect_block(title, body, final_url=""):
    """命中登录墙、付费墙或反爬挑战时返回原因，否则返回 None。"""
    haystack = (title + "\n" + body).lower()
    for mark in CHALLENGE_MARKS:
        if mark in haystack:
            return f"页面含反爬挑战特征「{mark}」"
    head = (title + "\n" + body[:600]).lower()
    short = len(body) < 800
    for mark in LOGIN_MARKS:
        if mark in head or (short and mark in haystack):
            return f"页面要求登录或订阅后才能阅读「{mark}」"
    for mark in WEAK_MARKS:
        if mark in title.lower() or (short and mark in haystack):
            return f"页面疑似验证码或付费墙页「{mark}」"
    segments = urllib.parse.urlsplit(final_url)
    host = (segments.hostname or "").lower()
    if host.startswith(("login.", "passport.", "signin.", "auth.")) or set(segments.path.lower().split("/")) & LOGIN_PATHS:
        return "页面被重定向到登录页"
    return None


def fetch_url(url):
    """抓公开网页并提成 Markdown，返回 (标题, 正文)；非 HTML 响应原样保留。受保护页面抛 Blocked。"""
    check_public_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    })
    try:
        response = _open_url(request, TIMEOUT)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429):
            raise Blocked(f"HTTP {exc.code}") from None
        raise
    with response:
        final_url = response.geturl()
        charset = response.headers.get_content_charset()
        content_type = response.headers.get_content_type()
        data = response.read(MAX_BYTES)
    decoded = decode_html(data, charset)
    if content_type in ("text/html", "application/xhtml+xml"):
        title, body = html_to_markdown(decoded)
    else:                                   # text/plain、text/markdown 等原样保留，不当 HTML 解析
        heading = re.search(r"^# (.+)$", decoded, re.MULTILINE)
        title, body = heading.group(1).strip() if heading else url, decoded.strip("\n")
    reason = detect_block(title, body, final_url)
    if reason:
        raise Blocked(reason)
    if len(body) < MIN_BODY_CHARS:
        raise ValueError("页面没有提取到正文（可能需要 JavaScript 渲染），未写入 raw/")
    if content_type in ("text/html", "application/xhtml+xml") and not H1_RE.search(body):
        body = f"# {title}\n\n{body}"
    return title, body


# ---------------------------------------------------------------- raw/ 原件层

def load_manifest(root):
    path = Path(root) / "raw" / "manifest.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"schema": 1, "entries": []}


def save_manifest(root, manifest):
    path = Path(root) / "raw" / "manifest.json"
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(temp, path)


def scan_text(text, rules):
    """逐行扫规则；样本里把命中片段换成 ****，不把密钥或号码回显出来。"""
    hits = []
    for lineno, line in enumerate(text.split("\n"), 1):
        for name, pattern in rules:
            match = pattern.search(line)
            if match:
                hits.append({"rule": name, "line": lineno,
                             "sample": (line[:match.start()] + "****" + line[match.end():]).strip()[:80]})
    return hits


def scan_privacy(root):
    hits = []
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        rel = path.relative_to(root).as_posix()
        rules = SECRET_RULES if rel.startswith("tools/") else SECRET_RULES + CONTENT_RULES
        hits.extend(dict(hit, file=rel) for hit in scan_text(path.read_text(encoding="utf-8", errors="replace"), rules))
    return hits


def store_raw(root, body, *, title, source, origin, source_url=None, note="", slug=None, dry_run=False):
    """写 raw/YYYYMMDD-<slug>.md 并登记 manifest。同网址或同正文散列已在账则去重不写。"""
    body = body.strip() + "\n"
    if len(body.strip()) < 1:
        raise ValueError("正文为空")
    content_sha = sha256_bytes(body.strip().encode("utf-8"))
    manifest = load_manifest(root)
    raw = Path(root) / "raw"
    for entry in manifest["entries"]:
        same_url = bool(source_url) and entry.get("source_url") == source_url
        if same_url or entry.get("content_sha256") == content_sha:
            return {"ok": True, "dedup": True, "reason": "同网址" if same_url else "同正文",
                    "file": (raw / entry["file"]).as_posix()}
    hits = scan_text(body, SECRET_RULES + CONTENT_RULES)
    if hits:
        raise PrivacyHit(hits)
    stem = slug or slugify(title)
    if not SLUG_RE.match(stem):
        raise ValueError("文件名主体不合规：" + stem)
    name = f"{dt.date.today():%Y%m%d}-{stem}.md"
    serial = 2
    while (raw / name).exists():
        name = f"{dt.date.today():%Y%m%d}-{stem}-{serial}.md"
        serial += 1
    target = raw / name
    if not target.resolve().is_relative_to(raw.resolve() if raw.exists() else raw.absolute()):
        raise ValueError("原件路径越出 raw/ 目录")
    if dry_run:
        return {"ok": True, "dry_run": True, "would_write": target.as_posix(), "chars": len(body)}
    header = {"title": title, "source": source, "source_url": source_url, "origin": origin,
              "clipped_at": now_stamp(), "note": note}
    lines = ["---"] + [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in header.items()] + ["---", ""]
    data = ("\n".join(lines) + body).encode("utf-8")
    raw.mkdir(parents=True, exist_ok=True)
    with open(target, "xb") as stream:
        stream.write(data)
    manifest["entries"].append({
        "file": name, "sha256": sha256_bytes(data), "content_sha256": content_sha, "source_url": source_url,
        "origin": origin, "source": source, "title": title, "clipped_at": header["clipped_at"],
        "chars": len(body), "lines": body.count("\n"),
    })
    save_manifest(root, manifest)
    return {"ok": True, "dedup": False, "file": target.as_posix(), "sha256": sha256_bytes(data), "chars": len(body)}


def parse_inbox_file(text):
    """收件箱按天文件：每条以「- HH:MM｜正文」起头，后面不以「- 」开头的非空行是上一条的续行。"""
    entries, current = [], None
    for line in text.splitlines():
        if line.startswith("- "):
            current = {"time": "", "body": line[2:].rstrip(), "lines": [line.rstrip()]}
            match = re.match(r"(\d{1,2}:\d{2})\s*[｜|]\s*(.*)", current["body"])
            if match:
                current["time"], current["body"] = match.group(1), match.group(2)
            entries.append(current)
        elif current is not None and line.strip():
            current["lines"].append(line.rstrip())
            current["body"] += "\n" + line.strip()
    return entries


def collect_inbox(inbox, manifest):
    """只读扫描收件箱，挑出带网址或 [wiki]/#wiki 标记的条目；纯漫剧灵感等其余条目不动。"""
    known = {entry.get("content_sha256") for entry in manifest["entries"]}
    scanned, hits = 0, []
    for path in sorted(Path(inbox).glob("*.md")):
        scanned += 1
        for entry in parse_inbox_file(path.read_text(encoding="utf-8", errors="replace")):
            text = "\n".join(entry["lines"])
            marks = [mark for mark in WIKI_MARKS if mark in text]
            if not marks:
                continue
            body = text.strip() + "\n"
            digest = sha256_bytes(body.strip().encode("utf-8"))
            hits.append({"inbox_file": path.name, "time": entry["time"], "markers": marks,
                         "preview": entry["body"][:60], "body": body, "already_clipped": digest in known})
    return scanned, hits


def clip_inbox(root, inbox, dry_run):
    manifest = load_manifest(root)
    scanned, hits = collect_inbox(inbox, manifest)
    result = {"ok": True, "dry_run": dry_run, "scanned_files": scanned, "matched": len(hits),
              "entries": [], "pending_compile": [], "privacy_skipped": []}
    for hit in hits:
        item = {key: hit[key] for key in ("inbox_file", "time", "markers", "preview", "already_clipped")}
        result["entries"].append(item)
        if dry_run:
            continue
        try:
            written = store_raw(root, hit["body"], title=f"收件箱 {hit['inbox_file'][:-3]} {hit['time']}".strip(),
                                source=f"灵感收件箱/收件箱/{hit['inbox_file']}", origin="inbox",
                                slug=f"inbox-{digest8(hit['body'])}")
        except PrivacyHit as exc:
            result["privacy_skipped"].append(dict(item, hits=exc.hits))
            continue
        item["raw_file"] = Path(written["file"]).name
        if not written["dedup"]:
            result["pending_compile"].append(written["file"])
    if result["privacy_skipped"]:
        result["ok"] = False
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else EXIT_FAIL


def digest8(text):
    return sha256_bytes(text.strip().encode("utf-8"))[:8]


def cmd_clip(args, root, inbox):
    if args.from_inbox:
        return clip_inbox(root, inbox or getattr(args, "inbox", None) or INBOX_DIR, args.dry_run)
    if args.url:
        title, body = fetch_url(args.url)
        title, source, origin = args.title or title or args.url, "网页抓取", "url"
    elif args.text is not None:
        title, body, source, origin = args.title or "未命名剪藏", args.text, "粘贴文本", "text"
    else:
        path = Path(args.file)
        title, body, source, origin = args.title or path.stem, path.read_text(encoding="utf-8"), "本地文件导入", "file"
    written = store_raw(root, body, title=title, source=args.source or source, origin=origin,
                        source_url=args.url, note=args.note or "", slug=args.slug, dry_run=args.dry_run)
    if not written.get("dedup") and not written.get("dry_run"):
        written["pending_compile"] = [written["file"]]
    print(json.dumps(written, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- lint 六项门禁

def wiki_pages(root):
    """专题页：wiki/ 下除根级 index.md、log.md 外的全部 .md。"""
    wiki = Path(root) / "wiki"
    if not wiki.is_dir():
        return []
    return [path for path in sorted(wiki.rglob("*.md")) if not (path.parent == wiki and path.name in INFRA)]


def read_text(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def parse_frontmatter(text):
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    fields = {}
    for line in match.group(1).split("\n"):
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip()
    return fields


def count_lines(path):
    with open(path, encoding="utf-8", errors="replace") as stream:
        return sum(1 for _ in stream)


def check_file_link(link):
    """file:///<盘符>:/目录/x.md#L10-L20 → None（有效）或问题描述；路径必须真实存在，行号不得越界。"""
    location = urllib.parse.unquote(link[len("file:///"):])
    path_part, _, fragment = location.partition("#")
    path = Path(path_part)
    if not path.is_file():
        return "锚点文件不存在"
    if not fragment:
        return None
    match = re.fullmatch(r"L(\d+)(?:-L(\d+))?", fragment)
    if not match:
        return "锚点行号应写成 #L10 或 #L10-L20"
    start, end = int(match.group(1)), int(match.group(2) or match.group(1))
    if start < 1 or end < start:
        return "锚点行号范围无效"
    total = count_lines(path)
    if end > total:
        return f"锚点行号超出文件末尾（共 {total} 行）"
    return None


def lint(root):
    root = Path(root)
    wiki, raw = root / "wiki", root / "raw"
    pages = wiki_pages(root)
    every_md = sorted(wiki.rglob("*.md")) if wiki.is_dir() else []
    index_targets = {match.group(1).strip().lower() for match in WIKILINK_RE.finditer(read_text(wiki / "index.md"))}

    orphans = [path.relative_to(wiki).as_posix() for path in pages if path.stem.lower() not in index_targets]

    # 与图谱解析器同一口径：全库 stem 唯一才按 basename 解析，重名 basename 不参与解析
    stem_counts = {}
    for path in pages:
        stem_counts[path.stem.lower()] = stem_counts.get(path.stem.lower(), 0) + 1
    duplicates = sorted(stem for stem, count in stem_counts.items() if count > 1)
    by_stem = {path.relative_to(wiki).with_suffix("").as_posix().lower(): path for path in pages}
    unique = {stem: path for stem, path in by_stem.items() if stem_counts[path.stem.lower()] == 1}

    def resolve(target):
        key = target.strip().lower()
        if key in unique:
            return unique[key]
        tail = [path for stem, path in unique.items() if stem.rsplit("/", 1)[-1] == key]
        return tail[0] if len(tail) == 1 else None

    unresolved, links = [], 0
    for path in every_md:
        is_infra = path.parent == wiki and path.name in INFRA
        for match in WIKILINK_RE.finditer(read_text(path)):
            if not is_infra:
                links += 1
            if resolve(match.group(1)) is None:
                unresolved.append({"page": path.relative_to(wiki).as_posix(), "target": match.group(1).strip()})

    anchor_issues = []
    for path in pages:
        rel, text = path.relative_to(wiki).as_posix(), read_text(path)
        fields = parse_frontmatter(text)
        missing = [key for key in ("title", "updated", "tags") if not fields.get(key, "").strip()]
        if missing:
            anchor_issues.append({"page": rel, "problem": "frontmatter 缺 " + "、".join(missing)})
        if not H1_RE.search(text):
            anchor_issues.append({"page": rel, "problem": "缺一级标题"})
        file_links = FILELINK_RE.findall(text)
        if not file_links:
            anchor_issues.append({"page": rel, "problem": "没有 file:/// 原件锚点"})
        for link in file_links:
            issue = check_file_link(link)
            if issue:
                anchor_issues.append({"page": rel, "problem": issue, "link": link})

    oversize = []
    for path in pages:
        lines = len(read_text(path).splitlines())
        if lines > MAX_LINES:
            oversize.append({"page": path.relative_to(wiki).as_posix(), "lines": lines})

    manifest = load_manifest(root)
    registered = {entry["file"] for entry in manifest["entries"]}
    raw_issues = []
    for entry in manifest["entries"]:
        path = raw / entry["file"]
        if not path.is_file():
            raw_issues.append({"file": entry["file"], "problem": "原件缺失"})
        elif sha256_bytes(path.read_bytes()) != entry["sha256"]:
            raw_issues.append({"file": entry["file"], "problem": "原件被改动，SHA-256 与入库时不一致"})
    for path in sorted(raw.iterdir()) if raw.is_dir() else []:
        if path.is_file() and path.name != "manifest.json" and not path.name.startswith(".") and path.name not in registered:
            raw_issues.append({"file": path.name, "problem": "未登记进 manifest.json"})

    privacy = scan_privacy(root)

    checks = {
        "1_孤儿页": orphans,
        "2_死链与重名": unresolved + [{"duplicate": name} for name in duplicates],
        "3_溯源锚点": anchor_issues,
        "4_单页体量": oversize,
        "5_原件不可变": raw_issues,
        "6_隐私红线": privacy,
    }
    report = {
        "ok": not any(checks.values()),
        "root": root.as_posix(),
        "pages": len(pages),
        "raw_files": len(registered),
        "wikilinks": links,
        "checks": {name: {"ok": not issues, "violations": issues} for name, issues in checks.items()},
        "customer_terms": "客户名录来自配置（环境变量 WIKI_PRIVACY_TERMS 或模块旁 wiki_privacy_terms.json），未配置时为空匹配",
    }
    return report


def summarize(report):
    passed = sum(1 for check in report["checks"].values() if check["ok"])
    print(f"lint {report['root']}：{'通过' if report['ok'] else '有违规'}（{passed}/{len(report['checks'])}）")
    print(f"  专题页 {report['pages']} 篇，原件 {report['raw_files']} 份，双链 {report['wikilinks']} 条")
    for name, check in report["checks"].items():
        print(f"  [{'通过' if check['ok'] else '违规'}] {name}")
        for item in check["violations"]:
            print("      - " + json.dumps(item, ensure_ascii=False))


def status(root):
    root = Path(root)
    wiki = root / "wiki"
    report = lint(root)
    log_entries = [{"date": match.group(1), "op": match.group(2), "title": match.group(3).strip()}
                   for match in LOG_ENTRY_RE.finditer(read_text(wiki / "log.md"))]
    return {
        "root": root.as_posix(),
        "raw_files": len(load_manifest(root)["entries"]),
        "pages": len(wiki_pages(root)),
        "categories": [match.group(1).strip() for match in CATEGORY_RE.finditer(read_text(wiki / "index.md"))],
        "wikilinks": report["wikilinks"],
        "recent_log": log_entries[-3:],
        "lint": {"ok": report["ok"],
                 "passed": f"{sum(1 for check in report['checks'].values() if check['ok'])}/{len(report['checks'])}",
                 "failed": [name for name, check in report["checks"].items() if not check["ok"]]},
    }


def print_status(report):
    print(f"LLM-Wiki 现状 {report['root']}")
    print(f"  原件 {report['raw_files']} 份，专题页 {report['pages']} 篇，双链 {report['wikilinks']} 条")
    print("  分类：" + ("、".join(report["categories"]) or "无"))
    print(f"  lint：{'通过' if report['lint']['ok'] else '有违规'}（{report['lint']['passed']}）")
    for entry in report["recent_log"]:
        print(f"  [{entry['date']}] {entry['op']} | {entry['title']}")


def cmd_lint(args, root):
    report = lint(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summarize(report)
    return 0 if report["ok"] else EXIT_FAIL


def cmd_status(args, root):
    report = status(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_status(report)
    return 0


def root_option(parser):
    """--root 同时挂在主解析器和每个子解析器上，写在子命令前后都认（坑表 P157）。
    默认值必须是 SUPPRESS：子解析器先在自己的新命名空间里解析再整份覆盖回主命名空间，
    默认值用 None 会把写在子命令前面的 --root 冲掉。每个解析器各建一个新的父解析器，不共用参数对象。
    （多解析器各建父解析器这一手是实测踩坑后定的，照抄即可。）"""
    parser.add_argument("--root", default=argparse.SUPPRESS,
                        help="本区 llm-wiki 目录；不给时按当前目录推断，推断不出退 2")
    return parser


def build_parser():
    parser = root_option(argparse.ArgumentParser(
        prog="wiki_ops.py",
        description="跨工作区共用的 LLM-Wiki 轻量维护 CLI：raw/ 只读原件层、wiki/ 编译层、六项防幻觉门禁。",
        epilog="退出码：0 成功；1 lint 有违规、内容命中隐私红线或运行失败；2 参数用法错误；"
               "3 目标页面受登录或反爬保护（不绕过）。"))
    sub = parser.add_subparsers(dest="command", required=True, metavar="{clip,lint,status,decide}")
    clip = sub.add_parser("clip", help="剪藏入 raw/ 并锁 SHA-256；同网址或同正文幂等去重",
                          parents=[root_option(argparse.ArgumentParser(add_help=False))])
    source = clip.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="公开网页网址；遇登录墙或反爬挑战立即停止，退出码 3")
    source.add_argument("--text", help="直接投喂的正文")
    source.add_argument("--file", help="本地 UTF-8 文本文件")
    source.add_argument("--from-inbox", action="store_true", help="只读扫描灵感收件箱，转入带网址或 [wiki] 标记的条目")
    clip.add_argument("--title", help="标题；不给时网址模式取页面标题")
    clip.add_argument("--source", help="来源说明，如 小红书、公众号、某次调研")
    clip.add_argument("--note", help="用户的批注")
    clip.add_argument("--slug", type=slug_argument, help="固定文件名主体（小写字母、数字、连字符）")
    clip.add_argument("--dry-run", action="store_true", help="只列出将写入的内容，不落盘")
    clip.add_argument("--inbox", help="灵感收件箱目录；不给时用 WIKI_INBOX_DIR 或内置默认位置")
    lint_parser = sub.add_parser("lint", help="六项门禁：孤儿页、死链重名、溯源锚点、单页体量、原件不可变、隐私红线",
                                 parents=[root_option(argparse.ArgumentParser(add_help=False))])
    lint_parser.add_argument("--json", action="store_true", help="输出 JSON")
    status_parser = sub.add_parser("status", help="原件数、专题页数、分类、双链、最近 3 条操作与 lint 摘要",
                                   parents=[root_option(argparse.ArgumentParser(add_help=False))])
    status_parser.add_argument("--json", action="store_true", help="输出 JSON")
    # decide 的分类逻辑在同目录 wiki_decide.py；解析器、参数校验与分发都挂在 lint() 之后，避免前面各节的行号锚点漂移
    decide = sub.add_parser("decide", help="三收三不收判定：本轮内容该主动编进 Wiki、跳过，还是问半句",
                            parents=[root_option(argparse.ArgumentParser(add_help=False))])
    decide.add_argument("--query", type=non_empty_argument, required=True, help="用户的原话；必填")
    decide.add_argument("--summary", default="", help="本轮产出摘要；外链消化、体系复盘等靠它判定")
    decide.add_argument("--inbox-unclipped", type=non_negative_int, default=0,
                        help="灵感收件箱里尚未入账的网址或 [wiki]/#wiki 条目数")
    decide.add_argument("--unapproved-scout", action="store_true", help="标记为未经用户批红的定期采风周报")
    decide.add_argument("--json", action="store_true", help="输出 JSON；不传则输出一行可读摘要")
    return parser


def non_empty_argument(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("原话不能全空白")
    return value


def non_negative_int(value):
    number = int(value)                    # 不是整数时由 int() 抛 ValueError，argparse 转成用法错误
    if number < 0:
        raise argparse.ArgumentTypeError("不能是负数")
    return number


def cmd_decide(args):
    """三收三不收判定：只负责挂载与输出，正常判定恒退出 0。"""
    import wiki_decide                    # 局部导入，模块顶层保持原样
    result = wiki_decide.decide(args.query, summary=args.summary, inbox_unclipped=args.inbox_unclipped,
                                unapproved_scout=args.unapproved_scout)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(wiki_decide.one_line(result))
    return 0


def main(argv=None, root=None, inbox=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    # 取值优先级：函数参数 root ＞ 命令行 --root ＞ 模块默认 ROOT；三者都没有就不猜目录
    chosen = root or getattr(args, "root", None) or ROOT
    if not chosen:
        print("wiki_ops 未完成：不知道该操作哪个工作区。请加 --root <工作区>/llm-wiki（写在子命令前后均可），"
              "或在工作区根目录下运行。", file=sys.stderr)
        return EXIT_USAGE
    root = Path(chosen)
    try:
        if args.command == "clip":
            return cmd_clip(args, root, inbox)
        if args.command == "lint":
            return cmd_lint(args, root)
        if args.command == "decide":
            return cmd_decide(args)
        return cmd_status(args, root)
    except Blocked as exc:
        print(f"{BLOCKED_HINT}（{exc}）", file=sys.stderr)
        return EXIT_BLOCKED
    except PrivacyHit as exc:
        print("内容命中隐私红线，未写入 raw/：" + json.dumps(exc.hits, ensure_ascii=False), file=sys.stderr)
        return EXIT_FAIL
    except urllib.error.URLError as exc:
        # 证书链不完整或被中间设备改写时会走到这里：只换一句听得懂的提示，绝不关闭证书校验
        if isinstance(exc.reason, ssl.SSLCertVerificationError):
            detail = getattr(exc.reason, "verify_message", "") or exc.reason
            print(f"目标站点 TLS 证书校验未通过（{detail}），不关闭校验、不绕过；"
                  f"请复制文字后用 `--text` 投喂", file=sys.stderr)
        else:
            print(f"wiki_ops 未完成：网络错误 {exc}", file=sys.stderr)
        return EXIT_FAIL
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"wiki_ops 未完成：{type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
