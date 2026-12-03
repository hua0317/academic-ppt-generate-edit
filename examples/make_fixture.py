#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_fixture.py — 合成自测夹具（非正式案例）：论文 PDF + 模板 + 起始稿。

只依赖：matplotlib（scientific-python）、pdftotext、本技能自带脚本
（make_bare_template.py 与 build_deck.py 合成模板/起始稿，无需 python-pptx）。

用法：python make_fixture.py --outdir /tmp/ppt-skill-fixture
产物：
  paper.pdf / paper.txt（合成两页论文，含 Figure 1/2、Table 1）
  target-template.pptx（bare 最小模板）
  starting-deck.pptx（由 generate 模式从 bare 模板构建的 2 页旧稿）
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, os.pardir, "scripts")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
    except ImportError:
        print("SKIP: matplotlib unavailable; cannot build fixture PDF")
        sys.exit(3)

    pdf_path = os.path.join(args.outdir, "paper.pdf")
    with PdfPages(pdf_path) as pdf:
        fig = plt.figure(figsize=(8.5, 11))
        fig.text(0.5, 0.95, "Synthetic Study on Soil Moisture Retrieval",
                 ha="center", fontsize=14)
        fig.text(0.1, 0.88, "Abstract. We propose GADF-Swin, a hybrid model. "
                 "It reaches an R2 of 0.847 and RMSE of 0.031 m3/m3 on the "
                 "ISMN benchmark, a 12.4% improvement over the LSTM baseline "
                 "(R2 = 0.754).", fontsize=9, wrap=True)
        ax = fig.add_axes([0.15, 0.45, 0.7, 0.35])
        ax.plot([0, 1, 2, 3], [0.62, 0.71, 0.79, 0.847], marker="o")
        ax.plot([0, 1, 2, 3], [0.58, 0.64, 0.70, 0.754], marker="s")
        ax.set_xlabel("Training epochs (x10)")
        ax.set_ylabel("R2")
        fig.text(0.5, 0.40, "Figure 1. Validation R2 across training epochs "
                 "for GADF-Swin and the LSTM baseline on the ISMN benchmark.",
                 ha="center", fontsize=9)
        fig.text(0.1, 0.30, "1. Introduction. Soil moisture monitoring at "
                 "scale remains a challenge for watershed management.",
                 fontsize=9, wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        fig = plt.figure(figsize=(8.5, 11))
        ax = fig.add_axes([0.15, 0.62, 0.7, 0.28])
        ax.bar(["LSTM", "GRU", "Transformer", "GADF-Swin"],
               [0.754, 0.771, 0.802, 0.847])
        ax.set_ylabel("Test R2")
        fig.text(0.5, 0.57, "Figure 2. Test R2 of four models on the "
                 "held-out continental split.", ha="center", fontsize=9)
        fig.text(0.1, 0.45, "Table 1. Model comparison. GADF-Swin: R2 0.847, "
                 "RMSE 0.031 m3/m3, parameters 1.2M.", fontsize=9)
        fig.text(0.1, 0.35, "2. Methods. The gated attention depthwise fusion "
                 "(GADF) module combines SWIR and NIR bands before a Swin "
                 "Transformer encoder with 8 heads and a window size of 8.",
                 fontsize=9, wrap=True)
        fig.text(0.1, 0.15, "3. Results and discussion. The ablation shows "
                 "the fusion module contributes +0.039 R2; the largest gains "
                 "appear in arid regions (>40% coverage).",
                 fontsize=9, wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

    # 扫描件样式夹具：纯图片页 PDF（无文本层），验证 no_text_layer 退出码
    scanned_path = os.path.join(args.outdir, "scanned.pdf")
    with PdfPages(scanned_path) as pdf:
        fig = plt.figure(figsize=(8, 6))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.imshow([[i * j % 255 for i in range(200)]
                   for j in range(150)], cmap="gray")
        ax.axis("off")
        pdf.savefig(fig)
        plt.close(fig)
    # 损坏 PDF 夹具
    with open(os.path.join(args.outdir, "corrupt.pdf"), "wb") as fh:
        fh.write(b"not a pdf at all " * 16)

    subprocess.run(["pdftotext", "-layout", pdf_path,
                    os.path.join(args.outdir, "paper.txt")], check=True)
    subprocess.run([sys.executable,
                    os.path.join(SCRIPTS, "make_bare_template.py"),
                    os.path.join(args.outdir, "target-template.pptx")],
                   check=True)
    # 起始稿：generate 模式在 bare 模板上的 2 页旧稿
    old_wo = {
        "case_id": "DEMO-OLD", "mode": "generate", "slide_count": 2,
        "slides": [
            {"no": 1, "role": "title", "title": "旧标题：项目周报",
             "bullets": ["第一条旧要点"],
             "source_refs": [{"kind": "section", "ref": "Title", "locator": "p.1",
                              "quote": "Synthetic Study on Soil Moisture Retrieval"}],
             "notes": "旧稿备注：周报开场语，需在编辑模式中被替换。"},
            {"no": 2, "role": "result", "title": "实验结果（待更新）",
             "bullets": ["旧结果 12.5%（占位，需替换为论文数值）"],
             "source_refs": [{"kind": "section", "ref": "Abstract", "locator": "p.1",
                              "quote": "It reaches an R2 of 0.847"}],
             "notes": "旧稿备注：占位数字无来源，编辑时按摘要数值替换。"},
        ],
    }
    import json
    wo_path = os.path.join(args.outdir, "old-workorder.json")
    with open(wo_path, "w", encoding="utf-8") as fh:
        json.dump(old_wo, fh, ensure_ascii=False)
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "build_deck.py"),
                    "--workorder", wo_path,
                    "--template", os.path.join(args.outdir, "target-template.pptx"),
                    "--workdir", os.path.join(args.outdir, "w"),
                    "--out", os.path.join(args.outdir, "starting-deck.pptx"),
                    "--report", os.path.join(args.outdir, "w", "old_report.json"),
                    "--content-map", os.path.join(args.outdir, "w", "old_cmap.json")],
                   check=True)
    print("fixture ready:", args.outdir)


if __name__ == "__main__":
    main()
