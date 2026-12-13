"""Daily prices from Massive (formerly Polygon.io), kept in a small store between nights.

The free plan allows 5 calls a minute and serves the previous trading day after midnight
Eastern time. One "grouped daily" call returns every US stock's bar for one day, so the store
holds one file per trading day and grows by one file a night. The first night fetches the last
year; later nights backfill older days until there are enough for a full year of 200-day
averages.

Splits: when a company splits its shares, older prices must be divided by the split ratio.
Each night the build asks for recent splits and re-downloads the whole history of any stock that
just split (one call per stock), so the store always matches the adjusted prices.
"""

import gzip
import json
import math
import os
import time
import urllib.parse
from array import array
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from config import (BACKFILL_CALLS_PER_RUN, CS_REFRESH_DAYS, FIRST_RUN_DAYS, HISTORY_DAYS,
                    MAX_LOOKBACK_CALENDAR_DAYS)
from net import NetError, log

ET = ZoneInfo("America/New_York")
NAN = float("nan")


def et_today():
    return datetime.now(ET).date()


class Store:
    def __init__(self, root):
        self.root = root
        self.dir = os.path.join(root, "prices")
        os.makedirs(self.dir, exist_ok=True)
        self.state_path = os.path.join(root, "state.json")
        try:
            with open(self.state_path) as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {}
        self.state.setdefault("splits", {})

    def save_state(self):
        with open(self.state_path, "w") as f:
            json.dump(self.state, f, indent=1, sort_keys=True)

    def path(self, day):
        return os.path.join(self.dir, f"{day}.json.gz")

    def days(self):
        """{date string: bar count} for every stored day (0 = market closed that day)."""
        counts = self.state.setdefault("counts", {})
        out = {}
        for name in os.listdir(self.dir):
            if not name.endswith(".json.gz"):
                continue
            day = name[:10]
            if counts.get(day) is None:
                try:
                    counts[day] = len(self.read(day)["bars"])
                except (OSError, ValueError, KeyError, EOFError):
                    os.remove(self.path(day))  # a damaged file: fetch that day again
                    continue
            out[day] = counts[day]
        for day in [d for d in counts if d not in out]:
            del counts[day]
        return out

    def read(self, day):
        with gzip.open(self.path(day), "rt") as f:
            return json.load(f)

    def write(self, day, bars, fetched):
        tmp = self.path(day) + ".tmp"
        with gzip.open(tmp, "wt", compresslevel=6) as f:
            json.dump({"date": day, "fetched": fetched, "bars": bars}, f, separators=(",", ":"))
        os.replace(tmp, self.path(day))
        self.state.setdefault("counts", {})[day] = len(bars)


def _weekdays_back(start, stop):
    """Weekdays from start back to stop (both included), newest first."""
    d = start
    while d >= stop:
        if d.weekday() < 5:
            yield d
        d -= timedelta(days=1)


def _bars(results):
    out = {}
    for r in results or []:
        t = r.get("T")
        c = r.get("c")
        if not t or not isinstance(c, (int, float)):
            continue
        h = r.get("h") if isinstance(r.get("h"), (int, float)) else c
        out[t] = [round(c, 4), round(h, 4), int(r.get("v") or 0)]
    return out


def fetch_day(net, store, day, today):
    """Downloads one day's bars. Returns 'ok', 'closed' or 'notyet'."""
    try:
        data = net.massive_json(f"/v2/aggs/grouped/locale/us/market/stocks/{day.isoformat()}?adjusted=true")
    except NetError as e:
        if e.status in (403, 404):
            # The free plan refuses days it doesn't serve yet (today) or any more (too old).
            log(f"  {day}: not available ({e.status}) {e.body[:120]}")
            return "notyet"
        raise
    bars = _bars(data.get("results"))
    if bars:
        store.write(day.isoformat(), bars, today.isoformat())
        return "ok"
    if (today - day).days > 4:
        store.write(day.isoformat(), {}, today.isoformat())  # a market holiday
        return "closed"
    return "notyet"


def update(net, store, today, deadline):
    """Fetches new days, fills gaps, then backfills older days within the night's budget."""
    have = store.days()
    real = sorted(d for d, n in have.items() if n != 0)
    first_run = not real
    newest_allowed = today - timedelta(days=1)
    oldest_allowed = today - timedelta(days=MAX_LOOKBACK_CALENDAR_DAYS)

    # 1. Anything missing between the oldest stored day and yesterday, newest first.
    stop = date.fromisoformat(real[0]) if real else newest_allowed - timedelta(days=int(FIRST_RUN_DAYS * 1.45) + 10)
    stop = max(stop, oldest_allowed)
    wanted = [d for d in _weekdays_back(newest_allowed, stop) if d.isoformat() not in have]
    target = FIRST_RUN_DAYS if first_run else HISTORY_DAYS
    fetched = 0
    refused = 0
    log(f"Prices: {len(real)} days stored, {len(wanted)} recent days to fetch")
    for day in wanted:
        if time.monotonic() > deadline:
            log("  stopping: out of time for tonight")
            break
        try:
            status = fetch_day(net, store, day, today)
        except NetError as e:
            log(f"  {day}: {e}")
            if e.status == 401:
                log("  Massive rejected the API key; check the MASSIVE_API_KEY secret")
                break
            continue
        refused = refused + 1 if status == "notyet" else 0
        if refused >= 10:
            log("  Massive refused 10 days in a row; stopping (check the plan and the key)")
            break
        fetched += 1
        if fetched % 20 == 0:
            store.save_state()
            log(f"  {fetched} days fetched")

    # 2. Backfill older days until the store holds `target` trading days.
    stored = store.days()
    real = sorted(d for d, n in stored.items() if n != 0)
    if len(real) < target and real:
        budget = BACKFILL_CALLS_PER_RUN
        start = date.fromisoformat(min(stored)) - timedelta(days=1)
        for day in _weekdays_back(start, oldest_allowed):
            if budget <= 0 or len(real) >= target or time.monotonic() > deadline:
                break
            if day.isoformat() in stored:
                continue
            try:
                if fetch_day(net, store, day, today) == "ok":
                    real.append(day.isoformat())
            except NetError as e:
                log(f"  {day}: {e}")
                if e.status == 401:
                    break
            budget -= 1
        log(f"Backfill: {len(real)} trading days stored (goal {target})")
    store.save_state()
    return fetched


def recent_splits(net, store, today, days=400):
    """Every split of the past `days` days: {ticker: [(execution date, new shares per old share)]}.

    Used twice: to re-download prices of stocks that just split, and to bring share counts from
    filings made before a split up to date. Saved in the store in case Massive can't be reached."""
    path = os.path.join(store.root, "splits.json")
    since = (today - timedelta(days=days)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    url = f"/stocks/v1/splits?execution_date.gte={since}&execution_date.lte={yesterday}&limit=5000"
    rows = []
    try:
        for _ in range(10):
            data = net.massive_json(url)
            rows += data.get("results") or []
            url = data.get("next_url")
            if not url:
                break
        with open(path, "w") as f:
            json.dump({"fetched": today.isoformat(), "rows": rows}, f)
    except NetError as e:
        log(f"Splits: couldn't check ({e}); using the saved list")
        try:
            with open(path) as f:
                rows = json.load(f)["rows"]
        except (OSError, ValueError, KeyError):
            rows = []
    out = {}
    for s in rows:
        t, when = s.get("ticker"), s.get("execution_date")
        a, b = s.get("split_from"), s.get("split_to")
        if t and when and isinstance(a, (int, float)) and isinstance(b, (int, float)) and a > 0 and b > 0:
            out.setdefault(t, []).append((when, b / a))
    log(f"Splits: {sum(len(v) for v in out.values())} in the past {days} days")
    return out


def split_factor(splits, ticker, after):
    """How many shares each share as of `after` (a date string) has become since."""
    f = 1.0
    for when, ratio in splits.get(ticker, []):
        if after and when > after:
            f *= ratio
    return f


def adjust_splits(net, store, today, watch, splits):
    """Re-downloads the price history of stocks that split in the past 30 days.

    watch is the set of tickers worth the call (the common stocks the site lists)."""
    since = (today - timedelta(days=30)).isoformat()
    done = store.state["splits"]
    todo = []
    for ticker, events in splits.items():
        for when, _ in events:
            key = f"{ticker}|{when}"
            if when >= since and ticker in watch and key not in done:
                todo.append((ticker, when, key))
    days = sorted(d for d, n in store.days().items() if n)
    if not todo or not days:
        for _, _, key in todo:
            done[key] = today.isoformat()
        return []
    fresh = {}
    for ticker, when, key in todo:
        try:
            got = net.massive_json(f"/v2/aggs/ticker/{ticker}/range/1/day/{days[0]}/{days[-1]}"
                                   f"?adjusted=true&sort=asc&limit=50000")
        except NetError as e:
            log(f"  split {ticker} {when}: couldn't refetch ({e})")
            continue
        series = {}
        for r in got.get("results") or []:
            ts = r.get("t")
            if isinstance(ts, (int, float)) and isinstance(r.get("c"), (int, float)):
                d = datetime.fromtimestamp(ts / 1000, ET).date().isoformat()
                h = r.get("h") if isinstance(r.get("h"), (int, float)) else r["c"]
                series[d] = [round(r["c"], 4), round(h, 4), int(r.get("v") or 0)]
        if series:
            fresh[ticker] = series
            done[key] = today.isoformat()
            log(f"  split {ticker} on {when}: history re-downloaded ({len(series)} days)")
    if fresh:
        for day in days:
            doc = store.read(day)
            changed = False
            for ticker, series in fresh.items():
                if day in series:
                    doc["bars"][ticker] = series[day]
                    changed = True
                elif ticker in doc["bars"]:
                    del doc["bars"][ticker]  # Massive has no adjusted bar for this day: drop it
                    changed = True
            if changed:
                store.write(day, doc["bars"], doc.get("fetched") or today.isoformat())
    # Forget splits older than two months.
    cutoff = (today - timedelta(days=60)).isoformat()
    for key in [k for k in done if k.split("|")[1] < cutoff]:
        del done[key]
    store.save_state()
    return sorted(fresh)


def common_stocks(net, store, today):
    """The tickers Massive classes as common stock (type CS), refreshed weekly.

    Returns {ticker: [cik or None, company name]}, or None if the list can't be had."""
    path = os.path.join(store.root, "common_stocks.json")
    try:
        with open(path) as f:
            saved = json.load(f)
        if (today - date.fromisoformat(saved["fetched"])).days < CS_REFRESH_DAYS:
            return saved["tickers"]
    except (OSError, ValueError, KeyError):
        saved = None
    tickers = {}
    url = "/v3/reference/tickers?market=stocks&type=CS&active=true&limit=1000"
    try:
        while url:
            data = net.massive_json(url)
            for r in data.get("results") or []:
                if r.get("ticker"):
                    tickers[r["ticker"]] = [r.get("cik"), r.get("name") or ""]
            url = data.get("next_url")
    except NetError as e:
        log(f"Common-stock list: couldn't refresh ({e})")
        return saved["tickers"] if saved else None
    if len(tickers) < 1000:
        log(f"Common-stock list looks short ({len(tickers)}); keeping the saved one")
        return saved["tickers"] if saved else (tickers or None)
    with open(path, "w") as f:
        json.dump({"fetched": today.isoformat(), "tickers": tickers}, f)
    log(f"Common-stock list: {len(tickers)} tickers")
    return tickers


def massive_shares(net, store, today, tickers, max_calls, deadline, keep_days=30):
    """Shares outstanding from Massive's ticker details, for stocks whose SEC filings give no
    usable count (mostly companies that tag share counts class by class).

    weighted_shares_outstanding counts every share class converted into this listing's shares,
    so price times it is the whole company's market value. Looked-up counts are kept keep_days;
    at most max_calls new lookups a run, in the order given (most traded first).
    Returns ({ticker: shares}, lookups made)."""
    path = os.path.join(store.root, "massive_shares.json")
    try:
        with open(path) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    out, calls, blocked = {}, 0, False
    for t in tickers:
        row = saved.get(t)
        fresh = bool(row) and (today - date.fromisoformat(row["fetched"])).days < keep_days
        if not fresh and not blocked and calls < max_calls and time.monotonic() < deadline:
            calls += 1
            try:
                data = net.massive_json(f"/v3/reference/tickers/{urllib.parse.quote(t)}")
                res = data.get("results") if isinstance(data.get("results"), dict) else {}
                row = {"fetched": today.isoformat(), "weighted": res.get("weighted_shares_outstanding"),
                       "cls": res.get("share_class_shares_outstanding")}
                saved[t] = row
            except NetError as e:
                if e.status in (401, 403):
                    log(f"Massive ticker details aren't available to this key ({e}); using saved counts only")
                    blocked = True
                elif e.status != 404:
                    log(f"  {t}: no ticker details ({e})")
        if row and isinstance(row.get("weighted"), (int, float)) and row["weighted"] > 0:
            out[t] = float(row["weighted"])
    if calls:
        with open(path, "w") as f:
            json.dump(saved, f)
    return out, calls


def load_history(store, tickers, n=HISTORY_DAYS):
    """The last n trading days for the given tickers.

    Returns (days ascending, {ticker: (closes, highs, volumes)}) as arrays with NaN where a stock
    didn't trade."""
    days = sorted(d for d, cnt in store.days().items() if cnt != 0)[-n:]
    want = set(tickers)
    cols = {t: (array("d", [NAN]) * len(days), array("d", [NAN]) * len(days), array("d", [NAN]) * len(days))
            for t in want}
    for i, day in enumerate(days):
        bars = store.read(day)["bars"]
        if not bars:
            continue
        for t, (c, h, v) in bars.items():
            if t in want:
                col = cols[t]
                col[0][i], col[1][i], col[2][i] = c, h, v
    return days, cols


def latest_day(store):
    days = sorted(d for d, n in store.days().items() if n)
    return days[-1] if days else None


def is_nan(x):
    return x != x or (isinstance(x, float) and math.isnan(x))
