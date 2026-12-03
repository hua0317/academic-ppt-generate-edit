#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render_export.py — 导出渲染：PPTX -> PDF -> PNG 预览。

优先使用 office-renderer（soffice / libreoffice，headless）；
找不到渲染器时不伪造导出件：写异常、留 editable_source 交付 partial。
PNG 预览由 pdftoppm 从真实导出 PDF 生成（无 PDF 则 previews 为空）。
超时默认 240s（评测总预算 900s 的硬上限四分之一）。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time


def tool(name):
    """钉住工具路径优先（resources.yaml）：环境变量 PDFTOPPM 等指定。"""
    return os.environ.get(name.upper(), name)


def find_office():
    for env_key in ("PLAYGROUND_OFFICE_BIN", "SOFFICE_BIN",
                    "OFFICE_RENDERER", "SOFFICE"):
        v = os.environ.get(env_key)
        if v and os.path.exists(v):
            return v
    for exe in ("soffice", "libreoffice", "soffice.bin"):
        p = shutil.which(exe)
        if p:
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    report = {"tool": "render_export", "pptx": args.pptx,
              "pdf": None, "previews": [], "exceptions": []}

    office = find_office()
    if not office:
        report["exceptions"].append({
            "type": "office_renderer_missing",
            "detail": "soffice/libreoffice not found in PATH or env",
            "handling": "deliver editable pptx only; status degraded to partial"})
        with open(os.path.join(args.outdir, "render_report.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"ok": False, "reason": "office_renderer_missing"}))
        sys.exit(3)

    t0 = time.time()
    out_pdf = os.path.join(args.outdir, "presentation.pdf")
    try:
        proc = subprocess.run(
            [office, "--headless", "--convert-to", "pdf",
             "--outdir", args.outdir, args.pptx],
            capture_output=True, timeout=args.timeout)
        proc.stdout = proc.stdout.decode("utf-8", "replace")
        proc.stderr = proc.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        report["exceptions"].append({"type": "export_timeout",
                                     "detail": "soffice exceeded %ds" % args.timeout})
        _dump(args.outdir, report)
        print(json.dumps({"ok": False, "reason": "export_timeout"}))
        sys.exit(4)

    produced = os.path.splitext(os.path.basename(args.pptx))[0] + ".pdf"
    produced = os.path.join(args.outdir, produced)
    if proc.returncode != 0 or not os.path.exists(produced):
        report["exceptions"].append({
            "type": "export_failed",
            "detail": (proc.stderr or proc.stdout or "")[:500]})
        _dump(args.outdir, report)
        print(json.dumps({"ok": False, "reason": "export_failed"}))
        sys.exit(5)

    if produced != out_pdf:
        os.replace(produced, out_pdf)
    report["pdf"] = out_pdf
    report["export_seconds"] = round(time.time() - t0, 2)

    try:
        proc2 = subprocess.run(
            [tool("pdftoppm"), "-png", "-r", "110", out_pdf,
             os.path.join(args.outdir, "preview")],
            capture_output=True, timeout=180)
        report["previews"] = sorted(
            os.path.join(args.outdir, f) for f in os.listdir(args.outdir)
            if f.startswith("preview") and f.endswith(".png"))
    except Exception as exc:  # 预览失败不阻断 PDF 交付
        report["exceptions"].append({"type": "preview_failed",
                                     "detail": str(exc)[:300]})

    _dump(args.outdir, report)
    print(json.dumps({"ok": True, "pdf": out_pdf,
                      "previews": len(report["previews"])}))
    sys.exit(0)


def _dump(outdir, report):
    with open(os.path.join(outdir, "render_report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
