# evaluation-design.md — 创新边界、基线对比与失效模式档案

## 与基线方案的差异（创新点边界）

| 维度 | 基础 Agent 直接生成 | 通用 PPT 库（python-pptx 等） | 本 Skill |
|-|-|-|-|
| 依赖 | 无 | 需安装第三方包（评测容器无网） | 纯标准库 OOXML，零依赖 |
| 预算利用 | 模型请求耗在机械操作上 | 同左 | 编排器一条命令跑完确定性环节，模型预算只花在内容判断 |
| 超时韧性 | 流程末端才组装结果，超时全丢 | 同左 | 构建后即刻落 provisional result.json（partial 先存盘） |
| 模板继承 | 常覆盖/重建母版 | 可用但需手写版式代码 | 只追加 slide/notes/media，母版零改动且机读可复核（untouched_master_parts） |
| 图表来源 | 易编造示意曲线、占位图 | 无此能力 | 论文原图题注定位+墨迹带裁取，只引用不编造 |
| 双栏论文 | 行首标签被邻栏吞并、裁图混入邻栏 | 不涉及 | 分栏切段 + 中缝数据驱动切分 + 通栏自适应 |
| 证据核验 | 数字取整、抄错常见 | 不涉及 | quote 逐字子串 + 数字逐字符 + 图注一致性（V4）三重机械核验 |
| 失败行为 | 报错即止或静默降级 | 抛异常 | 异常目录降级 + 诚实五值 status + uncertainty 明细 |
| 版本可比对 | 多轮后说不清哪版是交付版 | 无 | 轮次快照 + diff_decks 逐页 diff + 交付版显式声明 |
| 重复运行 | 结果随运气波动 | 无 | 同输入双跑字节一致（selfcheck 确定性核验） |

边界声明：本 Skill 不重绘数据图、不做 OCR 取数、不改模板视觉风格；
这三类能力缺失时按 failure-catalog 降级，不越界冒充。

## 失效模式档案（开发实测，均已修复或显式降级）

| 失效模式 | 发现方式 | 处置 |
|-|-|-|
| 双栏行首图注标签被吞 | S2ORC 真实论文 Figure 1 漏检 | split_columns 行切段（v1.2） |
| 段首引用误作题注 | S2ORC "Table 4. On average..." 假阳性 | 标签分隔符强制规则 + 同编号去重（v1.2） |
| 图方向判错（图在题注上方却向下裁） | S2ORC Figure 2 裁到正文 | 双向墨迹探测 + 词密度裁决（v1.3） |
| 裁图混入邻栏对象 | S2ORC Figure 2 裁入左栏 Table 3 | 中缝空段切分 + 通栏保留（v1.3） |
| 通栏表格被误切半 | 初版半页限宽策略 | 中缝墨迹判通栏，全宽保留（v1.3） |
| 多行题注被截断 | Transformer 论文 Table 3 四行题注只收首行 | 续行规则改同字号+齐左缘（v1.4） |
| zip 时间戳致重建字节漂移 | selfcheck 确定性核验（成员内容一致、文件哈希不同） | Pkg.save 固定 1980 纪元时间戳（v1.6） |
| 钉住工具在非 PATH 路径 | resources.yaml 机制 + env 覆盖测试 | 全脚本 env→PATH 解析（v1.6） |
| 扫描件被当成"论文无图" | scanned fixture 测试 | no_text_layer 退出码 4 + OCR 降级（v1.6） |
| 全量裁图浪费渲染预算 | 900s 预算分析 | 两段式 --index-only + --only（v1.6） |
| 残留题注行误导判向 | Figure 3/5 方向被词密度裁决反转 | 带高 <3% 页面不参与判向（v1.4） |
| 删页后悬空 rels/override | PowerPoint 修复提示风险 | delete_slides 全量清理 slide+notes 部件与 override（v1.1） |
| GBK locale 下子进程崩溃 | 本机 Windows 实测 UnicodeDecodeError | 字节捕获 + UTF-8 errors=replace（v1.2） |
| 数字取整（0.847→0.85） | 负向测试 | verify_evidence 判 fail，exit 1 |
| 图注张冠李戴 | 负向测试（Figure 2 配图 1 图注） | V4 caption_mismatch 判 fail |

## 质量增益证据组织

- 机械核验链：validate_workorder（S1–S8）→ build_deck（untouched_master_parts）→
  verify_evidence（逐字+数字+V4 图注）→ check_render（R1–R4）→ build_result（C1–C7）；
- A/B 对照规程见 gain-measurement.md，示例见 examples/ab-compare-demo/
  （baseline 侧合成标注，正式对照须双真实运行）；
- 真实论文压力测试见 examples/real-paper-demo/（12/12 题注、方向与横向范围逐项目检）。
