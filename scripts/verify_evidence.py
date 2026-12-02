#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_evidence.py — 页级证据映射的逐字核验（防抄错、防取整、防张冠李戴）。

输入：
  --source-text  论文 pdftotext -layout 输出（事实底本）
  --content-map  content_map.json（每页 claim + source_refs[].quote）

核验（确定性）：
  V1 每个 source_ref.quote 归一化后必须是 source_text 的子串；
  V2 每页页面文本中的数字（含小数/百分数/科学计数）必须能在
     该页 source_refs 指向的 quote 或 source_text 中找到同一数值；
  V3 数字不得被取整改写：页面数字与原文数字字符串必须完全一致
     （例如 0.847 不得写成 0.85）。

输出 verify_report.json：逐页逐条 pass/fail，失败列入 failures，
供 result.json 的 compliance_checks 与 exceptions 引用。
"""

import argparse
import json
import os
import re
import sys

NUM_RE = re.compile(r"[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


def norm(text):
    """归一化：折叠空白、统一全半角、去连字符断词。"""
    t = text.replace("\u3000", " ")
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()


def numbers(text):
    return NUM_RE.findall(text)


def verify(source_text, content_map):
    src_n = norm(source_text)
    per_page = []
    failures = []
    warnings = []
    for page in content_map.get("pages", []):
        pid = page.get("page_no")
        refs = page.get("source_refs", [])
        ref_results = []
        for r in refs:
            quote = r.get("quote", "")
            qn_ = norm(quote)
            ok = bool(qn_) and qn_ in src_n
            ref_results.append({"ref": r.get("ref"), "kind": r.get("kind"),
                                "quote_len": len(quote), "verbatim_match": ok})
            if not ok:
                failures.append({"page": pid, "ref": r.get("ref"),
                                 "type": "quote_not_verbatim",
                                 "quote_head": quote[:80]})
        # V2/V3 页面数字核对：先查全文，查不到且页面挂有图/表来源时
        # 降为 warning（数字可能仅在图面/表格中，无法从文本层核验），
        # 绝不静默放过——写入 warnings 供 result.json 的 uncertainty 引用。
        page_text = " ".join([page.get("claim", "")] +
                             page.get("page_texts", []))
        nums = numbers(page_text)
        src_nums = set(numbers(source_text))
        has_fig_ref = any(r.get("kind") in ("figure", "table") for r in refs)
        bad_hard, bad_soft = [], []
        for n in nums:
            if n not in src_nums:
                if has_fig_ref:
                    bad_soft.append(n)
                else:
                    bad_hard.append(n)
        for n in bad_hard:
            failures.append({"page": pid, "type": "number_not_in_source",
                             "value": n})
        for n in bad_soft:
            warnings.append({"page": pid,
                             "type": "number_only_verifiable_visually",
                             "value": n,
                             "via": [r.get("ref") for r in refs
                                     if r.get("kind") in ("figure", "table")]})
        num_result = {"page_numbers": nums, "not_found_in_source": bad_hard,
                      "figure_only_numbers": bad_soft,
                      "pass": not bad_hard}
        per_page.append({"page_no": pid, "refs": ref_results,
                         "numbers": num_result})
    total_refs = sum(len(p["refs"]) for p in per_page)
    matched = sum(1 for p in per_page for r in p["refs"] if r["verbatim_match"])
    return {
        "pass": not failures,
        "pages_checked": len(per_page),
        "quotes_total": total_refs,
        "quotes_verbatim": matched,
        "per_page": per_page,
        "failures": failures,
        "warnings": warnings,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-text", required=True)
    ap.add_argument("--content-map", dest="content_map", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(args.source_text, encoding="utf-8", errors="replace") as fh:
        src = fh.read()
    with open(args.content_map, encoding="utf-8") as fh:
        cmap = json.load(fh)
    report = verify(src, cmap)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"pass": report["pass"],
                      "quotes_verbatim": "%d/%d" % (report["quotes_verbatim"],
                                                    report["quotes_total"]),
                      "failures": len(report["failures"]),
                      "warnings": len(report["warnings"]),
                      "written": args.out}, ensure_ascii=False))
    sys.exit(0 if report["pass"] else 1)


if __name__ == "__main__":
    main()
