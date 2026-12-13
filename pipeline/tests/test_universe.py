"""Which listings count as common stock: preferreds and notes out, partnerships and look-alike names in."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build  # noqa: E402

KEEP = [
    "Sandisk Corporation Common Stock",
    "Apple Inc.",
    "Preferred Bank",
    "Preferred Bank Common Stock",
    "Unit Corporation",
    "Energy Transfer LP Common Units",
    "Enterprise Products Partners L.P. Common Units representing Limited Partner Interests",
    "Black Stone Minerals, L.P. Common units representing limited partner interests",
    "Icahn Enterprises L.P. Depositary Units representing Limited Partner Interests",
    "Brookfield Infrastructure Partners L.P. Limited Partnership Units",
    "Plains GP Holdings, L.P. Class A Units representing Limited Partner Interests",
    "Futu Holdings Limited American Depositary Shares",
    "",
    None,
]

DROP = [
    "Alphabet Inc. 5.00% Mandatory Convertible Preferred Stock, Series A",
    "Alphabet Inc. Depositary Shares, each representing a 1/20th interest in a share of Series A Preferred Stock",
    "Wells Fargo & Company Depositary Shares",
    "Example Capital Corporation 6.20% Senior Notes due 2026",
    "Example Acquisition Corp Units, each consisting of one share and one-half of one warrant",
    "Example Acquisition Corp Warrants",
    "Example Inc. Rights",
    "Example Bancorp Fixed-to-Floating Rate Subordinated Debentures due 2031",
    "Example Trust Preferred Securities",
    "Brookfield Property Partners L.P. 6.25% Class A Cumulative Redeemable Preferred Units, Series 1",
    "OneIM Acquisition Corp. Units",
    "Calamos Convertible Opportunities and Income Fund",
    "Dillard's, Inc. 7.50% Capital Securities",
    "First Merchants Corporation Depository Shares",
]


class ListingWords(unittest.TestCase):
    def test_common_equity_is_kept(self):
        for name in KEEP:
            with self.subTest(name=name):
                self.assertFalse(build.not_common(name))

    def test_other_securities_are_left_out(self):
        for name in DROP:
            with self.subTest(name=name):
                self.assertTrue(build.not_common(name))


class Names(unittest.TestCase):
    def test_tidy_names(self):
        cases = {
            "Sandisk Corporation Common Stock": "Sandisk Corporation",
            "Energy Transfer LP Common Units": "Energy Transfer LP",
            "Enterprise Products Partners L.P. Common Units representing Limited Partner Interests":
                "Enterprise Products Partners L.P.",
            "Dorchester Minerals, L.P. Common Units Representing Limited Partnership Interests": "Dorchester Minerals, L.P.",
            "Plains GP Holdings, L.P. Class A Units representing Limited Partner Interests":
                "Plains GP Holdings, L.P. Class A",
            "Icahn Enterprises L.P. Depositary Units representing Limited Partner Interests": "Icahn Enterprises L.P.",
            "Alphabet Inc. Class A Common Stock": "Alphabet Inc. Class A",
            "Apple Inc.": "Apple Inc.",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(build.tidy_name(raw), want)


class Universe(unittest.TestCase):
    def test_pick_universe(self):
        rows = [{"cik": 1, "name": "ALPHABET INC.", "ticker": t, "exchange": "Nasdaq"} for t in ("GOOGL", "GOOGM")]
        rows += [{"cik": 2, "name": "ENERGY TRANSFER LP", "ticker": "ET", "exchange": "NYSE"},
                 {"cik": 3, "name": "PREFERRED BANK", "ticker": "PFBC", "exchange": "Nasdaq"},
                 {"cik": 4, "name": "SOME OTC CO", "ticker": "OTCX", "exchange": "OTC"},
                 {"cik": 5, "name": "NOT ON MASSIVE", "ticker": "NOPE", "exchange": "NYSE"}]
        cs = {"GOOGL": [1, "Alphabet Inc. Class A Common Stock"],
              "GOOGM": [1, "Alphabet Inc. 5.00% Mandatory Convertible Preferred Stock, Series A"],
              "ET": [2, "Energy Transfer LP Common Units"],
              "PFBC": [3, "Preferred Bank"],
              "OTCX": [4, "Some OTC Co Common Stock"]}
        universe, left_out = build.pick_universe(rows, cs)
        self.assertEqual(sorted(universe), ["ET", "GOOGL", "PFBC"])
        self.assertEqual(list(left_out), ["GOOGM"])

    def test_without_massive_list(self):
        rows = [{"cik": 1, "name": "ACME", "ticker": t, "exchange": "Nasdaq"} for t in ("ACME", "ACMEW", "ACMEU")]
        universe, left_out = build.pick_universe(rows, None)
        self.assertEqual(sorted(universe), ["ACME"])
        self.assertEqual(left_out, {})


if __name__ == "__main__":
    unittest.main()
