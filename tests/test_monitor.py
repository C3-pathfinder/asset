import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import numpy as np, pandas as pd
import monitor as m
from risk import drift

A = lambda id, sev=1.0, check="c": {**m.alert(id, "注意", id, sev), "check": check}


class Diff(unittest.TestCase):
    def test_repeat_is_quiet_and_worsening_alerts(self):
        prev = {"x": A("x", 1.0)}
        self.assertEqual(m.diff([A("x", 1.05)], prev, .1, {})[0], set())
        self.assertEqual(m.diff([A("x", 1.2)], prev, .1, {})[0], {"x"})

    def test_slow_worsening_accumulates(self):
        prev, hits = {"x": A("x", 1.0)}, 0
        for s in (1.04, 1.08, 1.12):
            new, _, prev = m.diff([A("x", s)], prev, .1, {})
            hits += len(new)
        self.assertEqual(hits, 1)

    def test_one_off_events_are_not_resolved(self):
        self.assertEqual(m.diff([], {"filing:1": A("filing:1")}, .1, {})[1:], ([], {}))

    def test_resolved_vs_failed_check(self):
        prev = {"x": A("x")}
        self.assertEqual(len(m.diff([], prev, .1, {})[1]), 1)
        new, gone, state = m.diff([], prev, .1, {"c": "err"})
        self.assertEqual((gone, list(state)), ([], ["x"]))


class Checks(unittest.TestCase):
    CFG = {"day_sigma": 3, "day_min": .05, "week_sigma": 2, "week_min": .08}

    def series(self, last):
        r = np.tile([.01, -.01], 60)
        r[-1] = last
        return pd.Series(100 * np.cumprod(1 + r), index=pd.bdate_range("2026-01-01", periods=120))

    def test_moves(self):
        self.assertEqual(m.move_alerts("X", self.series(-.01), self.CFG), [])
        self.assertEqual(len(m.move_alerts("X", self.series(-.12), self.CFG)), 2)

    def test_limits(self):
        lim = {"max_single_stock": .15, "max_theme": .4, "min_cash": .05, "not_single_stock": ["F"]}
        r = {"weights": {"A": .1, "B": .145, "F": .5, "CASH_JPY": .02}, "look_through_min": {"A": .2}, "themes": {"t": .41}, "theme_groups": {}, "cash": .02, "foreign_currency": .8}
        got = {a["id"] for a in m.limit_alerts(r, lim, {"limit_warn_ratio": .95, "max_foreign_currency": .7})}
        self.assertEqual(got, {"limit:A", "near:B", "limit:t", "limit:cash", "limit:foreign"})

    RULE = [{"id": "g", "ticker": "MU", "metric": "gross_margin", "op": "<", "value": .85, "after": "2026-12-03", "until": "2027-04-15", "text": "t"}]

    def test_fundamental_rules(self):
        f = lambda q, d="2027-04-01": m.fundamental_alerts(self.RULE, {"MU": q}, d)
        self.assertEqual(f({"2026-12-03": {"gross_margin": .5}}), [])                      # 旧季度不触发
        self.assertEqual(f({"2027-03-04": {"gross_margin": .8}})[0]["level"], "行动")
        self.assertEqual(f({"2027-03-04": {"gross_margin": .9}}), [])
        self.assertTrue(f({"2027-03-04": {}})[0]["id"].startswith("missing"))               # 缺数据不能静默
        self.assertEqual(f({"2027-03-04": {"gross_margin": .8}}, "2027-05-01"), [])

    REC = {"form": ["10-Q", "8-K", "8-K", "8-K", "8-K", "4"], "items": ["", "5.02,9.01", "2.02,7.01,9.01", "1.02,8.01", "5.07", ""], "accessionNumber": ["0-a", "0-b", "0-c", "0-d", "0-e", "0-f"],
           "filingDate": ["2026-12-10"] * 6, "primaryDocument": ["x.htm"] * 6}

    def test_filings(self):
        f = lambda seen, d: m.new_filings("X", self.REC, seen, d, 7)
        self.assertEqual(f(None, "2026-12-28"), ([], ["0-a", "0-c"]))                      # 首次运行不翻旧账
        self.assertEqual([x["id"] for x in f(["0-c"], "2026-12-28")[0]], ["filing:0-a"])
        self.assertEqual(len(f(["0-a", "0-c"], "2026-12-15")[0]), 2)                        # 7 天内继续显示
        self.assertEqual(f(["0-a", "0-c"], "2026-12-28")[0], [])
        self.assertEqual(f(["0-c"], "2026-12-28")[0][0]["url"], "https://www.sec.gov/Archives/edgar/data/7/0a/x.htm")

    def test_events(self):
        a, ids = m.new_events("X", self.REC, [], "2026-12-28", 7)
        self.assertEqual(([(x["id"], x["level"]) for x in a], ids), ([("event:0-b", "注意"), ("event:0-d", "行动")], ["0-b", "0-d"]))   # 财报附带的披露和股东投票不重复提醒
        self.assertIn("终止重大协议、其他重要事项", a[1]["text"])
        self.assertEqual(m.new_events("X", self.REC, None, "2026-12-28")[0], [])
        self.assertIn("（观察）", m.new_events("X", self.REC, [], "2026-12-28", 7, False)[0][0]["text"])

    def test_once_alerts_stay_until_read(self):
        t1, t2, t3 = "2027-01-01T09:00:00", "2027-01-02T09:00:00", "2027-03-01T09:00:00"
        w = lambda sev=.1: {**A("week:X:up", sev)}
        box = m.keep({}, [w(), A("limit:X")], {"week:X:up"}, {}, {}, t1)
        self.assertEqual(list(box), ["week:X:up"])                                         # 持续性问题不进收件箱
        gone = m.keep(box, [], set(), {}, {}, t3)
        self.assertEqual((gone["week:X:up"]["raised"], gone["week:X:up"]["active"]), (t1, False))      # 未读：过去再久也保留
        read = {"week:X:up": t1}
        self.assertEqual(m.keep(box, [w()], set(), read, {}, t2)["week:X:up"]["raised"], t1)            # 读过且仍在持续：不重复
        self.assertEqual(m.keep(box, [w(.2)], {"week:X:up"}, read, {}, t2)["week:X:up"]["raised"], t2)  # 恶化：再提醒
        self.assertEqual(m.keep(gone, [w()], {"week:X:up"}, read, {}, t3)["week:X:up"]["raised"], t3)   # 再次发生：再提醒
        self.assertEqual(m.keep(gone, [], set(), read, {}, t3), {})                                    # 读过 30 天后清理
        self.assertTrue(m.keep(box, [], set(), {}, {"c": "err"}, t2)["week:X:up"]["active"])            # 检查失败不算结束
        f = {**A("filing:1", 0.0)}
        self.assertEqual(m.keep(m.keep({}, [f], {"filing:1"}, {}, {}, t1), [f], {"filing:1"}, {"filing:1": t1}, {}, t2)["filing:1"]["raised"], t1)

    def test_due(self):
        dec = [{"id": "d", "status": "open", "horizon_end": "2027-04-15", "ticker": "MU"}]
        f = lambda d: [a["level"] for a in m.due_alerts(dec, [], [], 7, d)]
        self.assertEqual((f("2027-04-01"), f("2027-04-10"), f("2027-04-15"), f("2027-04-20")), ([], ["注意"], ["行动"], ["行动"]))

    def test_predictions(self):
        t = "| 预测 | 截止日期 | 概率 | 结果 |\n|---|---|---|---|\n| 收入 ≥680 | 2027-04-15 | 75% | |\n| 另一条 | 2027-06-30 | 60% | 对 |\n"
        self.assertEqual([p["text"] for p in m.parse_predictions("x", t)], ["收入 ≥680"])

    def test_drift(self):
        w = drift({"A": .5, "C": .5}, {"A": 2.0})
        self.assertAlmostEqual(w["A"], 2 / 3)

    def test_demo_decision_file_parses(self):
        p = m.ROOT / "demo/decisions/20261201-KO.md"
        self.assertEqual(len(m.parse_predictions("x", p.read_text(encoding="utf-8"))), 2)

    def test_init_demo_never_overwrites(self):
        import init_demo, shutil, tempfile
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            shutil.copytree(m.ROOT / "demo", t / "demo")
            (t / "portfolio").mkdir()
            (t / "portfolio/holdings.csv").write_text("real", encoding="utf-8")
            self.assertFalse(init_demo.main(t))
            self.assertEqual([p.name for p in (t / "portfolio").iterdir()], ["holdings.csv"])
            (t / "portfolio/holdings.csv").unlink()
            self.assertTrue(init_demo.main(t))
            self.assertTrue((t / "decisions/log.csv").exists())


if __name__ == "__main__":
    unittest.main()
