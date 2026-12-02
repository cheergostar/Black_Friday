#!/usr/bin/env python3
"""公开开发场景评测，完整输出GMV/补贴/超预算/得分；不计正式成绩。"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_submission import load_batch, hint
from evaluation_core import Simulator, evaluate, validate_scenario, report
import rules as R


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sub")
    ap.add_argument("--dir", default=".", help="开发包目录；不支持正式批新SKU")
    ap.add_argument("--out", type=Path, help="输出详细JSON，含逐日指标")
    ap.add_argument("--reps", type=int, default=2000, help="默认2000；快速调试可设200，限1–2000")
    ap.add_argument("--traffic", type=float, default=1.0, help="需求整体乘数，如0.8/1/1.2，仅作压力测试")
    ap.add_argument("--seed", type=int, help="可选开发种子；不影响正式私有种子")
    a = ap.parse_args()
    if a.out:
        if a.out.suffix.lower() != ".json":
            raise ValueError("--out必须是.json文件")
        R.protect_output_paths([a.out], [a.sub, *[Path(a.dir)/n for n in (
            "constraints.json", "promo_skus.csv", "history.csv", "sample_submission.csv", "development_scenario.json")]])
    fn = os.path.join(a.dir, "development_scenario.json")
    if not os.path.isfile(fn):
        raise ValueError("此目录没有公开开发场景；正式批只支持格式与毛利检查，不能本地获取正式分数")
    skus, cons = load_batch(a.dir)
    with open(fn, encoding="utf-8") as f:
        scenario = json.load(f)
    if scenario.get("batch") != "development":
        raise ValueError("仅允许公开开发场景")
    validate_scenario(scenario, skus, cons)
    sim = Simulator(scenario, reps=a.reps, seed=a.seed, traffic=a.traffic)
    result = evaluate(sim, a.sub)
    print(report(result, "开发自测（不计正式成绩）"))
    result.update(mode="development_only", reps=a.reps, traffic=a.traffic,
                  seed=scenario["seed"] if a.seed is None else a.seed)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
    print("以上仅为公开开发场景结果。正式批为新SKU、新参数、私有种子；开发预算内不保证正式预算内。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, csv.Error) as exc:
        extra = hint(str(exc))
        sys.exit("评测失败：%s%s" % (exc, "\n" + extra if extra else ""))
