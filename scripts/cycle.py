"""三条曲线的历史数据，写入 data/cycle.json。用法：python scripts/cycle.py [行业目标草稿.json]
技术：METR 公布的 AI 独立完成任务时长（各行业共用）。产业：代表公司单季营业利润合计（SEC）。资本：代表公司等权股价指数（Yahoo）。
雷达（可选）：Alpha Radar 的行业景气、月度指标和营收同比，地址在 news_sources.json，对应关系在 sectors.json 的 radar。
代表公司写在 sectors.json 的 reps（代码: SEC 编号）和 price_reps，用来代表行业，与是否持有无关。"""
import json, math, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
import fundamentals, news, sectors
from common import get, prices, save

START, METR = "2022-01-01", "https://metr.org/assets/benchmark_results_1_1.yaml"


def parse_metr(text):
    """[[发布日, 分钟]]，只取发布时刷新纪录的模型。"""
    out = []
    for b in re.split(r"(?m)^  (?=\S+:\s*$)", text)[1:]:
        d, m = re.search(r"release_date: (\d{4}-\d\d-\d\d)", b), re.search(r"p50_horizon_length:.*?estimate: ([\d.]+)", b, re.S)
        if d and m and "is_sota: true" in b:
            out.append([d[1], float(m[1])])
    return sorted(out)


def bucket(end):
    """按季度中点归入日历季度，返回该季度末。各公司财年不同，这样才能相加。"""
    m = date.fromisoformat(end) - timedelta(days=45)
    q = (m.month - 1) // 3 + 1
    return (date(m.year + (q == 4), q % 4 * 3 + 1, 1) - timedelta(days=1)).isoformat()


def total(series):
    """{代码: {季度末: 值}} 相加；只保留所有公司都有数据的季度。"""
    keys = set.intersection(*(set(s) for s in series.values())) if series else set()
    return [[k, sum(s[k] for s in series.values())] for k in sorted(keys) if k >= START]


def scale(points, log=False):
    """历史区间内最低为 0、最高为 100，只表示相对变化。"""
    v = [math.log(p[1]) if log else p[1] for p in points]
    lo, hi = min(v), max(v)
    return [[p[0], round(100 * (x - lo) / (hi - lo), 1) if hi > lo else 50.0] for p, x in zip(points, v)]


def curve(points, metric, source, log=False, **k):
    return {"metric": metric, "source": source, "points": scale(points, log), "last": points[-1], **k} if len(points) >= 2 else None


def radar_page(html):
    """取雷达访客页面内嵌的月度指标和营收同比。{指标名: …}, {代码: {rows, cloud}}。"""
    m = re.search(r"const serverState=", html)
    if not m:
        raise ValueError("页面结构已变化")
    d = json.JSONDecoder().raw_decode(html[m.end():])[0]
    months = {}
    for v in d["cycles"].values():
        months.setdefault(v["source"], {"name": v["source"], "date": v["date"], "score_30d": v["scores"].get("30"), "score_90d": v["scores"].get("90"), "notes": v["notes"]})
    return months, d["industry"]


def radar_pick(want, api, months, firms):
    """按 sectors.json 的 radar 取一个行业需要的内容。返回 (内容, 找不到的名称)。"""
    by, out, lost = {x["name"]: x for x in api}, {"scores": [], "months": [], "growth": []}, []
    for n in want.get("industry", []):
        out["scores"].append({k: by[n].get(k) for k in ("name", "score", "trend", "coverage", "notes")}) if n in by else lost.append(n)
    for n in want.get("months", []):
        out["months"].append(months[n]) if n in months else lost.append(n)
    for t in want.get("firms", []):
        x = firms.get(t, {})
        part, label = next(((x[k]["rows"], n) for k, n in (("cloud", "云业务收入"), ("memory", "存储分部营收")) if x.get(k, {}).get("rows")), (None, "营收"))
        rows = part or x.get("rows")                        # 分部同比附公司原文链接，优先于集团营收
        out["growth"].append({"ticker": t, "basis": label, "rows": [[r[0], r[1]] for r in rows[:6]], "source": rows[0][2] if part and len(rows[0]) > 2 else None}) if rows else lost.append(t)
    return out, lost


def radar(c, today, err):
    """请求里不带持仓信息；只读公开内容，不访问需要登录的企业研究。失败不影响三条曲线。"""
    want, src = {s["name"]: s["radar"] for s in c["sectors"] if s.get("radar")}, news.conf().get("radar", [])
    if not want or not src:
        return None
    base, months, firms = src[0]["base"].rstrip("/"), {}, {}
    try:
        api = json.loads(get(f"{base}/api/v1/industry"))
    except Exception as e:
        err["雷达行业景气"] = f"{type(e).__name__}: {e}"[:160].replace(base, "")
        return None
    try:
        months, firms = radar_page(get(f"{base}/app").decode("utf-8"))
    except Exception as e:
        err["雷达月度指标"] = f"{type(e).__name__}: {e}"[:160].replace(base, "")
    if (date.fromisoformat(today) - date.fromisoformat(api["as_of_jst"])).days > 2:
        err["雷达"] = f"数据日期 {api['as_of_jst']}，已过期"
    out = {}
    for n, w in want.items():
        out[n], lost = radar_pick(w, api["sectors"], months, firms)
        if lost and months:
            err[f"雷达 {n}"] = "找不到：" + "、".join(lost)
    return {"name": src[0]["name"], "as_of": api["as_of_jst"], "sectors": out}


def compute(c):
    err = {}
    try:
        tech = [p for p in parse_metr(get(METR).decode("utf-8")) if p[0] >= START]
        tech = curve(tech, "AI 独立完成任务的时长（50% 成功率，对数）", METR, True)
    except Exception as e:
        tech, err["技术曲线"] = None, f"{type(e).__name__}: {e}"[:160]
    need = {t: k for s in c["sectors"] for t, k in s.get("reps", {}).items()}
    def fin(t):
        try:
            return {bucket(q["end"]): q["operating_income"] for q in fundamentals.load(t, need[t])["quarters"] if q["operating_income"] is not None}
        except (Exception, SystemExit) as e:
            err[f"{t} 财务"] = f"{type(e).__name__}: {e}"[:160]
    with ThreadPoolExecutor(5) as ex:
        oi = dict(zip(need, ex.map(fin, need)))
    names, px = sorted({t for s in c["sectors"] for t in s.get("price_reps", s.get("reps", {}))}), None
    if names:
        try:
            px = prices(names, start=START).ffill()
        except (Exception, SystemExit) as e:
            err["股价"] = str(e)[:160]
    out = {}
    for s in c["sectors"]:
        reps, pr = s.get("reps", {}), list(s.get("price_reps", s.get("reps", {})))
        if not reps and not pr:
            continue
        x = {"tech": tech, "industry": None, "capital": None}
        if reps and all(oi[t] for t in reps):               # 缺一家就不画，避免合计口径变化被当成趋势
            p = total({t: oi[t] for t in reps})
            if len(p) >= 6:
                x["industry"] = curve(p, "单季营业利润合计：" + "、".join(reps), "SEC", yoy=p[-1][1] / p[-5][1] - 1 if p[-5][1] > 0 else None, qoq=p[-1][1] / p[-2][1] - 1 if p[-2][1] > 0 else None)
        if px is not None and pr:
            i = (px[pr].dropna() / px[pr].dropna().iloc[0]).mean(axis=1)
            m = i.resample("ME").last()
            p = [[min(str(d.date()), str(i.index[-1].date())), float(v)] for d, v in m.items()]
            x["capital"] = curve(p, "等权股价指数：" + "、".join(pr), "Yahoo", True, from_high=float(i.iloc[-1] / i.iloc[-252:].max() - 1), half_year=float(i.iloc[-1] / i.iloc[-127] - 1) if len(i) > 127 else None)
        out[s["name"]] = x
    today = date.today().isoformat()
    return {"as_of": today, "sectors": out, "radar": radar(c, today, err), "errors": err}


if __name__ == "__main__":
    c = sectors.load(Path(sys.argv[1]) if len(sys.argv) > 1 else sectors.FILE)
    if not c or "error" in c:
        sys.exit(c["error"] if c else "没有 portfolio/sectors.json")
    d = compute(c)
    f = lambda v: "未知" if v is None else f"{v:+.0%}"
    for n, x in d["sectors"].items():
        i, k = x["industry"], x["capital"]
        print(n, "\t产业", f"{i['last'][0]} {i['last'][1] / 1e9:.1f} 十亿美元，同比 {f(i['yoy'])}，环比 {f(i['qoq'])}" if i else "无数据",
              "\t资本", f"距一年高点 {f(k['from_high'])}，半年 {f(k['half_year'])}" if k else "无数据")
        print("   末尾读数（0–100）：", {a: b["points"][-1] for a, b in x.items() if b})
    for n, x in (d["radar"] or {"sectors": {}})["sectors"].items():
        print("雷达", n, "；".join(f"{s['name']} {s['score']}/5 {s['trend']}" for s in x["scores"]))
        for m in x["months"]:
            print(f"   {m['name']} {m['date']}：" + "；".join(m["notes"]))
        for g in x["growth"]:
            print(f"   {g['ticker']} {g['basis']}同比（新到旧）：" + "，".join(f"{r[1]:+.0f}%" for r in g["rows"]))
    print("失败：", d["errors"] or "无")
    save("cycle.json", d)
