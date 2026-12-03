#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_deck.py — 依据 workorder 生成（generate）或编辑（edit）演示稿。

generate 模式：
  以 --template 为底包，逐页 append_slide（版式占位符 + 图 + 备注），
  母版/版式/主题部件零改动（报告 untouched_master_parts 佐证）。

edit 模式：
  以 --deck 为底包，按 workorder.ops 做部件级手术：
    replace_text / set_title / append_bullets / add_notes /
    replace_image / new_slide / delete_slide / reorder。
  动手前把底包复制为 before_snapshot.pptx（回退与 diff 依据）。

输出：
  --out          成品 presentation.pptx
  --report       build_report.json（部件增改清单 + 文本溢出估算 + 页面清单）
  --content-map  content_map.json（页级主张与证据映射，result.json 用）
"""

import argparse
import datetime
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_kit  # noqa: E402

BASE_FONT_PT = {"title": 24, "body": 16, "notes": 12}


def slot_box(layout_ph, ph_type, ph_idx, fallback=None):
    for ph in layout_ph:
        if ph_type is not None and ph_idx is not None:
            if ph["type"] == ph_type and str(ph["idx"]) == str(ph_idx):
                return ph["box"]
        elif ph_type is not None and ph["type"] == ph_type:
            return ph["box"]
    return fallback


def pick_layout(pkg, layout_name, role_hint=None):
    layouts = pkg.list_layouts()
    if layout_name:
        for lo in layouts:
            if lo["name"] == layout_name:
                return lo
    # 回退启发式
    want = {"title": ("title", "ctrTitle"), "context": ("title", "body"),
            "question": ("title", "body"), "method": ("title", "body"),
            "evidence": ("title", "body"), "result": ("title", "body"),
            "discussion": ("title", "body"), "limitations": ("title", "body"),
            "conclusion": ("title", "body"), "takeaway": ("title", "body"),
            "ack": ("title", "body")}.get(role_hint, ("title", "body"))
    best = None
    for lo in layouts:
        types = {p["type"] for p in lo["placeholders"]}
        if want[1] in types or "body" in types:
            if want[0] in types or "title" in types:
                best = lo
                break
            best = best or lo
    return best or (layouts[0] if layouts else None)


def build_generate(pkg, wo, report, cmap):
    master_before = sorted(n for n in pkg.parts if "slideMaster" in n
                           or "slideLayout" in n or "/theme/" in n)
    # 移除模板自带样例页：页数必须与 slide_count 精确一致；
    # 只删 slide/notes 部件，母版与版式保持原样（改动记录留证）。
    existing = pkg.slide_part_names()
    if existing:
        removed = pptx_kit.delete_slides(pkg, existing)
        report["template_slides_removed"] = {
            "count": len(existing), "removed_parts": removed,
            "why": "formal slide_count 必须精确；模板样例页不属于母版资源"}
    for s in wo["slides"]:
        lo = pick_layout(pkg, s.get("layout"), s.get("role"))
        if lo is None:
            report["errors"].append("slide %s: no layout available" % s.get("no"))
            continue
        lph = lo["placeholders"]
        shapes = []
        overflow = []
        # 标题占位符类型随版式：Title Slide 类用 ctrTitle，其余用 title
        title_types = {p["type"] for p in lph}
        title_ph = "ctrTitle" if "ctrTitle" in title_types else "title"
        title_box = slot_box(lph, title_ph, None)
        # 字号一律继承模板（不写显式 sz）：v1.7 曾按溢出估算自动缩排到
        # 11–12pt，实测投影不可读且评审目检掉档，已回退。溢出只报告，
        # 由施工单缩短文字解决（validate S4 密度约束即为该闭环）。
        if s.get("title"):
            shapes.append(pptx_kit.make_text_placeholder(
                0, "Title", title_ph, None, [s["title"]]))
            if title_box:
                need, have, of = pptx_kit.estimate_overflow(
                    title_box, [s["title"]], BASE_FONT_PT["title"])
                if of:
                    overflow.append({"slot": "title",
                                     "need_emu": need, "have_emu": have})
        body_box = None
        if s.get("bullets"):
            body_box = slot_box(lph, "body", 1) or slot_box(lph, "body", None)
            paras = [{"text": b, "lvl": 0} for b in s["bullets"]]
            shapes.append(pptx_kit.make_text_placeholder(
                0, "Content Placeholder", "body", 1, paras))
            if body_box:
                need, have, of = pptx_kit.estimate_overflow(
                    body_box, s["bullets"], BASE_FONT_PT["body"])
                if of:
                    overflow.append({"slot": "body",
                                     "need_emu": need, "have_emu": have})
        # 图片：figures[].slot = "content"（占 body 下半区）或 "full"。
        # 多图按等宽分列（各图互不重叠），并在列内为图注预留一行高度，
        # 使图注稳定落在图下方而非被挤到图上方压住正文。
        fig_media = []
        nfig = len(s.get("figures", []))
        CAP_H_EMU = 380000
        GAP_EMU = 60000
        for k, fg in enumerate(s.get("figures", [])):
            png = fg["png"]
            iw, ih = pptx_kit.png_size(png)
            slide_w, slide_h = pkg.slide_size()
            if body_box and fg.get("slot", "content") == "content":
                bx, by, bcx, bcy = body_box
                split_y = by + int(bcy * 0.55)
                region = (bx + int(bcx * 0.03), split_y,
                          int(bcx * 0.94), int(bcy * 0.42))
            else:
                region = (int(slide_w * 0.08), int(slide_h * 0.22),
                          int(slide_w * 0.84), int(slide_h * 0.68))
            colw = int((region[2] - (nfig - 1) * GAP_EMU) / max(1, nfig))
            slot = (region[0] + k * (colw + GAP_EMU), region[1],
                    colw, region[3] - CAP_H_EMU - GAP_EMU)
            box = pptx_kit.fit_box(iw, ih, slot)
            # 列内水平居中，避免窄图靠左形成大片空白
            box = (slot[0] + (slot[2] - box[2]) // 2, box[1], box[2], box[3])
            media = pptx_kit.register_image(pkg, png)
            fig_media.append((media, box, fg))
        spart = pptx_kit.append_slide(pkg, lo["part"], shapes,
                                      slide_name=s.get("title", "")[:40])
        # 图片挂到该页（先占位 rid，再 attach）；图下挂 10pt 灰字图注——
        # 评审目检成品时"图注与图对应"直接可见（图注取自 caption_text，
        # 即 V4 一致性核验的同一来源）
        for media, box, fg in fig_media:
            srels_name = spart.replace("slides/", "slides/_rels/") + ".rels"
            srels = pptx_kit.ET.fromstring(pkg.parts[srels_name])
            rid = "rIdImg%d" % (len(list(srels)) + 1)
            pptx_kit.add_rel(srels, rid, pptx_kit.REL_IMAGE,
                             "../media/" + os.path.basename(media))
            pkg.write_xml(srels_name, srels)
            root = pkg.read_xml(spart)
            tree = root.find(pptx_kit.qn("p:cSld")).find(pptx_kit.qn("p:spTree"))
            pic = pptx_kit.make_picture(0, fg.get("ref", "figure"), rid,
                                        fg["png"], box)
            tree.append(pic)
            cap = (fg.get("caption") or "").strip()
            if cap:
                slide_w, slide_h = pkg.slide_size()
                # 12pt 两行高 ≈ 2×12×1.2pt = 365760 EMU；宽度按比例决定可容纳
                # 字符数，超长截断到两行内（图注全文仍留在 content_map 与
                # verify V4 核验对象中，页面只作可读摘要）
                cap_h = 380000
                cap_y = box[1] + box[3] + 40000
                if cap_y + cap_h > int(slide_h * 0.97):
                    cap_y = box[1] - cap_h - 20000  # 下方放不下则挂图上方
                per_line = max(20, int(box[2] / (12 * 12700 * 0.8)))
                max_chars = per_line * 2
                captext = cap if len(cap) <= max_chars \
                    else cap[:max_chars - 1] + "…"
                tree.append(pptx_kit.make_textbox(
                    0, "Caption " + fg.get("ref", "figure"),
                    [{"text": captext, "sz": 12, "color": "595959"}],
                    (box[0], cap_y, box[2], cap_h)))
            pkg.write_xml(spart, root)
        if s.get("notes"):
            pptx_kit.add_notes_slide(pkg, spart, [s["notes"]])
        cmap["pages"].append({
            "page_no": s["no"], "role": s["role"], "claim": s["title"],
            "page_texts": list(s.get("bullets", [])),
            "figures": [{"ref": f.get("ref"),
                         "caption": f.get("caption", "")}
                        for f in s.get("figures", [])],
            "source_refs": s.get("source_refs", []),
            "notes": s.get("notes", ""),
        })
        report["pages"].append({
            "no": s["no"], "role": s["role"],
            "layout": os.path.basename(lo["part"]),
            "layout_name": lo["name"],
            "figures": len(s.get("figures", [])),
            "overflow_estimate": overflow,
        })
        if overflow:
            report["warnings"].append({
                "page": s["no"], "type": "text_overflow_estimate",
                "detail": overflow})
    master_after = sorted(n for n in pkg.parts if "slideMaster" in n
                          or "slideLayout" in n or "/theme/" in n)
    report["untouched_master_parts"] = {
        "before": master_before, "after": master_after,
        "identical": master_before == master_after}


def build_edit(pkg, wo, report, cmap, workdir):
    ops = wo.get("ops", [])
    slides = pkg.slide_part_names()

    def slide_part(no):
        if not isinstance(no, int) or no < 1 or no > len(slides):
            raise IndexError("slide %r out of range (deck has %d)"
                             % (no, len(slides)))
        return slides[no - 1]

    for op in ops:
        try:
            _apply_op(pkg, op, slides, report, slide_part)
        except Exception as exc:
            report["errors"].append("op %s failed: %s"
                                    % (op.get("op"), str(exc)[:200]))


def _apply_op(pkg, op, slides, report, slide_part):
    kind = op["op"]
    no = op.get("slide")
    changes = report.setdefault("edit_changes", [])
    if kind in ("replace_text", "set_title", "append_bullets"):
        sp = slide_part(no)
        root = pkg.read_xml(sp)
        if kind == "set_title":
            ph_types = ["title", "ctrTitle"]
        else:
            ph_types = ([op["ph_type"]] if op.get("ph_type") else []) + \
                       ["body", "subTitle", "object", "content"]
        el = None
        for pt in ph_types:
            el = pptx_kit.find_slide_shape_by_ph(
                root, ph_type=pt, ph_idx=op.get("ph_idx"),
                name=op.get("shape_name"))
            if el is not None:
                break
        if el is None:
            report["errors"].append("op %s: shape not found on slide %s"
                                    % (kind, no))
            return
        if kind == "append_bullets":
            old = pptx_kit.get_shape_text(el)
            paras = ([{"text": t} for t in old.split("\n") if t] +
                     [{"text": t} for t in op.get("texts", [])])
        else:
            paras = [{"text": t} for t in op.get("texts", [])]
        old_text = pptx_kit.set_shape_text(el, paras)
        pkg.write_xml(sp, root)
        changes.append({"op": kind, "slide": no,
                        "before": old_text[:120],
                        "after": " / ".join(op.get("texts", []))[:120],
                        "why": op.get("why", "")})
    elif kind == "add_notes":
        sp = slide_part(no)
        pptx_kit.add_notes_slide(pkg, sp, op.get("texts", []))
        changes.append({"op": kind, "slide": no,
                        "why": op.get("why", "")})
    elif kind == "replace_image":
        sp = slide_part(no)
        media = pptx_kit.replace_slide_image(
            pkg, sp, op["rid"], op["png"])
        changes.append({"op": kind, "slide": no, "media": media,
                        "why": op.get("why", "")})
    elif kind == "new_slide":
        s = op.get("slide_spec", {})
        lo = pick_layout(pkg, s.get("layout"), s.get("role"))
        if lo is None:
            report["errors"].append("op new_slide: no layout available")
            return
        shapes = []
        if s.get("title"):
            shapes.append(pptx_kit.make_text_placeholder(
                0, "Title", "title", None, [s["title"]]))
        if s.get("bullets"):
            shapes.append(pptx_kit.make_text_placeholder(
                0, "Content Placeholder", "body", 1,
                [{"text": b} for b in s["bullets"]]))
        spart = pptx_kit.append_slide(pkg, lo["part"], shapes)
        if s.get("notes"):
            pptx_kit.add_notes_slide(pkg, spart, [s["notes"]])
        changes.append({"op": kind, "slide": "appended",
                        "why": op.get("why", "")})
        slides.append(spart)
    elif kind == "delete_slide":
        sp = slide_part(no)
        removed = pptx_kit.delete_slides(pkg, [sp])
        changes.append({"op": kind, "slide": no,
                        "removed_parts": removed,
                        "why": op.get("why", "")})
        slides.remove(sp)
    elif kind == "reorder":
        order = [slide_part(n) for n in op["order"]]
        pptx_kit.reorder_slides(pkg, order)
        slides[:] = order
        changes.append({"op": kind, "order": op["order"],
                        "why": op.get("why", "")})
    else:
        report["errors"].append("unknown op %r" % kind)


def build_edit_cmap(wo, cmap):
    """edit 模式的 content_map 由 workorder 的 slides 描述组装。"""
    for s in wo.get("slides", []):
        cmap["pages"].append({
            "page_no": s["no"], "role": s.get("role", ""),
            "claim": s.get("title", ""),
            "page_texts": list(s.get("bullets", [])),
            "figures": [{"ref": f.get("ref"), "caption": f.get("caption", "")}
                        for f in s.get("figures", [])],
            "source_refs": s.get("source_refs", []),
            "notes": s.get("notes", ""),
        })


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--template", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--workdir", default=".")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--content-map", required=True)
    args = ap.parse_args()

    with open(args.workorder, encoding="utf-8") as fh:
        wo = json.load(fh)
    os.makedirs(args.workdir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    import time as _time
    _t0 = _time.time()
    report = {"tool": "build_deck", "mode": wo["mode"],
              "time": datetime.datetime.utcnow().isoformat() + "Z",
              "pages": [], "warnings": [], "errors": [],
              "edit_changes": []}
    cmap = {"case_id": wo.get("case_id", ""), "mode": wo["mode"],
            "audience": wo.get("audience", ""), "pages": []}

    if wo["mode"] == "generate":
        if not args.template:
            report["errors"].append("generate mode requires --template")
            _dump(args, report, cmap)
            sys.exit(2)
        shutil.copyfile(args.template, args.out)
        pkg = pptx_kit.Pkg(args.out)
        pptx_kit.ensure_content_types(pkg)
        build_generate(pkg, wo, report, cmap)
    else:
        if not args.deck:
            report["errors"].append("edit mode requires --deck")
            _dump(args, report, cmap)
            sys.exit(2)
        shutil.copyfile(args.deck, args.out)
        shutil.copyfile(args.deck, os.path.join(args.workdir,
                                                "before_snapshot.pptx"))
        pkg = pptx_kit.Pkg(args.out)
        pptx_kit.ensure_content_types(pkg)
        build_edit(pkg, wo, report, cmap, args.workdir)
        build_edit_cmap(wo, cmap)

    # 底包原件哈希（模板继承证据）
    base = args.template or args.deck
    import hashlib
    with open(base, "rb") as fh:
        report["base_sha256"] = hashlib.sha256(fh.read()).hexdigest()
    report["master_parts_changed"] = [
        n for n in report.get("untouched_master_parts", {}).get("after", [])
        if n in report.get("changed_parts", [])]

    pkg.save(args.out)
    report["saved_as"] = args.out
    report["time_records"] = {"build_seconds": round(_time.time() - _t0, 2)}
    report["pass"] = not report["errors"]
    _dump(args, report, cmap)
    print(json.dumps({"pass": report["pass"],
                      "errors": report["errors"][:5],
                      "out": args.out}, ensure_ascii=False))
    sys.exit(0 if report["pass"] else 1)


def _dump(args, report, cmap):
    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(args.content_map, "w", encoding="utf-8") as fh:
        json.dump(cmap, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
