# failure-catalog.md — 异常识别与降级路径

处置通则：识别 → 降级 → 写异常（exceptions + uncertainty）→ 不谎称通过。
任一项无法满足其完成标准时，status 最高只能为 partial。

| 异常 | 识别信号 | 降级路径 |
|-|-|-|
| 论文缺图 | pdf_figures.py 输出 figures=0 | 证据页改用正文要点+原文摘录支撑；exceptions 记 paper_has_no_figures；不放占位图 |
| 图为位图无法取数 | caption 定位正常但无法提取表格数据 | 只引用原图不取数重绘；数字若文本层查不到按 warning 列入 uncertainty |
| 图注定位失败 | FIG_LABEL_RE 无匹配 | 尝试 "Fig."/"表" 变体；仍无则 exceptions 记 caption_not_found，引用整页渲染并标不确定性 |
| 裁区异常 | 墨迹带 <4% 或 >85% 页面积 | 保留启发式裁区，uncertainty 记录，图仍可用 |
| 模板缺失 | /input 无 target-template.pptx | make_bare_template.py 生成最小模板；exceptions 记 template_missing |
| 模板槽位不足 | 版式无 body 占位符 | 合并要点优先；必须时加自由 textbox（不改占位符样式），记录 exception |
| 起始稿缺失（edit） | mode=edit 但无 starting-deck.pptx | 不虚构起始稿：改按 generate 从模板成稿，exceptions 记 starting_deck_missing，status=partial |
| 字体缺失 | pdffonts 显示未嵌入或容器无模板字体 | 不改 pptx 字体名（保模板继承）；按 font-discovery 记录；check_render R2 留证 |
| 页数超限 | 施工单页数 > slide_count | 按优先级裁剪：先合并背景页、再删次要支撑页，主证据页不动；改动写 changes.md |
| 备注与页面重复 | validate S7 失败 | 重写备注为过渡+强调+备询证据，修到 pass |
| 导出失败/超时 | soffice 缺失、非零退出、超时 | 交付 editable_source，status=partial，exceptions 记 export_failed；不伪造 PDF |
| 页数不一致 | check_render R1 失败 | 排查 pptx 注册残留（stale rels/override）；修后重导 |
| PDF 加密/损坏 | pdftotext 非零退出 | exceptions 记 paper_unreadable，status=undetermined，请人工补料 |
| 预算将尽 | 剩 120s | 停止新改动，落盘当前成果 + partial result.json，未完成项写 exceptions |
