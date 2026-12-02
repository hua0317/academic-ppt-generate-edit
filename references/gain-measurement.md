# gain-measurement.md — 使用增益的公平对照测量规程

评分依据是"相同论文输入、相同模板和相同运行条件下，加载成果后页面质量
相比基础 Agent 是否提升"以及"是否减少返工页数、重排次数、导出复查轮次
或整体人工修改量"。增益必须可复算，文字自述不作数。

## 对照设置（公平性四同）

1. 同输入：同一篇论文/材料、同一 target-template.pptx；
2. 同约束：同一 slide_count、audience、language、time_limit；
3. 同预算：同一模型请求数与墙钟上限；
4. 同判据：同一份核验脚本与评分口径。

A 组（基础 Agent）：不加载本 Skill，仅给任务说明；B 组（Skill Agent）：
按 SKILL.md 流程运行。两组会话日志均保留。

## 质量指标（机读，逐页）

| 指标 | 测量方式 | 期望方向 |
|-|-|-|
| 页数符合率 | 实际页数 / slide_count | =1 |
| 证据逐字率 | verify_report.quotes_verbatim / quotes_total | B > A |
| 数字错误数 | verify_report.failures 中 number_not_in_source 计数 | B < A |
| 母版零改动 | build_report.untouched_master_parts.identical | B=true |
| 渲染缺陷数 | render_check 中 R1–R4 失败项数 | B < A |
| 备注覆盖率 | 有 notes 且 ≥30 字且不重复页面文字的页数比例 | B > A |

## 效率指标

| 指标 | 测量方式 | 期望方向 |
|-|-|-|
| 端到端耗时 | 会话起止时间戳 | B ≤ A |
| 返工页数 | 交付后被人工要求重做的页数（评审记录） | B < A |
| 重排次数 | 页序被推翻重排的轮次 | B < A |
| 导出复查轮次 | 导出失败后重试次数（render_report 记录） | B < A |
| 人工修改量 | 交付后人工编辑的形状/页数 | B < A |

## 记录格式（delta.json）

```json
{
  "case_id": "…", "same_inputs": true, "same_template": true,
  "same_budget": true, "same_metrics": true,
  "quality": {"页数符合率": {"A": 1.0, "B": 1.0}, "…": {}},
  "efficiency": {"端到端耗时_s": {"A": null, "B": null}},
  "delta_summary": "逐项 A/B 数值与差值；null 表示该次未测量",
  "provenance": {"skill_session": "…jsonl", "baseline_session": "…jsonl",
                  "note": "baseline 为合成示例时必须显式标注"}
}
```

规则：A 组数据必须来自真实基础 Agent 运行；拿不到真实对照时，
示例文件必须显式标注 synthetic/示例，不得冒充正式对照结果
（见 examples/ab-compare-demo/ 的标注方式）。
