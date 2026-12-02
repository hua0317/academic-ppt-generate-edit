#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_workorder.py — slide-workorder 结构与约束校验（确定性）。

workorder（slide-workorder.json）是本 Skill 的页级施工单：
{
  "mode": "generate" | "edit",
  "slide_count": 10,                # 与 case 要求一致（强约束）
  "audience": "...", "language": "zh",
  "slides": [
    {
      "no": 1,
      "role": "title|context|question|method|evidence|result|discussion|limitations|conclusion|takeaway|ack",
      "layout": "Title Slide",       # 模板版式名（generate 模式必填）
      "title": "页级主张句（<=30字）",
      "bullets": ["要点<=20字", ...],   # <=5 条
      "figures": [{"ref": "Figure 3", "png": "/app/work/figs/figure3.png",
                    "slot": "content", "caption": "图注原文"}],
      "notes": "讲稿/备注：过渡+强调+备询证据，不与页面文字重复",
      "source_refs": [{"kind": "figure|table|section|data",
                        "ref": "Figure 3", "locator": "p.5",
                        "quote": "原文摘录（verify_evidence 逐字核验）"}]
    }, ...
  ]
}

校验项：
  S1 顶层字段齐全；S2 no 连续且数量 == slide_count；
  S3 每页 role 合法且全稿叙事角色覆盖（title/背景或问题/方法或证据/结论至少各一）；
  S4 title <=30 字、bullets <=5 条且每条 <=20 字（生成模式硬约束）；
  S5 source_refs 非空且 quote 非空（证据映射不可缺席）；
  S6 figures[].png 文件存在；S7 notes 非空且长度 >=30 字；
  S8 edit 模式另查 ops 合法。
输出 validation.json：逐项 pass/fail + 可机读错误列表。
"""

import argparse
import json
import os
import sys

VALID_ROLES = {"title", "context", "question", "method", "evidence",
               "result", "discussion", "limitations", "conclusion",
               "takeaway", "ack"}
REQUIRED_ROLE_GROUPS = {
    "title": {"title"},
    "context_or_question": {"context", "question"},
    "method_or_evidence": {"method", "evidence"},
    "conclusion": {"conclusion", "takeaway"},
}


def validate(wo, base_dir=""):
    errors = []
    checks = []

    def add(cid, desc, ok, detail=""):
        checks.append({"id": cid, "desc": desc, "pass": bool(ok),
                       "detail": detail})

    # S1 顶层字段
    for f in ("mode", "slide_count", "slides"):
        if f not in wo:
            errors.append("missing top field: %s" % f)
    add("S1", "顶层字段 mode/slide_count/slides 齐全",
        all(f in wo for f in ("mode", "slide_count", "slides")))
    if errors:
        return {"pass": False, "checks": checks, "errors": errors}
    mode = wo["mode"]
    add("S1b", "mode 合法", mode in ("generate", "edit"))

    slides = wo["slides"]
    # S2 页数
    nos = [s.get("no") for s in slides]
    add("S2", "slide no 从 1 连续编号", nos == list(range(1, len(slides) + 1)),
        "nos=%s" % nos)
    add("S2b", "页数 == slide_count（%s）" % wo["slide_count"],
        len(slides) == int(wo["slide_count"]),
        "actual=%d" % len(slides))

    # S3 角色
    roles = set()
    for s in slides:
        r = s.get("role")
        if r not in VALID_ROLES:
            errors.append("slide %s: invalid role %r" % (s.get("no"), r))
        else:
            roles.add(r)
    add("S3", "role 全部合法", not any("invalid role" in e for e in errors))
    for gname, gset in REQUIRED_ROLE_GROUPS.items():
        covered = bool(roles & gset)
        if mode == "edit" and not covered:
            # edit 模式：起始稿结构由任务给定，角色覆盖仅作提示不判失败
            add("S3-%s" % gname, "叙事角色覆盖（edit 模式提示）：%s" % gname,
                True, "advisory: roles=%s" % sorted(roles))
        else:
            add("S3-%s" % gname, "叙事角色覆盖：%s" % gname,
                covered, "roles=%s" % sorted(roles))

    # S4 信息密度
    dense_err = []
    for s in slides:
        t = s.get("title", "")
        if len(t) > 30:
            dense_err.append("slide %s title %d chars" % (s.get("no"), len(t)))
        bl = s.get("bullets", [])
        if len(bl) > 5:
            dense_err.append("slide %s bullets %d" % (s.get("no"), len(bl)))
        for b in bl:
            if len(b) > 20:
                dense_err.append("slide %s bullet %d chars" % (s.get("no"), len(b)))
    add("S4", "信息密度：标题<=30字、要点<=5条且<=20字", not dense_err,
        "; ".join(dense_err[:6]))

    # S5 证据映射
    ev_err = []
    for s in slides:
        refs = s.get("source_refs") or []
        if not refs:
            ev_err.append("slide %s: no source_refs" % s.get("no"))
        for r in refs:
            if not r.get("quote"):
                ev_err.append("slide %s: empty quote (%s)"
                              % (s.get("no"), r.get("ref")))
    add("S5", "每页 source_refs 非空且 quote 原文摘录非空", not ev_err,
        "; ".join(ev_err[:6]))

    # S6 图文件
    fig_err = []
    fig_count = 0
    for s in slides:
        for fg in s.get("figures", []):
            fig_count += 1
            p = fg.get("png", "")
            full = p if os.path.isabs(p) else os.path.join(base_dir, p)
            if not p or not os.path.exists(full):
                fig_err.append("slide %s: missing figure png %s"
                               % (s.get("no"), p))
            if not fg.get("ref"):
                fig_err.append("slide %s: figure missing ref" % s.get("no"))
    add("S6", "figures[].png 存在且带论文编号 ref", not fig_err,
        "; ".join(fig_err[:6]))

    # S7 备注
    n_err = []
    for s in slides:
        n = s.get("notes", "")
        if len(n) < 30:
            n_err.append("slide %s notes too short (%d)" % (s.get("no"), len(n)))
        page_text = (s.get("title", "") + "".join(s.get("bullets", [])))
        if n and n.strip() == page_text.strip():
            n_err.append("slide %s notes duplicates page text" % s.get("no"))
    add("S7", "每页讲稿备注 >=30 字且不重复页面文字", not n_err,
        "; ".join(n_err[:6]))

    # S8 edit 模式
    if mode == "edit":
        op_err = []
        allowed = {"replace_text", "replace_image", "add_notes", "new_slide",
                   "delete_slide", "reorder", "append_bullets", "set_title"}
        needs_slide = {"replace_text", "replace_image", "add_notes",
                       "delete_slide", "set_title", "append_bullets"}
        for op in wo.get("ops", []):
            if op.get("op") not in allowed:
                op_err.append("unknown op %r" % op.get("op"))
            if op.get("op") in needs_slide and "slide" not in op:
                op_err.append("op %s missing slide" % op.get("op"))
            if op.get("op") == "new_slide" and "slide_spec" not in op:
                op_err.append("new_slide missing slide_spec")
        add("S8", "edit 模式 ops 合法", not op_err, "; ".join(op_err[:6]))

    errors += dense_err + ev_err + fig_err + n_err
    return {"pass": not errors and all(c["pass"] for c in checks),
            "checks": checks, "errors": errors,
            "summary": {"slides": len(slides), "figures": fig_count,
                        "mode": mode,
                        "slide_count_required": wo["slide_count"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-dir", default="")
    args = ap.parse_args()
    with open(args.workorder, encoding="utf-8") as fh:
        wo = json.load(fh)
    result = validate(wo, args.base_dir or os.path.dirname(
        os.path.abspath(args.workorder)))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"pass": result["pass"], "errors": result["errors"][:10],
                      "written": args.out}, ensure_ascii=False))
    sys.exit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
