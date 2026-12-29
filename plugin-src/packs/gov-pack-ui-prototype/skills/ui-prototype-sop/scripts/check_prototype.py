# -*- coding: utf-8 -*-
"""原型核验：按「语言 × 页面 × 画幅」打开本地 HTML 原型，截图并量几何、收集脚本报错和外部请求；
用 --design-audit 指定了设计技能目录时，再把该技能自带的 scripts/audit-page.js 放进页面执行、取回必改项。

用法：
    python check_prototype.py <原型.html> <输出目录> [--lang zh --lang en] [--page home --page schedule]
                              [--size 390x844 --size 1440x900] [--no-scroll] [--design-audit <设计技能目录>] [--wait 600]

每一轮做四件事：
  - 整页截图，存成 <文件名>_<语言>_<页面>_<宽x高>.png；每张都要用读图工具亲眼看，脚本不能代替看图；
  - 量几何：有没有横向滚动、纵向滚动，哪些最外层元素越出了视口右边；
  - 收集页面脚本错误、控制台 error 和非本地请求（原型要能离线打开，不应有外链）；
  - 执行设计技能的 audit-page.js（给了 --design-audit 时；这类技能的命令行审计入口常因缺依赖跑不起来，这是它们自己给的替代办法）。
    报告里的 advisory 是启发式提示，看过即可；mustFix 是量出来的缺陷，要修。
    审计脚本自己没跑完或超时，记在 audit_errors 里，不算原型的缺陷，但要写进交付说明。
    不给 --design-audit 就不跑审计，其余检查照做。

语言不止一种时，会比较各语言的页面文字：完全一样说明原型没有实现语言切换，报「语言切换未生效」。
只读原型，只往输出目录写 PNG，不改原型。多语言原型要自己实现 ?lang= 参数，多屏原型的关键页要自己实现 ?page= 参数。
退出码：0=全部通过；1=有要修的项（见每一轮的 fails）；2=输入有问题、环境不全或核验没跑完。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

DEFAULT_SIZES = ["390x844", "1440x900"]  # 手机竖屏、桌面
LOCAL_SCHEMES = ("file:", "data:", "about:", "blob:", "filesystem:")
AUDIT_TIMEOUT_MS = 180_000  # 审计脚本会先把整页滚动一遍，长页耗时；超过这个时间就按「没跑完」处理

GEOMETRY = r"""() => {
  const vw = document.documentElement.clientWidth;
  const label = (el) => {
    const cls = typeof el.className === 'string' ? el.className.trim().split(/\s+/)[0] : '';
    return el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (cls ? '.' + cls : '');
  };
  const over = new Set([...document.querySelectorAll('body *')].filter((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.right > vw + 1;
  }));
  const wide = [...over].filter((el) => !over.has(el.parentElement)).slice(0, 30).map(label);
  return {
    hScroll: document.documentElement.scrollWidth > vw + 1,
    vScroll: document.documentElement.scrollHeight > window.innerHeight + 1,
    wide,
    scrollWidth: document.documentElement.scrollWidth,
    scrollHeight: document.documentElement.scrollHeight,
  };
}"""


class InputError(Exception):
    pass


def read_source(arg):
    """校验原型文件：必须是真实存在的 .html 文件。"""
    src = Path(arg)
    if not src.is_file():
        raise InputError(f"找不到文件：{arg}")
    src = src.resolve()
    if src.suffix.lower() not in (".html", ".htm"):
        raise InputError("只接受 .html 文件")
    return src


def parse_size(text):
    parts = text.lower().split("x")
    if len(parts) != 2 or not all(p.isdigit() and int(p) > 0 for p in parts):
        raise InputError(f"画幅要写成「宽x高」且都是正数，找到「{text}」")
    return int(parts[0]), int(parts[1])


def find_audit_script(explicit):
    """找到设计技能目录里的 scripts/audit-page.js；没给目录就返回 None，其余检查照做。"""
    if not explicit:
        return None
    path = Path(explicit) / "scripts" / "audit-page.js"
    if not path.is_file():
        raise InputError(f"这个目录下没有 scripts/audit-page.js：{explicit}")
    return path


def safe_name(text):
    return re.sub(r"[^0-9A-Za-z_-]+", "_", text)[:40]


def open_page(browser, src, size, query, wait):
    """打开一轮用的页面，挂上报错和外部请求的收集器。"""
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})
    page.set_default_timeout(60000)
    errors, external = [], []
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
    page.on("request", lambda r: external.append(r.url[:200])
            if not r.url.startswith(LOCAL_SCHEMES) else None)
    page.goto(src.as_uri() + query)
    page.wait_for_timeout(wait)
    return page, errors, external


def run_audit(page, audit_js):
    """在页面里执行设计审计脚本。返回 (必改项, 审计自身的问题)。
    Playwright 的 evaluate 没有超时，所以在页面里让审计脚本和一个计时器赛跑；审计脚本卡住时计时器先返回。"""
    expr = ("(async () => { window.__designAuditFull = true; let timer;"
            " const timeout = new Promise((r) => { timer = setTimeout(() => r({ __auditTimeout: true }), %d); });"
            " try { return await Promise.race([%s, timeout]); } finally { clearTimeout(timer); })()"
            % (AUDIT_TIMEOUT_MS, audit_js.strip()))
    try:
        res = page.evaluate(expr)
    except Exception as e:  # 审计脚本自己出错不算原型的问题，但要让人看见
        return {}, [f"设计审计没有跑完（脚本自己出错了）：{type(e).__name__} {str(e)[:120]}"]
    if not isinstance(res, dict):
        return {}, [f"设计审计返回了看不懂的结果：{type(res).__name__}"]
    if res.get("__auditTimeout"):
        return {}, [f"设计审计没有跑完（超过 {AUDIT_TIMEOUT_MS // 1000} 秒）"]
    must_fix = {}
    for key, val in (res.get("mustFix") or {}).items():
        items = [str(i[1] if isinstance(i, (list, tuple)) and len(i) > 1 else i)[:160]
                 for i in (val.get("items") or [])[:3]]
        must_fix[key] = {"count": val.get("count", 0), "items": items}
    return must_fix, []


def check_page(browser, src, out, lang, page_name, size, audit_js, wait, no_scroll):
    """一轮：一种语言、一个页面、一个画幅。返回这一轮的报告。"""
    parts = []
    if lang:
        parts.append(f"lang={lang}")
    if page_name:
        parts.append(f"page={page_name}")
    query = ("?" + "&".join(parts)) if parts else ""
    page, errors, external = open_page(browser, src, size, query, wait)
    must_fix, audit_errors = ([], [])
    if audit_js:
        must_fix, audit_errors = run_audit(page, audit_js)
        if audit_errors:  # 审计没跑完：页面可能被滚到一半、审计还在后台跑，关掉重开做后面的检查
            page.close()
            page, more_errors, more_external = open_page(browser, src, size, query, wait)
            errors += more_errors
            external += more_external
    geo = page.evaluate(GEOMETRY)  # 放在审计之后量：审计会把整页滚动一遍，晚加载的内容这时才在
    text_hash = hashlib.sha256(page.evaluate("document.documentElement.innerText").encode("utf-8")).hexdigest()
    name = "_".join([src.stem] + [safe_name(x) for x in (lang, page_name) if x] + [f"{size[0]}x{size[1]}"]) + ".png"
    page.screenshot(path=str(out / name), full_page=True)
    page.close()
    fails = []
    if errors:
        fails.append("脚本报错或控制台错误")
    if external:
        fails.append("外部请求")
    if geo["hScroll"]:
        fails.append("横向滚动")
    if no_scroll and geo["vScroll"]:
        fails.append("纵向滚动")
    if must_fix:
        fails.append("设计必改项")
    return {"lang": lang or "default", "page": page_name or "", "size": f"{size[0]}x{size[1]}", "shot": name,
            "fails": fails, "errors": errors, "external_requests": external, "geometry": geo,
            "design_must_fix": must_fix, "audit_errors": audit_errors, "text_hash": text_hash}


def mark_same_text(runs, langs):
    """同一个页面、同一个画幅下，两种语言的页面文字完全一样：原型没有实现语言切换。"""
    for page_name in {r["page"] for r in runs}:
        for size in {r["size"] for r in runs}:
            group = [r for r in runs if r["page"] == page_name and r["size"] == size and r["lang"] in langs]
            if len(group) > 1 and len({r["text_hash"] for r in group}) == 1:
                for r in group:
                    r["fails"].append("语言切换未生效")


def main(argv=None):
    ap = argparse.ArgumentParser(description="原型核验")
    ap.add_argument("html")
    ap.add_argument("out")
    ap.add_argument("--lang", action="append", default=[], help="语言代码，可重复；每个都会以 ?lang=<代码> 打开一遍")
    ap.add_argument("--page", action="append", default=[], help="页面代码，可重复；每个都会以 ?page=<代码> 打开一遍")
    ap.add_argument("--size", action="append", default=[], help="画幅，宽x高，可重复；默认 390x844 和 1440x900")
    ap.add_argument("--no-scroll", action="store_true", help="固定画幅的单屏页用：出现纵向滚动也算不通过")
    ap.add_argument("--design-audit", help="设计技能目录（里面有 scripts/audit-page.js）；不给就不跑设计审计，其余检查照做")
    ap.add_argument("--wait", type=int, default=600, help="页面加载后等多少毫秒再量")
    a = ap.parse_args(argv)
    try:
        src = read_source(a.html)
        sizes = [parse_size(s) for s in a.size] or [parse_size(s) for s in DEFAULT_SIZES]
        audit = find_audit_script(a.design_audit)
    except (InputError, OSError) as e:
        print(f"[输入有问题] {e}", file=sys.stderr)
        return 2
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        print(f"[环境] 当前 Python 没装 Playwright，没法打开原型：{e}", file=sys.stderr)
        return 2
    runs = []
    try:
        audit_js = audit.read_text(encoding="utf-8") if audit else ""
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                raise RuntimeError(f"Chromium 没起来。装了 Playwright 但没装浏览器时，运行 "
                                   f"`\"{sys.executable}\" -m playwright install chromium`：{e}")
            try:
                for lang in (a.lang or [""]):
                    for page_name in (a.page or [""]):
                        for size in sizes:
                            runs.append(check_page(browser, src, out, lang, page_name, size, audit_js, a.wait, a.no_scroll))
            finally:
                browser.close()
    except Exception as e:  # 环境故障不是原型的缺陷：单独一个退出码，报告里留已完成的部分
        print(json.dumps({"ok": False, "html": str(src), "incomplete": str(e)[:300], "runs": runs},
                         ensure_ascii=False, indent=1))
        print(f"[环境] 核验没有跑完：{e}", file=sys.stderr)
        return 2
    mark_same_text(runs, set(a.lang))
    ok = not any(r["fails"] for r in runs)
    print(json.dumps({"ok": ok, "html": str(src), "design_audit": str(audit) if audit else None, "runs": runs},
                     ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
