# academic-ppt-generate-edit

学术 PPT 生成与编辑 Skill：把论文或研究材料组织成主线清楚、证据可追溯、
可在给定模板内交付的学术演示稿。页级施工单驱动、纯标准库 OOXML 工具包
零依赖运行；每页主张挂论文图/表/章节/数据的原文摘录并逐字核验；母版零
改动；导出 PDF/PNG 并做渲染检查；改动留痕可回退。

## 文件清单

| 路径 | 作用 |
|-|-|
| SKILL.md | 技能入口：触发条件、硬性原则、流程与预算、异常处置 |
| scripts/pptx_kit.py | 纯标准库 OOXML 读写工具包（模板继承、部件级编辑、备注、图片、页数/版式发现） |
| scripts/pptx_inspect.py | 模板/起始稿体检 → inspect_report.json |
| scripts/validate_workorder.py | 施工单结构与约束校验（S1–S8） |
| scripts/pdf_figures.py | 论文图注定位 + 墨迹带裁取原图 → figure_index.json |
| scripts/pdf_text.py | 栏序文本导出（识别双栏跨栏拼接假引用，供核验参考） |
| scripts/run_pipeline.py | **编排器：一条命令跑完全部确定性环节**（预算友好，provisional result 先存盘） |
| scripts/build_deck.py | generate/edit 双模式构建演示稿（图注上版、多图分列；字号继承模板不自动缩排） |
| scripts/verify_evidence.py | 证据映射逐字核验（quote 子串 + 数字不取整 + 图面数字 warning） |
| scripts/render_export.py | office-renderer 导出 PDF + pdftoppm PNG 预览 |
| scripts/check_render.py | 渲染机械核验 R1–R4（页数/字体嵌入/边界/图片在位） |
| scripts/visual_probe.py | 无渲染器视觉核验 V1–V5（出界/墨迹重叠/字号/标题在位/图压文字）+ 版面示意图 |
| scripts/diff_decks.py | 两份 pptx 逐页 diff（文本/图片），edit 版本留痕 |
| scripts/build_result.py | 组装 result.json（output_contract 全字段 + 诚实 status） |
| scripts/make_bare_template.py | 模板缺失降级：最小合规模板生成 |
| references/*.md | 契约与规程（页级规划、证据映射、模板纪律、异常目录、编辑清单与版本协议、内容改写、增益测量、评估设计） |
| examples/ | 最小示例、demo 施工单（合成）、页级金标准格式、页面骨架库、A/B 对照示例（baseline 侧合成标注）、真实双栏论文抽取记录、夹具生成器、端到端自测 |

## 依赖与安装

- Python 3.8+ 标准库即可运行全部脚本；PIL（Pillow）可选：存在时裁图用
  墨迹带精修，缺失时回退启发式裁区并记 uncertainty。
- 外部工具：pdftotext / pdftoppm / pdffonts / pdfimages（poppler，
  评测容器预装）；soffice/libreoffice（office-renderer，评测容器预装；
  缺失时交付 editable_source + partial，不伪造导出件）。
- 无 pip 安装步骤；技能包内全部 UTF-8 文本文件，无二进制依赖。

## 调用方式

由 Agent 按 SKILL.md 执行：读契约 → 预检与材料就位 → 事实表与施工单 →
构建/编辑 → 核验闭环 → 交付。完整命令序列见 SKILL.md "一分钟快速开始"
与 examples/minimal_example.md。

## 适用范围与限制

- 适用：论文/研究材料 → 学术汇报演示稿的生成与修改；组会、开题、答辩、
  评审等场景；generate（模板成稿）与 edit（起始稿局部编辑）两种模式。
- 限制：不做论文精读结论生成、不做数据可视化重绘（只引用原图）、不做
  语言润色；扫描版 PDF 无文本层时按异常降级（undetermined）。
- 页数、受众、语言、模式由 case 输入精确约束；超出约束先裁剪次要页并
  留痕，不擅自扩页。

## 自查方法

- 交付前必跑：`python examples/selfcheck.py`（24 项全过为机制完好，
  含改错必被抓的负向测试；真实运行日志见 examples/selfcheck-log.txt）。
- 交付件复核：result.json 的 compliance_checks 全部 pass 且 status 与
  实际相符；untouched_master_parts.identical=true；verify_report 无
  quote_not_verbatim。

## 版本

- v1.8（2026-12-04）：回退 v1.7 两项页面伤害并按实测修复——
  ① 图注 10pt 与正文占位符盒重叠（无渲染器视觉核验证实 4 个硬缺陷，
  为 v1.7 掉分主因）→ 改 12pt、挂在图下方、按宽度两行截断；
  ② 文本溢出自动缩排 → 撤销，字号一律继承模板（溢出只报告，由施工单
  缩短文字解决）；③ 多图共用同一 slot 互相重叠 → 等宽分列 + 列内居中；
  ④ 编排器把校验排在渲染之前导致 S6 必挂、交付缺图 → 改为
  渲染→绑定 png/图注（绝对路径，原单留 .pre-bind.json）→校验；
  ⑤ 新增 scripts/visual_probe.py（V1–V5 无渲染器视觉核验 + 版面示意图，
  接入编排器为 result.json C8）；⑥ 新增 scripts/pdf_text.py 栏序文本 +
  verify_evidence 跨栏拼接嫌疑标注（真实双栏论文实测抓出 3 条把左栏句尾
  与右栏句头当原文的假引用）；⑦ norm 补行尾断词折叠、quote 匹配分级
  （exact / hyphen_spacing_normalized）。自测 40/40（含出界、8pt 字号、
  跨栏拼接三类负向用例）。
- v1.7（2026-12-03）：**预算友好架构**——新增 scripts/run_pipeline.py
  编排器，确定性环节收敛为一条命令（模型预算只花在施工单撰写与修正）；
  构建后即刻落 provisional result.json（落实契约 early partial save，
  超时不再整案崩盘）；SKILL.md 关键路径压成 读契约→写施工单→一条命令
  →按摘要修单重跑 四步；图注 10pt 灰字上版（与 V4 核验同源）；
  文本溢出自动缩排（面积比开方缩字号，下限 11/12pt）；修复多图页
  make_picture 引用陈旧 png 路径的潜伏 bug。自测 35/35。
- v1.6（2026-12-03）：工具路径环境变量覆盖（PDFTOTEXT/PDFTOPPM/
  PDFINFO/PDFFONTS/PDFIMAGES/PLAYGROUND_OFFICE_BIN，对接 resources.yaml
  钉住路径，OSError 优雅降级）；扫描件退出码 4（no_text_layer）与
  损坏 PDF 退出码 5（paper_unreadable）+ OCR 降级路径；图表两段式
  流程（--index-only 纯文本索引 + --only 完整标签选择性渲染合并写回，
  未渲染条目标 rendered=false）；zip 条目时间戳固定 1980 纪元
  （同输入重建字节级一致）；页面骨架库（examples/page-skeletons.json
  8 种角色骨架 + references/page-skeletons.md）；run_log.md 命令级
  运行日志约定并入 result.json；自测 31/31。
- v1.5（2026-12-03）：新增 scripts/diff_decks.py（两份 pptx 逐页文本/
  图片 diff，edit 交付核对：ops 未指定页必须 unchanged）；版本协议
  （轮次快照 + 每轮 diff，editing-checklist）；references/
  content-adaptation.md（换受众/换语言/压缩扩写，术语数字锁定）；
  组织方 slide-workorder.json 优先读取规则（mode/slide_count/audience/
  ops 为冻结强约束）；自测新增确定性（同输入双跑字节一致）与
  diff 对应性核验（27/27）；GITHUB_URL.txt 第二行显式指定 SKILL.md。
- v1.4（2026-12-03）：题注续行规则改"同字号+齐题注左缘"（修复
  NeurIPS 宽页边距版式多行题注截断）；高度 <3% 页面的墨迹带不参与
  判向；real-paper-demo 扩为双论文（S2ORC 双栏 12/12 + Transformer
  单栏 9/9，题注定位/方向/横向范围逐项目检全部正确）。
- v1.3（2026-12-03）：双向墨迹探测判定图/题注相对方向（fig_score +
  词密度双判据）；中缝空段数据驱动切分（双栏对象切到题注侧、通栏
  对象保留全宽）；新增 references/evaluation-design.md（创新边界与
  失效模式档案）与 examples/real-paper-demo（真实双栏论文 S2ORC
  12/12 题注逐项目检记录）；failure-catalog 增补双栏与 locale 条目。
- v1.2（2026-12-03）：双栏论文适配——行聚合按水平大间距切段（修复
  行首图注标签被邻栏吞并）；题注标签强制分隔符规则（排除段首引用
  假阳性）；同编号去重；verify_evidence 新增 V4 图注一致性核验
  （caption_mismatch 判 fail）；全部子进程改字节捕获 UTF-8 解码
  （修复 GBK locale 崩溃）。
- v1.1（2026-12-02）：按评分维度补强——新增增益测量规程
  （references/gain-measurement.md）、A/B 对照示例（baseline 侧合成标注）、
  页级金标准格式说明；修复 delete_slides 未清理 notesSlide content-type
  override 的悬空引用问题。
- v1.0（2026-12-02）：首版。双模式（generate/edit）+ 纯标准库 OOXML
  工具包 + 证据逐字核验 + 渲染机械核验 + 合成夹具端到端自测。
