"""Share counts: averages aren't subtracted, later splits are applied, share classes agree."""

import os
import sys
import tempfile
import time
import types
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build  # noqa: E402
import facts as F  # noqa: E402
import metrics as M  # noqa: E402
import prices as P  # noqa: E402
from test_facts import company, fact  # noqa: E402


class Averages(unittest.TestCase):
    def test_share_counts_are_never_subtracted(self):
        # A 10-K gives only the full-year average; the 10-Qs gave 3- and 9-month averages.
        items = [fact("2025-09-01", "2025-11-30", 1120.0), fact("2025-09-01", "2026-05-31", 1125.0),
                 fact("2025-09-01", "2026-08-31", 1128.0, form="10-K")]
        q, _ = F.average_series(items)
        self.assertEqual(q["2026-08-31"], 1128.0)        # not 1128 - 1125 = 3
        self.assertEqual(q["2025-11-30"], 1120.0)

    def test_extract_uses_averages_for_diluted_shares(self):
        gaap = {
            "Revenues": ("USD", [fact("2025-09-01", "2025-11-30", 10), fact("2025-09-01", "2026-05-31", 30),
                                 fact("2025-09-01", "2026-08-31", 45, form="10-K")]),
            "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
                fact("2025-09-01", "2026-05-31", 1125.0), fact("2025-09-01", "2026-08-31", 1128.0, form="10-K")]),
        }
        out = F.extract(company(gaap, dei=[fact(None, "2026-10-10", 1130.0)]))
        self.assertEqual(out["shares"]["src"], "cover")
        self.assertEqual(out["shares"]["val"], 1130.0)

    def test_cover_page_with_one_class_loses_to_diluted_count(self):
        gaap = {"Revenues": ("USD", [fact("2025-07-01", "2025-09-30", 100)]),
                "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [fact("2025-07-01", "2025-09-30", 100.0)])}
        out = F.extract(company(gaap, dei=[fact(None, "2025-10-20", 66.0)]))
        self.assertEqual(out["shares"]["src"], "diluted")


def eps_company(ni, eps, shares_tag=None, shares=(), cover=None, revenue=True):
    """A company with net income and EPS for the same periods, plus whatever share counts."""
    gaap = {"NetIncomeLoss": ("USD", ni), "EarningsPerShareBasic": ("USD/shares", eps)}
    if revenue:
        gaap["Revenues"] = ("USD", [fact(f["start"], f["end"], 1e9) for f in ni])
    if shares_tag:
        gaap[shares_tag] = ("shares", list(shares))
    return company(gaap, dei=cover)


class ShareCountChecks(unittest.TestCase):
    """Cases taken from real filings (Dec 2026)."""

    def test_diluted_count_in_thousands_loses_to_cover(self):
        # Nutanix tags its diluted average in thousands (294,602) but its cover page in shares.
        out = F.extract(eps_company(
            ni=[fact("2026-08-01", "2026-10-31", 143_649_000)], eps=[fact("2026-08-01", "2026-10-31", 0.53)],
            shares_tag="WeightedAverageNumberOfDilutedSharesOutstanding",
            shares=[fact("2026-08-01", "2026-10-31", 294_602)], cover=[fact(None, "2026-11-25", 272_590_654)]))
        self.assertEqual(out["shares"]["src"], "cover")
        self.assertEqual(out["shares"]["val"], 272_590_654)
        self.assertTrue(out["shares"]["checked"])

    def test_count_in_thousands_is_rescaled(self):
        # Tempus AI: no cover count; the averages are in thousands. 9 months: -$135.1M / -$0.75.
        out = F.extract(eps_company(
            ni=[fact("2026-01-01", "2026-09-30", -135_128_000), fact("2026-07-01", "2026-09-30", -14_851_000)],
            eps=[fact("2026-01-01", "2026-09-30", -0.75), fact("2026-07-01", "2026-09-30", -0.08)],
            shares_tag="WeightedAverageNumberOfDilutedSharesOutstanding",
            shares=[fact("2026-01-01", "2026-09-30", 180_049), fact("2026-07-01", "2026-09-30", 181_311)]))
        self.assertEqual(out["shares"]["src"], "diluted-rescaled")
        self.assertAlmostEqual(out["shares"]["val"], 181_311_000)

    def test_count_with_three_zeros_too_many(self):
        # Shattuck Labs tagged its Q3 average as 183,224,648,000. Its cover page says 101.8M.
        out = F.extract(eps_company(
            ni=[fact("2026-01-01", "2026-09-30", -55_123_000), fact("2026-07-01", "2026-09-30", -25_203_000)],
            eps=[fact("2026-01-01", "2026-09-30", -0.39), fact("2026-07-01", "2026-09-30", -0.14)],
            shares_tag="WeightedAverageNumberOfDilutedSharesOutstanding",
            shares=[fact("2026-01-01", "2026-09-30", 142_408_056_000), fact("2026-07-01", "2026-09-30", 183_224_648_000)],
            cover=[fact(None, "2026-11-02", 101_842_552)]))
        self.assertEqual(out["shares"]["src"], "cover")
        self.assertEqual(out["shares"]["val"], 101_842_552)

    def test_one_class_cover_page_loses_to_diluted_with_eps(self):
        # Hamilton Insurance: the cover counts Class B only (66.2M); EPS implies about 99M.
        out = F.extract(eps_company(
            ni=[fact("2026-07-01", "2026-09-30", 81_000_000)], eps=[fact("2026-07-01", "2026-09-30", 0.82)],
            shares_tag="WeightedAverageNumberOfDilutedSharesOutstanding",
            shares=[fact("2026-07-01", "2026-09-30", 100_908_000)], cover=[fact(None, "2026-10-28", 66_221_080)]))
        self.assertEqual(out["shares"]["src"], "diluted")

    def test_stale_average_is_ignored(self):
        # Icahn Enterprises last tagged its average units in 2015 (126M); the cover says 757M.
        gaap = {"Revenues": ("USD", [fact("2026-07-01", "2026-09-30", 2e9)]),
                "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
                    fact("2015-01-01", "2015-12-31", 126_000_000, form="10-K")])}
        out = F.extract(company(gaap, dei=[fact(None, "2026-11-03", 756_961_276)]))
        self.assertEqual(out["shares"]["src"], "cover")
        self.assertEqual(out["shares"]["val"], 756_961_276)

    def test_no_current_count_means_no_value(self):
        # Berkshire's only untyped share counts are from 2011 (cover) and 2015 (average).
        gaap = {"Revenues": ("USD", [fact("2026-07-01", "2026-09-30", 100e9)]),
                "NetIncomeLoss": ("USD", [fact("2026-07-01", "2026-09-30", 22e9)]),
                "WeightedAverageNumberOfSharesOutstandingBasic": ("shares", [
                    fact("2015-07-01", "2015-09-30", 1_643_316)])}
        out = F.extract(company(gaap, dei=[fact(None, "2011-04-29", 941_481)]))
        self.assertIsNone(out["shares"])

    def test_eps_numerator_is_income_available_to_common(self):
        # SpaceX: EPS divides income after preferred dividends (-$1,084M for 9 months), not net
        # income (-$413M). The Q3 average (12.5B) is then within a factor of 2 of the implied count.
        gaap = {"NetIncomeLoss": ("USD", [fact("2026-01-01", "2026-09-30", -413e6), fact("2026-07-01", "2026-09-30", 4404e6)]),
                "NetIncomeLossAvailableToCommonStockholdersBasic": ("USD", [
                    fact("2026-01-01", "2026-09-30", -1084e6), fact("2026-07-01", "2026-09-30", 4404e6)]),
                "EarningsPerShareBasic": ("USD/shares", [fact("2026-01-01", "2026-09-30", -0.15),
                                                         fact("2026-07-01", "2026-09-30", 0.37)]),
                "Revenues": ("USD", [fact("2026-07-01", "2026-09-30", 14.6e9)]),
                "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
                    fact("2026-01-01", "2026-09-30", 7.274e9), fact("2026-07-01", "2026-09-30", 12.475e9)])}
        implied, _ = F.implied_shares({k: {"units": {u: v}} for k, (u, v) in gaap.items()}, "NetIncomeLoss")
        self.assertAlmostEqual(implied / 1e9, 7.227, places=2)
        out = F.extract(company(gaap))
        self.assertEqual(out["shares"]["src"], "diluted")
        self.assertEqual(out["shares"]["val"], 12.475e9)

    def test_cover_above_a_bad_average_wins(self):
        # Shift4 tags no EPS; its only "average" is a 2025 figure of 1.3M. The cover says 74.9M.
        gaap = {"Revenues": ("USD", [fact("2026-07-01", "2026-09-30", 1.3e9)]),
                "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
                    fact("2025-01-01", "2025-12-31", 1_333_686, form="10-K")])}
        out = F.extract(company(gaap, dei=[fact(None, "2026-10-31", 74_943_944)]))
        self.assertEqual(out["shares"]["src"], "cover")
        self.assertEqual(out["shares"]["val"], 74_943_944)

    def test_tiny_eps_is_not_used(self):
        self.assertEqual(F.implied_shares({"NetIncomeLoss": {"units": {"USD": [fact("2026-07-01", "2026-09-30", 1e6)]}},
                                           "EarningsPerShareBasic": {"units": {"USD/shares": [
                                               fact("2026-07-01", "2026-09-30", 0.01)]}}}, "NetIncomeLoss"),
                         (None, None))


class FloatChecks(unittest.TestCase):
    def rec(self, cap, checked, dv=1e8):
        r = {"ticker": "ONTO", "cik": 9, "price": 180.4, "dollarVolume": dv, "revenue": 1.3e9, "netIncome": 1.5e8,
             "equity": 2e9, "fcf": 2e8, "sharesChecked": checked}
        M.revalue(r, cap)
        return r

    def test_float_tagged_1000x_too_big_keeps_a_checked_value(self):
        # Onto Innovation tags its float in dollars times 1,000: $4.8 trillion.
        records = {"ONTO": self.rec(8.85e9, True)}
        changes = build.one_value_per_company(records, {9: {"float": {"end": "2025-06-27", "val": 4.817e12}}})
        self.assertEqual(changes, [])
        self.assertAlmostEqual(records["ONTO"]["marketCap"], 8.85e9)

    def test_bad_float_with_normal_turnover_keeps_the_value(self):
        # CleanSpark: no EPS tags since 2023 and a float tagged as $2.2 trillion. $97M trades a day
        # on a $1.2B value, so the float is the bad figure.
        records = {"ONTO": self.rec(1.195e9, False, dv=9.7e7)}
        build.one_value_per_company(records, {9: {"float": {"end": "2026-03-31", "val": 2.158e12}}})
        self.assertAlmostEqual(records["ONTO"]["marketCap"], 1.195e9)

    def test_count_in_thousands_shows_as_huge_turnover(self):
        # Nutanix's average in thousands gave $14M; $175M trading a day can't be right.
        records = {"ONTO": self.rec(1.4e7, False, dv=1.75e8)}
        build.one_value_per_company(records, {9: {"float": {"end": "2026-01-31", "val": 1.04e10}}})
        self.assertIsNone(records["ONTO"]["marketCap"])

    def test_value_far_above_float_with_no_turnover_is_dropped(self):
        # Shattuck Labs' count with three zeros too many: $839B for a stock trading $5.6M a day.
        records = {"ONTO": self.rec(8.39e11, False, dv=5.6e6)}
        build.one_value_per_company(records, {9: {"float": {"end": "2025-06-30", "val": 2.28e7}}})
        self.assertIsNone(records["ONTO"]["marketCap"])


class PickCount(unittest.TestCase):
    def test_rescale_undone_when_turnover_is_impossible(self):
        # Frontline: EPS implied a count 1,000 times smaller than the cover's 222.6M, so the cover
        # was rescaled to 222,623 shares, which would be a $10M company trading $156M a day.
        sh = {"val": 222_622.889, "src": "cover-rescaled", "checked": True, "alt": 222_622_889}
        count, src, checked = build.pick_count(sh, 1.0, 44.74, 156.4e6)
        self.assertEqual((count, src, checked), (222_622_889, "cover", False))

    def test_rescale_kept_when_turnover_is_normal(self):
        sh = {"val": 181_311_000.0, "src": "diluted-rescaled", "checked": True, "alt": 181_311}
        self.assertEqual(build.pick_count(sh, 1.0, 62.25, 3e8), (181_311_000.0, "diluted-rescaled", True))

    def test_split_factor_applies(self):
        self.assertEqual(build.pick_count({"val": 142.3e6, "src": "cover", "checked": True}, 8.0, 93.42, 1e9),
                         (142.3e6 * 8, "cover", True))
        self.assertEqual(build.pick_count({}, 1.0, 10.0, 1e6), (None, None, False))


class MassiveShares(unittest.TestCase):
    class FakeNet:
        def __init__(self, answers):
            self.answers, self.urls = answers, []

        def massive_json(self, url):
            self.urls.append(url)
            a = self.answers[url.rsplit("/", 1)[1]]
            if isinstance(a, Exception):
                raise a
            return a

    def test_lookups_are_cached_limited_and_stop_when_not_allowed(self):
        from net import NetError
        answers = {"V": {"results": {"weighted_shares_outstanding": 1.95e9, "share_class_shares_outstanding": 1.7e9}},
                   "BRK.B": {"results": {"weighted_shares_outstanding": 2.12e9}},
                   "HSY": NetError("HTTP 404", 404), "STZ": NetError("HTTP 403", 403), "ARES": {"results": {}}}
        far = time.monotonic() + 600
        quiet, P.log = P.log, (lambda *a, **k: None)   # keep the expected 403 message out of build logs
        self.addCleanup(setattr, P, "log", quiet)
        with tempfile.TemporaryDirectory() as d:
            store, day = types.SimpleNamespace(root=d), date(2026, 12, 13)
            net = self.FakeNet(answers)
            got, calls = P.massive_shares(net, store, day, ["V", "BRK.B", "HSY"], 2, far)
            self.assertEqual((got, calls), ({"V": 1.95e9, "BRK.B": 2.12e9}, 2))
            self.assertIn("/v3/reference/tickers/BRK.B", net.urls)
            # Same day: the two are saved, HSY is looked up (not found), the 403 stops further lookups.
            net = self.FakeNet(answers)
            got, calls = P.massive_shares(net, store, day, ["V", "BRK.B", "HSY", "STZ", "ARES"], 10, far)
            self.assertEqual(got, {"V": 1.95e9, "BRK.B": 2.12e9})
            self.assertEqual(calls, 2)  # HSY and STZ; ARES is skipped after the 403
            # A month later the saved counts are looked up again.
            net = self.FakeNet(answers)
            got, calls = P.massive_shares(net, store, day + timedelta(days=31), ["V"], 10, far)
            self.assertEqual((got, calls), ({"V": 1.95e9}, 1))


class Splits(unittest.TestCase):
    def test_split_factor_counts_only_later_splits(self):
        splits = {"SNDK": [("2026-11-20", 8.0)], "XYZ": [("2026-01-05", 0.1), ("2026-06-01", 2.0)]}
        self.assertEqual(P.split_factor(splits, "SNDK", "2026-10-31"), 8.0)
        self.assertEqual(P.split_factor(splits, "SNDK", "2026-11-25"), 1.0)
        self.assertAlmostEqual(P.split_factor(splits, "XYZ", "2025-12-31"), 0.2)
        self.assertEqual(P.split_factor(splits, "NONE", "2026-01-01"), 1.0)


class ShareClasses(unittest.TestCase):
    def rec(self, t, price, cap, dv):
        r = {"ticker": t, "cik": 7, "price": price, "dollarVolume": dv, "revenue": 400e9, "netIncome": 80e9,
             "equity": 700e9, "fcf": 30e9}
        M.revalue(r, cap)
        return r

    def test_class_with_count_in_other_units_gets_company_value(self):
        # Class A trades at $855,000, Class B at $570; filings count Class A equivalents (1.44M).
        records = {"BRK.A": self.rec("BRK.A", 855000, 855000 * 1.44e6, 1e9),
                   "BRK.B": self.rec("BRK.B", 570, 570 * 1.44e6, 2e9)}
        facts = {7: {"float": {"end": "2026-06-30", "val": 9e11}}}
        build.one_value_per_company(records, facts)
        self.assertAlmostEqual(records["BRK.B"]["marketCap"], 855000 * 1.44e6)
        self.assertAlmostEqual(records["BRK.B"]["pe"], 855000 * 1.44e6 / 80e9)

    def test_lone_implausible_value_is_dropped(self):
        records = {"MU": self.rec("MU", 739, 739 * 1e6, 3e10)}
        build.one_value_per_company(records, {7: {"float": {"end": "2026-02-27", "val": 4e11}}})
        self.assertIsNone(records["MU"]["marketCap"])
        self.assertIsNone(records["MU"]["ps"])


if __name__ == "__main__":
    unittest.main()
