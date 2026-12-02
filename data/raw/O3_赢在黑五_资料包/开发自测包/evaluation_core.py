#!/usr/bin/env python3
"""共享需求评测内核。仅NumPy；公开代码不含正式参数或正式种子。

类目竞争、日噪声、AR(1)热度、泊松反演和库存累减机制。
售罄商品不退出竞争；流量不重分配；销量才按剩余库存截断。
"""
import json
import hashlib
from statistics import NormalDist
import numpy as np
import rules as R

NORMAL = NormalDist()


def scenario_from_params(P):
    """把主办方参数转换为最小评测场景；只在主办方打包时调用。"""
    cal, s = P["cal"], P["sku"]
    n, T = len(s["sku_id"]), len(P["promo_dates"])
    sub, cat = np.array(s["sub"], int), np.array(s["cat"], int)
    def arr(k): return np.array(s[k], float)
    A = np.array([c["A"] for c in P["cats"]])[cat] * np.array([c["A"] for c in P["subs"]])[sub]
    lift = np.array([c["lift"] for c in P["cats"]])[cat]
    trend = 1 + cal["trend"] * (cal["hist_days"] + np.arange(T)) / (cal["hist_days"]-1)
    tk = trend[None, :] * (1 + lift[:, None] * (np.array(cal["promo_traffic"])[None, :]-1))
    lv = P["scale"] * A * arr("w") * arr("ctr") * arr("cart") * arr("order") * np.exp(cal["heat_sd"] * arr("heat"))
    t = np.arange(1, T+1)
    ez = np.exp(np.outer(arr("z_last"), cal["z_rho"]**t) + .5*cal["z_sigma"]**2 * (1-cal["z_rho"]**(2*t))[None, :])
    return dict(schema_version=4, batch=P["batch"], sku_id=s["sku_id"], dates=P["promo_dates"],
                budget=P["budget"], seed=P["eval_seed"], base=(lv[:, None]*tk*ez).tolist(),
                e=s["e"], m=cal["promo_m"], beta=[c["beta"] for c in P["subs"]],
                eta=[c["eta"] for c in P["subs"]], sat=[c["sat"] for c in P["cats"]],
                cat=s["cat"], sub=s["sub"], w=s["w"], P0=s["P0"], cost=s["cost"], stock=s["promo_stock"],
                sat_from=cal["sat_from"], noise=cal["noise"], rho=cal["z_rho"], sigma=cal["z_sigma"],
                z_last=s["z_last"], ez=ez.tolist())


def poisson_inv(u, lam):
    """lam>40用正态近似，否则逐项反演；正态反函数采用标准库NormalDist。"""
    u = np.asarray(u, float)
    lam = np.asarray(lam, float)
    if not np.isfinite(u).all() or not np.isfinite(lam).all() or (lam < 0).any() or (lam > 1e18).any():
        raise ValueError("需求参数溢出或不合法；请降低traffic、修正开发参数")
    u = np.clip(u, 1e-12, 1-1e-12)
    out = np.zeros(u.shape, np.int64)
    big = lam > 40
    if big.any():
        z = np.fromiter((NORMAL.inv_cdf(float(v)) for v in u[big]), float, count=int(big.sum()))
        lb = lam[big]
        out[big] = np.maximum(0, np.floor(lb + np.sqrt(lb)*z + .5)).astype(np.int64)
    idx = np.flatnonzero((~big) & (lam>0))
    uu, ll = u.ravel()[idx], lam.ravel()[idx]
    p = np.exp(-ll)
    cum, res = p.copy(), np.zeros(idx.size, np.int64)
    active = np.flatnonzero(uu>cum)
    k = 0
    while active.size and k < 2000:
        k += 1
        p[active] *= ll[active]/k
        cum[active] += p[active]
        res[active] = k
        active = active[uu[active]>cum[active]]
    out.ravel()[idx] = res
    return out


class Simulator:
    def __init__(self, scenario, reps=2000, seed=None, traffic=1.0):
        s = self.s = scenario
        self.reps = reps
        if not isinstance(reps, int) or not 1 <= reps <= 2000:
            raise ValueError("reps必须为1到2000之间整数")
        if not np.isfinite(traffic) or traffic <= 0:
            raise ValueError("traffic必须有限且大于0")
        with np.errstate(over="ignore", invalid="ignore"):
            self.base = np.array(s["base"], float)*traffic
        if not np.isfinite(self.base).all() or (self.base < 0).any():
            raise ValueError("需求基量溢出或为负；请降低traffic、修正开发参数")
        self.n, self.T = self.base.shape
        self.P0, self.cost, self.stock = (np.array(s[k], float) for k in ("P0", "cost", "stock"))
        self.sub = np.array(s["sub"], int)
        self.n_sub = len(s["beta"])
        self.e, self.m, self.w = (np.array(s[k], float) for k in ("e", "m", "w"))
        self.beta = np.array(s["beta"])[self.sub]
        self.eta = np.array(s["eta"])[self.sub]
        self.wn = self.w / np.bincount(self.sub, self.w, minlength=self.n_sub)[self.sub]
        # 取整/毛利规则直接使用唯一实现，避免两份规则漂移。
        self.prices = np.array([[R.price_of(float(p), d) for d in R.TIERS] for p in self.P0])
        self.feasible = np.array([[R.margin_ok(float(p), float(c), d) for d in R.TIERS]
                                 for p, c in zip(self.P0, self.cost)])
        sat = np.array(s["sat"])[np.array(s["cat"], int)]
        knot = np.log(1-s["sat_from"])
        lr = np.log(self.prices/self.P0[:, None])
        self.ells = np.where(lr >= knot, lr, knot+sat[:, None]*(lr-knot))
        nz = s["noise"]
        sd = np.sqrt(sum(nz[k]**2 for k in ("imp", "ctr", "cart", "order")))
        rng = np.random.default_rng(s["seed"] if seed is None else seed)
        g = (nz["site"]*rng.standard_normal((reps, 1, self.T))
             + (nz["sub"]*rng.standard_normal((reps, self.n_sub, self.T)))[:, self.sub]
             + sd*rng.standard_normal((reps, self.n, self.T)) - .5*(nz["site"]**2+nz["sub"]**2+sd**2))
        z = np.repeat(np.array(s["z_last"])[None], reps, axis=0)
        for t in range(self.T):
            z = s["rho"]*z + np.sqrt(1-s["rho"]**2)*s["sigma"]*rng.standard_normal((reps, self.n))
            g[:, :, t] += z
        self.mult = np.exp(g)/np.array(s["ez"])[None]
        self.u = rng.random((reps, self.n, self.T))

    def uniform(self, tier):
        q = np.full(self.n, tier)
        bad = ~self.feasible[np.arange(self.n), q]
        while bad.any():
            q[bad] -= 1
            bad = ~self.feasible[np.arange(self.n), q]
        return np.repeat(q[:, None], self.T, axis=1)

    def lam(self, q):
        el = np.take_along_axis(self.ells, q, axis=1)
        D = np.stack([np.bincount(self.sub, self.wn*np.exp(-self.beta*el[:, t]), minlength=self.n_sub)
                      for t in range(self.T)], axis=1)
        lb = np.stack([np.bincount(self.sub, self.wn*el[:, t], minlength=self.n_sub)
                       for t in range(self.T)], axis=1)
        own = np.exp(-(self.e[:, None]*self.m[None, :]+self.beta[:, None])*el)
        return self.base*own/D[self.sub]*np.exp(-self.eta[:, None]*lb[self.sub])

    def run(self, q, mask=None):
        q = np.asarray(q, int)
        with np.errstate(over="ignore", invalid="ignore"):
            lam = self.lam(q)[None]*self.mult
        p = np.take_along_axis(self.prices, q, axis=1)
        pg = p if mask is None else p*np.asarray(mask, bool)[:, None]
        left = np.repeat(self.stock[None], self.reps, axis=0)
        gmv, subsidy, raw_gmv = np.zeros(self.reps), np.zeros(self.reps), np.zeros(self.reps)
        day = []
        for t in range(self.T):
            sales = np.minimum(poisson_inv(self.u[:, :, t], lam[:, :, t]), left)
            left -= sales
            g, sub = sales@pg[:, t], sales@(self.P0-p[:, t])
            gmv += g
            raw_gmv += sales@p[:, t]
            subsidy += sub
            day.append(dict(date=self.s["dates"][t], gmv=float(g.mean()), subsidy=float(sub.mean()),
                            units=float(sales.sum(1).mean()), sold_out=float((left<=0).mean())))
        return dict(gmv=float(gmv.mean()), raw_gmv=float(raw_gmv.mean()), subsidy=float(subsidy.mean()),
                    units=float((self.stock[None]-left).sum(1).mean()), sold_out=float((left<=0).mean()), day=day)


def evaluate(sim, path, base=None):
    s = sim.s
    skus = [dict(sku_id=sid, P0=float(p), cost=float(c)) for sid, p, c in zip(s["sku_id"], s["P0"], s["cost"])]
    data = R.submission_bytes(path)
    tiers, issues, n_bad, zero = R.read_submission(data, skus, s["dates"], reject_unknown_batch=True)
    q = np.array([tiers[sid] for sid in s["sku_id"]], int)
    zs = set(zero)
    mask = [sid not in zs for sid in s["sku_id"]]
    base = sim.run(sim.uniform(R.BASE_TIER)) if base is None else base
    sub = sim.run(q, mask)
    res = R.penalize(base["gmv"], sub["gmv"], sub["subsidy"], n_bad, s["budget"])
    bound = float(np.sum(sim.stock * np.max(sim.P0[:, None]-np.take_along_axis(sim.prices, q, axis=1), axis=1)))
    return dict(**res, submission_sha256=hashlib.sha256(data).hexdigest(), base=base, sub=sub, n_bad_rows=n_bad, issues=issues,
                n_zero_gmv=len(zero), zero_gmv=zero, stock_subsidy_upper_bound=bound)


def validate_scenario(s, skus, cons):
    R.validate_constraints(cons)
    if s.get("schema_version") != 4 or s["dates"] != cons["promo_dates"] or s["budget"] != cons["subsidy_budget"]:
        raise ValueError("评测场景与约束不一致")
    if s["sku_id"] != [x["sku_id"] for x in skus]:
        raise ValueError("场景SKU与数据目录不匹配；开发模拟器不能评新SKU正式批")
    for key, field in (("P0", "P0"), ("cost", "cost"), ("stock", "promo_stock")):
        if not np.array_equal(np.array(s[key]), np.array([x[field] for x in skus])):
            raise ValueError("场景的%s与promo_skus.csv不一致" % key)


def report(result, title):
    r = result
    text = R.format_report(r, r["base"], r["sub"], r["issues"], r["n_zero_gmv"], title)
    text += "\n实际成交GMV（清零前）：%.2f\n库存全售补贴上界：%.2f\n预算状态：%s" % (
        r["sub"]["raw_gmv"], r["stock_subsidy_upper_bound"], "超预算判定上限" if r["over_budget"] > 0 else "预算判定通过（含模拟容差）")
    return text
