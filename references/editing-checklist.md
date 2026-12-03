# editing-checklist.md — edit 模式规程：最小改动、可比对、可回退

## 动手之前

1. pptx_inspect.py --deck 体检：记清每页占位符（type/idx）与当前文本；
2. build_deck 自动快照 /app/work/before_snapshot.pptx（回退锚点）；
3. ops 从任务指令逐条翻译，一条指令最多对应一条 op。

## 版本协议（多轮迭代）

- 每轮编辑前快照编号化：/app/work/snapshots/round<N>_before.pptx
  （N 从 1 递增；首轮即 before_snapshot.pptx 的副本）；
- 每轮结束后产出 /app/output/diff_round<N>.json：
  `python /skills/weekly-skill/scripts/diff_decks.py --before round<N>_before.pptx
   --after 当前成品 --out diff_round<N>.json`——逐页文本/图片 diff，
  评审无需打开两份 pptx 即可复核"哪一页改了什么"；
- 交付版必须显式声明：result.json.change_records 写明"交付版 = round<N> 成品"，
  各轮 diff 与快照路径列表，使任何一轮可独立复跑与回退。

## 编辑原则

- 最小改动：只改 ops 指定的形状/图片/页，其余字节不动；
- 只手术 slide / notesSlide / media 部件，母版、版式、主题不动
  （untouched_master_parts 复核）；
- 换文本保留占位符身份（ph type/idx）与版式样式，不新建替代形状顶替；
- 换图按 blip rId 原位替换 media 字节，几何与关系不变；
- 新增页走模板既有版式，仍受页数上限约束。

## 留痕（changes.md 必写）

逐条记录：op、目标页/形状、before（原内容摘要）、after（新内容摘要）、
why（对应哪条任务指令/发现）、回退方式（restore before_snapshot 或反向
op）。多轮修改时每轮一节，注明轮次与时间。

## 回退

- 单 op 回退：从 before_snapshot.pptx 重开，重放除该 op 外的其余 ops；
- 整体回退：before_snapshot.pptx 即交付起点；
- 回退动作本身也记入 changes.md。

## 交付核对

- edit 后 slide_count 与任务一致（增删页后重数）；
- 改动页重新过 verify_evidence（新数字/新主张必须有 source_ref）；
- 改动页过 check_render（页数、字体、边界）；
- diff_decks.py 产出逐页 diff（output/deck_diff.json），改动范围与 ops
  一一对应——ops 未指定的页必须全部 "unchanged"；
- python-pptx 或等效独立解析器能无错打开成品（结构完整性自证）。
