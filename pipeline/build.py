#!/usr/bin/env python3
"""The nightly build: download the day's data, run the screens and write the website.

    python3 pipeline/build.py --store store --site site --out _site

Needs two settings (GitHub repository secrets, passed in as environment variables):
    SEC_USER_AGENT    a name and contact email, e.g. "Stock Screener you@example.com"
    MASSIVE_API_KEY   a free API key from massive.com
"""

import argparse
import gzip
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config as C  # noqa: E402
import metrics as M  # noqa: E402
import prices as P  # noqa: E402
import screens as S  # noqa: E402
import sec  # noqa: E402
from net import Net, NetError, log  # noqa: E402

TICKER_OK = re.compile(r"^[A-Z][A-Z0-9.]{0,9}$")
# Securities Massive sometimes files under common stock that aren't: preferred shares, notes, units.
# Words in Massive's name that mark a listing as something other than the company's common equity:
# preferreds and their depositary shares, notes, warrants, rights, SPAC units. They follow the
# issuer's own name, so a match at the very start (Preferred Bank, Unit Corporation) is the
# company's name. A partnership's "common units", "class A units" or "depositary units" are its
# common equity.
NOT_COMMON = re.compile(
    r"\b(preferred|(?<!american )deposit[ao]ry shares?|capital securities|warrants?|rights?|notes?|debentures?|"
    r"convertible|subordinated|(?<!common )(?<!partnership )(?<!partner )(?<!depositary )(?<!class [a-z] )units?)\b", re.I)
NAME_TAIL = re.compile(r",?\s+(class [a-z]\s+)?(common stock|common shares|ordinary shares|common units|depositary units|units)"
                       r"(\s+representing\s+limited\s+partner(?:ship)?s?\s+interests?)?(\s+class [a-z])?$", re.I)
CHART_DAYS = 452          # 252 days shown plus 200 to start the 200-day average
SPLIT_SUFFIXES = ("W", "WS", "U", "R", "RT")


def save_gz(path, obj):
    with gzip.open(path + ".tmp", "wt", compresslevel=6) as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def load_gz(path):
    try:
        with gzip.open(path, "rt") as f:
            return json.load(f)
    except (OSError, ValueError, EOFError):
        return None


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"), allow_nan=False)


def nice_name(name):
    """Turns SEC capitals (NVIDIA CORP) into Nvidia Corp when no better name is known."""
    if not name or not name.isupper():
        return name or ""
    keep = {"LLC", "LP", "PLC", "NV", "SA", "AG", "SE", "II", "III", "IV", "REIT", "USA", "US", "AI"}
    return " ".join(w if w in keep else w.capitalize() for w in name.split())


def tidy_name(name):
    """'Sandisk Corporation Common Stock' -> 'Sandisk Corporation'; keeps a share class."""
    m = NAME_TAIL.search(name or "")
    if not m:
        return name or ""
    cls = (m.group(1) or m.group(4) or "").strip()
    return (name[:m.start()] + (f" {cls.title()}" if cls else "")).strip()


def one_value_per_company(records, facts):
    """Puts every share class of a company on the same market value, and drops values that
    can't be right.

    Share counts in filings can be in a different class's units (Berkshire counts Class A
    equivalents, so Class B's price times that count is off 1,500 times). The SEC's public
    float, the market value of shares outsiders held a few months back, catches that: a market
    value under 5% of it, or over 100 times it, comes from a share-count error, not a crash or a
    rally, unless daily turnover says the float is the bad figure."""
    by_cik = {}
    for t, r in records.items():
        by_cik.setdefault(r["cik"], []).append(t)
    changes = []
    for cik, ts in by_cik.items():
        fl = (facts.get(cik) or {}).get("float") if facts else None
        flv = fl["val"] if fl and fl.get("val", 0) > 0 else None

        def plausible(t):
            r = records[t]
            cap = r.get("marketCap")
            if not M.ok(cap) or cap <= 0:
                return False
            dv = r.get("dollarVolume")
            turn = dv / cap if M.ok(dv) and dv > 0 else None
            if turn is not None and turn > 1.0:      # the whole company changing hands every day
                return False
            if flv is None or 0.05 * flv <= cap <= 100 * flv:
                return True
            if len(ts) == 1 and r.get("sharesChecked"):
                return True
            # Far from the float: the share count or the float is off (filings tag both 1,000
            # times off now and then). The share of the company that trades each day tells which:
            # a value far too small would show huge turnover, one far too big almost none.
            if turn is None:
                return False
            return turn <= 0.2 if cap < 0.05 * flv else turn >= 1e-4

        good = [t for t in ts if plausible(t)]
        if good:
            anchor = max(good, key=lambda t: records[t].get("dollarVolume") or 0)
            cap = records[anchor]["marketCap"]
        else:
            cap = None
        for t in ts:
            old = records[t].get("marketCap")
            if old != cap:
                changes.append((t, old, cap))
                M.revalue(records[t], cap)
    return changes


def pick_count(sh, factor, price, dv):
    """The share count to use: the filing's, brought up to date for later splits.

    A count rescaled by 1,000 to agree with EPS keeps the reported figure as an alternative: if
    the rescaled one would mean an impossible turnover (the company changing hands every day, or
    almost never trading), net income or EPS was the mis-tagged figure instead."""
    if not sh or not sh.get("val"):
        return None, None, False
    count, src, checked = sh["val"] * factor, sh.get("src"), bool(sh.get("checked"))
    if sh.get("alt") and M.ok(price) and price > 0 and M.ok(dv) and dv > 0:
        turn = dv / (count * price)
        if turn > 1.0 or turn < 1e-5:
            return sh["alt"] * factor, (src or "").replace("-rescaled", ""), False
    return count, src, checked


def fill_from_massive(net, store, today, records, deadline):
    """Market values from Massive's share counts for stocks whose filings give none."""
    need = sorted((t for t, r in records.items() if S.why_not_listed(r) == S.NO_VALUE and M.ok(r.get("price"))),
                  key=lambda t: -(records[t].get("dollarVolume") or 0))
    if not need:
        return
    got, calls = P.massive_shares(net, store, today, need, C.MASSIVE_SHARES_PER_RUN, deadline, C.MASSIVE_SHARES_DAYS)
    filled = 0
    for t, n in got.items():
        r = records[t]
        cap, dv = n * r["price"], r.get("dollarVolume")
        if M.ok(cap) and cap > 0 and (not M.ok(dv) or 1e-5 <= dv / cap <= 1.0):
            M.revalue(r, cap)
            r["shares"], r["sharesSource"], r["sharesChecked"] = n, "massive", False
            filled += 1
    log(f"Share counts from Massive for stocks whose filings give none: {filled} of {len(need)} "
        f"({calls} lookups this run, the rest on later nights)")


def change_size(change):
    _, old, new = change
    return abs(math.log(new / old)) if M.ok(old) and M.ok(new) and old > 0 and new > 0 else 99.0


def log_checks(records, changes):
    """A few lines in each night's log to sanity-check market values against a broker."""
    log(f"Market values reconciled across share classes or dropped as implausible: {len(changes)}")
    for t, old, new in sorted(changes, key=change_size, reverse=True)[:12]:
        log(f"  {t}: {S.cap_text(old) or 'none'} -> {S.cap_text(new) or 'dropped'}")
    split = sorted((t, r["splitFactor"]) for t, r in records.items() if r.get("splitFactor", 1) != 1)
    if split:
        log("Share counts brought up to date for splits after the last filing: "
            + ", ".join(f"{t} x{f:g}" for t, f in split))
    seen, top = set(), []
    for t, r in sorted(records.items(), key=lambda kv: kv[1].get("marketCap") or 0, reverse=True):
        if len(top) == 15 or not r.get("marketCap"):
            break
        if r["cik"] not in seen:
            seen.add(r["cik"])
            top.append(f"{t} {S.cap_text(r['marketCap'])}")
    log("Largest market values: " + ", ".join(top))
    log("Spot check (compare with a broker app):")
    for t in C.SPOT_CHECK:
        r = records.get(t)
        if not r:
            log(f"  {t}: not in tonight's data")
            continue
        price, cap = r.get("price"), r.get("marketCap")
        shares = f"{cap / price / 1e6:,.0f}M shares" if M.ok(cap) and M.ok(price) and price > 0 else "shares unknown"
        ps = f"P/S {r['ps']:.2f}" if M.ok(r.get("ps")) else "P/S none"
        log(f"  {t}: ${price:,.2f}, {shares}, market value {S.cap_text(cap) or 'none'}, {ps}")


def clean(x, k=4):
    """Rounds floats and turns NaN/inf into None so the JSON stays valid."""
    if isinstance(x, float):
        return round(x, k) if M.ok(x) else None
    if isinstance(x, dict):
        return {key: clean(v, k) for key, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v, k) for v in x]
    return x


# ---------------------------------------------------------------------------------------------
def not_common(name):
    """True when Massive's name describes a preferred, note, warrant, right or unit, not common stock."""
    return any(m.start() > 0 for m in NOT_COMMON.finditer(name or ""))


def pick_universe(rows, cs):
    """US-listed common stocks: SEC tickers that Massive lists as common stock (type CS).
    Also returns the listings left out because Massive's name says they aren't common stock."""
    left_out = {}
    by_cik = {}
    for r in rows:
        by_cik.setdefault(r["cik"], []).append(r["ticker"])
    out = {}
    for r in rows:
        t = r["ticker"]
        if not TICKER_OK.match(t) or r["exchange"].upper() == "OTC":
            continue
        if cs is not None:
            if t not in cs:
                continue
            if not_common(cs[t][1]):
                left_out[t] = cs[t][1]
                continue
        else:
            # Without Massive's list, drop the obvious warrants, units and rights of the same company.
            sib = [s for s in by_cik[r["cik"]] if s != t]
            if any(t.startswith(s) and t[len(s):].lstrip(".") in SPLIT_SUFFIXES for s in sib):
                continue
        out.setdefault(t, r)
    return out, left_out


def sec_bulk(net, store_root, ciks, today, warnings):
    """Company facts and filing histories from the SEC's bulk files, or the last good copy."""
    facts_cache = os.path.join(store_root, "sec_facts.json.gz")
    meta_cache = os.path.join(store_root, "sec_meta.json.gz")
    tmp = tempfile.mkdtemp(prefix="sec-")
    facts = meta = None
    as_of = None
    try:
        path = os.path.join(tmp, "companyfacts.zip")
        log("Downloading SEC company facts")
        modified = net.sec_download(C.SEC_FACTS_ZIP, path)
        log(f"  {os.path.getsize(path) / 1e6:.0f} MB, published {modified or 'unknown'}")
        facts = sec.read_facts(path, ciks)
        os.remove(path)
        save_gz(facts_cache, {"date": today.isoformat(), "published": modified, "data": facts})
        as_of = modified
    except Exception as e:  # a damaged download or a crashed reader: fall back to the last good copy
        warnings.append(f"SEC company facts: {e}")
        log(f"SEC company facts failed: {e}")
    try:
        path = os.path.join(tmp, "submissions.zip")
        log("Downloading SEC filing histories")
        net.sec_download(C.SEC_SUBMISSIONS_ZIP, path)
        log(f"  {os.path.getsize(path) / 1e6:.0f} MB")
        meta = sec.read_submissions(path, ciks, today)
        os.remove(path)
        save_gz(meta_cache, {"date": today.isoformat(), "data": meta})
    except Exception as e:  # same: fall back to the last good copy
        warnings.append(f"SEC filing histories: {e}")
        log(f"SEC filing histories failed: {e}")
    shutil.rmtree(tmp, ignore_errors=True)

    def fallback(cache, what):
        saved = load_gz(cache)
        if not saved:
            return None, None
        age = (today - date.fromisoformat(saved["date"])).days
        if age > C.SEC_FALLBACK_MAX_AGE_DAYS:
            warnings.append(f"Saved {what} are {age} days old: too old to use")
            return None, None
        warnings.append(f"Using saved {what} from {saved['date']}")
        return {int(k): v for k, v in saved["data"].items()}, saved.get("published")

    if facts is None:
        facts, as_of = fallback(facts_cache, "company facts")
    if meta is None:
        meta, _ = fallback(meta_cache, "filing histories")
    return facts, meta or {}, as_of


# ---------------------------------------------------------------------------------------------
def stock_page(t, r, member, days, col, today):
    """Everything one stock's page needs."""
    f = r["_facts"]

    def table(kind, n):
        src = f[kind] if f else {}
        rows = {}
        for key in ("revenue", "grossProfit", "netIncome", "eps"):
            for end, v in src.get(key, []):
                rows.setdefault(end, {"end": end})[key] = v
        return [rows[e] for e in sorted(rows, reverse=True)[:n]]

    # Lined up with screener.json's "days" (the same last CHART_DAYS trading days).
    closes = list(col[0][-CHART_DAYS:]) if col else [None] * len(days[-CHART_DAYS:])
    meta = r["_meta"] or {}
    f4 = meta.get("form4") or []
    keep = ("price", "change", "priceDate", "avg50", "avg200", "vs50", "vs200", "high52", "low52", "fromHigh",
            "avgVolume", "dollarVolume", "rsi", "beta", "marketCap", "shares", "sharesSource", "revenue",
            "revenuePrev", "netIncome", "netIncomePrev", "grossProfit", "ps", "pe", "pb", "netMargin",
            "grossMargin", "roe", "equity", "debt", "debtNoncur", "debtCur", "ltDebtEquity", "debtEquity", "cash",
            "netCash", "cashDebt", "debtFree", "quick", "ocf", "capex", "fcf", "pfcf", "salesGrowthQtr",
            "epsGrowthQtr", "earnGrowthQtr", "epsGrowthYear", "dividendYield", "periodEnd", "balanceEnd", "stale")
    return clean({
        "ticker": t,
        "name": r["name"],
        "cik": r["cik"],
        "exchange": r.get("exchange") or "",
        "profile": {k: r.get(k) for k in ("sector", "industry", "sic", "financial", "cyclical", "hq", "fyEnd",
                                           "incorporated", "website", "foreign")},
        "m": {k: r.get(k) for k in keep},
        "quarters": table("q", 12),
        "years": table("fy", 6),
        "closes": [round(c, 4 if c < 1 else 2) if M.ok(c) else None for c in closes],
        "form4": {"count": len(f4), "latest": f4[0] if f4 else None, "days": len(set(f4))},
        "earnings": {"last": r.get("lastReport"), "next": r.get("nextReport"), "basis": r.get("reportBasis")},
        "filings": {"k10": meta.get("k10"), "q10": meta.get("q10")},
        "lists": member.get(t, []),
        "notListed": S.why_not_listed(r),
        "usd": r.get("usd", True),
        "noFacts": f is None,
    })


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default="store", help="folder kept between runs (price history)")
    ap.add_argument("--site", default="site", help="the website's own files")
    ap.add_argument("--out", default="_site", help="where to write the finished site")
    ap.add_argument("--minutes", type=float, default=100, help="time allowed for price downloads")
    ap.add_argument("--today", help="pretend today is this date (YYYY-MM-DD); for tests")
    ap.add_argument("--offline", help="Python file that defines OFFLINE_NET; for tests")
    ap.add_argument("--min-stocks", type=int, default=C.MIN_STOCKS_TO_PUBLISH)
    args = ap.parse_args()
    started = time.monotonic()
    warnings = []

    if args.offline:
        scope = {"__file__": os.path.abspath(args.offline), "__name__": "offline_net"}
        with open(args.offline) as fh:
            exec(compile(fh.read(), args.offline, "exec"), scope)
        net = scope["OFFLINE_NET"]
    else:
        net = Net(sec_user_agent=os.environ.get("SEC_USER_AGENT", "").strip(),
                  massive_key=os.environ.get("MASSIVE_API_KEY", "").strip(),
                  calls_per_minute=int(os.environ.get("MASSIVE_CALLS_PER_MINUTE") or C.CALLS_PER_MINUTE))
        missing = [n for n, v in (("SEC_USER_AGENT", net.sec_user_agent), ("MASSIVE_API_KEY", net.massive_key)) if not v]
        if missing:
            print(f"::error::Missing repository secret(s): {', '.join(missing)}. See the README's setup steps.")
            return 2
        if "@" not in net.sec_user_agent:
            print("::error::SEC_USER_AGENT needs a contact email, e.g. 'Stock Screener you@example.com'.")
            return 2
    today = date.fromisoformat(args.today) if args.today else P.et_today()
    os.makedirs(args.store, exist_ok=True)
    store = P.Store(args.store)
    log(f"Build for {today}")

    # 1. Which tickers are US-listed common stocks, and which company (CIK) each belongs to.
    tick_cache = os.path.join(args.store, "sec_tickers.json.gz")
    try:
        rows = sec.ticker_map(net)
        save_gz(tick_cache, rows)
    except (NetError, ValueError, KeyError) as e:
        warnings.append(f"SEC ticker list: {e}")
        rows = load_gz(tick_cache)
        if not rows:
            print(f"::error::Couldn't get the SEC ticker list: {e}")
            return 1
    cs = P.common_stocks(net, store, today)
    if cs is None:
        warnings.append("Massive's common-stock list wasn't available; used a simpler filter")
    universe, left_out = pick_universe(rows, cs)
    log(f"Universe: {len(universe)} US-listed common stocks")
    if left_out:
        log(f"Left out {len(left_out)} listings whose name says they aren't common stock:")
        for t in sorted(left_out):
            log(f"  {t}: {left_out[t][:100]}")

    # 2. Prices.
    deadline = started + args.minutes * 60
    P.update(net, store, today, deadline)
    splits = P.recent_splits(net, store, today)
    P.adjust_splits(net, store, today, set(universe) | {"SPY"}, splits)
    latest = P.latest_day(store)
    if not latest:
        print("::error::No price data yet. Check MASSIVE_API_KEY and the Massive status page.")
        return 1
    log(f"Latest prices: {latest} (Massive calls tonight: {net.massive_calls})")

    # 3. SEC company facts and filing histories.
    ciks = sorted({r["cik"] for r in universe.values()})
    facts, meta, sec_as_of = sec_bulk(net, args.store, ciks, today, warnings)
    if facts is None:
        print("::error::No SEC company facts (download failed and no recent saved copy).")
        store.save_state()
        return 1

    # 4. One record per stock.
    days, cols = P.load_history(store, list(universe) + ["SPY"])
    spy_col = cols.get("SPY")
    spy = spy_col[0] if spy_col else None
    spy_stats = M.price_stats(days, spy_col, None, latest) if spy_col else None
    records = {}
    errors = 0
    for t, row in universe.items():
        pstats = M.price_stats(days, cols[t], spy, latest)
        if not pstats:
            continue
        f = facts.get(row["cik"])
        if f and f.get("error"):
            errors += 1
            f = None
        m = meta.get(row["cik"]) or {}
        if m.get("error"):
            m = {}
        prof = M.profile(m, row["name"])
        name = tidy_name((cs or {}).get(t, [None, ""])[1]) if cs else ""
        rec = {"ticker": t, "cik": row["cik"], "exchange": row["exchange"], **prof, **pstats,
               "name": name or nice_name(prof["name"] or row["name"]), "_facts": f, "_meta": m}
        if f:
            # Filings made before a split count the old shares: bring them up to date.
            sh = f.get("shares") or {}
            factor = P.split_factor(splits, t, sh.get("end"))
            count, src, checked = pick_count(sh, factor, pstats["price"], pstats.get("dollarVolume"))
            rec.update(M.fundamentals(f, pstats["price"], today, shares=count))
            rec["sharesSource"], rec["sharesChecked"] = src, checked
            rec["splitFactor"] = factor
            rec["usd"] = f.get("usd", True)
            rec["ifrs"] = f.get("ifrs", False)
        else:
            rec.update({"stale": True, "usd": True, "marketCap": None, "noFacts": True})
        basis = "release" if len(m.get("earnings") or []) >= 3 else "report"
        last, nxt = M.next_report(m.get("earnings") if basis == "release" else m.get("reports"), today)
        rec.update({"lastReport": last, "nextReport": nxt, "reportBasis": basis})
        records[t] = rec
    log(f"Records: {len(records)} stocks with prices ({errors} unreadable fact files)")
    changes = one_value_per_company(records, facts)
    fill_from_massive(net, store, today, records, deadline)
    log_checks(records, changes)

    # 5. Screens.
    lists, counts, member = S.run(records)
    log("Screens: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    listed = set(member)
    rows_out = {t: S.card(records[t], today) for t in sorted(listed)}

    # 6. Write the site.
    if os.path.exists(args.out):
        shutil.rmtree(args.out)
    shutil.copytree(args.site, args.out)
    data_dir = os.path.join(args.out, "data")
    os.makedirs(os.path.join(data_dir, "s"), exist_ok=True)
    pages = 0
    index = []
    for t, r in records.items():
        write_json(os.path.join(data_dir, "s", f"{t}.json"), stock_page(t, r, member, days, cols[t], today))
        index.append([t, r["name"], round(r["marketCap"]) if M.ok(r.get("marketCap")) else 0])
        pages += 1
    index.sort(key=lambda x: -x[2])
    write_json(os.path.join(data_dir, "tickers.json"), index)
    built = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    write_json(os.path.join(data_dir, "screener.json"), clean({
        "built": built,
        "priceDate": latest,
        "secPublished": sec_as_of,
        "market": S.market_check(spy_stats),
        "counts": counts,
        "days": days[-CHART_DAYS:],
        "rows": rows_out,
        "lists": lists,
        "coverage": {"pages": pages, "universe": len(universe),
                     "screened": sum(1 for r in records.values() if not S.why_not_listed(r))},
    }))
    status = {
        "built": built, "today": today.isoformat(), "priceDate": latest, "priceDays": len(days),
        "secPublished": sec_as_of, "universe": len(universe), "records": len(records), "pages": pages,
        "counts": counts, "massiveCalls": net.massive_calls, "warnings": warnings,
        "minutes": round((time.monotonic() - started) / 60, 1),
    }
    write_json(os.path.join(data_dir, "status.json"), status)
    store.save_state()
    log(f"Wrote {pages} stock pages in {status['minutes']} min")
    for w in warnings:
        print(f"::warning::{w}")
    if pages < args.min_stocks:
        print(f"::error::Only {pages} stock pages (expected at least {args.min_stocks}); not publishing.")
        return 1
    if len(days) < 200:
        print(f"::notice::{len(days)} trading days of prices so far; 200-day averages fill in as nights pass.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
