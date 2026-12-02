# page-gold-standard.md — 页级金标准格式（可复用资源）

页级金标准（page-level gold standard）是对一份演示稿"每页应该是什么"
的确定性描述，用于评审复核与 A/B 对照判分。本 Skill 的
content_map.json 即按此格式产出，可直接复用。

## 每页的金标准字段

| 字段 | 含义 | 判分用途 |
|-|-|-|
| page_no / role | 页序与叙事角色 | 主线是否成立、角色是否覆盖 |
| claim | 页级主张句（≤30 字） | 是否"一页一个主张"而非段落切块 |
| page_texts | 页面要点原文 | 与论文核对是否抄错/取整 |
| figures[].ref / caption | 图表编号与图注原文 | 张冠李戴检查（图注必须与该图裁图同源） |
| source_refs[].quote | 论文原文摘录 | verify_evidence 逐字核验对象 |
| notes | 讲稿/备注 | 是否与页面互补而非重复 |

## 判分规则（机读）

1. 每页 source_refs 非空 → 证据映射存在性；
2. quote 为论文抽取文本子串 → 引用准确性（verify_evidence.py）；
3. 页面数字逐字符出现在原文 → 无取整、无编造；
4. figures[].caption 与 figure_index.json 同编号 caption_text 一致
   → 图注未张冠李戴。

## 样例

`examples/workorder-demo.json`（施工单，合成标注）与自测运行产出的
content_map.json（examples/selfcheck.py 在合成夹具上的真实运行产物）
即为一组页级金标准实例；正式案例的金标准由 Skill 在运行时按同样
格式生成，不随 Skill 预置。
