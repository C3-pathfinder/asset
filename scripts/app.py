"""本地界面。用法：python scripts/app.py [--no-browser]，地址 http://127.0.0.1:8791
只监听本机；不下单、不连接券商；写入前备份到 portfolio/backup/。"""
import argparse, csv, io, json, os, re, secrets, shutil, subprocess, sys, threading, traceback, webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import advice, common, dashboard, monitor, news, risk, sectors
from common import ROOT, limits, read_csv

PORT = int(os.environ.get("ASSET_PORT", 8791))
TASK = os.environ.get("ASSET_TASK", "AssetDashboardUpdate")
TOKEN = secrets.token_urlsafe(24)
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
H_COLS, W_COLS = ["ticker", "weight", "shares", "as_of", "cost", "currency", "theme", "note"], ["ticker", "cik", "theme", "note", "name"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WRITE = threading.Lock()
JOB = {"running": False, "again": False, "error": None, "finished": None}


class Bad(Exception):
    """用户输入有误，信息直接显示。"""


# ---------- 文件 ----------
def store(name, text):
    p = ROOT / "portfolio" / name
    if p.exists():
        b = ROOT / "portfolio/backup"
        b.mkdir(exist_ok=True)
        shutil.copy2(p, b / f"{p.stem}_{datetime.now():%Y%m%d-%H%M%S-%f}{p.suffix}")
    common.write(p, text)


def store_csv(name, cols, rows):
    f = io.StringIO()
    w = csv.DictWriter(f, cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    store(name, f.getvalue())


def rules():
    return json.loads((ROOT / "portfolio/rules.json").read_text(encoding="utf-8"))


def dump(x):
    return json.dumps(x, ensure_ascii=False, indent=2)


# ---------- 输入检查 ----------
def text(x, n=200):
    x = re.sub(r"[\r\n\t]+", " ", str(x or "")).strip()[:n]
    return "'" + x if x[:1] in "=+@" else x          # 避免在 Excel 中被当作公式


def num(x, lo, hi, what):
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise Bad(f"{what} 不是数字")
    if not lo <= v <= hi:
        raise Bad(f"{what} 应在 {lo:g} 到 {hi:g} 之间")
    return v


def ticker(x):
    t = str(x or "").strip().upper()
    if not TICKER.match(t):
        raise Bad("代码格式不对。美股如 AMD，日股如 7203.T")
    return t


def day(x):
    try:
        return date.fromisoformat(str(x)).isoformat()
    except ValueError:
        raise Bad("日期格式应为 YYYY-MM-DD")


def clean(rows):
    """检查界面提交的持仓并补齐字段；占比为百分数。"""
    old, out = {r["ticker"]: r for r in read_csv("portfolio/holdings.csv")}, []
    for r in rows or []:
        t = str(r.get("ticker", "")).upper()
        t = t if t.startswith("CASH_") and t[5:].isalpha() and len(t) == 8 else ticker(t)
        w = num(r.get("weight"), 0, 100, f"{t} 的占比")
        if w == 0 and not t.startswith("CASH"):
            continue
        b = old.get(t, {})
        cost = r.get("cost")
        out.append({"ticker": t, "weight": f"{w:g}", "shares": "", "as_of": date.today().isoformat(), "cost": "" if cost in (None, "") else f"{num(cost, 1e-6, 1e9, f'{t} 的成本'):g}",
                    "currency": b.get("currency") or text(r.get("currency"), 3).upper(), "theme": b.get("theme") or text(r.get("theme"), 20), "note": text(r.get("note", b.get("note")), 200),
                    "fund": bool(r.get("fund")), "leverage": num(r.get("leverage") or 1, 1, 5, "杠杆倍数"), "cik": text(r.get("cik"), 10), "name": text(r.get("name"), 60)})
    if len({r["ticker"] for r in out}) != len(out):
        raise Bad("有重复的代码")
    if not any(not r["ticker"].startswith("CASH") for r in out):
        raise Bad("至少要有一项非现金持仓")
    for r in out:
        if not re.fullmatch("[A-Z]{3}", r["currency"]) or not r["theme"]:
            raise Bad(f"{r['ticker']} 缺少币种或主题")
    s = sum(float(r["weight"]) for r in out)
    if not 99.5 <= s <= 100.5:
        raise Bad(f"占比合计 {s:.2f}%，应为 100%（允许误差 0.5%）")
    return out


# ---------- 操作 ----------
def save_holdings(b):
    rows = clean(b.get("rows"))
    known, watch, lim = {r["ticker"] for r in read_csv("portfolio/holdings.csv")}, read_csv("portfolio/watchlist.csv"), limits()
    seen, changed = {w["ticker"] for w in watch}, False
    for r in rows:
        if r["ticker"] in known or r["ticker"].startswith("CASH"):
            continue
        if r["fund"] and r["ticker"] not in lim["not_single_stock"]:
            lim["not_single_stock"].append(r["ticker"])
            lim["funds"][r["ticker"]] = {"holdings_of": r["ticker"], "leverage": r["leverage"]}
            changed = True
        elif not r["fund"] and r["ticker"] not in seen:
            watch.append({**r, "note": "持有"})          # 观察清单同时保存 SEC 编号
    if changed:
        store("limits.json", dump(lim))
    if len(watch) != len(seen):
        store_csv("watchlist.csv", W_COLS, watch)
    store_csv("holdings.csv", H_COLS, rows)
    today = date.today().isoformat()
    hist = [h for h in read_csv("portfolio/history.csv") if h["date"] != today] + [{"date": today, **r} for r in rows]
    store_csv("history.csv", ["date", "ticker", "weight", "currency"], hist)
    start()
    return {"ok": True}


def simulate(b):
    """试算，不保存。rows 为整份持仓，或 add='COHR=0.03' 为按比例买入。"""
    if b.get("add"):
        t, _, x = str(b["add"]).partition("=")
        r, *_ = risk.compute(add=f"{ticker(t)}={num(x, .001, .99, '买入比例')}")
    else:
        r, *_ = risk.compute(rows=clean(b.get("rows")))
    v, _ = advice.verdicts()
    today, selling = date.today().isoformat(), sectors.selling_of(read_csv("portfolio/holdings.csv"))
    keep = ("weights", "themes", "theme_groups", "cash", "foreign_currency", "portfolio_1y_current_weights", "scenarios", "limit_breaches", "warnings")
    return {"risk": {k: r[k] for k in keep}, "health": advice.health(r, limits(), rules(), v, today, selling=selling, hist=read_csv("portfolio/history.csv"), sec=sectors.compare(r, sectors.load(), selling, today))}


def lookup(b):
    """核对代码，返回名称、币种、类型和 SEC 编号。只发送代码本身。"""
    import yfinance as yf
    t = ticker(b.get("ticker"))
    k = yf.Ticker(t)
    try:
        i = k.info or {}
    except Exception as e:
        raise Bad(f"查询 {t} 失败：{type(e).__name__}")
    if not i.get("quoteType") or not i.get("currency"):
        raise Bad(f"Yahoo 找不到 {t}。日股需加 .T")
    fund, cik = i["quoteType"] != "EQUITY", ""
    if not fund and i["currency"] == "USD":
        try:
            for f in k.sec_filings or []:
                m = re.search(r"_(\d{1,10})$", f.get("edgarUrl", ""))
                if m and t.replace("-", ".") in [x.replace("-", ".") for x in json.loads(common.get(f"https://data.sec.gov/submissions/CIK{int(m[1]):010d}.json"))["tickers"]]:
                    cik = m[1]
                    break
        except Exception:
            pass                                        # 查不到时估值改用 Yahoo，并在界面标明
    return {"ticker": t, "name": i.get("shortName") or t, "currency": i["currency"], "fund": fund, "cik": cik}


def watch_add(b):
    t, theme = ticker(b.get("ticker")), text(b.get("theme"), 20)
    if not theme:
        raise Bad("请选择主题")
    if t in {r["ticker"] for r in read_csv("portfolio/watchlist.csv") + read_csv("portfolio/holdings.csv")}:
        raise Bad(f"{t} 已在持仓或观察仓中")
    i = lookup(b)
    if i["fund"]:
        raise Bad("观察仓只支持个股")
    store_csv("watchlist.csv", W_COLS, [*read_csv("portfolio/watchlist.csv"), {**i, "theme": theme, "note": text(b.get("note"))}])
    start()
    return i


def watch_remove(b):
    t = ticker(b.get("ticker"))
    if t in {r["ticker"] for r in read_csv("portfolio/holdings.csv")}:
        raise Bad(f"{t} 是持仓，不能从观察仓删除")
    store_csv("watchlist.csv", W_COLS, [r for r in read_csv("portfolio/watchlist.csv") if r["ticker"] != t])
    start()
    return {"ok": True}


def reminder(b):
    r, x = rules(), {"date": day(b.get("date")), "text": text(b.get("text"))}
    if not x["text"]:
        raise Bad("请填写提醒内容")
    if b.get("remove"):
        r["reminders"] = [y for y in r["reminders"] if (y["date"], y["text"]) != (x["date"], x["text"])]
    else:
        r["reminders"] = sorted([*r["reminders"], {**x, "id": f"gui-{secrets.token_hex(4)}"}], key=lambda y: y["date"])
    store("rules.json", dump(r))
    start()
    return {"ok": True}


def news_read(b):
    today = date.today().isoformat()
    log = news.mark(str(b.get("id")), b.get("version"), not b.get("undo"), today)
    if log is None:
        raise Bad("这条新闻刚有更新，请刷新页面后再看一遍")
    common.write(news.READ, dump(log))
    return {"ok": True}


def alert_read(b):
    box, log, i = monitor.STATE().get("inbox", {}), monitor.read_log(), str(b.get("id"))
    if i not in box or (not b.get("undo") and b.get("raised") != box[i]["raised"]):
        raise Bad("这条提醒刚有更新，请刷新页面后再看一遍")
    log = {k: v for k, v in log.items() if k in box and k != i}
    if not b.get("undo"):
        log[i] = box[i]["raised"]
    common.write(monitor.READ, dump(log))
    return {"ok": True}


def settings(b):
    lim, r = limits(), rules()
    for k, what in (("max_single_stock", "单股上限"), ("max_theme", "主题上限"), ("min_cash", "现金下限")):
        lim[k] = round(num(b.get(k), 0, 100, what) / 100, 4)
    for k, what in (("max_loss", "可接受的最大损失"), ("max_foreign_currency", "外币上限"), ("max_cash", "现金上限")):
        r[k] = None if b.get(k) in (None, "") else round(num(b[k], 1, 100, what) / 100, 4)
    if r["max_cash"] and r["max_cash"] <= lim["min_cash"]:
        raise Bad("现金上限应高于现金下限")
    store("limits.json", dump(lim))
    store("rules.json", dump(r))
    start()
    return {"ok": True}


# ---------- 更新任务 ----------
def start(_=None):
    with WRITE_JOB:
        if JOB["running"]:
            JOB["again"] = True                         # 更新途中又改了数据：结束后再跑一次
            return {"ok": True}
        JOB.update(running=True, error=None)
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True}


WRITE_JOB = threading.Lock()


def work():
    while True:
        err = None
        try:
            dashboard.update()
        except (Exception, SystemExit) as e:
            err = f"{type(e).__name__}: {e}"[:300]
        with WRITE_JOB:
            JOB.update(error=err, finished=datetime.now().isoformat(timespec="seconds"))
            if not JOB["again"]:
                JOB["running"] = False
                return
            JOB["again"] = False


# ---------- Windows 计划任务（只在用户打开时创建） ----------
def ps(script, **env):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='Stop'; " + script], capture_output=True, encoding="utf-8",
                       errors="replace", timeout=60, env={**os.environ, "T_NAME": TASK, **env}, creationflags=0x08000000)
    if r.returncode:
        raise Bad("计划任务操作失败：" + (r.stderr or r.stdout).strip()[:200])
    return r.stdout.strip()


def schedule_get():
    o = ps("$t=Get-ScheduledTask | Where-Object TaskName -eq $env:T_NAME; if($t){$i=$t|Get-ScheduledTaskInfo; $f={param($d) if($d -and $d.Year -gt 2000){$d.ToString('yyyy-MM-dd HH:mm')}}; "
           "@{mode=$t.Description;next=(& $f $i.NextRunTime);last=(& $f $i.LastRunTime);result=$i.LastTaskResult}|ConvertTo-Json -Compress}")
    if not o:
        return {"mode": "off"}
    r = {k: v if isinstance(v, (str, int)) else None for k, v in json.loads(o).items()}   # PowerShell 的空值会变成 {}
    m = re.match(r"(daily|weekly) (\d\d:\d\d) ?(\w*)", r["mode"] or "")
    return {**r, "mode": m[1] if m else "daily", "time": m[2] if m else "", "day": m[3] if m else ""}


def schedule_set(b):
    mode = b.get("mode")
    if mode == "off":
        ps("Get-ScheduledTask | Where-Object TaskName -eq $env:T_NAME | Unregister-ScheduledTask -Confirm:$false")
        return schedule_get()
    if mode not in ("daily", "weekly") or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(b.get("time"))) or (mode == "weekly" and b.get("day") not in DAYS):
        raise Bad("请填写有效的时间和星期")
    exe = shutil.which("pythonw") or shutil.which("python") or sys.executable
    d = b["day"] if mode == "weekly" else ""
    ps("$a=New-ScheduledTaskAction -Execute $env:T_EXE -Argument $env:T_ARG -WorkingDirectory $env:T_DIR; "
       "$g=if($env:T_DAY){New-ScheduledTaskTrigger -Weekly -DaysOfWeek $env:T_DAY -At $env:T_TIME}else{New-ScheduledTaskTrigger -Daily -At $env:T_TIME}; "
       "$s=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 15); "
       "Register-ScheduledTask -TaskName $env:T_NAME -Action $a -Trigger $g -Settings $s -Description $env:T_DESC -Force | Out-Null",
       T_EXE=exe, T_ARG=f'"{ROOT / "scripts/dashboard.py"}" --notify', T_DIR=str(ROOT), T_DAY=d, T_TIME=b["time"], T_DESC=f"{mode} {b['time']} {d}".strip())
    return schedule_get()


# ---------- 读取 ----------
def state():
    p = ROOT / "data/dashboard.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    if d:                                               # 新闻和已读状态每次现读，不必重新更新行情
        today = date.today().isoformat()
        d["news"] = news.load(today)
        d["todo"], d["todo_read"] = monitor.inbox(d["alerts"])
        d["health"] = advice.with_news(d["health"], d["news"], today)
    lim, r = limits(), rules()
    themes = sorted({k for s in lim["scenarios"].values() for k in s if k != "fx" and not TICKER.match(k)})
    return {"data": d, "job": dict(JOB), "holdings": read_csv("portfolio/holdings.csv"), "watchlist": read_csv("portfolio/watchlist.csv"), "reminders": r["reminders"], "themes": themes,
            "proxy_holdings": lim.get("proxy_holdings", []), "funds": lim["not_single_stock"], "reports": reports(),
            "settings": {**{k: lim[k] for k in ("max_single_stock", "max_theme", "min_cash")}, **{k: r.get(k) for k in ("max_loss", "max_foreign_currency", "max_cash", "cash_high_days")}}}


def reports():
    fs = [*(ROOT / "research").rglob("*.md"), *(ROOT / "decisions").glob("2*.md"), *(ROOT / "alerts").glob("latest.md")]
    return sorted((f.relative_to(ROOT).as_posix() for f in fs), reverse=True)


def report(path):
    if path not in reports():                           # 只能读列表里的报告
        raise Bad("没有这份报告")
    return {"path": path, "text": (ROOT / path).read_text(encoding="utf-8")}


POST = {"/api/holdings": save_holdings, "/api/simulate": simulate, "/api/lookup": lookup, "/api/watch/add": watch_add, "/api/watch/remove": watch_remove,
        "/api/reminder": reminder, "/api/news/read": news_read, "/api/alert/read": alert_read, "/api/settings": settings, "/api/update": start, "/api/schedule": schedule_set}
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def handle_safe(self, fn):
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return self.send(403, {"error": "拒绝访问"})
        try:
            fn()
        except Bad as e:
            self.send(400, {"error": str(e)})
        except SystemExit as e:                         # 计算脚本用 sys.exit 报告数据问题
            self.send(400, {"error": str(e)})
        except ConnectionError:
            pass
        except Exception as e:
            if sys.stderr:
                traceback.print_exc()
            self.send(500, {"error": f"{type(e).__name__}: {e}"[:300]})

    def do_GET(self):
        def go():
            from urllib.parse import parse_qs, urlsplit
            u = urlsplit(self.path)
            if u.path in STATIC:
                f, kind = STATIC[u.path]
                return self.send(200, (ROOT / "gui" / f).read_bytes().replace(b"__TOKEN__", TOKEN.encode()), kind)
            if u.path == "/api/state":
                return self.send(200, state())
            if u.path == "/api/job":
                return self.send(200, dict(JOB))
            if u.path == "/api/schedule":
                return self.send(200, schedule_get())
            if u.path == "/api/report":
                return self.send(200, report(parse_qs(u.query).get("path", [""])[0]))
            self.send(404, {"error": "没有这个页面"})
        self.handle_safe(go)

    def do_POST(self):
        def go():
            if not secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN):
                return self.send(403, {"error": "页面已过期，请刷新"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 200_000:
                raise Bad("内容过大")
            b = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(b, dict):
                raise Bad("格式错误")
            if self.path == "/api/quit":
                self.send(200, {"ok": True})
                return threading.Thread(target=self.server.shutdown, daemon=True).start()
            fn = POST.get(self.path)
            if not fn:
                return self.send(404, {"error": "没有这个操作"})
            if fn in (simulate, lookup, schedule_set):
                return self.send(200, fn(b))
            with WRITE:
                r = fn(b)
            self.send(200, r)
        self.handle_safe(go)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--no-browser", action="store_true")
    quiet, url = p.parse_args().no_browser, f"http://127.0.0.1:{PORT}/"
    ThreadingHTTPServer.allow_reuse_address = False     # Windows 上避免两个实例占同一端口
    try:
        s = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        try:
            ours = "投资工作台".encode() in common.get(url, timeout=5)
        except Exception:
            ours = False
        if ours and not quiet:
            webbrowser.open(url)                        # 已在运行：直接打开
        msg = f"界面已在运行：{url}" if ours else f"端口 {PORT} 被其他程序占用。请先设置环境变量 ASSET_PORT 为其他端口"
        if not ours and not quiet and sys.stderr is None:   # 双击启动时没有窗口，用对话框告知
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "投资工作台", 0x30)
        sys.exit(None if ours else msg)
    print(f"界面已启动：{url}")
    if not quiet:
        threading.Timer(.5, webbrowser.open, [url]).start()
    s.serve_forever()


if __name__ == "__main__":
    main()
