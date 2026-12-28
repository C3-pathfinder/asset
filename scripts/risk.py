"""组合风险：集中度（含 ETF 穿透）、波动、相关性、情景。
用法：python scripts/risk.py [--add MSFT=0.05] [--set MU=0,SOXL=0]
--add：按比例缩减现有持仓后加入。--set：把持仓改为指定占比，差额计入现金。
holdings.csv 填 weight（百分比）或 shares（股数）之一，不能混用。"""
import argparse, sys
import numpy as np
from common import limits, prices, read_csv, save


def stats(r, bench, periods=252):
    curve = (1 + r).cumprod()
    peak = np.maximum(curve.cummax(), 1.0)
    return {"annual_volatility": float(r.std() * periods ** 0.5), "beta": float(r.cov(bench) / bench.var()),
            "max_drawdown": float((curve / peak - 1).min()), "worst_period": float(r.min())}


def check(w, theme, cash, lim, look=None):
    out = [f"{t} 直接持有 {x:.1%}，超过单股上限 {lim['max_single_stock']:.0%}" for t, x in w.items()
           if t not in lim["not_single_stock"] and x > lim["max_single_stock"]]
    out += [f"{t} 穿透后至少 {x:.1%}，超过单股上限 {lim['max_single_stock']:.0%}" for t, x in (look or {}).items()
            if x > lim["max_single_stock"] and w.get(t, 0) <= lim["max_single_stock"]]
    groups = {g: sum(theme.get(k, 0) for k in ks) for g, ks in lim.get("theme_groups", {}).items()}
    out += [f"主题「{k}」占 {x:.1%}，超过上限 {lim['max_theme']:.0%}" for k, x in {**theme, **groups}.items()
            if k not in ("现金", "指数") and x > lim["max_theme"]]
    if cash < lim["min_cash"]:
        out.append(f"现金占 {cash:.1%}，低于下限 {lim['min_cash']:.0%}")
    return out


def look_through(w, funds, tops, same):
    """直接持有 + 基金前十大成分 × 杠杆。只含前十大，因此是下限。"""
    out = {}
    for t, x in w.items():
        parts = {k: v * funds[t]["leverage"] for k, v in tops[t].items()} if t in funds else {t: 1.0}
        for k, v in parts.items():
            k = same.get(k, k)
            out[k] = out.get(k, 0) + x * v
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def scenario(w, themes, curs, base, s):
    """代码优先于主题；fx 作用于所有非本币资产（含外币现金），与价格跌幅相乘。"""
    tot = 0.0
    for t, x in w.items():
        shock = s.get(t, s.get(themes[t], 0.0))
        fx = s.get("fx", 0.0) if curs[t] != base else 0.0
        tot += x * ((1 + shock) * (1 + fx) - 1)
    return tot


def load_weights(rows, px_last):
    byw = [bool(r.get("weight")) for r in rows]
    if any(byw) and not all(byw):
        sys.exit("holdings.csv 不能混用 weight 和 shares")
    if all(byw):
        val = {r["ticker"]: float(r["weight"]) for r in rows}
        if not 98 <= sum(val.values()) <= 102:
            sys.exit(f"占比合计 {sum(val.values()):.2f}%，应接近 100%")
        total = None
    else:
        val = {}
        for r in rows:
            val[r["ticker"]] = val.get(r["ticker"], 0) + float(r["shares"]) * px_last(r)
        total = sum(val.values())
    s = sum(val.values())
    return {k: v / s for k, v in val.items()}, total


def drift(w, growth):
    """按各持仓自占比日期以来的本币涨跌，推算当前占比。"""
    v = {k: x * growth.get(k, 1.0) for k, x in w.items()}
    s = sum(v.values())
    return {k: x / s for k, x in v.items()}


def returns_frame(px, names, curs, fx, base, proxy, bench):
    """各持仓和基准（列名 _b）的本币日收益；新上市的缺口用代理补。返回 (收益, {代码: 代理})。"""
    import pandas as pd
    filled, ret, full = {}, {}, px.ffill()
    for t in [*names, "_b"]:
        s = bench if t == "_b" else t
        c = "USD" if t == "_b" else curs[t]
        r = full[s].pct_change(fill_method=None)
        first = px[s].first_valid_index()
        if (first - px.index[0]).days > 20:
            filled[t] = proxy.get(t, bench)          # 未指定代理时用基准，警告中会列出
            r = r.where(r.index > first, full[filled[t]].pct_change(fill_method=None))
        if c != base:
            r = (1 + r) * (1 + full[fx[c]].pct_change(fill_method=None)) - 1
        ret[t] = r
    return pd.DataFrame(ret).iloc[1:].fillna(0.0), filled


def compute(add=None, set_=None, rows=None):
    """返回 (结果, 行情, 币种, 汇率代码)。rows 可传入未保存的持仓，用于模拟。"""
    a = argparse.Namespace(add=add, set=set_)
    lim, rows = limits(), rows or read_csv("portfolio/holdings.csv")
    base, bench, funds, proxy = lim["base_currency"], lim["benchmark"], lim.get("funds", {}), lim.get("short_history_proxy", {})
    fake = any("虚构" in r["note"] for r in rows)
    themes = {r["ticker"]: r["theme"] for r in read_csv("portfolio/watchlist.csv") + rows}
    curs = {r["ticker"]: r["currency"] for r in rows}
    is_cash = lambda t: t.startswith("CASH")
    import yfinance as yf
    new, neww = None, 0.0
    if a.add:
        new, x = a.add.split("=")
        new, neww = new.upper(), float(x)
        if not 0 < neww < 1:
            sys.exit("权重须在 0 和 1 之间，例如 0.05")
        if new not in themes:
            sys.exit(f"请先在 watchlist.csv 给 {new} 填写主题")
        curs.setdefault(new, yf.Ticker(new).fast_info["currency"])
    fx = {c: f"{c}{base}=X" for c in {*curs.values(), "USD"} if c != base}
    names = [t for t in curs if not is_cash(t)]
    px = prices([*names, bench, *fx.values(), *proxy.values()], period="1y")
    px.index = px.index.tz_localize(None) if px.index.tz else px.index
    last = lambda t: float(px[t].dropna().iloc[-1])
    rate = lambda c: 1.0 if c == base else last(fx[c])
    w, total = load_weights(rows, lambda r: (1.0 if is_cash(r["ticker"]) else last(r["ticker"])) * rate(r["currency"]))
    as_of = {r.get("as_of") for r in rows} - {None, ""}
    if total is None and as_of:
        if len(as_of) > 1:
            sys.exit("holdings.csv 的 as_of 日期不一致")
        d0 = as_of.pop()
        # as_of 按日本时间记录：当天美股尚未收盘，所以美元资产取前一交易日收盘
        ok = lambda s, strict=False: px[s][px.index < d0].dropna() if strict else px[s].loc[:d0].dropna()
        if d0 < str(px.index[0].date()):
            sys.exit(f"占比日期 {d0} 早于行情范围，请更新 holdings.csv")
        g = {}
        for t in w:
            s0 = 1.0 if is_cash(t) else last(t) / float(ok(t, curs[t] == "USD").iloc[-1])
            c = curs[t]
            g[t] = s0 * (1.0 if c == base else last(fx[c]) / float(ok(fx[c]).iloc[-1]))
        w = drift(w, g)
        weights_as_of = d0
    else:
        weights_as_of = None
    if new:
        w = {k: v * (1 - neww) for k, v in w.items()}
        w[new] = w.get(new, 0) + neww
    if a.set:
        cash_t = next((t for t in w if is_cash(t)), None) or sys.exit("--set 需要持仓中有现金行")
        for part in a.set.split(","):
            t, x = part.split("=")
            if t not in w or is_cash(t) or not 0 <= float(x) < 1:
                sys.exit(f"--set 无效：{part}")
            w[cash_t] += w[t] - float(x)
            w[t] = float(x)
    theme = {}
    for k, v in w.items():
        theme[themes[k]] = theme.get(themes[k], 0) + v
    cash = sum(v for k, v in w.items() if is_cash(k))
    tops, no_top = {}, []
    for t in w:
        if t in funds:
            try:
                tops[t] = {k: float(v) for k, v in yf.Ticker(funds[t]["holdings_of"]).funds_data.top_holdings["Holding Percent"].items()}
            except Exception as e:
                tops[t], no_top = {}, [*no_top, f"{t}（{type(e).__name__}）"]
    look = look_through(w, funds, tops, lim.get("same_company", {}))
    look = {k: v for k, v in look.items() if not is_cash(k)}

    # 换成本币；新上市的缺口用代理的收益率补
    warn = []
    ret, filled = returns_frame(px, names, curs, fx, base, proxy, bench)
    port = sum(w[t] * ret[t] for t in names)
    week = lambda s: (1 + s).resample("W-FRI").prod() - 1
    wk = ret.apply(week).iloc[1:-1]
    corr = wk[names].corr()
    if filled:
        warn.append("上市不足一年，早期收益用代理补齐，风险可能低估：" + "、".join(f"{k}←{v}" for k, v in filled.items()))
    unmapped = sorted({themes[k] for k in names} - {t for s in lim["scenarios"].values() for t in s})
    if no_top:
        warn.append("取不到 ETF 成分，未做穿透：" + "、".join(no_top))
    if unmapped:
        warn.append(f"以下主题没有情景假设，损失按 0 计：{unmapped}")
    warn += ["ETF 穿透只含前十大成分，是下限", "波动、beta 和相关性用周收益（约 50 个样本），以减少时差影响；危机中相关性通常升高",
             "情景跌幅是假设，不是预测；3 倍 ETF 持有多日的结果取决于路径"]
    cov = wk[names].cov() * 52
    pv = sum(w[i] * w[j] * cov.loc[i, j] for i in names for j in names)
    contrib = {i: float(w[i] * sum(w[j] * cov.loc[i, j] for j in names) / pv) for i in names}
    st = stats(week(port).iloc[1:-1], wk["_b"], 52)
    st["max_drawdown"] = stats(port, ret["_b"])["max_drawdown"]
    scen = {n: scenario(w, themes, curs, base, s) for n, s in lim["scenarios"].items()}
    lev = sum(v * (funds[k]["leverage"] if k in funds else 1) for k, v in w.items() if not is_cash(k))
    foreign = sum(v for k, v in w.items() if curs[k] != base)
    out = {"fictional_holdings": fake, "proposed": a.add or a.set, "base_currency": base, "weights_as_of": weights_as_of, "total_value": total, "weights": w, "themes": theme,
           "theme_groups": {g: sum(theme.get(k, 0) for k in ks) for g, ks in lim.get("theme_groups", {}).items()}, "cash": cash,
           "gross_exposure": lev, "foreign_currency": foreign, "look_through_min": dict(list(look.items())[:12]),
           "limit_breaches": check({k: w[k] for k in names}, theme, cash, lim, look), "portfolio_1y_current_weights": st,
           "risk_contribution": dict(sorted(contrib.items(), key=lambda kv: -kv[1])), "price_date": str(px.index[-1].date()),
           "correlation": {k: {j: round(float(corr.loc[k, j]), 3) for j in names} for k in names}, "scenarios": scen, "warnings": warn}
    return out, px, curs, fx


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--add")
    p.add_argument("--set")
    a = p.parse_args()
    out, *_ = compute(a.add, a.set)
    show(out)
    save("risk_proposed.json" if out["proposed"] else "risk.json", out)


def show(out):
    w, theme, total, base = out["weights"], out["themes"], out["total_value"], out["base_currency"]
    cash, lev, foreign, st, scen, warn = (out[k] for k in ("cash", "gross_exposure", "foreign_currency", "portfolio_1y_current_weights", "scenarios", "warnings"))
    pc = lambda d: {k: f"{v:.1%}" for k, v in d.items()}
    if out["fictional_holdings"]:
        print("*** 持仓为虚构示例 ***")
    print(f"总值 {'未提供（按占比计算）' if total is None else f'{total:,.0f} {base}'}" + (f"；模拟 {out['proposed']}" if out["proposed"] else ""))
    if out["weights_as_of"]:
        print(f"占比由 {out['weights_as_of']} 按股价和汇率推算；买卖后请更新 holdings.csv 和 as_of")
    print("权重:", pc(w)); print("主题:", pc(theme), pc(out["theme_groups"]))
    print(f"现金 {cash:.1%}；含杠杆的股票敞口 {lev:.1%}；外币资产 {foreign:.1%}")
    print("穿透后（下限）:", pc(out["look_through_min"]))
    print("过去一年（按当前权重，本币）:", {k: round(v, 3) for k, v in st.items()})
    print("风险贡献:", pc(out["risk_contribution"]))
    print("情景:", pc(scen))
    for x in out["limit_breaches"]:
        print("超限：", x)
    for x in warn:
        print("警告：", x)


if __name__ == "__main__":
    main()
