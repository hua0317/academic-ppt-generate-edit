# page-skeletons.md — 页面骨架库使用规程

页面骨架（page skeleton）是"某类叙事角色的页面长什么样"的可复用
模板：规定槽位语义、证据要求与讲稿功能，不含任何具体论文内容。
定义见 examples/page-skeletons.json（8 种角色骨架）。

## 与施工单的关系

```
骨架（角色级模板） → 实例化（填入事实表内容） → workorder 页 → 构建
```

- 规划页序时先选骨架序列（如 10 页组会稿：sk-title → sk-context →
  sk-question → sk-method → sk-evidence×2 → sk-ablation → sk-limitations
  → sk-conclusion），再逐页实例化；
- workorder.slides[].skeleton_id 记录所用骨架，content_map 可溯源
  "该页骨架 → 实例化内容 → 论文证据"三层；
- 骨架不豁免任何约束：实例化结果仍须过 validate S1–S8（密度、证据、
  备注），骨架只是起点不是护身符。

## 复用与扩展

- 他人可直接复用 page-skeletons.json 驱动自己的页序规划；
- 新增角色骨架：在 JSON 中按同 schema 追加（id/role/purpose/slots/
  evidence/notes_fn），无需改代码；
- 骨架选择与合并规则（页数不足时先合并 context+question、evidence
  多图分页）见 page-planning-protocol.md。
