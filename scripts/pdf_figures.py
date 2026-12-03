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

# 图注行首标签：标签后必须有 :/./： 分隔，或下一词以大写字母开头
# （排除 "Table 3 for more..." 这类正文内引用——其后接小写虚词）
FIG_LABEL_RE = re.compile(
    r"^(Figure|Fig\.?|表|Table)\s*([0-9]+[a-zA-Z]?)(?:\s*[:：.]|\s+(?=[A-Z]))")

COLUMN_GAP_PT = 15.0  # 行内水平间距超过该值视为分栏边界


def split_columns(words):
    """把同一视觉行的词按水平大间距切段（双栏适配），返回 [segment...]，
    每段为 {"x0","y0","y1","text"}。"""
    words = sorted(words, key=lambda w: w["x0"])
    segs = []
    cur = [words[0]]
    for w in words[1:]:
        prev = cur[-1]
        if w["x0"] - prev["x1"] > COLUMN_GAP_PT:
            segs.append(cur)
            cur = [w]
        else:
            cur.append(w)
    segs.append(cur)
    out = []
    for seg in segs:
        out.append({
            "y0": min(w["y0"] for w in seg), "y1": max(w["y1"] for w in seg),
            "x0": min(w["x0"] for w in seg),
            "x1": max(w["x1"] for w in seg),
            "text": " ".join(w["text"] for w in seg),
        })
    return out


def find_gutter_px(rows_xs, wpx, step=2, lo_frac=0.35, hi_frac=0.65,
                   min_gap=16):
    """在带内全部墨迹行的 x 占用中，于页面中部找最长连续空段（分栏缝）。
    返回 (gap_lo, gap_hi) 或 None。"""
    occ = set()
    for _, xs in rows_xs:
        occ.update(xs)
    lo, hi = int(wpx * lo_frac), int(wpx * hi_frac)
    best_len, best, cur = 0, None, None
    x = lo
    while x <= hi:
        if x not in occ:
            if cur is None:
                cur = x
        else:
            if cur is not None:
                if x - cur > best_len:
                    best_len, best = x - cur, (cur, x)
                cur = None
        x += step
    if cur is not None and hi - cur > best_len:
        best_len, best = hi - cur, (cur, hi)
    if best and best_len >= min_gap:
        return best
    return None


def tool(name):
    """钉住工具路径优先：resources.yaml 提供的 poppler 常在非 PATH 路径，
    用环境变量 PDFTOTEXT/PDFTOPPM/PDFINFO 指定；缺省回退 PATH。"""
    return os.environ.get(name.upper(), name)


def run(cmd, timeout=120):
    # 一律按字节捕获再 UTF-8 解码：Windows 控制台 locale（GBK）下
    # text=True 会在非 GBK 字符上崩溃
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except OSError as exc:  # 工具不存在（env 覆盖路径错误等）
        raise RuntimeError("tool launch failed %s: %s" % (cmd[0], exc))
    proc.stdout = proc.stdout.decode("utf-8", "replace")
    proc.stderr = proc.stderr.decode("utf-8", "replace")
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
            out_rows.extend(split_columns(row["words"]))
        out_rows.sort(key=lambda r: (r["y0"], r["x0"]))
        pages.append({"width": width, "height": height, "lines": out_rows,
                      "words": lines,
                      "row_words": [r["words"] for r in rows]})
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
            col_x0 = ln["x0"]
            cap_x1 = ln["x1"]
            cap_h = ln["y1"] - ln["y0"]  # 题注字号（行高代理）
            texts = [ln["text"]]
            for j in range(li + 1, min(li + max_caption_lines, len(lines))):
                nxt = lines[j]
                if FIG_LABEL_RE.match(nxt["text"].strip()):
                    break
                # 双栏适配：续行必须与题注同栏（x0 接近），跨栏内容不吞并
                if abs(nxt["x0"] - col_x0) > 30:
                    break
                # 续行须与题注同字号（行高差 <=25%）——正文行更高即停
                if (nxt["y1"] - nxt["y0"]) > cap_h * 1.25:
                    break
                # 续行须齐题注左缘（缩进的正文段首即停），不用绝对 60pt
                # 阈值——不同版式页边距差异大（NeurIPS 82pt、ACL 72pt）
                if nxt["x0"] > col_x0 + 15 and len(texts) > 0:
                    break
                if nxt["y0"] - y1 > 20:
                    break
                texts.append(nxt["text"])
                y1 = nxt["y1"]
                cap_x1 = max(cap_x1, nxt["x1"])
            caps.append({"label": label, "kind": kind, "full_label": full,
                         "page_idx": pi, "y0": ln["y0"], "y1": y1,
                         "x0": ln["x0"], "x1": cap_x1,
                         "caption_text": " ".join(texts).strip()})
    return caps


def render_page(pdf, page_no, dpi, prefix):
    """pdftoppm 渲染单页 -> png 路径。"""
    out_prefix = "%s-p%03d" % (prefix, page_no)
    run([tool("pdftoppm"), "-png", "-r", str(dpi), "-f", str(page_no),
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


def band_stats(page_png, from_y, to_y, step=2, gap_allow=28,
               x_from=0, x_to=None):
    """PIL：分析 [from_y, to_y) 方向上的墨迹连续带（可限 x 范围）。
    返回 dict(band_top, band_bottom, x_min, x_max, fig_score, rows_xs) 或 None。
    fig_score = 墨迹行占比 × 平均最长连续墨迹段——图/表（柱、填充区、
    坐标轴、表线）显著高于正文行（字符细、段长短）。"""
    from PIL import Image
    img = Image.open(page_png).convert("L")
    w, h = img.size
    px = img.load()
    lo, hi = (from_y, to_y) if from_y <= to_y else (to_y, from_y)
    lo = max(0, lo); hi = min(h - 1, hi)
    x_from = max(0, int(x_from))
    x_to = w if x_to is None else min(w, int(x_to))
    if hi - lo < 10 or x_to - x_from < 10:
        return None
    rows = []
    y = lo
    while y <= hi:
        xs = [x for x in range(x_from, x_to, step) if px[x, y] < 200]
        maxrun = 0
        run = 0
        prev = None
        for x in xs:
            if prev is not None and x - prev <= step * 2:
                run += step
            else:
                maxrun = max(maxrun, run)
                run = step
            prev = x
        maxrun = max(maxrun, run)
        rows.append((y, bool(xs), xs, maxrun))
        y += 1
    # 从题注一侧起找连续带：向上探测时按行号倒序扫描
    if from_y > to_y:
        rows = list(reversed(rows))
    first_ink = next((r for r in rows if r[1]), None)
    if first_ink is None:
        return None
    band_lo = first_ink[0]
    band_hi = band_lo
    gap = 0
    band_rows = []
    for r in rows:
        if (from_y <= to_y and r[0] < band_lo) or \
           (from_y > to_y and r[0] > band_lo):
            continue
        if r[1]:
            band_lo = min(band_lo, r[0])
            band_hi = max(band_hi, r[0])
            gap = 0
            band_rows.append(r)
        else:
            gap += 1
            if gap > gap_allow:
                break
    if not band_rows:
        return None
    xs_all = [x for _, _, xs, _ in band_rows for x in xs]
    ink_rows = [r for r in band_rows if r[1]]
    fill = len(ink_rows) / max(1, len(band_rows))
    mean_maxrun = sum(r[3] for r in ink_rows) / max(1, len(ink_rows))
    fig_score = fill * mean_maxrun
    return {"band_top": band_lo, "band_bottom": band_hi,
            "x_min": min(xs_all), "x_max": max(xs_all),
            "fig_score": fig_score,
            "rows_xs": [(r[0], r[2]) for r in ink_rows]}


def page_px_size(pdf, page_no, dpi):
    import struct
    png = render_page(pdf, page_no, dpi, os.path.join(
        os.environ.get("TMPDIR", "/tmp"), "figprobe"))
    with open(png, "rb") as fh:
        head = fh.read(24)
    os.unlink(png)
    return struct.unpack(">II", head[16:24])


def dump_reading_order(pages, out_txt):
    """按阅读顺序导出文本：逐页、逐栏（split_columns 已把同一视觉行按
    >15pt 间距切段），行内按段首 x 排序后拼接。pdftotext 朴素文本输出的
    双栏交错会把左栏句尾与右栏句头拼成假相邻（跨栏拼接文本可冒充
    逐字引用）；verify_evidence 与此处用同一口径，quote 只能落在
    栏内真实连续文本上。"""
    lines_out = []
    for page in pages:
        for ln in page["lines"]:
            txt = ln["text"].strip()
            if txt:
                lines_out.append(txt)
        lines_out.append("")  # 页间空行
    os.makedirs(os.path.dirname(os.path.abspath(out_txt)) or ".", exist_ok=True)
    with open(out_txt, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines_out))
    return out_txt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--index", required=True)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--only", default=None, help="只处理指定编号，如 3 或 3a")
    ap.add_argument("--index-only", action="store_true",
                    help="只出题注索引（文本层，不渲染裁图）；配合 --only "
                         "的两段式流程可省下未用图表的渲染预算")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    try:
        bbox = run([tool("pdftotext"), "-bbox", args.pdf, "-"]).stdout
    except RuntimeError as exc:
        # 加密/损坏 PDF：明确退出码 5（paper_unreadable），不抛栈
        with open(args.index, "w", encoding="utf-8") as fh:
            json.dump({"pdf": args.pdf, "error": "paper_unreadable",
                       "detail": str(exc)[:300], "figures": []},
                      fh, ensure_ascii=False, indent=2)
        print(json.dumps({"error": "paper_unreadable",
                          "detail": str(exc)[:200]}, ensure_ascii=False))
        sys.exit(5)
    pages = word_lines(bbox)
    # 无文本层（扫描件/图片型 PDF）：全文档词数≈0。此时题注定位无从谈起，
    # 明确退出码 4 供调用方走 OCR 降级路径（failure-catalog），不静默产出
    # 空索引冒充"论文无图"。
    total_words = sum(len(p["words"]) for p in pages)
    if total_words < 20:
        with open(args.index, "w", encoding="utf-8") as fh:
            json.dump({"pdf": args.pdf, "error": "no_text_layer",
                       "total_words": total_words,
                       "hint": "scanned/image-only PDF; use ocr-tool per "
                               "references/failure-catalog.md, then retry",
                       "figures": []}, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"error": "no_text_layer",
                          "total_words": total_words}, ensure_ascii=False))
        sys.exit(4)
    caps = find_captions(pages)
    if args.only:
        # 先按完整标签精确匹配（"Figure 2"）；无匹配再退到编号
        # （"2" 会同时命中 Figure 2 与 Table 2——流程上应用完整标签）
        exact = [c for c in caps if c["full_label"].lower()
                 == args.only.lower()]
        caps = exact if exact else \
            [c for c in caps if c["label"] == args.only]
    # 同编号去重：真实论文中同一 (kind,label) 的题注只有一个；
    # 重复命中多为正文行首引用（如段首 "Table 4. On average..."）。
    # 优先保留带冒号分隔的条目（题注风格），其余保留阅读顺序首条并记不确定。
    best = {}
    for c in caps:
        key = (c["kind"], c["label"])
        has_colon = ":" in c["caption_text"].split(" ", 3)[1] or \
                    c["caption_text"].split(" ", 2)[1].endswith(":")
        cur = best.get(key)
        if cur is None:
            best[key] = (has_colon, c)
        elif has_colon and not cur[0]:
            best[key] = (has_colon, c)
    dedup = []
    seen = set()
    for c in caps:
        key = (c["kind"], c["label"])
        if key in seen:
            continue
        seen.add(key)
        keep = best[key][1]
        if keep is not c:
            continue
        if sum(1 for x in caps if (x["kind"], x["label"]) == key) > 1:
            c["dup_note"] = "duplicate label occurrences; kept best candidate"
        dedup.append(c)
    caps = dedup

    # --index-only：纯文本层索引，不渲染。两段式流程的第一段。
    if args.index_only:
        idx = [{"label": c["full_label"], "label_no": c["label"],
                "kind": c["kind"], "page": c["page_idx"] + 1,
                "caption_text": c["caption_text"],
                "dup_note": c.get("dup_note")} for c in caps]
        with open(args.index, "w", encoding="utf-8") as fh:
            json.dump({"pdf": args.pdf, "index_only": True,
                       "figures": idx}, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"figures": len(idx), "index_only": True,
                          "written": args.index}, ensure_ascii=False))
        sys.exit(0 if idx else 3)

    index = []
    for c in caps:
        page = pages[c["page_idx"]]
        W, H = page["width"], page["height"]
        dpi = args.dpi
        scale = dpi / 72.0
        uncertain = []
        if c.get("dup_note"):
            uncertain.append(c["dup_note"])
        # 双向墨迹探测：图可能在题注上方（如 Figure 在页首、题注紧随其下）
        # 或下方。两侧各取连续墨迹带，按 fig_score（墨迹行占比 × 平均最长
        # 连续墨迹段）选更像图/表的一侧；x 范围取带内墨迹实际横向覆盖，
        # 单栏/通栏自适应。评分接近时按题注页位启发式取向并记不确定。
        full_png = render_page(args.pdf, c["page_idx"] + 1, dpi,
                               os.path.join(args.outdir, "page"))
        x0_px, x1_px, top, bottom = 0, int(W * scale), None, None
        try:
            cap_y0, cap_y1 = int(c["y0"] * scale), int(c["y1"] * scale)
            hpx = int(H * scale)
            # 数据驱动的分栏缝切分：全宽带中部 [0.35,0.65]W 内存在 >=16px
            # 连续无墨迹竖条，且题注本身是栏宽（<0.52W），说明带内是左右
            # 两个分栏对象共享同一批行——切到题注一侧；否则为通栏对象，
            # 用全宽带（单栏通栏图天然无中缝空段，不受影响）。
            wpx = int(W * scale)
            caption_col_width = (c["x1"] - c["x0"]) < W * 0.52

            def probe(fy, ty):
                fw = band_stats(full_png, fy, ty)
                if not fw:
                    return None
                gap = find_gutter_px(fw["rows_xs"], wpx)
                if gap is None or not caption_col_width:
                    return fw
                capx = c["x0"] * scale
                if capx < gap[0]:
                    xf, xt = 0, gap[0] + 4
                else:
                    xf, xt = gap[1] - 4, wpx
                col = band_stats(full_png, fy, ty, x_from=xf, x_to=xt)
                if col:
                    col["split_note"] = \
                        "gutter gap at x≈%dpx; cropped to caption side" % gap[0]
                    return col
                return fw
            above = probe(cap_y0 - 1, int(hpx * 0.02))
            below = probe(cap_y1 + 1, int(hpx * 0.98))
            # 一侧带高不足页面 3% 时不参与判向（多是残留题注行或页脚，
            # 真图极少这么小），避免"无词小带"在词密度裁决中误判
            for side in ("above", "below"):
                st = locals()[side]
                if st and (st["band_bottom"] - st["band_top"]) < hpx * 0.03:
                    if side == "above":
                        above = None
                    else:
                        below = None
            # 词密度辅助判向：图区词少（仅轴标签/图内文字），正文词密。
            # combined = fig_score / (1 + 0.01 × 每百万像素词数)
            words = page.get("words", [])

            def add_density(st):
                if st is None:
                    return
                y_a, y_b = st["band_top"] / scale, st["band_bottom"] / scale
                x_a, x_b = st["x_min"] / scale, st["x_max"] / scale
                n = sum(1 for w in words
                        if w["y0"] >= y_a and w["y1"] <= y_b + 2
                        and w["x0"] >= x_a - 2 and w["x1"] <= x_b + 2)
                area_px2 = max(1.0, (st["band_bottom"] - st["band_top"]) *
                               (st["x_max"] - st["x_min"]))
                dens = n / area_px2 * 1e6
                st["words"] = n
                st["combined"] = st["fig_score"] / (1.0 + 0.01 * dens)
            add_density(above)
            add_density(below)
            hint_above = c["y0"] > H * 0.4  # 题注偏页下方→图更可能在上方
            chosen, where = None, None
            if above and below:
                sa, sb = above["combined"], below["combined"]
                if sa > sb * 1.5:
                    chosen, where = above, "above_caption"
                elif sb > sa * 1.5:
                    chosen, where = below, "below_caption"
                else:
                    # 模糊时用词密度裁决：图区词少（仅轴标签/图内文字），
                    # 正文词密；仍分不出再退回题注页位启发式
                    wa = above.get("words", 0)
                    wb = below.get("words", 0)
                    if wa * 1.5 < wb:
                        chosen, where = above, "above_caption"
                        uncertain.append(
                            "figure side ambiguous (score %.1f vs %.1f); "
                            "chose above by lower word density (%d vs %d words)"
                            % (sa, sb, wa, wb))
                    elif wb * 1.5 < wa:
                        chosen, where = below, "below_caption"
                        uncertain.append(
                            "figure side ambiguous (score %.1f vs %.1f); "
                            "chose below by lower word density (%d vs %d words)"
                            % (sa, sb, wa, wb))
                    else:
                        chosen = above if hint_above else below
                        where = "above_caption" if hint_above else "below_caption"
                        uncertain.append(
                            "figure side ambiguous (above %.1f vs below %.1f); "
                            "chose %s by caption position" % (sa, sb, where))
            elif above:
                chosen, where = above, "above_caption"
            elif below:
                chosen, where = below, "below_caption"
            if chosen:
                if chosen.get("split_note"):
                    uncertain.append(chosen["split_note"])
                top = chosen["band_top"] / scale
                bottom = (chosen["band_bottom"] + 1) / scale
                pad = 4
                x0_px = max(0, chosen["x_min"] - pad)
                x1_px = min(int(W * scale), chosen["x_max"] + pad)
                if bottom - top < H * 0.04:
                    uncertain.append("ink band <4% of page; keeping heuristic box")
                    top = H * 0.06 if hint_above else c["y1"] + 2
                    bottom = c["y0"] - 2 if hint_above else H * 0.94
                    x0_px, x1_px = 0, int(W * scale)
                elif (bottom - top) > H * 0.85:
                    uncertain.append("ink band >85% of page (merged content?)")
            else:
                uncertain.append("no ink found near caption; keeping heuristic box")
        except ImportError:
            uncertain.append("PIL unavailable; heuristic box used")
        except Exception as exc:
            uncertain.append("ink band detection failed (%s); heuristic box used"
                             % str(exc)[:80])
        if top is None:
            if c["y0"] > H * 0.4:
                top, bottom = H * 0.06, c["y0"] - 2
                where = "above_caption"
            else:
                top, bottom = c["y1"] + 2, H * 0.94
                where = "below_caption"
        if bottom - top < H * 0.05:
            uncertain.append("crop area <5% of page; using full page")
            top, bottom = 0, H
            x0_px, x1_px = 0, int(W * scale)
        if bottom - top > H * 0.95:
            uncertain.append("crop area >95% of page")
        box_pdf = (int(x0_px), int(top * scale), int(x1_px),
                   int(bottom * scale))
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
    # 选择性渲染（--only 多轮调用）合并写回：同编号条目替换为新渲染的
    # 完整条目，未渲染条目保留并标 rendered=false，verify 与构建只看
    # rendered 条目。
    merged = index
    if args.only and os.path.exists(args.index):
        try:
            with open(args.index, encoding="utf-8") as fh:
                old = json.load(fh).get("figures", [])
            by_label = {}
            for e in old:
                e.setdefault("rendered", "png" in e)
                by_label[e["label"]] = e
            for e in index:
                e["rendered"] = True
                by_label[e["label"]] = e
            merged = list(by_label.values())
        except Exception:
            merged = index
    else:
        for e in merged:
            e.setdefault("rendered", True)
    with open(args.index, "w", encoding="utf-8") as fh:
        json.dump({"pdf": args.pdf, "dpi": dpi, "figures": merged},
                  fh, ensure_ascii=False, indent=2)
    print(json.dumps({"figures": len(merged), "rendered_this_run": len(index),
                      "written": args.index}, ensure_ascii=False))
    if not index:
        sys.exit(3)


if __name__ == "__main__":
    main()
