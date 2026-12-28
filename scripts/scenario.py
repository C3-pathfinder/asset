"""情景估值：python scripts/scenario.py 输入.json
输入（金额单位十亿，价格为每股，交易货币一致）：
{"price":100,"shares":1.0,"net_cash":10,"discount":0.10,"years":3,"scenarios":{
  "悲观":{"prob":0.3,"revenue":50,"margin":0.2,"multiple":15,"share_change":0.0,"add_cash":0,"dividends":0}, ...}}
revenue 为第 years 年收入；margin × multiple 为利润率 × 倍数（净利率配市盈率，或营业利润率配 EV/EBIT）。
含 "ev":true 时把结果视为企业价值并加净现金。share_change 为期间股数累计变化；add_cash 为期间累计增加的净现金（仅 ev 时使用）；dividends 为期间每股股息合计。
可选 "fcf"：给出则反推现价隐含的 10 年自由现金流增速（永续 3%）。prob 为主观概率。
输出的 price_with_margin 是加权今日价值留出 10%、20%、30% 安全边际后的价格，供确定买入价或重新研究的价格。"""
import json, sys
from pathlib import Path
import common, valuation


def run(d):
    r, n, p = d.get("discount", .10), d.get("years", 3), d["price"]
    out, ps = {}, sum(s["prob"] for s in d["scenarios"].values())
    if abs(ps - 1) > 1e-6:
        sys.exit(f"概率合计 {ps}，应为 1")
    for k, s in d["scenarios"].items():
        profit = s["revenue"] * s["margin"]
        v = profit * s["multiple"] + ((d.get("net_cash", 0) + s.get("add_cash", 0)) if s.get("ev") else 0)
        fut = max(0.0, v / (d["shares"] * (1 + s.get("share_change", 0)))) + s.get("dividends", 0)
        out[k] = {"prob": s["prob"], "profit": profit, "value_future": fut, "value_today": fut / (1 + r) ** n, "annual_return": (fut / p) ** (1 / n) - 1}
    today = sum(x["prob"] * x["value_today"] for x in out.values())
    res = {"scenarios": out, "weighted_today": today, "weighted_12m": today * (1 + r), "today_vs_price": today / p - 1,
           "price_with_margin": {f"{m:.0%}": today * (1 - m) for m in (.1, .2, .3)}}
    if d.get("fcf"):
        ev = p * d["shares"] - d.get("net_cash", 0)
        res["implied_fcf_growth_10y"] = valuation.implied_growth(ev, d["fcf"], r, .03)
    return res


if __name__ == "__main__":
    f = Path(sys.argv[1])
    o = run(json.loads(f.read_text(encoding="utf-8")))
    f.with_name(f.stem + "_out.json").write_text(json.dumps(o, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(o, ensure_ascii=False, indent=2))
