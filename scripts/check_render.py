#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_render.py — 导出件机械核验：页数、字体嵌入、文字出界、图片在位。

检查项（确定性）：
  R1 导出 PDF 存在且页数 == PPTX 页数（pdfinfo 或 pdftoppm 计数）
  R2 字体全部嵌入（pdffonts：emb 列无 "no"）
  R3 无文字溢出页面边界（pdftotext -bbox 词坐标 vs 页面尺寸，容差 2pt）
  R4 含图页面在 PDF 中确有图片对象（pdfimages -list，按页比对 min_images）
输入：--pptx（用 pptx_kit 数页）、--pdf、--min-images-per-figure-page（可选 JSON
       {"2": 1, "5": 2}：页码 -> 至少图片数）
输出 render_check.json，失败项带 detail；退出码 0=全过。
"""

import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_kit  # noqa: E402


def tool(name):
    """钉住工具路径优先（resources.yaml）：环境变量 PDFTOTEXT/PDFINFO/
    PDFFONTS/PDFIMAGES 指定；缺省回退 PATH。"""
    return os.environ.get(name.upper(), name)


def run(cmd, timeout=120):
    # 按字节捕获再 UTF-8 解码，避免 Windows locale（GBK）下崩溃
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    proc.stdout = proc.stdout.decode("utf-8", "replace")
    proc.stderr = proc.stderr.decode("utf-8", "replace")
    return proc


def pdf_page_count(pdf):
    try:
        out = run([tool("pdfinfo"), pdf], 60).stdout
        for line in out.splitlines():
            if line.startswith("Pages:"):
                return int(line.split(":", 1)[1].strip())
    except Exception:
        pass
    try:
        # 回退：pdftotext 按换页符计数（poppler 输出每页一个 \f）
        out = run([tool("pdftotext"), pdf, "-"], 120).stdout
        n = out.count("\f")
        return n if n > 0 else None
    except Exception:
        return None


def check(pptx, pdf, min_images):
    checks = []
    def add(cid, desc, ok, detail=""):
        checks.append({"id": cid, "desc": desc, "pass": bool(ok),
                       "detail": detail})

    pkg = pptx_kit.Pkg(pptx)
    n_slides = len(pkg.slide_part_names())
    if not os.path.exists(pdf):
        add("R1", "导出 PDF 存在", False, "missing %s" % pdf)
        return {"pass": False, "checks": checks,
                "summary": {"slides": n_slides, "pdf_pages": None}}
    n_pages = pdf_page_count(pdf)
    add("R1", "PDF 页数(%s) == PPTX 页数(%s)" % (n_pages, n_slides),
        n_pages == n_slides, "pages=%s" % n_pages)

    # R2 字体嵌入
    emb_ok, emb_detail = True, ""
    try:
        fonts = run([tool("pdffonts"), pdf], 60).stdout.splitlines()
        body = [l for l in fonts[2:] if l.strip() and not l.startswith("-")]
        not_emb = []
        for l in body:
            parts = l.split()
            # 末位两列是 object num/gen；从右数：uni sub emb
            if len(parts) >= 5:
                emb = parts[-5]
                if emb == "no":
                    not_emb.append(parts[0])
        if not_emb:
            emb_ok = False
            emb_detail = "; ".join(not_emb[:5])
    except Exception as exc:
        emb_ok, emb_detail = False, "pdffonts failed: %s" % exc
    add("R2", "全部字体嵌入", emb_ok, emb_detail)

    # R3 文字出界
    bound_ok, bound_detail = True, ""
    try:
        bbox = run([tool("pdftotext"), "-bbox", pdf, "-"], 120).stdout
        root = ET.fromstring(bbox.encode("utf-8"))
        W = H = None
        for page in root.iter("{http://www.w3.org/1999/xhtml}page"):
            W = float(page.get("width")); H = float(page.get("height"))
            for word in page.iter("{http://www.w3.org/1999/xhtml}word"):
                x0 = float(word.get("xMin")); y0 = float(word.get("yMin"))
                x1 = float(word.get("xMax")); y1 = float(word.get("yMax"))
                if x0 < -2 or y0 < -2 or x1 > W + 2 or y1 > H + 2:
                    bound_ok = False
                    bound_detail = "word %r out of bounds" % "".join(word.itertext())[:40]
                    raise StopIteration
    except StopIteration:
        pass
    except Exception as exc:
        bound_ok, bound_detail = False, "bbox parse failed: %s" % str(exc)[:200]
    add("R3", "无文字溢出页面边界", bound_ok, bound_detail)

    # R4 图片在位
    img_ok, img_detail = True, ""
    if min_images:
        try:
            listing = run([tool("pdfimages"), "-list", pdf], 120).stdout.splitlines()
            per_page = {}
            for l in listing[2:]:
                parts = l.split()
                if len(parts) >= 3 and parts[0].isdigit():
                    per_page[int(parts[0])] = per_page.get(int(parts[0]), 0) + 1
            for pno, need in min_images.items():
                have = per_page.get(int(pno), 0)
                if have < int(need):
                    img_ok = False
                    img_detail = "page %s has %d images, need %d" % (pno, have, need)
                    break
        except Exception as exc:
            img_ok, img_detail = False, "pdfimages failed: %s" % str(exc)[:200]
    add("R4", "含图页面图片对象在位", img_ok, img_detail)

    return {"pass": all(c["pass"] for c in checks), "checks": checks,
            "summary": {"slides": n_slides, "pdf_pages": n_pages}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--min-images-per-figure-page", default="{}")
    ap.add_argument("--content-map", default=None,
                    help="给出时自动推导含图页面 -> 至少图片数")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    min_images = json.loads(args.min_images_per_figure_page)
    if args.content_map and os.path.exists(args.content_map):
        with open(args.content_map, encoding="utf-8") as fh:
            cmap = json.load(fh)
        for p in cmap.get("pages", []):
            nfig = len(p.get("figures", []))
            if nfig:
                min_images[str(p["page_no"])] = max(
                    int(min_images.get(str(p["page_no"]), 0)), nfig)
    result = check(args.pptx, args.pdf, min_images)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"pass": result["pass"], "written": args.out},
                     ensure_ascii=False))
    sys.exit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
