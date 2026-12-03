# real-paper-demo — 真实论文抽取记录（真实运行，非合成）

两篇正式出版论文 PDF 的真实抽取测试（2026-12-03，本 Skill v1.4）：

| 论文 | 版式 | 页数 | 图/表题注 |
|-|-|-|-|
| S2ORC（Lo et al., ACL 2020） | A4 **双栏** | 15 | 12（Figure 1–4、Table 1–9，编号不连续为原文如此） |
| Attention Is All You Need（Vaswani et al., NeurIPS 2017） | letter **单栏** | 15 | 9（Figure 1–5、Table 1–4） |

运行：

```
python scripts/pdf_figures.py --pdf <paper>.pdf --outdir figs \
    --index figure_index.json --dpi 150
```

`figure_index-s2orc.json`、`figure_index-transformer.json` 为真实输出
（裁图为二进制 PNG，按平台白名单不随包携带；JSON 记录页码、题注原文、
方向判定、裁盒像素坐标与不确定项）。

## 结果（逐项目检核实）

| 指标 | S2ORC（双栏） | Transformer（单栏） |
|-|-|-|
| 题注定位 | 12/12 | 9/9 |
| 假阳性 | 0（段首引用 "Table 4. On average..." 被排除） | 0 |
| 题注完整性 | 多行题注完整（字号+齐左缘续行规则） | 同左（Table 3 四行题注完整） |
| 方向判定 | 12/12（fig_score+词密度双判据） | 9/9 |
| 横向范围 | 栏内对象 10 例正确切栏、通栏 2 例保留全宽 | 单栏全宽自适应 |
| 裁图质量 | 抽查 Figure 1/2、Table 5/6 完整无正文混入 | 抽查 Figure 3、Table 3 完整无正文混入 |

## 该测试驱动的改进（v1.2 → v1.4）

1. 行聚合按水平大间距切段（>15pt），修复双栏同行标签被吞（v1.2）；
2. 标签后强制 :/./： 或接大写词，排除段首引用假阳性（v1.2）；
3. 同编号去重（冒号优先 + dup_note）（v1.2）；
4. 全部子进程字节捕获 UTF-8 解码，修复 GBK locale 崩溃（v1.2）；
5. 双向墨迹探测（fig_score=墨迹行占比×平均最长连续墨迹段，除以词密度
   因子）判定图在题注上方/下方，模糊时按词密度裁决（v1.3）；
6. 中缝空段数据驱动切分（≥16px 竖向空带+栏宽题注→切题注侧），
   通栏对象中缝有墨迹自动保留全宽（v1.3）；
7. 题注续行规则改为"同字号（行高差 ≤25%）+ 齐题注左缘"，弃用 60pt
   绝对阈值（修复 NeurIPS 宽页边距版式题注截断）（v1.4）；
8. 高度 <3% 页面的墨迹带不参与判向（残留题注行/页脚不再误导）（v1.4）。

不确定项处理：方向/切分模糊时仍交付，但逐条写入 uncertainty 字段，
由 result.json 的 uncertainty.figure_crops 汇总呈现，不静默。
