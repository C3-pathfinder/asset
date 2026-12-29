"""汇总界面所需的全部数据，写入 data/dashboard.json。用法：python scripts/dashboard.py [--notify]"""
import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import pandas as pd
import advice, common, fundamentals, monitor, news, performance, risk, score_decisions, sectors, valuation
from common import ROOT, limits, prices, read_csv


def calendar(t):
    """Yahoo 的预计财报日和除息日；没有则为空。"""
    import yfinance as yf
    try:
        c = yf.Ticker(t).calendar or {}
    except Exception:
        return {}
    e, x = c.get("Earnings Date") or [], c.get("Ex-Dividend Date")
    return {"earnings": [str(d) for d in e], "ex_dividend": str(x) if x else None}


def fundamentals_of(t, cik, price):
    """有 CIK 用 SEC 数据，否则用 Yahoo 的倍数。失败时返回 error，不留空白。"""
    try:
        if cik:
            v = valuation.value(fundamentals.load(t, cik), price, .10, .03)
            return {"source": "SEC + 本项目计算", **{k: v[k] for k in ("pe_ttm", "ps_ttm", "ev_ebit_ttm", "fcf_yield_ttm", "market_cap", "gross_margin_now", "gross_margin_5y_range",
                    "implied_growth_on_ttm_fcf", "warnings")}}
        import yfinance as yf
        i = yf.Ticker(t).info
        return {"source": "Yahoo（未核对原文）", "pe_ttm": i.get("trailingPE"), "ps_ttm": i.get("priceToSalesTrailing12Months"), "market_cap": i.get("marketCap"),
                "gross_margin_now": i.get("grossMargins"), "warnings": []}
    except (Exception, SystemExit) as e:
        return {"error": f"{type(e).__name__}: {e}"[:160], "warnings": []}


def price_stats(s):
    s = s.dropna()
    d = s.pct_change().dropna()
    ma = lambda n: float(s.iloc[-n:].mean()) if len(s) >= n else None
    chg = lambda n: float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None
    return {"price": float(s.iloc[-1]), "date": str(s.index[-1].date()), "day": chg(1), "week": chg(5), "month": chg(21), "year": chg(245), "ma50": ma(50), "ma200": ma(200),
            "vol": float(d.std() * 252 ** .5) if len(d) >= 60 else None, "from_high": float(s.iloc[-1] / s.max() - 1),
            "series": [[str(i.date()), round(float(v), 4)] for i, v in s.items()]}


def events(stocks, cals, rules, today, sec=None):
    out, end = [], (date.fromisoformat(today) + timedelta(days=370)).isoformat()
    def add(d, kind, text, t=None, cmd=None, src=None):
        if d and (d >= today or kind in ("决策", "预测", "提醒")) and d <= end:
            out.append({"date": d, "kind": kind, "text": text, "ticker": t, "command": cmd, "source": src, "late": d < today})
    for t, c in cals.items():
        tag = "" if stocks[t]["held"] else "（观察）"
        for d in c.get("earnings", [])[:1]:
            add(d, "财报", f"{stocks[t]['name']} 预计公布财报{tag}", t, f"/invest-earnings {t}", "Yahoo 预计，可能变动")
        if stocks[t]["held"]:
            add(c.get("ex_dividend"), "除息", f"{stocks[t]['name']} 除息日", t, None, "Yahoo")
    m = json.loads((ROOT / "portfolio/macro_events.json").read_text(encoding="utf-8"))
    for x in m["events"]:
        add(x["date"], "宏观", x["text"], None, None, x["source"])
    for d in read_csv("decisions/log.csv"):
        if d["status"] == "open":
            add(d["horizon_end"], "决策", f"{d['ticker']}「{d['action']}」需重新评估", d["ticker"], f"/invest-research {d['ticker']}")
            for p in monitor.parse_predictions(d["id"], (ROOT / d["file"]).read_text(encoding="utf-8")):
                add(p["date"], "预测", f"核对预测：{p['text']}", d["ticker"], "/invest-review")
    for x in rules["reminders"]:
        add(x["date"], "提醒", x["text"])
    if sec and "error" not in sec:
        add(sec["next_review"], "提醒", "重新评估各行业的周期和目标比例", None, "/invest-cycle")
    return sorted(out, key=lambda e: (e["date"], e["kind"]))


def curves(sec):
    """三曲线历史数据，由 scripts/cycle.py 生成；没有或读不出时为空，界面会提示。"""
    p = ROOT / "data/cycle.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if sec and p.exists() else None
    except ValueError:
        return None


def build(mon=None):
    """mon：monitor.execute 的结果；没有则沿用上次状态。"""
    today = date.today().isoformat()
    lim, rules = limits(), json.loads((ROOT / "portfolio/rules.json").read_text(encoding="utf-8"))
    r, px, curs, fx = risk.compute()
    names = [t for t in curs if not t.startswith("CASH")]
    ret, _ = risk.returns_frame(px, names, curs, fx, r["base_currency"], lim.get("short_history_proxy", {}), lim["benchmark"])
    held, watch = {x["ticker"]: x for x in read_csv("portfolio/holdings.csv")}, {x["ticker"]: x for x in read_csv("portfolio/watchlist.csv")}
    outside = [t for t in watch if t not in held]
    selling = sectors.selling_of(held.values())
    sec = sectors.compare(r, sectors.load(), selling, today)
    errors, wpx = {}, None
    if outside:
        try:
            wpx = prices(outside, period="1y")
        except SystemExit as e:
            errors["观察仓行情"] = str(e)
    vs, bad = advice.verdicts()
    if bad:
        errors["研究结论文件"] = "；".join(bad)
    alerts = mon["alerts"] if mon else list(monitor.STATE().get("alerts", {}).values())
    failed = mon["failed"] if mon else {}
    stocks, port = {}, sum(r["weights"][t] * ret[t] for t in names)
    wk = lambda s: (1 + s).resample("W-FRI").prod() - 1
    for t in [*names, *outside]:
        src = px if t in held else wpx
        h, row = t in held, held.get(t) or watch[t]
        if src is None or t not in src:
            stocks[t] = {"held": h, "name": row.get("name") or t, "error": "没有行情", "theme": row["theme"], "is_fund": False, "note": row["note"]}
            continue
        x = {"held": h, "name": (row["note"].split("；")[0] if h else row.get("name")) or t, "note": row["note"], "theme": row["theme"],
             "currency": row.get("currency") or ("JPY" if t.endswith(".T") else "USD"), "is_fund": t in lim["not_single_stock"],
             "weight": r["weights"].get(t, 0.0), "look_through": r["look_through_min"].get(t), "risk_contribution": r["risk_contribution"].get(t), **price_stats(src[t])}
        if not h:
            a, b = wk(src[t].dropna().pct_change().dropna().tz_localize(None)), wk(port)
            j = pd.concat([a, b], axis=1).dropna()
            x["corr_portfolio"] = float(j.iloc[:, 0].corr(j.iloc[:, 1])) if len(j) >= 20 else None
        stocks[t] = x
    singles = [t for t, x in stocks.items() if not x["is_fund"] and "price" in x]
    with ThreadPoolExecutor(4) as ex:
        val = dict(zip(singles, ex.map(lambda t: fundamentals_of(t, (watch.get(t) or {}).get("cik"), stocks[t]["price"]), singles)))
        cals = dict(zip(singles, ex.map(calendar, singles)))
    log, box = read_csv("decisions/log.csv"), monitor.STATE().get("inbox", {}).values()
    for t in stocks:
        s = stocks[t]
        s["valuation"] = val.get(t)
        s["next_earnings"] = next((d for d in cals.get(t, {}).get("earnings", []) if d >= today), None)
        s["verdict"] = vs.get(t)
        s["suggestion"] = advice.suggest(t, s, r, lim, rules, vs.get(t), alerts, today, [d for d in log if d["ticker"] == t], [a for a in box if a["id"].startswith("filing:") and a.get("ticker") == t], sec)
    try:
        perf = performance.compute(r, px, curs, fx, ret)
    except (Exception, SystemExit) as e:
        perf = None
        errors["复盘"] = f"{type(e).__name__}: {e}"[:200]
    try:
        dec = score_decisions.compute()
    except (Exception, SystemExit) as e:
        dec = []
        errors["决策评分"] = f"{type(e).__name__}: {e}"[:200]
    nw = news.load(today)
    if nw["errors"]:
        errors["新闻文件"] = "；".join(nw["errors"])
    out = {"updated": datetime.now().isoformat(timespec="seconds"), "risk": {k: v for k, v in r.items() if k != "correlation"}, "news": nw,
           "health": advice.with_news(advice.health(r, lim, rules, vs, today, failed, selling, read_csv("portfolio/history.csv"), sec), nw, today),
           "alerts": alerts, "failed": failed, "stocks": stocks, "events": events(stocks, cals, rules, today, sec), "sectors": sec, "cycle": curves(sec), "performance": perf, "decisions": dec, "errors": errors}
    common.save("risk.json", r)
    common.save("dashboard.json", out)
    return out


@contextmanager
def lock():
    """界面和定时任务不能同时更新。超过 10 分钟的锁视为残留。"""
    p = common.DATA / "update.lock"
    common.DATA.mkdir(exist_ok=True)
    if p.exists() and time.time() - p.stat().st_mtime > 600:
        p.unlink()
    try:
        open(p, "x").close()
    except FileExistsError:
        raise RuntimeError("另一个更新正在进行，请稍后再试")
    try:
        yield
    finally:
        p.unlink(missing_ok=True)


def update(notify=False):
    """完整更新：先跑监测，再汇总。"""
    with lock():
        return build(monitor.execute(notify))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--notify", action="store_true", help="有新提醒时弹出 Windows 通知")
    try:
        d = update(a.parse_args().notify)
    except (Exception, SystemExit) as e:
        with open(ROOT / "data/update_error.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M} {type(e).__name__}: {e}\n")
        raise
    print(d["health"]["overall"], d["health"]["counts"], d["errors"])
