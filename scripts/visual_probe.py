#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""visual_probe.py — 无需渲染器的视觉质量代理核验（本地闭环）。

动机：导出渲染核验（check_render R1–R4）只能在评测容器执行；本机/开发期
看不到成品页面，改坏视觉（图注遮挡正文、字号被缩得过小、元素出界）无法
当场发现。本脚本从 pptx 几何与显式字号直接判定，并可输出每页版面示意图
（matplotlib 画盒与截断文字），实现"无 soffice 也能逐页目检"。

用法：
  python visual_probe.py --pptx presentation.pptx \
      --out visual_probe.json [--thumbs thumb_dir] [--min-font 14]

判据（确定性几何/字号规则）：
  V1 元素不出页面边界（容差 100000 EMU ≈ 0.08 英寸）
  V2 文字**墨迹区**两两不重叠（交面积占小墨迹区 >25% 判重叠）。用估算
     墨迹区而非容器盒：占位符盒按版式占满下半页，与图注盒必然相交，
     盒级判定会大量误报
  V3 正文/标题显式字号 >= --min-font（默认 14pt；11–14 记 warning，
     <11 判 fail）；图注独立下限 10pt（学术惯例，不计正文阈值）
  V4 每页至少一个标题类文本（title/ctrTitle 或版式继承）
  V5 图片不压标题、不压正文墨迹（要点过多伸入图区时判 fail）

输出 visual_probe.json：逐页 items + overall pass/fail + warnings。
退出码：0=无 fail；1=有 fail（评审可见的视觉缺陷）。
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_kit  # noqa: E402

EMU_PER_PT = 12700.0


def box_of(el):
    xfrm = el.find(".//" + pptx_kit.qn("a:xfrm"))
    if xfrm is None:
        return None
    off, ext = xfrm.find(pptx_kit.qn("a:off")), xfrm.find(pptx_kit.qn("a:ext"))
    if off is None or ext is None:
        return None
    return (int(off.get("x")), int(off.get("y")),
            int(ext.get("cx")), int(ext.get("cy")))


def intersect(a, b):
    ax0, ay0, axw, ayh = a
    bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + axw, bx0 + bw) - max(ax0, bx0))
    iy = max(0, min(ay0 + ayh, by0 + bh) - max(ay0, by0))
    return ix * iy


def explicit_sizes(root):
    out = []
    for rpr in root.iter(pptx_kit.qn("a:rPr")):
        sz = rpr.get("sz")
        if sz:
            out.append(int(sz) / 100.0)
    return out


def ink_region(box, n_paragraphs, char_len, sz_pt):
    """估算文字的墨迹区（而非容器盒）：顶对齐文本在占位符中只占上部，
    盒级判重叠会大量误报。返回 (x, y, cx, est_h)。
    行高 = sz×1.2；换行按 CJK 字宽 ≈ sz、拉丁 ≈ 0.55×sz 估算取均值。"""
    x, y, cx, cy = box
    if sz_pt <= 0 or char_len == 0:
        return (x, y, cx, 0)
    line_h = sz_pt * EMU_PER_PT * 1.2
    avg_char_w = sz_pt * EMU_PER_PT * 0.8
    per_line = max(1, int(cx / avg_char_w))
    lines = 0
    for para in range(n_paragraphs):
        seg = char_len / max(1, n_paragraphs)
        lines += max(1, int(-(-seg // per_line)))  # ceil
    return (x, y, cx, min(cy, int(lines * line_h)))


def probe(pptx_path, min_font=14.0):
    pkg = pptx_kit.Pkg(pptx_path)
    W, H = pkg.slide_size()
    per_page = []
    fail = 0
    warn = 0
    for idx, spart in enumerate(pkg.slide_part_names(), 1):
        root = pkg.read_xml(spart)
        tree = root.find(pptx_kit.qn("p:cSld")).find(pptx_kit.qn("p:spTree"))
        # 版式继承盒：slide 内占位符未显式给 xfrm 时取版式槽位
        lpart = pkg.layout_part_for_slide(spart)
        lph = pkg.layout_placeholders(lpart) if lpart else []
        by_type = {}
        for ph in lph:
            by_type.setdefault((ph["type"], str(ph["idx"])), ph["box"])
            by_type.setdefault((ph["type"], None), ph["box"])
        items = []
        for el in list(tree):
            tag = el.tag.split("}")[-1]
            if tag not in ("sp", "pic"):
                continue
            nv = el.find(".//" + pptx_kit.qn("p:nvSpPr")) if tag == "sp" else \
                el.find(".//" + pptx_kit.qn("p:nvPicPr"))
            name = ""
            ph_t, ph_i = None, None
            if nv is not None:
                cnv = nv.find(pptx_kit.qn("p:cNvPr"))
                name = cnv.get("name", "") if cnv is not None else ""
                phx = nv.find(".//" + pptx_kit.qn("p:ph"))
                if phx is not None:
                    ph_t, ph_i = phx.get("type"), phx.get("idx")
            box = box_of(el)
            if box is None and ph_t is not None:
                box = by_type.get((ph_t, ph_i)) or by_type.get((ph_t, None))
            if box is None:
                continue
            kind = "pic" if tag == "pic" else (
                "caption" if name.startswith("Caption") else
                ("title" if ph_t in ("title", "ctrTitle") else
                 ("body" if ph_t == "body" else "text")))
            txt = "".join(t.text or "" for t in el.iter(pptx_kit.qn("a:t")))
            n_paras = len(list(el.iter(pptx_kit.qn("a:p")))) or 1
            szs = explicit_sizes(el)
            eff_sz = szs[0] if szs else (28.0 if kind == "title" else 16.0)
            items.append({"name": name, "kind": kind, "box": list(box),
                          "text_len": len(txt), "n_paras": n_paras,
                          "eff_sz": eff_sz, "sizes": szs})
        # V1 出界
        issues = []
        tol = 100000
        for it in items:
            x, y, cx, cy = it["box"]
            if x < -tol or y < -tol or x + cx > W + tol or y + cy > H + tol:
                issues.append({"type": "out_of_bounds", "name": it["name"],
                               "box": it["box"], "page_w_h": [W, H]})
        # V2 文字墨迹重叠（图注压正文/标题；正文压正文）。
        # 用 ink_region 而非容器盒：占位符盒按版式占满下半页，与图注盒
        # 必然相交，但真实渲染中要点文字只在顶部——盒级判定大量误报，
        # 会让 agent 为消除误报而做无谓改动（v1.7 教训）。
        titems = [i for i in items if i["kind"] in
                  ("title", "body", "text", "caption") and i["text_len"]]
        for it in titems:
            it["ink"] = ink_region(it["box"], it["n_paras"], it["text_len"],
                                   it["eff_sz"])
        for a in range(len(titems)):
            for b in range(a + 1, len(titems)):
                ia = intersect(titems[a]["ink"], titems[b]["ink"])
                if ia <= 0:
                    continue
                smaller = min(titems[a]["ink"][2] * titems[a]["ink"][3],
                              titems[b]["ink"][2] * titems[b]["ink"][3])
                if smaller > 0 and ia / float(smaller) > 0.25:
                    issues.append({
                        "type": "text_overlap",
                        "pair": [titems[a]["name"], titems[b]["name"]],
                        "ratio": round(ia / float(smaller), 3),
                        "note": "按墨迹区（非容器盒）判定"})
        # V3 字号：正文/标题按 min_font；图注按学术惯例可小于正文，
        # 独立下限 10pt（不计入正文阈值，避免制造噪音告警）
        main_sz = [s for it in items if it["kind"] != "caption"
                   for s in it["sizes"]]
        cap_sz = [s for it in items if it["kind"] == "caption"
                  for s in it["sizes"]]
        if main_sz:
            mn = min(main_sz)
            if mn < 11.0:
                issues.append({"type": "font_too_small", "min_pt": mn,
                               "detail": "正文级字号 <11pt 投影不可读"})
            elif mn < min_font:
                issues.append({"type": "font_small_warning", "min_pt": mn,
                               "detail": "低于 --min-font=%.0fpt" % min_font})
        if cap_sz and min(cap_sz) < 10.0:
            issues.append({"type": "caption_font_too_small",
                           "min_pt": min(cap_sz),
                           "detail": "图注 <10pt 不可读"})
        # V4 标题在位
        if not any(i["kind"] == "title" and i["text_len"] for i in items):
            issues.append({"type": "no_title", "detail": "页面无标题类文本"})
        # V5 图片压标题 / 图片压正文墨迹（要点过多时会伸进图区）
        titles = [i for i in items if i["kind"] == "title"]
        for pic in [i for i in items if i["kind"] == "pic"]:
            for t in titles:
                if intersect(pic["box"], t["box"]) > 0.2 * min(
                        pic["box"][2] * pic["box"][3],
                        t["box"][2] * t["box"][3]):
                    issues.append({"type": "picture_on_title",
                                   "pic": pic["name"]})
            for b in items:
                if b["kind"] not in ("body", "text") or not b["text_len"]:
                    continue
                ia = intersect(pic["box"], b["ink"])
                if ia > 0.25 * min(pic["box"][2] * pic["box"][3],
                                   b["ink"][2] * max(1, b["ink"][3])):
                    issues.append({"type": "picture_on_text",
                                   "pic": pic["name"], "text": b["name"],
                                   "ratio": round(ia / float(
                                       max(1, b["ink"][2] * b["ink"][3])), 2),
                                   "fix": "减少该页要点或缩短文字"})
        hard = [x for x in issues if x["type"] != "font_small_warning"]
        soft = [x for x in issues if x["type"] == "font_small_warning"]
        fail += len(hard)
        warn += len(soft)
        per_page.append({"page_no": idx, "items": items, "issues": issues,
                         "pass": not hard})
    return {"slide_size_emu": [W, H], "pages": per_page,
            "summary": {"hard_issues": fail, "warnings": warn,
                        "pass": fail == 0},
            "note": "几何/字号代理规则，非像素级；用于无渲染器环境下的"
                    "视觉缺陷发现与迭代修复"}


def thumbnails(pptx_path, thumb_dir, max_pages=40):
    """matplotlib 逐页版面示意图：盒+截断文字+图片位置，供人眼复核。"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except ImportError:
        return None
    pkg = pptx_kit.Pkg(pptx_path)
    W, H = pkg.slide_size()
    rep = probe(pptx_path)
    os.makedirs(thumb_dir, exist_ok=True)
    paths = []
    for pg in rep["pages"][:max_pages]:
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.set_xlim(0, W)
        ax.set_ylim(H, 0)
        ax.axis("off")
        for it in pg["items"]:
            x, y, cx, cy = it["box"]
            color = {"title": "#1f77b4", "body": "#2ca02c",
                     "caption": "#9467bd", "pic": "#d62728",
                     "text": "#7f7f7f"}[it["kind"]]
            ax.add_patch(Rectangle((x, y), cx, cy, fill=False,
                                   edgecolor=color, linewidth=1.2))
            if it["text_len"]:
                ax.text(x + cx * 0.02, y + cy * 0.1,
                        "%s(%d字)" % (it["name"][:18], it["text_len"]),
                        fontsize=5, color=color)
        for iss in pg["issues"]:
            if iss["type"] == "out_of_bounds":
                ax.text(10, 10, "OUT: " + iss["name"], fontsize=6,
                        color="red")
        ax.set_title("page %d  %s" % (pg["page_no"],
                                      "OK" if pg["pass"] else "ISSUES"),
                     fontsize=8)
        p = os.path.join(thumb_dir, "thumb_page%02d.png" % pg["page_no"])
        fig.savefig(p, dpi=150, bbox_inches="tight")
        plt.close(fig)
        paths.append(p)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--thumbs", default=None)
    ap.add_argument("--min-font", dest="min_font", type=float, default=14.0)
    args = ap.parse_args()
    rep = probe(args.pptx, args.min_font)
    if args.thumbs:
        rep["thumbnail_paths"] = thumbnails(args.pptx, args.thumbs)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"pages": len(rep["pages"]),
                      "hard_issues": rep["summary"]["hard_issues"],
                      "warnings": rep["summary"]["warnings"],
                      "pass": rep["summary"]["pass"],
                      "written": args.out}, ensure_ascii=False))
    sys.exit(0 if rep["summary"]["pass"] else 1)


if __name__ == "__main__":
    main()
