# -*- coding: utf-8 -*-
"""钩子统一入口（三端共用）。用法：python run_hook.py <zcode|claude|antigravity> <event>

从标准输入读宿主的钩子载荷（JSON 对象），按宿主与事件分发给 runtime/state_hooks 里的状态层脚本，
把结果按该宿主的输出契约写到标准输出。任何失败都放行（fail-open）：输出 {} 并以 0 退出，绝不打断会话。

- zcode / claude：SessionStart → 注入两份活表；UserPromptSubmit → 抓话对账；Stop → 仍有待处理标记就拦回。
  ZCode 用 continue:true；Claude Code 用 decision:"block"，且载荷里 stop_hook_active 为真时不再拦。
- antigravity：SessionStart → injectSteps 注入；PreInvocation → 只在 invocationNum == 0 时抓一次；
  Stop → decision:"continue"；载荷里 continuationActive 为真（本轮已经要求过继续）时不再拦，防死循环。

解释器自举分两层：
  1. 进程之外：shell 型宿主的钩子命令串按 python3 → python → py -3 依次回退，都不行就 echo {}；
     ZCode 的进程型钩子默认用 python，install.py 安装时会把当前可用的解释器写进安装副本。
  2. 进程之内：开头做最低版本自检（MIN_PYTHON），版本不够就找一个可用的解释器把自己重跑一遍；
     找不到同样输出 {} 放行。所以本文件在自检之前不用 f-string 等新语法，老解释器也能跑到自检这一行。

只认标准输出上的 JSON；任何异常、载荷读不懂、参数不对，都输出 {}。公司隔离区由状态层脚本自己跳过。"""
import json
import os
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True

EMPTY = "{}"
MIN_PYTHON = (3, 11)  # 与 reference/ 既有口径一致：runtime 里用到 is_relative_to、removeprefix 等 3.9+ 特性，官方下限 3.11，低于此版本不自跑
CANDIDATES = ["python3", "python", "py -3"]  # 与 hooks.json 里 shell 型命令串的回退顺序一致
HOSTS = ("zcode", "claude", "antigravity")
EVENTS = {
    "zcode": ("SessionStart", "UserPromptSubmit", "Stop"),
    "claude": ("SessionStart", "UserPromptSubmit", "Stop"),
    "antigravity": ("SessionStart", "PreInvocation", "Stop"),
}
PROBE_CODE = "import sys; print('%d.%d.%d' % sys.version_info[:3]); print(sys.executable)"


def emit(obj):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.flush()


def quiet_flags():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def probe(cmd, timeout=5):
    """试一个解释器命令能不能真的跑起来：返回 {cmd, ok, code, version, path}。商店空壳会给出非零退出码。"""
    info = {"cmd": cmd, "ok": False, "code": None, "version": None, "path": None}
    try:
        proc = subprocess.run(shlex.split(cmd) + ["-c", PROBE_CODE], capture_output=True,
                              text=True, timeout=timeout, creationflags=quiet_flags())
        info["code"] = proc.returncode
        if proc.returncode == 0:
            lines = proc.stdout.strip().splitlines()
            info["version"] = lines[0].strip() if lines else ""
            info["path"] = lines[1].strip() if len(lines) > 1 else None
            info["ok"] = bool(info["version"])
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return info


def version_tuple(text):
    out = []
    for part in str(text or "").split("."):
        out.append(int(part) if part.isdigit() else 0)
    return tuple(out)


def resolve_interpreter(min_version=MIN_PYTHON, candidates=None):
    """依次探测候选解释器，返回第一个能跑且版本达标的；都不行返回 None。结果同时列出每一步，供体检展示。"""
    for cmd in list(candidates or CANDIDATES):
        info = probe(cmd)
        if info["ok"] and version_tuple(info["version"]) >= tuple(min_version):
            info["resolved"] = True
            return info
    return None


def reexec_with(cmd):
    """用另一个解释器把本入口按原参数重跑一遍，透传标准输入，照搬它的标准输出。失败返回 False。"""
    try:
        raw = sys.stdin.read()
        proc = subprocess.run(shlex.split(cmd) + ["-X", "utf8"] + [os.path.abspath(__file__)] + sys.argv[1:],
                              input=raw, capture_output=True, text=True, encoding="utf-8", timeout=20,
                              creationflags=quiet_flags())
        if proc.returncode == 0 and proc.stdout.strip():
            sys.stdout.write(proc.stdout)
            sys.stdout.flush()
            return True
    except Exception:
        pass
    return False


def read_payload():
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def zcode_shape(host, event, payload):
    """ZCode 与 Claude Code 的载荷都是 snake_case；统一成状态层脚本认的形状（驼峰别名也认）。"""
    return {
        "session_id": payload.get("session_id") or payload.get("sessionId") or "",
        "prompt": payload.get("prompt") or "",
        "cwd": payload.get("cwd") if isinstance(payload.get("cwd"), str) else "",
        "hook_event_name": payload.get("hook_event_name") or payload.get("hookEventName") or event,
        "host": host,
    }


def dispatch(host, event, payload):
    """返回该宿主要输出的 JSON 对象；没有可输出的返回 None。只在这里 import 状态层脚本。"""
    here = os.path.dirname(os.path.abspath(__file__))
    hooks_dir = os.path.join(here, "state_hooks")
    if hooks_dir not in sys.path:
        sys.path.insert(0, hooks_dir)
    import agy_state
    import state_flag
    import state_inject
    import state_stop

    if host == "antigravity":
        if event == "SessionStart":
            return agy_state.inject(payload)
        if event == "PreInvocation":
            if payload.get("invocationNum") != 0:  # 每次调模型前都会发，只在回合开头抓一次
                return None
            return agy_state.flag(payload)
        if event == "Stop":
            if payload.get("continuationActive"):  # 本轮已经要求过继续，不再拦
                return None
            return agy_state.stop(payload)
        return None

    data = zcode_shape(host, event, payload)
    tool = "ZCode" if host == "zcode" else "Claude"
    if event == "SessionStart":
        return state_inject.handle(data)
    if event == "UserPromptSubmit":
        return state_flag.handle(data, tool)
    if event == "Stop":
        if host == "claude" and payload.get("stop_hook_active"):
            return None
        out = state_stop.handle(data, tool)
        if out and host == "claude":
            ctx = out["hookSpecificOutput"]["additionalContext"]
            return {"decision": "block", "reason": ctx,
                    "hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": ctx}}
        return out
    return None


def hook_main(argv):
    host = argv[0] if argv else ""
    event = argv[1] if len(argv) > 1 else ""
    if host not in HOSTS or event not in EVENTS[host]:
        return EMPTY
    payload = read_payload()
    out = dispatch(host, event, payload)
    return json.dumps(out, ensure_ascii=False) if out else EMPTY


def probe_report():
    infos = [probe(cmd) for cmd in CANDIDATES]
    usable = [i for i in infos if i["ok"] and version_tuple(i["version"]) >= MIN_PYTHON]
    return {"current": {"version": "%d.%d.%d" % sys.version_info[:3], "path": sys.executable,
                        "ok": sys.version_info >= MIN_PYTHON},
            "candidates": infos, "resolved": usable[0]["cmd"] if usable else None}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] == ["--probe"]:
            emit(probe_report())
            return 0
        # 进程内自举：解释器太旧就换一个达标的把自己重跑一遍；换不到也放行
        if sys.version_info < MIN_PYTHON:
            for cmd in CANDIDATES:
                info = probe(cmd)
                if info["ok"] and version_tuple(info["version"]) >= MIN_PYTHON:
                    if reexec_with(cmd):
                        return 0
                    break
            emit({})
            return 0
        sys.stdout.write(hook_main(argv))
        sys.stdout.flush()
        return 0
    except Exception:  # fail-open：钩子任何失败都不该挡住会话
        try:
            sys.stdout.write(EMPTY)
            sys.stdout.flush()
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
