"""每日监测，不使用 LLM。用法：python scripts/monitor.py [--notify] [--dry-run]
只把新出现或恶化的问题标为"新"。结果写入 alerts/latest.md，历史写入 alerts/history.csv。
退出码：0 无新提醒；1 有新提醒；2 有检查失败（不能视为一切正常）。"""
import argparse, base64, csv, json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import advice, common
from common import ROOT, get, read_csv

ORDER = {"行动": 0, "注意": 1, "信息": 2}
OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b}


def alert(id, level, text, severity=0.0, command=""):
    """severity 越大越严重，用于判断是否恶化。"""
    return {"id": id, "level": level, "text": text, "severity": float(severity), "command": command}


def limit_alerts(r, lim, rules, hist=(), today=None):
    out, near = [], rules["limit_warn_ratio"]
    def one(key, name, x, cap):
        if x > cap:
            out.append(alert(f"limit:{key}", "行动", f"{name} {x:.1%}，超过上限 {cap:.0%}", x / cap))
        elif x > cap * near:
            out.append(alert(f"near:{key}", "注意", f"{name} {x:.1%}，接近上限 {cap:.0%}", x / cap))
    names = {*r["weights"], *r["look_through_min"]}
    for t in names:
        if t in lim["not_single_stock"] or t.startswith("CASH"):
            continue
        d, l = r["weights"].get(t, 0), r["look_through_min"].get(t, 0)
        one(t, f"{t} 穿透后至少" if l > d + .0005 else f"{t} 占比", max(d, l), lim["max_single_stock"])
    for k, x in {**r["themes"], **r["theme_groups"]}.items():
        if k not in ("现金", "指数"):
            one(k, f"主题「{k}」", x, lim["max_theme"])
    if r["cash"] < lim["min_cash"]:
        out.append(alert("limit:cash", "行动", f"现金 {r['cash']:.1%}，低于下限 {lim['min_cash']:.0%}", lim["min_cash"] / max(r["cash"], 1e-6)))
    high, n = advice.cash_high(r, rules, hist, today or date.today().isoformat())
    if high and n >= rules.get("cash_high_days", 30):
        out.append(alert("near:cash_high", "注意", f"现金 {r['cash']:.1%}，超过上限 {rules['max_cash']:.0%} 已约 {n} 天：请决定用途，或在设置中调高上限", r["cash"] / rules["max_cash"]))
    cap = rules.get("max_foreign_currency")
    if cap:
        one("foreign", "外币资产", r["foreign_currency"], cap)
    return out


def move_alerts(name, s, cfg, held=True):
    """单日或 5 日涨跌同时超过自身波动倍数和最低幅度才提醒；波动用此前数据计算，不含本次。"""
    s = s.dropna()
    if len(s) < 60:
        return []
    out, day = [], s.pct_change().dropna()
    d, sd = float(day.iloc[-1]), float(day.iloc[:-1].std())
    wk = s.pct_change(5).dropna()
    w, sw = float(wk.iloc[-1]), float(day.iloc[:-5].std()) * 5 ** .5
    when = str(s.index[-1].date())
    if abs(d) >= max(cfg["day_sigma"] * sd, cfg["day_min"]):
        out.append(alert(f"day:{name}:{when}", "注意", f"{name} 单日 {d:+.1%}（{when}，约为平时波动的 {abs(d)/sd:.1f} 倍）", abs(d), "让 Claude 查明原因"))
    if abs(w) >= max(cfg["week_sigma"] * sw, cfg["week_min"]):
        out.append(alert(f"week:{name}:{'up' if w > 0 else 'down'}", "注意", f"{name} 近 5 个交易日 {w:+.1%}（至 {when}）", abs(w), "让 Claude 查明原因"))
    return out


def portfolio_alerts(px, curs, fx, r, rules):
    out = []
    for t in curs:
        if not t.startswith("CASH"):
            out += move_alerts(t, px[t], rules["price_move"])
    for c, s in fx.items():
        x = px[s].dropna()
        w = float(x.iloc[-1] / x.iloc[-6] - 1)
        if abs(w) >= rules["fx_week"]:
            out.append(alert(f"fx:{c}:{'up' if w > 0 else 'down'}", "注意", f"{c} 对本币近 5 日 {w:+.1%}（至 {x.index[-1].date()}）", abs(w)))
    dd = 0.0
    for t, x in r["weights"].items():
        if not t.startswith("CASH"):
            s = px[t].dropna() if curs[t] == r["base_currency"] else (px[t].ffill() * px[fx[curs[t]]].ffill()).dropna()
            dd += x * (float(s.iloc[-1] / s.max()) - 1)
    cap = rules["portfolio_drawdown_52w"]
    if -dd > cap:
        out.append(alert("drawdown", "注意", f"各持仓距自身一年高点的加权跌幅为 {dd:.1%}（各股高点不同日，不等于组合回撤），超过 {cap:.0%}", -dd / cap))
    return out


def quarter_metrics(raw):
    """每个季度末的 revenue、gross_margin、inventory_days、rpo（金额为十亿美元）。"""
    import fundamentals as f
    d = f.build(raw)
    gaap = raw["facts"]["us-gaap"]
    rpo = f.instants(gaap.get("RevenueRemainingPerformanceObligation", {}).get("units", {}).get("USD", []))
    inv = f.merge(gaap, f.STOCKS["inventory"], f.instants)
    out, prev = {}, None
    for q in d["quarters"]:
        e, m = q["end"], {}
        if q["revenue"] is not None:
            m["revenue"] = q["revenue"] / 1e9
        if q["gross_margin"] is not None:
            m["gross_margin"] = q["gross_margin"]
            cogs = q["revenue"] - q["gross_profit"]
            if e in inv and prev and cogs > 0 and 80 <= f.days(prev, e) <= 100:
                m["inventory_days"] = inv[e]["value"] / cogs * f.days(prev, e)
        if e in rpo:
            m["rpo"] = rpo[e]["value"] / 1e9
        out[e], prev = m, e
    return out


def fundamental_alerts(rules, metrics, today):
    """metrics: {代码: {季度末: {指标: 值}}}。已公布新季度但缺指标时也要提醒，不能静默通过。"""
    out = []
    for r in rules:
        qs = sorted(e for e in metrics[r["ticker"]] if e > r["after"])
        if not qs or (r.get("until") and today > r["until"]):
            continue
        e = qs[-1]
        v = metrics[r["ticker"]][e].get(r["metric"])
        if v is None:
            out.append(alert(f"missing:{r['id']}:{e}", "注意", f"{r['ticker']} {e} 季报缺少 {r['metric']}，请人工核对：{r['text']}"))
        elif OPS[r["op"]](v, r["value"]):
            gap = abs(v / r["value"] - 1)
            out.append(alert(f"rule:{r['id']}:{e}", "行动", f"{r['ticker']} {e}：{r['metric']} = {v:,.4g}。{r['text']}", 1 + gap, f"/invest-earnings {r['ticker']}"))
    return out


KEEP_DAYS = 7            # 报告里保留申报提醒的天数；界面上则显示到用户点「已读」
URGENT = {"1.02": "终止重大协议", "1.03": "破产或接管", "1.05": "重大网络安全事件", "2.04": "债务提前到期", "2.06": "重大减值", "3.01": "退市或不符合上市标准",
          "4.01": "更换审计师", "4.02": "以前的财报不可再依赖", "5.01": "控制权变更"}
EVENTS = {**URGENT, "1.01": "签订重大协议", "2.01": "完成收购或出售资产", "2.03": "新增重大债务", "2.05": "重组或裁员费用", "3.02": "未注册的股票发行", "3.03": "股东权利变更",
          "5.02": "董事、高管或薪酬变动", "7.01": "主动披露信息", "8.01": "其他重要事项"}


def filing_rows(recent, today, seen, want):
    """挑出未见过或最近 KEEP_DAYS 天内的申报。seen 为 None（首次运行）时只看最近几天。返回 (申报, 已见编号)。"""
    rows = [x for x in (dict(zip(recent, v)) for v in zip(*recent.values())) if want(x)]
    since = (date.fromisoformat(today) - timedelta(days=KEEP_DAYS)).isoformat()
    ids = [x["accessionNumber"] for x in rows[:20]]
    return [x for x in rows[:20] if x["filingDate"] >= since or (seen is not None and x["accessionNumber"] not in seen)], ids


def filing_url(cik, x):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{x['accessionNumber'].replace('-', '')}/{x.get('primaryDocument') or ''}"


def new_filings(ticker, recent, seen, today, cik=0):
    """季报、年报和财报新闻稿。"""
    rows, ids = filing_rows(recent, today, seen, lambda x: x["form"] in ("10-Q", "10-K") or (x["form"] == "8-K" and "2.02" in x["items"]))
    return [{**alert(f"filing:{x['accessionNumber']}", "行动", f"{ticker} 新{'财报新闻稿（8-K）' if x['form'] == '8-K' else x['form']}，{x['filingDate']} 提交", 0, f"/invest-earnings {ticker}"), "url": filing_url(cik, x), "ticker": ticker, "filed": x["filingDate"]} for x in rows], ids


def new_events(ticker, recent, seen, today, cik=0, held=True):
    """重大事项公告（8-K）。类型来自公司申报的项目编号；程序不判断影响大小。"""
    kinds = lambda x: [i.strip() for i in x["items"].split(",") if i.strip() in EVENTS and not ("2.02" in x["items"] and i.strip() in ("7.01", "8.01"))]
    rows, ids = filing_rows(recent, today, seen, lambda x: x["form"] in ("8-K", "8-K/A") and kinds(x))
    return [{**alert(f"event:{x['accessionNumber']}", "行动" if set(kinds(x)) & set(URGENT) else "注意",
                     f"{ticker}{'' if held else '（观察）'} 公告{'更正' if x['form'] == '8-K/A' else ''}：{'、'.join(EVENTS[i] for i in kinds(x))}，{x['filingDate']} 提交", 0, f"请解读 {ticker} {x['filingDate']} 提交的 8-K 公告及其影响"),
             "url": filing_url(cik, x)} for x in rows], ids


def due_alerts(decisions, predictions, reminders, ahead, today):
    out, lim = [], (date.fromisoformat(today) + timedelta(days=ahead)).isoformat()
    def one(id, d, text, cmd=""):
        if d and d <= lim:
            late = d < today
            out.append(alert(f"due:{id}:{'late' if late else 'soon'}", "行动" if d <= today else "注意", f"{'已过期' if late else '今天到期' if d == today else '即将到期'}（{d}）：{text}", 1 if late else 0, cmd))
    for x in decisions:
        if x["status"] == "open":
            one(x["id"], x["horizon_end"], f"{x['ticker']} 决策需重新评估", f"/invest-research {x['ticker']}")
    for i, p in enumerate(predictions):
        one(f"{p['id']}#{p['n']}", p["date"], f"预测待核对：{p['text']}", "/invest-review")
    for x in reminders:
        one("r" + x["date"] + x["text"][:8], x["date"], x["text"])
    return out


def parse_predictions(id, text):
    """决策记录中结果为空的预测行。"""
    out = []
    for m in re.finditer(r"^\|\s*(.+?)\s*\|\s*(\d{4}-\d\d-\d\d)\s*\|([^|]*)\|([^|]*)\|\s*$", text, re.M):
        out.append({"id": id, "n": len(out) + 1, "text": m[1], "date": m[2], "open": not m[4].strip()})
    return [x for x in out if x["open"]]


def diff(alerts, prev, step, failed):
    """与上次比较。返回 (新或恶化的 id, 已解除的上次提醒, 新状态)。失败的检查保留旧状态。"""
    new, state = set(), {}
    for a in alerts:
        old = prev.get(a["id"])
        if old is None or a["severity"] > old["severity"] * (1 + step) + 1e-9:
            new.add(a["id"])
            state[a["id"]] = a
        else:
            state[a["id"]] = {**a, "severity": old["severity"]}     # 保留上次提醒时的水平，缓慢恶化也能累计触发
    gone = []
    for k, old in prev.items():
        if k not in state:
            if old.get("check") in failed:
                state[k] = old
            elif not k.startswith(("filing:", "event:", "day:")):      # 一次性事件不算"解除"
                gone.append(old)
    return new, gone, state


ONCE = ("filing:", "event:", "day:", "week:", "fx:")      # 一次性事件：过去了也要等用户看到
READ = ROOT / "portfolio/alerts_read.json"                # 用户点过「已读」的提醒：{id: 提醒时间}


def read_log():
    """已读记录。损坏时当作全部未读：宁可重复显示，不可漏掉。"""
    try:
        d = json.loads(READ.read_text(encoding="utf-8")) if READ.exists() else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def keep(prev, alerts, new, read, failed, now):
    """一次性提醒的收件箱：保留到用户点已读。恶化，或读过之后再次发生，算新提醒。已读的留 30 天供恢复。"""
    is_read, out = lambda x: read.get(x["id"]) == x["raised"], {}
    for a in alerts:
        if a["id"].startswith(ONCE):
            old = prev.get(a["id"])
            again = old is None or a["severity"] > 0 and a["id"] in new and old["active"] or not old["active"] and is_read(old)
            out[a["id"]] = {**a, "raised": now if again else old["raised"], "active": True}
    old_day = (date.fromisoformat(now[:10]) - timedelta(days=30)).isoformat()
    for k, x in prev.items():
        if k not in out and not (is_read(x) and x["raised"][:10] < old_day):
            out[k] = {**x, "active": x["active"] and x.get("check") in failed}
    return out


def inbox(alerts):
    """界面「需要处理」的提醒：持续性问题按现状显示，一次性事件显示到已读。返回 (未读, 已读)。"""
    read, box = read_log(), sorted(STATE().get("inbox", {}).values(), key=lambda x: x["raised"], reverse=True)
    todo = [a for a in alerts if not a["id"].startswith(ONCE)] + [x for x in box if read.get(x["id"]) != x["raised"]]
    return sorted(todo, key=lambda a: ORDER[a["level"]]), [x for x in box if read.get(x["id"]) == x["raised"]]


def toast(title, body):
    """Windows 通知。文本以 base64 传入，不拼接进命令。"""
    b = lambda s: base64.b64encode(s.encode("utf-8")).decode()
    ps = f"""$d={{param($s)[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s))}}
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t=$x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode((& $d '{b(title)}')))
[void]$t.Item(1).AppendChild($x.CreateTextNode((& $d '{b(body)}')))
$id='{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))"""
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], capture_output=True, timeout=30)
    if r.returncode:
        print("通知发送失败（提醒已写入文件）")


def report(alerts, new, gone, failed, now):
    alerts = sorted(alerts, key=lambda a: (a["id"] not in new, ORDER[a["level"]], a["id"]))
    L = [f"# 监测提醒 {now:%Y-%m-%d %H:%M}", ""]
    if failed:
        L += ["## 检查失败（不能视为正常）", *[f"- {k}：{v}" for k, v in failed.items()], ""]
    for title, keep in (("新出现或恶化", True), ("持续中（之前已提醒）", False)):
        rows = [a for a in alerts if (a["id"] in new) == keep]
        L += [f"## {title}（{len(rows)}）"]
        L += [f"- 【{a['level']}】{a['text']}" + (f" → `{a['command']}`" if a["command"].startswith("/") else f" → {a['command']}" if a["command"] else "") + (f"（[原文]({a['url']})）" if a.get("url") else "") for a in rows] or ["- 无"]
        L += [""]
    if gone:
        L += [f"## 已解除（{len(gone)}）", *[f"- {a['text']}" for a in gone], ""]
    return "\n".join(L + ["由程序生成，未使用 LLM。提醒不是买卖建议。", ""])


def run(today=None):
    """执行全部检查。返回 (提醒, 失败, 已见申报)。每项独立，失败互不影响。"""
    import macro, risk
    today = today or date.today().isoformat()
    rules = json.loads((ROOT / "portfolio/rules.json").read_text(encoding="utf-8"))
    lim = common.limits()
    f = STATE()
    seen = f.get("filings", {})
    held = {r["ticker"] for r in read_csv("portfolio/holdings.csv")}
    ciks = {r["ticker"]: int(r["cik"]) for r in read_csv("portfolio/watchlist.csv") if r["cik"]}

    def c_risk():
        r, px, curs, fx = risk.compute()
        common.save("risk.json", r)
        age = (date.fromisoformat(today) - date.fromisoformat(r["price_date"])).days
        out = [alert("stale", "注意", f"行情最新日期为 {r['price_date']}，可能过期")] if age > 5 else []
        return out + limit_alerts(r, lim, rules, read_csv("portfolio/history.csv"), today) + portfolio_alerts(px, curs, fx, r, rules)

    def c_macro():
        out = []
        for m in rules["macro"]:
            v = macro.summarize(macro.fetch(m["series"]))
            if OPS[m["op"]](v["value"], m["value"]):
                out.append(alert(f"macro:{m['id']}", "注意", f"{m['text']} = {v['value']}（{v['date']}），阈值 {m['op']}{m['value']}", v["value"] / m["value"]))
        return out

    def c_fund():
        ts = {r["ticker"] for r in rules["fundamental"]}
        raw = {t: json.loads(get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{ciks[t]:010d}.json")) for t in ts}
        return fundamental_alerts(rules["fundamental"], {t: quarter_metrics(x) for t, x in raw.items()}, today)

    def c_filings():
        with ThreadPoolExecutor(3) as ex:
            got = dict(zip(ciks, ex.map(lambda t: json.loads(get(f"https://data.sec.gov/submissions/CIK{ciks[t]:010d}.json"))["filings"]["recent"], ciks)))
        out = []
        for t, rec in got.items():
            rec = {k: rec[k] for k in ("form", "items", "accessionNumber", "filingDate", "primaryDocument")}
            if t in held:
                a, seen[t] = new_filings(t, rec, seen.get(t), today, ciks[t])
                out += a
            a, seen[t + "/8-K"] = new_events(t, rec, seen.get(t + "/8-K"), today, ciks[t], t in held)
            out += a
        return out

    def c_due():
        dec, pred = read_csv("decisions/log.csv"), []
        for d in dec:
            pred += parse_predictions(d["id"], (ROOT / d["file"]).read_text(encoding="utf-8"))
        return due_alerts(dec, pred, rules["reminders"], rules["reminder_days_ahead"], today)

    checks = {"仓位与行情": c_risk, "宏观": c_macro, "财务条件": c_fund, "新申报": c_filings, "到期事项": c_due}

    def safe(kv):
        try:
            return [{**a, "check": kv[0]} for a in kv[1]()], None
        except (Exception, SystemExit) as e:
            return [], f"{type(e).__name__}: {e}"[:200]

    with ThreadPoolExecutor(5) as ex:
        res = dict(zip(checks, ex.map(safe, checks.items())))
    return [a for r, _ in res.values() for a in r], {k: e for k, (_, e) in res.items() if e}, seen, rules


def STATE():
    p = common.DATA / "monitor_state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def execute(notify=False, dry=False):
    """运行监测并（除非 dry）写入状态。返回 {alerts, new, failed, text}。"""
    now, prev = datetime.now(), STATE()
    try:
        alerts, failed, seen, rules = run()
    except Exception as e:                      # 例如 rules.json 写坏：也必须让用户知道
        if notify:
            toast("投资监测运行失败", f"{type(e).__name__}: {e}"[:150])
        raise
    new, gone, state = diff(alerts, prev.get("alerts", {}), rules["worsen_step"], failed)
    text = report(alerts, new, gone, failed, now)
    if not dry:
        d = ROOT / "alerts"
        d.mkdir(exist_ok=True)
        (d / "latest.md").write_text(text, encoding="utf-8")
        h = d / "history.csv"
        first = not h.exists()
        with open(h, "a", encoding="utf-8-sig" if first else "utf-8", newline="") as fh:
            w = csv.writer(fh)
            if first:
                w.writerow(["time", "level", "id", "text"])
            w.writerows([f"{now:%Y-%m-%d %H:%M}", x["level"], x["id"], x["text"]] for x in alerts if x["id"] in new)
            w.writerows([f"{now:%Y-%m-%d %H:%M}", "检查失败", k, v] for k, v in failed.items())
        common.save("monitor_state.json", {"alerts": state, "filings": seen, "inbox": keep(prev.get("inbox", {}), alerts, new, read_log(), failed, now.isoformat(timespec="seconds"))})
    if notify and (new or failed):
        top = [x["text"] for x in sorted(alerts, key=lambda x: ORDER[x["level"]]) if x["id"] in new][:2]
        toast(f"投资监测：{len(new)} 条新提醒" + (f"，{len(failed)} 项检查失败" if failed else ""), "；".join(top) or "；".join(failed))
    return {"alerts": [{**a, "new": a["id"] in new} for a in alerts], "failed": failed, "text": text}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--notify", action="store_true", help="有新提醒或检查失败时弹出 Windows 通知")
    p.add_argument("--dry-run", action="store_true", help="不更新状态和历史")
    a = p.parse_args()
    r = execute(a.notify, a.dry_run)
    print(r["text"])
    sys.exit(2 if r["failed"] else 1 if any(x["new"] for x in r["alerts"]) else 0)


if __name__ == "__main__":
    main()
