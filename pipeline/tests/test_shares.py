"""Share counts: averages aren't subtracted, later splits are applied, share classes agree."""

import os
import sys
import unittest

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
