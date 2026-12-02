#!/usr/bin/env python3
"""格式/毛利检查与可选销量辅助检查；不提供正式需求预测。只依赖标准库。"""
import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules as R

KIND = {"unknown": "对不上", "duplicate": "重复",
        "bad_tier": "折扣不合法", "margin": "毛利不足", "missing": "缺失"}


def load_batch(directory):
    with open(os.path.join(directory, "constraints.json"), encoding="utf-8") as f:
        cons = json.load(f)
    R.validate_constraints(cons)
    with open(os.path.join(directory, "promo_skus.csv"), newline="", encoding="utf-8") as f:
        skus = [dict(sku_id=r["sku_id"], P0=float(r["orig_price"]), cost=float(r["cost"]),
                     promo_stock=int(r["promo_stock"])) for r in csv.DictReader(f)]
    return skus, cons


def read_exp_sales(path):
    """有此列时每条物理数据行都要求有限非负；第一行占格，重复行不得覆盖。"""
    out, errors = {}, []
    for ln, r in R.csv_rows(path):
        if "exp_sales" not in r:
            return None, []
        key = (r.get("sku_id", ""), r.get("date", ""))
        try:
            val = float(r.get("exp_sales", ""))
            if not math.isfinite(val) or val < 0:
                raise ValueError
        except (ValueError, TypeError):
            errors.append("第%d行 exp_sales 必须为有限非负数" % ln)
            val = None
        out.setdefault(key, val)
    return out, errors


def main():
    ap = argparse.ArgumentParser(description="O3 格式与毛利检查；PASS不代表预算可行")
    ap.add_argument("sub")
    ap.add_argument("--dir", default=".")
    a = ap.parse_args()
    skus, cons = load_batch(a.dir)
    notes = []
    data = R.submission_bytes(a.sub)
    tiers, issues, n_bad, zero = R.read_submission(data, skus, cons["promo_dates"], notes, reject_unknown_batch=True)
    for ln, kind, msg in notes[:30]:
        print("[ERROR] %s %s：%s" % ("第%d行" % ln if ln else "", KIND[kind], msg))
    if len(notes) > 30:
        print("... 共%d条诊断" % len(notes))
    print("诊断计数：%s" % json.dumps(issues, ensure_ascii=False))
    print("按评测规则：%d 处问题，行级扣分 %.1f（诊断条数不等于扣分问题数）" % (
        n_bad, min(R.ROW_CAP, R.ROW_PENALTY * n_bad)))
    print("毛利不足 SKU 数：%d" % len(zero))
    fmt_ok = n_bad == 0 and not zero
    print("格式与毛利：%s" % ("PASS" if fmt_ok else "FAIL"))

    q, errors = read_exp_sales(data)
    aux_ok = True
    if q is None:
        print("预算辅助检查：NOT_CHECKED（未提供exp_sales）")
    else:
        for s in skus:
            for day in cons["promo_dates"]:
                if (s["sku_id"], day) not in q:
                    errors.append("缺少%s %s的exp_sales" % (s["sku_id"], day))
        aux_ok = not errors
        if errors:
            print("预算辅助检查：FAIL（非法或缺失销量；不输出不完整估算）")
            for msg in errors[:10]:
                print("[ERROR] " + msg)
        else:
            # exp_sales是预期实际销量，可有小数；超出库存时不静默截断，以免错误预测看起来预算安全。
            est, over_stock = 0.0, []
            for s in skus:
                qty = [q[(s["sku_id"], d)] for d in cons["promo_dates"]]
                if sum(qty) > s["promo_stock"] + 1e-6:
                    over_stock.append(s["sku_id"])
                for i, val in enumerate(qty):
                    est += (s["P0"] - R.price_of(s["P0"], R.TIERS[tiers[s["sku_id"]][i]])) * val
            if not math.isfinite(est):
                aux_ok = False
                print("预算辅助检查：FAIL（销量数值过大，估算溢出）")
            elif over_stock:
                aux_ok = False
                print("预算辅助检查：FAIL（%d个SKU的7天exp_sales超过库存；不自动截断）" % len(over_stock))
            else:
                metrics = R.budget_metrics(est, cons["subsidy_budget"])
                aux_ok = metrics["over_budget"] == 0
                print("按你的 exp_sales 粗估补贴：%.2f / 名义预算 %.2f，名义超支 %.2f" % (
                    est, cons["subsidy_budget"], metrics["nominal_over_budget"]))
                print("模拟容差 %.2f；判定上限 %.2f；计罚超支 %.2f" % (
                    metrics["budget_tolerance"], metrics["budget_limit"], metrics["over_budget"]))
                print("预算辅助检查：%s（仅基于你的销量预测）" % ("ESTIMATE_WITHIN" if aux_ok else "ESTIMATE_OVER"))
    # 任意销量下，SKU累计销量不超过总库存，补贴不超过库存×七天最大单件补贴。
    bound = sum(s["promo_stock"] * max(s["P0"] - R.price_of(s["P0"], R.TIERS[k])
                                       for k in tiers[s["sku_id"]]) for s in skus)
    print("库存全售补贴上界：%.2f / 名义预算 %.2f / 判定上限 %.2f（%s）" % (
        bound, cons["subsidy_budget"], cons["subsidy_budget"]+R.BUDGET_TOLERANCE,
        "名义预算安全上界" if bound <= cons["subsidy_budget"] else
        "容差范围内安全上界" if bound <= cons["subsidy_budget"]+R.BUDGET_TOLERANCE else "无法仅凭上界保证预算"))
    print("PASS仅代表格式与毛利通过；未检查隐藏需求、正式GMV或正式预算。exp_sales不是官方销量。")
    print("结果：%s" % ("PASS（格式与毛利；预算未获官方验证）" if fmt_ok and aux_ok else "FAIL"))
    return 0 if fmt_ok and aux_ok else 1


def hint(msg):
    """只补充常见原因，不改变判定。"""
    if "空表头" in msg:
        return "常见原因：用pandas导出时没加index=False，第一列是空表头的行号。请用 df.to_csv(path, index=False)。"
    if "INVALID_BATCH" in msg:
        return ("常见原因：①把开发包（P开头）的表拿到正式包（N开头）检查或提交；"
                "②用Excel打开后另存，日期变成2025/11/22，必须是YYYY-MM-DD。")
    if "字段数超过表头" in msg:
        return "常见原因：行尾多了逗号，或某一行比表头多出一列。"
    return ""


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, csv.Error) as exc:
        extra = hint(str(exc))
        sys.exit("检查失败：%s%s" % (exc, "\n" + extra if extra else ""))
