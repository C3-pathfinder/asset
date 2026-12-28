"""从 SEC 结构化数据取季度财务数据。用法：python scripts/fundamentals.py MU [--cik 723125]"""
import argparse, json, sys
from datetime import date
from common import ROOT, get, read_csv, save

FLOWS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities",
                            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}
STOCKS = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "short_term_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                               "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "DebtSecuritiesCurrent"],
    "long_term_securities": ["AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", "MarketableSecuritiesNoncurrent"],
    "debt_current": ["DebtCurrent", "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "debt_noncurrent": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "inventory": ["InventoryNet"],
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "equity": ["StockholdersEquity"],
}


COGS = ["CostOfRevenue", "CostOfGoodsAndServicesSold"]


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def quarterly(facts):
    """{季度末: 值}。直接取单季值；没有则用同一起点的累计值相减（Q4 = 全年 - 前三季）。"""
    latest = {}
    for f in facts:
        if "start" in f and f.get("form", "").startswith(("10-K", "10-Q")):
            k = (f["start"], f["end"])
            if k not in latest or f["filed"] >= latest[k]["filed"]:
                latest[k] = f
    out = {}
    for (s, e), f in latest.items():
        if 80 <= days(s, e) <= 100:
            out[e] = {"value": f["val"], "derived": False, "accn": f["accn"]}
    for (s, e), f in latest.items():
        if e in out:
            continue
        for (s2, e2), g in latest.items():
            if s2 == s and e2 < e and 80 <= days(e2, e) <= 100:
                out[e] = {"value": f["val"] - g["val"], "derived": True, "accn": f["accn"]}
                break
    return out


def instants(facts):
    out = {}
    for f in facts:
        if f.get("form", "").startswith(("10-K", "10-Q")):
            if f["end"] not in out or f["filed"] >= out[f["end"]]["filed"]:
                out[f["end"]] = f
    return {e: {"value": f["val"], "derived": False, "accn": f["accn"]} for e, f in out.items()}


def merge(gaap, tags, fn):
    """按优先级合并多个标签，记录每期用了哪个。"""
    out = {}
    for tag in tags:
        for e, v in fn(gaap.get(tag, {}).get("units", {}).get("USD", [])).items():
            out.setdefault(e, {**v, "tag": tag})
    return out


def ttm(quarters, key):
    """最近四季之和；缺任何一季或四季不连续都返回 None。"""
    q = quarters[-4:]
    if len(q) < 4 or any(x[key] is None for x in q) or not 260 <= days(q[0]["end"], q[-1]["end"]) <= 285:
        return None
    return sum(x[key] for x in q)


def build(raw, n=24, today=None):
    gaap = raw["facts"].get("us-gaap", {})
    flows = {k: merge(gaap, t, quarterly) for k, t in FLOWS.items()}
    for e, c in merge(gaap, COGS, quarterly).items():  # 公司未直接申报毛利时：收入 - 营业成本
        if e not in flows["gross_profit"] and e in flows["revenue"]:
            flows["gross_profit"][e] = {**c, "value": flows["revenue"][e]["value"] - c["value"], "derived": True,
                                        "tag": f"收入 - {c['tag']}"}
    stocks = {k: merge(gaap, t, instants) for k, t in STOCKS.items()}
    ends = sorted(set(flows["revenue"]) | set(flows["net_income"]))[-n:]
    if not ends:
        sys.exit("没有 10-Q/10-K 的 us-gaap 数据，请改从公司财报取数")
    warnings, rows = [], []
    for e in ends:
        r = {"end": e, **{k: flows[k].get(e, {}).get("value") for k in FLOWS}}
        rev, ocf, cap = r["revenue"], r["operating_cash_flow"], r["capex"]
        r["free_cash_flow"] = ocf - cap if None not in (ocf, cap) else None
        for m, k in (("gross_margin", "gross_profit"), ("operating_margin", "operating_income"), ("net_margin", "net_income")):
            r[m] = r[k] / rev if rev and r[k] is not None else None
        r["derived"] = [k for k in FLOWS if flows[k].get(e, {}).get("derived")]
        rows.append(r)
    last = ends[-1]
    bal = {"end": last, **{k: stocks[k].get(last, {}).get("value") for k in STOCKS}}
    src = {k: {"tag": v[last]["tag"], "accn": v[last]["accn"]} for k, v in {**flows, **stocks}.items() if last in v}
    missing = [k for k in FLOWS if rows[-1][k] is None] + [k for k in STOCKS if bal[k] is None]
    if missing:
        warnings.append(f"最新一期缺失（未知，不等于零）：{', '.join(missing)}")
    eq = [f["val"] for f in gaap.get("EquitySecuritiesFvNi", {}).get("units", {}).get("USD", []) if f["end"] == last]
    if eq and eq[-1] > 0:
        warnings.append(f"另持有约 {eq[-1] / 1e9:.1f} 十亿美元有报价的股权投资，未计入现金和净负债")
    lti = [f["val"] for f in gaap.get("LongTermInvestments", {}).get("units", {}).get("USD", []) if f["end"] == last]
    if lti and bal["long_term_securities"] is None:
        warnings.append(f"另有长期投资约 {lti[-1] / 1e9:.1f} 十亿美元，可能含不易变现的股权，未计入净负债")
    age = days(last, (today or date.today()).isoformat())
    if age > 135:
        warnings.append(f"最新季度末为 {last}，距今 {age} 天，可能已有更新的财报")
    sh = [f for t in raw["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).values() for f in t]
    shares = None
    if sh:
        s = max(sh, key=lambda f: (f["end"], f["filed"]))
        if days(s["end"], last) <= 100:
            shares = {"value": s["val"], "date": s["end"], "basis": "申报文件封面流通股数（未计稀释）"}
    if not shares:
        dil = [f for f in gaap.get("WeightedAverageNumberOfDilutedSharesOutstanding", {}).get("units", {}).get("shares", []) if f["end"] == last]
        if dil:
            s = max(dil, key=lambda f: (f["filed"], f["start"]))
            shares = {"value": s["val"], "date": last, "basis": "稀释加权平均股数"}
        else:
            warnings.append("股数未知")
    return {"entity": raw["entityName"], "currency": "USD", "quarters": rows, "balance": bal, "shares": shares,
            "ttm": {k: ttm(rows, k) for k in [*FLOWS, "free_cash_flow"]}, "latest_sources": src, "warnings": warnings}


def load(ticker, cik=None):
    ticker = ticker.upper()
    if not cik:
        hit = [r for r in read_csv("portfolio/watchlist.csv") if r["ticker"].upper() == ticker and r["cik"]]
        if not hit:
            sys.exit(f"{ticker} 没有 CIK。请在 portfolio/watchlist.csv 添加，或用 --cik 指定")
        cik = hit[0]["cik"]
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    d = build(json.loads(get(url)))
    f = ROOT / "portfolio/shares_manual.json"          # 多类股份公司：接口只有加权平均数时，用人工核对的封面股数
    m = json.loads(f.read_text(encoding="utf-8")).get(ticker) if f.exists() else None
    if m and d["shares"] and "加权平均" in d["shares"]["basis"]:
        d["shares"] = {"value": m["value"], "date": m["date"], "basis": m["source"]}
        if days(m["date"], d["quarters"][-1]["end"]) > 0:
            d["warnings"].append(f"人工填写的股数截至 {m['date']}，早于最新季度，请更新 portfolio/shares_manual.json")
    return {"ticker": ticker, "source": url, **d}


def bn(x):
    return "未知".rjust(8) if x is None else f"{x / 1e9:9.2f}"


def pct(x):
    return "未知".rjust(6) if x is None else f"{x:7.1%}"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--cik")
    a = p.parse_args()
    d = load(a.ticker, a.cik)
    print(f"{d['entity']}（十亿美元）\n季度末       收入      净利润    经营现金流  自由现金流  毛利率  营业利润率")
    for r in d["quarters"][-8:]:
        print(r["end"], bn(r["revenue"]), bn(r["net_income"]), bn(r["operating_cash_flow"]), bn(r["free_cash_flow"]),
              pct(r["gross_margin"]), pct(r["operating_margin"]))
    print("近四季合计:", {k: bn(v).strip() for k, v in d["ttm"].items()})
    print("资产负债:", {k: v if k == "end" else bn(v).strip() for k, v in d["balance"].items()})
    for w in d["warnings"]:
        print("警告：", w)
    save(f"{d['ticker']}_fundamentals.json", d)
