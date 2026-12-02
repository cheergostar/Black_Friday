#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""O3 基线：7 天全部打 8 折（discount = 0.2）。只用 Python 3.7+ 标准库。

  python baseline.py                                              # → submission_baseline.csv
  python baseline.py --dir <正式盲评包目录> --out final_baseline.csv   # 正式盲评包新 SKU
基线档直接调用同目录 rules.py 的 baseline_tier，与正式评测同一条规则；输出与 sample_submission.csv 相同。
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import TIERS, baseline_tier, validate_constraints, protect_output_paths  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="O3 基线（全部 8 折）")
    ap.add_argument("--dir", default=".", help="放 promo_skus.csv 和 constraints.json 的目录，默认当前目录")
    ap.add_argument("--out", default="submission_baseline.csv")
    ap.add_argument("--safe", action="store_true", help="全部原价，补贴严格为0；独立于全8折计分基准")
    a = ap.parse_args()
    protect_output_paths([a.out], [os.path.join(a.dir, n) for n in (
        "constraints.json", "promo_skus.csv", "history.csv", "sample_submission.csv")])
    with open(os.path.join(a.dir, "constraints.json"), encoding="utf-8") as f:
        cons = json.load(f)
        validate_constraints(cons)
        dates = cons["promo_dates"]
    n = 0
    with open(os.path.join(a.dir, "promo_skus.csv"), newline="", encoding="utf-8") as f, \
            open(a.out, "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g, lineterminator="\n")
        w.writerow(["sku_id", "date", "discount"])
        for r in csv.DictReader(f):
            k = 0 if a.safe else baseline_tier(dict(P0=float(r["orig_price"]), cost=float(r["cost"])))
            for d in dates:
                w.writerow([r["sku_id"], d, "%.1f" % TIERS[k]])
                n += 1
    print("已写入 %s（%d 行）" % (a.out, n))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit("基线生成失败：%s" % exc)
