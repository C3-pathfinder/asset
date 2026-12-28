"""复盘：实际记录期的组合回报，以及按当前占比回推的假设回报；均为日元（本币）、含股息，与 SPY、QQQ 比较。"""
import pandas as pd
from common import limits, prices, read_csv

BENCH = {"SPY": "标普500", "QQQ": "纳斯达克100"}


def base_values(px, curs, base, fx):
    """换成本币的每日价格，按日本日期对齐：美股收盘在日本是次日清晨，因此美元资产日期 +1 天。"""
    one = pd.Timedelta(days=1)
    end = max(px[t].dropna().index[-1] + (one if c == "USD" else 0 * one) for t, c in curs.items())
    idx = pd.date_range(px.index[0], min(end, pd.Timestamp.now().normalize()))
    out = {}
    for t, c in curs.items():
        s = px[t].dropna()
        if c == "USD":
            s = s.set_axis(s.index + pd.Timedelta(days=1))
        s = s.reindex(idx).ffill()
        out[t] = s if c == base else s * px[fx[c]].dropna().reindex(idx).ffill()
    return pd.DataFrame(out)


def tracked(history, val):
    """逐段计算：每次更新持仓为一段，段内按占比买入后持有，段间相乘。返回以 1 为起点的序列和各持仓累计贡献。"""
    dates = sorted({h["date"] for h in history})
    level, parts, contrib = 1.0, [], {}
    for i, d in enumerate(dates):
        d0 = pd.Timestamp(d)
        end = pd.Timestamp(dates[i + 1]) if i + 1 < len(dates) else val.index[-1]
        w = {h["ticker"]: float(h["weight"]) for h in history if h["date"] == d}
        tot = sum(w.values())
        seg = val.loc[d0:end]
        if seg.empty:
            continue
        acc = pd.Series(0.0, index=seg.index)
        for t, x in w.items():
            g = pd.Series(1.0, index=seg.index) if t.startswith("CASH") else seg[t] / seg[t].iloc[0]
            if g.isna().any():
                raise ValueError(f"{t} 在 {d} 之后缺少行情")
            acc += x / tot * g
            contrib[t] = contrib.get(t, 0) + level * x / tot * float(g.iloc[-1] - 1)
        parts.append(level * acc)
        level = float(parts[-1].iloc[-1])
    s = pd.concat(parts)
    return s[~s.index.duplicated(keep="last")], contrib


def thin(s, n=260):
    s = s.iloc[::max(1, len(s) // n)] if len(s) > n else s
    return [[str(i.date()), round(float(v), 5)] for i, v in s.items()]


def windows(series):
    """各区间回报；不足该区间则为 None。"""
    end, out = series.index[-1], {}
    for n, off in (("1个月", pd.DateOffset(months=1)), ("3个月", pd.DateOffset(months=3)), ("6个月", pd.DateOffset(months=6)), ("1年", pd.DateOffset(years=1))):
        s = series[series.index <= end - off]
        # 1 年行情首日可能晚几天，允许 7 天误差
        base = s.iloc[-1] if len(s) else series.iloc[0] if (series.index[0] - (end - off)).days <= 7 else None
        out[n] = None if base is None else float(series.iloc[-1] / base - 1)
    return out


def compute(r, px, curs, fx, ret):
    """r、px 等来自 risk.compute；ret 为 returns_frame 的本币日收益。"""
    lim, base = limits(), r["base_currency"]
    hist = read_csv("portfolio/history.csv")
    hc = {h["ticker"]: h["currency"] for h in hist if not h["ticker"].startswith("CASH")}
    need = {**hc, **{b: "USD" for b in BENCH}}
    f2 = {c: f"{c}{base}=X" for c in {*need.values()} if c != base}
    first = min(h["date"] for h in hist)
    p = prices([*need, *f2.values()], start=str((pd.Timestamp(first) - pd.Timedelta(days=14)).date()))
    p.index = p.index.tz_localize(None) if p.index.tz else p.index
    val = base_values(p, need, base, f2)
    act, contrib = tracked(hist, val)
    b = val.loc[act.index[0]:, list(BENCH)]
    actual = {"start": first, "days": (act.index[-1] - act.index[0]).days, "snapshots": len({h["date"] for h in hist}),
              "series": {"组合": thin(act), **{n: thin(b[k] / b[k].iloc[0]) for k, n in BENCH.items()}},
              "total": {"组合": float(act.iloc[-1] - 1), **{n: float(b[k].iloc[-1] / b[k].iloc[0] - 1) for k, n in BENCH.items()}},
              "contribution": dict(sorted(contrib.items(), key=lambda kv: kv[1]))}
    # 假设：过去一年一直保持当前占比（每日再平衡）
    names = [t for t in r["weights"] if not t.startswith("CASH")]
    lines = {"当前占比": (1 + sum(r["weights"][t] * ret[t] for t in names)).cumprod()}
    miss = [b for b in BENCH if b not in px]          # 持仓和代理都不含该基准时，另外下载
    if miss:
        x = prices(miss, period="1y")
        x.index = x.index.tz_localize(None) if x.index.tz else x.index
        px = px.join(x, how="left")
    full = px.ffill()
    for k, n in BENCH.items():
        x = full[k].pct_change(fill_method=None)
        if base != "USD":
            x = (1 + x) * (1 + full[fx["USD"]].pct_change(fill_method=None)) - 1
        lines[n] = (1 + x.iloc[1:].fillna(0)).cumprod()
    hypo = {"series": {n: thin(s) for n, s in lines.items()}, "windows": {n: windows(s) for n, s in lines.items()}}
    rows = []
    cost = {h["ticker"]: h for h in read_csv("portfolio/holdings.csv")}
    for t in names:
        c = cost.get(t, {}).get("cost")
        raw = float(px[t].dropna().iloc[-1])
        ok = c and t not in lim.get("proxy_holdings", [])
        rows.append({"ticker": t, "since_cost": raw / float(c) - 1 if ok else None, "tracked_contribution": contrib.get(t),
                     **windows((1 + ret[t][px[t].first_valid_index():]).cumprod())})
    return {"actual": actual, "hypothetical": hypo, "holdings": rows}
