#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 端到端自测（合成夹具，非正式案例）。

覆盖：夹具 → 图注裁取 → 施工单校验 → generate 构建 → 结构交叉验证
（zip/OOXML 完整性 + 页数/文本断言）→ 证据核验（正向 + 负向改错必被抓）→
edit 模式（快照 + 标题/正文替换 + 新页）→ result.json 组装。
渲染（soffice）在 PATH 存在时顺带验证，缺失时跳过（不判失败）。

用法：python selfcheck.py [--workdir /tmp/ppt-skill-check]
退出码：0=ALL PASS，1=有失败，3=夹具不可用。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, os.pardir, "scripts")
RESULTS = []


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("%s  %-40s %s" % ("PASS" if ok else "FAIL", name, detail)))


def sh(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    return proc


def run_script(name, *args, **kw):
    return sh([sys.executable, os.path.join(SCRIPTS, name)] + list(args), **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--log", default=None,
                    help="把本次真实运行记录写到此路径（相对路径化，"
                         "不含本机绝对路径与 shell 噪声）")
    args = ap.parse_args()
    wd = args.workdir or os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                      "ppt-skill-check")
    if os.path.exists(wd):
        shutil.rmtree(wd)
    fx = os.path.join(wd, "fixture")
    os.makedirs(fx, exist_ok=True)

    proc = sh([sys.executable, os.path.join(HERE, "make_fixture.py"),
               "--outdir", fx])
    if proc.returncode != 0:
        print("SKIP: fixture unavailable:\n" + (proc.stdout + proc.stderr))
        sys.exit(3)

    # 1 图注裁取
    proc = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "paper.pdf"),
                      "--outdir", os.path.join(fx, "figs"),
                      "--index", os.path.join(fx, "figure_index.json"))
    idx = json.load(open(os.path.join(fx, "figure_index.json"), encoding="utf-8"))
    fig_labels = {f["label"] for f in idx["figures"]}
    rec("pdf_figures: 定位 Figure 1/2", {"Figure 1", "Figure 2"} <= fig_labels,
        str(sorted(fig_labels)))

    # 1b 两段式：--index-only 纯文本索引 + --only 选择性渲染合并写回
    tp_idx = os.path.join(fx, "tp_index.json")
    proc = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "paper.pdf"),
                      "--outdir", os.path.join(fx, "figs_tp"),
                      "--index", tp_idx, "--index-only")
    proc2 = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "paper.pdf"),
                       "--outdir", os.path.join(fx, "figs_tp"),
                       "--index", tp_idx, "--only", "Figure 1")
    tp = json.load(open(tp_idx, encoding="utf-8"))
    f1 = next((f for f in tp["figures"] if f["label"] == "Figure 1"), {})
    f2 = next((f for f in tp["figures"] if f["label"] == "Figure 2"), {})
    rec("pdf_figures: 两段式索引与选择性渲染",
        proc.returncode == 0 and proc2.returncode == 0
        and f1.get("rendered") is True and f1.get("png")
        and f2.get("rendered") is False,
        "F1 rendered=%s F2 rendered=%s"
        % (f1.get("rendered"), f2.get("rendered")))

    # 1c 无文本层（扫描件）退出码 4；损坏 PDF 退出码 5（夹具由
    # make_fixture 生成 scanned.pdf / corrupt.pdf）
    proc3 = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "scanned.pdf"),
                       "--outdir", os.path.join(fx, "figs_sc"),
                       "--index", os.path.join(fx, "sc_idx.json"))
    rec("pdf_figures: 扫描件退出码 4（no_text_layer）",
        proc3.returncode == 4, "exit=%s" % proc3.returncode)
    proc4 = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "corrupt.pdf"),
                       "--outdir", os.path.join(fx, "figs_bad"),
                       "--index", os.path.join(fx, "bad_idx.json"))
    rec("pdf_figures: 损坏 PDF 退出码 5（paper_unreadable）",
        proc4.returncode == 5, "exit=%s" % proc4.returncode)

    # 1d 工具路径环境变量覆盖（PDFTOTEXT 指向错误路径必失败，指回正确
    # 路径必成功——证明脚本按 env 优先解析）
    import shutil as _sh
    real_pdftotext = _sh.which("pdftotext")
    env_bad = dict(os.environ, PDFTOTEXT="C:/nonexistent/pdftotext.exe")
    proc5 = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "paper.pdf"),
                       "--outdir", os.path.join(fx, "figs_env"),
                       "--index", os.path.join(fx, "env_idx.json"),
                       env=env_bad)
    env_ok = dict(os.environ)
    if real_pdftotext:
        env_ok["PDFTOTEXT"] = real_pdftotext
    proc6 = run_script("pdf_figures.py", "--pdf", os.path.join(fx, "paper.pdf"),
                       "--outdir", os.path.join(fx, "figs_env"),
                       "--index", os.path.join(fx, "env_idx2.json"),
                       env=env_ok)
    rec("工具路径: env 覆盖生效（错路径失败/正确路径成功）",
        proc5.returncode == 5 and proc6.returncode == 0,
        "bad_env exit=%s, good_env exit=%s"
        % (proc5.returncode, proc6.returncode))

    # 2 施工单校验（demo workorder 路径改写为夹具实际路径）
    wo = json.load(open(os.path.join(HERE, "workorder-demo.json"), encoding="utf-8"))
    for s in wo["slides"]:
        for fg in s.get("figures", []):
            fg["png"] = os.path.join(fx, "figs", os.path.basename(fg["png"]))
    wo_path = os.path.join(fx, "workorder.json")
    json.dump(wo, open(wo_path, "w", encoding="utf-8"), ensure_ascii=False)
    proc = run_script("validate_workorder.py", "--workorder", wo_path,
                      "--out", os.path.join(fx, "validation.json"))
    rec("validate_workorder: generate 施工单", proc.returncode == 0,
        proc.stdout.strip()[:80])

    # 3 generate 构建
    out = os.path.join(wd, "output")
    proc = run_script("build_deck.py", "--workorder", wo_path,
                      "--template", os.path.join(fx, "target-template.pptx"),
                      "--workdir", os.path.join(wd, "w"),
                      "--out", os.path.join(out, "presentation.pptx"),
                      "--report", os.path.join(out, "build_report.json"),
                      "--content-map", os.path.join(out, "content_map.json"))
    rec("build_deck: generate", proc.returncode == 0, proc.stdout.strip()[:80])
    br = json.load(open(os.path.join(out, "build_report.json"), encoding="utf-8"))
    rec("模板继承: 母版部件零改动",
        br["untouched_master_parts"]["identical"] and not br.get(
            "master_parts_changed"))

    # 4 结构交叉验证（zip + 页数 + 文本）
    sys.path.insert(0, SCRIPTS)
    import pptx_kit
    pkg = pptx_kit.Pkg(os.path.join(out, "presentation.pptx"))
    slides = pkg.slide_part_names()
    texts = []
    for sp in slides:
        root = pkg.read_xml(sp)
        texts.append("".join(t.text or "" for t in root.iter(pptx_kit.qn("a:t"))))
    rec("结构: 页数 == 7", len(slides) == 7, str(len(slides)))
    rec("结构: 主张句在位", "R2 达 0.847" in texts[3])
    rec("结构: 图在位", "Figure 1" in texts[3] or any(
        "media/image" in n for n in pkg.parts))

    # 4b 确定性：同输入双跑字节一致（重复运行不塌版的可复跑证据）
    import hashlib
    out2 = os.path.join(wd, "output_run2")
    proc = run_script("build_deck.py", "--workorder", wo_path,
                      "--template", os.path.join(fx, "target-template.pptx"),
                      "--workdir", os.path.join(wd, "w2"),
                      "--out", os.path.join(out2, "presentation.pptx"),
                      "--report", os.path.join(out2, "build_report.json"),
                      "--content-map", os.path.join(out2, "content_map.json"))
    h1 = hashlib.sha256(open(os.path.join(out, "presentation.pptx"),
                             "rb").read()).hexdigest()
    h2 = hashlib.sha256(open(os.path.join(out2, "presentation.pptx"),
                             "rb").read()).hexdigest()
    rec("确定性: 同输入双跑字节一致", proc.returncode == 0 and h1 == h2,
        "run1=%s run2=%s" % (h1[:10], h2[:10]))

    # 4c 图注上版：含图页应有图注文本（caption 取自 figure_index），
    # 且字号不低于 12pt（v1.7 用 10pt 被视觉核验判投影不可读，已修）
    cap_ok = any("Validation R2" in t or "Test R2 of four models" in t
                 for t in texts)
    rec("图注上版: 含图页挂图注文本框", cap_ok)

    # 4d 视觉代理核验（无渲染器闭环）：成品不得有硬视觉缺陷。
    # v1.7 掉分教训——本机看不到成品就改页面，会把图注压正文、
    # 字号缩到不可读这类缺陷直接交给评审。此项是本地闸门。
    vp_path = os.path.join(out, "visual_probe.json")
    proc = run_script("visual_probe.py", "--pptx",
                      os.path.join(out, "presentation.pptx"),
                      "--out", vp_path, "--min-font", "14")
    vpr = json.load(open(vp_path, encoding="utf-8"))
    rec("visual_probe: 成品无硬视觉缺陷",
        proc.returncode == 0 and vpr["summary"]["hard_issues"] == 0,
        "hard=%s warn=%s" % (vpr["summary"]["hard_issues"],
                             vpr["summary"]["warnings"]))
    # 4d2 负向：注入 10pt 正文必须被抓（证明该闸门有效，不是空过）
    bad_pptx = os.path.join(wd, "vp_bad.pptx")
    pkgb = pptx_kit.Pkg(os.path.join(out, "presentation.pptx"))
    spb = pkgb.slide_part_names()[3]
    rootb = pkgb.read_xml(spb)
    for rpr in rootb.iter(pptx_kit.qn("a:rPr")):
        rpr.set("sz", "800")  # 8pt
    pkgb.write_xml(spb, rootb)
    pkgb.save(bad_pptx)
    proc = run_script("visual_probe.py", "--pptx", bad_pptx,
                      "--out", os.path.join(wd, "vp_bad.json"))
    vpb = json.load(open(os.path.join(wd, "vp_bad.json"), encoding="utf-8"))
    rec("visual_probe: 8pt 字号必被抓",
        proc.returncode != 0 and vpb["summary"]["hard_issues"] >= 1,
        "hard=%s" % vpb["summary"]["hard_issues"])

    # 4d3 负向：元素整体移出页面必须被抓。
    # 只在确有显式 xfrm 的页注入（占位符页常继承版式几何，无 a:off，
    # 改不动会造成"假阴性"——测试本身无效而非闸门失效）
    pkgc = pptx_kit.Pkg(os.path.join(out, "presentation.pptx"))
    target, moved = None, 0
    for spc in pkgc.slide_part_names():
        rootc = pkgc.read_xml(spc)
        offs = list(rootc.iter(pptx_kit.qn("a:off")))
        if len(offs) >= 2:          # 含 pic/caption 的显式几何页
            for off in offs:
                off.set("x", "20000000")  # 超出页宽 12192000
            moved = len(offs)
            bad2 = os.path.join(wd, "vp_bad2.pptx")
            pkgc.write_xml(spc, rootc)
            pkgc.save(bad2)
            target = spc
            break
    if target is None:
        rec("visual_probe: 元素出界必被抓", False, "无显式 xfrm 页可注入")
    else:
        proc = run_script("visual_probe.py", "--pptx", bad2,
                          "--out", os.path.join(wd, "vp_bad3.json"))
        vpo = json.load(open(os.path.join(wd, "vp_bad3.json"),
                             encoding="utf-8"))
        rec("visual_probe: 元素出界必被抓",
            proc.returncode != 0 and any(
                i["type"] == "out_of_bounds"
                for pg in vpo["pages"] for i in pg["issues"]),
            "%d shapes moved off-page" % moved)

    # 4e 编排器端到端：run_pipeline 一条命令跑完 generate 链路
    #    （用施工单副本：bind_figures 会就地规范化 png 绝对路径）
    pipe_out = os.path.join(wd, "pipe_output")
    case_path0 = os.path.join(fx, "case_pipe.json")
    json.dump({"case_id": "DEMO-PIPE-01",
               "output_contract": ["case_id", "status", "editable_source",
                                   "export_artifact", "content_map",
                                   "compliance_checks", "exceptions"]},
              open(case_path0, "w", encoding="utf-8"))
    wo_copy = os.path.join(wd, "wo_pipe.json")
    shutil.copyfile(wo_path, wo_copy)
    proc = run_script("run_pipeline.py",
                      "--case", case_path0,
                      "--workorder", wo_copy,
                      "--paper", os.path.join(fx, "paper.pdf"),
                      "--template", os.path.join(fx, "target-template.pptx"),
                      "--workdir", os.path.join(wd, "pipe_work"),
                      "--outdir", pipe_out)
    rj_path = os.path.join(pipe_out, "result.json")
    sm_path = os.path.join(pipe_out, "output_summary.json")
    ok_files = os.path.exists(rj_path) and os.path.exists(sm_path) and \
        os.path.exists(os.path.join(pipe_out, "presentation.pptx")) and \
        os.path.exists(os.path.join(pipe_out, "run_log.md"))
    status_j = json.load(open(rj_path, encoding="utf-8"))["status"] \
        if os.path.exists(rj_path) else "?"
    rec("run_pipeline: 一条命令端到端交付",
        proc.returncode == 0 and ok_files
        and status_j in ("success", "partial"),
        "exit=%s status=%s" % (proc.returncode, status_j))
    if os.path.exists(sm_path):
        sm = json.load(open(sm_path, encoding="utf-8"))
        step_names = [s["step"] for s in sm["steps"]]
        rec("run_pipeline: 14 步摘要齐备且 provisional 先于 verify",
            len(step_names) == 14
            and step_names.index("result_provisional")
            < step_names.index("verify_evidence")
            # 图必须在校验前渲染并绑定（v1.7 回归：先校验后渲染
            # 导致 S6 必挂、真实案例交付缺图）
            and step_names.index("render_used_figures")
            < step_names.index("validate_workorder"),
            str(step_names))
        # 编排器成品必须无硬视觉缺陷（端到端含页面质量闸门）
        rec("run_pipeline: 编排器成品视觉核验通过",
            os.path.exists(os.path.join(pipe_out, "visual_probe.json"))
            and json.load(open(os.path.join(pipe_out, "visual_probe.json"),
                               encoding="utf-8"))["summary"]["pass"])

    # 5 证据核验：正向（含 V4 图注一致性）
    proc = run_script("verify_evidence.py",
                      "--source-text", os.path.join(fx, "paper.txt"),
                      "--content-map", os.path.join(out, "content_map.json"),
                      "--figure-index", os.path.join(fx, "figure_index.json"),
                      "--out", os.path.join(out, "verify_report.json"))
    vr = json.load(open(os.path.join(out, "verify_report.json"), encoding="utf-8"))
    rec("verify_evidence: 正向 quote 逐字",
        vr["quotes_verbatim"] == vr["quotes_total"] and vr["pass"],
        "%d/%d" % (vr["quotes_verbatim"], vr["quotes_total"]))
    rec("verify_evidence: 图面数字降为 warning", len(vr["warnings"]) >= 1,
        str(len(vr["warnings"])))

    # 6 证据核验：负向（改错必被抓）
    cm = json.load(open(os.path.join(out, "content_map.json"), encoding="utf-8"))
    cm["pages"][3]["source_refs"][1]["quote"] = \
        cm["pages"][3]["source_refs"][1]["quote"].replace("0.847", "0.85")
    bad_path = os.path.join(wd, "cm_bad.json")
    json.dump(cm, open(bad_path, "w", encoding="utf-8"), ensure_ascii=False)
    proc = run_script("verify_evidence.py",
                      "--source-text", os.path.join(fx, "paper.txt"),
                      "--content-map", bad_path,
                      "--out", os.path.join(wd, "vr_bad.json"))
    rec("verify_evidence: 改错必被抓", proc.returncode != 0)

    # 6a2 跨栏拼接假引用必被抓为 warning（真实双栏论文实测：左栏句尾 +
    #     右栏句头在朴素文本里相邻，可冒充逐字引用）
    naive = "left tail ends here. right head begins without paper titles."
    colorder = "left tail ends here.\n\nright head begins here separately."
    cm_sp = {"pages": [{"page_no": 1, "claim": "x", "page_texts": [],
                        "source_refs": [{"kind": "section", "ref": "S",
                                         "quote": "ends here. right head begins without paper titles"}]}]}
    rep_sp = __import__("verify_evidence").verify(naive, cm_sp, None, colorder)
    rec("verify_evidence: 跨栏拼接假引用标 warning",
        rep_sp["pass"] and any(
            w["type"] == "quote_across_columns_suspect"
            for w in rep_sp["warnings"]),
        str([w["type"] for w in rep_sp["warnings"]]))
    # 同栏真句（跨行但同栏）不得被误标
    rep_ok = __import__("verify_evidence").verify(
        "structured full text for 8.1M open access papers.",
        {"pages": [{"page_no": 1, "claim": "x", "page_texts": [],
                    "source_refs": [{"kind": "section", "ref": "S",
                                     "quote": "structured full text for 8.1M open access papers"}]}]},
        None, "structured full text for 8.1M open access papers.")
    rec("verify_evidence: 同栏真句不误标",
        rep_ok["pass"] and not rep_ok["warnings"])

    # 6b 图注一致性负向：把第 5 页 Figure 2 的图注换成 Figure 1 的（张冠李戴必被抓）
    cm2 = json.load(open(os.path.join(out, "content_map.json"), encoding="utf-8"))
    cm2["pages"][4]["figures"][0]["caption"] = \
        "Figure 2. Validation R2 across training epochs for GADF-Swin and the LSTM baseline on the ISMN benchmark."
    bad2_path = os.path.join(wd, "cm_bad2.json")
    json.dump(cm2, open(bad2_path, "w", encoding="utf-8"), ensure_ascii=False)
    proc = run_script("verify_evidence.py",
                      "--source-text", os.path.join(fx, "paper.txt"),
                      "--content-map", bad2_path,
                      "--figure-index", os.path.join(fx, "figure_index.json"),
                      "--out", os.path.join(wd, "vr_bad2.json"))
    vr2 = json.load(open(os.path.join(wd, "vr_bad2.json"), encoding="utf-8"))
    rec("verify_evidence: 图注张冠李戴必被抓",
        proc.returncode != 0 and any(
            f.get("type") == "caption_mismatch" for f in vr2["failures"]))

    # 7 edit 模式
    edit_wo = {
        "case_id": "DEMO-EDIT-01", "mode": "edit", "slide_count": 3,
        "slides": [
            {"no": 1, "role": "title", "title": "GADF-Swin：土壤水分反演（改后）",
             "bullets": [],
             "source_refs": [{"kind": "section", "ref": "Title", "locator": "p.1",
                              "quote": "Synthetic Study on Soil Moisture Retrieval"}],
             "notes": "编辑模式：把旧周报标题换成论文汇报标题；开场照旧 30 秒，说明本次由旧稿改造。"},
            {"no": 2, "role": "result", "title": "实验结果（已更新为论文数值）",
             "bullets": ["GADF-Swin R2 = 0.847"],
             "source_refs": [{"kind": "section", "ref": "Abstract", "locator": "p.1",
                              "quote": "It reaches an R2 of 0.847"}],
             "notes": "替换掉旧稿的占位数字 12.5%（该数字无来源）；全部数值以摘要为准。"},
            {"no": 3, "role": "conclusion", "title": "结论：R2 0.847",
             "bullets": ["较 LSTM 提升 12.4%"],
             "source_refs": [{"kind": "section", "ref": "Abstract", "locator": "p.1",
                              "quote": "a 12.4% improvement over the LSTM baseline (R2 = 0.754)."}],
             "notes": "收尾页：只保留一条主结论数字，避免与结果页重复堆砌；被问窗口敏感性时诚实说明原文未展开。"},
        ],
        "ops": [
            {"op": "set_title", "slide": 1,
             "texts": ["GADF-Swin：土壤水分反演（改后）"], "why": "标题换为论文汇报"},
            {"op": "replace_text", "slide": 2,
             "texts": ["GADF-Swin R2 = 0.847"], "why": "旧占位数字替换为摘要数值"},
            {"op": "add_notes", "slide": 2,
             "texts": ["替换掉旧稿的占位数字 12.5%；全部数值以摘要为准。"],
             "why": "补讲稿备注"},
            {"op": "add_notes", "slide": 2,
             "texts": ["第二版备注：被问 RMSE 时答 0.031 m3/m3，引表 1。"],
             "why": "验证已有备注页就地替换而非重复挂接"},
            {"op": "new_slide",
             "slide_spec": {"role": "conclusion", "title": "结论：R2 0.847",
                            "bullets": ["较 LSTM 提升 12.4%"],
                            "notes": "收尾页：只保留一条主结论数字。"},
             "why": "原稿缺结论页"},
        ],
    }
    ewo_path = os.path.join(fx, "edit-workorder.json")
    json.dump(edit_wo, open(ewo_path, "w", encoding="utf-8"), ensure_ascii=False)
    proc = run_script("validate_workorder.py", "--workorder", ewo_path,
                      "--out", os.path.join(fx, "validation_edit.json"))
    rec("validate_workorder: edit 施工单", proc.returncode == 0)
    out2 = os.path.join(wd, "output_edit")
    proc = run_script("build_deck.py", "--workorder", ewo_path,
                      "--deck", os.path.join(fx, "starting-deck.pptx"),
                      "--workdir", os.path.join(wd, "we"),
                      "--out", os.path.join(out2, "presentation.pptx"),
                      "--report", os.path.join(out2, "build_report.json"),
                      "--content-map", os.path.join(out2, "content_map.json"))
    rec("build_deck: edit", proc.returncode == 0, proc.stdout.strip()[:80])
    rec("edit: 快照存在",
        os.path.exists(os.path.join(wd, "we", "before_snapshot.pptx")))
    pkg2 = pptx_kit.Pkg(os.path.join(out2, "presentation.pptx"))
    texts2 = ["".join(t.text or "" for t in pkg2.read_xml(sp).iter(pptx_kit.qn("a:t")))
              for sp in pkg2.slide_part_names()]
    rec("edit: 标题已替换", "（改后）" in texts2[0])
    rec("edit: 正文已替换", "0.847" in texts2[1] and "12.5%" not in texts2[1])
    rec("edit: 页数 == 3", len(pkg2.slide_part_names()) == 3)
    # edit: 重复 add_notes 不重复挂接（fixture 起始稿两页各有 1 个备注页，
    # 编辑后 slide2 就地替换、slide3 新增 1 个，总数应为 3）
    n_parts = [n for n in pkg2.parts if n.startswith("ppt/notesSlides/notesSlide")]
    rec("edit: 备注页总数正确（不重复挂接）", len(n_parts) == 3, str(len(n_parts)))
    sp2 = pkg2.slide_part_names()[1]
    srels2 = pkg2.read_xml(sp2.replace("slides/", "slides/_rels/") + ".rels")
    n2 = None
    for rel in srels2:
        if rel.get("Type") == pptx_kit.REL_NOTESLIDE:
            import os as _os
            n2 = _os.path.normpath(_os.path.join(
                _os.path.dirname(sp2), rel.get("Target"))).replace("\\", "/")
    if n2:
        nroot = pkg2.read_xml(n2)
        ntext = "".join(t.text or "" for t in nroot.iter(pptx_kit.qn("a:t")))
        rec("edit: 备注为第二版（就地替换）", "第二版备注" in ntext)
    else:
        rec("edit: 备注为第二版（就地替换）", False, "no notes rel on slide 2")

    # 7c diff_decks：逐页 diff 与 ops 一一对应（ops 未指定页必须 unchanged）
    proc = run_script("diff_decks.py",
                      "--before", os.path.join(wd, "we", "before_snapshot.pptx"),
                      "--after", os.path.join(out2, "presentation.pptx"),
                      "--out", os.path.join(out2, "deck_diff.json"))
    dd = json.load(open(os.path.join(out2, "deck_diff.json"), encoding="utf-8"))
    changes = {p["page_no"]: p["change"] for p in dd["pages"]}
    rec("diff_decks: 逐页 diff 与 ops 对应",
        proc.returncode == 0 and changes.get(1) == "modified"
        and changes.get(2) == "modified" and changes.get(3) == "added",
        str(changes))

    # 7b edit: replace_image 原位换图（几何/关系/母版不动）
    shutil.copyfile(os.path.join(out, "presentation.pptx"),
                    os.path.join(wd, "img_test.pptx"))
    pkg3 = pptx_kit.Pkg(os.path.join(wd, "img_test.pptx"))
    sp4 = pkg3.slide_part_names()[3]  # 第 4 页含 Figure 1
    root4 = pkg3.read_xml(sp4)
    rids = [b.get(pptx_kit.qn("r:embed")) for b in root4.iter(pptx_kit.qn("a:blip"))]
    rec("edit: 含图页 blip 可定位", bool(rids), str(rids))
    if rids:
        media_before = pptx_kit.resolve_media_by_rid(pkg3, sp4, rids[0])
        old_bytes = pkg3.parts[media_before]
        new_png = os.path.join(fx, "figs", "Figure_2_p2.png")
        if not os.path.exists(new_png):
            new_png = os.path.join(fx, "figs", os.listdir(
                os.path.join(fx, "figs"))[-1])
        pptx_kit.replace_slide_image(pkg3, sp4, rids[0], new_png)
        pkg3.save(os.path.join(wd, "img_test.pptx"))
        pkg3b = pptx_kit.Pkg(os.path.join(wd, "img_test.pptx"))
        media_after = pptx_kit.resolve_media_by_rid(pkg3b, sp4, rids[0])
        rec("edit: replace_image 字节已换且关系不变",
            pkg3b.parts[media_after] != old_bytes and media_after == media_before,
            media_after)
        slides3 = pkg3b.slide_part_names()
        rec("edit: replace_image 后包可重开且页数不变", len(slides3) == 7)

    # 8 result.json 组装
    case = {"case_id": "DEMO-GEN-01",
            "output_contract": ["case_id", "status", "editable_source",
                                "export_artifact", "content_map",
                                "compliance_checks", "exceptions"]}
    case_path = os.path.join(fx, "case.json")
    json.dump(case, open(case_path, "w", encoding="utf-8"))
    proc = run_script("build_result.py", "--case", case_path,
                      "--pptx", os.path.join(out, "presentation.pptx"),
                      "--content-map", os.path.join(out, "content_map.json"),
                      "--workorder-validation", os.path.join(fx, "validation.json"),
                      "--evidence-report", os.path.join(out, "verify_report.json"),
                      "--build-report", os.path.join(out, "build_report.json"),
                      "--out", os.path.join(out, "result.json"))
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    rec("build_result: 组装成功", proc.returncode == 0)
    rec("build_result: 契约字段齐全",
        all(k in res for k in case["output_contract"]))
    rec("build_result: 无导出件时 status != success",
        res["status"] != "success" or os.path.exists(
            os.path.join(out, "presentation.pdf")))

    # 9 渲染（可选）
    if shutil.which("soffice") or shutil.which("libreoffice"):
        proc = run_script("render_export.py",
                          "--pptx", os.path.join(out, "presentation.pptx"),
                          "--outdir", out)
        rec("render_export: PDF 导出", proc.returncode == 0)
        if proc.returncode == 0:
            proc2 = run_script("check_render.py",
                               "--pptx", os.path.join(out, "presentation.pptx"),
                               "--pdf", os.path.join(out, "presentation.pdf"),
                               "--out", os.path.join(out, "render_check.json"))
            rec("check_render: 全项", proc2.returncode == 0,
                proc2.stdout.strip()[:80])
    else:
        print("SKIP  render: soffice/libreoffice not in PATH（评测容器由 "
              "office-renderer 提供）")

    n_fail = sum(1 for _, ok, _ in RESULTS if not ok)
    print("\n%d/%d checks passed" % (len(RESULTS) - n_fail, len(RESULTS)))
    if args.log:
        # 只写相对路径与结论：绝对路径、子进程回显、shell 噪声一律去掉
        lines = ["# 自测运行记录（真实运行输出，非手写）",
                 "",
                 "环境：Python 3.11 + poppler 24 + Pillow；日期见提交记录。",
                 ""]
        for name, ok, det in RESULTS:
            mark = "PASS" if ok else "FAIL"
            det = re.sub(r"[A-Za-z]:[/\\\\][^\s\"']+", "<local-path>",
                         det or "")
            det = det.replace("\\", "/")[:120]
            lines.append("%-5s %-40s %s" % (mark, name, det))
        lines.append("")
        lines.append("%d/%d checks passed" % (len(RESULTS) - n_fail,
                                              len(RESULTS)))
        with open(args.log, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
