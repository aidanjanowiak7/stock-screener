"""Turns one company's SEC "company facts" into the figures the screener needs.

Company facts are the numbers each company tags in its 10-Q and 10-K reports (XBRL). The same
period shows up in several filings, periods come as 3-month quarters, 6- and 9-month
year-to-date totals or full years, and companies use different tags for the same line. This
module sorts that out:

  * quarters: direct 3-month figures, otherwise year-to-date differences (9 months minus
    6 months, full year minus 9 months), otherwise the full year minus three known quarters;
  * full years: 350-380 day periods;
  * the latest balance sheet, and equity a year before it;
  * shares outstanding.

Everything returned is plain JSON so the nightly build can cache it.
"""

from datetime import date

# name -> (tags in order of preference, unit)
FLOW = {
    "revenue": ([
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
        "RevenuesNetOfInterestExpense",
        "InterestAndDividendIncomeOperating",
    ], "USD"),
    "netIncome": (["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"], "USD"),
    "grossProfit": (["GrossProfit"], "USD"),
    "cost": (["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices"], "USD"),
    "eps": (["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"], "USD/shares"),
    "ocf": (["NetCashProvidedByUsedInOperatingActivities",
             "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"], "USD"),
    "capex": ([
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireOilAndGasPropertyAndEquipment",
        "PaymentsToAcquireOilAndGasProperty",
    ], "USD"),
    "dps": (["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"], "USD/shares"),
    "dilutedShares": (["WeightedAverageNumberOfDilutedSharesOutstanding",
                       "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
                       "WeightedAverageNumberOfSharesOutstandingBasic"], "shares"),
}

INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash", "CashAndDueFromBanks"],
    "sti": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assetsCur": ["AssetsCurrent"],
    "liabCur": ["LiabilitiesCurrent"],
    "inventory": ["InventoryNet"],
    "ltdTotal": ["LongTermDebt"],
    "ltdNoncur": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "ltdOther": ["LongTermNotesPayable", "ConvertibleLongTermNotesPayable", "LongTermLineOfCredit",
                 "OtherLongTermDebtNoncurrent", "SeniorLongTermNotes", "SecuredLongTermDebt",
                 "UnsecuredLongTermDebt", "ConvertibleNotesPayable", "NotesPayable"],
    "ltdCur": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "debtCur": ["DebtCurrent"],
    "stBorrow": ["ShortTermBorrowings", "CommercialPaper", "NotesPayableCurrent", "LinesOfCreditCurrent"],
    "sharesOut": ["CommonStockSharesOutstanding"],
}
BS_DATE_TAGS = ["Assets", "AssetsCurrent", "LiabilitiesCurrent", "StockholdersEquity", "LiabilitiesAndStockholdersEquity"]
DEBT_GROUPS = ("ltdTotal", "ltdNoncur", "ltdOther", "ltdCur", "debtCur", "stBorrow")

AVERAGES = {"dilutedShares"}  # figures that are averages over their period, not totals

Q_MIN, Q_MAX = 80, 100          # a quarter is 80-100 days (13- and 14-week quarters included)
Y_MIN, Y_MAX = 350, 380         # a fiscal year is 350-380 days (52- and 53-week years included)


def d(s):
    return date.fromisoformat(s)


def days(a, b):
    """Days from date string b to date string a."""
    return (d(a) - d(b)).days


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _latest_filed(items, key):
    """Keeps one fact per key: the most recently filed, so restated figures win."""
    best = {}
    for f in items:
        k = key(f)
        if k is None:
            continue
        cur = best.get(k)
        if cur is None or (f.get("filed") or "") >= (cur.get("filed") or ""):
            best[k] = f
    return best


def duration_series(items):
    """Quarters {end: value} and fiscal years {end: (start, value)} from one tag's facts."""
    def key(f):
        if not (f.get("start") and f.get("end") and _num(f.get("val"))):
            return None
        return (f["start"], f["end"])

    periods = _latest_filed(items, key)
    q_cand = {}    # end -> (filed, value)
    fy = {}        # end -> (start, value)
    groups = {}    # start -> [(end, value)]: year-to-date figures that share a start date
    for (s, e), f in periods.items():
        n = days(e, s) + 1
        if Q_MIN <= n <= Q_MAX:
            filed = f.get("filed") or ""
            if e not in q_cand or filed >= q_cand[e][0]:
                q_cand[e] = (filed, f["val"])
        elif Y_MIN <= n <= Y_MAX:
            fy[e] = (s, f["val"])
        if Q_MIN <= n <= Y_MAX:
            groups.setdefault(s, []).append((e, f["val"]))
    q = {e: v for e, (_, v) in q_cand.items()}

    # Year-to-date differences: 6 months minus 3, 9 minus 6, 12 minus 9.
    for rows in groups.values():
        rows.sort()
        for (e1, v1), (e2, v2) in zip(rows, rows[1:]):
            if Q_MIN <= days(e2, e1) <= Q_MAX and e2 not in q:
                q[e2] = v2 - v1

    # A fiscal year minus its first three quarters gives the fourth.
    for e, (s, v) in fy.items():
        if e in q:
            continue
        inside = sorted(x for x in q if d(s) < d(x) < d(e))
        if len(inside) != 3:
            continue
        marks = inside + [e]
        ok = Q_MIN - 1 <= days(inside[0], s) <= Q_MAX
        ok = ok and all(Q_MIN <= days(b, a) <= Q_MAX for a, b in zip(marks, marks[1:]))
        if ok:
            q[e] = v - sum(q[x] for x in inside)
    return q, fy


def average_series(items):
    """Share counts are averages over their period, so each period keeps its own figure.

    Subtracting a 9-month average from a 12-month one gives nonsense, so there are no
    differences here: each end date gets the figure of the shortest period that ends on it."""
    def key(f):
        if not (f.get("start") and f.get("end") and _num(f.get("val"))):
            return None
        return (f["start"], f["end"])

    best = {}
    for (s, e), f in _latest_filed(items, key).items():
        n = days(e, s) + 1
        if Q_MIN <= n <= Y_MAX and (e not in best or n < best[e][0]):
            best[e] = (n, f["val"])
    return {e: v for e, (_, v) in best.items()}, {}


def pick_flow(gaap, tags, unit, average=False):
    """Merges the tags a company used for one line, preferring the earliest tag that's current.

    Returns (quarters {end: value}, years {end: value}, tag used for the newest figures)."""
    found = []
    for t in tags:
        items = gaap.get(t, {}).get("units", {}).get(unit)
        if not items:
            continue
        q, fy = average_series(items) if average else duration_series(items)
        if not q and not fy:
            continue
        found.append((t, q, fy, max(list(q) + list(fy))))
    if not found:
        return {}, {}, None
    newest = max(f[3] for f in found)
    primary = next(f for f in found if days(newest, f[3]) <= 100)
    q = dict(primary[1])
    fy = {e: v for e, (_, v) in primary[2].items()}
    for t, q2, fy2, _ in found:
        if t == primary[0]:
            continue
        for e, v in q2.items():
            q.setdefault(e, v)
        for e, (_, v) in fy2.items():
            fy.setdefault(e, v)
    return q, fy, primary[0]


def instant_series(items):
    def key(f):
        return f["end"] if f.get("end") and not f.get("start") and _num(f.get("val")) else None
    return {e: f["val"] for e, f in _latest_filed(items, key).items()}


def newest_first(series, n):
    return [[e, series[e]] for e in sorted(series, reverse=True)[:n]]


def back_to_back(qs):
    """The newest run of back-to-back quarters from a newest-first [[end, value]] list."""
    run = qs[:1]
    for prev, cur in zip(qs, qs[1:]):
        if not Q_MIN <= days(prev[0], cur[0]) <= Q_MAX:
            break
        run.append(cur)
    return run


def ttm(qs, years=None, offset=0):
    """Sum of four back-to-back quarters (offset 4 gives the 12 months before).

    Falls back to the latest fiscal year when that's the newest period and quarters are missing."""
    run = back_to_back(qs)
    if len(run) >= offset + 4:
        return sum(v for _, v in run[offset:offset + 4])
    if offset == 0 and years and (not qs or years[0][0] >= qs[0][0]):
        return years[0][1]
    return None


def year_ago(qs):
    """(latest quarter value, same quarter a year earlier) from a newest-first list."""
    if not qs:
        return None, None
    end, val = qs[0]
    for e, v in qs[1:]:
        if 350 <= days(end, e) <= 380:
            return val, v
    return val, None


def _dei_shares(items):
    """Shares on the latest cover page. Classes reported separately are added together."""
    rows = [f for f in items or [] if f.get("end") and _num(f.get("val"))]
    if not rows:
        return None, None
    end = max(f["end"] for f in rows)
    rows = [f for f in rows if f["end"] == end]
    accn = max(rows, key=lambda f: f.get("filed") or "").get("accn")
    vals = {f["val"] for f in rows if f.get("accn") == accn}
    return end, float(sum(vals))


def extract(cf):
    """The compact, cacheable summary of one company's facts."""
    facts = cf.get("facts") or {}
    gaap = facts.get("us-gaap") or {}
    dei = facts.get("dei") or {}
    out = {"name": cf.get("entityName") or "", "q": {}, "fy": {}, "tags": {}}

    for name, (tags, unit) in FLOW.items():
        q, fy, tag = pick_flow(gaap, tags, unit, average=name in AVERAGES)
        out["q"][name] = newest_first(q, 12)
        out["fy"][name] = newest_first(fy, 7)
        out["tags"][name] = tag

    # Gross profit: when the company doesn't tag it, sales minus cost of sales.
    rev_q = dict(map(tuple, out["q"]["revenue"]))
    gp_q = dict(map(tuple, out["q"]["grossProfit"]))
    cost_q = dict(map(tuple, out["q"].pop("cost")))
    rev_y = dict(map(tuple, out["fy"]["revenue"]))
    gp_y = dict(map(tuple, out["fy"]["grossProfit"]))
    cost_y = dict(map(tuple, out["fy"].pop("cost")))
    out["tags"].pop("cost", None)
    if rev_q and (not gp_q or days(max(rev_q), max(gp_q)) > 100):
        gp_q = {e: rev_q[e] - c for e, c in cost_q.items() if e in rev_q}
        gp_y = {e: rev_y[e] - c for e, c in cost_y.items() if e in rev_y}
        out["q"]["grossProfit"] = newest_first(gp_q, 12)
        out["fy"]["grossProfit"] = newest_first(gp_y, 7)

    # What currency the company reports in, if not dollars.
    out["usd"] = bool(rev_q or rev_y)
    if not out["usd"]:
        for t in FLOW["revenue"][0]:
            units = (gaap.get(t) or {}).get("units") or {}
            if units:
                out["currency"] = sorted(units)[0]
                break
    out["ifrs"] = bool(facts.get("ifrs-full")) and not gaap

    # When the newest figures were filed and what period they cover.
    filed, form = "", ""
    for t in [out["tags"].get("revenue"), out["tags"].get("netIncome")]:
        for f in ((gaap.get(t) or {}).get("units") or {}).get("USD", []) if t else []:
            if (f.get("filed") or "") > filed:
                filed, form = f.get("filed") or "", f.get("form") or ""
    out["lastFiled"], out["lastForm"] = filed or None, form or None

    out["bs"] = balance_sheet(gaap)
    out["shares"] = shares(gaap, dei, out)
    pf = [f for f in ((dei.get("EntityPublicFloat") or {}).get("units") or {}).get("USD", [])
          if f.get("end") and _num(f.get("val"))]
    if pf:
        newest = max(pf, key=lambda f: (f["end"], f.get("filed") or ""))
        out["float"] = {"end": newest["end"], "val": float(newest["val"])}
    return out


def balance_sheet(gaap):
    inst = {}
    for group, tags in INSTANT.items():
        inst[group] = [(t, instant_series(gaap[t]["units"]["USD"]))
                       for t in tags if (gaap.get(t) or {}).get("units", {}).get("USD")]
    dates = []
    for t in BS_DATE_TAGS:
        items = (gaap.get(t) or {}).get("units", {}).get("USD")
        if items:
            s = instant_series(items)
            if s:
                dates.append(max(s))
    if not dates:
        return None
    end = max(dates)

    def fresh(group, add=False):
        """The value at the balance-sheet date from the first tag that has one (or all of them)."""
        vals = [s[end] for _, s in inst[group] if end in s]
        if not vals:
            return None
        return float(sum(vals) if add else vals[0])

    def year_before(group):
        for _, s in inst[group]:
            for e in s:
                if 350 <= days(end, e) <= 380:
                    return float(s[e])
        return None

    total_lt = fresh("ltdTotal")
    lt_cur = fresh("ltdCur")
    lt_nc = fresh("ltdNoncur")
    if lt_nc is None and total_lt is not None:
        lt_nc = max(0.0, total_lt - (lt_cur or 0.0))
    if lt_nc is None:
        lt_nc = fresh("ltdOther")
    debt_cur = fresh("debtCur")
    if debt_cur is None:
        st = fresh("stBorrow")
        debt_cur = None if lt_cur is None and st is None else (lt_cur or 0.0) + (st or 0.0)

    debt_known = True
    if lt_nc is None and debt_cur is None:
        # No debt line on the latest balance sheet. If there was debt within the past year, the
        # company probably moved it to a tag this reader doesn't know, so call it unknown.
        had = any(v > 0 and 0 < days(end, e) <= 400
                  for g in DEBT_GROUPS for _, s in inst[g] for e, v in s.items())
        debt_known = not had

    cash = fresh("cash")
    sti = fresh("sti")
    return {
        "end": end,
        "cash": cash,
        "sti": sti,
        "equity": fresh("equity"),
        "equityPrev": year_before("equity"),
        "assetsCur": fresh("assetsCur"),
        "liabCur": fresh("liabCur"),
        "inventory": fresh("inventory"),
        "debtNoncur": (lt_nc or 0.0) if debt_known else None,
        "debtCur": (debt_cur or 0.0) if debt_known else None,
        "debt": (lt_nc or 0.0) + (debt_cur or 0.0) if debt_known else None,
        "sharesOut": fresh("sharesOut"),
    }


EPS_TAGS = ("EarningsPerShareBasic", "EarningsPerShareBasicAndDiluted", "EarningsPerShareDiluted")
COMMON_NI_TAG = "NetIncomeLossAvailableToCommonStockholdersBasic"
STALE_SHARES_DAYS = 450   # a share count older than this (vs the newest figures) is out of date


def implied_shares(gaap, ni_tag):
    """Shares implied by earnings: net income divided by earnings per share.

    Uses the newest period that reports both, the longest one when several end together (EPS is
    rounded to cents). It checks the scale of the share count: filings now and then tag shares
    in thousands, or with three zeros too many. Returns (shares, period end) or (None, None)."""
    ni = {}
    # EPS divides the income available to common stockholders (after preferred dividends), so use
    # that figure for a period when it's tagged, and net income otherwise.
    for tag in (COMMON_NI_TAG, ni_tag):
        seen = {}
        for f in ((gaap.get(tag) or {}).get("units") or {}).get("USD", []) if tag else []:
            if f.get("start") and f.get("end") and _num(f.get("val")) and f["val"]:
                key = (f["start"], f["end"])
                if key not in seen or (f.get("filed") or "") >= seen[key][1]:
                    seen[key] = (f["val"], f.get("filed") or "")
        for key, v in seen.items():
            ni.setdefault(key, v)
    best = None
    for tag in EPS_TAGS:
        for f in ((gaap.get(tag) or {}).get("units") or {}).get("USD/shares", []):
            key = (f.get("start"), f.get("end"))
            e = f.get("val")
            if key not in ni or not _num(e) or abs(e) < 0.05:
                continue
            n = ni[key][0]
            if (n > 0) != (e > 0):
                continue
            cand = (key[1], days(key[1], key[0]), abs(n / e))
            if best is None or cand[:2] > best[:2]:
                best = cand
    return (best[2], best[0]) if best else (None, None)


def shares(gaap, dei, out):
    """Shares outstanding, checked against the count that earnings per share imply.

    Prefers the cover-page count (shares outstanding a few weeks before the filing), then the
    diluted average (it covers every share class when the cover page lists only one), then the
    balance sheet. Counts more than about 15 months older than the newest figures are ignored:
    some companies stopped tagging them years ago. When net income and EPS are reported, a
    count has to agree with them; one that is 1,000 times off is rescaled."""
    cover_end, cover = _dei_shares(((dei.get("EntityCommonStockSharesOutstanding") or {}).get("units") or {}).get("shares"))
    dq, dfy = out["q"]["dilutedShares"], out["fy"]["dilutedShares"]
    dil_end, dil = (dq[0] if dq else dfy[0]) if (dq or dfy) else (None, None)
    bs = out["bs"] or {}
    ends = [out["q"][k][0][0] for k in ("revenue", "netIncome") if out["q"].get(k)] + ([bs["end"]] if bs.get("end") else [])
    latest = max(ends) if ends else None
    filed = out.get("lastFiled") or latest

    def fresh(end, limit=STALE_SHARES_DAYS):
        return bool(end) and (latest is None or days(end, latest) >= -limit)

    cands = []
    if cover and cover > 0 and fresh(cover_end, 200):
        cands.append((cover, "cover", cover_end))
    if dil and dil > 0 and fresh(dil_end):
        cands.append((float(dil), "diluted", filed))
    if bs.get("sharesOut") and fresh(bs.get("end")):
        cands.append((float(bs["sharesOut"]), "balance", filed))

    implied, implied_end = implied_shares(gaap, out["tags"].get("netIncome"))
    if implied and fresh(implied_end):
        for lo, hi in ((0.8, 1.25), (0.5, 2.0)):
            for v, src, end in cands:
                if lo <= v / implied <= hi:
                    return {"val": v, "src": src, "end": end, "checked": True}
            for v, src, end in cands:
                for k in (1000.0, 0.001):
                    if lo <= v * k / implied <= hi:
                        return {"val": v * k, "src": src + "-rescaled", "end": end, "checked": True, "alt": v}
        if not cands:
            return {"val": implied, "src": "earnings", "end": implied_end, "checked": False}

    # Nothing agrees with EPS, or no EPS to check against. The cover page, unless it is well below
    # the diluted average (then it probably lists one class of several). A cover count well above
    # the average is still the current one: shares were issued since, or the average is mis-tagged.
    by = {src: (v, end) for v, src, end in cands}
    if "cover" in by and ("diluted" not in by or by["cover"][0] / by["diluted"][0] >= 0.8):
        return {"val": by["cover"][0], "src": "cover", "end": by["cover"][1], "checked": False}
    for src in ("diluted", "balance", "cover"):
        if src in by:
            return {"val": by[src][0], "src": src, "end": by[src][1], "checked": False}
    return None
