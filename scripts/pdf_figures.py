#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_figures.py — 从论文 PDF 定位图注并裁取原图（引用原图，不重绘）。

方法（确定性、可复核）：
1. pdftotext -bbox 得到逐词坐标；按行重组。
2. 以 ^(Figure|Fig\.?|表|Table)\s*([0-9]+) 行首模式定位图注块：
   从标签行起，向下收集到下一个图注/章节标题/页底，构成 caption。
3. pdftoppm 整页渲染（默认 200 DPI），按图注位置启发式裁取：
   caption 位于页面下半部 → 取 caption 顶部以上区域；
   caption 位于上半部 → 取 caption 底部以下、下一个 caption/页眉以上区域。
4. 面积合理性检查：裁区占整页 <5% 或 >95% 时标 uncertainty，仍输出
   全页 PNG 作为保守回退，绝不凭空生成曲线。

输出 figure_index.json：
  [{label, page, caption_text, crop_box_px, png, full_page_png,
    area_ratio, uncertainty}]
不确定项全部显式列出；图注文本（caption_text）是页面上引用图注的
唯一合法来源。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

FIG_LABEL_RE = re.compile(r"^(Figure|Fig\.?|表|Table)\s*([0-9]+[a-zA-Z]?)[:.\s]?")


def run(cmd, timeout=120):
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError("cmd failed %s: %s" % (cmd, proc.stderr[:400]))
    return proc


def word_lines(bbox_xml):
    """pdftotext -bbox 输出 -> [{page, y, text, x0, x1}]（按行聚合）。"""
    ns = {"x": "http://www.w3.org/1999/xhtml"}
    root = ET.fromstring(bbox_xml.encode("utf-8"))
    pages = []
    for page in root.iter("{http://www.w3.org/1999/xhtml}page"):
        width = float(page.get("width"))
        height = float(page.get("height"))
        lines = []
        for word in page.iter("{http://www.w3.org/1999/xhtml}word"):
            text = "".join(word.itertext())
            lines.append({
                "x0": float(word.get("xMin")), "y0": float(word.get("yMin")),
                "x1": float(word.get("xMax")), "y1": float(word.get("yMax")),
                "text": text,
            })
        # 聚合成行：y 重叠则同行
        lines.sort(key=lambda w: (w["y0"], w["x0"]))
        rows = []
        for w in lines:
            placed = False
            for row in rows:
                if abs(row["y0"] - w["y0"]) < (row["y1"] - row["y0"]) * 0.6:
                    row["words"].append(w)
                    row["y0"] = min(row["y0"], w["y0"])
                    row["y1"] = max(row["y1"], w["y1"])
                    placed = True
                    break
            if not placed:
                rows.append({"y0": w["y0"], "y1": w["y1"], "words": [w]})
        out_rows = []
        for row in rows:
            row["words"].sort(key=lambda w: w["x0"])
            out_rows.append({
                "y0": row["y0"], "y1": row["y1"],
                "x0": min(w["x0"] for w in row["words"]),
                "text": " ".join(w["text"] for w in row["words"]),
            })
        out_rows.sort(key=lambda r: r["y0"])
        pages.append({"width": width, "height": height, "lines": out_rows})
    return pages


def find_captions(pages, max_caption_lines=6):
    """返回 [{label, kind, page_idx, y0, y1, caption_text}]。"""
    caps = []
    for pi, page in enumerate(pages):
        lines = page["lines"]
        for li, ln in enumerate(lines):
            m = FIG_LABEL_RE.match(ln["text"].strip())
            if not m:
                continue
            kind = "figure" if m.group(1).lower().startswith("fig") else "table"
            label = m.group(2)
            full = m.group(1) + " " + label
            # 收集后续行：缩进、非新图注、非章节标题（全大写短行视为标题）
            y1 = ln["y1"]
            texts = [ln["text"]]
            for j in range(li + 1, min(li + max_caption_lines, len(lines))):
                nxt = lines[j]
                if FIG_LABEL_RE.match(nxt["text"].strip()):
                    break
                if nxt["x0"] > 60 and len(texts) > 0:
                    break
                if nxt["y0"] - y1 > 20:
                    break
                texts.append(nxt["text"])
                y1 = nxt["y1"]
            caps.append({"label": label, "kind": kind, "full_label": full,
                         "page_idx": pi, "y0": ln["y0"], "y1": y1,
                         "caption_text": " ".join(texts).strip()})
    return caps


def render_page(pdf, page_no, dpi, prefix):
    """pdftoppm 渲染单页 -> png 路径。"""
    out_prefix = "%s-p%03d" % (prefix, page_no)
    run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(page_no),
         "-l", str(page_no), pdf, out_prefix])
    expect = "%s-%03d.png" % (out_prefix, page_no)
    # 不同版本命名差异兜底
    if not os.path.exists(expect):
        cands = [f for f in os.listdir(os.path.dirname(out_prefix) or ".")
                 if f.startswith(os.path.basename(out_prefix)) and f.endswith(".png")]
        if not cands:
            raise RuntimeError("pdftoppm output missing for page %d" % page_no)
        expect = os.path.join(os.path.dirname(out_prefix), sorted(cands)[0])
    return expect


def crop_png(src_png, box_px, dst_png):
    """PIL 可用时裁取；否则整页复制并在报告中注明（不失败）。"""
    try:
        from PIL import Image  # noqa
        img = Image.open(src_png)
        img.crop(box_px).save(dst_png)
        return True
    except Exception:
        import shutil
        shutil.copyfile(src_png, dst_png)
        return False


def ink_band(page_png, from_y, to_y, step=2):
    """PIL：返回 [from_y, to_y) 区间内墨迹连续带的边界（含端点行）。
    以行为单位统计非白像素；向上/向下扩展时，允许的最大空白间隙为 28px
    （200dpi 下约 0.14 英寸），超过即视为图区结束。"""
    from PIL import Image
    img = Image.open(page_png).convert("L")
    w, h = img.size
    px = img.load()
    lo, hi = (from_y, to_y) if from_y <= to_y else (to_y, from_y)
    lo = max(0, lo); hi = min(h - 1, hi)
    ink = []
    y = lo
    while y <= hi:
        cnt = 0
        for x in range(0, w, step):
            if px[x, y] < 200:
                cnt += 1
        ink.append((y, cnt > 0))
        y += 1
    if not any(has for _, has in ink):
        return None
    gap_allow = 28
    if from_y <= to_y:  # 向下找带（caption 在上）
        band_top = next(y for y, has in ink if has)
        band_bottom = band_top
        gap = 0
        for y, has in ink:
            if y < band_top:
                continue
            if has:
                band_bottom = y
                gap = 0
            else:
                gap += 1
                if gap > gap_allow:
                    break
        return (band_top, band_bottom)
    else:  # 向上找带（caption 在下）
        band_bottom = max(y for y, has in ink if has)
        band_top = band_bottom
        gap = 0
        for y, has in reversed(ink):
            if y > band_bottom:
                continue
            if has:
                band_top = y
                gap = 0
            else:
                gap += 1
                if gap > gap_allow:
                    break
        return (band_top, band_bottom)


def page_px_size(pdf, page_no, dpi):
    import struct
    png = render_page(pdf, page_no, dpi, os.path.join(
        os.environ.get("TMPDIR", "/tmp"), "figprobe"))
    with open(png, "rb") as fh:
        head = fh.read(24)
    os.unlink(png)
    return struct.unpack(">II", head[16:24])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--index", required=True)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--only", default=None, help="只处理指定编号，如 3 或 3a")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    bbox = run(["pdftotext", "-bbox", args.pdf, "-"]).stdout
    pages = word_lines(bbox)
    caps = find_captions(pages)
    if args.only:
        caps = [c for c in caps if c["label"] == args.only]

    index = []
    for c in caps:
        page = pages[c["page_idx"]]
        W, H = page["width"], page["height"]
        dpi = args.dpi
        scale = dpi / 72.0
        uncertain = []
        # 启发式裁区
        if c["y0"] > H * 0.4:
            top, bottom = H * 0.06, c["y0"] - 2
            where = "above_caption"
        else:
            top, bottom = c["y1"] + 2, H * 0.94
            where = "below_caption"
        if bottom - top < H * 0.05:
            uncertain.append("crop area <5% of page; using full page")
            top, bottom = 0, H
        if bottom - top > H * 0.95:
            uncertain.append("crop area >95% of page")
        full_png = render_page(args.pdf, c["page_idx"] + 1, dpi,
                               os.path.join(args.outdir, "page"))
        # 墨迹连续带精修（PIL 可用时）
        try:
            if c["y0"] > H * 0.4:
                band = ink_band(full_png, int(c["y0"] * scale) - 1, 0)
            else:
                band = ink_band(full_png, int(c["y1"] * scale) + 1, int(H * scale))
            if band:
                top = band[0] / scale
                bottom = (band[1] + 1) / scale
                if bottom - top < H * 0.04:
                    uncertain.append("ink band <4% of page; keeping heuristic box")
                    top, bottom = H * 0.06, c["y0"] - 2
                elif (bottom - top) > H * 0.85:
                    uncertain.append("ink band >85% of page (merged content?)")
            else:
                uncertain.append("no ink found near caption; keeping heuristic box")
        except ImportError:
            uncertain.append("PIL unavailable; heuristic box used")
        except Exception as exc:
            uncertain.append("ink band detection failed (%s); heuristic box used"
                             % str(exc)[:80])
        box_pdf = (0, int(top * scale), int(W * scale), int(bottom * scale))
        safe_label = re.sub(r"[^0-9a-zA-Z]+", "_", c["full_label"])
        crop_png_path = os.path.join(
            args.outdir, "%s_p%d.png" % (safe_label, c["page_idx"] + 1))
        cropped = crop_png(full_png, box_pdf, crop_png_path)
        if not cropped:
            uncertain.append("PIL unavailable; crop fell back to full page")
        area_ratio = (bottom - top) / H
        index.append({
            "label": c["full_label"], "label_no": c["label"],
            "kind": c["kind"], "page": c["page_idx"] + 1,
            "caption_text": c["caption_text"],
            "crop_box_px": list(box_pdf), "position": where,
            "png": crop_png_path, "full_page_png": full_png,
            "area_ratio": round(area_ratio, 3),
            "uncertainty": uncertain,
        })

    os.makedirs(os.path.dirname(os.path.abspath(args.index)), exist_ok=True)
    with open(args.index, "w", encoding="utf-8") as fh:
        json.dump({"pdf": args.pdf, "dpi": dpi, "figures": index},
                  fh, ensure_ascii=False, indent=2)
    print(json.dumps({"figures": len(index), "written": args.index},
                     ensure_ascii=False))
    if not index:
        sys.exit(3)


if __name__ == "__main__":
    main()
