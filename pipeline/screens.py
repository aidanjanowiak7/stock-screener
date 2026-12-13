"""The screens: who passes, the shortlists and the counts at the top of the page."""

from datetime import date

from config import (EIGHT, FINVIZ, GROWTH, MIN_AVG_VOLUME, MIN_MARKET_CAP, QUALITY,
                    SMALL_CAP_LIMIT, VALUE)
from metrics import ok


def lt(x, limit):
    return ok(x) and x < limit


def gt(x, limit):
    return ok(x) and x > limit


NO_VALUE = "There isn't enough SEC data to work out its market value."


def why_not_listed(r):
    """Why a stock is left out of every screen, or None if it's eligible."""
    if r.get("shell"):
        return "It's a blank-check company (a SPAC) with no business yet."
    if r.get("ifrs") or (r.get("foreign") and not ok(r.get("revenue"))):
        return "It's a foreign company that files yearly 20-F reports, which this site doesn't read yet."
    if r.get("noFacts"):
        return "The SEC has no financial data for it in the format this site reads."
    if not r.get("usd", True):
        return "It reports its results in a currency other than dollars."
    if not ok(r.get("marketCap")):
        return NO_VALUE
    if r["marketCap"] < MIN_MARKET_CAP:
        return "Its market value is under $300M, the screens' floor."
    if not gt(r.get("avgVolume"), MIN_AVG_VOLUME):
        return "It trades fewer than 200,000 shares a day, the screens' floor."
    if r.get("stale"):
        return "Its latest quarterly results are more than 200 days old."
    if r.get("daysBehind", 0) > 5:
        return "It hasn't traded for more than a week."
    return None


def finviz(r):
    eq_ok = gt(r.get("equity"), 0)
    lde = r.get("ltDebtEquity")
    return (lt(r.get("ps"), FINVIZ["ps_max"]) and eq_ok and ok(lde) and 0 <= lde < FINVIZ["ltde_max"]
            and gt(r.get("netMargin"), 0) and lt(r.get("pb"), FINVIZ["pb_max"]))


def debt_ok(r, limit):
    de, lde = r.get("debtEquity"), r.get("ltDebtEquity")
    return gt(r.get("equity"), 0) and ok(de) and 0 <= de < limit and ok(lde) and lde < limit


def value(r):
    pe = r.get("pe")
    return (ok(pe) and 0 < pe < VALUE["pe_max"] and gt(r.get("pb"), 0) and lt(r.get("pb"), VALUE["pb_max"])
            and debt_ok(r, VALUE["de_max"]) and gt(r.get("quick"), VALUE["quick_min"]))


def quality(r):
    return (gt(r.get("roe"), QUALITY["roe_min"]) and gt(r.get("netMargin"), QUALITY["margin_min"])
            and gt(r.get("epsGrowthYear"), QUALITY["eps_year_min"]) and debt_ok(r, QUALITY["de_max"]))


def growth(r):
    return (gt(r.get("epsGrowthYear"), GROWTH["eps_year_min"]) and gt(r.get("epsGrowthQtr"), GROWTH["eps_qtr_min"])
            and gt(r.get("salesGrowthQtr"), GROWTH["sales_qtr_min"]) and gt(r.get("roe"), GROWTH["roe_min"]))


def grows(r):
    return gt(r.get("salesGrowthQtr"), EIGHT["sales_qtr_min"]) and gt(r.get("epsGrowthYear"), EIGHT["eps_year_min"])


def trend_label(vs200, vs50):
    if not ok(vs200) or not ok(vs50):
        return "Trend unclear"
    if vs200 > 0:
        return "Uptrend" if vs50 > 0 else "Pullback in an uptrend"
    return "Bouncing, still under its 200-day" if vs50 > 0 else "Downtrend"


def cap_text(x):
    if not ok(x):
        return ""
    if x >= 1e12:
        return f"${x / 1e12:.2f}T"
    if x >= 1e9:
        return f"${x / 1e9:.1f}B"
    return f"${round(x / 1e6)}M"


def card(r, today):
    def pct(x, k=0):
        return round(x * 100, k) if ok(x) else None

    def num(x, k):
        return round(x, k) if ok(x) else None

    nm = r.get("netMargin")
    nxt = r.get("nextReport")
    chart_ok = gt(r.get("vs200"), 0)
    return {
        "ticker": r["ticker"], "name": r["name"], "sector": r.get("sector") or "", "industry": r.get("industry") or "",
        "price": num(r.get("price"), 2), "change": pct(r.get("change"), 1), "priceDate": r.get("priceDate"),
        "marketCap": num(r.get("marketCap"), 0), "cap": cap_text(r.get("marketCap")),
        "pe": num(r.get("pe"), 1), "pb": num(r.get("pb"), 2), "ps": num(r.get("ps"), 2),
        "psMargin": num(r["ps"] / nm, 1) if ok(r.get("ps")) and ok(nm) and nm > 0 else None,
        "debtEquity": num(r.get("debtEquity"), 2), "ltDebtEquity": num(r.get("ltDebtEquity"), 2),
        "quick": num(r.get("quick"), 1), "roe": pct(r.get("roe")), "netMargin": pct(nm, 1),
        "epsYear": pct(r.get("epsGrowthYear")), "epsQtr": pct(r.get("epsGrowthQtr")),
        "salesQtr": pct(r.get("salesGrowthQtr")),
        "vs200": pct(r.get("vs200")), "vs50": pct(r.get("vs50")), "fromHigh": pct(r.get("fromHigh")),
        "rsi": num(r.get("rsi"), 0),
        "earnings": nxt, "earningsIn": (date.fromisoformat(nxt) - today).days if nxt else None,
        "trend": trend_label(r.get("vs200"), r.get("vs50")),
        "grows": "yes" if grows(r) else "no",
        "chartOk": 1 if chart_ok else 0, "chart": "Chart OK" if chart_ok else "Under 200-day",
        "cyclical": "yes" if r.get("cyclical") else "no",
    }


def run(records):
    """records: {ticker: record}. Returns (lists, counts, membership by ticker)."""
    pools = {"finviz": [], "value": [], "quality": [], "growth": [], "eight": []}
    member = {}
    for t, r in records.items():
        if why_not_listed(r):
            continue
        hit = []
        if finviz(r):
            hit.append("finviz")
            if ok(r.get("marketCap")) and r["marketCap"] < SMALL_CAP_LIMIT and grows(r):
                hit.append("eight")
        for name, test in (("value", value), ("quality", quality), ("growth", growth)):
            if test(r):
                hit.append(name)
        for h in hit:
            pools[h].append(t)
        if hit:
            member[t] = hit
    overlap = []
    for t, hit in member.items():
        three = [n.capitalize() for n in ("value", "quality", "growth") if n in hit]
        if len(three) >= 2:
            overlap.append([t, " + ".join(three), len(three)])
            member[t] = hit + ["overlap"]
    lists = {k: sorted(v) for k, v in pools.items()}
    lists["overlap"] = sorted(overlap)
    small = [t for t in lists["finviz"] if records[t]["marketCap"] < SMALL_CAP_LIMIT]
    counts = {
        "value": len(lists["value"]), "quality": len(lists["quality"]), "growth": len(lists["growth"]),
        "multi": len(overlap), "finviz": len(lists["finviz"]), "finvizSmall": len(small),
        "small": len(lists["eight"]), "smallChart": sum(1 for t in lists["eight"] if gt(records[t].get("vs200"), 0)),
    }
    return lists, counts, member


def market_check(spy_stats):
    if not spy_stats:
        return None
    fh = spy_stats.get("fromHigh")
    v200 = spy_stats.get("vs200")
    from_high = round(fh * 100, 1) if ok(fh) else None
    return {
        "date": spy_stats["priceDate"],
        "close": round(spy_stats["price"], 2),
        "high52": round(spy_stats["high52"], 2),
        "fromHigh": from_high,
        "vs200": round(v200 * 100, 1) if ok(v200) else None,
        "mode": "normal" if from_high is None else "crash" if from_high <= -20 else "correction" if from_high <= -10 else "normal",
    }
