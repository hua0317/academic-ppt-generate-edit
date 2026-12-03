# evidence-map-protocol.md — 页级证据映射规程

## 原则

页面上的每个数字、每张图、每条图注、每个方法名与结论表述，都必须能回指
论文的具体图、表、章节或数据，且未被改写。

## 映射格式

每页至少一条 source_ref：{kind: figure|table|section|data, ref, locator,
quote}。

- kind=figure/table：ref 为图表号（"Figure 3"），locator 到页码，
  quote 为图注原文（取自 figure_index.json 的 caption_text）；
- kind=section/data：ref 为节名或数据表名，quote 为正文摘录（取自
  paper.txt）。

## 核验（verify_evidence.py，确定性）

- V1 每条 quote 归一化（折叠空白、小写、行尾断词折叠）后必须是论文抽取
  文本的子串；命中模式记入 match_mode：
  - exact：折叠空白后精确子串（首选）；
  - hyphen_spacing_normalized：仅在忽略连字符/空格差异后命中——用于容忍
    PDF 排版痕迹（小型大写字母抽成 "G ROBID"、断词 "publicly-\navailable"），
    数字与字母仍须全部按序出现，防编造能力不变；
- 栏序对照（--column-text，pdf_text.py 产物；栏序覆盖率 ≥90% 时启用）：
  quote 只在朴素抽取文本命中、在栏序文本不命中 → warning
  （quote_across_columns_suspect）。双栏版式的朴素文本会把左栏句尾与
  右栏句头拼成假连续，此类 quote 虽通过逐字比对却不是原文连续句；
  真实论文实测该漏洞可让假引用长至 150 字符，故 quote 必须优先取自
  pdf_text.py 的栏序文本；
- V2/V3 页面文本中的每个数字（含小数、百分数、科学计数）必须逐字符出现
  在原文中；不得取整（0.847≠0.85）、不得改单位、不得改下标；
- 数字只在图面/表格中出现、文本层查不到：降 warning
  （number_only_verifiable_visually），写入 uncertainty，要求页面上
  该数字所挂的 source_ref 指向对应图表；
- V4 图注一致性：页面 figures[].caption 必须与 figure_index.json 同编号
  caption_text 一致，否则判 fail（caption_mismatch）；
- 任何核验失败 = 返工，不得带 fail 交付 success；warning 不阻断交付但
  必须写入 uncertainty 供评审复核。

## 防止的四类错误

1. 抄错/取整：页面数字与原文不一致（核验直接抓出）；
2. 张冠李戴：图 3 的图注配到图 4 的裁图（图注必须取自同一 caption_text）；
3. 张李对调：把他人/基线结果写成本文结果（主张句措辞与原文贡献归属一致，
   基线数字必须标注基线来源）；
4. 跨栏拼接：把双栏左右两侧的半句拼成"原文连续句"（栏序对照标 warning，
   quote 一律从栏序文本取）。
