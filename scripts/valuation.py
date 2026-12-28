"""估值倍数与市场隐含增长率。用法：python scripts/valuation.py MU [--discount 0.10 --terminal 0.03]"""
import argparse
from common import prices, save
from fundamentals import load


def dcf(fcf, g, r, tg, years=10):
    """前 years 年按 g 增长，之后按 tg 永续。返回企业价值。"""
    v = 0.0
    for t in range(1, years + 1):
        fcf *= 1 + g
        v += fcf / (1 + r) ** t
    return v + fcf * (1 + tg) / (r - tg) / (1 + r) ** years


def implied_growth(ev, fcf, r, tg):
    """现价要求未来 10 年自由现金流年增长多少。超出 -50%~100% 或现金流非正时返回 None。"""
    if fcf is None or fcf <= 0 or ev is None or ev <= 0:
        return None
    lo, hi = -0.5, 1.0
    if not dcf(fcf, lo, r, tg) <= ev <= dcf(fcf, hi, r, tg):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if dcf(fcf, mid, r, tg) < ev else (lo, mid)
    return (lo + hi) / 2


def value(d, price, r, tg):
    t, b, w = d["ttm"], d["balance"], list(d["warnings"])
    cap = price * d["shares"]["value"] if d["shares"] else None
    known = {k: b[k] for k in ("cash", "short_term_investments", "long_term_securities", "debt_current", "debt_noncurrent")}
    gaps = [k for k, v in known.items() if v is None]
    net_debt = sum(known[k] or 0 for k in ("debt_current", "debt_noncurrent")) - sum(known[k] or 0 for k in ("cash", "short_term_investments", "long_term_securities"))
    if gaps:
        w.append(f"净负债把缺失项按 0 处理，企业价值不精确：{', '.join(gaps)}")
    ev = cap + net_debt if cap else None
    div = lambda a, x: a / x if a and x and x > 0 else None
    q = [x for x in d["quarters"][-20:] if x["revenue"] and x["free_cash_flow"] is not None]
    norm = None
    if len(q) >= 16 and t["revenue"]:
        norm = t["revenue"] * sum(x["free_cash_flow"] for x in q) / sum(x["revenue"] for x in q)
    else:
        w.append("历史不足 16 季，无法计算周期平均自由现金流")
    gm = [x["gross_margin"] for x in d["quarters"][-20:] if x["gross_margin"] is not None]
    if gm and gm[-1] >= max(gm) - 0.02:
        w.append("毛利率处于近五年高点附近，按当前利润算的低倍数可能误导")
    return {"price": price, "market_cap": cap, "net_debt": net_debt, "enterprise_value": ev,
            "pe_ttm": div(cap, t["net_income"]), "ps_ttm": div(cap, t["revenue"]), "ev_ebit_ttm": div(ev, t["operating_income"]),
            "fcf_yield_ttm": t["free_cash_flow"] / cap if cap and t["free_cash_flow"] is not None else None,
            "gross_margin_now": gm[-1] if gm else None, "gross_margin_5y_range": [min(gm), max(gm)] if gm else None,
            "assumptions": {"discount": r, "terminal_growth": tg, "years": 10},
            "implied_growth_on_ttm_fcf": implied_growth(ev, t["free_cash_flow"], r, tg),
            "cycle_average_fcf": norm, "implied_growth_on_cycle_average_fcf": implied_growth(ev, norm, r, tg), "warnings": w}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--cik")
    p.add_argument("--discount", type=float, default=0.10)
    p.add_argument("--terminal", type=float, default=0.03)
    a = p.parse_args()
    if a.discount <= a.terminal:
        p.error("折现率必须高于永续增长率")
    d = load(a.ticker, a.cik)
    px = prices([d["ticker"]], period="5d")[d["ticker"]].dropna()
    v = value(d, float(px.iloc[-1]), a.discount, a.terminal)
    for k, x in v.items():
        if k != "warnings":
            print(f"{k}: {'未知/不适用' if x is None else f'{x:,.4g}' if isinstance(x, float) and abs(x) < 1e6 else f'{x/1e9:,.2f} 十亿' if isinstance(x, (int, float)) else x}")
    for w in v["warnings"]:
        print("警告：", w)
    save(f"{d['ticker']}_valuation.json", {"ticker": d["ticker"], "price_date": str(px.index[-1].date()),
         "quarter_end": d["balance"]["end"], "sources": [d["source"], "Yahoo Finance"], **v})
