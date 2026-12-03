# result-contract.md — result.json 与 content_map 字段语义

result.json 位于 /app/output，必含 case.json 的 output_contract 列出的全部
字段 + case_id；允许包含下表所列超集字段。本题公开接口（example-input.json）
声明的字段为：case_id、status、editable_source、export_artifact、
content_map、compliance_checks、exceptions。

## 必填字段

| 字段 | 语义 |
|-|-|
| case_id | 逐字照抄 case.json 的 case_id |
| status | 五值之一：success / partial / failed / undetermined / refused。success=全部核验通过；partial=有交付但存在未消解的异常或核验失败；failed=无可交付件；undetermined=输入无法判定；refused=明确拒绝 |
| editable_source | 可编辑演示文件路径（/app/output/presentation.pptx），必须为真实 OOXML 包 |
| export_artifact | 导出 PDF 路径；导出失败为 null 且 status 不得为 success |
| content_map | 页级证据映射文件路径（content_map.json） |
| compliance_checks | 机读核验清单 [{id, desc, pass, detail}]。本 Skill 固定产出 C1–C8：C1 施工单校验、C2 证据逐字核验、C3 构建无错、C4 母版零改动、C5 导出页数一致、C6 字体嵌入与文字边界、C7 溢出估算无告警、C8 无渲染器视觉核验（visual_probe V1–V5） |
| exceptions | 异常清单 [{type, detail, handling}]；无异常为 [] |

## 推荐超集字段（契约允许）

| 字段 | 语义 |
|-|-|
| plan | 页序规划对象（角色序列、每页叙事角色与素材） |
| sources | 底包哈希、施工单与论文文本路径等溯源信息 |
| uncertainty | 裁图不确定性、图面数字警示、渲染降级等 |
| change_records | 改动记录（edit 模式逐 ops：before/after/why）+ changes.md 内容 |
| time_records | 分步耗时 |
| output_contract_satisfied | output_contract 逐字段存在性核对 |

## content_map.json 格式

```json
{
  "case_id": "…", "mode": "generate|edit", "audience": "…",
  "pages": [
    {
      "page_no": 4, "role": "evidence",
      "claim": "页级主张句",
      "page_texts": ["要点1", "要点2"],
      "figures": [{"ref": "Figure 3", "caption": "图注原文"}],
      "source_refs": [
        {"kind": "figure|table|section|data", "ref": "Figure 3",
         "locator": "p.5", "quote": "原文摘录（逐字核验对象）"}
      ],
      "notes": "讲稿/备注全文"
    }
  ]
}
```

规则：quote 必须是论文 pdftotext 抽取文本的逐字子串（归一化后）；
locator 到页码与图表号；notes 不复制页面文字。
