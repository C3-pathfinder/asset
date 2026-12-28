import json, sys, unittest
from datetime import date
from pathlib import Path
from unittest import mock
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import advice, app, monitor, performance

LIM = {"max_single_stock": .2, "max_theme": .45, "min_cash": .05, "not_single_stock": ["SPY", "TQQQ"], "funds": {"TQQQ": {"leverage": 3}, "SPY": {"leverage": 1}}, "theme_groups": {"AI": ["A", "B"]}}
RULES = {"limit_warn_ratio": .95, "high_vol": {"vol": .6, "cap": .08}, "max_loss": None, "max_foreign_currency": None}
R = {"weights": {"X": .1, "SPY": .6, "TQQQ": .05, "CASH_JPY": .25}, "look_through_min": {"X": .12}, "themes": {"A": .1, "指数": .6, "现金": .25}, "theme_groups": {"AI": .1}, "cash": .25, "foreign_currency": .7,
     "risk_contribution": {"X": .15, "SPY": .7, "TQQQ": .15}, "scenarios": {"熊": -.3}}
T = "2027-01-01"


def V(**k):
    return {"ticker": "Y", "date": "2026-12-28", "expires": "2027-03-01", "kind": "完整研究", "action_held": "持有", "action_new": "买入", "entry_price_max": 100, "target_weight_max": None, "fatal_open": False, **k}


def S(**k):
    return {"held": False, "price": 90, "vol": .3, "theme": "B", "is_fund": False, **k}


class Suggest(unittest.TestCase):
    def go(self, t, s, v=None, r=R, alerts=()):
        return advice.suggest(t, s, r, LIM, RULES, v, alerts, T)

    def test_never_buy_without_full_valid_research(self):
        for v in (None, V(expires="2026-12-31"), V(kind="快速分析"), V(entry_price_max=None), V(action_new="观察"), V(fatal_open=True), V(fatal_open=None)):
            self.assertNotEqual(self.go("Y", S(), v)["tone"], "buy", v)
        self.assertNotEqual(self.go("Y", S(price=101), V())["tone"], "buy")
        self.assertNotEqual(self.go("Y", S(price=None), V())["tone"], "buy")

    def test_buy_size_uses_tightest_limit(self):
        self.assertAlmostEqual(self.go("Y", S(), V())["room"], .2)
        g = self.go("Y", S(vol=.9), V())
        self.assertEqual((g["tone"], round(g["room"], 3)), ("buy", .08))
        self.assertAlmostEqual(self.go("Y", S(), V(), {**R, "cash": .08})["room"], .03)
        self.assertEqual(self.go("Y", S(), V(), {**R, "cash": .05})["tone"], "wait")
        self.assertAlmostEqual(self.go("Y", S(), V(), {**R, "theme_groups": {"AI": .44}})["room"], .01)

    def test_held(self):
        h = lambda **k: S(held=True, theme="A", **k)
        self.assertIn("暂不加仓", self.go("X", h())["action"])
        self.assertNotEqual(self.go("X", h(vol=1.2))["tone"], "act")                       # 参考上限不触发减仓
        self.assertIn("减仓", self.go("X", h(), None, {**R, "look_through_min": {"X": .21}})["action"])
        cut = V(action_held="减持至约 5%", target_weight_max=.06)
        self.assertEqual([self.go("X", h(), cut)[k] for k in ("action", "tone")], ["减持至约 5%", "act"])
        self.assertEqual(self.go("X", h(), cut, {**R, "weights": {**R["weights"], "X": .05}})["tone"], "hold")
        a = [{"id": "rule:mu", "text": "X 触发退出条件"}]
        self.assertEqual(self.go("X", h(), V(), R, a)["action"], "处理退出条件")
        self.assertEqual(self.go("TQQQ", h(is_fund=True, note="计划近期卖出"))["action"], "按计划卖出")


    def test_wait_for_earnings(self):
        cut, h = V(action_held="减持至约 5%", target_weight_max=.06), S(held=True, theme="A")
        d = {"date": "2026-12-28", "status": "open", "action": "持有等财报", "horizon_end": "2027-02-05"}
        go = lambda dec=d, v=cut, today=T, f=(), al=(), r=R: advice.suggest("X", h, r, LIM, RULES, v, al, today, [dec], f)
        self.assertEqual((go()["tone"], go()["action"]), ("hold", "持有，等财报后再决定"))
        self.assertIn("减持至约 5%", go()["reasons"][0])                                    # 不隐瞒研究建议
        out = [{"filed": "2027-01-29", "command": "/invest-earnings X"}]
        for g in (go(f=out), go(today="2027-02-06"), go({**d, "status": "closed"}), go({**d, "action": "减持"}), go(v={**cut, "date": "2027-01-01"})):
            self.assertEqual((g["tone"], g["action"]), ("act", "减持至约 5%"))
        self.assertEqual(go(f=[{**out[0], "filed": "2026-12-20"}])["tone"], "hold")          # 决定之前的财报不算
        self.assertEqual(go(al=[{"id": "rule:x", "text": "X 触发"}])["action"], "处理退出条件")
        self.assertIn("减仓", go(r={**R, "weights": {**R["weights"], "X": .25}})["action"])   # 超过单股上限仍提醒

    def test_add_to_held(self):
        h, up = lambda **k: S(held=True, theme="A", **k), lambda **k: V(action_held="增持", **k)
        g = self.go("X", h(), up())
        self.assertEqual((g["tone"], round(g["room"], 3)), ("buy", .08))                    # 上限 20% 减穿透后 12%
        for v, s, r, a in ((V(), h(), R, ()), (up(kind="快速分析"), h(), R, ()), (up(fatal_open=None), h(), R, ()), (up(expires="2026-12-31"), h(), R, ()), (up(), h(price=101), R, ()), (up(entry_price_max=None), h(), R, ()),
                           (up(), h(vol=.9), R, ()), (up(), h(), {**R, "cash": .05}, ()), (up(), h(note="计划近期卖出"), R, ()), (up(), h(), R, [{"id": "rule:x", "text": "X 触发"}])):
            self.assertNotEqual(self.go("X", s, v, r, a)["tone"], "buy")
        g = self.go("X", h(), V(review_price=95))
        self.assertEqual((g["tone"], any("重新研究" in x for x in g["reasons"])), ("hold", True))


class Health(unittest.TestCase):
    def test_cash_ceiling(self):
        H = lambda *x: [{"date": d, "ticker": t, "weight": w} for d, c in x for t, w in (("CASH_JPY", c), ("X", 100 - c))]
        def go(hist, cash=.25, cap=.2):
            rl = {**RULES, "max_cash": cap, "cash_high_days": 30}
            c = next(c for c in advice.health({**R, "cash": cash}, LIM, rl, {}, T, hist=hist)["checks"] if c["name"] == "现金缓冲")
            al = {a["id"] for a in monitor.limit_alerts({**R, "cash": cash}, LIM, rl, hist, T)}
            self.assertEqual(c["status"] == "warn", "near:cash_high" in al)                 # 界面和监测一致
            return c["status"]
        self.assertEqual(go(H(("2026-11-01", 15), ("2026-12-20", 25))), "info")             # 只超 12 天
        self.assertEqual(go(H(("2026-11-01", 25), ("2026-12-20", 22))), "warn")
        self.assertEqual(go(H(("2026-11-01", 25), ("2026-12-01", 10), ("2026-12-20", 25))), "info")   # 中断后重新计算
        self.assertEqual(go(H(("2026-11-01", 25)), cap=None), "ok")
        self.assertEqual(go(H(("2026-11-01", 25)), cash=.15), "ok")
        self.assertEqual(go([]), "info")

    def test_levels(self):
        h = advice.health(R, LIM, RULES, {}, T)
        s = {c["name"]: c["status"] for c in h["checks"]}
        self.assertEqual((h["overall"], s["单股集中度"], s["极端情景损失"], s["研究覆盖"]), ("warn", "ok", "info", "warn"))
        h = advice.health({**R, "cash": .01}, LIM, {**RULES, "max_loss": .2}, {}, T, {"SEC": "x"})
        self.assertEqual((h["overall"], h["counts"]["fail"]), ("fail", 3))


class Perf(unittest.TestCase):
    def test_chain_and_us_date_shift(self):
        ix = pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"])
        px = pd.DataFrame({"U": [100, 110, 110, 121.0], "J": [50, 50, 60, 60.0], "USDJPY=X": [100, 100, 100, 100.0]}, ix)
        v = performance.base_values(px, {"U": "USD", "J": "JPY"}, "JPY", {"USD": "USDJPY=X"})
        self.assertEqual(v.loc["2026-12-03", "U"], 11000)                                   # 美股 2 日收盘计入日本 3 日
        H = lambda d, **w: [{"date": d, "ticker": t, "weight": x} for t, x in w.items()]
        s, c = performance.tracked(H("2026-12-02", U=50, CASH_JPY=50) + H("2026-12-03", J=100), v.loc[:"2026-12-05"])
        self.assertAlmostEqual(s.iloc[-1], 1.05)                                            # 第一段 +5%，第二段不变
        self.assertAlmostEqual(sum(c.values()), s.iloc[-1] - 1)
        s, c = performance.tracked(H("2026-12-02", U=50, J=50), v)
        self.assertAlmostEqual(s.iloc[-1], .5 * 1.21 + .5 * 1.2)


class Input(unittest.TestCase):
    OLD = [{"ticker": "MU", "weight": "50", "shares": "", "as_of": "2026-12-01", "cost": "", "currency": "USD", "theme": "AI半导体", "note": "美光"}]

    def clean(self, rows):
        with mock.patch.object(app, "read_csv", return_value=self.OLD):
            return app.clean(rows)

    def test_clean(self):
        r = self.clean([{"ticker": "mu", "weight": "60"}, {"ticker": "CASH_JPY", "weight": 40, "currency": "JPY", "theme": "现金"}])
        self.assertEqual((r[0]["currency"], r[0]["note"], r[0]["as_of"]), ("USD", "美光", date.today().isoformat()))
        for bad in ([{"ticker": "MU", "weight": 90}], [{"ticker": "MU", "weight": 50}] * 2, [{"ticker": "MU", "weight": "nan"}], [{"ticker": "MU", "weight": -1}], [{"ticker": "../x", "weight": 100}],
                    [{"ticker": "NEW", "weight": 100}], [{"ticker": "CASH_JPY", "weight": 100, "currency": "JPY", "theme": "现金"}], []):
            with self.assertRaises(app.Bad, msg=str(bad)):
                self.clean(bad)

    def test_text_and_report(self):
        self.assertEqual(app.text("=1+1\nx"), "'=1+1 x")
        for p in ("../CLAUDE.md", "portfolio/holdings.csv", "research/../portfolio/holdings.csv"):
            with self.assertRaises(app.Bad):
                app.report(p)


if __name__ == "__main__":
    unittest.main()
