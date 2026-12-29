import copy, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import advice, cycle, sectors
from test_app import LIM, R, RULES, S, T, V

C = {"date": "2026-12-29", "next_review": "2027-03-15", "band": .03, "sectors": [
    {"name": "宽基", "themes": ["指数"], "target": .7}, {"name": "甲", "themes": ["A"], "tier": "中性", "target": .05},
    {"name": "乙", "themes": ["B"], "target": .04}, {"name": "杠杆", "themes": ["L"], "target": 0}, {"name": "现金", "themes": ["现金"], "target": .21}]}
R2 = {**R, "themes": {"A": .1, "指数": .6, "L": .05, "现金": .25}}


def cmp(c=C, r=R2, selling=None, today=T):
    return sectors.compare(r, c, selling or {}, today)


class Sectors(unittest.TestCase):
    def test_validate(self):
        sectors.validate(C)
        def bad(f):
            c = copy.deepcopy(C)
            f(c)
            with self.assertRaises(ValueError):
                sectors.validate(c)
        bad(lambda c: c["sectors"][0].update(target=.8))
        bad(lambda c: c["sectors"][1].update(themes=["B"]))
        bad(lambda c: c["sectors"][1].update(tier="满仓"))
        bad(lambda c: c["sectors"][1].pop("target"))
        bad(lambda c: c["sectors"][4].update(themes=["其他"]))
        bad(lambda c: c.update(next_review="明年"))

    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            self.assertIsNone(sectors.load(p))
            p.write_text("{", encoding="utf-8")
            self.assertIn("error", sectors.load(p))
            p.write_text(json.dumps(C), encoding="utf-8")
            self.assertEqual(sectors.load(p), C)
        self.assertNotIn("error", sectors.load(sectors.ROOT / "demo/portfolio/sectors.json"))

    def test_compare_moves_planned_sales_to_cash(self):
        x = {s["name"]: s for s in cmp(selling={"TQQQ": "L"})["rows"]}
        self.assertAlmostEqual(x["杠杆"]["after"], 0)
        self.assertAlmostEqual(x["现金"]["after"], .30)
        self.assertEqual([x[k]["state"] for k in ("宽基", "甲", "乙", "杠杆", "现金")], ["under", "over", "under", "ok", "ok"])
        r = {**R2, "themes": {"A": .08, "指数": .67, "B": .01, "现金": .24}}
        self.assertEqual({s["state"] for s in cmp(r=r)["rows"]}, {"ok"})                    # 正好 3 个百分点不算偏离
        self.assertEqual(cmp(r={**R2, "themes": {"Z": .1}})["unmapped"], ["Z"])

    def test_buy_needs_sector_room(self):
        go = lambda sec, s=S(), v=V(): advice.suggest("Y", s, R2, LIM, RULES, v, (), T, sec=sec)
        self.assertAlmostEqual(go(None)["room"], .2)                                       # 没有行业文件时照旧
        self.assertEqual((go(cmp())["tone"], round(go(cmp())["room"], 3)), ("buy", .04))
        self.assertIn("乙", go(cmp())["room_reason"])
        for sec, s in ((cmp(), S(theme="A")), (cmp(), S(theme="Z")), (cmp(today="2027-03-16"), S()), ({"error": "坏"}, S())):
            self.assertEqual(go(sec, s)["tone"], "wait")
        self.assertNotEqual(go(cmp(), S(price=101))["tone"], "buy")                         # 行业有空间也不放宽买入价

    def test_over_target_is_not_a_sell_signal(self):
        g = advice.suggest("X", S(held=True, theme="A"), R2, LIM, RULES, V(), (), T, sec=cmp())
        self.assertEqual((g["action"], g["tone"]), ("持有", "hold"))

    def test_health_row(self):
        row = lambda sec: next((c for c in advice.health(R2, LIM, RULES, {}, T, sec=sec)["checks"] if c["name"] == "行业配置"), None)
        self.assertIsNone(row(None))
        self.assertEqual([row(s)["status"] for s in (cmp(), cmp(today="2027-03-16"), {"error": "坏"})], ["info", "warn", "fail"])

    def test_scenarios(self):
        lim = {"base_currency": "JPY", "scenarios": {"s": {"指数": -.1, "A": -.5, "B": -.2, "fx": -.1}}}
        rows = [{"ticker": "X", "weight": "10", "theme": "A", "currency": "JPY"}]
        # 指数 .7×(.9×.9-1) + 甲(日元) .05×-.5 + 乙 .04×(.8×.9-1)；现金不受影响
        self.assertAlmostEqual(sectors.scenarios(C, rows, lim)["s"], .7 * -.19 + .05 * -.5 + .04 * -.28)

    def test_tier_rule(self):
        go = lambda i, k, l, t="上升": sectors.tier_rule({"tech": {"position": t}, "industry": {"position": i}, "capital": {"position": k}, "leading": {"position": l}})
        for a, want in ((("下降", "下降", "转好"), "偏防守"), (("上升", "上升", "转坏"), "偏防守"), (("走平", "下降", "转坏"), "偏防守"), (("上升", "下降", "转好"), "偏进取"), (("上升", "上升", "转好"), "中性"),
                        (("上升", "下降", "持平"), "中性"), (("回升", "下降", "持平"), "偏进取"), (("回升", "上升", "转好"), "中性"), (("回升", "下降", "转坏"), "中性"), (("回升", "下降", "转好", "走平"), "中性")):
            self.assertEqual(go(*a), want, a)

    def test_phase(self):
        go = lambda i, k, l="持平": sectors.phase({"industry": {"position": i}, "capital": {"position": k}, "leading": {"position": l}})
        for a, want in ((("上升", "上升"), "业绩爆发"), (("上升", "走平"), "业绩爆发与过度扩张之间"), (("上升", "下降"), "过度扩张"), (("走平", "上升"), "回报验证与业绩爆发之间"), (("走平", "下降"), "回报验证"),
                        (("走平", "下降", "转坏"), "过度扩张与产业出清之间"), (("下降", "下降"), "产业出清"), (("下降", "回升"), "产业出清后段"), (("回升", "上升"), "二次爆发"), (("回升", "走平"), "二次爆发初期")):
            self.assertEqual(go(*a)["name"], want, a)
        for i in sectors.POS:
            for k in sectors.POS:
                for l in sectors.LEAD:
                    self.assertTrue(0 <= go(i, k, l)["from"] < go(i, k, l)["to"] <= 13)
        c = copy.deepcopy(C)
        c["sectors"][1]["curves"] = {"tech": {"position": "上升"}, "industry": {"position": "上升"}, "capital": {"position": "下降"}, "leading": {"position": "持平"}}
        x = {s["name"]: s for s in cmp(c)["rows"]}
        self.assertEqual((x["甲"]["phase"]["name"], "phase" in x["乙"]), ("过度扩张", False))

    def test_tier_needs_evidence_and_one_step(self):
        cv = lambda i, l: {"tech": {"position": "上升"}, "industry": {"position": i}, "capital": {"position": "下降"}, "leading": {"position": l}}
        two = [{"source": "a"}, {"source": "b"}]
        ok = lambda **k: sectors.check_tier({"name": "甲", **k})
        ok(curves=cv("上升", "持平"), tier="中性")
        ok(curves=cv("下降", "转坏"), prev_tier="中性", tier="偏防守", evidence=two)
        ok(curves=cv("下降", "转坏"), prev_tier="偏进取", tier="中性", evidence=two)             # 规则为偏防守，但一次只降一档
        ok(curves=cv("下降", "转坏"), prev_tier="中性", tier="中性", override="理由")
        for k in (dict(curves=cv("下降", "转坏"), tier="中性"), dict(curves=cv("下降", "转坏"), prev_tier="中性", tier="偏防守", evidence=[{"source": "a"}] * 2),
                  dict(curves=cv("下降", "转坏"), prev_tier="偏进取", tier="偏防守", evidence=two, override="理由"), dict(curves=cv("上涨", "持平"), tier="中性")):
            with self.assertRaises(ValueError):
                ok(**k)

    def test_plan(self):
        def go(new, tier="中性", r=R2, **t):
            c = copy.deepcopy({**C, "new_money": new})
            c["sectors"][1]["tier"] = tier
            rows = cmp(c, r, {"TQQQ": "L"})["rows"]
            self.assertAlmostEqual(sum(x["end"] for x in rows), 1)
            return {x["name"]: x for x in rows}
        x = go(0)
        self.assertEqual([x[k]["decision"] for k in ("宽基", "甲", "乙", "杠杆", "现金")], ["增持", "减仓", "增持", "减仓", "—"])
        self.assertEqual((x["甲"]["sell"], x["宽基"]["buy"]), (0, 0))                       # 中性档不建议卖出；没有新增资金就不建议买
        x = go(.1)
        self.assertAlmostEqual(x["宽基"]["buy"] + x["乙"]["buy"], .1)
        self.assertAlmostEqual(x["甲"]["end"], .1 / 1.1)
        self.assertAlmostEqual(go(0, "偏防守")["甲"]["sell"], .05)
        self.assertEqual(go(.5, "偏防守")["甲"]["sell"], 0)                                 # 摊薄后已在范围内
        low = go(.1, r={**R2, "themes": {"A": .05, "指数": .85, "L": .05, "现金": .05}})
        self.assertAlmostEqual(low["现金"]["end"], .2 / 1.1)                                # 现金不足时先补现金
        self.assertEqual(low["乙"]["buy"], 0)

    def test_cycle_data(self):
        y = "results:\n  a:\n    metrics:\n      is_sota: true\n      p50_horizon_length:\n        ci_high: 9\n        estimate: 5.5\n      p80_horizon_length:\n        estimate: 1\n    release_date: 2025-01-02\n  b:\n    metrics:\n      is_sota: false\n      p50_horizon_length:\n        estimate: 7\n    release_date: 2025-02-02\n"
        self.assertEqual(cycle.parse_metr(y), [["2025-01-02", 5.5]])
        self.assertEqual([cycle.bucket(d) for d in ("2026-09-30", "2026-10-25", "2026-11-01", "2026-12-03", "2027-01-31")], ["2026-09-30"] * 3 + ["2026-12-31"] * 2)
        self.assertEqual(cycle.total({"a": {"2026-03-31": 1, "2026-06-30": 2}, "b": {"2026-06-30": 3}}), [["2026-06-30", 5]])
        self.assertEqual(cycle.scale([["x", 1], ["y", 10], ["z", 100]], True), [["x", 0.0], ["y", 50.0], ["z", 100.0]])

    def test_radar(self):
        st = {"cycles": {"a": {"source": "服务器", "date": "2026-11", "scores": {"30": 5}, "notes": ["x"]}, "b": {"source": "服务器", "date": "2026-11", "scores": {"30": 5}, "notes": ["x"]}},
              "industry": {"MU": {"rows": [["2026-12-03", 366.3]]}, "MSFT": {"rows": [["2026-09-30", 18.8]], "cloud": {"rows": [["2026-09-30", 48.0, "https://m.example"]]}}, "S": {"rows": [["2026-09-30", 127]], "memory": {"rows": [["2026-09-30", 427, "https://s.example", 1]]}}}}
        months, firms = cycle.radar_page("<script>\nconst serverState=" + json.dumps(st) + ";const y=1</script>")
        self.assertEqual(list(months), ["服务器"])
        with self.assertRaises(ValueError):
            cycle.radar_page("<html>")
        x, lost = cycle.radar_pick({"industry": ["存储", "没有"], "months": ["服务器"], "firms": ["MU", "MSFT", "S", "ZZ"]}, [{"name": "存储", "score": 2.4, "trend": "跌", "notes": []}], months, firms)
        self.assertEqual([(g["ticker"], g["basis"], g["rows"][0][1]) for g in x["growth"]], [("MU", "营收", 366.3), ("MSFT", "云业务收入", 48.0), ("S", "存储分部营收", 427)])
        self.assertEqual((x["scores"][0]["score"], lost), (2.4, ["没有", "ZZ"]))

    def test_radar_failure_keeps_curves(self):
        c, err = {"sectors": [{"name": "甲", "radar": {"industry": ["存储"]}}]}, {}
        with mock.patch.object(cycle.news, "conf", return_value={"radar": [{"name": "R", "base": "https://r.example"}]}), mock.patch.object(cycle, "get", side_effect=OSError("https://r.example 失败")):
            self.assertIsNone(cycle.radar(c, T, err))
        self.assertTrue(err and "r.example" not in str(err))
        self.assertIsNone(cycle.radar({"sectors": [{"name": "甲"}]}, T, {}))

    def test_radar_alone_is_not_evidence(self):
        cv = {"tech": {"position": "上升"}, "industry": {"position": "下降"}, "capital": {"position": "下降"}, "leading": {"position": "转坏"}}
        with self.assertRaises(ValueError):
            sectors.check_tier({"name": "甲", "curves": cv, "prev_tier": "中性", "tier": "偏防守", "evidence": [{"source": "a", "grade": "A"}, {"source": "雷达", "grade": "D"}]})


if __name__ == "__main__":
    unittest.main()
