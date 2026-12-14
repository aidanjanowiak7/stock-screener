/* Stock Screener: turns the nightly data in data/ into the shortlists and the stock pages.
   No libraries and no build step: plain JavaScript that any phone browser runs. */
(() => {
  'use strict';

  const TICKER_RE = /^[A-Z][A-Z0-9.]{0,9}$/;
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MINUS = '−';
  const LISTS = ['eight', 'finviz', 'overlap', 'value', 'quality', 'growth'];

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const ok = (v) => typeof v === 'number' && Number.isFinite(v);
  const esc = (v) => String(v === null || v === undefined ? '' : v).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const niceDate = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ''));
    return m ? `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])}, ${m[1]}` : '';
  };
  const monthYear = (s) => (s ? `${MONTHS[Number(s.slice(5, 7)) - 1]} ${s.slice(0, 4)}` : '');
  const daysUntil = (s) => Math.round((Date.parse(`${s}T00:00:00`) - new Date().setHours(0, 0, 0, 0)) / 864e5);
  const fmt = (v, how) => {
    if (v === null || v === undefined || v === '' || (typeof v === 'number' && !Number.isFinite(v))) return '—';
    const n = Number(v);
    const sign = (x, k) => `${x > 0 ? '+' : x < 0 ? MINUS : ''}${Math.abs(x).toFixed(k)}`;
    if (how === 'n0') return n.toLocaleString('en-US', {maximumFractionDigits: 0});
    if (how === 'n1') return n.toFixed(1).replace('-', MINUS);
    if (how === 'n2') return n.toFixed(2).replace('-', MINUS);
    if (how === 'sgn0') return sign(n, 0);
    if (how === 'sgn1') return sign(n, 1);
    if (how === 'date') return niceDate(v);
    return String(v);
  };
  const money = (v) => {
    if (!ok(v)) return null;
    const a = Math.abs(v);
    const sign = v < 0 ? MINUS : '';
    if (a >= 1e12) return `${sign}$${(a / 1e12).toFixed(2)}T`;
    if (a >= 1e11) return `${sign}$${(a / 1e9).toFixed(0)}B`;
    if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(1)}B`;
    if (a >= 1e6) return `${sign}$${Math.round(a / 1e6)}M`;
    return `${sign}$${Math.round(a).toLocaleString('en-US')}`;
  };
  const num = (v, dp) => v.toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp});
  const pct = (v, dp = 0) => (ok(v) ? `${v < 0 ? MINUS : ''}${num(Math.abs(v * 100), dp)}%` : null);
  const spct = (v, dp = 0) => (ok(v) ? `${v >= 0 ? '+' : MINUS}${num(Math.abs(v * 100), dp)}%` : null);
  const price$ = (v) => (ok(v) ? `$${v.toFixed(2)}` : '—');

  const state = {tab: 'eight', q: '', sort: 'default', all: {}, data: null, tickers: null, fromList: false, page: null};

  function sharesText(src) {
    const base = String(src || '').replace(/-rescaled$/, '');
    const text = {cover: 'the share count on the cover of its latest report', diluted: 'its average diluted share count',
      balance: 'the share count on its balance sheet',
      earnings: 'the share count implied by its net income and earnings per share',
      massive: 'the share count Massive reports, with every share class converted into this one (partnership units that can be swapped for the stock aren\'t counted, so some companies are worth more than this shows)'}[base] || 'its reported share count';
    return /-rescaled$/.test(String(src || '')) ? `${text}, corrected for a filing that tagged it 1,000 times off` : text;
  }

  async function getJSON(path) {
    const r = await fetch(`data/${path}`, {cache: 'no-cache'});
    if (!r.ok) {
      const e = new Error(`HTTP ${r.status}`);
      e.status = r.status;
      throw e;
    }
    return r.json();
  }

  // ---------------------------------------------------------------- Header
  function fillHeader(d) {
    for (const el of $$('[data-count]')) el.textContent = fmt(d.counts && d.counts[el.dataset.count], 'n0');
    const built = new Date(d.built);
    const when = Number.isNaN(built.getTime()) ? '' : built.toLocaleString('en-US', {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
    $('#freshness').textContent = `Rebuilt every night from SEC filings and closing prices. Prices are from the ${niceDate(d.priceDate)} close${when ? `; last rebuilt ${when}` : ''}.`;
    const m = d.market;
    if (m) {
      for (const el of $$('[data-m]')) el.textContent = fmt(m[el.dataset.m], el.dataset.m === 'fromHigh' ? 'sgn1' : 'n2');
      for (const el of $$('[data-mode]')) el.hidden = el.dataset.mode !== m.mode;
      $('#market-check').hidden = false;
    }
    const c = d.coverage || {};
    $('#coverage').textContent = `Tonight's build covers ${fmt(c.pages, 'n0')} US-listed stocks; ${fmt(c.screened, 'n0')} of them clear the screens' size and trading floors.`;
  }

  // ---------------------------------------------------------------- Lists
  const STATS = {
    overlap: [['pe', 'P/E', 'n1', ''], ['roe', 'ROE', 'n0', '%'], ['epsQtr', 'EPS gr. qtr', 'sgn0', '%'], ['debtEquity', 'Debt/eq.', 'n2', '']],
    eight: [['cap', 'Mkt cap', 'txt', ''], ['ps', 'P/S', 'n2', ''], ['salesQtr', 'Sales gr. qtr', 'sgn0', '%'], ['epsYear', 'EPS gr. yr', 'sgn0', '%']],
    finviz: [['cap', 'Mkt cap', 'txt', ''], ['ps', 'P/S', 'n2', ''], ['ltDebtEquity', 'LT debt/eq.', 'n2', ''], ['netMargin', 'Net margin', 'n1', '%']],
    value: [['pe', 'P/E', 'n1', ''], ['pb', 'P/B', 'n2', ''], ['debtEquity', 'Debt/eq.', 'n2', ''], ['quick', 'Quick ratio', 'n1', '']],
    quality: [['roe', 'ROE', 'n0', '%'], ['netMargin', 'Net margin', 'n0', '%'], ['epsYear', 'EPS gr. yr', 'sgn0', '%'], ['debtEquity', 'Debt/eq.', 'n2', '']],
    growth: [['epsYear', 'EPS gr. yr', 'sgn0', '%'], ['epsQtr', 'EPS gr. qtr', 'sgn0', '%'], ['salesQtr', 'Sales qtr', 'sgn0', '%'], ['roe', 'ROE', 'n0', '%']],
  };
  const nullsLast = (get, dir) => (a, b) => {
    const x = get(a);
    const y = get(b);
    if (!ok(x)) return ok(y) ? 1 : 0;
    if (!ok(y)) return -1;
    return dir * (x - y);
  };
  const DEFAULT_SORT = {
    overlap: (a, b) => b.screenCount - a.screenCount || (b.marketCap || 0) - (a.marketCap || 0),
    eight: (a, b) => b.chartOk - a.chartOk || (b.marketCap || 0) - (a.marketCap || 0),
    finviz: (a, b) => (b.marketCap || 0) - (a.marketCap || 0),
    value: nullsLast((r) => r.pe, 1),
    quality: nullsLast((r) => r.roe, -1),
    growth: nullsLast((r) => r.epsQtr, -1),
  };
  const SORTS = {
    ps: nullsLast((r) => (r.ps > 0 ? r.ps : null), 1),
    pe: nullsLast((r) => (r.pe > 0 ? r.pe : null), 1),
    roe: nullsLast((r) => r.roe, -1),
    growth: nullsLast((r) => r.epsQtr, -1),
    high: nullsLast((r) => r.fromHigh, -1),
    cap: nullsLast((r) => r.marketCap, -1),
    earnings: nullsLast((r) => (ok(r.earningsIn) && r.earningsIn >= 0 ? r.earningsIn : null), 1),
  };

  function rowsFor(kind) {
    const d = state.data;
    if (kind === 'overlap') return (d.lists.overlap || []).map(([t, screens, n]) => d.rows[t] && {...d.rows[t], screens, screenCount: n}).filter(Boolean);
    return (d.lists[kind] || []).map((t) => d.rows[t]).filter(Boolean);
  }

  function card(kind, r) {
    const tags = [];
    if (kind === 'overlap') tags.push(`<i>${esc(r.screens)}</i>`);
    if (kind === 'eight' || kind === 'finviz') tags.push(`<i class="${r.chartOk ? 'chart-ok' : 'chart-no'}">${esc(r.chart)}</i>`);
    if (r.cyclical === 'yes') tags.push('<i class="watch">Cyclical</i>');
    const stats = STATS[kind].map(([field, label, how, unit]) => `<span>${esc(label)}<b>${esc(fmt(r[field], how))}${ok(r[field]) ? esc(unit) : ''}</b></span>`).join('');
    const meta = [esc(r.trend)];
    if (ok(r.fromHigh)) meta.push(`${esc(fmt(r.fromHigh, 'sgn0'))}% from 52-wk high`);
    const days = r.earnings ? daysUntil(r.earnings) : null;
    if (ok(days) && days >= 0 && days <= 45) meta.push(days === 0 ? 'Earnings about now (est.)' : `Earnings in ~${days} days (est.)`);
    const move = r.change > 0 ? 'sx-up' : r.change < 0 ? 'sx-down' : '';
    return `<li><a class="sx-card" href="#s/${esc(encodeURIComponent(r.ticker))}" data-t="${esc(r.ticker)}">`
      + `<span class="sx-c1"><span class="sx-tk">${esc(r.ticker)}</span><span class="sx-nm">${esc(r.name)}</span><span class="sx-px">${esc(price$(r.price))} <span class="${move}">${esc(fmt(r.change, 'sgn1'))}%</span></span></span>`
      + (tags.length ? `<span class="sx-tags">${tags.join('')}</span>` : '')
      + `<span class="sx-stats">${stats}</span><span class="sx-meta">${meta.join(' · ')}</span></a></li>`;
  }

  function renderList(kind) {
    const el = $(`[data-list="${kind}"]`);
    if (!el || !state.data) return;
    let rows = rowsFor(kind).map((r) => ({...r, earningsIn: r.earnings ? daysUntil(r.earnings) : null}));
    const total = rows.length;
    const q = state.q.trim().toLowerCase();
    if (q) rows = rows.filter((r) => r.ticker.toLowerCase().includes(q) || String(r.name).toLowerCase().includes(q));
    rows.sort(state.sort === 'default' ? DEFAULT_SORT[kind] : SORTS[state.sort]);
    if (!rows.length) {
      el.innerHTML = `<li class="sx-empty">${total ? 'Nothing here matches your search.' : 'No stocks pass this screen right now.'}</li>`;
      return;
    }
    const limit = state.all[kind] ? rows.length : 30;
    el.innerHTML = rows.slice(0, limit).map((r) => card(kind, r)).join('')
      + (rows.length > limit ? `<li class="sx-more"><button class="sx-btn ghost" type="button" data-more="${kind}">Show all ${rows.length} results</button></li>` : '');
  }

  function renderLists() {
    for (const k of LISTS) renderList(k);
  }

  function showTab(tab) {
    if (!LISTS.includes(tab)) return;
    state.tab = tab;
    for (const t of $$('.sx-tab')) t.setAttribute('aria-selected', String(t.dataset.tab === tab));
    for (const p of $$('[data-panel]')) p.hidden = p.dataset.panel !== tab;
  }

  // ---------------------------------------------------------------- Routing
  function route() {
    const h = decodeURIComponent(location.hash.slice(1));
    const m = /^s(?:tock)?\/(.+)$/.exec(h);
    if (m) {
      if (!$('#lists').hidden) state.listScroll = window.scrollY;
      document.body.classList.add('stock-open');
      openStock(m[1].toUpperCase());
      return;
    }
    const wasStock = !$('#stock').hidden;
    document.body.classList.remove('stock-open');
    $('#stock').hidden = true;
    $('#lists').hidden = false;
    if (LISTS.includes(h)) showTab(h);
    document.title = 'Stock Screener';
    if (wasStock) window.scrollTo(0, state.listScroll || 0);
  }

  function goBack() {
    if (state.fromList) {
      state.fromList = false;
      history.back();
    } else {
      location.hash = state.tab;
    }
  }

  // ---------------------------------------------------------------- Search box
  let tickersLoading = null;
  const loadTickers = () => (tickersLoading = tickersLoading || getJSON('tickers.json').then((list) => (state.tickers = list)).catch(() => (state.tickers = [])));
  let sugIndex = -1;

  function matches(raw) {
    const q = raw.trim().replace(/^\$/, '');
    if (!q || !state.tickers) return [];
    const up = q.toUpperCase();
    const low = q.toLowerCase();
    const exact = [];
    const starts = [];
    const named = [];
    for (const item of state.tickers) {
      const [t, n] = item;
      if (t === up) exact.push(item);
      else if (t.startsWith(up)) starts.push(item);
      else if (low.length >= 2 && String(n).toLowerCase().includes(low)) named.push(item);
    }
    return [...exact, ...starts.slice(0, 8), ...named.slice(0, 8)].slice(0, 8);
  }

  function showSuggestions() {
    const input = $('#check-input');
    const list = $('#check-sug');
    const items = matches(input.value);
    sugIndex = -1;
    if (!items.length) {
      list.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      return;
    }
    list.innerHTML = items.map(([t, n], i) => `<li><button type="button" role="option" id="sug-${i}" data-t="${esc(t)}"><b>${esc(t)}</b><span>${esc(n)}</span></button></li>`).join('');
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  function hideSuggestions() {
    $('#check-sug').hidden = true;
    $('#check-input').setAttribute('aria-expanded', 'false');
  }

  function checkMsg(text) {
    const msg = $('#check-msg');
    msg.textContent = text || '';
    msg.hidden = !text;
  }

  async function submitSearch() {
    const input = $('#check-input');
    const raw = input.value.trim().replace(/^\$/, '');
    if (!raw) {
      checkMsg('Type a ticker symbol, like NVDA or BRK.B, or part of a company name.');
      return;
    }
    await loadTickers();
    const up = raw.toUpperCase();
    let t = null;
    if (state.tickers.some(([x]) => x === up)) t = up;
    else {
      const found = matches(raw);
      if (found.length === 1 || (found.length && !TICKER_RE.test(up))) t = found[0][0];
      else if (TICKER_RE.test(up)) t = up;
    }
    if (!t) {
      checkMsg('No match. Type a ticker symbol, like NVDA or BRK.B, or part of a company name.');
      return;
    }
    checkMsg('');
    hideSuggestions();
    input.blur();
    state.fromList = true;
    location.hash = `s/${t}`;
  }

  // ---------------------------------------------------------------- Stock page: checks
  const judge = (value, pass) => (value === null || value === undefined || !ok(value) ? 'none' : pass ? 'pass' : 'fail');
  const fix = (x, k) => (ok(x) ? x.toFixed(k).replace('-', MINUS) : '–');
  const pc = (x) => (ok(x) ? `${x > 0 ? '+' : x < 0 ? MINUS : ''}${Math.abs(Math.round(x * 100))}%` : '–');

  function checklist(s) {
    const negEq = ok(s.equity) && s.equity <= 0;
    const lde = s.ltDebtEquity;
    const de = ok(s.debtEquity) ? s.debtEquity : lde;
    const rows = [
      {id: 'p1', rule: 'P/S under 2', shown: fix(s.ps, 2), result: judge(s.ps, s.ps < 2)},
      negEq ? {id: 'p2', rule: 'Long-term debt/equity under 0.5', shown: 'Negative equity', result: 'fail'}
        : {id: 'p2', rule: 'Long-term debt/equity under 0.5', shown: fix(lde, 2), result: judge(lde, lde >= 0 && lde < 0.5)},
      {id: 'p3', rule: 'Makes money (net margin above 0)', shown: ok(s.netMargin) ? `${(s.netMargin * 100).toFixed(1).replace('-', MINUS)}%` : '–', result: judge(s.netMargin, s.netMargin > 0)},
      negEq ? {id: 'p4', rule: 'P/B under 5', shown: 'Negative equity', result: 'fail'}
        : {id: 'p4', rule: 'P/B under 5', shown: fix(s.pb, 2), result: judge(s.pb, s.pb < 5)},
      s.debtFree ? {id: 'p5', rule: 'More cash than debt (the ideal, not a rule)', shown: 'No debt', result: 'pass'}
        : {id: 'p5', rule: 'More cash than debt (the ideal, not a rule)', shown: fix(s.cashDebt, 2), result: judge(s.cashDebt, s.cashDebt >= 1)},
      {id: 'p6', rule: 'Sales up over 10% (latest quarter vs a year ago)', shown: pc(s.salesGrowthQtr), result: judge(s.salesGrowthQtr, s.salesGrowthQtr > 0.1)},
      {id: 'p7', rule: 'EPS up over 10% last year', shown: pc(s.epsGrowthYear), result: judge(s.epsGrowthYear, s.epsGrowthYear > 0.1)},
      {id: 'p8', rule: 'Price above its 200-day average', shown: pc(s.vs200), result: judge(s.vs200, s.vs200 > 0)},
    ];
    const pass = (id) => rows.find((r) => r.id === id).result === 'pass';
    const finviz = ['p1', 'p2', 'p3', 'p4'].filter(pass).length;
    const growth = ['p6', 'p7'].filter(pass).length;
    const chart = pass('p8');
    const debtRule = (id, screen, rule) => {
      if (negEq) return {id, screen, rule, shown: 'Negative equity', result: 'fail'};
      return {id, screen, rule, shown: fix(de, 2), result: judge(de, de >= 0 && de < 0.5 && ok(lde) && lde < 0.5)};
    };
    const classic = [
      {id: 'v1', screen: 'Value', rule: 'P/E under 15', shown: fix(s.pe, 1), result: judge(s.pe, s.pe > 0 && s.pe < 15)},
      {id: 'v2', screen: 'Value', rule: 'P/B under 2', shown: negEq ? 'Negative equity' : fix(s.pb, 2), result: negEq ? 'fail' : judge(s.pb, s.pb > 0 && s.pb < 2)},
      debtRule('v3', 'Value', 'Debt/equity under 0.5'),
      {id: 'v4', screen: 'Value', rule: 'Quick ratio over 1.5', shown: fix(s.quick, 2), result: judge(s.quick, s.quick > 1.5)},
      {id: 'q1', screen: 'Quality', rule: 'ROE over 15%', shown: pc(s.roe).replace('+', ''), result: judge(s.roe, s.roe > 0.15)},
      {id: 'q2', screen: 'Quality', rule: 'Net margin over 10%', shown: pc(s.netMargin).replace('+', ''), result: judge(s.netMargin, s.netMargin > 0.1)},
      {id: 'q3', screen: 'Quality', rule: 'EPS growth last year over 10%', shown: pc(s.epsGrowthYear), result: judge(s.epsGrowthYear, s.epsGrowthYear > 0.1)},
      debtRule('q4', 'Quality', 'Debt/equity under 0.5'),
      {id: 'g1', screen: 'Growth', rule: 'EPS growth last year over 25%', shown: pc(s.epsGrowthYear), result: judge(s.epsGrowthYear, s.epsGrowthYear > 0.25)},
      {id: 'g2', screen: 'Growth', rule: 'Quarterly EPS growth over 25%', shown: pc(s.epsGrowthQtr), result: judge(s.epsGrowthQtr, s.epsGrowthQtr > 0.25)},
      {id: 'g3', screen: 'Growth', rule: 'Quarterly sales growth over 25%', shown: pc(s.salesGrowthQtr), result: judge(s.salesGrowthQtr, s.salesGrowthQtr > 0.25)},
      {id: 'g4', screen: 'Growth', rule: 'ROE over 15%', shown: pc(s.roe).replace('+', ''), result: judge(s.roe, s.roe > 0.15)},
    ];
    return {
      rows, classic, finviz, growth, chart,
      verdict: finviz === 4 && growth === 2 ? (chart ? 'pass' : 'wait') : finviz === 4 ? 'nogrowth' : 'fail',
      psMargin: ok(s.ps) && ok(s.netMargin) && s.netMargin > 0 ? s.ps / s.netMargin : null,
    };
  }

  const ICON = {pass: ['✓', 'sx-yes', 'passes'], fail: ['✗', 'sx-no', 'misses'], none: ['–', 'sx-na', 'no number']};
  const ruleRow = (r) => {
    const [mark, cls, label] = ICON[r.result];
    return `<div class="sx-rule"><span class="${cls}" aria-label="${label}">${mark}</span><span>${esc(r.rule)}</span><span class="v">${esc(r.shown)}</span></div>`;
  };

  // ---------------------------------------------------------------- Stock page: the research brief
  function brief(p) {
    const s = p.m;
    const fin = p.profile.financial;
    const rows = [];
    const chipFor = {good: 'Good', ok: 'OK', weak: 'Weak'};
    const add = (id, label, text, grade, extra = {}) => {
      const has = text !== null && text !== undefined;
      const row = {id, label, trend: '', tone: '', inThesis: true, ...extra};
      const g = extra.grade || grade;
      row.text = has ? text : 'No data';
      row.grade = has ? g : 'na';
      row.chip = has ? extra.chip || chipFor[g] || '' : 'No data';
      if (!has) {
        row.trend = '';
        row.tone = '';
      }
      rows.push(row);
    };
    const finx = (extra) => (fin ? {...extra, grade: 'info', chip: 'Not graded', inThesis: false, trend: '', tone: ''} : extra);
    const cap = s.marketCap;
    const price = s.price;

    // Back-to-back quarters only, the newest ended within 200 days.
    const DAY = 864e5;
    const when = (r) => Date.parse(`${r.end}T00:00:00Z`);
    const run = [];
    for (const r of (p.quarters || []).filter((x) => ok(x.revenue))) {
      if (run.length) {
        const gap = (when(run[run.length - 1]) - when(r)) / DAY;
        if (gap < 75 || gap > 105) break;
      }
      run.push(r);
    }
    const q = run.length && (Date.now() - when(run[0])) / DAY <= 200 ? run : [];
    const qName = (r) => (r ? `the ${monthYear(r.end)} quarter` : '');
    const yoy = (i) => (q[i] && q[i + 4] && q[i + 4].revenue > 0 ? q[i].revenue / q[i + 4].revenue - 1 : null);
    const gm = (r) => (r && ok(r.grossProfit) && r.revenue > 0 ? r.grossProfit / r.revenue : null);
    const nm = (r) => (r && ok(r.netIncome) && r.revenue > 0 ? r.netIncome / r.revenue : null);
    const vsYear = (now, then, f, tol) => {
      if (!ok(now) || !ok(then)) return {};
      const tone = Math.abs(now - then) <= tol ? 'same' : now > then ? 'better' : 'worse';
      const word = {same: 'About the same as', better: 'Better than', worse: 'Worse than'}[tone];
      return {trend: `${word} a year earlier: ${f(now)} in ${qName(q[0])}, vs ${f(then)} in ${qName(q[4])}.`, tone};
    };

    // 1. The business
    const size = !ok(cap) ? '' : cap < 2e9 ? 'Small' : cap < 10e9 ? 'Mid-size' : cap < 200e9 ? 'Large' : 'Mega';
    add('size', 'Company size', money(cap), 'info', {chip: size, inThesis: false,
      trend: ok(cap) ? (cap < 5e9 ? "Under the 8-stock plan's $5B limit." : "Over the 8-stock plan's $5B limit: the plan buys companies this big only when a crash makes them cheap.") : ''});
    const g = s.grossMargin;
    add('gross', 'Gross margin', pct(g, 0), g >= 0.4 ? 'good' : g >= 0.2 ? 'ok' : 'weak', vsYear(gm(q[0]), gm(q[4]), (v) => pct(v, 1), 0.005));
    const b = s.beta;
    add('beta', 'Beta', ok(b) ? b.toFixed(2) : null, 'info', {inThesis: false,
      chip: !ok(b) ? '' : b < 0.8 ? 'Calmer than the market' : b <= 1.2 ? 'Moves with the market' : b <= 2 ? 'Swings more' : 'Swings a lot',
      trend: ok(b) ? `Over the past year, when the market moved 10%, this stock tended to move about ${Math.max(0, Math.round(b * 10))}%.` : ''});

    // 2. Debt and cash
    const netCash = s.netCash;
    const fcf = s.fcf;
    const payback = ok(netCash) && netCash < 0 && ok(fcf) && fcf > 0 ? -netCash / fcf : null;
    add('netcash', 'Net cash', ok(netCash) ? `${money(Math.abs(netCash))} net ${netCash >= 0 ? 'cash' : 'debt'}` : null,
      netCash >= 0 ? 'good' : payback !== null && payback <= 3 ? 'ok' : 'weak',
      finx({num: netCash,
        trend: !ok(netCash) ? '' : netCash >= 0 ? (s.debtFree ? 'No debt at all.' : 'More cash than debt.') : payback !== null ? `Free cash flow would pay it off in about ${payback.toFixed(1)} years.` : 'More debt than cash, and no free cash flow to pay it down.'}));
    const negEq = ok(s.equity) && s.equity <= 0;
    const de = s.debtEquity;
    add('debteq', 'Debt/equity', negEq ? 'Negative equity' : ok(de) ? de.toFixed(2) : null,
      negEq ? 'weak' : de < 0.5 ? 'good' : de < 1 ? 'ok' : 'weak',
      finx({num: de, trend: ok(de) && ok(s.debt) ? `Debt about ${money(s.debt)} against ${money(s.equity)} of shareholders' equity.` : ''}));
    const qr = s.quick;
    add('quick', 'Quick ratio', ok(qr) ? qr.toFixed(2) : null, qr >= 1.5 ? 'good' : qr >= 1 ? 'ok' : 'weak',
      finx({num: qr, trend: ok(qr) ? `About $${qr.toFixed(2)} of current assets, not counting inventory, for each $1 of bills due within a year.` : ''}));

    // 3. Cash flow
    const ocf = s.ocf;
    const capex = s.capex;
    const fcfMargin = ok(fcf) && ok(s.revenue) && s.revenue > 0 ? fcf / s.revenue : null;
    let fcfTrend = '';
    if (ok(ocf) && ok(capex)) {
      fcfTrend = ocf > 0 ? `Cash from running the business was ${money(ocf)}; about ${money(capex)} of it went into equipment and buildings.`
        : `Running the business used ${money(-ocf)} of cash${capex > 0 ? `, and it spent another ${money(capex)} on equipment and buildings` : ''}.`;
    }
    add('fcf', 'Free cash flow', ok(fcf) ? `${money(fcf)} a year${fcfMargin !== null ? ` · ${pct(fcfMargin, 0)} of sales` : ''}` : null,
      fcfMargin !== null ? (fcfMargin >= 0.1 ? 'good' : fcfMargin >= 0 ? 'ok' : 'weak') : fcf >= 0 ? 'ok' : 'weak',
      finx({num: fcf, trend: fcfTrend}));
    const noProfit = ok(s.netIncome) && s.netIncome <= 0;
    const conv = ok(fcf) && ok(s.netIncome) && s.netIncome > 0 ? fcf / s.netIncome : null;
    add('conv', 'Cash conversion', conv !== null ? `${conv < 0 ? MINUS : ''}${Math.abs(conv).toFixed(2)}×` : noProfit && ok(fcf) ? 'No profit to convert' : null,
      conv === null ? 'info' : conv >= 0.8 ? 'good' : conv >= 0.5 ? 'ok' : 'weak',
      finx({...(conv === null && noProfit ? {chip: 'Not applicable', inThesis: false} : {}),
        trend: conv === null ? '' : conv < 0 ? 'It reported a profit, but free cash flow was negative.' : `For each $1 of reported profit, about $${conv.toFixed(2)} arrived as free cash.`}));
    const pf = s.pfcf;
    const noFcf = !ok(pf) && ok(fcf) && fcf < 0;
    add('pfcf', 'Price to free cash flow', ok(pf) ? pf.toFixed(1) : noFcf ? 'No free cash flow' : null,
      !ok(pf) ? 'info' : pf < 15 ? 'good' : pf < 25 ? 'ok' : 'weak',
      finx({...(noFcf ? {chip: 'Not applicable', inThesis: false} : {}),
        trend: ok(pf) ? `You'd pay about ${pf.toFixed(0)} years of today's free cash flow for the whole company.` : ''}));

    // 4. Growth and profit
    const y0 = yoy(0);
    const y1 = yoy(1);
    const sq = ok(y0) ? y0 : s.salesGrowthQtr;
    let salesTrend = '';
    let salesTone = '';
    if (ok(y0) && ok(y1)) {
      salesTone = Math.abs(y0 - y1) <= 0.02 ? 'same' : y0 > y1 ? 'better' : 'worse';
      salesTrend = `${{same: 'Steady', better: 'Speeding up', worse: 'Slowing'}[salesTone]}: ${spct(y0)} in ${qName(q[0])}, vs ${spct(y1)} in ${qName(q[1])}.`;
    }
    if (ok(s.revenue) && ok(s.revenuePrev) && s.revenuePrev > 0) salesTrend += `${salesTrend ? ' ' : ''}Last 12 months: ${money(s.revenue)}, ${spct(s.revenue / s.revenuePrev - 1)} on the 12 months before.`;
    add('sales', 'Sales growth', spct(sq), sq >= 0.1 ? 'good' : sq >= 0 ? 'ok' : 'weak', {num: sq, trend: salesTrend, tone: salesTone});

    const ni = s.netIncome;
    const prevNi = s.netIncomePrev;
    let niTrend = '';
    let niTone = '';
    let niGrows = null;
    if (ok(ni) && ok(prevNi)) {
      if (prevNi > 0) {
        niGrows = ni >= prevNi;
        niTone = niGrows ? 'better' : 'worse';
        niTrend = `${niGrows ? 'Up' : 'Down'} ${pct(Math.abs(ni / prevNi - 1), 0)} on the 12 months before, when it made ${money(prevNi)}.`;
      } else if (ni > 0) {
        niGrows = true;
        niTone = 'better';
        niTrend = `Turned profitable: it lost ${money(-prevNi)} in the 12 months before.`;
      } else {
        niTone = ni > prevNi ? 'better' : 'worse';
        niTrend = `Losing ${ni > prevNi ? 'less' : 'more'} than in the 12 months before, when it lost ${money(-prevNi)}.`;
      }
    } else if (ok(s.earnGrowthQtr)) {
      niGrows = s.earnGrowthQtr >= 0;
      niTone = niGrows ? 'better' : 'worse';
      niTrend = `The latest quarter's profit was ${spct(s.earnGrowthQtr)} vs the same quarter a year earlier.`;
    }
    add('profit', 'Profit', ok(ni) ? `${money(ni)} a year` : null, ni <= 0 ? 'weak' : niGrows === false ? 'ok' : 'good', {num: ni, trend: niTrend, tone: niTone});
    const m = s.netMargin;
    add('netmargin', 'Net margin', pct(m, 1), m >= 0.1 ? 'good' : m >= 0 ? 'ok' : 'weak', vsYear(nm(q[0]), nm(q[4]), (v) => pct(v, 1), 0.005));
    const r = s.roe;
    add('roe', 'Return on equity', pct(r, 0), r >= 0.15 ? 'good' : r >= 0.08 ? 'ok' : 'weak',
      {trend: r > 0.4 ? 'Very high. That often comes from heavy debt, big buybacks or profits at a peak, so check the debt and cash-flow figures above.' : ''});

    // 6. Trading
    const dv = s.dollarVolume;
    add('liquidity', 'Dollars traded a day', ok(dv) ? `${money(dv)} a day` : null, dv >= 10e6 ? 'good' : dv >= 1e6 ? 'ok' : 'weak',
      {num: dv, trend: ok(s.avgVolume) ? `About ${(s.avgVolume / 1e6).toFixed(2)}M shares trade on a typical day.` : ''});

    // Figures the notes and the sell plan quote.
    add('price', 'Last price', ok(price) ? `$${price.toFixed(2)}` : null, 'info', {inThesis: false});
    add('target', '4× price', ok(price) ? `$${(price * 4).toFixed(2)}` : null, 'info', {inThesis: false});
    add('vs200', 'vs 200-day average', spct(s.vs200), 'info', {inThesis: false, num: s.vs200});
    add('pb', 'Price to book', ok(s.pb) ? s.pb.toFixed(2) : null, 'info', {inThesis: false});
    add('quarters', 'Quarterly history', q.length ? `${q.length} recent quarters` : null, 'info', {inThesis: false});

    // Insider trades (Form 4) in the last six months.
    const f4 = p.form4 || {};
    const n = f4.count || 0;
    const form4 = {
      text: n === 0 ? 'None in 6 months' : `${n} filing${n === 1 ? '' : 's'}, latest ${niceDate(f4.latest)}`,
      grade: 'info', chip: n === 0 ? 'Quiet' : 'Check: buys or sales?',
      trend: n === 0 ? 'No executive or director has reported a trade in six months.' : n === 1 ? ''
        : `${f4.days === 1 ? 'All filed on the same day' : `Filed on ${f4.days} different days`}. Filings bunched on one day are often yearly stock awards or planned sales, not buys.`,
      tone: '',
    };

    // Risk flags.
    const card = (id) => rows.find((x) => x.id === id) || {};
    const flags = new Set();
    if (fin) flags.add('bank');
    if (!fin && (card('netcash').grade === 'weak' || card('debteq').grade === 'weak')) flags.add('debt');
    if (!fin && ok(card('fcf').num) && card('fcf').num < 0) flags.add('burn');
    if (ok(card('profit').num) && card('profit').num < 0) flags.add('loss');
    if (ok(card('sales').num) && card('sales').num < 0) flags.add('shrink');
    if (p.profile.cyclical && ok(s.epsGrowthYear) && s.epsGrowthYear > 0.5 && ok(s.pe) && s.pe < 10) flags.add('peak');
    if (ok(s.vs200) && s.vs200 < -0.2) flags.add('falling');
    if (ok(dv) && dv < 1e6) flags.add('thin');
    if (ok(b) && b > 2) flags.add('wild');
    if (ok(s.ps) && s.ps > 10) flags.add('pricey');
    if (!fin && ok(qr) && qr < 1) flags.add('tight');
    const CARDS = ['size', 'gross', 'beta', 'netcash', 'debteq', 'quick', 'fcf', 'conv', 'pfcf', 'sales', 'profit', 'netmargin', 'roe', 'liquidity'];
    if (rows.filter((x) => CARDS.includes(x.id) && x.grade === 'na').length >= 5) flags.add('gaps');
    if (!q.length) flags.add('noq');
    if (![...flags].some((f) => f !== 'bank' && f !== 'noq')) flags.add('none');
    return {rows, byId: Object.fromEntries(rows.map((x) => [x.id, x])), form4, flags};
  }

  // ---------------------------------------------------------------- Stock page: price series
  function series(p) {
    const days = (state.data && state.data.days) || [];
    const closes = p.closes || [];
    const n = Math.min(days.length, closes.length);
    const off = closes.length - n;
    const pts = [];
    const seen = [];
    let sum50 = 0;
    let sum200 = 0;
    for (let i = 0; i < n; i += 1) {
      const c = closes[off + i];
      if (!ok(c)) continue;
      seen.push(c);
      sum50 += c;
      sum200 += c;
      if (seen.length > 50) sum50 -= seen[seen.length - 51];
      if (seen.length > 200) sum200 -= seen[seen.length - 201];
      pts.push({date: days[days.length - n + i], c, a50: seen.length >= 50 ? sum50 / 50 : null, a200: seen.length >= 200 ? sum200 / 200 : null});
    }
    return pts.slice(-252);
  }

  function trendLabel(last) {
    if (!last || last.a200 === null) return 'Too new for a 200-day average';
    if (last.c > last.a200) return last.a50 !== null && last.c > last.a50 ? 'Uptrend' : 'Pullback in an uptrend';
    return last.a50 !== null && last.c > last.a50 ? 'Bouncing, still under its 200-day' : 'Downtrend';
  }

  // A plain-SVG line chart: price with its 50- and 200-day averages, a crosshair and a tooltip.
  function drawChart(el, pts) {
    if (!el) return;
    const W = el.clientWidth;
    const H = el.clientHeight || 260;
    if (!pts.length || W < 80) {
      el.innerHTML = '<p class="sx-note">No price history yet.</p>';
      return;
    }
    const vals = pts.flatMap((q) => [q.c, q.a50, q.a200]).filter(ok);
    let lo = Math.min(...vals);
    let hi = Math.max(...vals);
    if (hi === lo) {
      hi *= 1.05;
      lo *= 0.95;
    }
    const raw = (hi - lo) / 4;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((k) => k >= raw) || raw;
    const y0 = Math.floor(lo / step) * step;
    const y1 = Math.ceil(hi / step) * step;
    const ticks = [];
    for (let v = y0; v <= y1 + step / 2; v += step) ticks.push(Number(v.toPrecision(12)));
    const fmtY = (v) => `$${v >= 1000 ? Math.round(v).toLocaleString('en-US') : v >= 10 ? v.toFixed(0) : v.toFixed(2)}`;
    const left = Math.max(...ticks.map((v) => fmtY(v).length)) * 6.6 + 10;
    const right = 56;
    const top = 8;
    const bottom = 24;
    const x = (i) => left + (i / Math.max(1, pts.length - 1)) * (W - left - right);
    const y = (v) => top + (1 - (v - y0) / (y1 - y0)) * (H - top - bottom);
    const path = (key) => {
      let d = '';
      let pen = false;
      pts.forEach((q, i) => {
        if (!ok(q[key])) {
          pen = false;
          return;
        }
        d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(q[key]).toFixed(1)}`;
        pen = true;
      });
      return d;
    };
    const parts = [];
    for (const v of ticks) {
      parts.push(`<line x1="${left}" x2="${W - right}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="var(--chart-grid)" />`);
      parts.push(`<text x="${left - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${esc(fmtY(v))}</text>`);
    }
    // Month labels: every month, or every second or third on narrow screens.
    const every = W < 420 ? 3 : W < 700 ? 2 : 1;
    let lastMonth = '';
    let count = 0;
    pts.forEach((q, i) => {
      const mth = q.date.slice(0, 7);
      if (mth === lastMonth) return;
      lastMonth = mth;
      if (i === 0) return;
      count += 1;
      if (count % every) return;
      const xi = x(i);
      if (xi < left + 14 || xi > W - right - 14) return;
      const label = q.date.slice(5, 7) === '01' ? `${MONTHS[0]} '${q.date.slice(2, 4)}` : MONTHS[Number(q.date.slice(5, 7)) - 1];
      parts.push(`<text x="${xi.toFixed(1)}" y="${H - 6}" text-anchor="middle">${label}</text>`);
    });
    parts.push(`<path d="${path('a200')}" fill="none" stroke="var(--series-3)" stroke-width="2" stroke-dasharray="7 4" stroke-linejoin="round" />`);
    parts.push(`<path d="${path('a50')}" fill="none" stroke="var(--series-2)" stroke-width="2" stroke-dasharray="3 3" stroke-linejoin="round" />`);
    parts.push(`<path d="${path('c')}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round" />`);
    // Direct labels at the right end, nudged apart so they don't overlap.
    const last = pts[pts.length - 1];
    const labels = [['c', 'Price'], ['a50', '50-day'], ['a200', '200-day']].filter(([k]) => ok(last[k])).map(([k, t]) => ({t, y: y(last[k])}));
    labels.sort((a, c) => a.y - c.y);
    for (let i = 1; i < labels.length; i += 1) labels[i].y = Math.max(labels[i].y, labels[i - 1].y + 13);
    const over = labels.length ? labels[labels.length - 1].y - (H - bottom) : 0;
    if (over > 0) labels.forEach((l) => (l.y -= over));
    for (const l of labels) parts.push(`<text class="lab" x="${W - right + 6}" y="${(l.y + 4).toFixed(1)}">${l.t}</text>`);
    parts.push(`<line class="cross" x1="0" x2="0" y1="${top}" y2="${H - bottom}" stroke="var(--color-fg-muted)" stroke-width="1" visibility="hidden" />`);
    parts.push(`<circle class="dot" r="4" fill="var(--series-1)" stroke="var(--color-panel)" stroke-width="2" visibility="hidden" />`);
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Daily closing price over the last year with its 50-day and 200-day averages">${parts.join('')}</svg><div class="sx-tip"></div>`;
    const svg = $('svg', el);
    const tip = $('.sx-tip', el);
    const cross = $('.cross', el);
    const dot = $('.dot', el);
    const move = (ev) => {
      const box = svg.getBoundingClientRect();
      const mx = ev.clientX - box.left;
      const i = Math.max(0, Math.min(pts.length - 1, Math.round(((mx - left) / (W - left - right)) * (pts.length - 1))));
      const q = pts[i];
      const xi = x(i);
      cross.setAttribute('x1', xi);
      cross.setAttribute('x2', xi);
      cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', xi);
      dot.setAttribute('cy', y(q.c));
      dot.setAttribute('visibility', 'visible');
      tip.innerHTML = `<b>${esc(niceDate(q.date))}</b><br>Price ${esc(price$(q.c))}${ok(q.a50) ? `<br>50-day ${esc(price$(q.a50))}` : ''}${ok(q.a200) ? `<br>200-day ${esc(price$(q.a200))}` : ''}`;
      tip.style.display = 'block';
      const tw = tip.offsetWidth;
      tip.style.left = `${Math.max(0, xi + 12 + tw > W ? xi - tw - 12 : xi + 12)}px`;
      tip.style.top = `${Math.max(0, Math.min(H - tip.offsetHeight, y(q.c) - 44))}px`;
    };
    const leave = () => {
      tip.style.display = 'none';
      cross.setAttribute('visibility', 'hidden');
      dot.setAttribute('visibility', 'hidden');
    };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerdown', move);
    svg.addEventListener('pointerleave', leave);
  }

  // ---------------------------------------------------------------- Stock page: HTML
  const LIST_NAMES = {eight: '8-stock plan', finviz: 'Finviz screen', overlap: 'Best overlap', value: 'Value', quality: 'Quality', growth: 'Growth'};
  const brCard = (c, name, mean, good) => `<div class="br-card"><div class="br-top"><span class="br-name">${name}</span><b class="br-g ${esc(c.grade)}">${esc(c.chip)}</b></div>`
    + `<p class="br-val">${esc(c.text)}</p><p class="br-trend ${esc(c.tone || '')}">${esc(c.trend || '')}</p><p class="br-mean">${mean}</p><p class="br-good">${good}</p></div>`;

  function quarterTable(p) {
    const qs = (p.quarters || []).filter((r) => ok(r.revenue) || ok(r.eps));
    if (!qs.length) return '<p class="sx-p">No quarterly results in its SEC data.</p>';
    const ago = (r, key) => {
      const t = Date.parse(r.end);
      const prev = qs.find((x) => {
        const d = (t - Date.parse(x.end)) / 864e5;
        return d >= 350 && d <= 380;
      });
      if (!prev || !ok(r[key]) || !ok(prev[key]) || prev[key] === 0) return null;
      return (r[key] - prev[key]) / Math.abs(prev[key]);
    };
    const big = qs.some((r) => Math.abs(r.revenue || 0) >= 1e9);
    const unit = big ? 1e9 : 1e6;
    const cls = (v) => (ok(v) ? (v > 0 ? 'sx-up' : v < 0 ? 'sx-down' : '') : '');
    const body = qs.slice(0, 8).map((r) => {
      const gs = ago(r, 'revenue');
      const ge = ago(r, 'eps');
      return `<tr><td>${esc(monthYear(r.end))}</td><td>${ok(r.revenue) ? esc(fmt(r.revenue / unit, big ? 'n2' : 'n0')) : '—'}</td><td class="${cls(gs)}">${esc(spct(gs) || '—')}</td>`
        + `<td>${ok(r.eps) ? esc(fmt(r.eps, 'n2')) : '—'}</td><td class="${cls(ge)}">${esc(spct(ge) || '—')}</td></tr>`;
    }).join('');
    return `<div class="scroll"><table class="sx-tbl"><thead><tr><th>Quarter</th><th>Sales ${big ? '$B' : '$M'}</th><th>Change</th><th>EPS $</th><th>Change</th></tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function trackRecord(p) {
    const ys = (p.years || []).filter((r) => ok(r.revenue)).slice(0, 6).reverse();
    if (!ys.length) return {table: '<p class="sx-p">No yearly results in its SEC data.</p>', line: ''};
    const big = ys.some((r) => Math.abs(r.revenue) >= 1e9);
    const unit = big ? 1e9 : 1e6;
    const body = ys.map((r) => {
      const margin = ok(r.netIncome) && r.revenue > 0 ? (r.netIncome / r.revenue) * 100 : null;
      return `<tr><td>${esc(monthYear(r.end))}</td><td>${esc(fmt(r.revenue / unit, big ? 'n2' : 'n0'))}</td><td class="${r.netIncome < 0 ? 'sx-down' : ''}">${ok(r.netIncome) ? esc(fmt(r.netIncome / unit, big ? 'n2' : 'n0')) : '—'}</td><td>${esc(fmt(margin, 'n1'))}</td></tr>`;
    }).join('');
    const table = `<div class="scroll"><table class="sx-tbl"><thead><tr><th>Year ended</th><th>Sales ${big ? '$B' : '$M'}</th><th>Profit ${big ? '$B' : '$M'}</th><th>Margin %</th></tr></thead><tbody>${body}</tbody></table></div>`;
    let line = '';
    if (ys.length >= 2) {
      const a = ys[0];
      const z = ys[ys.length - 1];
      const n = (Date.parse(z.end) - Date.parse(a.end)) / (365.25 * 864e5);
      const cagr = (u, v) => (ok(u) && ok(v) && u > 0 && v > 0 && n > 0.5 ? ((v / u) ** (1 / n) - 1) * 100 : null);
      const sc = cagr(a.revenue, z.revenue);
      const pcg = cagr(a.netIncome, z.netIncome);
      line = `From the year ended ${monthYear(a.end)} to the year ended ${monthYear(z.end)}, sales grew ${esc(fmt(sc, 'n1'))}% a year and net income ${esc(fmt(pcg, 'n1'))}% a year.`;
    }
    return {table, line};
  }

  function linksHTML(p) {
    const t = p.ticker;
    const cik = p.cik;
    const f = p.filings || {};
    const links = [];
    if (f.k10 && f.k10.url) links.push([f.k10.url, `Latest 10-K (${niceDate(f.k10.date)})`]);
    if (f.q10 && f.q10.url) links.push([f.q10.url, `Latest 10-Q (${niceDate(f.q10.date)})`]);
    links.push([`https://www.sec.gov/edgar/browse/?CIK=${cik}`, 'All SEC filings']);
    links.push([`https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${cik}&type=4&dateb=&owner=include&count=40`, 'Insider trades, Form 4 (SEC)']);
    links.push([`https://finviz.com/quote.ashx?t=${encodeURIComponent(t.replace('.', '-'))}`, 'Finviz page']);
    links.push([`https://robinhood.com/stocks/${encodeURIComponent(t)}`, 'Open in Robinhood']);
    return `<div class="sx-links">${links.map(([href, text]) => `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(text)}</a>`).join('')}</div>`;
  }

  function aboutHTML(p) {
    const s = p.m;
    const pr = p.profile || {};
    const site = pr.website ? (/^https?:\/\//.test(pr.website) ? pr.website : `https://${pr.website}`) : '';
    const facts = [
      ['Industry', esc(pr.industry || '—')],
      ['Sector', esc(pr.sector || '—')],
      ['Headquarters', esc(pr.hq || '—')],
      ['Fiscal year ends', esc(pr.fyEnd || '—')],
      ['Listed on', esc(p.exchange || '—')],
      ['52-week range', ok(s.low52) && ok(s.high52) ? `${esc(price$(s.low52))} to ${esc(price$(s.high52))}` : '—'],
      ['Dividend yield (12 months)', !ok(s.dividendYield) ? '—' : s.dividendYield === 0 ? 'None' : `${esc(fmt(s.dividendYield * 100, 'n2'))}%`],
      ['Shares outstanding', ok(s.shares) ? `${esc(fmt(s.shares / 1e6, 'n0'))}M` : '—'],
    ];
    if (site) facts.push(['Website', `<a href="${esc(site)}" target="_blank" rel="noopener">${esc(pr.website)}</a>`]);
    return `<div class="sx-facts">${facts.map(([k, v]) => `<div><span>${esc(k)}</span><span>${v}</span></div>`).join('')}</div>`;
  }

  function stockHTML(p) {
    const s = p.m;
    const pr = p.profile || {};
    const pts = series(p);
    const lastPt = pts[pts.length - 1];
    const label = trendLabel(lastPt);
    const move = s.change > 0 ? 'sx-up' : s.change < 0 ? 'sx-down' : '';
    const head = `<div class="sx-sh"><span class="tk">${esc(p.ticker)}</span><span class="nm">${esc(p.name)}</span></div>`
      + `<p class="sx-p"><span class="px">${esc(price$(s.price))}</span> <span class="${move}">${esc(fmt(ok(s.change) ? s.change * 100 : null, 'sgn1'))}%</span> on ${esc(niceDate(s.priceDate))}`
      + `${ok(s.marketCap) ? ` · market cap ${esc(money(s.marketCap))}` : ''}${pr.sector ? ` · ${esc(pr.sector)}` : ''}</p>`
      + (p.lists && p.lists.length ? `<ul class="sx-on" aria-label="Screens this stock passes">${p.lists.map((l) => `<li>${esc(LIST_NAMES[l] || l)}</li>`).join('')}</ul>` : '')
      + (p.notListed ? `<p class="sx-notice"><b>Not in the screens:</b> ${esc(p.notListed)}</p>` : '');
    const chart = `<h2 class="sx-h2">Price over the last year</h2>`
      + '<ul class="sx-legend" aria-hidden="true"><li><span class="sx-sw s1"></span>Price</li><li><span class="sx-sw s2"></span>50-day average</li><li><span class="sx-sw s3"></span>200-day average</li></ul>'
      + '<div class="sx-fig" id="chart"></div>'
      + '<p class="sx-note">Above a rising 200-day average usually means a long-term uptrend. O\'Neil preferred stocks near their highs over ones that keep falling.</p>';
    const trendLine = `<p class="sx-p"><b>${esc(label)}</b>. Last close ${esc(price$(s.price))}, which is ${esc(fmt(ok(s.vs200) ? s.vs200 * 100 : null, 'sgn0'))}% vs its 200-day average, ${esc(fmt(ok(s.vs50) ? s.vs50 * 100 : null, 'sgn0'))}% vs its 50-day average and ${esc(fmt(ok(s.fromHigh) ? s.fromHigh * 100 : null, 'sgn0'))}% from its 52-week high of ${esc(price$(s.high52))}. RSI ${esc(fmt(s.rsi, 'n0'))}.</p>`;

    const noFundamentals = p.noFacts || !p.usd || (!ok(s.revenue) && !ok(s.netIncome) && !ok(s.equity));
    if (noFundamentals) {
      return head + (p.notListed ? '' : '<p class="sx-notice">There are no SEC financial figures for this company in the format this site reads, so only its price is shown.</p>')
        + chart + trendLine + `<h2 class="sx-h2">Filings and links</h2>${linksHTML(p)}<h2 class="sx-h2">About the company</h2>${aboutHTML(p)}`;
    }

    const c = checklist(s);
    const verdicts = {
      pass: '<b>Passes all of it.</b> Cheap, light on debt, profitable, growing, and the chart isn\'t falling. That makes it a candidate to research, not a buy signal.',
      wait: '<b>The numbers pass, but the chart doesn\'t.</b> It\'s below its 200-day average. The chart is the final go-ahead, so by this rule it waits until the price stops falling, even if today\'s dip looks tempting.',
      nogrowth: '<b>Cheap, but not growing enough.</b> It passes the Finviz screen but misses a growth check. That can be a value trap: a stock that\'s cheap because the business is shrinking.',
      fail: '<b>Fails the valuation step.</b> It misses at least one rule of the Finviz screen, so by this method it isn\'t cheap enough or safe enough yet, however good the story sounds.',
    };
    const byId = (id) => c.rows.find((r) => r.id === id);
    const group = (title, ids, score) => `<div class="sx-grp"><h3><span>${title}</span>${score === undefined ? '' : `<b>${score}</b>`}</h3>${ids.map((id) => ruleRow(byId(id))).join('')}</div>`;
    const checklistHTML = `<h2 class="sx-h2">Investing 102 checklist</h2>`
      + '<p class="sx-p">Valuation first, whatever the sector or the hype. Then growth. Then the chart as the final go-ahead. ✓ passes, ✗ misses, – means there\'s no number for it in the SEC data.</p>'
      + `<p class="sx-verdict">${verdicts[c.verdict]}</p>`
      + '<div class="sx-checks">'
      + group('Valuation (the Finviz screen)', ['p1', 'p2', 'p3', 'p4', 'p5'], `${c.finviz}/4`)
      + group('Growth', ['p6', 'p7'], `${c.growth}/2`)
      + `<div class="sx-grp"><h3><span>Chart: the final go-ahead</span></h3>${ruleRow(byId('p8'))}<div class="sx-rule"><span class="sx-na">·</span><span>From its 52-week high</span><span class="v">${esc(fmt(ok(s.fromHigh) ? s.fromHigh * 100 : null, 'sgn0'))}%</span></div></div>`
      + '</div>'
      + `<p class="sx-p">P/S ÷ net margin: <b>${esc(fmt(c.psMargin, 'n1'))}</b>. That's roughly the P/E, because P/S ignores how much of each sale becomes profit. A P/S under 2 with a thin margin can still mean paying 25 times earnings or more.</p>`
      + (pr.cyclical ? `<p class="sx-watch">Cyclical business (${esc(pr.industry || pr.sector)}). Profits in this line of work rise and fall with the economy and with prices like oil, metals or chips, so cheap ratios can mean profits are at a peak. Check the yearly record further down before trusting them.</p>` : '')
      + trendLine;

    const classicGroup = (screen, title) => {
      const rows = c.classic.filter((r) => r.screen === screen);
      return `<div class="sx-grp"><h3><span>${title}</span><b>${rows.filter((r) => r.result === 'pass').length}/4</b></h3>${rows.map(ruleRow).join('')}</div>`;
    };
    const classicHTML = '<h2 class="sx-h2">The three classic screens</h2>'
      + '<p class="sx-p">How this stock does on the four rules of each of the three classic screens. ✓ passes, ✗ misses, – means there\'s no number for it (a company losing money has no P/E).</p>'
      + `<div class="sx-checks">${classicGroup('Value', 'Value (Graham)')}${classicGroup('Quality', 'Quality (Buffett)')}${classicGroup('Growth', 'Growth (O\'Neil)')}</div>`;

    const e = p.earnings || {};
    const away = e.next ? daysUntil(e.next) : null;
    const basis = e.basis === 'release' ? 'its past earnings releases' : 'its past 10-Q and 10-K filings';
    const earningsHTML = '<h2 class="sx-h2">Earnings: the last eight quarters</h2>'
      + `<p class="sx-p">${e.last ? `Last report: <b>${esc(niceDate(e.last))}</b>. ` : ''}${e.next ? `Next report: <b>around ${esc(niceDate(e.next))}</b>, about ${esc(fmt(away, 'n0'))} days away. That's an estimate from the dates of ${basis}, so check the company's investor page for the exact day.` : 'No estimate for the next report date.'}</p>`
      + quarterTable(p)
      + '<p class="sx-note">Quarters are named by the month they ended. Change compares each quarter with the same quarter a year earlier. Sales and diluted EPS come from each 10-Q and 10-K; a fourth quarter is the full year minus the first three, so its EPS can be off by a cent or two.</p>';

    const tr = trackRecord(p);
    const trackHTML = '<h2 class="sx-h2">Yearly track record</h2>'
      + (tr.line ? `<p class="sx-p">${tr.line}</p>` : '')
      + tr.table
      + '<p class="sx-note">The quality screen asks for 10%+ yearly earnings growth over five years. The screen itself uses last year\'s growth, so use this table to check the longer record. A growth rate shows “—” when the first year was a loss. Net income is shown; share buybacks can make earnings per share grow a little faster.</p>';

    const g = s.epsGrowthYear;
    const years = ok(g) && g > 0 ? Math.log(4) / Math.log(1 + g) : null;
    const small = ok(s.marketCap) ? s.marketCap < 5e9 : null;
    const eightHTML = '<h2 class="sx-h2">The 8-stock test</h2>'
      + (small === true ? `<p class="sx-p">Market cap ${esc(money(s.marketCap))}, under the plan's $5B limit, so it fits the small-company rule.</p>`
        : small === false ? `<p class="sx-p">Market cap ${esc(money(s.marketCap))}, over the plan's $5B limit. The plan takes companies this big only in a crash, when they're undervalued.</p>` : '')
      + `<p class="sx-p">A 4× from the last price of ${esc(price$(s.price))} would be <b>${esc(price$(ok(s.price) ? s.price * 4 : null))}</b>. Getting there takes about 59% a year over 3 years, or 32% a year over 5.</p>`
      + (!ok(g) ? '<p class="sx-p">There\'s no yearly EPS growth in its SEC data, so check the yearly record above.</p>'
        : g > 0 ? `<p class="sx-p">At last year's EPS growth of ${esc(fmt(g * 100, 'sgn0'))}%, earnings would 4× in about ${esc(fmt(years, 'n1'))} years if that pace held. Fast growth rarely lasts, so treat this as a best case.</p>`
          : '<p class="sx-p">Its earnings didn\'t grow last year, so a 4× would need a turnaround or investors paying a much higher P/E.</p>')
      + '<p class="sx-note">The plan\'s sizing: 1/8 of your portfolio in each pick, which is $1,250 on $10K or $12,500 on $100K. Its sell rule: when a pick goes up 4×, sell it and put the whole amount into your next pick. Write that price down before you buy.</p>';

    const B = brief(p);
    const k = B.byId;
    const risk = (id, html) => (B.flags.has(id) ? `<li>${html}</li>` : '');
    const thesis = (kind) => {
      const items = B.rows.filter((r) => r.inThesis && r.grade === kind);
      return items.length ? items.map((r) => `<li><b>${esc(r.label)}</b>: ${esc(r.text)}</li>`).join('') : '<li>None</li>';
    };
    const briefHTML = '<h2 class="sx-h2">Before you buy: the research, done for you</h2>'
      + '<p class="sx-p">The before-you-buy checklist, answered from the company\'s own SEC filings. Each figure says what it means, what counts as good, and whether it got better or worse over the past year.</p>'
      + '<p class="br-key" aria-label="Grade key"><b class="br-g good">Good</b><b class="br-g ok">OK</b><b class="br-g weak">Weak</b><b class="br-g info">Context</b><b class="br-g na">No data</b></p>'
      + (B.flags.has('bank') ? `<p class="sx-watch"><b>This is a financial company</b>: a bank, broker, insurer, lender or payments firm. Many of them borrow and lend as their business, so their debt, cash and cash-flow figures don't mean what they do elsewhere, and they're shown here without grades. Judge them by profit, return on equity and price to book instead. Its price to book is <b>${esc(k.pb.text)}</b>; banks often trade at 1 to 2 times book, and under 1 can mean a bargain or trouble.</p>` : '')
      + '<h3 class="br-h3">1. What kind of business it is</h3><p class="br-why">What it does is described in Item 1 of its latest 10-K (linked below). These numbers show what kind of business it is.</p><div class="br-cards">'
      + brCard(k.size, 'Company size (market cap)', 'The share price times the number of shares: what the whole company is worth on the market.', '<b>Small</b> is under $2B, <b>mid-size</b> $2–10B, <b>large</b> $10–200B and <b>mega</b> above that. Smaller companies can grow faster but are riskier.')
      + brCard(k.gross, 'Gross margin', 'What\'s left from each $1 of sales after paying to make the product. It tells you what kind of business this is.', '<b>Good:</b> over 40%, often a sign of a brand, patents or software. <b>OK:</b> 20–40%. <b>Weak:</b> under 20%, typical of metals, energy and retail. Compare it with similar companies.')
      + brCard(k.beta, 'Beta: how much it swings', 'How much the stock has moved compared with the whole market over the past year. 1 means it moves with the market; 2 means twice as much, up and down.', '<b>Neither good nor bad.</b> A high beta means bigger drops in a sell-off, which is why many investors hold less of a high-beta stock.')
      + '</div><h3 class="br-h3">2. Debt and cash: could it survive a bad year?</h3><p class="br-why">The ideal is a clean balance sheet, with more cash than debt. A company like that can get through a bad year without borrowing or selling new shares. These come from the latest balance sheet, so they show where it stands now, not a trend.</p><div class="br-cards">'
      + brCard(k.netcash, 'Net cash: cash minus debt', 'The cash and short-term investments a company holds minus everything it owes lenders, from its latest balance sheet. Leases aren\'t counted as debt here.', '<b>Good:</b> more cash than debt, the ideal. <b>OK:</b> net debt that about 3 years of free cash flow could repay. <b>Weak:</b> more debt than that.')
      + brCard(k.debteq, 'Debt/equity', 'Debt divided by shareholders\' equity, which is what the company owns minus what it owes. It shows how much of the business lenders fund compared with the owners.', '<b>Good:</b> under 0.5, the limit in these screens. <b>OK:</b> 0.5–1. <b>Weak:</b> over 1, or negative equity.')
      + brCard(k.quick, 'Quick ratio', 'Current assets minus inventory, divided by bills due within a year. Can it pay them without selling inventory or borrowing?', '<b>Good:</b> over 1.5 (Graham\'s test). <b>OK:</b> 1–1.5. <b>Weak:</b> under 1.')
      + '</div><h3 class="br-h3">3. Cash flow: is the profit real cash?</h3><p class="br-why">Profit is an accounting figure; cash is what actually came in. A company can report a profit and still run short of cash, so this is the 10-K check most beginners skip.</p><div class="br-cards">'
      + brCard(k.fcf, 'Free cash flow (last 12 months)', 'Cash from running the business, minus what it spent on equipment and buildings. It\'s the money left to repay debt, buy back shares, pay dividends or grow.', '<b>Good:</b> positive and over 10% of sales. <b>OK:</b> positive but under 10%. <b>Weak:</b> negative, so the company is burning cash.')
      + brCard(k.conv, 'Cash conversion: free cash ÷ profit', 'How much of the reported profit actually arrived as cash. Profit can include sales that customers haven\'t paid for yet; cash can\'t.', '<b>Good:</b> 0.8 or more. <b>OK:</b> 0.5–0.8, common while a company spends to grow. <b>Weak:</b> under 0.5, so find out why.')
      + brCard(k.pfcf, 'Price to free cash flow', 'Market value divided by a year of free cash flow. It\'s like the P/E, but it uses cash instead of accounting profit.', '<b>Good:</b> under 15. <b>OK:</b> 15–25. <b>Weak:</b> over 25, or no free cash flow.')
      + '</div><h3 class="br-h3">4. Growth and profit: getting better or worse?</h3><p class="br-why">Investing 102: revenue growth is what investors pay for, and a company that loses money has no earnings to value. Growth that speeds up is better than growth that slows, so each figure is compared with a year earlier.</p>'
      + (B.flags.has('noq') ? '<p class="sx-note">There\'s no recent quarter-by-quarter history in this company\'s SEC data, so the comparisons below use its latest year-over-year figures, and some have none.</p>' : '')
      + '<div class="br-cards">'
      + brCard(k.sales, 'Sales growth (latest quarter vs a year earlier)', 'Sales in the latest quarter compared with the same quarter a year earlier. Comparing with the same quarter removes seasonal swings, like holiday shopping.', '<b>Good:</b> over 10%. <b>OK:</b> 0–10%. <b>Weak:</b> shrinking.')
      + brCard(k.profit, 'Profit (net income)', 'What\'s left after every cost, interest payment and tax, over the last 12 months.', '<b>Good:</b> profitable and growing. <b>OK:</b> profitable but shrinking. <b>Weak:</b> losing money.')
      + brCard(k.netmargin, 'Net margin', 'Cents of profit kept from each $1 of sales. A rising margin means the business is getting more efficient or can charge more.', '<b>Good:</b> over 10%. <b>OK:</b> 0–10%. <b>Weak:</b> negative.')
      + brCard(k.roe, 'Return on equity (ROE)', 'A year\'s profit divided by shareholders\' equity, the owners\' money in the business. It shows how well management turns that money into more profit, and it\'s one of Buffett\'s favourite signs of a great business.', '<b>Good:</b> over 15%. <b>OK:</b> 8–15%. <b>Weak:</b> under 8%.')
      + '</div><h3 class="br-h3">5. Insider trades: are insiders on your side?</h3><p class="br-why">Insiders buying with their own money can be a strong signal. Every trade by an executive or director is reported on a Form 4 within two business days.</p><div class="br-cards">'
      + brCard(B.form4, 'Insider trades in the last 6 months', 'The number of Form 4 filings for this company over the past six months.', '<b>What to look for:</b> open-market buys, especially by several insiders at once. This count includes every kind of Form 4, so tap “Insider trades, Form 4” below to see which were buys. Sales, option exercises and stock grants are common and mean much less.')
      + '</div><h3 class="br-h3">6. Trading: can you get in and out easily?</h3><div class="br-cards">'
      + brCard(k.liquidity, 'Dollars traded a day', 'The average number of shares traded a day over the last 30 trading days, times the price. It shows how easily you can buy or sell without moving the price.', '<b>Good:</b> over $10M a day. <b>OK:</b> $1–10M. <b>Weak:</b> under $1M. With thin trading, use limit orders and expect a wider gap between the buy and sell prices.')
      + '</div><h3 class="br-h3">7. Risks to know</h3><ul class="br-risks">'
      + risk('debt', '<b>Heavy debt.</b> It owes more than its cash flow can comfortably carry. In a bad year, lenders get paid before shareholders.')
      + risk('burn', '<b>Burning cash.</b> Free cash flow is negative, so it may need to borrow or sell new shares. New shares dilute you: each share you own becomes a smaller slice of the company.')
      + risk('loss', '<b>Losing money.</b> A company with no profit has no earnings to value, so this method avoids it.')
      + risk('shrink', '<b>Sales are shrinking.</b> A cheap price on a shrinking business can be a value trap.')
      + risk('peak', '<b>Profits may be at a cyclical peak.</b> A company in a cyclical business, with fast-rising earnings and a low P/E. Profits like that can fall as fast as they rose.')
      + risk('falling', '<b>The stock is falling hard.</b> It\'s more than 20% below its 200-day average. This method doesn\'t buy a stock that\'s crashing: the chart is the final go-ahead.')
      + risk('thin', '<b>Thinly traded.</b> Under $1M changes hands a day, so your own order can move the price. Use limit orders.')
      + risk('wild', '<b>Very volatile.</b> Its beta is above 2, so it has tended to move more than twice as much as the market, both ways.')
      + risk('pricey', '<b>Priced for perfection.</b> At a P/S above 10, the price already assumes years of fast growth. Any slowdown can hit it hard.')
      + risk('tight', '<b>Short on near-term cash.</b> The quick ratio is under 1, so it relies on selling inventory or borrowing to pay bills due within a year.')
      + risk('gaps', '<b>Lots of missing data.</b> Many of this company\'s numbers aren\'t in its SEC data in a form this site reads, so read its latest 10-Q before trusting this page.')
      + risk('none', 'No red flags in these numbers. That alone doesn\'t make it a buy: check the valuation and the chart above, and the 10-K\'s risk factors.')
      + '</ul><p class="sx-note">Numbers can\'t show everything. The risk factors in the latest 10-K (link below) cover lawsuits, big customers, competition and regulation.</p>'
      + '<h3 class="br-h3">8. Your thesis, size and sell plan</h3>'
      + `<div class="br-two"><div><h4 class="br-h4">What looks strong</h4><ul class="br-pts">${thesis('good')}</ul></div><div><h4 class="br-h4">What looks weak</h4><ul class="br-pts">${thesis('weak')}</ul></div></div>`
      + '<p class="sx-p"><b>Position size:</b> the 8-stock plan puts 1/8 of the portfolio in each pick, and never goes all-in on one stock.</p>'
      + `<p class="sx-p"><b>Taking profits:</b> the plan's sell price is 4× what you pay. From the last price of ${esc(k.price.text)}, that's <b>${esc(k.target.text)}</b>. Write it down before you buy.</p>`
      + '<p class="sx-p"><b>Rethink or sell sooner if the story breaks:</b></p><ul class="br-pts">'
      + `<li>Sales start shrinking. Latest growth: ${esc(k.sales.text)}.</li>`
      + (B.flags.has('bank') ? `<li>Profit starts falling. Now: ${esc(k.profit.text)}, with a return on equity of ${esc(k.roe.text)}.</li>`
        : `<li>Free cash flow turns negative. Now: ${esc(k.fcf.text)}.</li><li>Debt grows past its cash. Now: ${esc(k.netcash.text)}.</li>`)
      + `<li>The price falls more than 20% below its 200-day average. Now: ${esc(k.vs200.text)}.</li></ul>`
      + `<p class="br-template">Write your thesis in one line before you buy: “I'm buying ${esc(p.ticker)} because ___. I'll sell at the 4× price, or sooner if ___.”</p>`
      + linksHTML(p);

    const asOf = `<p class="sx-note">Financial figures through the quarter ended ${esc(niceDate(s.periodEnd))}; balance sheet as of ${esc(niceDate(s.balanceEnd))}. Market cap uses ${sharesText(s.sharesSource)}.</p>`;
    return head + checklistHTML + chart + classicHTML + earningsHTML + trackHTML + eightHTML + briefHTML
      + `<h2 class="sx-h2">About the company</h2>${aboutHTML(p)}${asOf}`;
  }

  async function openStock(t) {
    $('#lists').hidden = true;
    const box = $('#stock');
    const body = $('#stock-body');
    box.hidden = false;
    window.scrollTo(0, 0);
    if (!TICKER_RE.test(t)) {
      body.innerHTML = `<p class="sx-err">“${esc(t)}” isn't a ticker symbol. Try one like NVDA or BRK.B.</p>`;
      return;
    }
    document.title = `${t} · Stock Screener`;
    body.innerHTML = `<p class="sx-loading">Loading ${esc(t)}…</p>`;
    try {
      await ready;
      const p = await getJSON(`s/${encodeURIComponent(t)}.json`);
      if (location.hash.slice(1).toUpperCase() !== `S/${t}` && location.hash.slice(1).toUpperCase() !== `STOCK/${t}`) return;
      state.page = p;
      body.innerHTML = stockHTML(p);
      drawChart($('#chart', body), series(p));
    } catch (e) {
      state.page = null;
      body.innerHTML = e.status === 404
        ? `<p class="sx-err">This site has no page for ${esc(t)}.</p><p class="sx-p">It covers US-listed common stocks that file 10-Q and 10-K reports with the SEC. Funds, ADRs of foreign companies, warrants and preferred shares aren't included. Check the spelling, or search by company name.</p>`
        : `<p class="sx-err">${esc(t)} didn't load. Check your connection and try again.</p>`;
    }
  }

  // ---------------------------------------------------------------- Start
  let resolveReady;
  const ready = new Promise((r) => (resolveReady = r));

  function wire() {
    for (const b of $$('.sx-tab')) {
      b.addEventListener('click', () => {
        showTab(b.dataset.tab);
        history.replaceState(null, '', `#${b.dataset.tab}`);
      });
    }
    $('#filter').addEventListener('input', (ev) => {
      state.q = ev.target.value;
      renderLists();
    });
    $('#sort').addEventListener('change', (ev) => {
      state.sort = ev.target.value;
      renderLists();
    });
    $('#lists').addEventListener('click', (ev) => {
      const more = ev.target.closest('[data-more]');
      if (more) {
        state.all[more.dataset.more] = true;
        renderList(more.dataset.more);
        return;
      }
      if (ev.target.closest('[data-t]')) state.fromList = true;
    });
    for (const b of $$('[data-back]')) b.addEventListener('click', goBack);
    const input = $('#check-input');
    input.addEventListener('focus', () => loadTickers().then(showSuggestions));
    input.addEventListener('input', () => {
      checkMsg('');
      loadTickers().then(showSuggestions);
    });
    input.addEventListener('keydown', (ev) => {
      const opts = $$('#check-sug button');
      if (ev.key === 'Escape') hideSuggestions();
      if (!opts.length || $('#check-sug').hidden) return;
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        sugIndex = (sugIndex + (ev.key === 'ArrowDown' ? 1 : -1) + opts.length) % opts.length;
        opts.forEach((o, i) => o.setAttribute('aria-selected', String(i === sugIndex)));
        input.setAttribute('aria-activedescendant', opts[sugIndex].id);
      } else if (ev.key === 'Enter' && sugIndex >= 0) {
        ev.preventDefault();
        input.value = opts[sugIndex].dataset.t;
        submitSearch();
      }
    });
    $('#check-sug').addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-t]');
      if (!b) return;
      input.value = b.dataset.t;
      submitSearch();
    });
    document.addEventListener('click', (ev) => {
      if (!ev.target.closest('#check-form')) hideSuggestions();
    });
    $('#check-form').addEventListener('submit', (ev) => {
      ev.preventDefault();
      submitSearch();
    });
    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        if (!$('#stock').hidden && state.page) drawChart($('#chart'), series(state.page));
      }, 150);
    });
    window.addEventListener('hashchange', route);
  }

  async function start() {
    wire();
    route();
    try {
      state.data = await getJSON('screener.json');
      fillHeader(state.data);
      renderLists();
    } catch (e) {
      for (const el of $$('[data-list]')) el.innerHTML = '<li class="sx-err">Tonight\'s data didn\'t load. Check your connection and refresh the page.</li>';
    }
    resolveReady();
  }

  start();
})();
