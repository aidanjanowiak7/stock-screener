# Stock Screener

A free website that runs classic stock screens every night and explains every number it shows.

* **8-stock plan, Finviz screen, Value, Quality, Growth and Best overlap** shortlists.
* A page for every US-listed stock with the Investing 102 checklist, the three classic screens,
  a price chart with 50- and 200-day averages, eight quarters of results, the yearly record, the
  4× sell price and a "before you buy" research brief that says what each figure means and what
  counts as good.
* Works on phones; you can add it to your home screen like an app.

It costs nothing to run: GitHub hosts the site and runs the nightly update for free (public
repositories), the SEC's data is free, and the prices come from Massive's free plan.

## How it works

```
every night, 10:17 UTC  ─►  GitHub Actions runs pipeline/build.py
                              ├─ SEC: ticker list + company facts + filing histories (bulk files)
                              ├─ Massive: yesterday's closing prices for every US stock (1 call)
                              ├─ works out the ratios, runs the screens
                              └─ writes site/ + data/*.json
                        ─►  GitHub Pages publishes it at https://YOUR-NAME.github.io/REPO-NAME/
```

The price history is kept between nights in the workflow's cache, so each night adds one day. The
first run downloads about a year of prices (about an hour on the free plan's 5 calls a minute);
later nights take about 10 minutes and fill in older prices a little at a time.

If a night's download fails, the site keeps the previous night's version.

## Setup (one time, about 10 minutes, works from a phone)

1. **Get a free Massive API key.** Sign up at [massive.com](https://massive.com) (formerly
   Polygon.io), choose the free *Stocks Basic* plan, and copy your API key from the dashboard.
2. **Put this code in a public GitHub repository** (for example `stock-screener`). Free GitHub Pages
   needs the repository to be public. Nobody can see your secrets.
3. **Add two secrets**: in the repository, open **Settings → Secrets and variables → Actions →
   New repository secret** and add:
   * `SEC_USER_AGENT`: a name and your email, like `Stock Screener yourname@example.com`. The SEC
     asks every program that downloads its data to identify itself this way. Only the SEC sees it.
   * `MASSIVE_API_KEY`: the key from step 1.
4. **Turn on GitHub Pages**: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
5. **Run it once**: open the **Actions** tab, pick **Update the site**, tap **Run workflow**. The first
   run takes about an hour. When it turns green, the site is at
   `https://YOUR-NAME.github.io/REPO-NAME/`. After that it updates itself every night.

Send that link to anyone. On an iPhone, open it in Safari, tap Share → *Add to Home Screen*.

## Changing things

* **Screen rules and floors** (P/S under 2, $300M minimum, the $5B limit…): `pipeline/config.py`.
* **Words on the page**: `site/index.html` (lists, glossary) and `site/app.js` (stock pages).
* **Update time**: the `cron` line in `.github/workflows/update-site.yml` (it's in UTC).

After a change, run the workflow from the Actions tab to publish it right away.

## Try it on a computer with made-up data

No keys or internet needed; the companies are fictional.

```
export FIXTURE_DIR=/tmp/fx FIXTURE_FINAL=2026-12-09 FIXTURE_TODAY=2026-12-09
python3 pipeline/build.py --offline pipeline/tests/offline_net.py --today 2026-12-09 \
  --store /tmp/store --out /tmp/site --min-stocks 5
python3 -m http.server -d /tmp/site 8000     # then open http://localhost:8000
```

Tests: `cd pipeline && python3 -m unittest discover -s tests`

## Where the numbers come from, and their limits

* **Financials**: the SEC's *company facts* (the figures companies tag in their 10-Q and 10-K
  reports) and *submissions* (filing history) bulk files. Quarters are rebuilt from the reports:
  a fourth quarter is the full year minus the first three. Debt counts borrowings, not leases.
  A company that tags a line in an unusual way can show "No data" for it.
* **Prices**: Massive's daily bars (close, high, volume), adjusted for splits.
* **Market value**: price times the share count in the company's latest filing, checked against
  the count its net income and earnings per share imply (filings sometimes tag shares 1,000
  times off), against the SEC's public float and against how much of the company trades each
  day. Companies whose filings give no usable count (mostly ones with several share classes,
  like Visa or Berkshire Hathaway) get Massive's count instead: up to 60 lookups a night, each
  kept for 30 days. Massive counts only stock, so for companies that also have partnership
  units exchangeable for it (an "Up-C", like Ryan Specialty or Ares) the value comes out lower
  than a broker's. A value that fails every check is left blank.
* **Sectors**: from each company's SEC industry code, so a few differ from what a broker shows.
* **Not covered**: foreign companies that file 20-F reports (most ADRs), funds, warrants and
  preferred shares (each night's build log lists the listings it left out for that reason).
  No analyst ratings or estimates: those aren't free to republish.
* **Earnings dates are estimates** from each company's past report dates.
* **Massive's terms**: the free plan is meant for individual use. This site shows daily closing
  prices and figures worked out from them to whoever has the link. That's fine for a few friends
  in practice, but read Massive's terms before sharing it widely, and switch to a paid plan if it
  turns into something bigger.

This is a research tool, not financial advice.

## If a nightly run fails

Open **Actions → Update the site → the red run → build** and read the last lines.

* `Missing repository secret(s)`: add the secret from setup step 3 (names must match exactly).
* `HTTP 403` from `sec.gov`: `SEC_USER_AGENT` must include an email address.
* `HTTP 401` or `403` from Massive: the API key is wrong or was reset; paste it again.
* `Get Pages site failed`: setup step 4 (Pages source must be *GitHub Actions*).
* GitHub occasionally starts scheduled runs late; that's normal.
