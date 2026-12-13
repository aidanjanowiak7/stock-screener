"""Settings for the nightly build. Every threshold the screens use lives here."""

# --- Who may be listed ------------------------------------------------------
MIN_MARKET_CAP = 300e6        # screens skip companies worth less than $300M
MIN_AVG_VOLUME = 200_000      # ...or trading fewer than 200K shares a day (30-day average)
SMALL_CAP_LIMIT = 5e9         # the 8-stock plan's size limit
STALE_DAYS = 200              # a company whose newest quarter ended longer ago than this is left out of the screens

# --- Screen rules (decimals: 0.10 = 10%) ---------------------------------------
FINVIZ = {"ps_max": 2.0, "ltde_max": 0.5, "pb_max": 5.0}           # plus net margin above 0 and positive equity
VALUE = {"pe_max": 15.0, "pb_max": 2.0, "de_max": 0.5, "quick_min": 1.5}
QUALITY = {"roe_min": 0.15, "margin_min": 0.10, "eps_year_min": 0.10, "de_max": 0.5}
GROWTH = {"eps_year_min": 0.25, "eps_qtr_min": 0.25, "sales_qtr_min": 0.25, "roe_min": 0.15}
EIGHT = {"sales_qtr_min": 0.10, "eps_year_min": 0.10}             # the Investing 102 growth checks

CYCLICAL_SECTORS = ("Energy", "Basic Materials", "Consumer Cyclical")
FINANCIAL_SECTOR = "Financial Services"

# --- Prices -------------------------------------------------------------------
# Share counts from Massive's ticker details, for stocks whose SEC filings give no usable count
# (mostly companies with several share classes, which tag counts class by class).
MASSIVE_SHARES_PER_RUN = 60   # new lookups a night (12 minutes at 5 calls a minute)
MASSIVE_SHARES_DAYS = 30      # how long a looked-up count is kept

# Printed in each night's log (price, shares, market value, P/S) to compare with a broker app.
SPOT_CHECK = ("AAPL", "NVDA", "MU", "SNDK", "BRK.B", "HG")
HISTORY_DAYS = 460            # trading days kept: a year shown plus 200 days to start the 200-day average
FIRST_RUN_DAYS = 260          # on the very first run, fetch this many days and backfill the rest on later nights
BACKFILL_CALLS_PER_RUN = 60   # older days fetched per night until HISTORY_DAYS is reached
MAX_LOOKBACK_CALENDAR_DAYS = 720  # the free plan keeps two years of history
CALLS_PER_MINUTE = 5          # Massive's free plan limit; set MASSIVE_CALLS_PER_MINUTE if you upgrade
MASSIVE_BASES = ("https://api.massive.com", "https://api.polygon.io")
CS_REFRESH_DAYS = 7           # how often the list of common stocks is refreshed

# --- SEC ------------------------------------------------------------------------
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_FACTS_ZIP = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
SEC_SUBMISSIONS_ZIP = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
SEC_FALLBACK_MAX_AGE_DAYS = 14   # reuse the last good SEC data for up to this long if a download fails

# --- Output ---------------------------------------------------------------------
MIN_STOCKS_TO_PUBLISH = 1500  # fewer than this means something broke: keep yesterday's site instead
FORM4_DAYS = 183              # insider filings counted over about six months
