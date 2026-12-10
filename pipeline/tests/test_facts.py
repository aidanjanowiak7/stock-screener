"""Checks the quarter, year and balance-sheet logic on facts shaped like the SEC's."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import facts as F  # noqa: E402


def fact(start, end, val, form="10-Q", filed="2026-01-01", accn="0000000000-26-000001"):
    f = {"end": end, "val": val, "accn": accn, "fy": int(end[:4]), "fp": "Q", "form": form, "filed": filed}
    if start:
        f["start"] = start
    return f


def company(gaap, dei=None, name="Test Co"):
    def wrap(items, unit="USD"):
        return {"label": "", "description": "", "units": {unit: items}}
    g = {}
    for tag, (unit, items) in gaap.items():
        g[tag] = wrap(items, unit)
    out = {"cik": 1, "entityName": name, "facts": {"us-gaap": g}}
    if dei:
        out["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": wrap(dei, "shares")}
    return out


class QuarterLogic(unittest.TestCase):
    def test_direct_ytd_and_annual(self):
        # Calendar year 2025: Q1 100, Q2 110 (only as H1 210), Q3 120 (direct), Q4 from FY 450.
        items = [
            fact("2025-01-01", "2025-03-31", 100),
            fact("2025-01-01", "2025-06-30", 210),
            fact("2025-07-01", "2025-09-30", 120),
            fact("2025-01-01", "2025-09-30", 330),
            fact("2025-01-01", "2025-12-31", 450, form="10-K", filed="2026-02-20"),
        ]
        q, fy = F.duration_series(items)
        self.assertEqual(q["2025-03-31"], 100)
        self.assertEqual(q["2025-06-30"], 110)
        self.assertEqual(q["2025-09-30"], 120)
        self.assertEqual(q["2025-12-31"], 120)  # 450 - 330
        self.assertEqual(fy["2025-12-31"], ("2025-01-01", 450))

    def test_cash_flow_only_year_to_date(self):
        items = [
            fact("2025-01-01", "2025-03-31", 10),
            fact("2025-01-01", "2025-06-30", 25),
            fact("2025-01-01", "2025-09-30", 45),
            fact("2025-01-01", "2025-12-31", 70, form="10-K"),
        ]
        q, _ = F.duration_series(items)
        self.assertEqual([q[e] for e in sorted(q)], [10, 15, 20, 25])

    def test_annual_minus_three_quarters_when_no_nine_month_total(self):
        items = [
            fact("2025-01-01", "2025-03-31", 10),
            fact("2025-04-01", "2025-06-30", 11),
            fact("2025-07-01", "2025-09-30", 12),
            fact("2025-01-01", "2025-12-31", 50, form="10-K"),
        ]
        q, _ = F.duration_series(items)
        self.assertEqual(q["2025-12-31"], 17)

    def test_restatement_uses_latest_filing(self):
        items = [
            fact("2025-01-01", "2025-03-31", 100, filed="2025-05-01"),
            fact("2025-01-01", "2025-03-31", 90, filed="2026-05-01"),  # restated next year
        ]
        q, _ = F.duration_series(items)
        self.assertEqual(q["2025-03-31"], 90)

    def test_52_53_week_year(self):
        # Fiscal year ends the last Saturday of September; quarters are 13 or 14 weeks.
        items = [
            fact("2024-09-29", "2024-12-28", 30),
            fact("2024-09-29", "2025-03-29", 55),
            fact("2024-09-29", "2025-06-28", 80),
            fact("2024-09-29", "2025-09-27", 110, form="10-K"),
        ]
        q, fy = F.duration_series(items)
        self.assertEqual([q[e] for e in sorted(q)], [30, 25, 25, 30])
        self.assertIn("2025-09-27", fy)

    def test_tag_switch_merges_older_years(self):
        gaap = {
            "SalesRevenueNet": ("USD", [fact("2016-01-01", "2016-12-31", 500, form="10-K"),
                                        fact("2017-01-01", "2017-12-31", 550, form="10-K")]),
            "RevenueFromContractWithCustomerExcludingAssessedTax": ("USD", [
                fact("2018-01-01", "2018-12-31", 600, form="10-K"),
                fact("2025-07-01", "2025-09-30", 170)]),
        }
        q, fy, tag = F.pick_flow(company(gaap)["facts"]["us-gaap"], F.FLOW["revenue"][0], "USD")
        self.assertEqual(tag, "RevenueFromContractWithCustomerExcludingAssessedTax")
        self.assertEqual(fy["2016-12-31"], 500)
        self.assertEqual(fy["2018-12-31"], 600)

    def test_stale_preferred_tag_loses_to_current_one(self):
        gaap = {
            "Revenues": ("USD", [fact("2019-01-01", "2019-12-31", 1, form="10-K")]),
            "RevenueFromContractWithCustomerExcludingAssessedTax": ("USD", [fact("2025-07-01", "2025-09-30", 2)]),
        }
        _, _, tag = F.pick_flow(company(gaap)["facts"]["us-gaap"], F.FLOW["revenue"][0], "USD")
        self.assertEqual(tag, "RevenueFromContractWithCustomerExcludingAssessedTax")

    def test_ttm_and_year_ago(self):
        qs = [["2025-12-31", 4], ["2025-09-30", 3], ["2025-06-30", 2], ["2025-03-31", 1],
              ["2024-12-31", 2], ["2024-09-30", 2], ["2024-06-30", 1], ["2024-03-31", 1]]
        self.assertEqual(F.ttm(qs), 10)
        self.assertEqual(F.ttm(qs, offset=4), 6)
        self.assertEqual(F.year_ago(qs), (4, 2))

    def test_ttm_needs_back_to_back_quarters(self):
        qs = [["2025-12-31", 4], ["2025-09-30", 3], ["2025-03-31", 1], ["2024-12-31", 2]]
        self.assertIsNone(F.ttm(qs))
        self.assertEqual(F.ttm(qs, years=[["2025-12-31", 9]]), 9)


class BalanceSheet(unittest.TestCase):
    def base(self, extra=None):
        bs_end, prev = "2025-09-30", "2024-09-30"
        gaap = {
            "Assets": ("USD", [fact(None, bs_end, 1000), fact(None, prev, 900)]),
            "AssetsCurrent": ("USD", [fact(None, bs_end, 400)]),
            "LiabilitiesCurrent": ("USD", [fact(None, bs_end, 200)]),
            "InventoryNet": ("USD", [fact(None, bs_end, 50)]),
            "StockholdersEquity": ("USD", [fact(None, bs_end, 600), fact(None, prev, 500)]),
            "CashAndCashEquivalentsAtCarryingValue": ("USD", [fact(None, bs_end, 150)]),
            "ShortTermInvestments": ("USD", [fact(None, bs_end, 50)]),
        }
        gaap.update(extra or {})
        return F.balance_sheet(company(gaap)["facts"]["us-gaap"])

    def test_debt_from_total_minus_current(self):
        bs = self.base({"LongTermDebt": ("USD", [fact(None, "2025-09-30", 300)]),
                        "LongTermDebtCurrent": ("USD", [fact(None, "2025-09-30", 40)])})
        self.assertEqual(bs["debtNoncur"], 260)
        self.assertEqual(bs["debtCur"], 40)
        self.assertEqual(bs["debt"], 300)
        self.assertEqual(bs["equityPrev"], 500)

    def test_no_debt_reported_means_none(self):
        bs = self.base()
        self.assertEqual(bs["debt"], 0)

    def test_debt_that_vanished_is_unknown(self):
        bs = self.base({"LongTermDebtNoncurrent": ("USD", [fact(None, "2025-06-30", 80)])})
        self.assertIsNone(bs["debt"])

    def test_short_term_borrowings_add_to_current_debt(self):
        bs = self.base({"LongTermDebtNoncurrent": ("USD", [fact(None, "2025-09-30", 100)]),
                        "LongTermDebtCurrent": ("USD", [fact(None, "2025-09-30", 10)]),
                        "ShortTermBorrowings": ("USD", [fact(None, "2025-09-30", 5)])})
        self.assertEqual(bs["debt"], 115)


class Extract(unittest.TestCase):
    def test_shares_prefers_cover_page_unless_it_misses_classes(self):
        gaap = {
            "Revenues": ("USD", [fact("2025-07-01", "2025-09-30", 100)]),
            "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [fact("2025-07-01", "2025-09-30", 1000)]),
            "Assets": ("USD", [fact(None, "2025-09-30", 1)]),
        }
        ok = F.extract(company(gaap, dei=[fact(None, "2025-10-20", 990)]))
        self.assertEqual(ok["shares"]["src"], "cover")
        one_class = F.extract(company(gaap, dei=[fact(None, "2025-10-20", 300)]))
        self.assertEqual(one_class["shares"]["src"], "diluted")
        self.assertEqual(one_class["shares"]["val"], 1000)

    def test_gross_profit_from_cost_of_sales(self):
        gaap = {
            "Revenues": ("USD", [fact("2025-07-01", "2025-09-30", 100)]),
            "CostOfRevenue": ("USD", [fact("2025-07-01", "2025-09-30", 60)]),
        }
        out = F.extract(company(gaap))
        self.assertEqual(out["q"]["grossProfit"], [["2025-09-30", 40]])

    def test_non_dollar_reporter_is_marked(self):
        gaap = {"Revenues": ("EUR", [fact("2025-07-01", "2025-09-30", 100)])}
        out = F.extract(company(gaap))
        self.assertFalse(out["usd"])
        self.assertEqual(out["currency"], "EUR")


if __name__ == "__main__":
    unittest.main()
