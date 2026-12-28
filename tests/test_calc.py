import sys, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pandas as pd
from fundamentals import build, quarterly, ttm
from macro import at
from risk import check, load_weights, look_through, scenario, stats
from score_decisions import total_return
from valuation import dcf, implied_growth, value


def f(s, e, v, filed="2025-01-01", form="10-Q"):
    return {"start": s, "end": e, "val": v, "filed": filed, "form": form, "accn": "x"}


YTD = [f("2024-01-01", "2024-03-31", 10), f("2024-01-01", "2024-06-30", 25),
       f("2024-01-01", "2024-09-30", 45), f("2024-01-01", "2024-12-31", 70, form="10-K")]


class T(unittest.TestCase):
    def test_ytd_to_quarters(self):
        q = quarterly(YTD)
        self.assertEqual([q[e]["value"] for e in sorted(q)], [10, 15, 20, 25])
        self.assertTrue(q["2024-12-31"]["derived"])

    def test_restatement_uses_latest_filing(self):
        q = quarterly([f("2024-01-01", "2024-03-31", 9, "2025-05-01"), YTD[0]])
        self.assertEqual(q["2024-03-31"]["value"], 9)

    def test_ttm_refuses_gaps(self):
        ok = [{"end": e, "x": 1} for e in ("2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31")]
        self.assertEqual(ttm(ok, "x"), 4)
        self.assertIsNone(ttm([{"end": "2023-12-31", "x": 1}] + ok[:2] + ok[3:], "x"))
        self.assertIsNone(ttm(ok[:3] + [{"end": "2024-12-31", "x": None}], "x"))

    def test_missing_and_stale_are_flagged(self):
        raw = {"entityName": "X", "facts": {"us-gaap": {"Revenues": {"units": {"USD": YTD}}}}}
        d = build(raw, today=date(2025, 12, 31))
        self.assertIsNone(d["balance"]["cash"])
        self.assertEqual(d["ttm"]["revenue"], 70)
        self.assertEqual(len(d["warnings"]), 3)

    def test_gross_profit_falls_back_to_cost(self):
        cost = [{**x, "val": x["val"] * 0.6} for x in YTD]
        raw = {"entityName": "X", "facts": {"us-gaap": {"Revenues": {"units": {"USD": YTD}},
               "CostOfRevenue": {"units": {"USD": cost}}}}}
        q = build(raw)["quarters"][-1]
        self.assertAlmostEqual(q["gross_margin"], 0.4)
        self.assertIn("gross_profit", q["derived"])

    def test_implied_growth_round_trip(self):
        self.assertAlmostEqual(implied_growth(dcf(5, 0.12, 0.10, 0.03), 5, 0.10, 0.03), 0.12, places=6)
        self.assertAlmostEqual(dcf(1, 0.03, 0.10, 0.03), 1.03 / 0.07, places=6)
        self.assertIsNone(implied_growth(100, -5, 0.10, 0.03))

    def test_net_debt_includes_long_term_securities(self):
        b = {"cash": 10, "short_term_investments": 5, "long_term_securities": 20, "debt_current": 1, "debt_noncurrent": 4}
        d = {"ttm": dict.fromkeys(("revenue", "net_income", "operating_income", "free_cash_flow")), "balance": b,
             "warnings": [], "shares": {"value": 10}, "quarters": []}
        self.assertEqual(value(d, 10, 0.10, 0.03)["enterprise_value"], 70)

    def test_drawdown_counts_first_loss(self):
        r = pd.Series([-0.10, 0.05, -0.20])
        s = stats(r, r)
        self.assertAlmostEqual(s["max_drawdown"], 0.9 * 1.05 * 0.8 - 1)
        self.assertAlmostEqual(s["beta"], 1)

    def test_limits(self):
        lim = {"max_single_stock": .15, "max_theme": .4, "min_cash": .05, "not_single_stock": ["SPY"]}
        self.assertEqual(len(check({"A": .2, "SPY": .7}, {"AI": .5, "指数": .7}, .01, lim)), 3)

    def test_look_through_applies_leverage_and_merges_classes(self):
        x = look_through({"A": .1, "L": .05}, {"L": {"leverage": 3}}, {"L": {"A": .1, "A2": .2}}, {"A2": "A"})
        self.assertAlmostEqual(x["A"], .1 + .05 * 3 * .3)

    def test_look_through_breach(self):
        lim = {"max_single_stock": .15, "max_theme": .4, "min_cash": 0, "not_single_stock": [], "theme_groups": {"G": ["a", "b"]}}
        self.assertEqual(len(check({"A": .14}, {"a": .3, "b": .2}, .1, lim, {"A": .17})), 2)

    def test_scenario_ticker_overrides_theme_and_fx_compounds(self):
        v = scenario({"X": .5, "Y": .3, "CASH_JPY": .2}, {"X": "t", "Y": "t", "CASH_JPY": "c"},
                     {"X": "USD", "Y": "JPY", "CASH_JPY": "JPY"}, "JPY", {"X": -.5, "t": -.1, "fx": -.1})
        self.assertAlmostEqual(v, .5 * (.5 * .9 - 1) + .3 * -.1)

    def test_weights_mode(self):
        w, total = load_weights([{"ticker": "A", "weight": "60"}, {"ticker": "B", "weight": "39.99"}], None)
        self.assertAlmostEqual(sum(w.values()), 1); self.assertIsNone(total)
        with self.assertRaises(SystemExit):
            load_weights([{"ticker": "A", "weight": "60"}, {"ticker": "B", "weight": ""}], None)

    def test_decision_starts_next_day(self):
        s = pd.Series([50, 100, 110], index=pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03"]))
        self.assertAlmostEqual(total_return(s, "2025-01-01", "2025-12-31"), 0.10)
        self.assertIsNone(total_return(s, "2025-01-02", "2025-12-31"))

    def test_macro_lookup(self):
        self.assertEqual(at([("2025-01-01", 1), ("2025-01-05", 2)], "2025-01-04"), 1)
        self.assertIsNone(at([("2025-01-05", 2)], "2025-01-04"))


if __name__ == "__main__":
    unittest.main()
