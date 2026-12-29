# -*- coding: utf-8 -*-
"""gov-pack-ui-prototype 环境体检。

用法：python -X utf8 doctor.py --json
只读探测：Python 版本、Playwright、配套 Chromium（只查浏览器目录，不启动浏览器）。
缺可选依赖报黄牌，不崩溃。退出码：0=ok 或 warn；1=fail；2=用法错误。
"""
import importlib
import json
import os
import sys
from pathlib import Path

PACK = "gov-pack-ui-prototype"
MIN_PYTHON = (3, 11)


def py_version():
    return "%d.%d.%d" % sys.version_info[:3]


def browser_dirs():
    local = os.environ.get("LOCALAPPDATA")
    roots = [Path(local) / "ms-playwright"] if local else []
    roots.append(Path.home() / ".cache" / "ms-playwright")
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        roots.insert(0, Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]))
    return roots


def find_chromium():
    for root in browser_dirs():
        if root.is_dir():
            hits = sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("chromium"))
            if hits:
                return str(hits[-1])
    return None


def run():
    checks = []
    if sys.version_info[:2] < MIN_PYTHON:
        checks.append({"name": "Python", "kind": "required", "status": "fail",
                       "detail": "%s，需要 %d.%d+" % (py_version(), MIN_PYTHON[0], MIN_PYTHON[1])})
    else:
        checks.append({"name": "Python", "kind": "required", "status": "ok", "detail": py_version()})
    try:
        importlib.import_module("playwright.sync_api")
        checks.append({"name": "Playwright", "kind": "optional", "status": "ok", "detail": "已安装"})
        chromium = find_chromium()
        item = {"name": "Chromium（Playwright 浏览器）", "kind": "optional", "status": "ok" if chromium else "warn",
                "detail": chromium or "常见位置未找到；运行 python -m playwright install chromium 之后核验脚本才可用"}
        checks.append(item)
    except Exception as e:  # 缺依赖不是体检脚本的错
        checks.append({"name": "Playwright", "kind": "optional", "status": "warn",
                       "detail": "未安装（%s）：装了之后核验脚本才可用，缺 Chromium 时再运行 python -m playwright install chromium" % type(e).__name__})
    if any(c["status"] == "fail" for c in checks):
        status = "fail"
    elif any(c["status"] == "warn" for c in checks):
        status = "warn"
    else:
        status = "ok"
    return {"pack": PACK, "status": status, "python": py_version(), "checks": checks}


def main(argv):
    if argv and argv != ["--json"]:
        print("用法：python -X utf8 doctor.py --json", file=sys.stderr)
        return 2
    try:
        result = run()
    except Exception as e:  # 体检脚本自己出错也要以 JSON 说明，不能只留一段 traceback
        print(json.dumps({"pack": PACK, "status": "error", "python": py_version(), "checks": [],
                          "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] in ("ok", "warn") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
