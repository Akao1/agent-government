# -*- coding: utf-8 -*-
"""gov-pack-mindmap-sop 环境体检。

用法：python -X utf8 doctor.py --json
只读探测：Python 版本、Pillow、pywin32（仅 Windows）、XMind 桌面端（仅 Windows，只查路径，不启动）、中文字体。
缺可选依赖报黄牌，不崩溃。退出码：0=ok 或 warn；1=fail；2=用法错误。
"""
import importlib
import json
import os
import sys
from pathlib import Path

PACK = "gov-pack-mindmap-sop"
MIN_PYTHON = (3, 11)
SCRIPTS = Path(__file__).resolve().parent / "skills" / "mindmap-sop" / "scripts"


def py_version():
    return "%d.%d.%d" % sys.version_info[:3]


def check_module(name, label):
    try:
        mod = importlib.import_module(name)
    except Exception as e:  # 缺依赖不是体检脚本的错
        return {"name": label, "kind": "optional", "status": "warn",
                "detail": "未安装（%s）：装了之后对应脚本才可用" % type(e).__name__}
    return {"name": label, "kind": "optional", "status": "ok", "detail": getattr(mod, "__version__", "") or "已安装"}


def find_xmind():
    for c in (os.environ.get("XMIND_EXE", ""),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Xmind", "Xmind.exe"),
              os.path.join(os.environ.get("ProgramFiles", ""), "Xmind", "Xmind.exe")):
        if c and Path(c).is_file():
            return c
    return None


def check_font(pillow_ok):
    if not pillow_ok:
        return {"name": "中文字体", "kind": "optional", "status": "warn", "detail": "Pillow 未装，没法检查字体"}
    try:
        sys.path.insert(0, str(SCRIPTS))
        render_png = importlib.import_module("render_png")
        render_png.find_font(False)
        render_png.find_font(True)
    except Exception as e:
        return {"name": "中文字体", "kind": "optional", "status": "warn",
                "detail": "%s：可用环境变量 MINDMAP_FONT 指定一份中文字体文件" % e}
    return {"name": "中文字体", "kind": "optional", "status": "ok", "detail": "按常见位置找到了微软雅黑或黑体"}


def run():
    checks = []
    if sys.version_info[:2] < MIN_PYTHON:
        checks.append({"name": "Python", "kind": "required", "status": "fail",
                       "detail": "%s，需要 %d.%d+" % (py_version(), MIN_PYTHON[0], MIN_PYTHON[1])})
    else:
        checks.append({"name": "Python", "kind": "required", "status": "ok", "detail": py_version()})
    pillow = check_module("PIL", "Pillow")
    checks.append(pillow)
    if sys.platform == "win32":
        checks.append(check_module("win32gui", "pywin32"))
        xmind = find_xmind()
        item = {"name": "XMind 桌面端", "kind": "optional", "status": "ok" if xmind else "warn",
                "detail": xmind or "常见安装位置未找到；装了之后 XMind 实测才可用，也可设环境变量 XMIND_EXE 指向可执行文件"}
        if not xmind:
            item["hint"] = "https://xmind.app/"
        checks.append(item)
    else:
        checks.append({"name": "XMind 实测（pywin32 与 XMind 桌面端）", "kind": "optional", "status": "skip",
                       "detail": "只在 Windows 上运行"})
    checks.append(check_font(pillow["status"] == "ok"))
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
