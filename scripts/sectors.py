"""行业目标比例与现状对照。周期只决定行业放多少钱，买卖哪一只由个股研究决定。
用法：python scripts/sectors.py                     现状与目标
      python scripts/sectors.py --check 草稿.json   检查草稿并试算情景损失，不保存
      python scripts/sectors.py --apply 草稿.json   检查后写入 portfolio/sectors.json（先备份；用户确认后才能运行）"""
import argparse, json, shutil, sys
from datetime import date, datetime
from pathlib import Path
import risk
from common import ROOT, limits, read_csv, write

FILE, TIERS = ROOT / "portfolio/sectors.json", ("偏防守", "中性", "偏进取")
CASH, INDEX = "现金", "指数"
POS, LEAD, CURVES = ("上升", "走平", "下降", "回升"), ("转好", "持平", "转坏"), ("tech", "industry", "capital", "leading")


def tier_rule(c):
    """由曲线位置和先行指标推出档位。先行指标：订单和指引、盈利预测修正、合约价等。"""
    tech, ind, cap, lead = (c[k]["position"] for k in CURVES)
    if ind == "下降" or (lead == "转坏" and ind in ("上升", "走平")):
        t = 0
    elif ind == "回升":
        t = 2 if lead != "转坏" and cap != "上升" else 1     # 产业见底回升，股价还没反映
    else:
        t = 2 if ind == "上升" and lead == "转好" and cap != "上升" else 1
    return TIERS[t if tech in ("上升", "回升") else min(t, 1)]


def phase(c):
    """由产业和资本曲线的方向，找出典型周期图上形状相符的一段：{name, from, to}。横坐标 0–13 与 gui/app.js 的 PHASES 一致，不代表时间。
    只用于画图，不参与档位和调仓。产业、资本都上升时，与第 2、4、7、8 段都相符，按第 4 段标。"""
    ind, cap, lead = (c[k]["position"] for k in ("industry", "capital", "leading"))
    up = cap in ("上升", "回升")
    if ind == "上升":
        n, a, b = ("业绩爆发", 3.7, 5.5) if up else ("业绩爆发与过度扩张之间", 5.2, 6.1) if cap == "走平" else ("过度扩张", 6.0, 7.0)
    elif ind == "走平":
        n, a, b = ("回报验证与业绩爆发之间", 3.1, 3.7) if up else ("过度扩张与产业出清之间", 6.8, 7.2) if lead == "转坏" else ("回报验证", 2.5, 3.3)
    elif ind == "下降":
        n, a, b = ("产业出清后段", 8.0, 8.6) if up else ("产业出清", 7.1, 8.0)
    else:
        n, a, b = ("二次爆发", 8.6, 10.6) if up else ("二次爆发初期", 8.6, 9.2)
    return {"name": n, "from": a, "to": b}


def check_tier(s):
    """档位须与规则一致，每次最多换一档，换档至少要两个不同来源的证据；例外须写 override。"""
    if "curves" not in s:
        return
    for k in CURVES:
        if s["curves"][k]["position"] not in (LEAD if k == "leading" else POS):
            raise ValueError(f"{s['name']} 的 {k} 位置应为 {'、'.join(LEAD if k == 'leading' else POS)}")
    want, old, now = TIERS.index(tier_rule(s["curves"])), s.get("prev_tier"), TIERS.index(s["tier"])
    if old:
        o = TIERS.index(old)
        want = max(o - 1, min(o + 1, want))
        if abs(now - o) > 1:
            raise ValueError(f"{s['name']} 一次换了两档")
        if now != o and len({e["source"] for e in s.get("evidence", []) if e.get("grade") != "D"}) < 2:
            raise ValueError(f"{s['name']} 换档需要至少两个不同来源的证据（D 级不算）")
    if now != want and not s.get("override"):
        raise ValueError(f"{s['name']} 按规则应为「{TIERS[want]}」，现为「{s['tier']}」；维持不变须在 override 写明理由")


def validate(c):
    """格式有误时抛出 ValueError，说明原因。"""
    try:
        for k in ("date", "next_review"):
            date.fromisoformat(c[k])
        if not 0 <= c["band"] <= .2:
            raise ValueError("band 应在 0 到 0.2 之间")
        names, themes = [s["name"] for s in c["sectors"]], [t for s in c["sectors"] for t in s["themes"]]
        for s in c["sectors"]:
            if not 0 <= s["target"] <= 1:
                raise ValueError(f"{s['name']} 的 target 应在 0 到 1 之间")
            if s.get("tier") and s["tier"] not in TIERS:
                raise ValueError(f"{s['name']} 的 tier 应为 {'、'.join(TIERS)}")
            check_tier(s)
        if not 0 <= c.get("new_money", 0) <= 1:
            raise ValueError("new_money 应在 0 到 1 之间")
        total = sum(s["target"] for s in c["sectors"])
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"缺少字段或类型错误：{type(e).__name__} {e}")
    if len({*names}) != len(names) or len({*themes}) != len(themes):
        raise ValueError("行业名或主题重复")
    if not {CASH, INDEX} <= {*themes}:
        raise ValueError(f"必须包含主题「{CASH}」和「{INDEX}」")
    if abs(total - 1) > .001:
        raise ValueError(f"目标合计 {total:.1%}，应为 100%")
    return c


def load(path=FILE):
    """没有文件返回 None（不启用行业检查）；文件有误返回 {"error": 说明}，此时不得建议买入。"""
    if not path.exists():
        return None
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except ValueError as e:
        return {"error": str(e)}


def compare(r, c, selling, today):
    """现状与目标。selling：{计划卖出的代码: 主题}，卖出所得计入现金。只算直接持仓，不含 ETF 内的部分。"""
    if not c or "error" in c:
        return c
    plan = {}
    for t, th in selling.items():
        plan[th] = plan.get(th, 0) + r["weights"].get(t, 0)
    rows, eps = [], 1e-9
    for s in c["sectors"]:
        now = sum(r["themes"].get(t, 0) for t in s["themes"])
        after = now - sum(plan.get(t, 0) for t in s["themes"]) + (sum(plan.values()) if CASH in s["themes"] else 0)
        d, cash = after - s["target"], CASH in s["themes"]
        if cash:
            state = "low" if d < -c["band"] - eps else "ok"
        elif d > c["band"] + eps:
            state = "over"
        elif d < -c["band"] - eps:
            state = "under"
        else:
            state = "ok"
        rows.append({**s, "now": now, "after": after, "diff": d, "state": state, **({"phase": phase(s["curves"])} if "curves" in s else {})})
    plan_trades(rows, c["band"], c.get("new_money", 0))
    known = {t for s in c["sectors"] for t in s["themes"]}
    return {**{k: v for k, v in c.items() if k != "sectors"}, "rows": rows, "expired": c["next_review"] < today, "planned": sum(plan.values()),
            "unmapped": sorted(t for t, x in r["themes"].items() if t not in known and x > 0)}


def plan_trades(rows, band, new):
    """给每行补上结论和未来半年的调仓。buy、sell 为占现在总资产的比例，end 为半年后的占比（不计涨跌）。
    偏高先用新增资金摊薄；只有偏防守档或目标为 0，且摊薄后仍超出 band 时才建议卖出。现有现金不动用，低于目标超过 band 时先补现金。"""
    tot, eps = 1 + new, 1e-9
    for x in rows:
        x.update(buy=0.0, sell=0.0, decision={"over": "减仓", "under": "增持"}.get(x["state"], "维持"))
        if x["state"] == "over" and (x.get("tier") == TIERS[0] or x["target"] == 0) and x["after"] / tot - x["target"] > band + eps:
            x["sell"] = x["after"] - x["target"] * tot
    cash = next(x for x in rows if CASH in x["themes"])
    need = max(0.0, cash["target"] * tot - cash["after"]) if cash["after"] < cash["target"] - band - eps else 0.0
    pool = max(0.0, new + sum(x["sell"] for x in rows) - need)
    want = {x["name"]: x["target"] * tot - x["after"] for x in rows if x["state"] == "under"}
    share = min(1.0, pool / sum(want.values())) if want else 0.0
    for x in rows:
        x["buy"] = want.get(x["name"], 0.0) * share
        x["end"] = (x["after"] + x["buy"] - x["sell"]) / tot
    cash["end"] = (cash["after"] + new + sum(x["sell"] - x["buy"] for x in rows)) / tot
    cash["decision"] = "—"
    p = lambda v: f"{v:.1%}"
    for x in rows:
        if x is cash:
            x["text"] = f"先补到目标附近，约 {p(need)}" if need else "随其他买卖变化；上下限见健康检查"
        elif x["target"] == 0 and x["state"] == "ok" and x["now"] - x["after"] > eps:
            x["decision"], x["text"] = "减仓", f"按你的计划卖出 {p(x['now'] - x['after'])}"
        elif x["sell"]:
            x["text"] = f"新增资金摊薄后仍偏高：考虑卖出约 {p(x['sell'])}，卖哪只看个股研究"
        elif x["state"] == "over":
            x["text"] = "停止加仓，" + (f"用新增资金摊薄到约 {p(x['end'])}；暂不需要卖出" if new else "用新增资金摊薄")
        elif x["state"] == "under":
            x["text"] = (f"用新增资金买入约 {p(x['buy'])}" if x["buy"] else "有新增资金时优先补") if INDEX in x["themes"] else f"最多买入约 {p(x['buy'])}，须有个股通过研究，否则转入宽基指数"
        else:
            x["text"] = "不动" if INDEX in x["themes"] or x["diff"] < -.005 else "不动，不再加仓"


def room(s, theme):
    """该主题所属行业离目标还差多少。返回 (行业名, 空间)；主题没有归类时为 (None, 0)，即不建议买入。按计划卖出之前的占比算，较保守。"""
    x = next((x for x in s["rows"] if theme in x["themes"]), None)
    return (x["name"], x["target"] - x["now"]) if x else (None, 0.0)


def scenarios(c, rows, lim):
    """按目标比例试算情景损失：行业内沿用现有个股的相对比例；没有持仓的行业用主题的假设跌幅，币种按美元算。"""
    w, themes, curs = {}, {}, {}
    for s in c["sectors"]:
        own = [(r["ticker"], float(r["weight"]), r["theme"], r["currency"]) for r in rows if r["theme"] in s["themes"] and float(r["weight"] or 0) > 0]
        own = own or [(f"_{s['name']}", 1.0, s["themes"][0], lim["base_currency"] if CASH in s["themes"] else "USD")]
        tot = sum(x[1] for x in own)
        for t, x, th, cur in own:
            w[t], themes[t], curs[t] = s["target"] * x / tot, th, cur
    return {n: risk.scenario(w, themes, curs, lim["base_currency"], s) for n, s in lim["scenarios"].items()}


def selling_of(rows):
    import advice
    return {r["ticker"]: r["theme"] for r in rows if advice.PLAN in r["note"]}


def main():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--check")
    g.add_argument("--apply")
    a = p.parse_args()
    path = Path(a.check or a.apply or FILE)
    c = load(path)
    if not c or "error" in c:
        sys.exit(f"{path}：{c['error'] if c else '文件不存在'}")
    rows, lim = read_csv("portfolio/holdings.csv"), limits()
    r, *_ = risk.compute()
    x = compare(r, c, selling_of(rows), date.today().isoformat())
    print(f"{c['date']} 评估，下次 {c['next_review']}{'（已过期）' if x['expired'] else ''}；计划卖出 {x['planned']:.1%}")
    for s in x["rows"]:
        print(f"{s['name']}\t{s.get('tier') or '—'}\t现在 {s['now']:.1%}\t卖出计划后 {s['after']:.1%}\t目标 {s['target']:.1%}\t{s['decision']}\t半年后 {s['end']:.1%}\t{s['text']}")
    if x["unmapped"]:
        print("没有归类的主题：" + "、".join(x["unmapped"]))
    ai = {t for ks in lim.get("theme_groups", {}).values() for t in ks}
    print(f"目标中受主题组上限约束的合计 {sum(s['target'] for s in c['sectors'] if ai & {*s['themes']}):.1%}，上限 {lim['max_theme']:.0%}")
    print("按目标比例的情景损失（假设，不是预测）：", {k: f"{v:.1%}" for k, v in scenarios(c, rows, lim).items()})
    old = load()
    if a.apply and old and "error" not in old:             # 防止漏写上期档位，绕过换档限制
        was = {s["name"]: s.get("tier") for s in old["sectors"]}
        for s in c["sectors"]:
            if s.get("tier") and was.get(s["name"]) and s.get("prev_tier", s["tier"]) != was[s["name"]]:
                sys.exit(f"{s['name']} 的 prev_tier 应为上期档位「{was[s['name']]}」")
    if a.apply:
        if FILE.exists():
            b = ROOT / "portfolio/backup"
            b.mkdir(exist_ok=True)
            shutil.copy2(FILE, b / f"sectors_{datetime.now():%Y%m%d-%H%M%S-%f}.json")
        write(FILE, json.dumps(c, ensure_ascii=False, indent=2))
        print("已写入 portfolio/sectors.json")


if __name__ == "__main__":
    main()
