---
name: academic-ppt-generate-edit
description: >
  学术演示稿生成与编辑：把论文或研究材料组织成主线清楚、证据可追溯、
  可在给定模板内交付的学术 PPT。generate 模式按目标模板版式与占位符逐页成稿，
  edit 模式对起始稿做部件级最小编辑；每页保留对论文图、表、章节或数据的定位与
  原文摘录，页面数字逐字核验（防抄错、防取整）；导出 PDF/PNG 并做渲染检查；
  全部改动留痕可回退。当任务要求基于 /input 的论文或研究材料生成或修改学术
  演示稿，并将可编辑 pptx、导出件与结构化结果交付到 /app/output 时使用。
---

# 学术 PPT 生成与编辑：组织页面，也保留证据映射

本技能的题眼是 **"一页一个主张，主张必须挂证据"**：成品 PPT 必须能在指定
模板中打开、放映、继续编辑；同时每一页的主张、数字、图表、图注都能回指论文
的图、表、章节或数据，且未被改写。排版与导出是手段，证据闭环才是目的。

## 一分钟快速开始

```bash
cat /input/case.json                 # case_id、mode、slide_count、audience、output_contract
cat /input/task.md                   # 任务要求、证据范围、完成标准
ls -R /input /input/artifacts 2>/dev/null
find / -maxdepth 4 -name resources.yaml 2>/dev/null   # 钉住的工具路径
mkdir -p /app/work /app/output
# 0. 模板与起始稿体检（槽位、主题字体、已有页）——生成页级施工单的事实依据
python /skills/weekly-skill/scripts/pptx_inspect.py \
    --template /input/target-template.pptx --deck /input/starting-deck.pptx \
    --out /app/work/inspect_report.json
# 1. 论文文本与图表索引就位（两段式：先文本索引，施工单定稿后再渲染用图）
pdftotext -layout /input/paper.pdf /app/work/paper.txt   # 文件名以实际为准
python /skills/weekly-skill/scripts/pdf_figures.py \
    --pdf /input/paper.pdf --outdir /app/work/figs \
    --index /app/work/figure_index.json --index-only
# 2. 写页级施工单并校验（模式、页数、密度、证据映射、备注全在此强制）
#    （若 /input/artifacts/slide-workorder.json 存在：其 mode/页数/受众/ops
#      为冻结强约束，补齐缺省字段后写 /app/work/slide-workorder.json）
python /skills/weekly-skill/scripts/validate_workorder.py \
    --workorder /app/work/slide-workorder.json --out /app/work/validation.json
# 2b. 对施工单用到的图选择性渲染（完整标签；可多次调用，合并写回）
python /skills/weekly-skill/scripts/pdf_figures.py \
    --pdf /input/paper.pdf --outdir /app/work/figs \
    --index /app/work/figure_index.json --only "Figure 3"
# 3. 构建（模板继承，母版零改动）
python /skills/weekly-skill/scripts/build_deck.py \
    --workorder /app/work/slide-workorder.json --template /input/target-template.pptx \
    --workdir /app/work --out /app/output/presentation.pptx \
    --report /app/output/build_report.json --content-map /app/output/content_map.json
# 4. 证据逐字核验 + 导出 + 渲染检查
python /skills/weekly-skill/scripts/verify_evidence.py \
    --source-text /app/work/paper.txt --content-map /app/output/content_map.json \
    --figure-index /app/work/figure_index.json \
    --out /app/output/verify_report.json
python /skills/weekly-skill/scripts/render_export.py \
    --pptx /app/output/presentation.pptx --outdir /app/output
python /skills/weekly-skill/scripts/check_render.py \
    --pptx /app/output/presentation.pptx --pdf /app/output/presentation.pdf \
    --content-map /app/output/content_map.json \
    --out /app/output/render_check.json
# 4b. （edit 模式）逐页 diff：ops 未指定页必须全部 unchanged
python /skills/weekly-skill/scripts/diff_decks.py \
    --before /app/work/before_snapshot.pptx \
    --after /app/output/presentation.pptx --out /app/output/deck_diff.json
# 5. 组装 result.json（output_contract 全字段）
python /skills/weekly-skill/scripts/build_result.py \
    --case /input/case.json --pptx /app/output/presentation.pptx \
    --pdf /app/output/presentation.pdf --content-map /app/output/content_map.json \
    --workorder-validation /app/work/validation.json \
    --evidence-report /app/output/verify_report.json \
    --build-report /app/output/build_report.json \
    --render-check /app/output/render_check.json \
    --run-log /app/output/run_log.md \
    --deck-diff /app/output/deck_diff.json \
    --out /app/output/result.json
# 若技能未装在默认路径：find / -name pptx_kit.py -path '*scripts*' 2>/dev/null
```

## 硬性原则（违反任一条即视为失败）

1. **实际输入文件是唯一事实依据**。逐字节读 /input 材料（PDF 用 pdftotext/
   pdftoppm 读真实内容）；不依据文件名、领域标签猜测内容；不新增材料外的
   事实、数字、图表。材料未提供的信息留空并写入 uncertainty。
2. **先事实表，后写页面**。从 paper.txt 抽取"事实表"（数字/结论/图注→来源
   文件+页/节/图号）写入 /app/work/fact_table.md；workorder 的
   source_refs[].quote 必须逐字摘自 paper.txt，verify_evidence.py 会逐字核验
   子串一致性；页面数字必须与原文完全一致，**禁止按印象取整**。
3. **图只能引用，不能编造**。页面图一律来自 pdf_figures.py 从论文 PDF 裁取的
   原图（含原图注）；禁止放占位图、禁止凭空画曲线。图注文字只能取自
   figure_index.json 的 caption_text。裁取不确定的图写入 uncertainty。
4. **模板继承，母版零改动**。generate 模式只向模板包追加 slide/notes/media
   部件，slideMasters/slideLayouts/theme 任何部件不得改写（build_report.json
   的 untouched_master_parts 可复核）；文字只用版式占位符与主题字体，不在
   run 属性里硬编码字体名或字号覆盖模板层级。
5. **页数、模式、受众精确执行**。slide_count 与 case 一致；模板自带样例页
   先删除（非母版资源，改动留痕）；edit 模式只对起始稿做 ops 指定的最小编辑，
   动手前自动快照 before_snapshot.pptx。
6. **诚实状态与早存渐进**。status 五值（success/partial/failed/undetermined/
   refused）如实填写；任何无法满足的核验项不得谎称通过。开工 5 分钟内先把
   partial 状态的 result.json 与当前 pptx 写入 /app/output，之后就地更新；
   单次回复不要试图输出超长 JSON——分文件、分次写（每回复 ≤16384 token
   含推理）。

## 标准流程与预算（共 900 秒 / 64 请求，按秒分配）

| 步骤 | 上限 | 要点 |
|-|-|-|
| 1 读契约 | 60s | case.json + task.md 一次读完，提取 output_contract 全部字段名 |
| 2 预检与材料就位 | 150s | resources.yaml、模板体检、论文文本与图表裁取 |
| 3 事实表与施工单 | 240s | fact_table → slide-workorder.json → validate（失败必修） |
| 4 构建/编辑 | 180s | build_deck 一次成型；edit 模式逐 ops 执行 |
| 5 核验闭环 | 180s | verify_evidence + render_export + check_render |
| 6 交付 | 90s | result.json + plan.json + changes.md + 证据文件就位 |

任一步超时即压缩后续步骤；剩 120s 时停止新改动，只整理并落盘当前成果，
把未完成的项如实写入 exceptions。

### 第 1 步 读契约（≤60 秒）

从 case.json 提取：case_id、mode（generate/edit；缺失时按"是否提供
starting-deck.pptx"判定并记录）、slide_count、audience、language、
output_contract **全部字段名**——result.json 必须逐字段给出外加 case_id
（字段语义见 references/result-contract.md；output_contract 缺失时用该文件
的默认骨架）。材料与工件以实际文件为准：material.json、
artifacts/slide-workorder.json、target-template.pptx、starting-deck.pptx
均在 /input 下实际存在与否为准，不臆测。

### 第 2 步 预检与材料就位（≤150 秒）

- `find / -maxdepth 4 -name resources.yaml`：钉住的工具路径（office-renderer、
  pdf-text/pdf-render、font-discovery、ocr-tool 等）。**读到路径后立即导出
  环境变量**供全部脚本使用（脚本按 环境变量→PATH 顺序查找）：
  `export PDFTOTEXT=<pdf-text 工具路径> PDFTOPPM=<pdf-render 工具路径>
   PDFINFO=… PDFFONTS=… PDFIMAGES=… PLAYGROUND_OFFICE_BIN=<office-renderer
   路径>`；缺项时先查再降级（见 references/failure-catalog.md）。
- pptx_inspect.py 输出 inspect_report.json：slide 尺寸、主题字体
  （major/minor 的 latin/ea）、版式清单与占位符槽位（type/idx/坐标盒）、
  已有页文本摘要。**施工单的 layout 与槽位选择必须依据该报告。**
- 论文文本：`pdftotext -layout` 全量抽取；长文先读摘要/目录/图表题注再精读
  任务涉及的节。图表走**两段式**（省渲染预算）：
  ① 本步只跑文本层索引 `pdf_figures.py --index-only` → figure_index.json
  （题注/页码/编号，不渲染）；论文无图、扫描件（退出码 4）、加密损坏
  （退出码 5）按 failure-catalog 处置——**只引用原图，不取数重绘**；
  ② 施工单定稿后，仅对用到的图按完整标签选择性渲染：
  `pdf_figures.py --only "Figure 3"`（合并写回同一 figure_index.json，
  未渲染条目 rendered=false；裸编号会歧义命中 Figure/Table 同号，禁用）。

### 第 3 步 事实表与页级施工单（≤240 秒）

- /app/work/fact_table.md：逐条"事实→值→来源（文件，页/节/图表号）"，
  含论文全部关键数字（性能指标、参数、数据集规模、对照基线）。这是
  workorder 与 content_map 的底稿。
- **组织方施工单优先**：若 /input/artifacts/slide-workorder.json 实际存在，
  先复制为 /app/work/organizer-workorder.json 留证，并视其为冻结任务书——
  其中 mode、slide_count、audience、language、ops（edit 模式）为强约束，
  不得更改；缺省字段（页面文案、source_refs、notes、layout 选择）由本步
  按下方 schema 补齐，合并结果写 /app/work/slide-workorder.json。该文件
  不存在时按下方 schema 全程自拟。
- /app/work/slide-workorder.json：页级施工单（完整 schema 见
  scripts/validate_workorder.py 文档字符串与 examples/workorder-demo.json）。
  要点：
  - 每页 role 取自叙事角色枚举（title/context/question/method/evidence/
    result/discussion/limitations/conclusion/takeaway/ack），规划规程见
    references/page-planning-protocol.md；页序先按页面骨架库
    （references/page-skeletons.md）选骨架序列再实例化，
    slides[].skeleton_id 留痕；
  - title 为页级主张句 ≤30 字；bullets ≤5 条、每条 ≤20 字；
  - 每页 source_refs 至少一条，quote 为原文摘录；
  - notes（讲稿/备注）≥30 字，写过渡、强调点与备询证据，**不得复制页面文字**；
  - 换受众/换语言/压缩扩写类改写任务：术语与数字锁定规则见
    references/content-adaptation.md；
  - edit 模式另写 ops（replace_text/set_title/append_bullets/add_notes/
    replace_image/new_slide/delete_slide/reorder）。
- 施工单定稿后立即对其中 figures[].ref 逐个选择性渲染（--only 完整标签），
  保证 validate S6 的 png 在位；workorder 的 figures 只能取自
  figure_index.json 已定位的编号，不得引用索引外图表。
- validate_workorder.py 不过线**不允许构建**；修到 pass 为止。

### 第 4 步 构建 / 编辑（≤180 秒）

- generate：build_deck 以 target-template.pptx 为底包逐页追加。版式按
  workorder.layout 精确匹配模板版式名，缺名时按角色回退；标题/正文走
  占位符（坐标继承版式），图片走自由 pic（按 slot 等比适配、居中、不裁切）；
  备注挂 notesSlide（无 notesMaster 时补最小部件，不改已有母版）。
- edit：对 starting-deck.pptx 逐 ops 部件级手术（改 a:t 文本、按 blip rid
  原位换图、挂备注、增删重排页），动手前自动快照
  /app/work/before_snapshot.pptx；编辑完成后必跑 diff_decks.py 产出
  /app/output/deck_diff.json（逐页文本/图片 diff，ops 未指定的页必须
  全部 unchanged——否则说明改坏了他页，回退重做）。edit 规程、版本
  协议与回退见 references/editing-checklist.md。
- 无模板时（正式案例应提供）：python scripts/make_bare_template.py
  生成最小合规模板并记录 template_missing 异常。

### 第 5 步 核验闭环（≤180 秒）

1. verify_evidence.py：quote 逐字子串核验；页面数字与原文逐字符比对
   （0.847 不得写成 0.85）；数字仅在图面/表格中、文本层查不到时降为
   warning（number_only_verifiable_visually）并列入 uncertainty，不静默放过；
   V4 图注一致性核验（页面 figures[].caption 必须与 figure_index 同编号
   caption_text 一致，防图 3 图注配到图 4 裁图）。
2. render_export.py：office-renderer（soffice）headless 导出 PDF；
   pdftoppm 生成 PNG 预览。渲染器缺失/超时/失败**不伪造导出件**——留
   editable_source 交付 partial 并写异常。
3. check_render.py：R1 页数一致；R2 字体全部嵌入；R3 文字不出页面边界
   （bbox 容差 2pt）；R4 含图页面图片对象在位。失败项带 detail 定位。

### 第 6 步 交付（≤90 秒）

/app/output 下齐备：
- presentation.pptx（可编辑源文件）、presentation.pdf（导出件）、
  preview-*.png（渲染预览）；
- result.json：case_id + output_contract 全字段（status、editable_source、
  export_artifact、content_map、compliance_checks、exceptions），另附 plan、
  sources、uncertainty、change_records（字段语义 references/result-contract.md）；
- content_map.json（页级证据映射，references/evidence-map-protocol.md）、
  build_report.json、verify_report.json、render_check.json、
  deck_diff.json（edit 模式逐页 diff，scripts/diff_decks.py）、
  /app/work/plan.json（页序规划）与 /app/output/changes.md（改了什么、为什么、
  如何回退）。

## 异常处置总表

缺图/位图无法取数、模板槽位不足、字体缺失、页数超限、导出失败等的识别与
降级路径见 references/failure-catalog.md；处置一律：识别 → 降级 → 写异常 →
不谎称通过。

## 运行日志与预算纪律

- 每执行一条命令，向 /app/output/run_log.md 追加一行：
  `| 时间 | 命令（截断至 120 字符） | 退出码 | 耗时秒 | 产物 |`——评审据此
  复跑全流程；build_result 会把 run_log 纳入 result.json。
- token 纪律：JSON 产物一律用脚本输出的摘要判断走向，**不整文件读入
  上下文**（figure_index/inspect_report 可数十 KB）；论文文本按节读取，
  不整篇粘贴。
- 预算红线：剩 120 秒停止新改动，落盘当前成果 + partial result.json。

## 参考文件

- references/result-contract.md：result.json 与 content_map 字段语义
- references/page-planning-protocol.md：主线提取、叙事角色、信息密度规则
- references/evidence-map-protocol.md：证据映射格式与核验规则
- references/template-contract.md：模板槽位纪律与字体策略
- references/failure-catalog.md：异常处置目录
- references/editing-checklist.md：edit 模式最小改动、版本协议、diff 与回退
- references/content-adaptation.md：换受众/换语言/压缩扩写规则（术语数字锁定）
- references/page-skeletons.md + examples/page-skeletons.json：页面骨架库
  （8 种角色骨架，骨架→实例化→workorder 页，可复用可扩展）
- references/gain-measurement.md：使用增益 A/B 公平对照测量规程
- references/evaluation-design.md：创新边界、基线对比与失效模式档案
- examples/minimal_example.md：最小调用示例（**示意输出已标明为示例**）
- examples/workorder-demo.json：合成施工单样例（非正式案例）
- examples/page-gold-standard.md：页级金标准格式（可复用判分资源）
- examples/ab-compare-demo/：增益对照记录示例（skill 侧真实自测数据、
  baseline 侧为显式标注的合成示例，不冒充正式对照）
- examples/real-paper-demo/：真实双栏论文（S2ORC, ACL 2020）抽取记录：
  12/12 题注定位、方向与横向范围逐项目检，及其驱动的 v1.2/v1.3 改进
- examples/selfcheck.py + examples/make_fixture.py：端到端自测（合成夹具，
  非正式案例；run: `python examples/selfcheck.py`）
