#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_result.py — 组装 /app/output/result.json（output_contract 全字段）。

result.json 必含 case.json 的 output_contract 列出的全部字段 + case_id：
  case_id / status / editable_source / export_artifact / content_map /
  compliance_checks / exceptions
另附（契约允许的超集）：plan、sources、uncertainty、change_records、
render_report、time_records。

status 取值（诚实五值，映射题面"成功、部分完成、无法判断、拒答"）：
  success  全部核验通过；
  partial  有交付但存在未消解的异常/核验失败；
  failed   无可交付件；
  undetermined 输入无法判定；refused 明确拒绝（材料不足且不可补）。
"""

import argparse
import datetime
import json
import os
import sys

STATUS_ORDER = ["success", "partial", "failed", "undetermined", "refused"]


def load_json(path, default=None):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True, help="/input/case.json")
    ap.add_argument("--pptx", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--content-map", default=None)
    ap.add_argument("--workorder-validation", default=None)
    ap.add_argument("--evidence-report", default=None)
    ap.add_argument("--build-report", default=None)
    ap.add_argument("--render-check", default=None)
    ap.add_argument("--render-report", default=None)
    ap.add_argument("--plan", default=None, help="plan.json 路径")
    ap.add_argument("--changes", default=None, help="changes.md 路径")
    ap.add_argument("--run-log", default=None, help="run_log.md 路径")
    ap.add_argument("--deck-diff", default=None, help="deck_diff.json 路径")
    ap.add_argument("--visual-probe", dest="visual_probe", default=None,
                    help="visual_probe.json 路径")
    ap.add_argument("--extra-exceptions", default="[]")
    ap.add_argument("--status", default=None,
                    help="显式指定；缺省时按核验结果推导")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.case, encoding="utf-8") as fh:
        case = json.load(fh)
    case_id = case.get("case_id", case.get("id", ""))
    contract = case.get("output_contract") or []

    val = load_json(args.workorder_validation, {}) or {}
    ev = load_json(args.evidence_report, {}) or {}
    br = load_json(args.build_report, {}) or {}
    rc = load_json(args.render_check, {}) or {}
    rr = load_json(args.render_report, {}) or {}
    vp = load_json(args.visual_probe, {}) or {}

    compliance = []
    def add(cid, desc, ok, detail=""):
        compliance.append({"id": cid, "desc": desc, "pass": bool(ok),
                           "detail": detail})

    add("C1", "workorder 结构与约束校验", val.get("pass", False),
        "; ".join((val.get("errors") or [])[:5]))
    add("C2", "证据映射逐字核验（quote 原文一致）",
        ev.get("pass", False),
        "%s/%s quotes verbatim, %d warnings" % (
            ev.get("quotes_verbatim", "?"), ev.get("quotes_total", "?"),
            len(ev.get("warnings", []))))
    add("C3", "构建无错误（build_deck）", not br.get("errors"),
        "; ".join((br.get("errors") or [])[:5]))
    add("C4", "模板继承：母版/版式/主题部件未改动",
        br.get("untouched_master_parts", {}).get("identical", False),
        "changed_master_parts=%s" % br.get("master_parts_changed"))
    add("C5", "导出 PDF 存在且页数一致", rc.get("summary", {}).get(
        "slides") is not None and rc.get("pass", False),
        "pdf_pages=%s" % rc.get("summary", {}).get("pdf_pages"))
    add("C6", "字体嵌入与文字边界", rc.get("pass", False),
        "; ".join("%s:%s" % (c["id"], c["detail"]) for c in
                  (rc.get("checks") or []) if not c["pass"]))
    overflow_warn = [w for w in (br.get("warnings") or [])
                     if w.get("type") == "text_overflow_estimate"]
    add("C7", "文本溢出估算无告警", not overflow_warn,
        "%d pages estimated overflow" % len(overflow_warn))
    # C8：页面视觉代理核验（无需渲染器；出界/墨迹重叠/字号/标题在位）。
    # 渲染前即可判定，是评审目检的第一道本地闸门。
    if vp:
        vps = vp.get("summary", {})
        add("C8", "页面视觉核验（无渲染器代理判据）", vps.get("pass", False),
            "hard=%s warnings=%s" % (vps.get("hard_issues"),
                                     vps.get("warnings")))

    exceptions = []
    for src_report in (br, rr):
        for e in src_report.get("exceptions", []) or []:
            exceptions.append(e)
    exceptions += json.loads(args.extra_exceptions)

    pptx_ok = bool(args.pptx and os.path.exists(args.pptx))
    pdf_ok = bool(args.pdf and os.path.exists(args.pdf))

    if args.status:
        status = args.status
    elif not pptx_ok:
        status = "failed"
    elif not all(c["pass"] for c in compliance) or exceptions or not pdf_ok:
        status = "partial"
    else:
        status = "success"

    plan = load_json(args.plan, None)
    changes_md = None
    if args.changes and os.path.exists(args.changes):
        with open(args.changes, encoding="utf-8") as fh:
            changes_md = fh.read()
    run_log_md = None
    if args.run_log and os.path.exists(args.run_log):
        with open(args.run_log, encoding="utf-8") as fh:
            run_log_md = fh.read()
    deck_diff = load_json(args.deck_diff, None)

    result = {
        "case_id": case_id,
        "status": status,
        "editable_source": args.pptx if pptx_ok else None,
        "export_artifact": args.pdf if pdf_ok else None,
        "content_map": args.content_map if args.content_map else None,
        "compliance_checks": compliance,
        "exceptions": exceptions,
        "plan": plan,
        "sources": {
            "base_deck_sha256": br.get("base_sha256"),
            "workorder": br.get("workorder_path"),
            "paper_text": case.get("paper_text_path"),
        },
        "uncertainty": {
            "figure_crops": [
                {"label": f.get("label"), "uncertainty": f.get("uncertainty")}
                for f in (case.get("figure_index", {}) or {}).get("figures", [])
                if f.get("uncertainty")],
            "evidence_warnings": ev.get("warnings", []),
            "render": [e for e in exceptions
                       if e.get("type", "").startswith(("office", "export",
                                                        "preview"))],
        },
        "change_records": {
            "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
            "edit_changes": br.get("edit_changes", []),
            "changes_md": changes_md,
            "deck_diff": args.deck_diff if deck_diff else None,
            "deck_diff_summary": (deck_diff or {}).get("summary"),
        },
        "run_log": {"path": args.run_log if run_log_md else None,
                    "content": run_log_md},
        "visual_probe": args.visual_probe if vp else None,
        "time_records": br.get("time_records", {}),
        "render_report": args.render_check,
        "output_contract_satisfied": {
            f: f in ("case_id", "status", "editable_source", "export_artifact",
                     "content_map", "compliance_checks", "exceptions")
            for f in contract
        } if contract else "no output_contract field list in case.json",
    }
    # output_contract 契约字段必须全部存在（即使值为 null）
    for f in contract:
        if f not in result:
            result[f] = None

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"status": status, "compliance_pass":
                      sum(1 for c in compliance if c["pass"]),
                      "compliance_total": len(compliance),
                      "exceptions": len(exceptions)}, ensure_ascii=False))
    sys.exit(0 if status in ("success", "partial") else 1)


if __name__ == "__main__":
    main()
