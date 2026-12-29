# -*- coding: utf-8 -*-
"""在 XMind 里实际打开一份 .xmind 的副本，确认 XMind 能识别它，并抓一张这个窗口的画面。

做法：
  - 用一份独立的隔离配置（放在用户本地缓存目录，反复使用）启动一个隔离实例，不碰用户已经开着的 XMind；
  - 窗口一出现就移到屏幕外，不抢前台，不会打断用户操作；
  - 画面直接取自 XMind 窗口本身（PrintWindow），不是截屏幕，拍不到别的窗口；
  - 无论中途出什么错，结束时都只结束本脚本启动的那个进程树。
隔离配置首次使用时，会沿用用户主配置里已经做过的两项选择（已接受的协议版本、已完成欢迎流程），
主配置里没有的不会替用户补；"已看过教程"这个开关直接置真，避免引导弹窗挡住画面。

用法：python xmind_open_check.py <待验证.xmind>（加 --help 只看这段说明）
退出码：0=已打开且拿到稳定画面；3=已打开但没拿到可用画面（没等到稳定、画面空白或抓屏失败）；
4=没等到文件窗口；2=输入或环境问题；1=脚本自身异常。
XMind 桌面端的安装位置按「环境变量 XMIND_EXE → 当前用户安装目录 → 全局安装目录」依次找，
都没有时按环境问题退出（退出码 2）；便携版或装在别处的，把 XMIND_EXE 指到 Xmind 可执行文件即可。
隔离配置目录默认在用户本地缓存下，可用环境变量 MINDMAP_CHECK_DIR 改位置。只在 Windows 上运行。
"""
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import win32con
import win32gui
import win32process
from PIL import Image


def find_xmind():
    """找 XMind 桌面端的可执行文件：先看环境变量 XMIND_EXE，再看两个常见安装目录；都没有返回 None。"""
    candidates = [
        os.environ.get("XMIND_EXE", ""),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Xmind", "Xmind.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Xmind", "Xmind.exe"),
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def local_cache_dir():
    """用户本地缓存目录：Windows 取 LOCALAPPDATA，别的平台退到用户目录下的 .cache。"""
    return os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")


XMIND = find_xmind()
# 用户主配置里的状态文件：只读，用来沿用用户已经做过的选择
USER_APP_STATE = Path(os.environ.get("APPDATA", "")) / "Xmind" / "Electron v3" / "vana" / "state" / "app.json"
# 隔离实例的配置与工作目录：放在用户本地缓存，不进任何工作区或备份仓
WORK = Path(os.environ.get("MINDMAP_CHECK_DIR") or os.path.join(local_cache_dir(), "mindmap-sop", "xmind-check"))
COPY = WORK / "open-check.xmind"
PROFILE = WORK / "xmind-isolated-profile"
SHOT = WORK / "xmind-open-check.png"
MAX_BYTES = 50 * 1024 * 1024
OFFSCREEN = (-4000, -2000)  # 屏幕外的窗口位置
WINDOW_W, WINDOW_H = 1500, 900


class SourceError(Exception):
    pass


class EnvError(Exception):
    pass


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint32 * 3)]


def read_source(arg):
    """校验待验证文件：必须是真实存在的 .xmind 文件，返回 (文件名, 字节内容)。"""
    src = Path(arg).resolve(strict=True)
    if not src.is_file():
        raise SourceError("不是文件")
    if src.suffix.lower() != ".xmind":
        raise SourceError("只接受 .xmind 文件")
    size = src.stat().st_size
    if size > MAX_BYTES:
        raise SourceError(f"文件过大（{size} 字节）")
    return src.name, src.read_bytes()


def seed_profile():
    """首次使用隔离配置时预置状态：协议与欢迎流程沿用用户主配置；"已看过教程"直接置真。"""
    state = PROFILE / "Electron v3" / "vana" / "state"
    state.mkdir(parents=True, exist_ok=True)
    seeded = []
    app_path = state / "app.json"
    app = json.loads(app_path.read_text(encoding="utf-8")) if app_path.is_file() else {}
    if USER_APP_STATE.is_file():
        user = json.loads(USER_APP_STATE.read_text(encoding="utf-8"))
        for key in ("acceptedEULAVersionsForCN", "lastWelcomeVersion", "lastWelcomeVersionForUS"):
            if key in user:
                app[key] = user[key]
        seeded.append("沿用主配置：协议与欢迎流程状态")
    app_path.write_text(json.dumps(app, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    editors_path = state / "editors.json"
    editors = json.loads(editors_path.read_text(encoding="utf-8")) if editors_path.is_file() else {}
    if not editors.get("hasShownTutorial"):
        editors["hasShownTutorial"] = True
        seeded.append("已看过教程")
    editors_path.write_text(json.dumps(editors, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return seeded


def xmind_pids():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Xmind.exe", "/FO", "CSV", "/NH"], capture_output=True)
    pids = set()
    for line in r.stdout.decode("gbk", errors="replace").splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == "xmind.exe" and parts[1].isdigit():
            pids.add(int(parts[1]))
    return pids


def enum_windows(pids):
    """这些进程的顶层窗口：[(hwnd, 标题, 是否可见)]。"""
    out = []

    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid in pids:
                rect = win32gui.GetWindowRect(hwnd)
                if (rect[2] - rect[0]) > 150 and (rect[3] - rect[1]) > 100:
                    out.append((hwnd, win32gui.GetWindowText(hwnd), bool(win32gui.IsWindowVisible(hwnd))))
        except Exception:
            pass

    win32gui.EnumWindows(cb, None)
    return out


def file_window(windows, stem):
    """标题等于文件名（不含扩展名）的可见窗口：标题变成文件名，说明文档已加载并成为当前文档。"""
    for hwnd, title, visible in windows:
        if visible and title == stem:
            return hwnd
    return None


def move_offscreen(hwnd):
    win32gui.SetWindowPos(hwnd, 0, OFFSCREEN[0], OFFSCREEN[1], WINDOW_W, WINDOW_H,
                          win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)


def capture_window(hwnd):
    """PrintWindow 直接向窗口要画面：窗口在屏幕外、被遮挡、不在前台都能取到。"""
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    user32.GetWindowDC.restype = ctypes.c_void_p
    user32.GetWindowDC.argtypes = [ctypes.c_void_p]
    user32.PrintWindow.restype = ctypes.c_int
    user32.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
    gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                                ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), ctypes.c_uint]
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
    w, h = WINDOW_W, WINDOW_H
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    try:
        ok = user32.PrintWindow(hwnd, mem, 2)  # 2 = PW_RENDERFULLCONTENT，含 DirectX 绘制的内容
        if not ok:
            raise EnvError("PrintWindow 返回失败")
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # 负值：从上往下存
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        buf = ctypes.create_string_buffer(w * h * 4)
        lines = gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0)
        if lines != h:
            raise EnvError(f"GetDIBits 只取到 {lines}/{h} 行")
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
    return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).copy()


def ink_ratio(img):
    """既不纯白也不纯黑的像素占比。抓取失败时得到的是整片白或整片黑，这个值接近 0；
    正常画面哪怕导图很小，工具栏和文字也足够让它明显高于 1%。"""
    hist = img.convert("L").histogram()
    return 1 - (hist[255] + hist[0]) / (img.width * img.height)


def looks_blank(img):
    return ink_ratio(img) < 0.005


def capture_when_stable(hwnd, tries=10, interval=1.5, need=3):
    """等画面稳定：连续三帧完全相同才算画完。XMind 先出窗口、再画工具栏、最后画导图，中间可能停顿一下；
    固定等几秒会抓到「加载中」，只看两帧也可能停在停顿处。
    返回 (画面, 各帧的内容占比, 是否稳定)。"""
    prev, same, frames = None, 0, []
    for i in range(tries):
        time.sleep(0.8 if i == 0 else interval)
        img = capture_window(hwnd)
        frames.append(round(ink_ratio(img), 4))
        sig = hashlib.sha256(img.tobytes()).digest()
        same = same + 1 if sig == prev else 1
        if same >= need:
            return img, frames, True
        prev = sig
    return img, frames, False


def sweep_orphans():
    """上次脚本若异常退出，可能留下隔离实例：只结束命令行里带本脚本专属配置目录的 Xmind 进程。"""
    query = ("Get-CimInstance Win32_Process -Filter \"Name='Xmind.exe'\" | "
             "Where-Object { $_.CommandLine -like '*mindmap-sop*xmind-check*' } | "
             "ForEach-Object { $_.ProcessId }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, timeout=60)
    orphans = [int(x) for x in r.stdout.decode("utf-8", errors="replace").split() if x.isdigit()]
    for pid in orphans:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    return len(orphans)


def reset_workbook_cache():
    """清掉上一次验证留下的文档状态，免得把旧的「已编辑」读成本次结果。"""
    shutil.rmtree(PROFILE / "Electron v3" / "vana" / "workbooks", ignore_errors=True)


def workbook_dirty():
    """XMind 把每份打开文档的状态写在隔离配置里：dirty=true 就是界面上的「已编辑」。
    返回 True/False；找不到状态文件返回 None（不代表干净）。"""
    root = PROFILE / "Electron v3" / "vana" / "workbooks"
    if not root.is_dir():
        return None
    tail = "/" + WORK.name + "/" + COPY.name
    for name in os.listdir(root):
        try:
            memento = json.loads((root / name / ".memento.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if str(memento.get("source", "")).endswith(tail):
            return bool(memento.get("dirty"))
    return None


def stop_instance(p):
    """只结束本脚本启动的那个进程树。"""
    if p.poll() is None:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        time.sleep(2)


def main():
    if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
        # 同目录另外三个脚本都带 --help，这里补齐；只打印说明，不启动 XMind
        print(__doc__.strip())
        return 0
    if len(sys.argv) != 2:
        print("用法：python xmind_open_check.py <待验证.xmind>（--help 看说明）", file=sys.stderr)
        return 2
    try:
        name, data = read_source(sys.argv[1])
    except (SourceError, OSError) as e:
        print(f"[待验证文件不可用] {e}", file=sys.stderr)
        return 2
    if not XMIND:
        print("[环境] 找不到 XMind 桌面端：按常见安装位置都没找到 Xmind 可执行文件，"
              "可设环境变量 XMIND_EXE 指向它", file=sys.stderr)
        return 2
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    try:
        seeded = seed_profile()
    except (OSError, ValueError) as e:
        print(f"[环境] 隔离配置目录不可写：{e}", file=sys.stderr)
        return 2
    WORK.mkdir(parents=True, exist_ok=True)
    COPY.write_bytes(data)
    reset_workbook_cache()
    stem = COPY.stem  # XMind 的窗口标题是文件名（不含扩展名）；副本名固定，所以标题也可预期
    orphans = sweep_orphans()  # 先清上次遗留的隔离实例，再记基线，免得把它们算进本次启动的进程
    before = xmind_pids()
    report = {"source_name": name, "bytes": len(data), "seeded": seeded, "orphans_swept": orphans}
    code = 1
    p = subprocess.Popen(
        [XMIND, "--user-data-dir=" + str(PROFILE), "--disable-features=CalculateNativeWinOcclusion", str(COPY)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        hwnd = None
        seen = {}
        deadline = time.time() + 45
        while time.time() < deadline and hwnd is None:
            time.sleep(0.3)
            windows = enum_windows(xmind_pids() - before)
            for _, title, visible in windows:
                seen[title or "(无标题)"] = visible
            hwnd = file_window(windows, stem)
            if hwnd:
                try:
                    move_offscreen(hwnd)
                except Exception:
                    pass
        report["opened"] = hwnd is not None
        report["seen_windows"] = [{"title": t, "visible": v} for t, v in seen.items()][:12]
        code = 4
        if hwnd:
            code = 3
            try:
                move_offscreen(hwnd)
                img, frames, stable = capture_when_stable(hwnd)
                ink = ink_ratio(img)
                img.save(SHOT)
                report["shot"] = str(SHOT)
                report["ink_ratio"] = round(ink, 4)
                report["stable"] = stable
                report["blank"] = looks_blank(img)  # 退出码 3 时用来分辨：没等到稳定，还是画面空白
                report["frames"] = frames
                code = 0 if stable and not looks_blank(img) else 3
            except EnvError as e:
                report["capture_error"] = str(e)
    finally:
        report["dirty"] = workbook_dirty()  # 趁实例还在时读：状态文件是它运行中写出的
        stop_instance(p)
        report["remaining_new_pids"] = sorted(xmind_pids() - before)
        print(json.dumps(report, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
