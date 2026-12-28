"""宏观数据（FRED 公开 CSV，无需密钥）。用法：python scripts/macro.py"""
import csv, io, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from common import save

SERIES = {"DGS10": "美国10年期国债收益率 %", "DGS2": "美国2年期国债收益率 %", "DFF": "联邦基金有效利率 %",
          "CPIAUCSL": "美国CPI（指数）", "UNRATE": "美国失业率 %", "DEXJPUS": "美元兑日元", "BAMLH0A0HYM2": "美国高收益债利差 %"}


def download(url):
    """用系统自带的 curl：FRED 对 Python 自带的下载方式经常断开。失败重试一次。
    不要带自定义 User-Agent：2026-12-28 实测 FRED 对 personal-research-script/1.0
    直接挂起不响应（15 秒超时、0 字节），curl 默认 UA 则正常返回。"""
    for i in range(2):
        r = subprocess.run(["curl", "-sSf", "-m", "15", url], capture_output=True)
        if r.returncode == 0:
            return r.stdout.decode()
        time.sleep(1)
    raise RuntimeError(r.stderr.decode(errors="replace").strip())


def fetch(sid):
    start = date.today() - timedelta(days=500)
    rows = list(csv.reader(io.StringIO(download(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"))))[1:]
    return [(d, float(v)) for d, v in rows if v not in ("", ".")]


def at(obs, day):
    """day 当天或之前最近的观测值。"""
    prior = [v for d, v in obs if d <= day]
    return prior[-1] if prior else None


def summarize(obs):
    d, v = obs[-1]
    back = lambda n: at(obs, (date.fromisoformat(d) - timedelta(days=n)).isoformat())
    return {"date": d, "value": v, "3m_ago": back(91), "1y_ago": back(365)}


def safe(sid):
    try:
        return summarize(fetch(sid))
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as ex:
        res = dict(zip(SERIES, ex.map(safe, SERIES)))
    for k, r in res.items():
        r["name"] = SERIES[k]
        print(k, r)
    c = res["CPIAUCSL"]
    if c.get("1y_ago"):
        c["yoy"] = c["value"] / c["1y_ago"] - 1
        print(f"CPI 同比 {c['yoy']:.1%}")
    save("macro.json", {"source": "https://fred.stlouisfed.org", "series": res})
    if any("error" in r for r in res.values()):
        sys.exit("部分数据获取失败，见上")
