# ab-compare-demo — 使用增益对照示例（**示例，非正式对照结果**）

本目录演示 references/gain-measurement.md 定义的 A/B 对照记录格式：

- `skill-session.json`：本 Skill 在合成夹具上的**真实**自测数据
  （取自 examples/selfcheck.py 2026-12-02 运行，24/24 PASS）；
- `baseline-session.json`：**合成示例数据**，模拟一个无 Skill 基础 Agent
  的典型失败模式（整段粘贴、数字取整、占位图、母版被覆盖），
  **不是真实运行结果**，仅用于展示记录格式与 delta 计算方式；
- `delta.json`：由两份会话数据机械计算的对照差值。

正式对照必须 A/B 两组都来自真实运行并附会话日志；本目录的 baseline
侧为合成标注，不得作为正式增益证据引用。
