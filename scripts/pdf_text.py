#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_text.py — 阅读顺序文本导出（栏内段落化），供逐字核验使用。

为什么需要：pdftotext 朴素输出在双栏版式上按视觉行拼接，左栏句尾与右栏
句头会相邻成"假连续文本"（例：左栏 "...fields of study." 与右栏
"...without paper titles." 拼起来可被当作一段原文引用）。本脚本用
bbox 坐标先分栏、再按同栏纵向连续聚段，输出以空行分隔的段落文本：
跨栏拼接不再可能命中，同栏跨行的真实句子仍然可核验。

用法：
  python pdf_text.py --pdf /input/paper.pdf --out /app/work/paper.txt
      [--json /app/work/paper_meta.json]

输出：
  paper.txt        段落化文本（段间空行；栏序：左栏自上而下，再右栏）
  paper_meta.json  段数、栏数、页数、每段所属页/栏/首行 y
"""

import argparse
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pdf_figures as pf  # noqa: E402


def column_clusters(segs, W):
    """按 x0 聚成栏簇：簇间 x0 差 > 0.15W 视为不同栏。"""
    xs = sorted({round(s["x0"], 1) for s in segs})
    clusters, cur = [], [xs[0]]
    for x in xs[1:]:
        if x - cur[-1] > W * 0.15:
            clusters.append(cur)
            cur = [x]
        else:
            cur.append(x)
    clusters.append(cur)
    bounds = [(min(c), max(c)) for c in clusters]
    out = {}
    for s in segs:
        for i, (lo, hi) in enumerate(bounds):
            if lo - W * 0.06 <= s["x0"] <= hi + W * 0.06:
                out.setdefault(i, []).append(s)
                break
        else:
            out.setdefault(0, []).append(s)
    return [sorted(v, key=lambda r: (r["y0"], r["x0"]))
            for k, v in sorted(out.items())]


def paragraphs(pages, gap_factor=2.2):
    """返回 [(page_no, col_idx, text)]，栏内按纵向连续聚段。"""
    out = []
    for pi, page in enumerate(pages):
        segs = page["lines"]
        if not segs:
            continue
        W = page["width"]
        heights = [s["y1"] - s["y0"] for s in segs if s["y1"] > s["y0"]]
        med_h = statistics.median(heights) if heights else 10.0
        for ci, col in enumerate(column_clusters(segs, W)):
            buf, buf_end = [], None
            for s in col:
                if buf and (s["y0"] - buf_end) > med_h * gap_factor:
                    out.append((pi + 1, ci, " ".join(buf)))
                    buf = []
                buf.append(s["text"])
                buf_end = s["y1"]
            if buf:
                out.append((pi + 1, ci, " ".join(buf)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", dest="meta", default=None)
    args = ap.parse_args()

    try:
        bbox = pf.run([pf.tool("pdftotext"), "-bbox", args.pdf, "-"]).stdout
        pages = pf.word_lines(bbox)
    except Exception as exc:
        # 回退：朴素 -layout（放弃栏序，但保证不阻塞流程）
        try:
            pf.run([pf.tool("pdftotext"), "-layout", args.pdf, args.out])
            print(json.dumps({"fallback": "pdftotext -layout",
                              "reason": str(exc)[:120]}, ensure_ascii=False))
        except Exception as exc2:
            print(json.dumps({"error": "unreadable",
                              "reason": str(exc2)[:120]}, ensure_ascii=False))
            sys.exit(5)
        sys.exit(0)
    paras = paragraphs(pages)
    txt = "\n\n".join(p[2] for p in paras)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".",
                exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(txt + "\n")
    meta = {"pdf": args.pdf, "paragraphs": len(paras),
            "columns_detected": max((len(column_clusters(p["lines"], p["width"]))
                                     for p in pages if p["lines"]), default=1),
            "pages": len(pages),
            "char_count": len(txt),
            "detail": [{"page": p, "col": c, "head": t[:60]}
                       for (p, c, t) in paras[:200]]}
    if args.meta:
        os.makedirs(os.path.dirname(os.path.abspath(args.meta)) or ".",
                    exist_ok=True)
        with open(args.meta, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"paragraphs": meta["paragraphs"],
                      "columns": meta["columns_detected"],
                      "chars": meta["char_count"],
                      "written": args.out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
