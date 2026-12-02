#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""O3 评分规则（只用 Python 3.7+ 标准库）：折扣档、价格取整、毛利判断、提交校验、得分公式。

开发评测、正式盲评和学生包里的 check_submission.py / baseline.py 都 import 本文件。
  得分 = 100 × (GMV − 1000 × 超过预算判定上限的补贴 − 基线 GMV) / 基线 GMV − 行级扣分
  - GMV、补贴按评测模拟的期望值计；预算是7天合计、不分天；判定上限=名义预算+2000美元模拟容差。基线 = 全部 SKU 7 天都打 8 折。
  - 某 SKU 任一天交的档毛利率 < 5%：照交的档成交（补贴、库存照算），该 SKU 7 天 GMV 记 0。
  - 缺失、档位不合法的格按原价（不打折）计入，每格扣 0.1；重复行、对不上的多余行每行扣 0.1；行级扣分上限 20。
"""
import csv
import io
import json
import math
import os
from pathlib import Path

TIERS = (0.0, 0.1, 0.2, 0.3, 0.5)
BASE_TIER = 2           # 基线 8 折（得分的分母和参照）
FALLBACK_TIER = 0       # 缺失、档位不合法的格按原价计入
MIN_MARGIN = 0.05
OVERSPEND = 1000.0      # 超过预算判定上限的补贴 × 1000 从 GMV 里扣
BUDGET_TOLERANCE = 2000.0  # 公开的模拟容差，两批统一；超过预算+容差的部分计罚
BUDGET_ROUNDOFF_EPS = 1e-6  # 美元，仅消除浮点尾差；不处理蒙特卡洛抽样误差
MAX_SUBMISSION_BYTES = 2 * 1024 * 1024
ROW_PENALTY, ROW_CAP = 0.1, 20.0


class SubmissionBatchError(ValueError):
    code = "INVALID_BATCH"


def submission_bytes(source):
    """有界读取后固定原始字节；正式评测的哈希和决策解析使用同一份快照。"""
    if isinstance(source, bytes):
        data = source
    else:
        with open(source, "rb") as f:
            data = f.read(MAX_SUBMISSION_BYTES + 1)
    if len(data) > MAX_SUBMISSION_BYTES:
        raise ValueError("CSV超过2MiB（2,097,152字节）")
    return data


def csv_rows(source):
    """严格CSV解析；忽略全空白记录，拒绝重复/空表头及多出的无表头字段。"""
    text = submission_bytes(source).decode("utf-8-sig")
    with io.StringIO(text, newline="") as f:
        rd = csv.DictReader(f, strict=True)
        cols = [x.strip() for x in (rd.fieldnames or [])]
        if len(cols) != len(set(cols)) or any(not x for x in cols):
            raise ValueError("CSV不允许重复或空表头")
        if not {"sku_id", "date", "discount"} <= set(cols):
            raise ValueError("提交文件必须包含列sku_id,date,discount")
        for row in rd:
            if None in row:
                raise ValueError("第%d行字段数超过表头列数" % rd.line_num)
            row = {k.strip(): (v or "").strip() for k, v in row.items()}
            if not any(row.values()):
                continue
            yield rd.line_num, row


def protect_output_paths(outputs, inputs):
    """输出不得覆盖输入或彼此覆盖；同时检查软链接、硬链接和大小写别名。"""
    checked = [Path(p).resolve() for p in inputs if p is not None]
    for name in outputs:
        if name is None:
            continue
        p = Path(name).resolve()
        for q in checked:
            if os.path.normcase(str(p)) == os.path.normcase(str(q)) or (
                    p.exists() and q.exists() and os.path.samefile(p, q)):
                raise ValueError("输出路径与输入或其他输出重合，拒绝覆盖：%s" % name)
        checked.append(p)


def validate_constraints(cons):
    """JSON中数值型规则必须与实现一致；不允许改JSON后静默使用旧常量。"""
    required = {"discount_tiers": list(TIERS), "min_gross_margin": MIN_MARGIN,
                "overspend_multiplier": OVERSPEND, "row_penalty_per_issue": ROW_PENALTY,
                "row_penalty_cap": ROW_CAP, "budget_tolerance": BUDGET_TOLERANCE,
                "budget_roundoff_epsilon": BUDGET_ROUNDOFF_EPS}
    for key, value in required.items():
        if cons.get(key) != value:
            raise ValueError("constraints.json 的 %s=%r 与 rules.py 的 %r 不一致" % (key, cons.get(key), value))
    budget = cons.get("subsidy_budget")
    if not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget <= 0:
        raise ValueError("subsidy_budget 必须有限且大于0")
    dates = cons.get("promo_dates", [])
    if len(dates) != 7 or len(set(dates)) != 7:
        raise ValueError("promo_dates 必须是7个不重复日期")


def price_of(P0, disc):
    """售价 = 原价 × (1 − 折扣)，按分四舍五入（整数分运算：29.99 打 5 折 = 15.00）。"""
    c = int(round(P0 * 100))
    k = int(round((1 - disc) * 10000))
    return ((c * k + 5000) // 10000) / 100.0


def margin_ok(P0, cost, disc):
    """毛利率 (售价 − 成本)/售价 ≥ 5%，按整数分精确比较。"""
    p = int(round(price_of(P0, disc) * 100))
    c = int(round(cost * 100))
    return (p - c) * 100 >= int(round(MIN_MARGIN * 100)) * p


def baseline_tier(sku):
    """基线档：8 折（不可行时取更浅的最深可行档；发布数据里 8 折全部可行）。"""
    k = BASE_TIER
    while k > 0 and not margin_ok(sku["P0"], sku["cost"], TIERS[k]):
        k -= 1
    return k


def read_submission(path, skus, dates, notes=None, reject_unknown_batch=False):
    """读取并校验提交。返回 (tiers, issues, n_bad, zero_gmv)，tiers = {sku_id: [档位下标] × 7}。
    同一 (sku_id, date) 只认第一行；缺失、档位不合法的格按原价计入。
    毛利不足的格照交的档计入（补贴、库存照算），该 SKU 进 zero_gmv（排好序的 sku_id 列表），7 天 GMV 记 0，不算行级问题。
    n_bad = 回退格数 + 重复行 + max(0, 对不上行数−缺失格数)。
    写错SKU或日期的行与其造成的缺失格合计一处。整份CSV无法解析则无效。
    notes: 传入 list 时追加 (行号, 问题类型, 说明)，缺失格的行号记 0，供 check_submission.py 打印。"""
    by = {s["sku_id"]: s for s in skus}
    day = {d: i for i, d in enumerate(dates)}
    tiers = {sid: [None] * len(dates) for sid in by}
    seen, zero = set(), set()
    issues = {"unknown": 0, "duplicate": 0, "bad_tier": 0, "margin": 0, "missing": 0, "fallback": 0}

    def note(ln, kind, msg):
        issues[kind] += 1
        if notes is not None:
            notes.append((ln, kind, msg))

    for ln, row in csv_rows(path):
        sid, d = row.get("sku_id"), row.get("date")
        if sid not in by or d not in day:
            note(ln, "unknown", "sku_id=%s date=%s 不在参促 SKU × 大促 7 天（%s 至 %s）里" % (sid, d, dates[0], dates[-1]))
            continue
        if (sid, d) in seen:
            note(ln, "duplicate", "(%s, %s) 已出现过，只认物理第一行" % (sid, d))
            continue
        # 已知SKU和日期的第一条物理数据行立即占格，哪怕折扣无法解析。
        seen.add((sid, d))
        try:
            x = float(row.get("discount"))
            if not math.isfinite(x):
                raise ValueError
        except (TypeError, ValueError):
            note(ln, "bad_tier", "discount 无法解析为有限合法档：sku_id=%s date=%s discount=%s" % (sid, d, row.get("discount")))
            continue
        k = [j for j, t in enumerate(TIERS) if abs(x - t) < 1e-6]
        if not k:
            note(ln, "bad_tier", "%s %s discount=%s 不是 %s 之一" % (sid, d, row.get("discount"),
                                                                "/".join("%g" % t for t in TIERS)))
            continue
        s = by[sid]
        tiers[sid][day[d]] = k[0]
        if not margin_ok(s["P0"], s["cost"], TIERS[k[0]]):
            p = price_of(s["P0"], TIERS[k[0]])
            note(ln, "margin", "%s %s 打 %g 折售价 %.2f、成本 %.2f，毛利率 %.1f%% < %.0f%%，该 SKU 7 天 GMV 记 0" % (
                sid, d, 10 * (1 - TIERS[k[0]]), p, s["cost"], 100 * (p - s["cost"]) / p, 100 * MIN_MARGIN))
            zero.add(sid)
    if reject_unknown_batch and not seen:
        raise SubmissionBatchError("INVALID_BATCH：没有任何SKU与日期组合属于当前数据包，或提交为空。请检查P开发批/N正式批及日期；该文件无效、不参与排名。")
    for sid in by:
        for i, d in enumerate(dates):
            if (sid, d) not in seen:
                note(0, "missing", "(%s, %s) 没有对应的行" % (sid, d))
            if tiers[sid][i] is None:
                issues["fallback"] += 1  # 按原价计入的格数 = 缺失 + 档位不合法
                tiers[sid][i] = FALLBACK_TIER
    n_bad = issue_count(issues)
    return tiers, issues, n_bad, sorted(zero)


def issue_count(issues):
    """诊断条数与计分问题数不同：错SKU的行先抵其造成的缺失格。"""
    return issues["fallback"] + issues["duplicate"] + max(
        0, issues["unknown"] - issues["missing"])


def budget_metrics(subsidy, budget):
    """名义超支与计罚超支分开展示；预算排序和扣分共用同一判定阈值。"""
    if not all(math.isfinite(x) for x in (subsidy, budget)) or subsidy < 0 or budget <= 0:
        raise ValueError("补贴必须有限非负，预算必须有限且为正")
    limit = budget + BUDGET_TOLERANCE
    delta = subsidy - limit
    charged = delta if delta > BUDGET_ROUNDOFF_EPS else 0.0
    return {"budget": budget, "subsidy": subsidy, "budget_tolerance": BUDGET_TOLERANCE,
            "budget_limit": limit, "nominal_over_budget": max(0.0, subsidy-budget),
            "budget_roundoff_epsilon": BUDGET_ROUNDOFF_EPS, "over_budget": charged}


def penalize(base_gmv, gmv, subsidy, n_bad, budget):
    """得分 = 100 × (GMV − 1000 × 超过预算判定上限的补贴 − 基线 GMV)/基线 GMV − 行级扣分(每处 0.1，上限 20)。
    gmv 是去掉毛利不足 SKU 之后的 GMV，subsidy 含这些 SKU 的补贴。"""
    metrics = budget_metrics(subsidy, budget)
    over = metrics["over_budget"]
    improve = 100.0 * (gmv - base_gmv) / base_gmv
    bp = 100.0 * OVERSPEND * over / base_gmv
    rp = min(ROW_CAP, ROW_PENALTY * n_bad)
    return {"gmv_improve_pct": improve, **metrics,
            "budget_penalty": bp, "row_penalty": rp, "score": improve - bp - rp}


def format_report(res, base, sub, issues, n_zero, title):
    return "\n".join([
        "== %s ==" % title,
        "基线(全 8 折) GMV: %12.1f  (补贴 %.1f, 销量 %.0f, 卖空 SKU %.1f%%)" % (
            base["gmv"], base["subsidy"], base["units"], 100 * base["sold_out"]),
        "提交         GMV: %12.1f  (补贴 %.1f, 销量 %.0f, 卖空 SKU %.1f%%)" % (
            sub["gmv"], sub["subsidy"], sub["units"], 100 * sub["sold_out"]),
        "毛利不足: %d 个 SKU，7 天 GMV 不计（补贴、库存照算）" % n_zero,
        "GMV 提升: %+.3f%%" % res["gmv_improve_pct"],
        "补贴: %.1f / 名义预算 %.1f；名义超支 %.1f" % (
            res["subsidy"], res["budget"], res["nominal_over_budget"]),
        "模拟容差 %.1f；判定上限 %.1f；计罚超支 %.6f × %g，折合扣 %.6f 分" % (
            res["budget_tolerance"], res["budget_limit"], res["over_budget"], OVERSPEND, res["budget_penalty"]),
        "行级诊断: %s" % json.dumps(issues, ensure_ascii=False),
        "计分问题数: %d（非诊断条数）→ 扣 %.2f 分" % (issue_count(issues), res["row_penalty"]),
        "最终得分: %.3f" % res["score"],
    ])
