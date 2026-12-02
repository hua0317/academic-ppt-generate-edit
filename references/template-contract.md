# template-contract.md — 模板槽位纪律与字体策略

## 不可触碰清单

generate 与 edit 两种模式下，以下部件**一律不得改写**：

- ppt/slideMasters/*（母版：字体层级、配色、页脚、背景）
- ppt/slideLayouts/*（版式：占位符位置与样式）
- ppt/theme/*（主题：schemeClr 配色、major/minor 字体方案）

build_report.json 的 untouched_master_parts（before/after 对比）是复核证据；
任何 master 部件变化 = 失败，返工重做。

## 槽位纪律

- 标题、正文必须放进版式对应占位符（ph type=title/ctrTitle/body），
  坐标从版式继承（不手写 xfrm），保证与模板字号层级、页脚样式一致；
- 模板自带样例页不属于母版资源，generate 模式先删除并留痕（保证
  slide_count 精确）；
- 占位符不足（如正文框只有 1 个而素材要双栏）时：合并要点优先于新建
  自由形状；必须新建时只加自由 textbox/pic，不得改占位符样式；
- 页脚、日期、页码交给母版体系，不在页面里手写。

## 字体策略

- 新文本 run 不写 typeface，不写 sz：字号层级由版式/母版 txStyles 决定，
  主题字体自动继承（latin/ea 由 theme fontScheme 给出）；
- 兜底策略 <a:normAutofit/>（溢出收缩）开启，但**不能依赖它掩盖超装**——
  构建期用 estimate_overflow（按盒宽/字号估算行数）预警，超装就拆页或
  减字；
- 导出后 check_render R2 确认全部字体嵌入；缺字体（如容器无 Microsoft
  YaHei）时不在 pptx 里改名，而是写异常并按 resources.yaml 的
  font-discovery 结果记录。

## 图片纪律

- 只引用原图（论文 PDF 裁取 PNG），noChangeAspect=1，等比缩放居中，
  不裁切、不拉伸；
- 图注文字从 caption_text 原样取得；
- edit 模式换图按 blip rId 原位替换 media 字节——几何、关系、母版全不动。
