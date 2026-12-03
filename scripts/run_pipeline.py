#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_pipeline.py — 一条命令跑完全部确定性环节（harness 预算友好架构）。

设计动机：评测预算 64 次模型请求 / 900 秒。逐脚本手工调用会把模型请求
消耗在拼参数与读输出上；本编排器把确定性环节收敛为一次调用，agent 的
模型预算只花在两处判断上——写施工单、按摘要修施工单。

流程（每步独立降级、幂等可重跑、单行摘要）：
  1. pptx_inspect        模板/起始稿体检（缺文件记异常继续）
  2. pdftotext           论文文本（加密/扫描件记异常继续）
  3. pdf_figures         --index-only 图注索引
  4. validate_workorder  施工单校验（不过线 → 打印错误并退出 2，
                         agent 修 workorder 后整体重跑即可）
  5. pdf_figures         对施工单用到的图 --only 选择性渲染
  6. build_deck          构建/编辑 presentation.pptx
  7. build_result        **即刻落 provisional result.json**（partial 先存盘，
                         契约要求 early partial save）
  8. verify_evidence     证据逐字核验（含 V4 图注一致性）
  9. render_export       soffice 导出 PDF + PNG 预览（缺渲染器降级）
 10. check_render        R1–R4 渲染核验
 11. diff_decks          edit 模式逐页 diff
 12. build_result        终版 result.json（status 按全部核验推导）

用法：
  python run_pipeline.py --case /input/case.json \
      --workorder /app/work/slide-workorder.json \
      --paper /input/paper.pdf --template /input/target-template.pptx \
      [--deck /input/starting-deck.pptx] \
      --workdir /app/work --outdir /app/output [--skip-render]

输出：/app/output/output_summary.json + stdout 单行 JSON 摘要。
退出码：0=success/partial 交付；2=workorder 校验失败（需修正后重跑）；
        1=无可交付件（failed）。
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import time

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)


def tool(name):
    return os.environ.get(name.upper(), name)


class Step:
    def __init__(self, name):
        self.name = name
        self.t0 = time.time()
        self.status = "ok"
        self.detail = ""
        self.exit_code = 0

    def finish(self):
        return {"step": self.name, "status": self.status,
                "exit": self.exit_code, "seconds": round(time.time() - self.t0, 1),
                "detail": self.detail[:200]}


def run_cmd(cmd, timeout=240):
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    proc.stdout = proc.stdout.decode("utf-8", "replace")
    proc.stderr = proc.stderr.decode("utf-8", "replace")
    return proc


def script(name):
    return os.path.join(SCRIPTS, name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--paper", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--skip-render", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.workdir, exist_ok=True)
    os.makedirs(args.outdir, exist_ok=True)
    steps = []
    exceptions = []

    with open(args.case, encoding="utf-8") as fh:
        case = json.load(fh)
    mode = case.get("mode")
    if mode not in ("generate", "edit"):
        mode = "edit" if (args.deck and os.path.exists(args.deck)) else "generate"

    pptx_out = os.path.join(args.outdir, "presentation.pptx")
    pdf_out = os.path.join(args.outdir, "presentation.pdf")
    cmap_out = os.path.join(args.outdir, "content_map.json")
    build_report = os.path.join(args.outdir, "build_report.json")
    validation_out = os.path.join(args.workdir, "validation.json")
    verify_out = os.path.join(args.outdir, "verify_report.json")
    render_check_out = os.path.join(args.outdir, "render_check.json")
    fig_index = os.path.join(args.workdir, "figure_index.json")
    paper_txt = os.path.join(args.workdir, "paper.txt")
    col_txt = os.path.join(args.workdir, "paper_columns.txt")
    run_log = os.path.join(args.outdir, "run_log.md")

    log_lines = ["| 时间 | 命令 | 退出码 | 耗时秒 | 产物 |",
                 "|-|-|-|-|-|"]

    def note(cmd_str, st):
        log_lines.append("| %s | %s | %s | %s | %s |" % (
            datetime.datetime.utcnow().strftime("%H:%M:%S"),
            cmd_str[:120].replace("|", "/"), st.exit_code,
            round(time.time() - st.t0, 1), st.detail[:60].replace("|", "/")))

    # 1 体检
    st = Step("inspect")
    try:
        cmd = [sys.executable, script("pptx_inspect.py"),
               "--out", os.path.join(args.workdir, "inspect_report.json")]
        if args.template:
            cmd += ["--template", args.template]
        if args.deck:
            cmd += ["--deck", args.deck]
        p = run_cmd(cmd)
        st.exit_code = p.returncode
        st.detail = "inspect_report.json"
        if p.returncode != 0:
            st.status = "degraded"
            exceptions.append({"type": "inspect_failed",
                               "detail": p.stderr[:200]})
    except Exception as exc:
        st.status, st.detail = "failed", str(exc)[:150]
        exceptions.append({"type": "inspect_failed", "detail": st.detail})
    steps.append(st.finish()); note("pptx_inspect.py", st)

    col_txt = os.path.join(args.workdir, "paper_columns.txt")

    # 2 论文文本（朴素 + 栏序两份：栏序文本供跨栏拼接嫌疑标注）
    st = Step("paper_text")
    if args.paper and os.path.exists(args.paper):
        p = run_cmd([sys.executable, script("pdf_text.py"),
                     "--pdf", args.paper, "--out", col_txt])
        if p.returncode != 0:
            col_txt = None
        try:
            p = run_cmd([tool("pdftotext"), "-layout", args.paper, paper_txt])
            st.exit_code = p.returncode
            if p.returncode != 0 or not os.path.exists(paper_txt):
                st.status = "degraded"
                exceptions.append({"type": "paper_unreadable",
                                   "detail": p.stderr[:200]})
            else:
                st.detail = "paper.txt %d bytes%s" % (
                    os.path.getsize(paper_txt),
                    " + columns" if col_txt else "")
        except Exception as exc:
            st.status, st.detail = "failed", str(exc)[:150]
            exceptions.append({"type": "paper_unreadable",
                               "detail": st.detail})
    else:
        st.status = "degraded"
        st.detail = "no paper pdf given"
        exceptions.append({"type": "paper_missing",
                           "detail": "--paper 未提供或不存在"})
    steps.append(st.finish()); note("pdf_text.py + pdftotext -layout", st)

    # 3 图注索引（纯文本层）
    st = Step("figure_index")
    if args.paper and os.path.exists(args.paper):
        p = run_cmd([sys.executable, script("pdf_figures.py"),
                     "--pdf", args.paper,
                     "--outdir", os.path.join(args.workdir, "figs"),
                     "--index", fig_index, "--index-only"])
        st.exit_code = p.returncode
        if p.returncode == 4:
            st.status = "degraded"
            st.detail = "no_text_layer（扫描件）"
            exceptions.append({"type": "paper_scanned",
                               "detail": "pdf_figures exit 4"})
        elif p.returncode == 5:
            st.status = "degraded"
            st.detail = "paper_unreadable"
            exceptions.append({"type": "paper_unreadable",
                               "detail": "pdf_figures exit 5"})
        elif p.returncode == 3:
            st.detail = "no figures found"
            exceptions.append({"type": "paper_has_no_figures",
                               "detail": "figure_index empty"})
        elif p.returncode != 0:
            st.status = "degraded"
            exceptions.append({"type": "figure_index_failed",
                               "detail": p.stderr[:200]})
        else:
            try:
                n = len(json.load(open(fig_index, encoding="utf-8"))["figures"])
                st.detail = "%d captions" % n
            except Exception:
                st.detail = "index written"
    else:
        st.status = "skipped"
    steps.append(st.finish()); note("pdf_figures.py --index-only", st)

    # 4 选择性渲染施工单用到的图（完整标签，合并写回）。
    #    必须在 validate 之前：S6 检查 figures[].png 存在，先校验会因
    #    图未渲染而必挂（v1.7 回归教训：真实案例 figs 目录为空 →
    #    validate exit 2 → 交付缺图）。渲染是确定性动作，失败不阻断
    #    （降级为 exceptions），校验只在缺图时给出真实错误。
    st = Step("render_used_figures")
    wo = {}
    wo_orig = {}
    try:
        with open(args.workorder, encoding="utf-8") as fh:
            wo = json.load(fh)
        wo_orig = json.loads(json.dumps(wo))
        refs = []
        for s in wo.get("slides", []):
            for fg in s.get("figures", []):
                if fg.get("ref") and fg["ref"] not in refs:
                    refs.append(fg["ref"])
        rendered, failed = 0, []
        for ref in refs:
            p = run_cmd([sys.executable, script("pdf_figures.py"),
                         "--pdf", args.paper,
                         "--outdir", os.path.join(args.workdir, "figs"),
                         "--index", fig_index, "--only", ref],
                        timeout=180)
            if p.returncode == 0:
                rendered += 1
            else:
                failed.append(ref)
        st.detail = "%d/%d rendered" % (rendered, len(refs))
        if failed:
            st.status = "degraded"
            exceptions.append({"type": "figure_render_failed",
                               "detail": "refs: %s" % ",".join(failed)})
    except Exception as exc:
        st.status, st.detail = "failed", str(exc)[:150]
    steps.append(st.finish()); note("pdf_figures.py --only xrefs", st)

    # 4b 图路径与图注绑定：按 ref 从 figure_index 回填 png 与 caption_text
    # 到施工单（原单备份 organizer copy 或 .pre-bind.json）。这是 S6 能过
    # 的前提，也保证图注与图同源（V4 核验对象）。
    st = Step("bind_figures")
    try:
        fi = json.load(open(fig_index, encoding="utf-8"))["figures"]
        by_label = {f["label"]: f for f in fi}
        bound, missing = 0, []
        changed = False
        for s in wo.get("slides", []):
            for fg in s.get("figures", []):
                e = by_label.get(fg.get("ref"))
                # png 写绝对路径：S6 与 build_deck 都按施工单目录解析相对
                # 路径，figure_index 里的相对路径会造成假缺失
                if e and e.get("rendered") and e.get("png") and \
                        os.path.exists(e["png"]):
                    abspath = os.path.abspath(e["png"])
                    if fg.get("png") != abspath:
                        fg["png"] = abspath
                        changed = True
                    if fg.get("caption") != e.get("caption_text"):
                        fg["caption"] = e.get("caption_text")
                        changed = True
                    bound += 1
                else:
                    missing.append(fg.get("ref"))
        if changed:
            bak = args.workorder + ".pre-bind.json"
            if not os.path.exists(bak):
                with open(bak, "w", encoding="utf-8") as fh:
                    json.dump({"note": "施工单绑定图前的备份"}, fh)
            # 备份真实内容
            with open(bak, "w", encoding="utf-8") as fh:
                json.dump(wo_orig, fh, ensure_ascii=False, indent=2)
            with open(args.workorder, "w", encoding="utf-8") as fh:
                json.dump(wo, fh, ensure_ascii=False, indent=2)
        st.detail = "bound=%d missing=%s" % (bound, missing or "-")
        if missing:
            st.status = "degraded"
            exceptions.append({"type": "figure_not_rendered",
                               "detail": "refs missing: %s"
                                         % ",".join(map(str, missing))})
    except Exception as exc:
        st.status, st.detail = "failed", str(exc)[:150]
    steps.append(st.finish()); note("bind figures png/caption", st)

    # 5 施工单校验（不过线 → 退出 2，agent 修正后重跑）
    st = Step("validate_workorder")
    p = run_cmd([sys.executable, script("validate_workorder.py"),
                 "--workorder", args.workorder, "--out", validation_out])
    st.exit_code = p.returncode
    st.detail = p.stdout.strip()[:150]
    steps.append(st.finish()); note("validate_workorder.py", st)
    if p.returncode != 0:
        with open(run_log, "w", encoding="utf-8") as fh:
            fh.write("\n".join(log_lines) + "\n")
        summary = {"status": "workorder_invalid", "steps": steps,
                   "errors": p.stdout.strip()[:500],
                   "hint": "修正 workorder 后整体重跑本命令（幂等）"}
        _dump_summary(args.outdir, summary)
        print(json.dumps(summary, ensure_ascii=False)[:800])
        sys.exit(2)

    # 6 构建
    st = Step("build_deck")
    cmd = [sys.executable, script("build_deck.py"),
           "--workorder", args.workorder, "--workdir", args.workdir,
           "--out", pptx_out, "--report", build_report,
           "--content-map", cmap_out]
    if mode == "edit" and args.deck:
        cmd += ["--deck", args.deck]
    elif args.template:
        cmd += ["--template", args.template]
    p = run_cmd(cmd)
    st.exit_code = p.returncode
    st.detail = p.stdout.strip()[:150]
    if p.returncode != 0 or not os.path.exists(pptx_out):
        st.status = "failed"
        exceptions.append({"type": "build_failed",
                           "detail": (p.stderr or p.stdout)[:200]})
    steps.append(st.finish()); note("build_deck.py", st)

    # 6b 视觉代理核验（无需渲染器）：出界/墨迹重叠/字号/标题在位。
    #     v1.7 教训：不跑本地视觉核验就改页面，评审目检直接掉档。
    st = Step("visual_probe")
    visual_out = os.path.join(args.outdir, "visual_probe.json")
    if os.path.exists(pptx_out):
        p = run_cmd([sys.executable, script("visual_probe.py"),
                     "--pptx", pptx_out, "--out", visual_out,
                     "--min-font", "14"])
        st.exit_code = p.returncode
        st.detail = p.stdout.strip()[:150]
        if p.returncode != 0:
            st.status = "degraded"
            exceptions.append({"type": "visual_probe_issues",
                               "detail": p.stdout.strip()[:200]})
    else:
        st.status = "skipped"
    steps.append(st.finish()); note("visual_probe.py", st)

    # 7 provisional result.json（early partial save——先存盘再增强）
    st = Step("result_provisional")
    _assemble_result(args, case, pptx_out, pdf_out, cmap_out, validation_out,
                     None, build_report, None, exceptions, run_log, None,
                     visual_out=None, provisional=True)
    st.detail = "result.json (provisional)"
    steps.append(st.finish()); note("build_result.py (provisional)", st)

    # 8 证据核验
    st = Step("verify_evidence")
    if os.path.exists(paper_txt) and os.path.exists(cmap_out):
        cmd = [sys.executable, script("verify_evidence.py"),
               "--source-text", paper_txt, "--content-map", cmap_out,
               "--out", verify_out]
        if os.path.exists(fig_index):
            cmd += ["--figure-index", fig_index]
        if col_txt and os.path.exists(col_txt):
            cmd += ["--column-text", col_txt]
        p = run_cmd(cmd)
        st.exit_code = p.returncode
        st.detail = p.stdout.strip()[:150]
        if p.returncode != 0:
            st.status = "degraded"
    else:
        st.status = "skipped"
        st.detail = "no paper text or content_map"
    steps.append(st.finish()); note("verify_evidence.py", st)

    # 9 导出
    st = Step("render_export")
    if args.skip_render or not os.path.exists(pptx_out):
        st.status = "skipped"
    else:
        p = run_cmd([sys.executable, script("render_export.py"),
                     "--pptx", pptx_out, "--outdir", args.outdir],
                    timeout=300)
        st.exit_code = p.returncode
        st.detail = p.stdout.strip()[:150]
        if p.returncode != 0:
            st.status = "degraded"
    steps.append(st.finish()); note("render_export.py", st)

    # 10 渲染检查
    st = Step("check_render")
    if os.path.exists(pdf_out):
        cmd = [sys.executable, script("check_render.py"),
               "--pptx", pptx_out, "--pdf", pdf_out,
               "--out", render_check_out]
        if os.path.exists(cmap_out):
            cmd += ["--content-map", cmap_out]
        p = run_cmd(cmd)
        st.exit_code = p.returncode
        st.detail = p.stdout.strip()[:150]
        if p.returncode != 0:
            st.status = "degraded"
    else:
        st.status = "skipped"
        st.detail = "no pdf"
    steps.append(st.finish()); note("check_render.py", st)

    # 11 edit 模式逐页 diff
    diff_out = None
    st = Step("diff_decks")
    before = os.path.join(args.workdir, "before_snapshot.pptx")
    if mode == "edit" and os.path.exists(before) and os.path.exists(pptx_out):
        diff_out = os.path.join(args.outdir, "deck_diff.json")
        p = run_cmd([sys.executable, script("diff_decks.py"),
                     "--before", before, "--after", pptx_out,
                     "--out", diff_out])
        st.exit_code = p.returncode
        st.detail = p.stdout.strip()[:150]
    else:
        st.status = "skipped"
    steps.append(st.finish()); note("diff_decks.py", st)

    # 12 终版 result.json
    with open(run_log, "w", encoding="utf-8") as fh:
        fh.write("\n".join(log_lines) + "\n")
    st = Step("result_final")
    final = _assemble_result(args, case, pptx_out, pdf_out, cmap_out,
                             validation_out, verify_out, build_report,
                             render_check_out, exceptions, run_log, diff_out,
                             visual_out=os.path.join(args.outdir,
                                                     "visual_probe.json"))
    st.detail = "status=%s" % final
    steps.append(st.finish()); note("build_result.py (final)", st)

    summary = {"status": final, "steps": steps,
               "outputs": {"pptx": os.path.exists(pptx_out),
                           "pdf": os.path.exists(pdf_out),
                           "result_json": True},
               "exceptions": len(exceptions),
               "total_seconds": round(sum(s["seconds"] for s in steps), 1)}
    _dump_summary(args.outdir, summary)
    print(json.dumps(summary, ensure_ascii=False)[:1200])
    sys.exit(0 if final in ("success", "partial") else 1)


def _assemble_result(args, case, pptx_out, pdf_out, cmap_out, validation_out,
                     verify_out, build_report, render_check_out, exceptions,
                     run_log, diff_out, visual_out=None, provisional=False):
    cmd = [sys.executable, script("build_result.py"),
           "--case", args.case,
           "--workorder-validation", validation_out,
           "--extra-exceptions", json.dumps(exceptions, ensure_ascii=False),
           "--out", os.path.join(args.outdir, "result.json")]
    if os.path.exists(pptx_out):
        cmd += ["--pptx", pptx_out]
    if os.path.exists(pdf_out):
        cmd += ["--pdf", pdf_out]
    if os.path.exists(cmap_out):
        cmd += ["--content-map", cmap_out]
    if verify_out and os.path.exists(verify_out):
        cmd += ["--evidence-report", verify_out]
    if os.path.exists(build_report):
        cmd += ["--build-report", build_report]
    if render_check_out and os.path.exists(render_check_out):
        cmd += ["--render-check", render_check_out]
    if os.path.exists(run_log):
        cmd += ["--run-log", run_log]
    if diff_out and os.path.exists(diff_out):
        cmd += ["--deck-diff", diff_out]
    if visual_out and os.path.exists(visual_out):
        cmd += ["--visual-probe", visual_out]
    p = run_cmd(cmd)
    try:
        with open(os.path.join(args.outdir, "result.json"),
                  encoding="utf-8") as fh:
            status = json.load(fh).get("status", "failed")
    except Exception:
        status = "failed"
    if provisional and status == "success":
        status = "partial"  # 未完成全部核验前不许标 success
        try:
            rj = os.path.join(args.outdir, "result.json")
            with open(rj, encoding="utf-8") as fh:
                data = json.load(fh)
            data["status"] = "partial"
            data.setdefault("exceptions", []).append({
                "type": "provisional_save",
                "detail": "early partial save; final checks pending"})
            with open(rj, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except Exception:
            pass
    return status


def _dump_summary(outdir, summary):
    with open(os.path.join(outdir, "output_summary.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
