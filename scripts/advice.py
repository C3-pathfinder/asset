"""规则化的健康检查和个股建议。只整理程序数据与已有研究结论，不预测涨跌，也不会在没有研究时建议买入。"""
import json
import sectors
from common import ROOT

PLAN = "计划近期卖出"            # 写在持仓备注里，表示用户已决定卖出
BUY, CUT = ("买入", "增持"), ("减持", "卖出", "清仓")
WAIT = "持有等财报"               # 决策日志 action 的固定写法
LEVEL = {"fail": 0, "warn": 1, "info": 2, "ok": 3}


def verdicts():
    """每只股票最新的一份研究结论（research/*/verdict.json）。坏文件跳过并返回错误说明。"""
    out, bad = {}, []
    for p in sorted((ROOT / "research").glob("*/verdict.json")):
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
            if not all(isinstance(v[k], str) and v[k] for k in ("ticker", "date", "expires", "action_held", "action_new")):
                raise ValueError("字段类型错误")
            for k in ("entry_price_max", "target_weight_max", "review_price"):
                if v.get(k) is not None:
                    v[k] = float(v[k])
            v["report"] = (p.parent / v.get("report", "memo.md")).relative_to(ROOT).as_posix()
        except (ValueError, KeyError, TypeError) as e:
            bad.append(f"{p.parent.name}: {type(e).__name__} {e}")
            continue
        if v["ticker"] not in out or v["date"] >= out[v["ticker"]]["date"]:
            out[v["ticker"]] = v
    return out, bad


def cash_high(r, rules, hist, today):
    """现金是否高于上限。返回 (超过上限, 天数)；天数从连续超限的最早一次持仓快照算起，快照中未超限则为 0。"""
    cap = rules.get("max_cash")
    if not cap or r["cash"] <= cap:
        return False, 0
    by = {}
    for h in hist:
        by[h["date"]] = by.get(h["date"], 0) + (float(h["weight"]) / 100 if h["ticker"].startswith("CASH") else 0)
    since = None
    for d in sorted(by, reverse=True):
        if by[d] <= cap:
            break
        since = d
    return True, _days(since, today) if since else 0


def health(r, lim, rules, vs, today, failed=(), selling=(), hist=(), sec=None):
    """逐项检查。status：fail 超出上限；warn 需留意；info 未设标准；ok 正常。"""
    out, near = [], rules["limit_warn_ratio"]
    pc = lambda x: f"{x:.1%}"
    def add(name, status, value, text):
        out.append({"name": name, "status": status, "value": value, "text": text})
    grade = lambda x, cap: "fail" if x > cap else "warn" if x > cap * near else "ok"
    single = {t: max(r["weights"].get(t, 0), r["look_through_min"].get(t, 0)) for t in {*r["weights"], *r["look_through_min"]}
              if t not in lim["not_single_stock"] and not t.startswith("CASH")}
    if single:
        t = max(single, key=single.get)
        add("单股集中度", grade(single[t], lim["max_single_stock"]), pc(single[t]), f"最大为 {t}（含 ETF 内部分，至少），上限 {lim['max_single_stock']:.0%}")
    th = {k: v for k, v in {**r["themes"], **r["theme_groups"]}.items() if k not in ("现金", "指数")}
    if th:
        k = max(th, key=th.get)
        add("主题集中度", grade(th[k], lim["max_theme"]), pc(th[k]), f"最大为「{k}」，上限 {lim['max_theme']:.0%}")
    if sec:
        off = [x for x in sec.get("rows", []) if x["state"] != "ok"]
        words = "；".join(f"{x['name']} {pc(x['after'])}，目标 {x['target']:.0%}，{x['decision']}：{x['text']}" for x in off)
        old = f"行业目标已过复查日 {sec['next_review']}，请运行 /invest-cycle。" if sec.get("expired") else ""
        lost = f"没有归类的主题：{'、'.join(sec['unmapped'])}。" if sec.get("unmapped") else ""
        if "error" in sec:
            add("行业配置", "fail", "文件有误", f"portfolio/sectors.json：{sec['error']}。修正前不会建议买入")
        else:
            add("行业配置", "warn" if old or lost else "info" if off else "ok", f"{len(off)} 项偏离", old + lost + (words or "各行业都在目标范围内"))
            if off and not old and not lost:
                out[-1]["label"] = "有偏离"
    c = r["cash"]
    high, n = cash_high(r, rules, hist, today)
    top, wait = rules.get("max_cash"), rules.get("cash_high_days", 30)
    band = f"下限 {lim['min_cash']:.0%}" + (f"，上限 {top:.0%}" if top else "，未设上限")
    if high:
        band += f"；已超过上限约 {n} 天。" + ("请决定：分 3–6 个月投入分散型基金，或继续持有并在设置中调高上限" if n >= wait else f"满 {wait} 天后会提醒你决定用途，现在不必急着买入")
    add("现金缓冲", "fail" if c < lim["min_cash"] else ("warn" if n >= wait else "info") if high else "ok", pc(c), band)
    lev = [t for t in r["weights"] if lim.get("funds", {}).get(t, {}).get("leverage", 1) > 1 and r["weights"][t] > 0]
    if lev:
        x, rc = sum(r["weights"][t] for t in lev), sum(r["risk_contribution"].get(t, 0) for t in lev)
        add("杠杆产品", "warn", pc(x), f"{'、'.join(lev)} 占 {pc(x)}，却贡献 {pc(rc)} 的风险；不适合长期持有")
    else:
        add("杠杆产品", "ok", "0%", "没有持有杠杆 ETF")
    hot = [t for t, x in r["risk_contribution"].items() if t not in lim["not_single_stock"] and x >= .10 and x > 2 * r["weights"].get(t, 0)]
    add("风险来源", "warn" if hot else "ok", "、".join(hot) or "均衡",
        "；".join(f"{t} 占 {pc(r['weights'][t])}，贡献 {pc(r['risk_contribution'][t])} 的风险" for t in hot) or "没有个股的风险贡献明显高于占比")
    n = min(r["scenarios"], key=r["scenarios"].get)
    worst, cap = r["scenarios"][n], rules.get("max_loss")
    add("极端情景损失", "info" if not cap else grade(-worst, cap), pc(worst), f"情景「{n}」（假设，非预测）；" + (f"你能接受的最大损失为 {cap:.0%}" if cap else "你尚未设定可接受的最大损失"))
    cap = rules.get("max_foreign_currency")
    add("外币敞口", "info" if not cap else grade(r["foreign_currency"], cap), pc(r["foreign_currency"]), f"上限 {cap:.0%}" if cap else "你尚未设定上限")
    names = [t for t in r["weights"] if t not in lim["not_single_stock"] and not t.startswith("CASH") and r["weights"][t] > 0 and t not in selling]
    have = [t for t in names if t in vs and vs[t]["expires"] >= today]
    miss = [t for t in names if t not in have]
    add("研究覆盖", "warn" if miss else "ok", f"{len(have)}/{len(names)}", ("没有有效研究结论：" + "、".join(miss)) if miss else "每只个股都有有效研究结论")
    if failed:
        add("数据完整性", "fail", f"{len(failed)} 项失败", "；".join(f"{k}：{v}" for k, v in dict(failed).items()))
    return _summary(out)


def _summary(out):
    out.sort(key=lambda x: LEVEL[x["status"]])
    cnt = {k: sum(x["status"] == k for x in out) for k in LEVEL}
    return {"overall": "fail" if cnt["fail"] else "warn" if cnt["warn"] else "ok", "counts": cnt, "checks": out}


def with_news(h, news, today):
    """在健康检查中加入「重大新闻」一行。没检查、过期或来源失败都不算正常；新闻不会标成"超限"。"""
    n, items = _days(news["checked"], today) if news["checked"] else None, news["items"]
    broken = [s["name"] for s in news["sources"] if s["status"] != "ok"]
    note = "还没有检查过，请运行 /invest-daily" if n is None else f"最近检查：{news['checked']}" + (f"，已过 {n} 天，请运行 /invest-daily" if n > 1 else "") + (f"；来源失败：{'、'.join(broken)}" if broken else "")
    row = {"name": "重大新闻", "value": f"{len(items)} 条" if n is not None else "未知"}
    if items:
        row |= {"status": "warn", "label": "需行动" if any(x["level"] == "行动" for x in items) else "留意", "text": "、".join(dict.fromkeys(x["ticker"] for x in items)) + f" 有影响投资判断的消息，详见下方。{note}"}
    elif n is None or n > 1 or broken:
        row |= {"status": "info", "label": "未检查" if n is None else "已过期" if n > 1 else "不完整", "text": note}
    else:
        row |= {"status": "ok", "text": f"没有未读的重大消息。{note}"}
    return _summary([row] + [c for c in h["checks"] if c["name"] != "重大新闻"])


def waiting(v, dec, filings, today):
    """用户决定「持有等财报」时，减持建议暂停到财报公布或决定到期。返回 (是否仍在等, 说明)；没有这种决定则为 None。"""
    d = max((d for d in dec if d["status"] == "open"), key=lambda d: d["date"], default=None)
    if not d or not d["action"].startswith(WAIT) or v["date"] > d["date"]:      # 之后有新研究，以新研究为准
        return None
    out = [f for f in filings if f.get("filed", "") > d["date"]]
    if out:
        return False, f"你在 {d['date']} 决定等财报，现在财报已公布（{max(f['filed'] for f in out)}）：请运行 {out[0]['command']} 后重新决定"
    if today > d["horizon_end"]:
        return False, f"你在 {d['date']} 决定等财报，期限 {d['horizon_end']} 已过：请重新决定"
    return True, f"你在 {d['date']} 决定等财报，最迟 {d['horizon_end']} 重新评估。研究建议仍是：{v['action_held']}"


def suggest(t, s, r, lim, rules, v, alerts, today, dec=(), filings=(), sec=None):
    """个股建议。s：{held, price, vol, theme, is_fund, note, next_earnings}。dec、filings：该股的决策记录和财报提醒。"""
    w = r["weights"].get(t, 0.0)
    eff = max(w, r["look_through_min"].get(t, 0))
    cap, why_cap = lim["max_single_stock"], "单股上限"
    valid = bool(v) and v["expires"] >= today
    if valid and v.get("target_weight_max") is not None and v["target_weight_max"] < cap:
        cap, why_cap = v["target_weight_max"], "研究结论的上限"
    hv = rules["high_vol"]                          # 参考值，只限制新买入，不据此建议减仓
    if not s["held"] and s.get("vol") and s["vol"] >= hv["vol"] and hv["cap"] < cap:
        cap, why_cap = hv["cap"], f"高波动个股参考上限，年化波动 {s['vol']:.0%}"
    reasons, out = [], {"cap": cap, "cap_reason": why_cap, "basis": "规则"}
    def done(action, tone, *rs):
        out.update(action=action, tone=tone, reasons=[*rs, *reasons])
        return out
    def enter(word):
        """买入和加仓共用的检查：完整研究、无未解除的致命质疑、有空间、价格合适。"""
        no = "暂不" + word
        if v.get("kind") != "完整研究":
            return done(f"先做完整研究，再决定{word}", "wait", "快速分析不足以支持买入")
        if hit:
            return done(f"{no}：已触发退出条件", "wait", *hit)
        if v.get("fatal_open") is not False:
            return done(f"{no}：致命质疑未解除", "wait", "研究结论没有确认所有致命质疑都已解除")
        c, why = (hv["cap"], f"高波动个股参考上限，年化波动 {s['vol']:.0%}") if s.get("vol") and s["vol"] >= hv["vol"] and hv["cap"] < cap else (cap, why_cap)
        out.update(cap=c, cap_reason=why)
        # 组合还能容纳多少：单股、主题、主题组和现金中最紧的一个
        room = {why: c - eff, f"主题「{s['theme']}」": lim["max_theme"] - r["themes"].get(s["theme"], 0), "可用现金": r["cash"] - lim["min_cash"]}
        for g, ks in lim.get("theme_groups", {}).items():
            if s["theme"] in ks:
                room[g] = lim["max_theme"] - r["theme_groups"].get(g, 0)
        if sec:
            if "error" in sec:
                return done(f"{no}：行业目标文件有误", "wait", sec["error"])
            if sec["expired"]:
                return done(f"{no}：行业目标已过期", "wait", f"复查日为 {sec['next_review']}，请先运行 /invest-cycle")
            name, x = sectors.room(sec, s["theme"])
            room[f"行业「{name or s['theme'] + '（未归类）'}」目标"] = x
        k = min(room, key=room.get)
        out["room"], out["room_reason"] = max(0.0, room[k]), k
        p, ent = s.get("price"), v.get("entry_price_max")
        if room[k] <= .005:
            return done(f"{no}：没有剩余空间", "wait", f"受「{k}」限制，剩余空间不足")
        if ent is None:
            return done(f"{no}：缺少买入价", "wait", "研究结论没有给出可接受的最高买入价")
        if p is None or p > ent:
            return done(f"等待价格降至 {ent:,.2f} 以下再{word}", "wait", f"现价 {'未知' if p is None else f'{p:,.2f}'}", *v.get("reasons", []))
        return done(f"可考虑分批{word}，最多 {room[k]:.1%}", "buy", f"现价 {p:,.2f} 不高于研究给出的 {ent:,.2f}；仓位受「{k}」限制", "程序只能检查一部分退出条件，买入前请逐条人工核对", *v.get("reasons", []))
    e = s.get("next_earnings")
    if e and 0 <= _days(today, e) <= 7:
        reasons.append(f"{e} 预计公布财报，结果前后波动可能很大")
    hit = [a["text"] for a in alerts if a["id"].startswith("rule:") and a["text"].startswith(t + " ")]
    if s["held"]:
        lev = lim.get("funds", {}).get(t, {}).get("leverage", 1)
        if hit:
            return done("处理退出条件", "act", *hit)
        plan = PLAN in s.get("note", "")
        why = [f"{lev} 倍杠杆 ETF，震荡中会持续损耗"] if lev > 1 else []
        if plan:
            return done("按计划卖出", "act", "你已说明计划近期卖出", *why)
        if lev > 1:
            return done("不宜长期持有", "act", *why)
        if s["is_fund"]:
            return done("持有", "hold", "分散型基金，不做个股判断；只需控制整体比例")
        if eff > cap and not (valid and v["action_held"].startswith(CUT) and eff <= lim["max_single_stock"]):
            return done(f"减仓至 {cap:.0%} 以内", "act", f"当前{'穿透后至少' if eff > w + .0005 else ''} {eff:.1%}，超过{why_cap} {cap:.0%}")
        if valid:
            out["basis"] = v.get("kind", "研究")
            cut = v["action_held"].startswith(CUT)
            if v["action_held"].startswith(BUY):
                return enter("加仓")
            rp, p = v.get("review_price"), s.get("price")
            if not cut and rp and p and p <= rp:
                reasons.append(f"现价 {p:,.2f} 已不高于重新研究的价格 {rp:,.2f}：可以重新研究，但下跌本身不是加仓理由")
            if cut and v.get("target_weight_max") and w <= v["target_weight_max"]:
                return done("持有，不增持（已减到研究建议的范围）", "hold", *v.get("reasons", []))
            wait = waiting(v, dec, filings, today) if cut else None
            if wait:
                return done("持有，等财报后再决定" if wait[0] else v["action_held"], "hold" if wait[0] else "act", wait[1], *v.get("reasons", []))
            return done(v["action_held"], "act" if cut else "hold", *v.get("reasons", []))
        return done("持有，暂不加仓", "wait", "研究结论已过期，需要重新评估" if v else "没有研究结论和退出条件，建议先分析")
    if not valid:
        return done("先观察，不进场", "wait", "研究结论已过期，需要重新评估" if v else "没有研究结论，建议先分析")
    out["basis"] = v.get("kind", "研究")
    if not v["action_new"].startswith(BUY):
        return done(v["action_new"], "wait", *v.get("reasons", []))
    return enter("进场")


def _days(a, b):
    from datetime import date
    return (date.fromisoformat(b) - date.fromisoformat(a)).days
