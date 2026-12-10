"""Runs the whole nightly build twice on made-up data (no network) and checks the results.

The first run starts from nothing; the second comes two weeks later, after one company split its
shares 4-for-1, so it also checks that old prices get adjusted.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FINAL = "2026-12-09"


def build(work, today):
    env = dict(os.environ, FIXTURE_DIR=os.path.join(work, "fx"), FIXTURE_FINAL=FINAL, FIXTURE_TODAY=today)
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "pipeline", "build.py"), "--store", os.path.join(work, "store"),
         "--site", os.path.join(ROOT, "site"), "--out", os.path.join(work, "out"), "--today", today,
         "--offline", os.path.join(HERE, "offline_net.py"), "--min-stocks", "5"],
        env=env, capture_output=True, text=True, timeout=600)


class TwoNights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        work = cls.tmp.name
        cls.first = build(work, "2026-11-25")
        cls.second = build(work, FINAL)
        cls.out = os.path.join(work, "out", "data")
        with open(os.path.join(cls.out, "screener.json")) as f:
            cls.screener = json.load(f)
        with open(os.path.join(cls.out, "status.json")) as f:
            cls.status = json.load(f)

    def page(self, ticker):
        with open(os.path.join(self.out, "s", f"{ticker}.json")) as f:
            return json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_runs_succeed(self):
        self.assertEqual(self.first.returncode, 0, self.first.stdout + self.first.stderr)
        self.assertEqual(self.second.returncode, 0, self.second.stdout + self.second.stderr)

    def test_screens(self):
        lists = self.screener["lists"]
        self.assertIn("ACMR", lists["eight"])            # small, cheap, growing, uptrend
        self.assertIn("BOLT", lists["eight"])            # same, but below its 200-day
        self.assertEqual(self.screener["rows"]["ACMR"]["chartOk"], 1)
        self.assertEqual(self.screener["rows"]["BOLT"]["chartOk"], 0)
        self.assertIn("DEPV", lists["value"])
        self.assertIn("CHPZ", lists["growth"])
        self.assertNotIn("CHPZ", lists["finviz"])        # P/S far above 2
        self.assertNotIn("GLOM", sum((v for k, v in lists.items() if k != "overlap"), []))
        self.assertEqual(self.screener["counts"]["small"], len(lists["eight"]))

    def test_floors_and_exclusions(self):
        self.assertIn("200,000 shares", self.page("HOLD")["notListed"])
        self.assertIn("$300M", self.page("TINY")["notListed"])
        self.assertIn("20-F", self.page("FRGN")["notListed"])
        self.assertIsNone(self.page("ACMR")["notListed"])

    def test_warrant_and_otc_tickers_are_left_out(self):
        with open(os.path.join(self.tmp.name, "out", "data", "tickers.json")) as f:
            tickers = {t for t, _, _ in json.load(f)}
        self.assertNotIn("ACMRW", tickers)
        self.assertNotIn("OTCX", tickers)
        self.assertIn("CLS.B", tickers)                  # SEC's CLS-B becomes CLS.B

    def test_split_adjusted_prices(self):
        closes = [c for c in self.page("SPLT")["closes"] if c]
        worst = max(max(b / a, a / b) for a, b in zip(closes, closes[1:]))
        self.assertLess(worst, 1.5)

    def test_figures(self):
        m = self.page("ACMR")["m"]
        self.assertAlmostEqual(m["ps"], 1.4, delta=0.05)
        self.assertGreater(m["salesGrowthQtr"], 0.15)
        self.assertGreater(m["netCash"], 0)
        self.assertEqual(self.page("EBNK")["profile"]["sector"], "Financial Services")
        self.assertTrue(self.page("CHPZ")["profile"]["cyclical"])   # semiconductors
        self.assertGreater(self.page("CLS.B")["m"]["dividendYield"], 0)

    def test_backfill_progress(self):
        self.assertGreater(self.status["priceDays"], 300)
        self.assertEqual(len(self.screener["days"]), len(self.page("ACMR")["closes"]))


if __name__ == "__main__":
    unittest.main()
