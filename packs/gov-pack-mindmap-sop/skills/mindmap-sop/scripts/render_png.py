# -*- coding: utf-8 -*-
"""大纲 Markdown → PNG 预览图（向右展开的树，与 .xmind 的默认布局同一观感）。

用法：
    python render_png.py <大纲.md> <输出.png> [--scale 2] [--wrap 24]

和 build_xmind.py 读同一份大纲，节点逐条对应。外框、概要直接画在树上；
联系线不在树上画交叉线，而是在两端节点上标同一个带圈序号，图下方列出「序号：起点 → 终点：说明」，
免得线和说明文字压住节点。
只依赖 Pillow，不需要浏览器或网络。
定位是「预览图」：给用户快速看结构、贴进对话或文档。要正式配图时，在 XMind 里打开 .xmind 用自带导出。

中文字体按平台自动找（微软雅黑／苹方／思源黑体／文泉驿等），找不到时用环境变量指定：
MINDMAP_FONT（常规）、MINDMAP_FONT_BOLD（粗体，不设则沿用常规字体的粗体渲染）。

--wrap 是单个节点最多显示的字数，超出部分截断加「…」，完整文字看 .xmind 或大纲。
"""
import argparse
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True  # 导入同目录的 build_xmind 时不在技能目录里留 __pycache__
from build_xmind import OutlineError, parse  # noqa: E402

# 中文字体候选：按平台常见位置依次找，第一个存在的就用；都不在就靠环境变量
WIN = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or ""  # Windows 的系统目录，别的平台为空
FONT_CANDIDATES = {
    False: [  # 常规
        os.path.join(WIN, "Fonts", "msyh.ttc"),
        os.path.join(WIN, "Fonts", "simhei.ttf"),
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    ],
    True: [  # 粗体；没有专门的粗体文件时沿用常规字体，由 Pillow 合成加粗
        os.path.join(WIN, "Fonts", "msyhbd.ttc"),
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ],
}
FONT_ENV = {False: "MINDMAP_FONT", True: "MINDMAP_FONT_BOLD"}


class FontNotFound(RuntimeError):
    pass


def find_font(bold):
    """返回能用的字体文件路径：先看环境变量，再按候选表找。找不到就抛 FontNotFound，提示怎么指定。"""
    env = os.environ.get(FONT_ENV[bold])
    if env:
        if Path(env).is_file():
            return env
        raise FontNotFound(f"环境变量 {FONT_ENV[bold]} 指向的字体不存在：{env}")
    for path in FONT_CANDIDATES[bold]:
        if Path(path).is_file():
            return path
    if bold:
        return find_font(False)
    raise FontNotFound("找不到可用的中文字体：请用环境变量 MINDMAP_FONT 指定一份 .ttf/.ttc 中文字体的路径")


# 每个一级分支一种线色，循环使用；取偏稳重的色，打印和投影都看得清
BRANCH_COLORS = ["#2F6DB5", "#C0504D", "#4F8A5B", "#B4772A", "#6B5B95", "#2E8B8B", "#8B6141", "#516D9E"]
INK = "#1F2933"  # 正文色
BOX_LINE = "#C9D1DB"  # 普通框线
FILL_1 = "#F1F4F8"  # 一级分支底色
ROOT_FILL = "#1F3A5F"  # 中心主题底色
BOUNDARY_FILL = "#EEF3F9"  # 外框底色
BOUNDARY_LINE = "#7F98B8"  # 外框线
BOUNDARY_TEXT = "#34495E"  # 外框标题
SUMMARY_COLOR = "#3D5A80"  # 概要括线与文字
LINK_COLOR = "#7A4E12"  # 联系线序号与图例

# 样式：中心主题、一级分支各一种；再往下的分组节点（带子节点）一种；终端叶子只留文字
STYLES = {
    0: {"size": 21, "bold": True, "box": "fill", "pad": (18, 12)},
    1: {"size": 16, "bold": True, "box": "tint", "pad": (14, 8)},
    2: {"size": 14, "bold": False, "box": "line", "pad": (12, 6)},
}
LEAF = {"size": 13, "bold": False, "box": None, "pad": (6, 4)}
MARK_SIZE = 12  # 外框标题、概要、联系线图例的字号
GAP_X = 64  # 相邻两层的水平间距
GAP_Y = 10  # 相邻兄弟节点的垂直间距
PAD = 48  # 画布外边距
MIN_WIDTH = 900  # 画布最小宽度，免得小图显得局促
SUMMARY_WRAP = 280  # 概要文字一行的最大宽度（缩放前像素）


def style_of(depth, has_children):
    """框跟着「是不是分组节点」走，而不是跟着层数走：下面还挂着东西的带框，终端叶子不带，
    这样一眼看得出哪里是分组、哪里是终点。"""
    if depth == 0:
        return STYLES[0]
    if depth == 1:
        return STYLES[1]
    return STYLES[2] if has_children else LEAF


class Renderer:
    def __init__(self, scale, wrap):
        self.scale = scale
        self.wrap = wrap
        self.fonts = {}

    def px(self, v):
        return int(round(v * self.scale))

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = ImageFont.truetype(find_font(bold), self.px(size))
        return self.fonts[key]

    def text_width(self, text, size, bold=False):
        return self.font(size, bold).getlength(text) / self.scale

    def clip(self, text):
        return text if len(text) <= self.wrap else text[: self.wrap - 1] + "…"

    def wrap_text(self, text, max_width):
        """按像素宽度折行，返回各行。"""
        lines, cur = [], ""
        for ch in text:
            if cur and self.text_width(cur + ch, MARK_SIZE) > max_width:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur or not lines:
            lines.append(cur)
        return lines

    def measure(self, node, depth):
        """返回 (显示文字, 宽, 高, 行高)，单位是缩放前的像素。"""
        st = style_of(depth, bool(node["children"]))
        text = self.clip(node["title"])
        w = self.text_width(text, st["size"], st["bold"]) + 2 * st["pad"][0]
        line_h = st["size"] * 1.5
        h = line_h + 2 * st["pad"][1]
        return text, w, h, line_h

    def layout(self, root):
        """给每个节点算出左边和垂直中心。叶子自上而下排，父节点对齐子女的中点。"""
        self.nodes = []  # [depth, text, x, y_center, w, h, branch_index, parent_index, has_children]
        self.index = {}  # 大纲节点对象 → self.nodes 下标
        self.path_index = {}  # 标题路径 → 下标，联系线找端点用
        self.y = PAD
        widths = {}  # 每一层出现的最大宽度

        def place(node, depth, parent_index, branch_index, path):
            text, w, h, _ = self.measure(node, depth)
            widths[depth] = max(widths.get(depth, 0), w)
            index = len(self.nodes)
            self.index[id(node)] = index
            if path:
                self.path_index.setdefault(path, index)
            self.nodes.append([depth, text, 0, 0, w, h, branch_index, parent_index, bool(node["children"])])
            if node["children"]:
                centers = []
                for i, child in enumerate(node["children"]):
                    # 一级分支各占一个色号，它的后代沿用；这样一眼能分出模块
                    ci = place(child, depth + 1, index, i if depth == 0 else branch_index, path + (child["title"],))
                    centers.append(self.nodes[ci][3])
                self.nodes[index][3] = (centers[0] + centers[-1]) / 2
            else:
                self.nodes[index][3] = self.y + h / 2
                self.y += h + GAP_Y
            return index

        place(root, 0, -1, -1, ())
        left = PAD
        for depth in range(max(n[0] for n in self.nodes) + 1):
            for n in self.nodes:
                if n[0] == depth:
                    n[2] = left
            left += widths[depth] + GAP_X

    def all_nodes(self, node):
        yield node
        for child in node["children"]:
            yield from self.all_nodes(child)

    def covered(self, parent, record):
        """一段同级节点（含它们的所有后代）在 self.nodes 里的下标。"""
        return [i for k in parent["children"][record["start"]: record["end"] + 1]
                for i in self.descendants(k)]

    def descendants(self, node):
        yield self.index[id(node)]
        for child in node["children"]:
            yield from self.descendants(child)

    def bbox(self, indices):
        """这些节点的包围盒 (左, 上, 右, 下)。"""
        ns = [self.nodes[i] for i in indices]
        return (min(n[2] for n in ns), min(n[3] - n[5] / 2 for n in ns),
                max(n[2] + n[4] for n in ns), max(n[3] + n[5] / 2 for n in ns))

    def curve(self, x0, y0, x1, y1):
        """两端之间的三次贝塞尔曲线，控制点在水平中点上；返回若干点。"""
        mid = (x0 + x1) / 2
        pts = []
        for i in range(25):
            t = i / 24
            x = (1 - t) ** 3 * x0 + 3 * (1 - t) ** 2 * t * mid + 3 * (1 - t) * t ** 2 * mid + t ** 3 * x1
            y = (1 - t) ** 3 * y0 + 3 * (1 - t) ** 2 * t * y0 + 3 * (1 - t) * t ** 2 * y1 + t ** 3 * y1
            pts.append((x, y))
        return pts

    def polyline(self, pts, color, width):
        self.d.line([(self.px(x), self.px(y)) for x, y in pts], fill=color, width=self.px(width), joint="curve")

    def label(self, x, y, text, color, bold=False):
        """带白底的一行小字，压在线上也看得清；(x, y) 是文字的中心。"""
        font = self.font(MARK_SIZE, bold)
        w = font.getlength(text) / self.scale
        h = MARK_SIZE * 1.5
        self.d.rounded_rectangle([self.px(x - w / 2 - 4), self.px(y - h / 2), self.px(x + w / 2 + 4), self.px(y + h / 2)],
                                 radius=self.px(4), fill="white")
        self.d.text((self.px(x - w / 2), self.px(y - h / 2 + MARK_SIZE * 0.22)), text, font=font, fill=color)

    def badge(self, x, y, number):
        """带圈序号：联系线的两端各标一个，和图例里的序号对应。"""
        r = 9
        self.d.ellipse([self.px(x - r), self.px(y - r), self.px(x + r), self.px(y + r)], fill=LINK_COLOR)
        text = str(number)
        font = self.font(10, True)
        w = font.getlength(text) / self.scale
        self.d.text((self.px(x - w / 2), self.px(y - MARK_SIZE * 0.62)), text, font=font, fill="white")

    def endpoint(self, segments, line):
        index = self.path_index.get(tuple(segments))
        if index is None:
            raise OutlineError(f"第 {line} 行：联系线找不到节点「{' > '.join(segments)}」")
        return index

    def draw(self, root, links):
        self.layout(root)
        boundaries, summaries, legend, dropped = [], [], [], []
        for node in self.all_nodes(root):
            boundaries += [(self.bbox(self.covered(node, b)), b["title"]) for b in node.get("boundaries", [])]
            summaries += [(self.bbox(self.covered(node, s)), self.wrap_text(s["title"], SUMMARY_WRAP), s.get("children", []))
                          for s in node.get("summaries", [])]
        for number, link in enumerate(links, 1):
            try:
                ia, ib = self.endpoint(link["from"], link["line"]), self.endpoint(link["to"], link["line"])
            except OutlineError as e:
                dropped.append(str(e))  # 路径有问题的联系线由 build_xmind.py 报错；这里记下来，让计数和图对得上
                continue
            legend.append((number, ia, ib, link))
        right = max(n[2] + n[4] for n in self.nodes)
        for box, lines, _ in summaries:
            right = max(right, box[2] + 26 + max(self.text_width(l, MARK_SIZE) for l in lines))
        line_h = MARK_SIZE * 1.6
        tree_bottom = self.y - GAP_Y
        legend_top = tree_bottom + PAD / 2 if legend else tree_bottom
        legend_top += 6
        width = max(MIN_WIDTH, right + PAD)
        height = legend_top + (len(legend) * line_h + 10 if legend else 0) + PAD / 2
        img = Image.new("RGB", (self.px(width), self.px(height)), "white")
        self.d = ImageDraw.Draw(img)

        # 外框垫在最下面：底色和线都被节点框盖住，接口干净
        for box, _ in boundaries:
            self.d.rounded_rectangle([self.px(box[0] - 14), self.px(box[1] - 10), self.px(box[2] + 14), self.px(box[3] + 10)],
                                     radius=self.px(10), fill=BOUNDARY_FILL, outline=BOUNDARY_LINE, width=self.px(1.4))
        # 先画线再画框，线头被框盖住
        for n in self.nodes:
            depth, _, x, yc, w, h, branch, parent, _has = n
            if parent < 0:
                continue
            p = self.nodes[parent]
            color = BRANCH_COLORS[max(branch, 0) % len(BRANCH_COLORS)]
            self.polyline(self.curve(p[2] + p[4], p[3], x, yc), color, 2.4 if depth == 1 else 1.8)
        for n in self.nodes:
            depth, text, x, yc, w, h, branch, parent, has_children = n
            st = style_of(depth, has_children)
            box = [self.px(x), self.px(yc - h / 2), self.px(x + w), self.px(yc + h / 2)]
            if depth == 0:
                self.d.rounded_rectangle(box, radius=self.px(12), fill=ROOT_FILL)
                fill = "white"
            elif st["box"] == "tint":
                color = BRANCH_COLORS[max(branch, 0) % len(BRANCH_COLORS)]
                self.d.rounded_rectangle(box, radius=self.px(8), fill=FILL_1, outline=color, width=self.px(1.6))
                fill = INK
            elif st["box"] == "line":
                self.d.rounded_rectangle(box, radius=self.px(6), fill="white", outline=BOX_LINE, width=self.px(1.2))
                fill = INK
            else:
                fill = INK
            self.d.text((self.px(x + st["pad"][0]), self.px(yc - h / 2 + st["pad"][1])), text,
                        font=self.font(st["size"], st["bold"]), fill=fill)

        # 概要：一段节点右侧画一道括线，括线外写概要文字；概要自己的子节点跟在下面
        font = self.font(MARK_SIZE)
        for box, lines, children in summaries:
            x = box[2] + 14
            self.polyline([(x + 6, box[1]), (x, box[1]), (x, box[3]), (x + 6, box[3])], SUMMARY_COLOR, 1.4)
            rows = lines + [f"· {c['title']}" for c in children]
            top = (box[1] + box[3]) / 2 - len(rows) * line_h / 2 + line_h * 0.2
            for i, t in enumerate(rows):
                self.d.text((self.px(x + 12), self.px(top + i * line_h)), t, font=font, fill=SUMMARY_COLOR)

        # 联系线：起点右上角、终点左上角各标同一个带圈序号；同一条边上有几个就依次错开，共用端点时不叠在一起
        slots = {}
        for number, ia, ib, link in legend:
            a, b = self.nodes[ia], self.nodes[ib]
            ka, kb = (ia, 0), (ib, 1)
            self.badge(a[2] + a[4] - 22 * slots.get(ka, 0), a[3] - a[5] / 2, number)
            self.badge(b[2] + 22 * slots.get(kb, 0), b[3] - b[5] / 2, number)
            slots[ka], slots[kb] = slots.get(ka, 0) + 1, slots.get(kb, 0) + 1
        # 图下方列图例
        y = legend_top + 5
        for number, ia, ib, link in legend:
            a, b = self.nodes[ia], self.nodes[ib]
            self.badge(PAD + 9, y + line_h / 2, number)
            text = f"{a[1]} → {b[1]}" + (f"：{link['label']}" if link["label"] else "")
            self.d.text((self.px(PAD + 26), self.px(y + line_h * 0.2)), text, font=font, fill=LINK_COLOR)
            y += line_h
        if legend:
            self.d.text((self.px(PAD + 26), self.px(y + 2)), "带圈序号是联系线的两端，箭头方向见图例", font=font, fill="#8A8F98")

        # 外框标题最后写，压在边线上
        for box, title in boundaries:
            if title:
                self.label(box[0] + self.text_width(title, MARK_SIZE, True) / 2 + 4, box[1] - 10, title,
                           BOUNDARY_TEXT, bold=True)
        return img, width, height, dropped


def count_marks(node):
    return len(node.get("summaries", [])) + len(node.get("boundaries", [])) + sum(count_marks(c) for c in node["children"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="大纲 Markdown → PNG 预览图")
    ap.add_argument("outline")
    ap.add_argument("out")
    ap.add_argument("--scale", type=int, default=2, help="放大倍数，2 即两倍清晰度")
    ap.add_argument("--wrap", type=int, default=24, help="单个节点最多显示的字数")
    a = ap.parse_args(argv)
    try:
        root, _, links = parse(a.outline)
    except OutlineError as e:
        print(f"[大纲有问题] {e}", file=sys.stderr)
        return 2
    if not root["children"]:
        print("[大纲有问题] 中心主题下没有任何分支", file=sys.stderr)
        return 2
    try:
        r = Renderer(a.scale, a.wrap)
        img, w, h, dropped = r.draw(root, links)
    except FontNotFound as e:
        print(f"[环境] {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    result = {
        "ok": True,
        "out": str(out),
        "pixels": list(img.size),
        "nodes": len(r.nodes),
        "marks": count_marks(root),
        "relationships": len(links) - len(dropped),
        "wrapped": sum(1 for n in r.nodes if n[1].endswith("…")),
        "scale": a.scale,
    }
    warnings = ["联系线没画进预览图——" + d + "；先按 build_xmind.py 的报错改大纲" for d in dropped]
    if h > 9000:
        warnings.append(f"图高 {int(h)} 像素，偏长；贴进文档时考虑按一级分支拆图")
    if result["wrapped"]:
        warnings.append(f"{result['wrapped']} 个节点超过 {a.wrap} 字被截断显示，完整文字看 .xmind；嫌截得多就调大 --wrap")
    result["warnings"] = warnings
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
