"""决策后回报与基准比较（含股息，未计税费和汇率）。用法：python scripts/score_decisions.py"""
from datetime import date, timedelta
from common import limits, prices, read_csv, save


def total_return(series, start, end):
    """从 start 之后第一个交易日收盘算起，避免用到决策当时还不知道的价格。"""
    s = series.dropna()
    s = s[(s.index > start) & (s.index <= end)]
    return float(s.iloc[-1] / s.iloc[0] - 1) if len(s) >= 2 else None


def compute():
    """返回各决策与基准的回报；没有记录时返回空列表。"""
    rows, bench = read_csv("decisions/log.csv"), limits()["benchmark"]
    if not rows:
        return []
    first = date.fromisoformat(min(r["date"] for r in rows)) - timedelta(days=10)  # 多取几天，当天的新决策也能运行
    px = prices([r["ticker"] for r in rows] + [bench], start=first.isoformat())
    out = []
    for r in rows:
        end = min(r["horizon_end"] or "9999", date.today().isoformat())
        a, b = total_return(px[r["ticker"]], r["date"], end), total_return(px[bench], r["date"], end)
        x = {**r, "return": a, "benchmark_return": b, "excess": a - b if None not in (a, b) else None}
        out.append(x)
    return out


def main():
    out, bench = compute(), limits()["benchmark"]
    if not out:
        print("还没有决策记录。")
        return
    for x in out:
        a, b, r = x["return"], x["benchmark_return"], x
        print(r["id"], r["action"], *(f"{n} {'未知' if v is None else f'{v:.1%}'}" for n, v in (("标的", a), ("基准", b), ("超额", x["excess"]))))
    print("卖出或不行动的决策：超额为负才说明判断有利。" + ("样本少于 20，不足以判断能力。" if len(out) < 20 else ""))
    save("decision_scores.json", {"benchmark": bench, "decisions": out})


if __name__ == "__main__":
    main()
