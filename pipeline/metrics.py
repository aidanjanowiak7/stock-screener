"""Works out every figure for one stock from its SEC facts, filing history and daily prices."""

import math
from datetime import date, timedelta

import facts as F
import sectors
from config import FINANCIAL_SECTOR, STALE_DAYS


def ok(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def div(a, b):
    return a / b if ok(a) and ok(b) and b != 0 else None


def growth(now, then):
    """Change from then to now. A negative starting point is measured by its size, so a loss
    shrinking from -1.00 to -0.50 reads +50%."""
    if not ok(now) or not ok(then) or then == 0:
        return None
    return (now - then) / abs(then)


def rnd(x, k=4):
    return round(x, k) if ok(x) else None


# --- Prices -------------------------------------------------------------------------------
def rsi(values, n=14):
    if len(values) < n + 1:
        return None
    gain = loss = 0.0
    for a, b in zip(values[:n], values[1:n + 1]):
        gain += max(b - a, 0.0)
        loss += max(a - b, 0.0)
    ag, al = gain / n, loss / n
    for a, b in zip(values[n:], values[n + 1:]):
        ag = (ag * (n - 1) + max(b - a, 0.0)) / n
        al = (al * (n - 1) + max(a - b, 0.0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def beta(closes, market, last, window=252):
    rs, rm = [], []
    for i in range(max(1, last - window + 1), last + 1):
        a, b, m0, m1 = closes[i - 1], closes[i], market[i - 1], market[i]
        if ok(a) and ok(b) and ok(m0) and ok(m1) and a > 0 and m0 > 0:
            rs.append(b / a - 1)
            rm.append(m1 / m0 - 1)
    if len(rs) < 120:
        return None
    ms, mm = sum(rs) / len(rs), sum(rm) / len(rm)
    cov = sum((x - ms) * (y - mm) for x, y in zip(rs, rm))
    var = sum((y - mm) ** 2 for y in rm)
    return cov / var if var else None


def price_stats(days, col, spy, latest_day):
    """Price, trend and trading figures from aligned daily arrays (NaN = no trade)."""
    closes, highs, vols = col
    idx = [i for i, c in enumerate(closes) if ok(c)]
    if not idx:
        return None
    last = idx[-1]
    traded = [closes[i] for i in idx]
    price = closes[last]
    prev = closes[idx[-2]] if len(idx) > 1 else None
    window = [i for i in idx if i > last - 252]
    high52 = max((highs[i] if ok(highs[i]) else closes[i]) for i in window)
    low52 = min(closes[i] for i in window)
    recent_vol = [vols[i] for i in idx[-30:] if ok(vols[i])]
    avg_vol = sum(recent_vol) / len(recent_vol) if recent_vol else None
    avg50 = sum(traded[-50:]) / 50 if len(traded) >= 50 else None
    avg200 = sum(traded[-200:]) / 200 if len(traded) >= 200 else None
    behind = sum(1 for d in days[last + 1:] if d <= latest_day)
    return {
        "priceDate": days[last],
        "price": price,
        "change": div(price, prev) - 1 if prev else None,
        "avg50": avg50,
        "avg200": avg200,
        "vs50": div(price, avg50) - 1 if avg50 else None,
        "vs200": div(price, avg200) - 1 if avg200 else None,
        "high52": high52,
        "low52": low52,
        "fromHigh": div(price, high52) - 1 if high52 else None,
        "avgVolume": avg_vol,
        "dollarVolume": avg_vol * price if avg_vol is not None else None,
        "rsi": rsi(traded[-250:]),
        "beta": beta(closes, spy, last) if spy is not None else None,
        "daysBehind": behind,
        "tradingDays": len(idx),
    }


# --- Earnings dates ------------------------------------------------------------------------
def next_report(dates, today):
    """(last report date, estimated next date) from newest-first filing dates.

    The estimate is one year after the report that came three quarters before the last one,
    since companies tend to report on about the same dates each year."""
    if not dates:
        return None, None
    last = date.fromisoformat(dates[0])
    est = None
    for x in dates[1:]:
        gap = (last - date.fromisoformat(x)).days
        if 250 <= gap <= 300:
            est = date.fromisoformat(x) + timedelta(days=364)
            break
    if est is None:
        est = last + timedelta(days=91)
    if est <= last + timedelta(days=45) or est < today:
        est = None
    return dates[0], est.isoformat() if est else None


# --- Fundamentals ----------------------------------------------------------------------------
def fundamentals(f, price, today, shares=None):
    """Valuation, balance-sheet, cash-flow and growth figures. Ratios stay decimals.

    shares overrides the filing's share count (the build passes it adjusted for later splits)."""
    q, fy, bs = f["q"], f["fy"], f.get("bs") or {}
    ends = [s[0][0] for s in (q["revenue"], q["netIncome"]) if s]
    ends += [s[0][0] for s in (fy["revenue"], fy["netIncome"]) if s]
    period_end = max(ends) if ends else None

    def current(name, offset=0):
        """Trailing-12-month total, only if the line is as recent as the newest figures."""
        series, years = q[name], fy[name]
        newest = max([s[0][0] for s in (series, years) if s], default=None)
        if not newest or not period_end or F.days(period_end, newest) > 100:
            return None
        return F.ttm(series, years, offset)

    rev, rev_prev = current("revenue"), current("revenue", 4)
    ni, ni_prev = current("netIncome"), current("netIncome", 4)
    gp, ocf, capex, dps = current("grossProfit"), current("ocf"), current("capex"), current("dps")
    s0, s4 = F.year_ago(q["revenue"])
    e0, e4 = F.year_ago(q["eps"])
    n0, n4 = F.year_ago(q["netIncome"])
    eps_y = fy["eps"]
    eps_year = None
    if len(eps_y) >= 2 and 350 <= F.days(eps_y[0][0], eps_y[1][0]) <= 380:
        eps_year = growth(eps_y[0][1], eps_y[1][1])
    sh = shares if shares is not None else (f.get("shares") or {}).get("val")
    cap = price * sh if ok(price) and ok(sh) else None
    if cap is not None and not 1e6 <= cap <= 3e13:
        cap = None  # a share count off by a factor of 1,000 or so: better no number than a wrong one

    equity = bs.get("equity")
    eq_prev = bs.get("equityPrev")
    avg_eq = (equity + eq_prev) / 2 if ok(equity) and ok(eq_prev) else equity
    debt, debt_nc = bs.get("debt"), bs.get("debtNoncur")
    cash = (bs["cash"] or 0) + (bs.get("sti") or 0) if ok(bs.get("cash")) else None
    pos_eq = ok(equity) and equity > 0
    fcf = ocf - capex if ok(ocf) and ok(capex) else None
    quick = None
    if ok(bs.get("assetsCur")) and ok(bs.get("liabCur")) and bs["liabCur"] > 0:
        quick = (bs["assetsCur"] - (bs.get("inventory") or 0)) / bs["liabCur"]

    return {
        "periodEnd": period_end,
        "balanceEnd": bs.get("end"),
        "stale": not period_end or (today - date.fromisoformat(period_end)).days > STALE_DAYS,
        "marketCap": cap,
        "shares": sh,
        "sharesSource": (f.get("shares") or {}).get("src"),
        "sharesChecked": bool((f.get("shares") or {}).get("checked")),
        "revenue": rev,
        "revenuePrev": rev_prev,
        "netIncome": ni,
        "netIncomePrev": ni_prev,
        "grossProfit": gp,
        "ps": div(cap, rev) if ok(rev) and rev > 0 else None,
        "pe": div(cap, ni) if ok(ni) and ni > 0 else None,
        "pb": div(cap, equity) if pos_eq else None,
        "netMargin": div(ni, rev) if ok(rev) and rev > 0 else None,
        "grossMargin": div(gp, rev) if ok(rev) and rev > 0 else None,
        "roe": div(ni, avg_eq) if ok(avg_eq) and avg_eq > 0 else None,
        "equity": equity,
        "debt": debt,
        "debtNoncur": debt_nc,
        "debtCur": bs.get("debtCur"),
        "ltDebtEquity": div(debt_nc, equity) if pos_eq else None,
        "debtEquity": div(debt, equity) if pos_eq else None,
        "cash": cash,
        "netCash": cash - debt if ok(cash) and ok(debt) else None,
        "cashDebt": div(cash, debt) if ok(debt) and debt > 0 else None,
        "debtFree": debt == 0,
        "quick": quick,
        "ocf": ocf,
        "capex": capex,
        "fcf": fcf,
        "pfcf": div(cap, fcf) if ok(fcf) and fcf > 0 else None,
        "salesGrowthQtr": growth(s0, s4) if ok(s4) and s4 > 0 else None,
        "epsGrowthQtr": growth(e0, e4),
        "earnGrowthQtr": growth(n0, n4),
        "epsGrowthYear": eps_year,
        "dividendYield": div(dps, price) if ok(dps) and dps > 0 else 0.0 if ok(price) else None,
    }


def revalue(rec, cap):
    """Sets a new market value on a stock's record and redoes the ratios that use it."""
    rec["marketCap"] = cap if ok(cap) else None
    cap = rec["marketCap"]
    rev, ni, eq, fcf = rec.get("revenue"), rec.get("netIncome"), rec.get("equity"), rec.get("fcf")
    rec["ps"] = div(cap, rev) if ok(rev) and rev > 0 else None
    rec["pe"] = div(cap, ni) if ok(ni) and ni > 0 else None
    rec["pb"] = div(cap, eq) if ok(eq) and eq > 0 else None
    rec["pfcf"] = div(cap, fcf) if ok(fcf) and fcf > 0 else None


def profile(meta, sec_name):
    meta = meta or {}
    sic = meta.get("sic") or ""
    sector = sectors.sector_for(sic)
    return {
        "sector": sector,
        "industry": sectors.industry_name(meta.get("sicDesc")),
        "sic": sic,
        "financial": sector == FINANCIAL_SECTOR,
        "cyclical": sectors.cyclical_for(sic, sector),
        "shell": sector == "Shell company",
        "hq": meta.get("hq") or "",
        "fyEnd": meta.get("fyEnd") or "",
        "incorporated": meta.get("inc") or "",
        "website": meta.get("website") or "",
        "foreign": bool(meta.get("foreign")),
        "name": sec_name or meta.get("name") or "",
    }
