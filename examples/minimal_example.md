# minimal_example.md — 最小调用示例

> 本示例使用 `examples/make_fixture.py` 生成的**合成论文**（非正式案例），
> 示意输出仅用于说明接口与完整流程，不代表正式案例结果。

## 输入

```bash
mkdir -p /tmp/ppt-demo && cd /tmp/ppt-demo
python /skills/weekly-skill/examples/make_fixture.py --outdir fixture
# fixture/paper.pdf  合成两页论文（Figure 1/2、Table 1、摘要与方法段）
# fixture/target-template.pptx  bare 最小模板
# fixture/starting-deck.pptx    2 页旧稿（edit 演示用）
```

## 调用（generate 模式，7 页，组会受众）

```bash
pdftotext -layout fixture/paper.pdf paper.txt
python /skills/weekly-skill/scripts/pdf_figures.py \
    --pdf fixture/paper.pdf --outdir figs --index figure_index.json
# 由 Agent 依据 paper.txt + figure_index.json + 模板体检写施工单（样例见
# examples/workorder-demo.json），然后：
python /skills/weekly-skill/scripts/validate_workorder.py \
    --workorder workorder.json --out validation.json
python /skills/weekly-skill/scripts/build_deck.py \
    --workorder workorder.json --template fixture/target-template.pptx \
    --workdir w --out output/presentation.pptx \
    --report output/build_report.json --content-map output/content_map.json
python /skills/weekly-skill/scripts/verify_evidence.py \
    --source-text paper.txt --content-map output/content_map.json \
    --out output/verify_report.json
python /skills/weekly-skill/scripts/render_export.py \
    --pptx output/presentation.pptx --outdir output
python /skills/weekly-skill/scripts/check_render.py \
    --pptx output/presentation.pptx --pdf output/presentation.pdf \
    --out output/render_check.json
python /skills/weekly-skill/scripts/build_result.py \
    --case fixture/case.json --pptx output/presentation.pptx \
    --pdf output/presentation.pdf --content-map output/content_map.json \
    --workorder-validation validation.json \
    --evidence-report output/verify_report.json \
    --build-report output/build_report.json \
    --render-check output/render_check.json --out output/result.json
```

## 示意输出（**示例**，合成数据）

validate_workorder：
```json
{"pass": true, "errors": [], "written": "validation.json"}
```

verify_evidence（9 条摘录逐字命中；2 个图面数字降 warning）：
```json
{"pass": true, "quotes_verbatim": "9/9", "failures": 0, "warnings": 2}
```

build_result（本机无 soffice，诚实降级为 partial；评测容器有
office-renderer 时可到 success）：
```json
{"status": "partial", "compliance_pass": 5, "compliance_total": 7,
 "exceptions": 0}
```

交付物清单（/app/output）：presentation.pptx、presentation.pdf、
preview-*.png、result.json、content_map.json、build_report.json、
verify_report.json、render_check.json、changes.md。

## 自测

`python /skills/weekly-skill/examples/selfcheck.py` 全过（19 项）即机制完好；
其中包含负向测试：把 quote 中的 0.847 改为 0.85，verify_evidence 必须
以 exit 1 判失败。
