#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diff_decks.py — 两份 pptx 的逐页 diff（文本与图片部件级）。

用法：
  python diff_decks.py --before work/before_snapshot.pptx \
      --after output/presentation.pptx --out output/deck_diff.json

输出 diff.json：
  summary: 页数变化、改动页数、新增页、删除页
  pages[]: 每页 before/after 文本（标题、要点、备注）、文本 diff 行、
           图片部件增删（media 文件名与字节哈希）
供 changes.md 与 result.json.change_records 引用——评审可按页复核
"哪一页改了什么"，无需打开两份 pptx 逐页比对。
"""

import argparse
import datetime
import difflib
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_kit  # noqa: E402

REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _slide_rels(pkg, part):
    """读 slide 的 rels；返回 [(rid, type, target)]，无 rels 则空表。"""
    name = part.replace("slides/", "slides/_rels/") + ".rels"
    if not pkg.has(name):
        return []
    root = pptx_kit.ET.fromstring(pkg.parts[name])
    return [(r.get("Id"), r.get("Type", ""), r.get("Target", ""))
            for r in root if r.tag == "{%s}Relationship" % REL_NS]


def _text_of(root, ph_types):
    for pt in ph_types:
        el = pptx_kit.find_slide_shape_by_ph(root, ph_type=pt)
        if el is not None:
            return pptx_kit.get_shape_text(el)
    return ""


def _media_path(part, target):
    return os.path.normpath(
        os.path.join(os.path.dirname(part), target)).replace("\\", "/")


def page_record(pkg, part):
    root = pkg.read_xml(part)
    rels = _slide_rels(pkg, part)
    images = []
    notes = ""
    for rid, rtype, target in rels:
        if rtype.endswith("/image"):
            data = pkg.parts.get(_media_path(part, target))
            images.append({
                "target": os.path.basename(target),
                "sha1": hashlib.sha1(data).hexdigest()[:12]
                if data else None,
            })
        elif rtype.endswith("/notesSlide"):
            npart = _media_path(part, target)
            if pkg.has(npart):
                nroot = pkg.read_xml(npart)
                notes = _text_of(nroot, ["body", "notes"])
    return {
        "title": _text_of(root, ["title", "ctrTitle"]),
        "body": _text_of(root, ["body", "subTitle", "object", "content"]),
        "notes": notes, "images": images,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    bp = pptx_kit.Pkg(args.before)
    apkg = pptx_kit.Pkg(args.after)
    bslides = bp.slide_part_names()
    aslides = apkg.slide_part_names()

    pages = []
    changed = 0
    for i, apart in enumerate(aslides):
        arec = page_record(apkg, apart)
        if i >= len(bslides):
            pages.append({"page_no": i + 1, "change": "added",
                          "after": arec})
            changed += 1
            continue
        brec = page_record(bp, bslides[i])
        diffs = []
        for key in ("title", "body", "notes"):
            if brec[key] != arec[key]:
                d = list(difflib.unified_diff(
                    brec[key].splitlines(), arec[key].splitlines(),
                    lineterm="", n=1))
                diffs.append({"field": key, "unified_diff": d[:40]})
        bimg = {im["sha1"] for im in brec["images"]}
        aimg = {im["sha1"] for im in arec["images"]}
        img_diff = {"added": [im["target"] for im in arec["images"]
                              if im["sha1"] not in bimg],
                    "removed": [im["target"] for im in brec["images"]
                                if im["sha1"] not in aimg]}
        if diffs or img_diff["added"] or img_diff["removed"]:
            changed += 1
            pages.append({"page_no": i + 1, "change": "modified",
                          "text_diffs": diffs, "image_diff": img_diff})
        else:
            pages.append({"page_no": i + 1, "change": "unchanged"})
    for j in range(len(aslides), len(bslides)):
        pages.append({"page_no": j + 1, "change": "deleted",
                      "before": page_record(bp, bslides[j])})
        changed += 1

    result = {
        "tool": "diff_decks",
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "before": args.before, "after": args.after,
        "summary": {
            "before_pages": len(bslides), "after_pages": len(aslides),
            "changed_pages": changed,
            "unchanged_pages": sum(1 for p in pages
                                   if p["change"] == "unchanged"),
        },
        "pages": pages,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"changed_pages": changed, "written": args.out},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
