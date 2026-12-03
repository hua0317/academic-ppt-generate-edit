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
    """归一化：折叠空白、去行尾连字符断词、小写比较。

    PDF 抽取常见把 "publicly-available" 断成 "publicly-\navailable"，
    折叠空白后成 "publicly- available"；两侧同规则归一，避免逐字核验
    把原文引用误判为不匹配。仅折叠"字母-空格+字母"（真断词形态），
    不动 "AI - a method" 这类带空格的合法破折号。
    """
    t = text.replace("\u3000", " ")
    t = re.sub(r"([A-Za-z])-\s+([A-Za-z])", r"\1\2", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()


def numbers(text):
    return NUM_RE.findall(text)


def flat(text):
    """扁平化：去空白与连字符。用于容忍 PDF 抽取排版痕迹（小型大写字母
    被抽成 "G ROBID"、行尾断词 "publicly-\navailable"），使逐字核验不被
    排版噪音误判；数字与字母序列仍须全部按序出现，防编造能力不变。"""
    return re.sub(r"[\s\-\u00ad]+", "", norm(text))


def verify(source_text, content_map, figure_index=None, column_text=None):
    """column_text：按栏序导出的文本（pdf_text.py 产物）。给出时用于
    识别"跨栏拼接嫌疑"——quote 只在朴素抽取文本命中、在栏序文本不命中，
    说明它可能把左栏句尾与右栏句头当成了一段原文（假相邻）。判 warning
    而非 fail：栏序切分本身可能截断真句，不能因此阻塞交付。"""
    src_n = norm(source_text)
    src_f = flat(source_text)
    col_f = flat(column_text) if column_text else None
    # 覆盖率护栏：栏序分段 imperfect（长句可能被段落间隔切断）。仅当
    # 栏序文本覆盖朴素文本 ≥90% 内容时才启用"跨栏拼接嫌疑"判定，
    # 且只判较长 quote（<50 字符的短语拼接不出假句，判它只产生噪音）。
    col_reliable = False
    if col_f and src_f:
        col_reliable = len(col_f) >= 0.90 * len(src_f)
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
            mode = ""
            ok = bool(qn_) and qn_ in src_n
            if not ok and qn_:
                ok = flat(quote) in src_f
                mode = "hyphen_spacing_normalized" if ok else ""
            ref_results.append({"ref": r.get("ref"), "kind": r.get("kind"),
                                "quote_len": len(quote), "verbatim_match": ok,
                                "match_mode": mode or "exact"})
            if not ok:
                failures.append({"page": pid, "ref": r.get("ref"),
                                 "type": "quote_not_verbatim",
                                 "quote_head": quote[:80]})
            elif col_reliable and len(qn_) >= 40 and flat(quote) not in col_f:
                warnings.append({"page": pid, "ref": r.get("ref"),
                                 "type": "quote_across_columns_suspect",
                                 "quote_head": quote[:80],
                                 "detail": "仅朴素抽取命中、栏序文本不命中"})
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
        # V4 图注一致性：页面 figures[].caption 必须与 figure_index 中同编号
        # caption_text 一致（防张冠李戴——图 3 的图注配到图 4 的裁图）。
        if figure_index:
            idx_by_label = {f["label"]: f for f in
                            figure_index.get("figures", [])}
            for fg in page.get("figures", []):
                ref = fg.get("ref")
                cap = norm(fg.get("caption", ""))
                src = idx_by_label.get(ref)
                if src is None:
                    failures.append({"page": pid, "ref": ref,
                                     "type": "figure_not_in_index"})
                    continue
                if cap and cap != norm(src.get("caption_text", "")):
                    failures.append({"page": pid, "ref": ref,
                                     "type": "caption_mismatch",
                                     "page_caption": fg.get("caption", "")[:80],
                                     "index_caption":
                                         src.get("caption_text", "")[:80]})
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
    ap.add_argument("--figure-index", dest="figure_index", default=None,
                    help="pdf_figures 产物；给出时核验图注一致性（V4）")
    ap.add_argument("--column-text", dest="column_text", default=None,
                    help="pdf_text.py 栏序文本；给出时标注跨栏拼接嫌疑（warning）")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(args.source_text, encoding="utf-8", errors="replace") as fh:
        src = fh.read()
    with open(args.content_map, encoding="utf-8") as fh:
        cmap = json.load(fh)
    figidx = None
    if args.figure_index and os.path.exists(args.figure_index):
        with open(args.figure_index, encoding="utf-8") as fh:
            figidx = json.load(fh)
    coltxt = None
    if args.column_text and os.path.exists(args.column_text):
        with open(args.column_text, encoding="utf-8", errors="replace") as fh:
            coltxt = fh.read()
    report = verify(src, cmap, figidx, coltxt)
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
