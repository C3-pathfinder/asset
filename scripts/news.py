"""每日新闻：收集输入、校验 LLM 的筛选结果、显示到界面的「持仓健康」。程序不判断新闻的影响。
用法：python scripts/news.py fetch      取信息源和需要对照的条件 → data/news_inputs.json
      python scripts/news.py publish    校验 research/news/今天.json，通过后更新界面数据"""
import hashlib, json, re, sys
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
import advice, common
from common import ROOT, read_csv

DIR = ROOT / "research/news"
CONF = ROOT / "portfolio/news_sources.json"      # 信息源地址
READ = ROOT / "portfolio/news_read.json"          # 用户点过「已读」的新闻：{id: {version, date}}
TEXT = ("id", "ticker", "headline", "why", "touches", "published")
DAY = re.compile(r"\d{4}-\d\d-\d\d")


def problems(doc, day, known, own_hosts=()):
    """返回不合格之处；空列表表示通过。"""
    bad = []
    def isday(x):
        try:
            return bool(DAY.fullmatch(x)) and bool(date.fromisoformat(x))
        except (TypeError, ValueError):
            return False
    if not isinstance(doc, dict) or doc.get("date") != day:
        return [f"date 必须是 {day}"]
    src = doc.get("sources")
    if not isinstance(src, list) or not src or not all(isinstance(s, dict) and s.get("name") and s.get("status") in ("ok", "fail") for s in src):
        bad.append("sources 须列出查过的来源，每项含 name 和 status（ok 或 fail）")
    if not isinstance(doc.get("items"), list) or not isinstance(doc.get("screened"), list):
        return bad + ["items 和 screened 必须是列表，没有就写 []"]
    seen = set()
    for i, x in enumerate(doc["items"]):
        n = f"items[{i}]"
        if not isinstance(x, dict) or not all(isinstance(x.get(k), str) and x[k].strip() for k in TEXT):
            bad.append(f"{n} 缺少字段或不是文字：{'、'.join(TEXT)}")
            continue
        if x["id"] in seen:
            bad.append(f"{n} id 重复：{x['id']}")
        seen.add(x["id"])
        if x["ticker"] not in known:
            bad.append(f"{n} ticker 不在持仓或观察清单（影响整个组合时写「组合」）：{x['ticker']}")
        if x.get("level") not in ("行动", "注意") or x.get("direction") not in ("利空", "利好", "待定") or x.get("status") not in ("open", "closed"):
            bad.append(f"{n} level 用 行动/注意；direction 用 利空/利好/待定；status 用 open/closed")
        if not isday(x["published"]) or x["published"] > day:
            bad.append(f"{n} published 不是有效日期，或在未来")
        good, hosts = 0, set()
        for s in x.get("sources") if isinstance(x.get("sources"), list) else []:
            s = s if isinstance(s, dict) else {}
            u, g = s.get("url") or "", s.get("grade")
            host = (urlsplit(u).hostname or "").removeprefix("www.") if isinstance(u, str) and re.match(r"https?://\S+$", u) else ""
            if g not in ("A", "B", "C", "D") or not s.get("name") or (g != "D" and not host):
                bad.append(f"{n} 每个来源须有 name、grade（A–D）；A–C 级须有原文网址")
            elif host in own_hosts:
                bad.append(f"{n} 雷达是汇总，不是原文：引用它给出的原始链接；只有雷达时不填网址、记 D 级")
            elif g == "A":
                good += 1
            elif g != "D":
                hosts.add(host)
        if not good and len(hosts) < 2:
            bad.append(f"{n} 证据不足：至少一个 A 级，或两个不同网站的 B/C 级来源；不够就放进 screened")
    return bad


def conf():
    return json.loads(CONF.read_text(encoding="utf-8")) if CONF.exists() else {}


def own_hosts():
    return {urlsplit(s["base"]).hostname for s in conf().get("radar", [])}


def known():
    return {"组合", *(x["ticker"] for f in ("holdings", "watchlist") for x in read_csv(f"portfolio/{f}.csv"))}


def version(x):
    """内容指纹：同一条新闻有了新内容，已读的也会重新出现。"""
    return hashlib.sha256(json.dumps([x[k] for k in ("level", "direction", "status", "headline", "why")], ensure_ascii=False).encode()).hexdigest()[:12]


def read_log():
    """已读记录。文件损坏时返回空：宁可重复显示，不可漏掉。"""
    if not READ.exists():
        return {}, None
    try:
        d = json.loads(READ.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not all(isinstance(v, dict) and v.get("version") for v in d.values()):
            raise ValueError("格式错误")
        return d, None
    except ValueError as e:
        return {}, f"{READ.name}：{e}（已读记录暂时无效，全部重新显示）"


def mark(id, ver, on, today):
    """标为已读或恢复。返回要写入的内容；找不到该条，或内容刚被更新过，返回 None。"""
    now, log = load(today), read_log()[0]
    x = next((x for x in now["items"] + now["read"] if x["id"] == id), None)
    if not x or (on and x["version"] != ver):
        return None
    log.pop(id, None)
    if on:
        log[id] = {"version": ver, "date": today}
    return log


def load(today):
    """界面用的新闻。用户点「已读」之前一直显示，不会过期；同一 id 以最新一天的内容为准。"""
    items, last, bad, ks, hs = {}, None, [], known(), own_hosts()
    for p in sorted(DIR.glob("????-??-??.json")):
        if p.stem > today:
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            err = problems(doc, p.stem, ks | {x.get("ticker") for x in doc.get("items", [])}, hs)     # 卖出后旧记录仍有效
        except (ValueError, AttributeError, TypeError) as e:
            err = [f"{type(e).__name__}: {e}"]
        if err:
            bad.append(f"{p.name}：{err[0]}")
            continue
        last = doc
        items.update({x["id"]: x for x in doc["items"]})
    log, err = read_log()
    if err:
        bad.append(err)
    live, read = [], []
    for x in items.values():
        x["version"], r = version(x), log.get(x["id"])
        if r and (r["version"] == x["version"] or x["status"] == "closed"):      # 已读的事了结了，不必再提醒
            read.append({**x, "read": r.get("date")})
        else:
            live.append(x)
    read.sort(key=lambda x: x["read"] or "", reverse=True)
    live.sort(key=lambda x: x["published"], reverse=True)
    live.sort(key=lambda x: x["level"] != "行动")
    return {"checked": last and last["date"], "sources": last["sources"] if last else [], "screened": last["screened"] if last else [], "items": live, "read": read[:20], "errors": bad}


def radar(base):
    """用户自己的 Alpha Radar，只读公开摘要。请求里不带任何持仓信息。"""
    out = {}
    for name in ("today", "industry"):          # today 已含 KOL 共识
        out[name] = json.loads(common.get(f"{base}/api/v1/{name}", timeout=30))
        out[name].pop("url", None)
    return out


def fetch():
    today = date.today()
    now = load(today.isoformat())
    last = now["checked"]
    if last == today.isoformat():               # 同一天重跑：沿用当天的起点
        old = [p.stem for p in DIR.glob("????-??-??.json") if p.stem < last]
        last = max(old) if old else None
    since = max(last or "", (today - timedelta(days=7)).isoformat())
    out = {"today": today.isoformat(), "since": since, "sources": [], "radar": {}, "unread_items": now["items"], "read_items": now["read"], "file_errors": now["errors"]}
    if not conf().get("radar"):
        out["sources"].append({"name": "Alpha Radar", "status": "fail", "note": "没有配置 portfolio/news_sources.json"})
    for s in conf().get("radar", []):
        try:
            got = radar(s["base"].rstrip("/"))
            asof = got["today"]["as_of_jst"]
            old = asof < (today - timedelta(days=2)).isoformat()
            out["radar"][s["name"]] = got
            out["sources"].append({"name": s["name"], "status": "fail" if old else "ok", "note": f"数据日期 {asof}" + ("，已过期" if old else "")})
        except Exception as e:
            out["sources"].append({"name": s["name"], "status": "fail", "note": f"{type(e).__name__}: {e}"[:160].replace(s["base"], "")})
    held, vs = {x["ticker"]: x for x in read_csv("portfolio/holdings.csv")}, advice.verdicts()[0]
    names = {**{x["ticker"]: x for x in read_csv("portfolio/watchlist.csv")}, **held}
    out["stocks"] = [{"ticker": t, "held": t in held, "note": x["note"], "theme": x["theme"], "conclusion": vs.get(t, {}).get("action_held"),
                      **{k: vs.get(t, {}).get(k) or [] for k in ("reasons", "risks", "exit", "add_when")}} for t, x in names.items() if not t.startswith("CASH")]
    import monitor
    st = monitor.STATE().get("alerts", {})
    out["filings"] = [{k: a.get(k) for k in ("id", "text", "url")} for i, a in st.items() if i.startswith(("event:", "filing:"))]
    common.save("news_inputs.json", out)
    print("检查区间：", since, "至", out["today"])
    for s in out["sources"]:
        print(f"{s['name']}：{s['status']} {s['note']}")
    print(f"近期公告 {len(out['filings'])} 条；未读的旧新闻 {len(now['items'])} 条")


def publish():
    day = date.today().isoformat()
    p = DIR / f"{day}.json"
    if not p.exists():
        sys.exit(f"没有找到 {p.relative_to(ROOT)}")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        sys.exit(f"不是有效的 JSON：{e}")
    bad = problems(doc, day, known(), own_hosts())
    if bad:
        sys.exit("未通过，界面没有更新：\n" + "\n".join(f"- {b}" for b in bad))
    d = common.DATA / "dashboard.json"
    if not d.exists():
        sys.exit("新闻文件合格，但没有界面数据：请先运行 python scripts/dashboard.py")
    dash = json.loads(d.read_text(encoding="utf-8"))
    dash["news"] = load(day)
    dash["health"] = advice.with_news(dash["health"], dash["news"], day)
    common.save("dashboard.json", dash)
    print(f"已更新界面：重大新闻 {len(dash['news']['items'])} 条，筛掉 {len(doc['screened'])} 条")


if __name__ == "__main__":
    {"fetch": fetch, "publish": publish}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
