"""Made-up companies and prices shaped like the SEC's and Massive's real responses.

Used by the tests and by the local preview. Every company here is fictional; the tickers are
chosen so they don't collide with real ones' meaning on the page ("demo data").
"""

import json
import math
import os
import random
import zipfile
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HOLIDAYS = {"2025-01-01", "2025-07-04", "2025-11-27", "2025-12-25", "2026-01-01", "2026-07-03",
            "2026-11-26", "2026-12-25", "2024-12-25", "2025-05-26", "2026-05-25", "2025-09-01", "2026-09-07"}

# ticker, cik, name, sic, sic description, exchange, quarterly sales now ($M), yearly growth,
# gross margin, net margin now, net margin a year ago, P/S target, trend, avg volume,
# cash, long-term debt, current debt (as multiples of quarterly sales), shares (M), beta, extra
COMPANIES = [
    ("ACMR", 9001, "Acme Robotics Inc", "3569", "GENERAL INDUSTRIAL MACHINERY & EQUIPMENT, NEC", "Nasdaq",
     420, 0.22, 0.36, 0.09, 0.07, 1.4, "up", 900_000, 0.9, 0.3, 0.05, 60, 1.3, {}),
    ("BOLT", 9002, "Boltline Electric Corp", "3620", "ELECTRICAL INDUSTRIAL APPARATUS", "NYSE",
     610, 0.18, 0.28, 0.07, 0.05, 0.9, "down", 650_000, 0.5, 0.4, 0.05, 80, 1.6, {}),
    ("CHPZ", 9003, "Chipzilla Semiconductor Corp", "3674", "SEMICONDUCTORS & RELATED DEVICES", "Nasdaq",
     9000, 0.45, 0.68, 0.38, 0.30, 14.0, "up", 22_000_000, 2.5, 0.4, 0.05, 2400, 1.7, {"fye": 1}),
    ("DEPV", 9004, "Deep Value Holdings Inc", "5040", "WHOLESALE-PROFESSIONAL & COMMERCIAL EQUIPMENT", "NYSE",
     800, 0.04, 0.22, 0.08, 0.08, 0.35, "flat", 500_000, 3.0, 0.1, 0.0, 90, 0.8, {"bs_book": 2.0}),
    ("EBNK", 9005, "Eastbank Financial Corp", "6022", "STATE COMMERCIAL BANKS", "NYSE",
     700, 0.06, 1.0, 0.25, 0.24, 2.2, "up", 1_500_000, 4.0, 3.0, 0.2, 150, 1.1, {"bank": True}),
    ("FUEL", 9006, "Fuelstone Energy Inc", "1311", "CRUDE PETROLEUM & NATURAL GAS", "NYSE",
     1500, 0.70, 0.45, 0.22, 0.10, 1.1, "up", 3_000_000, 0.6, 0.6, 0.05, 300, 1.4, {}),
    ("GLOM", 9007, "Gloomy Ventures Inc", "7372", "SERVICES-PREPACKAGED SOFTWARE", "Nasdaq",
     120, -0.05, 0.55, -0.30, -0.20, 3.0, "down", 2_000_000, 0.5, 4.0, 0.3, 200, 2.4, {"burn": True}),
    ("HOLD", 9008, "Holdfast Industries Inc", "3490", "MISCELLANEOUS FABRICATED METAL PRODUCTS", "NYSE",
     300, 0.15, 0.30, 0.10, 0.09, 1.2, "up", 90_000, 0.8, 0.2, 0.0, 40, 0.9, {}),
    ("TINY", 9009, "Tiny Tools Corp", "3540", "METALWORKG MACHINERY & EQUIPMENT", "Nasdaq",
     40, 0.25, 0.40, 0.10, 0.08, 1.0, "up", 400_000, 0.8, 0.1, 0.0, 30, 1.2, {}),
    ("FRGN", 9010, "Foreign Shipping Ltd", "4412", "DEEP SEA FOREIGN TRANSPORTATION OF FREIGHT", "NYSE",
     500, 0.10, 0.30, 0.20, 0.18, 1.5, "up", 800_000, 0.8, 0.5, 0.1, 100, 1.0, {"ifrs": True}),
    ("SPLT", 9011, "Splitwell Software Inc", "7372", "SERVICES-PREPACKAGED SOFTWARE", "Nasdaq",
     350, 0.35, 0.80, 0.24, 0.18, 9.0, "up", 1_200_000, 2.0, 0.0, 0.0, 120, 1.5, {"split": 4}),
    ("CLS.B", 9012, "Classico Brands Inc", "2080", "BEVERAGES", "NYSE",
     2000, 0.07, 0.48, 0.16, 0.15, 3.5, "pullback", 1_000_000, 1.0, 1.2, 0.2, 400, 0.6, {"div": 0.45}),
    ("QLTY", 9013, "Quality Instruments Corp", "3826", "LABORATORY ANALYTICAL INSTRUMENTS", "NYSE",
     900, 0.14, 0.58, 0.21, 0.19, 5.0, "up", 1_100_000, 1.5, 0.3, 0.05, 160, 0.9, {"fye": 6}),
    ("HOME", 9014, "Homestead Builders Inc", "1531", "OPERATIVE BUILDERS", "NYSE",
     2500, 0.12, 0.24, 0.12, 0.13, 0.95, "up", 1_800_000, 0.8, 0.4, 0.0, 70, 1.5, {}),
]


def quarter_ends(fye_month, newest_by, n):
    """Month-end quarter ends of a fiscal year ending in fye_month, newest first."""
    out = []
    y, m = newest_by.year, newest_by.month
    while len(out) < n:
        if (m - fye_month) % 3 == 0:
            nxt = date(y + (m == 12), m % 12 + 1, 1)
            end = nxt - timedelta(days=1)
            if end <= newest_by:
                out.append(end)
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def fq_of(end, fye_month):
    return ((end.month - fye_month - 1) % 12) // 3 + 1


def fy_start(end, fye_month):
    """First day of the fiscal year containing quarter end `end`."""
    y = end.year if end.month > fye_month else end.year - 1
    return date(y + (fye_month == 12), fye_month % 12 + 1, 1)


def q_start(end):
    m = end.month - 2
    y = end.year
    if m <= 0:
        m, y = m + 12, y - 1
    return date(y, m, 1)


class Company:
    def __init__(self, spec, today, rng):
        (self.ticker, self.cik, self.name, self.sic, self.sic_desc, self.exch, rev, g, gm, nm, nm_prev, self.ps,
         self.trend, self.vol, cash_m, ltd_m, cur_m, shares_m, self.beta, extra) = spec
        self.extra = extra
        self.fye = extra.get("fye", 12)
        self.shares = shares_m * 1e6
        newest = today - timedelta(days=45)
        ends = quarter_ends(self.fye, newest, 14)
        self.q = {}
        for k, e in enumerate(ends):
            r = rev * 1e6 / (1 + g) ** (k / 4) * (1 + rng.uniform(-0.02, 0.02))
            w = min(1.0, k / 4)
            margin = nm * (1 - w) + nm_prev * w
            ni = r * margin
            self.q[e] = {
                "rev": r, "ni": ni, "gp": r * gm, "eps": ni / self.shares,
                "ocf": ni * (0.3 if extra.get("burn") else 1.15) + (-r * 0.2 if extra.get("burn") else r * 0.03),
                "capex": r * 0.04, "dps": extra.get("div", 0.0), "sh": self.shares,
            }
        self.ends = sorted(self.q)
        self.rev_q = rev * 1e6
        self.cash, self.ltd, self.curd = cash_m * self.rev_q, ltd_m * self.rev_q, cur_m * self.rev_q
        book_mult = extra.get("bs_book", 0)
        ttm = sum(self.q[e]["rev"] for e in self.ends[-4:])
        self.target_price = self.ps * ttm / self.shares
        if extra.get("split"):
            self.target_price /= extra["split"]  # today's price is after the split; the filings count old shares
        mcap = self.target_price * self.shares
        self.equity = mcap / book_mult if book_mult else max(self.ltd * 2.5, ttm * 0.6)
        if extra.get("burn"):
            self.equity = self.ltd * 0.3

    # -- SEC company facts ---------------------------------------------------------------------
    def filings(self, today):
        """Yields (form, filed, period end) for each report filed by today."""
        for e in self.ends:
            fq = fq_of(e, self.fye)
            filed = e + timedelta(days=60 if fq == 4 else 40)
            if filed <= today:
                yield ("10-K" if fq == 4 else "10-Q"), filed, e

    def companyfacts(self, today):
        gaap, dei = {}, {}

        def add(ns, tag, unit, f):
            ns.setdefault(tag, {"label": tag, "description": "", "units": {}})["units"].setdefault(unit, []).append(f)

        rev_tag = "Revenues" if self.extra.get("bank") else "RevenueFromContractWithCustomerExcludingAssessedTax"
        lines = [("rev", rev_tag, "USD"), ("ni", "NetIncomeLoss", "USD"), ("eps", "EarningsPerShareDiluted", "USD/shares"),
                 ("sh", "WeightedAverageNumberOfDilutedSharesOutstanding", "shares")]
        if not self.extra.get("bank"):
            lines.append(("gp", "GrossProfit", "USD"))
        if self.extra.get("div"):
            lines.append(("dps", "CommonStockDividendsPerShareDeclared", "USD/shares"))
        cash_lines = [("ocf", "NetCashProvidedByUsedInOperatingActivities"), ("capex", "PaymentsToAcquirePropertyPlantAndEquipment")]
        n = 0
        for form, filed, e in self.filings(today):
            n += 1
            accn = f"0000{self.cik}-{filed.year % 100:02d}-{n:06d}"
            meta = {"accn": accn, "fy": e.year, "fp": "FY" if form == "10-K" else f"Q{fq_of(e, self.fye)}",
                    "form": form, "filed": filed.isoformat()}
            prior_e = date(e.year - 1, e.month, 28) + timedelta(days=4)
            prior_e = prior_e - timedelta(days=prior_e.day)  # month end a year earlier
            for end in [e, prior_e] if form == "10-Q" else [e]:
                if end not in self.q:
                    continue
                if form == "10-Q":
                    for key, tag, unit in lines:
                        v = self.q[end][key]
                        add(gaap, tag, unit, {"start": q_start(end).isoformat(), "end": end.isoformat(), "val": rnd(v, unit), **meta})
                    # Year-to-date figures from the start of the fiscal year.
                    start = fy_start(end, self.fye)
                    ytd = [x for x in self.ends if start <= x <= end]
                    if len(ytd) != fq_of(end, self.fye):
                        continue  # the start of that fiscal year is older than the fixture
                    for key, tag, unit in lines:
                        if key == "sh" or len(ytd) < 2:
                            continue
                        add(gaap, tag, unit, {"start": start.isoformat(), "end": end.isoformat(),
                                              "val": rnd(sum(self.q[x][key] for x in ytd), unit), **meta})
                    for key, tag in cash_lines:
                        add(gaap, tag, "USD", {"start": start.isoformat(), "end": end.isoformat(),
                                               "val": rnd(sum(self.q[x][key] for x in ytd), "USD"), **meta})
            if form == "10-K":
                for back in range(3):
                    end = date(e.year - back, e.month, 1)
                    end = date(end.year + (end.month == 12), end.month % 12 + 1, 1) - timedelta(days=1)
                    yq = [x for x in self.ends if fy_start(end, self.fye) <= x <= end]
                    if len(yq) != 4:
                        continue
                    span = {"start": fy_start(end, self.fye).isoformat(), "end": end.isoformat()}
                    for key, tag, unit in lines:
                        add(gaap, tag, unit, {**span, "val": rnd(sum(self.q[x][key] for x in yq) / (4 if key == "sh" else 1), unit), **meta})
                    for key, tag in cash_lines:
                        add(gaap, tag, "USD", {**span, "val": rnd(sum(self.q[x][key] for x in yq), "USD"), **meta})
            # Balance sheet at this period end and a year earlier.
            for end, scale in ((e, 1.0), (prior_e, 0.92)):
                inst = {"end": end.isoformat(), **meta}
                add(gaap, "Assets", "USD", {**inst, "val": rnd(self.equity * 2.2 * scale, "USD")})
                add(gaap, "StockholdersEquity", "USD", {**inst, "val": rnd(self.equity * scale, "USD")})
                add(gaap, "CashAndCashEquivalentsAtCarryingValue", "USD", {**inst, "val": rnd(self.cash * scale, "USD")})
                if self.extra.get("bank"):
                    add(gaap, "LongTermDebt", "USD", {**inst, "val": rnd(self.ltd * scale, "USD")})
                    continue
                add(gaap, "AssetsCurrent", "USD", {**inst, "val": rnd((self.cash + self.rev_q * 1.2) * scale, "USD")})
                add(gaap, "LiabilitiesCurrent", "USD", {**inst, "val": rnd(self.rev_q * (0.5 if self.extra.get("bs_book") else 0.9) * scale, "USD")})
                add(gaap, "InventoryNet", "USD", {**inst, "val": rnd(self.rev_q * 0.4 * scale, "USD")})
                if self.ltd:
                    add(gaap, "LongTermDebtNoncurrent", "USD", {**inst, "val": rnd(self.ltd * scale, "USD")})
                if self.curd:
                    add(gaap, "LongTermDebtCurrent", "USD", {**inst, "val": rnd(self.curd * scale, "USD")})
            add(dei, "EntityCommonStockSharesOutstanding", "shares",
                {"end": (filed - timedelta(days=10)).isoformat(), "val": int(self.shares), **meta})
        facts = {"dei": dei}
        if self.extra.get("ifrs"):
            facts["ifrs-full"] = {"Revenue": gaap[rev_tag]}
        else:
            facts["us-gaap"] = gaap
        return {"cik": self.cik, "entityName": self.name.upper(), "facts": facts}

    def submissions(self, today):
        recent = {k: [] for k in ("accessionNumber", "filingDate", "reportDate", "form", "items", "primaryDocument")}

        def add(form, filed, period="", items=""):
            recent["accessionNumber"].append(f"0000{self.cik}-{filed.year % 100:02d}-{len(recent['form']) + 1:06d}")
            recent["filingDate"].append(filed.isoformat())
            recent["reportDate"].append(period)
            recent["form"].append(form)
            recent["items"].append(items)
            recent["primaryDocument"].append(f"{self.ticker.lower()}-{period or filed}.htm")

        for form, filed, e in self.filings(today):
            add("8-K", filed - timedelta(days=7), "", "2.02,9.01")
            add("20-F" if self.extra.get("ifrs") and form == "10-K" else form, filed, e.isoformat())
        for k in range(5):
            add("4", today - timedelta(days=17 + 23 * k))
        return {"cik": str(self.cik), "name": self.name.upper(), "sic": self.sic, "sicDescription": self.sic_desc,
                "tickers": [self.ticker.replace(".", "-")], "exchanges": [self.exch],
                "fiscalYearEnd": f"{self.fye:02d}{31 if self.fye == 12 else 30}", "stateOfIncorporation": "DE",
                "addresses": {"business": {"city": "SPRINGFIELD", "stateOrCountry": "IL"}},
                "filings": {"recent": recent, "files": []}}


def rnd(v, unit):
    return round(v, 2) if unit == "USD/shares" else int(round(v))


def trading_days(start, end):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


def price_paths(companies, last_day, rng):
    """Adjusted daily closes for every company and SPY, ending on last_day."""
    days = trading_days(last_day - timedelta(days=760), last_day)
    n = len(days)
    market = [rng.gauss(0.0004, 0.009) for _ in range(n)]
    paths = {}
    spy = [0.0] * n
    spy[-1] = 685.0
    for i in range(n - 1, 0, -1):
        spy[i - 1] = spy[i] / math.exp(market[i])
    paths["SPY"] = spy
    for c in companies:
        mu = {"up": 0.0012, "down": -0.0016, "flat": 0.0, "pullback": 0.0012}[c.trend]
        p = [0.0] * n
        p[-1] = c.target_price
        for i in range(n - 1, 0, -1):
            m = mu
            if c.trend == "pullback" and i > n - 30:
                m = -0.004
            r = c.beta * market[i] + m + rng.gauss(0, 0.012)
            p[i - 1] = p[i] / math.exp(r)
        paths[c.ticker] = p
    return days, paths


class World:
    """All fixture data, plus the network routes the offline build uses."""

    def __init__(self, folder, final_day, seed=7):
        rng = random.Random(seed)
        self.folder = folder
        self.final = final_day
        self.companies = [Company(s, final_day, rng) for s in COMPANIES]
        self.days, self.paths = price_paths(self.companies, final_day - timedelta(days=1), rng)
        self.vol = {c.ticker: c.vol for c in self.companies}
        self.vol["SPY"] = 70_000_000
        self.split_day = self.days[-6]   # SPLT splits 4-for-1 six trading days before the final run
        self.as_of = final_day
        os.makedirs(folder, exist_ok=True)

    # Prices as Massive would have served them on self.as_of.
    def bar(self, t, d, rng=None):
        i = self.days.index(d)
        c = self.paths[t][i]
        v = self.vol[t]
        if t == "SPLT" and (d < self.split_day) and not (self.split_day <= self.as_of):
            c, v = c * 4, v / 4   # before the split happened, prices were 4x higher
        return {"T": t, "c": round(c, 4), "h": round(c * 1.01, 4), "l": round(c * 0.99, 4), "o": c,
                "v": int(v * (0.8 + 0.4 * ((i * 7919 + len(t)) % 100) / 100)), "vw": c, "n": 1000,
                "t": int(datetime(d.year, d.month, d.day, 16, tzinfo=ET).timestamp() * 1000)}

    def grouped(self, url):
        d = date.fromisoformat(url.split("/stocks/")[1][:10])
        if d >= self.as_of:
            from net import NetError
            return NetError("HTTP 403", 403, '{"status":"NOT_AUTHORIZED","message":"before end of day"}')
        if d not in self.days:
            return {"status": "OK", "queryCount": 0, "resultsCount": 0, "adjusted": True}
        res = [self.bar(t, d) for t in self.paths]
        res.append({"T": "ACMRW", "c": 1.1, "h": 1.2, "v": 50_000, "t": 0})  # a warrant: not a common stock
        return {"status": "OK", "resultsCount": len(res), "adjusted": True, "results": res}

    def details(self, url):
        from net import NetError
        return NetError("HTTP 404", 404, '{"status":"NOT_FOUND"}')

    def tickers(self, url):
        allt = [c.ticker for c in self.companies]
        if "cursor=2" in url:
            page, nxt = allt[7:], None
        else:
            page, nxt = allt[:7], "https://api.massive.com/v3/reference/tickers?cursor=2"
        out = {"status": "OK", "results": [{"ticker": t, "name": next(c.name for c in self.companies if c.ticker == t),
                                            "type": "CS", "cik": f"{9000 + allt.index(t) + 1:010d}"} for t in page]}
        if nxt:
            out["next_url"] = nxt
        return out

    def splits(self, url):
        q = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
        res = []
        if q["execution_date.gte"] <= self.split_day.isoformat() <= q["execution_date.lte"] and self.split_day <= self.as_of:
            res.append({"ticker": "SPLT", "execution_date": self.split_day.isoformat(), "split_from": 1, "split_to": 4,
                        "adjustment_type": "forward_split", "historical_adjustment_factor": 0.25, "id": "E1"})
        return {"status": "OK", "results": res}

    def custom(self, url):
        t = url.split("/v2/aggs/ticker/")[1].split("/")[0]
        a, b = url.split("/range/1/day/")[1].split("?")[0].split("/")
        days = [d for d in self.days if a <= d.isoformat() <= b and d < self.as_of]
        return {"ticker": t, "status": "OK", "results": [self.bar(t, d) for d in days]}

    def sec_files(self, today):
        tick = {"fields": ["cik", "name", "ticker", "exchange"],
                "data": [[c.cik, c.name.upper(), c.ticker.replace(".", "-"), c.exch] for c in self.companies]
                + [[9001, "ACME ROBOTICS INC", "ACMRW", "Nasdaq"], [9999, "SOME OTC CO", "OTCX", "OTC"]]}
        paths = {"tickers": os.path.join(self.folder, "company_tickers_exchange.json"),
                 "facts": os.path.join(self.folder, "companyfacts.zip"),
                 "subs": os.path.join(self.folder, "submissions.zip")}
        with open(paths["tickers"], "w") as f:
            json.dump(tick, f)
        with zipfile.ZipFile(paths["facts"], "w", zipfile.ZIP_DEFLATED) as z:
            for c in self.companies:
                z.writestr(f"CIK{c.cik:010d}.json", json.dumps(c.companyfacts(today)))
        with zipfile.ZipFile(paths["subs"], "w", zipfile.ZIP_DEFLATED) as z:
            for c in self.companies:
                z.writestr(f"CIK{c.cik:010d}.json", json.dumps(c.submissions(today)))
                z.writestr(f"CIK{c.cik:010d}-submissions-001.json", "{}")
        return paths

    def net(self, today):
        from net import OfflineNet
        self.as_of = today
        files = self.sec_files(today)
        return OfflineNet({
            "company_tickers_exchange.json": files["tickers"],
            "companyfacts.zip": files["facts"],
            "submissions.zip": files["subs"],
            "/v2/aggs/grouped/": self.grouped,
            "/v3/reference/tickers/": self.details,   # before the list route, which would also match
            "/v3/reference/tickers": self.tickers,
            "/stocks/v1/splits": self.splits,
            "/v2/aggs/ticker/": self.custom,
        })
