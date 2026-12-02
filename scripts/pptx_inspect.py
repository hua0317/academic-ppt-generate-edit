#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pptx_inspect.py — 模板 / 起始稿体检，输出 JSON 报告。

用法：
  python pptx_inspect.py --template /input/target-template.pptx \
      --deck /input/starting-deck.pptx --out /app/work/inspect_report.json

报告内容：slide 尺寸、主题字体（major/minor）、版式清单与占位符槽位
（类型、idx、坐标盒）、已有页文本摘要、notesMaster 有无。
该报告是 workorder 槽位选择与模板继承核验的事实依据。
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_kit  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    report = {"tool": "pptx_inspect", "time": datetime.datetime.utcnow().isoformat() + "Z",
              "template": None, "deck": None}
    for key, path in (("template", args.template), ("deck", args.deck)):
        if not path:
            continue
        if not os.path.exists(path):
            report[key] = {"error": "file not found: %s" % path}
            continue
        info = pptx_kit.inspect_package(path)
        # 版式槽位摘要（去掉过深的盒信息以外的噪音）
        report[key] = info
        report[key]["exists"] = True
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"written": args.out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
