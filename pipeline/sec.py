"""SEC data: the ticker list and the two nightly bulk files.

* company_tickers_exchange.json links each ticker to the company's CIK (its SEC id).
* companyfacts.zip holds every company's XBRL figures (one JSON file per company).
* submissions.zip holds every company's filing history: industry code, address, and the
  list of recent filings, which gives insider-trade (Form 4) and earnings-release dates.

The SEC rebuilds both zip files around 3 a.m. Eastern each night.
"""

import json
import os
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

import facts as F
from config import FORM4_DAYS, SEC_TICKERS_URL
from net import log

US_STATES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
    "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split())
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def normalize_ticker(t):
    """SEC writes share classes with a dash (BRK-B); exchanges and Massive use a dot (BRK.B)."""
    return (t or "").strip().upper().replace("-", ".")


def ticker_map(net):
    data = net.sec_json(SEC_TICKERS_URL)
    idx = {f: i for i, f in enumerate(data["fields"])}
    rows = []
    for r in data["data"]:
        ticker = normalize_ticker(r[idx["ticker"]])
        if ticker:
            rows.append({"cik": int(r[idx["cik"]]), "name": r[idx["name"]] or "", "ticker": ticker,
                         "exchange": r[idx["exchange"]] or ""})
    return rows


def member(cik):
    return f"CIK{int(cik):010d}.json"


def _chunks(items, n):
    n = max(1, n)
    return [items[i::n] for i in range(n)]


def _run(worker, path, ciks, extra, workers):
    ciks = sorted(set(ciks))
    workers = workers or max(1, min(4, os.cpu_count() or 1))
    out = {}
    if workers == 1:
        return worker((path, ciks, extra))
    # One chunk per worker: opening a zip with hundreds of thousands of entries is the slow part.
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for part in ex.map(worker, [(path, c, extra) for c in _chunks(ciks, workers)]):
            out.update(part)
    return out


# --- companyfacts.zip ------------------------------------------------------------------
def _facts_worker(args):
    path, ciks, _ = args
    out = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for cik in ciks:
            name = member(cik)
            if name not in names:
                continue
            try:
                with z.open(name) as f:
                    out[cik] = F.extract(json.load(f))
            except Exception as e:  # one bad file shouldn't stop the night's build
                out[cik] = {"error": f"{type(e).__name__}: {e}"}
    return out


def read_facts(path, ciks, workers=None):
    log(f"Reading company facts for {len(set(ciks))} companies")
    return _run(_facts_worker, path, ciks, None, workers)


# --- submissions.zip ---------------------------------------------------------------------
def _subs_worker(args):
    path, ciks, today = args
    out = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for cik in ciks:
            name = member(cik)
            if name not in names:
                continue
            try:
                with z.open(name) as f:
                    out[cik] = summarize_submissions(json.load(f), cik, date.fromisoformat(today))
            except Exception as e:
                out[cik] = {"error": f"{type(e).__name__}: {e}"}
    return out


def read_submissions(path, ciks, today, workers=None):
    log(f"Reading filing histories for {len(set(ciks))} companies")
    return _run(_subs_worker, path, ciks, today.isoformat(), workers)


def _title(s):
    return " ".join(w.capitalize() for w in (s or "").split())


def doc_url(cik, accn, doc):
    if not (accn and doc):
        return None
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/{doc}"


def summarize_submissions(sj, cik, today):
    recent = (sj.get("filings") or {}).get("recent") or {}
    col = lambda k: recent.get(k) or []  # noqa: E731
    forms, filed, period = col("form"), col("filingDate"), col("reportDate")
    accns, docs, items = col("accessionNumber"), col("primaryDocument"), col("items")
    cutoff = (today - timedelta(days=FORM4_DAYS)).isoformat()
    two_years = (today - timedelta(days=730)).isoformat()
    form4, earnings, reports = [], [], []
    latest = {}
    foreign = False
    for i, form in enumerate(forms):
        fd = filed[i] if i < len(filed) else ""
        if not fd:
            continue
        if form == "4":
            if fd >= cutoff:
                form4.append(fd)
        elif form == "8-K":
            if "2.02" in (items[i] if i < len(items) and items[i] else ""):
                earnings.append(fd)
        elif form in ("10-K", "10-Q", "10-KT", "10-QT"):
            reports.append(fd)
            kind = "k10" if form.startswith("10-K") else "q10"
            if kind not in latest or fd > latest[kind]["date"]:
                latest[kind] = {"date": fd, "period": period[i] if i < len(period) else None,
                                "url": doc_url(cik, accns[i] if i < len(accns) else None,
                                               docs[i] if i < len(docs) else None)}
        elif form in ("20-F", "40-F") and fd >= two_years:
            foreign = True

    biz = ((sj.get("addresses") or {}).get("business")) or {}
    place = biz.get("stateOrCountry") or ""
    where = place if place in US_STATES else _title(biz.get("stateOrCountryDescription") or "")
    hq = ", ".join(x for x in [_title(biz.get("city") or ""), where] if x)
    fye = sj.get("fiscalYearEnd") or ""
    fy_month = MONTHS[int(fye[:2]) - 1] if len(fye) == 4 and fye[:2].isdigit() and 1 <= int(fye[:2]) <= 12 else ""
    return {
        "sic": str(sj.get("sic") or ""),
        "sicDesc": sj.get("sicDescription") or "",
        "name": sj.get("name") or "",
        "hq": hq,
        "fyEnd": fy_month,
        "inc": sj.get("stateOfIncorporation") or "",
        "website": sj.get("website") or "",
        "category": sj.get("category") or "",
        "form4": sorted(form4, reverse=True),
        "earnings": sorted(set(earnings), reverse=True)[:10],
        "reports": sorted(set(reports), reverse=True)[:10],
        "k10": latest.get("k10"),
        "q10": latest.get("q10"),
        "foreign": foreign,
    }
