# page-planning-protocol.md — 主线提取与页级规划规程

## 主线提取（先于任何排版）

从论文抽取四元组：研究问题（缺口）、核心做法、关键证据、结论与限制。
方法：先读摘要与结论，再读图表题注与各节首段；把论文自己的贡献声明
（"We propose / 本文提出"）作为主线锚点，不按段落顺序搬运。

## 叙事角色与页序

角色枚举：title → context/question → method → evidence/result →
discussion → limitations → conclusion/takeaway（ack 可选）。
硬约束：title、context 或 question、method 或 evidence、conclusion 或
takeaway 四类角色至少各一页（生成模式强制，edit 模式提示）。

- 关键证据页（主图、主表）单独占页，不与方法页合并；
- 多图时按论证顺序出场：先验证趋势（Figure 1 类），再横向对比
  （Figure 2 类），再消融/敏感性；
- 限制（limitations）不藏进讨论页末尾——有独立主张时单独成页。

## 页级主张句与信息密度

- title 是主张句而非栏目名：写"验证曲线：R2 达 0.847，优于 LSTM"，
  不写"实验结果"；≤30 字；
- bullets ≤5 条，每条 ≤20 字，只写名词短语+关键数字，不抄整句；
- 每页图 ≤2 张；一张大图占主区时，要点压缩到 3 条；
- 备注（讲稿）= 过渡（从上一页怎么来）+ 强调点（这页只讲一件事）+
  备询证据（被问到时引哪条 source_ref）。≥30 字，不重复页面文字。

## 受众与时间

audience 影响取舍：导师组会侧重方法与证据链，评审侧重贡献与对比，
同行侧重可复现细节。time_limit_min 换算：每页 60–90 秒，超出即合并次要页。

## 规划产物

/app/work/plan.json：{audience, time_limit_min, slide_count,
pages: [{no, role, claim, figures, rationale}]}——rationale 一句话说明该页
为什么存在、为什么在这个位置。
