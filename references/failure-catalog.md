# failure-catalog.md — 异常识别与降级路径

处置通则：识别 → 降级 → 写异常（exceptions + uncertainty）→ 不谎称通过。
任一项无法满足其完成标准时，status 最高只能为 partial。

| 异常 | 识别信号 | 降级路径 |
|-|-|-|
| 论文缺图 | pdf_figures.py 输出 figures=0 | 证据页改用正文要点+原文摘录支撑；exceptions 记 paper_has_no_figures；不放占位图 |
| 图为位图无法取数 | caption 定位正常但无法提取表格数据 | 只引用原图不取数重绘；数字若文本层查不到按 warning 列入 uncertainty |
| 图注定位失败 | FIG_LABEL_RE 无匹配 | 尝试 "Fig."/"表" 变体；仍无则 exceptions 记 caption_not_found，引用整页渲染并标不确定性 |
| 裁区异常 | 墨迹带 <4% 或 >85% 页面积 | 保留启发式裁区，uncertainty 记录，图仍可用 |
| 双栏：行首图注标签被邻栏正文吞并 | find_captions 漏检某编号（真实双栏论文 v1.2 实测） | 行聚合按 >15pt 水平间距切段，标签段独立成行 |
| 双栏：图方向判错（裁到正文） | 裁图含大段正文；词密度复核可发现 | 双向墨迹探测 + 词密度裁决；模糊项写 uncertainty 后交付 |
| 双栏：裁图混入邻栏内容 | 带内中部存在 >=16px 无墨迹竖带且题注为栏宽 | 中缝数据驱动切分到题注侧；通栏对象（中缝有墨迹）保留全宽 |
| 段首引用误作题注 | "Table 4. On average..." 进入 figure_index | 标签后强制 :/./： 或接大写词；同编号去重（冒号优先 + dup_note） |
| 多行题注被截断 | 宽页边距版式（NeurIPS 82pt）续行被绝对阈值误杀 | 续行规则改"同字号+齐题注左缘"（v1.4 实测修复） |
| 残留题注行误导图方向 | 题注下方小带词密度为 0 致判向反转 | 带高 <3% 页面不参与判向（v1.4） |
| 子进程输出在非 UTF-8 locale 崩溃 | Windows GBK 控制台 UnicodeDecodeError | 字节捕获后 UTF-8 errors=replace 解码（全部脚本统一） |
| 双栏跨栏拼接假引用通过逐字核验 | 栏序对照：quote 只在朴素文本命中（warning quote_across_columns_suspect）；真实论文实测 3 条、最长 150 字符 | quote 一律从 pdf_text.py 栏序文本取；覆盖率 <90% 时停用该判定避免误报 |
| 图注遮挡正文（v1.7 掉分主因） | visual_probe V2 墨迹重叠比 1.00 | 图注 12pt、挂图下方、按宽度两行截断；构建后立即跑 visual_probe，硬缺陷写 exceptions 并压 status≤partial |
| 字号被缩到投影不可读 | visual_probe V3 判 fail（正文 <11pt；图注 <10pt） | 撤销自动缩排，字号一律继承模板；溢出只报告，由施工单缩短文字解决 |
| 多图页各图重叠 | visual_probe V5b 图压图/图压文字 | 多图按等宽分列 + 列内居中，图注高度预留 |
| 编排器先校验后渲染 → S6 必挂 | validate_workorder 报 missing figure png（真实案例图未渲染） | 步骤顺序改为 渲染→绑定 png/图注→校验；自测断言强制该顺序 |
| 施工单 png 相对路径致假缺失 | S6 按施工单目录解析相对路径 | bind_figures 统一写绝对路径；原单备份 .pre-bind.json |
| 模板缺失 | /input 无 target-template.pptx | make_bare_template.py 生成最小模板；exceptions 记 template_missing |
| 模板槽位不足 | 版式无 body 占位符 | 合并要点优先；必须时加自由 textbox（不改占位符样式），记录 exception |
| 起始稿缺失（edit） | mode=edit 但无 starting-deck.pptx | 不虚构起始稿：改按 generate 从模板成稿，exceptions 记 starting_deck_missing，status=partial |
| 字体缺失 | pdffonts 显示未嵌入或容器无模板字体 | 不改 pptx 字体名（保模板继承）；按 font-discovery 记录；check_render R2 留证 |
| 页数超限 | 施工单页数 > slide_count | 按优先级裁剪：先合并背景页、再删次要支撑页，主证据页不动；改动写 changes.md |
| 备注与页面重复 | validate S7 失败 | 重写备注为过渡+强调+备询证据，修到 pass |
| 导出失败/超时 | soffice 缺失、非零退出、超时 | 交付 editable_source，status=partial，exceptions 记 export_failed；不伪造 PDF |
| 页数不一致 | check_render R1 失败 | 排查 pptx 注册残留（stale rels/override）；修后重导 |
| PDF 加密/损坏 | pdftotext 非零退出 | exceptions 记 paper_unreadable，status=undetermined，请人工补料 |
| 扫描件/图片型 PDF（无文本层） | pdf_figures 退出码 4（no_text_layer，全文词数 <20） | ① 用 resources.yaml 钉住的 ocr-tool 对论文 OCR → 文本层 → 重跑 pdftotext/pdf_figures；② OCR 不可用：图表改按整页渲染引用（full_page_png），页面主张只能来自任务说明，quote 核验标注 quote_not_verifiable_visually，status 最高 partial，exceptions 记 paper_scanned |
| 预算将尽 | 剩 120s | 停止新改动，落盘当前成果 + partial result.json，未完成项写 exceptions |
