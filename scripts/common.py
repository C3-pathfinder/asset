"""共用函数：路径、观察清单、下载、行情。"""
import csv, json, os, sys, threading, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
_YF = threading.Lock()          # yf.download 使用全局状态，不能并发
UA = "personal-research-script/1.0"

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8")


def read_csv(path):
    with open(ROOT / path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def limits():
    return json.loads((ROOT / "portfolio/limits.json").read_text(encoding="utf-8"))


def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def write(path, text):
    """先写临时文件再替换，避免中途出错留下半个文件。"""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    for i in range(10):
        try:
            return os.replace(tmp, path)
        except PermissionError:          # 文件正被另一个程序读取
            if i == 9:
                raise
            time.sleep(.1)


def save(name, obj):
    DATA.mkdir(exist_ok=True)
    obj = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **obj}
    path = DATA / name
    write(path, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))
    print(f"\n已保存 {path.relative_to(ROOT)}")


def prices(tickers, **kw):
    """复权收盘价（含股息）。任何代码没有数据就报错，不静默丢弃。"""
    import yfinance as yf
    tickers = sorted(set(tickers))
    with _YF:
        df = yf.download(tickers, auto_adjust=True, progress=False, **kw)["Close"]
    if getattr(df, "ndim", 2) == 1:
        df = df.to_frame(tickers[0])
    missing = [t for t in tickers if t not in df or df[t].dropna().empty]
    if missing:
        sys.exit(f"行情缺失：{missing}。请检查代码（日股需加 .T）")
    return df
