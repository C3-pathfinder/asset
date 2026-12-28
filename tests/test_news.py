import copy, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import advice, news

D = "2027-01-05"
A = {"name": "8-K", "url": "https://www.sec.gov/x", "date": D, "grade": "A"}
C = lambda host: {"name": host, "url": f"https://{host}/x", "date": D, "grade": "C"}


def item(**k):
    return {"id": "i", "ticker": "MU", "level": "注意", "direction": "利空", "status": "open", "headline": "h", "why": "w", "touches": "t", "published": D, "sources": [A], **k}


def doc(*items, day=D, status="ok"):
    return {"date": day, "sources": [{"name": "S", "status": status}], "items": list(items), "screened": []}


class Problems(unittest.TestCase):
    def bad(self, d):
        return news.problems(d, D, {"MU", "组合"}, {"radar.example"})

    def test_valid(self):
        for d in (doc(), doc(item()), doc(item(ticker="组合")), doc(item(sources=[C("a.com"), C("b.com")]))):
            self.assertEqual(self.bad(d), [])

    def test_evidence_rule(self):
        for s in ([], [C("a.com")], [C("a.com"), C("www.a.com")], [{"name": "KOL", "grade": "D"}], [{**A, "url": ""}], [{**A, "url": "javascript:x"}], [{**A, "url": "https://radar.example/x"}], "x", [None]):
            self.assertTrue(self.bad(doc(item(sources=s))), s)

    def test_bad_fields(self):
        for k in ({"ticker": "ZZ"}, {"published": "2027-01-06"}, {"published": "2027-13-01"}, {"level": "高"}, {"why": ""}, {"headline": 1}, {"status": "x"}):
            self.assertTrue(self.bad(doc(item(**k))), k)
        self.assertTrue(self.bad(doc(item(), item())))
        for d in ([], {}, doc(day="2027-01-04"), {**doc(), "sources": []}, {**doc(), "items": None}, doc("x")):
            self.assertTrue(self.bad(d), d)


class Load(unittest.TestCase):
    def go(self, today, log=None, fn=None, **files):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(news, "DIR", Path(t)), mock.patch.object(news, "READ", Path(t) / "read.json"), mock.patch.object(news, "known", lambda: {"MU", "组合"}), mock.patch.object(news, "own_hosts", set):
            for k, v in files.items():
                (Path(t) / (k[1:].replace("_", "-") + ".json")).write_text(v if isinstance(v, str) else json.dumps(v), encoding="utf-8")
            if log is not None:
                news.READ.write_text(log if isinstance(log, str) else json.dumps(log), encoding="utf-8")
            return fn() if fn else news.load(today)

    def test_stays_until_read(self):
        a, closed = doc(item()), doc(item(status="closed"), day="2027-01-06")
        self.assertEqual(len(self.go("2028-01-01", d2027_01_05=a, d2027_01_06=doc(day="2027-01-06"))["items"]), 1)
        self.assertEqual(len(self.go("2027-01-06", d2027_01_05=a, d2027_01_06=closed)["items"]), 1)       # 了结也要等用户看到

    def test_read_hides_and_new_content_returns(self):
        a, log = doc(item()), {"i": {"version": news.version(item()), "date": D}}
        n = lambda r: (len(r["items"]), len(r["read"]))
        self.assertEqual(n(self.go("2027-01-06", log, d2027_01_05=a)), (0, 1))
        for k, want in (({}, (0, 1)), ({"sources": [C("a.com"), C("b.com")]}, (0, 1)), ({"why": "新进展"}, (1, 0)), ({"status": "closed"}, (0, 1))):
            self.assertEqual(n(self.go("2027-01-06", log, d2027_01_05=a, d2027_01_06=doc(item(**k), day="2027-01-06"))), want, k)

    def test_broken_read_log_shows_everything(self):
        for x in ("{", "[]", '{"i":1}'):
            r = self.go(D, x, d2027_01_05=doc(item()))
            self.assertEqual((len(r["items"]), len(r["errors"])), (1, 1), x)

    def test_mark_and_undo(self):
        v, a = news.version(item()), doc(item())
        go = lambda log, *k: self.go(D, log, lambda: news.mark(*k, D), d2027_01_05=a)
        self.assertEqual(go(None, "i", v, True), {"i": {"version": v, "date": D}})
        self.assertEqual(go({"i": {"version": v, "date": D}}, "i", None, False), {})
        self.assertIsNone(go(None, "i", "旧版本", True))
        self.assertIsNone(go(None, "不存在", v, True))

    def test_bad_file_is_reported_not_hidden(self):
        for x in ("{", "[]", '{"date":"2027-01-06","items":[1]}'):
            r = self.go("2027-01-06", d2027_01_05=doc(item()), d2027_01_06=x)
            self.assertEqual((len(r["items"]), len(r["errors"]), r["checked"]), (1, 1, D), x)

    def test_sold_stock_stays_until_read(self):
        self.assertEqual(len(self.go(D, d2027_01_05=doc(item(ticker="ZZ")))["items"]), 1)


class Health(unittest.TestCase):
    H = {"checks": [{"name": "现金缓冲", "status": "ok", "value": "", "text": ""}]}

    def row(self, checked, items=(), status="ok", today=D):
        n = {"checked": checked, "items": list(items), "sources": [{"name": "S", "status": status}], "screened": []}
        h = advice.with_news(copy.deepcopy(self.H), n, today)
        return next(c for c in h["checks"] if c["name"] == "重大新闻"), h

    def test_status(self):
        self.assertEqual(self.row(D)[0]["status"], "ok")
        self.assertEqual(self.row("2027-01-04")[0]["status"], "ok")
        for r in (self.row(None), self.row("2027-01-03"), self.row(D, status="fail")):
            self.assertEqual(r[0]["status"], "info")
        r, h = self.row(D, [item(level="行动")])
        self.assertEqual((r["status"], r["label"], h["overall"]), ("warn", "需行动", "warn"))

    def test_repeat_does_not_duplicate(self):
        h = self.row(D, [item()])[1]
        h2 = advice.with_news(h, {"checked": D, "items": [], "sources": [], "screened": []}, D)
        self.assertEqual((len(h2["checks"]), h2["overall"]), (2, "ok"))


if __name__ == "__main__":
    unittest.main()
