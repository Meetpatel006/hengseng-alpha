/* ============================================================
   HengSeng Sentiment Alpha Terminal — app.js
   Self-contained vanilla JS + Canvas charts, zero external CDNs.
   ============================================================ */

'use strict';

const SOURCE_LABELS = {
  lihkg: 'LIHKG',
  aastocks_etnet: 'AAStocks/ETNet',
  futu_moomoo: 'Futu/Moomoo',
  telegram: 'Telegram',
  naver_finance: 'Naver',
  daum_finance: 'Daum',
  blind: 'Blind',
};

const state = {
  exchange: 'ALL',
  sortBy: 'mentions',
  data: null,
  validationData: null,
  activeTicker: null,
  heroTicker: null,
  heroTf: '1d',
  heroData: null,
  pollTimer: null,
};

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('#exchangeSegmented .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#exchangeSegmented .seg-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.exchange = btn.dataset.exchange;
      fetchDashboard();
    });
  });

  document.getElementById('sortBy').addEventListener('change', e => {
    state.sortBy = e.target.value;
    fetchDashboard();
  });

  document.querySelectorAll('#heroTfToggle .tf-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#heroTfToggle .tf-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.heroTf = btn.dataset.tf;
      renderHeroChartOnly();
    });
  });

  document.getElementById('heroInspectBtn').addEventListener('click', () => {
    if (state.heroTicker) openDeepDive(state.heroTicker);
  });

  document.getElementById('refreshBtn').addEventListener('click', triggerPipeline);
  document.getElementById('closeDrawerBtn').addEventListener('click', closeDeepDive);
  document.getElementById('drawerBackdrop').addEventListener('click', closeDeepDive);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && state.activeTicker) closeDeepDive();
  });

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (state.data) renderDashboard(state.data);
      if (state.activeTicker && state.deepDiveData) {
        const bars = state.chartInterval === '60m' && state.deepDiveData.bars_60m?.length
          ? state.deepDiveData.bars_60m
          : state.deepDiveData.bars_1d;
        drawPriceChart('priceChart', bars, state.deepDiveData.signal);
        if (state.deepDiveData.validation_points?.length) {
          drawOOSChart('oosChart', state.deepDiveData.validation_points, state.deepDiveData.signal.currency);
        }
      }
    }, 150);
  });

  fetchDashboard();
  fetchValidation();
});

async function apiFetch(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function sourceLabel(src) {
  return SOURCE_LABELS[src] || src;
}

function fmtPrice(val, currency) {
  if (currency === 'KRW') return Math.round(val).toLocaleString();
  return Number(val).toFixed(2);
}

// ----------------------------------------------------------------
// Fetch & Render Dashboard
// ----------------------------------------------------------------
async function fetchDashboard() {
  const loading = document.getElementById('loadingMsg');
  if (!state.data) loading.style.display = '';

  try {
    const url = `/api/dashboard?exchange=${encodeURIComponent(state.exchange)}&sort_by=${encodeURIComponent(state.sortBy)}`;
    state.data = await apiFetch(url);
    renderDashboard(state.data);
    updateRunPill(state.data.latest_run);
  } catch (err) {
    loading.style.display = '';
    loading.textContent = `Error loading dashboard: ${err.message}`;
    return;
  }
  loading.style.display = 'none';
}

function renderDashboard(data) {
  renderKpiStrip(data);
  renderHeroTerminal(data);
  const container = document.getElementById('exchangeSections');
  container.innerHTML = '';

  if (data.hkex.signals.length > 0) container.appendChild(buildExchangeSection('HKEX', 'Hong Kong Exchange (Hang Seng)', data.hkex));
  if (data.krx.signals.length > 0) container.appendChild(buildExchangeSection('KRX', 'Korea Exchange (KOSPI)', data.krx));

  if (data.hkex.signals.length === 0 && data.krx.signals.length === 0) {
    container.innerHTML = '<div class="loading">No signals stored yet. Click Refresh Live to run ingestion and forecasting.</div>';
  }
}

async function renderHeroTerminal(data) {
  const heroEl = document.getElementById('heroTerminal');
  const allSigs = [...(data.hkex.signals || []), ...(data.krx.signals || [])];
  if (!allSigs.length) {
    heroEl.style.display = 'none';
    return;
  }
  heroEl.style.display = 'grid';

  if (!state.heroTicker || !allSigs.some(s => s.ticker === state.heroTicker)) {
    state.heroTicker = allSigs[0].ticker;
  }

  // Ticker selector chips
  const strip = document.getElementById('heroTickerStrip');
  strip.innerHTML = allSigs.map(s => {
    const dotCol = s.direction === 'BULLISH' ? '#10b981' : s.direction === 'BEARISH' ? '#f43f5e' : '#f59e0b';
    const chgSign = s.price_change_pct >= 0 ? '+' : '';
    const chgCls = s.price_change_pct >= 0 ? 'pos' : 'neg';
    const active = s.ticker === state.heroTicker ? 'active' : '';
    return `<button type="button" class="ticker-chip ${active}" data-hero-ticker="${s.ticker}">
      <span class="chip-dot" style="background:${dotCol}"></span>
      <span>${s.ticker}</span>
      <span class="${chgCls}">${chgSign}${s.price_change_pct.toFixed(1)}%</span>
    </button>`;
  }).join('');

  strip.querySelectorAll('.ticker-chip').forEach(btn => {
    btn.addEventListener('click', () => {
      state.heroTicker = btn.dataset.heroTicker;
      renderHeroTerminal(state.data);
    });
  });

  // Side card: Top Alpha Movers + HKEX vs KRX Snapshot
  const side = document.getElementById('heroSideCard');
  const topMovers = [...allSigs].sort((a, b) => Math.abs(b.predicted_return_pct) - Math.abs(a.predicted_return_pct)).slice(0, 4);
  const hk = data.hkex.kpis;
  const kr = data.krx.kpis;

  side.innerHTML = `
    <div>
      <div class="side-block-title">Top n+1 Conviction Signals</div>
      <div class="mover-list">
        ${topMovers.map(m => {
          const retCls = m.predicted_return_pct >= 0 ? 'pos' : 'neg';
          const retSign = m.predicted_return_pct >= 0 ? '+' : '';
          const posCls = m.position === 'LONG' ? 'pos-long' : m.position === 'SHORT' ? 'pos-short' : 'pos-hold';
          return `<div class="mover-row" data-mover="${m.ticker}">
            <div class="mover-left">
              <span class="mover-sym">${m.ticker} · ${m.asset_name_local}</span>
              <span class="mover-sub">${m.social_mentions} mentions · Sent ${m.composite_sentiment >= 0 ? '+' : ''}${m.composite_sentiment.toFixed(2)}</span>
            </div>
            <div class="mover-right">
              <div class="${retCls}" style="font-weight:700">${retSign}${m.predicted_return_pct.toFixed(2)}%</div>
              <span class="position-pill ${posCls}" style="margin-top:2px">${m.position} ${m.position_size_pct.toFixed(0)}%</span>
            </div>
          </div>`;
        }).join('')}
      </div>
    </div>
    <div>
      <div class="side-block-title">Exchange Sentiment &amp; Validation Split</div>
      <div class="ex-compare-grid">
        <div class="ex-compare-box">
          <div class="ex-compare-head"><span class="exchange-badge badge-hkex">HKEX</span><span class="mono" style="font-size:10px;color:var(--text-muted)">${hk.ticker_count} stocks</span></div>
          <div class="ex-compare-stat"><span>Mentions</span><b>${hk.total_mentions}</b></div>
          <div class="ex-compare-stat"><span>Avg Sent</span><b class="${hk.avg_sentiment >= 0 ? 'pos' : 'neg'}">${hk.avg_sentiment >= 0 ? '+' : ''}${hk.avg_sentiment.toFixed(3)}</b></div>
          <div class="ex-compare-stat"><span>OOS Acc</span><b>${hk.mean_dir_accuracy != null ? hk.mean_dir_accuracy.toFixed(1) + '%' : '--'}</b></div>
        </div>
        <div class="ex-compare-box">
          <div class="ex-compare-head"><span class="exchange-badge badge-krx">KRX</span><span class="mono" style="font-size:10px;color:var(--text-muted)">${kr.ticker_count} stocks</span></div>
          <div class="ex-compare-stat"><span>Mentions</span><b>${kr.total_mentions}</b></div>
          <div class="ex-compare-stat"><span>Avg Sent</span><b class="${kr.avg_sentiment >= 0 ? 'pos' : 'neg'}">${kr.avg_sentiment >= 0 ? '+' : ''}${kr.avg_sentiment.toFixed(3)}</b></div>
          <div class="ex-compare-stat"><span>OOS Acc</span><b>${kr.mean_dir_accuracy != null ? kr.mean_dir_accuracy.toFixed(1) + '%' : '--'}</b></div>
        </div>
      </div>
    </div>
  `;

  side.querySelectorAll('.mover-row').forEach(el => {
    el.addEventListener('click', () => {
      state.heroTicker = el.dataset.mover;
      renderHeroTerminal(state.data);
    });
  });

  // Load selected ticker detail for main candlestick chart
  try {
    const assetData = await apiFetch(`/api/assets/${encodeURIComponent(state.heroTicker)}`);
    state.heroData = assetData;
    const sig = assetData.signal;
    const chgCls = sig.price_change_pct >= 0 ? 'pos' : 'neg';
    const chgSign = sig.price_change_pct >= 0 ? '+' : '';
    const predCls = sig.predicted_return_pct >= 0 ? 'pos' : 'neg';
    const predSign = sig.predicted_return_pct >= 0 ? '+' : '';
    const sr = sig.support_resistance;

    document.getElementById('heroQuoteBlock').innerHTML = `
      <div class="hero-quote-main">
        <span class="hero-symbol">${sig.ticker}</span>
        <span class="hero-name">${sig.asset_name} · ${sig.asset_name_local}</span>
        <span class="hero-px">${sig.currency} ${fmtPrice(sig.current_price, sig.currency)}</span>
        <span class="hero-chg ${chgCls}">${chgSign}${sig.price_change_pct.toFixed(2)}%</span>
      </div>
      <div class="hero-target-line">
        <span>n+1 Forecast: <b class="${predCls}">${sig.currency} ${fmtPrice(sig.predicted_next_price, sig.currency)} (${predSign}${sig.predicted_return_pct.toFixed(2)}%)</b></span>
        <span>S1/R1: <b class="pos">${fmtPrice(sr.support_1, sig.currency)}</b> / <b class="neg">${fmtPrice(sr.resistance_1, sig.currency)}</b></span>
        <span>RSI(14): <b>${sig.rsi_14 != null ? sig.rsi_14.toFixed(1) : '--'}</b></span>
      </div>
    `;
    renderHeroChartOnly();
  } catch (err) {
    console.warn('Hero chart fetch failed:', err.message);
  }
}

function renderHeroChartOnly() {
  if (!state.heroData) return;
  const bars = state.heroTf === '60m' && state.heroData.bars_60m?.length
    ? state.heroData.bars_60m
    : state.heroData.bars_1d;
  drawPriceChart('heroPriceChart', bars, state.heroData.signal, null, {
    hudId: 'heroOhlcHud',
    heightPx: 250,
    getBars: () => (state.heroTf === '60m' && state.heroData?.bars_60m?.length ? state.heroData.bars_60m : state.heroData?.bars_1d || bars),
    getSig: () => state.heroData?.signal,
  });
}

function renderKpiStrip(data) {
  const strip = document.getElementById('kpiStrip');
  const h = data.hkex.kpis;
  const k = data.krx.kpis;
  const allSigs = [...(data.hkex.signals || []), ...(data.krx.signals || [])];

  const totalTickers = h.ticker_count + k.ticker_count;
  const totalMentions = h.total_mentions + k.total_mentions;
  const totalNews = allSigs.reduce((acc, s) => acc + (s.news_mentions || 0), 0);

  const avgSent = allSigs.length
    ? allSigs.reduce((acc, s) => acc + s.composite_sentiment, 0) / allSigs.length
    : null;
  const dirVals = allSigs.map(s => s.oos_directional_accuracy).filter(v => v != null);
  const avgDir = dirVals.length ? dirVals.reduce((a, b) => a + b, 0) / dirVals.length : null;

  const liftVals = [h.mean_rmse_lift, k.mean_rmse_lift].filter(v => v != null);
  const avgLift = liftVals.length ? liftVals.reduce((a, b) => a + b, 0) / liftVals.length : null;

  const sentClass = avgSent == null ? '' : avgSent >= 0 ? 'pos' : 'neg';
  const liftClass = avgLift == null ? '' : avgLift >= 0 ? 'pos' : 'neg';

  strip.innerHTML = `
    ${kpiCard('Tracked Equities', totalTickers, `${h.ticker_count} HKEX · ${k.ticker_count} KRX`)}
    ${kpiCard('10D Social Volume', totalMentions.toLocaleString(), `${totalNews} news articles aligned`)}
    ${kpiCard('Composite Sentiment', avgSent != null ? (avgSent >= 0 ? '+' : '') + avgSent.toFixed(3) : '--', 'Scale [-1.000, +1.000]', sentClass)}
    ${kpiCard('Mean OOS Dir Acc', avgDir != null ? avgDir.toFixed(1) + '%' : '--', 'Purged walk-forward folds')}
    ${kpiCard('Sentiment RMSE Lift', avgLift != null ? (avgLift >= 0 ? '+' : '') + avgLift.toFixed(1) + '%' : '--', 'vs Technical-Only Ridge', liftClass)}
  `;
  strip.style.display = 'grid';
}

function kpiCard(label, value, sub, valClass = '') {
  return `<div class="kpi-card">
    <div class="kpi-label">${label}</div>
    <div class="kpi-value ${valClass}">${value}</div>
    <div class="kpi-sub">${sub}</div>
  </div>`;
}

// ----------------------------------------------------------------
// Exchange Panel + Dual Charts + Ranked Table
// ----------------------------------------------------------------
function buildExchangeSection(exName, exSubtitle, exData) {
  const wrap = document.createElement('section');
  wrap.className = 'exchange-section';

  const badgeClass = exName === 'HKEX' ? 'badge-hkex' : 'badge-krx';
  const kpis = exData.kpis;
  const sentStr = (kpis.avg_sentiment >= 0 ? '+' : '') + kpis.avg_sentiment.toFixed(3);
  const sentColor = kpis.avg_sentiment >= 0 ? 'var(--bull)' : 'var(--bear)';

  wrap.innerHTML = `
    <div class="exchange-header">
      <div class="exchange-title-group">
        <span class="exchange-badge ${badgeClass}">${exName}</span>
        <span class="exchange-subtitle">${exSubtitle}</span>
      </div>
      <div class="exchange-kpis">
        <div class="ex-kpi"><span class="ex-kpi-label">Equities</span><span class="ex-kpi-val">${kpis.ticker_count}</span></div>
        <div class="ex-kpi"><span class="ex-kpi-label">10D Mentions</span><span class="ex-kpi-val">${kpis.total_mentions.toLocaleString()}</span></div>
        <div class="ex-kpi"><span class="ex-kpi-label">Avg Sent</span><span class="ex-kpi-val" style="color:${sentColor}">${sentStr}</span></div>
        ${kpis.mean_dir_accuracy != null ? `<div class="ex-kpi"><span class="ex-kpi-label">OOS Dir Acc</span><span class="ex-kpi-val">${kpis.mean_dir_accuracy.toFixed(1)}%</span></div>` : ''}
        ${kpis.mean_rmse_lift != null ? `<div class="ex-kpi"><span class="ex-kpi-label">RMSE Lift</span><span class="ex-kpi-val">${kpis.mean_rmse_lift >= 0 ? '+' : ''}${kpis.mean_rmse_lift.toFixed(1)}%</span></div>` : ''}
      </div>
    </div>
  `;

  // Dual Charts Grid (no overlap!)
  const chartsGrid = document.createElement('div');
  chartsGrid.className = 'exchange-charts-grid';

  const leftPanel = document.createElement('div');
  leftPanel.className = 'chart-panel';
  leftPanel.innerHTML = `
    <div class="chart-panel-head">
      <span class="chart-title">Social Mention Volume &amp; News Coverage</span>
      <div class="chart-legend">
        <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span>Social Posts</span>
        <span class="legend-item"><span class="legend-dot" style="background:#64748b"></span>News</span>
      </div>
    </div>`;
  const leftCanvas = document.createElement('canvas');
  leftCanvas.className = 'viz-canvas';
  leftPanel.appendChild(leftCanvas);

  const rightPanel = document.createElement('div');
  rightPanel.className = 'chart-panel';
  rightPanel.innerHTML = `
    <div class="chart-panel-head">
      <span class="chart-title">Sentiment Polarity &amp; n+1 Direction</span>
      <div class="chart-legend">
        <span class="legend-item"><span class="legend-dot" style="background:#10b981"></span>Bullish</span>
        <span class="legend-item"><span class="legend-dot" style="background:#f43f5e"></span>Bearish</span>
        <span class="legend-item"><span class="legend-dot circle" style="background:#f59e0b"></span>News Sent</span>
      </div>
    </div>`;
  const rightCanvas = document.createElement('canvas');
  rightCanvas.className = 'viz-canvas';
  rightPanel.appendChild(rightCanvas);

  chartsGrid.appendChild(leftPanel);
  chartsGrid.appendChild(rightPanel);
  wrap.appendChild(chartsGrid);

  // Table
  const tableWrap = document.createElement('div');
  tableWrap.className = 'ticker-table-wrap';
  tableWrap.innerHTML = buildTickerTable(exData.signals);
  wrap.appendChild(tableWrap);

  wrap.querySelectorAll('tr[data-ticker]').forEach(tr => {
    tr.addEventListener('click', () => openDeepDive(tr.dataset.ticker));
  });

  requestAnimationFrame(() => {
    drawMentionsHorizontalChart(leftCanvas, exData.signals);
    drawSentimentDivergingChart(rightCanvas, exData.signals);
  });

  return wrap;
}

function setupCanvas(canvas, heightPx) {
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = '0px';
  const parentW = canvas.parentElement.getBoundingClientRect().width;
  const W = Math.max(240, Math.floor(parentW - 36));
  const H = heightPx;
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  canvas.style.width = W + 'px';
  canvas.style.height = H + 'px';
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  return { ctx, W, H };
}

function drawMentionsHorizontalChart(canvas, signals) {
  if (!signals.length) return;
  const rowH = 30;
  const H = Math.max(150, signals.length * rowH + 18);
  const { ctx, W } = setupCanvas(canvas, H);

  const PAD = { top: 6, right: 56, bottom: 10, left: 74 };
  const plotW = W - PAD.left - PAD.right;
  const maxTotal = Math.max(...signals.map(s => s.social_mentions + s.news_mentions), 1);

  ctx.clearRect(0, 0, W, H);

  // Subtle vertical gridlines
  ctx.strokeStyle = '#1e2636';
  ctx.lineWidth = 1;
  for (let g = 0; g <= 4; g++) {
    const x = PAD.left + (plotW * g) / 4;
    ctx.beginPath(); ctx.moveTo(x, PAD.top); ctx.lineTo(x, H - PAD.bottom); ctx.stroke();
  }

  signals.forEach((sig, i) => {
    const y = PAD.top + i * rowH + 5;
    const barH = 16;
    const socialW = (sig.social_mentions / maxTotal) * plotW;
    const newsW = (sig.news_mentions / maxTotal) * plotW;

    // Ticker label
    ctx.fillStyle = '#cbd5e1';
    ctx.font = '600 11px Consolas, monospace';
    ctx.textAlign = 'right';
    ctx.fillText(sig.ticker.split('.')[0], PAD.left - 10, y + 12);

    // Social bar
    ctx.fillStyle = 'rgba(56, 189, 248, 0.85)';
    ctx.fillRect(PAD.left, y, Math.max(2, socialW), barH);

    // News stacked segment
    if (newsW > 0) {
      ctx.fillStyle = 'rgba(100, 116, 139, 0.75)';
      ctx.fillRect(PAD.left + socialW + 1, y, Math.max(2, newsW), barH);
    }

    // Count label
    ctx.fillStyle = '#94a3b8';
    ctx.font = '10px Consolas, monospace';
    ctx.textAlign = 'left';
    ctx.fillText(`${sig.social_mentions}+${sig.news_mentions}`, PAD.left + socialW + newsW + 7, y + 12);
  });
}

function drawSentimentDivergingChart(canvas, signals) {
  if (!signals.length) return;
  const rowH = 30;
  const H = Math.max(150, signals.length * rowH + 18);
  const { ctx, W } = setupCanvas(canvas, H);

  const PAD = { top: 6, right: 64, bottom: 10, left: 74 };
  const plotW = W - PAD.left - PAD.right;
  const maxAbs = Math.max(0.35, ...signals.map(s => Math.max(Math.abs(s.composite_sentiment), Math.abs(s.news_sentiment))));
  const zeroX = PAD.left + plotW / 2;

  ctx.clearRect(0, 0, W, H);

  // Zero centerline + bounds
  [-1, 0, 1].forEach(tick => {
    const x = zeroX + tick * (plotW / 2);
    ctx.strokeStyle = tick === 0 ? '#334155' : '#1e2636';
    ctx.lineWidth = tick === 0 ? 1.5 : 1;
    ctx.beginPath(); ctx.moveTo(x, PAD.top); ctx.lineTo(x, H - PAD.bottom); ctx.stroke();
  });

  signals.forEach((sig, i) => {
    const y = PAD.top + i * rowH + 5;
    const barH = 14;
    const normComp = Math.max(-1, Math.min(1, sig.composite_sentiment / maxAbs));
    const barLen = normComp * (plotW / 2);

    ctx.fillStyle = '#cbd5e1';
    ctx.font = '600 11px Consolas, monospace';
    ctx.textAlign = 'right';
    ctx.fillText(sig.ticker.split('.')[0], PAD.left - 10, y + 11);

    const color = sig.composite_sentiment >= 0 ? 'rgba(16, 185, 129, 0.85)' : 'rgba(244, 63, 94, 0.85)';
    ctx.fillStyle = color;
    if (barLen >= 0) {
      ctx.fillRect(zeroX, y + 1, Math.max(3, barLen), barH);
    } else {
      ctx.fillRect(zeroX + barLen, y + 1, Math.max(3, -barLen), barH);
    }

    // News sentiment marker dot
    const normNews = Math.max(-1, Math.min(1, sig.news_sentiment / maxAbs));
    const newsX = zeroX + normNews * (plotW / 2);
    ctx.fillStyle = '#f59e0b';
    ctx.beginPath();
    ctx.arc(newsX, y + 1 + barH / 2, 4, 0, Math.PI * 2);
    ctx.fill();

    // Right value label
    ctx.fillStyle = sig.direction === 'BULLISH' ? '#10b981' : sig.direction === 'BEARISH' ? '#f43f5e' : '#f59e0b';
    ctx.font = '600 10px Consolas, monospace';
    ctx.textAlign = 'left';
    const sign = sig.composite_sentiment >= 0 ? '+' : '';
    ctx.fillText(`${sign}${sig.composite_sentiment.toFixed(3)}`, W - PAD.right + 8, y + 11);
  });
}

// ----------------------------------------------------------------
// Ranked Equity Table
// ----------------------------------------------------------------
function buildTickerTable(signals) {
  if (!signals.length) return '<div class="loading">No signals</div>';

  const rows = signals.map((s, i) => {
    const chgClass = s.price_change_pct >= 0 ? 'pos' : 'neg';
    const chgSign = s.price_change_pct >= 0 ? '+' : '';
    const dirClass = s.direction === 'BULLISH' ? 'dir-bull' : s.direction === 'BEARISH' ? 'dir-bear' : 'dir-neut';
    const posClass = s.position === 'LONG' ? 'pos-long' : s.position === 'SHORT' ? 'pos-short' : 'pos-hold';
    const sr = s.support_resistance;

    // Bipolar sentiment bar around 50%
    const comp = Math.max(-1, Math.min(1, s.composite_sentiment));
    const barW = Math.min(50, Math.round(Math.abs(comp) * 100)); // amplified slightly for visibility, clamped at 50% half-track
    const barLeft = comp >= 0 ? 50 : 50 - barW;
    const barColor = comp >= 0 ? 'var(--bull)' : 'var(--bear)';

    // S/R horizontal range track percentages
    const span = Math.max(sr.resistance_2 - sr.support_2, 1e-6);
    const s1Pct = ((sr.support_1 - sr.support_2) / span) * 100;
    const r1Pct = ((sr.resistance_1 - sr.support_2) / span) * 100;
    const pxPct = Math.max(0, Math.min(100, ((s.current_price - sr.support_2) / span) * 100));

    const sourceBadges = (s.sources_used || [])
      .map(src => `<span class="source-badge">${sourceLabel(src)}</span>`)
      .join('');

    const predSign = s.predicted_return_pct >= 0 ? '+' : '';
    const predCls = s.predicted_return_pct >= 0 ? 'pos' : 'neg';
    const divSign = s.retail_news_divergence >= 0 ? '+' : '';
    const dirAccStr = s.oos_directional_accuracy != null ? s.oos_directional_accuracy.toFixed(1) + '%' : '--';
    const activeCls = state.activeTicker === s.ticker ? 'row-active' : '';

function buildSparklineSvg(closes, targetPrice, isUp) {
  if (!closes || closes.length < 2) return '';
  const pts = [...closes, targetPrice];
  const lo = Math.min(...pts);
  const hi = Math.max(...pts);
  const span = hi - lo || 1;
  const W = 74, H = 20, pad = 2;
  const coords = closes.map((v, i) => {
    const x = pad + (i / Math.max(1, closes.length - 1)) * (W - 14);
    const y = pad + (1 - (v - lo) / span) * (H - 2 * pad);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const tx = W - pad - 2;
  const ty = pad + (1 - (targetPrice - lo) / span) * (H - 2 * pad);
  const lastCoord = coords[coords.length - 1];
  const color = isUp ? '#10b981' : '#f43f5e';
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="display:block;margin-top:3px">
    <polyline fill="none" stroke="#38bdf8" stroke-width="1.4" points="${coords.join(' ')}" />
    <line x1="${lastCoord.split(',')[0]}" y1="${lastCoord.split(',')[1]}" x2="${tx.toFixed(1)}" y2="${ty.toFixed(1)}" stroke="${color}" stroke-width="1.2" stroke-dasharray="2,2" />
    <circle cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="2.2" fill="${color}" />
  </svg>`;
}

    return `<tr data-ticker="${s.ticker}" class="${activeCls}">
      <td><span class="rank-badge ${i < 2 ? 'top' : ''}">#${i + 1}</span></td>
      <td class="asset-cell">
        <div><span class="ticker-code">${s.ticker}</span><span class="ticker-local">· ${s.asset_name_local}</span></div>
        <div class="ticker-sector">${s.asset_name} · ${s.sector}</div>
      </td>
      <td class="price-cell">
        <div class="price-main">${s.currency} ${fmtPrice(s.current_price, s.currency)}</div>
        <div class="price-chg ${chgClass}">${chgSign}${s.price_change_pct.toFixed(2)}%</div>
        ${buildSparklineSvg(s.sparkline, s.predicted_next_price, s.predicted_return_pct >= 0)}
      </td>
      <td class="mentions-cell">
        <div class="mentions-top">
          <span class="mentions-count">${s.social_mentions}</span>
          <span class="mentions-news">/ ${s.news_mentions} news</span>
        </div>
        <div class="source-badges">${sourceBadges}</div>
      </td>
      <td class="sent-cell">
        <div class="bipolar-track" title="Composite Sentiment: ${s.composite_sentiment.toFixed(3)}">
          <div class="bipolar-zero"></div>
          <div class="bipolar-fill" style="left:${barLeft}%;width:${Math.max(3, barW)}%;background:${barColor}"></div>
        </div>
        <div class="sent-meta-row">
          <span>Soc <b class="${s.social_sentiment >= 0 ? 'pos' : 'neg'}">${s.social_sentiment.toFixed(2)}</b></span>
          <span>News <b class="${s.news_sentiment >= 0 ? 'pos' : 'neg'}">${s.news_sentiment.toFixed(2)}</b></span>
          <span>Z ${s.mention_velocity_z.toFixed(1)}</span>
        </div>
      </td>
      <td class="div-cell ${s.retail_news_divergence >= 0 ? 'neu' : 'neg'}">${divSign}${s.retail_news_divergence.toFixed(3)}</td>
      <td><span class="direction-pill ${dirClass}">${s.direction}</span></td>
      <td>
        <div class="position-wrap">
          <span class="position-pill ${posClass}">${s.position}</span>
          <div class="size-bar-track"><div class="size-bar-fill" style="width:${Math.round(s.position_size_pct)}%"></div></div>
          <span class="size-text">${s.position_size_pct.toFixed(0)}% size</span>
        </div>
      </td>
      <td class="sr-visual">
        <div class="sr-ends">
          <span class="pos">S2 ${fmtPrice(sr.support_2, s.currency)}</span>
          <span class="neg">R2 ${fmtPrice(sr.resistance_2, s.currency)}</span>
        </div>
        <div class="sr-bar-wrap" title="S2 ${sr.support_2} | S1 ${sr.support_1} | Price ${s.current_price} | R1 ${sr.resistance_1} | R2 ${sr.resistance_2}">
          <div class="sr-zone-mid" style="left:${s1Pct.toFixed(1)}%;width:${Math.max(4, r1Pct - s1Pct).toFixed(1)}%"></div>
          <div class="sr-marker-px" style="left:${pxPct.toFixed(1)}%"></div>
        </div>
        <div class="sr-sub">
          <span>S1 ${fmtPrice(sr.support_1, s.currency)}</span>
          <span>R1 ${fmtPrice(sr.resistance_1, s.currency)}</span>
        </div>
      </td>
      <td class="forecast-cell">
        <div class="forecast-px ${predCls}">${s.currency} ${fmtPrice(s.predicted_next_price, s.currency)}</div>
        <div class="forecast-ret ${predCls}">${predSign}${s.predicted_return_pct.toFixed(2)}%</div>
        <div class="forecast-ci">[${fmtPrice(s.prediction_ci_low, s.currency)} – ${fmtPrice(s.prediction_ci_high, s.currency)}]</div>
      </td>
      <td class="mono" style="font-size:12px;font-weight:600">${dirAccStr}</td>
    </tr>`;
  }).join('');

  return `<table class="ticker-table">
    <thead>
      <tr>
        <th>Rank</th>
        <th>Asset</th>
        <th>Price</th>
        <th>Mentions &amp; Sources</th>
        <th>Sentiment</th>
        <th>Ret–News Div</th>
        <th>Direction</th>
        <th>Position</th>
        <th>Support / Resistance Range</th>
        <th>n+1 Forecast (80% CI)</th>
        <th>OOS Acc</th>
      </tr>
    </thead>
    <tbody>${rows}</tbody>
  </table>`;
}

// ----------------------------------------------------------------
// Slide-Over Deep Dive Drawer
// ----------------------------------------------------------------
async function openDeepDive(ticker) {
  state.activeTicker = ticker;
  document.querySelectorAll('tr[data-ticker]').forEach(tr => {
    tr.classList.toggle('row-active', tr.dataset.ticker === ticker);
  });

  document.getElementById('deepDiveTicker').textContent = ticker;
  document.getElementById('deepDiveSub').textContent = 'Loading telemetry...';
  document.getElementById('deepDiveBody').innerHTML = '<div class="loading">Loading historical bars, validation folds, and posts...</div>';
  document.getElementById('drawerBackdrop').style.display = '';
  document.getElementById('deepDive').style.display = 'flex';

  try {
    const data = await apiFetch(`/api/assets/${encodeURIComponent(ticker)}`);
    renderDeepDive(data);
  } catch (err) {
    document.getElementById('deepDiveBody').innerHTML = `<div class="loading neg">Error: ${err.message}</div>`;
  }
}

function closeDeepDive() {
  document.getElementById('deepDive').style.display = 'none';
  document.getElementById('drawerBackdrop').style.display = 'none';
  state.activeTicker = null;
  document.querySelectorAll('tr[data-ticker]').forEach(tr => tr.classList.remove('row-active'));
}

function renderDeepDive(data) {
  const sig = data.signal;
  const val = data.validation_summary;
  const body = document.getElementById('deepDiveBody');
  state.deepDiveData = data;
  state.chartInterval = '1d';
  document.getElementById('deepDiveSub').textContent = `${sig.asset_name} (${sig.asset_name_local}) · ${sig.exchange}`;

  const predCls = sig.predicted_return_pct >= 0 ? 'pos' : 'neg';
  const predSign = sig.predicted_return_pct >= 0 ? '+' : '';

  let html = `
    <div class="dd-metrics-grid">
      <div class="dd-stat">
        <div class="dd-stat-label">Last Price</div>
        <div class="dd-stat-val">${sig.currency} ${fmtPrice(sig.current_price, sig.currency)}</div>
      </div>
      <div class="dd-stat">
        <div class="dd-stat-label">n+1 Target</div>
        <div class="dd-stat-val ${predCls}">${fmtPrice(sig.predicted_next_price, sig.currency)} (${predSign}${sig.predicted_return_pct.toFixed(2)}%)</div>
      </div>
      <div class="dd-stat">
        <div class="dd-stat-label">RSI(14) / EMA</div>
        <div class="dd-stat-val">${sig.rsi_14 != null ? sig.rsi_14.toFixed(1) : '--'} · ${sig.ema_trend}</div>
      </div>
      <div class="dd-stat">
        <div class="dd-stat-label">OOS Sharpe / IC</div>
        <div class="dd-stat-val">${val ? `${val.strategy_sharpe.toFixed(2)} / ${val.spearman_ic.toFixed(2)}` : '--'}</div>
      </div>
    </div>

    <div class="dd-chart-wrap">
      <div class="dd-chart-head">
        <div style="display:flex;align-items:center;gap:10px">
          <span class="dd-chart-title">OHLC Candlesticks, Volume, EMA(9/21), S/R &amp; n+1 CI</span>
          <div class="tf-toggle">
            <button type="button" class="tf-btn active" onclick="switchChartTf(this,'1d')">1D</button>
            <button type="button" class="tf-btn" onclick="switchChartTf(this,'60m')">60M</button>
          </div>
        </div>
        <div class="chart-legend">
          <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span>EMA9</span>
          <span class="legend-item"><span class="legend-dot" style="background:#f59e0b"></span>EMA21</span>
          <span class="legend-item"><span class="legend-dot" style="background:#10b981"></span>S1/S2</span>
          <span class="legend-item"><span class="legend-dot" style="background:#f43f5e"></span>R1/R2</span>
        </div>
      </div>
      <div class="ohlc-hud" id="ohlcHud">Hover candles for OHLCV readout</div>
      <canvas id="priceChart" style="width:100%"></canvas>
    </div>
  `;

  if (data.validation_points && data.validation_points.length) {
    html += `
      <div class="dd-chart-wrap">
        <div class="dd-chart-head">
          <span class="dd-chart-title">Out-of-Sample Walk-Forward: Predicted vs Actual</span>
          <div class="chart-legend">
            <span class="legend-item"><span class="legend-dot" style="background:#f8fafc"></span>Actual</span>
            <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span>Ensemble</span>
            <span class="legend-item"><span class="legend-dot" style="background:#a78bfa"></span>Tech-Only</span>
          </div>
        </div>
        <canvas id="oosChart" style="width:100%"></canvas>
      </div>
    `;
  }

  if (val && val.feature_importances) {
    const sortedFi = Object.entries(val.feature_importances).sort((a, b) => b[1] - a[1]).slice(0, 7);
    if (sortedFi.length) {
      const maxFi = Math.max(...sortedFi.map(x => x[1]), 0.001);
      html += `<div class="dd-chart-wrap">
        <div class="dd-chart-head"><span class="dd-chart-title">Model Feature Importance Weights</span></div>`;
      sortedFi.forEach(([feat, weight]) => {
        const pct = Math.round((weight / maxFi) * 100);
        html += `<div class="fi-row">
          <span class="fi-name">${feat}</span>
          <div class="fi-track"><div class="fi-fill" style="width:${pct}%"></div></div>
          <span class="fi-pct">${(weight * 100).toFixed(1)}%</span>
        </div>`;
      });
      html += `</div>`;
    }
  }

  const sources = [...new Set((data.social_posts || []).map(p => p.source))].sort();
  const tabsHtml = sources.map((src, i) => {
    const cnt = (data.social_posts || []).filter(p => p.source === src).length;
    return `<button type="button" class="tab-btn${i === 0 ? ' active' : ''}" onclick="switchTab(this,'tab-${src}')">${sourceLabel(src)} (${cnt})</button>`;
  }).join('');
  const newsTabBtn = `<button type="button" class="tab-btn${sources.length === 0 ? ' active' : ''}" onclick="switchTab(this,'tab-news')">News (${(data.news_articles || []).length})</button>`;

  html += `<div class="dd-chart-title" style="margin:14px 0 6px">UTC-Aligned Social &amp; News Feed</div>
    <div class="tabs">${tabsHtml}${newsTabBtn}</div>`;

  sources.forEach((src, i) => {
    const posts = (data.social_posts || []).filter(p => p.source === src);
    html += `<div class="tab-panel${i === 0 ? ' active' : ''}" id="tab-${src}">`;
    posts.slice(0, 20).forEach(p => { html += buildPostCard(p); });
    html += `</div>`;
  });

  html += `<div class="tab-panel${sources.length === 0 ? ' active' : ''}" id="tab-news">`;
  if (data.news_articles && data.news_articles.length) {
    data.news_articles.slice(0, 20).forEach(a => { html += buildArticleCard(a); });
  } else {
    html += `<div class="loading" style="padding:20px">No news articles stored for this ticker.</div>`;
  }
  html += `</div>`;

  body.innerHTML = html;

  requestAnimationFrame(() => {
    drawPriceChart('priceChart', data.bars_1d, sig);
    if (data.validation_points && data.validation_points.length) {
      drawOOSChart('oosChart', data.validation_points, sig.currency);
    }
  });
}

function buildPostCard(p) {
  const sc = p.sentiment_score ?? 0;
  const sentClass = sc > 0.08 ? 'sent-pos' : sc < -0.08 ? 'sent-neg' : 'sent-neu';
  const sentLabel = p.sentiment_score != null ? `<span class="sent-badge ${sentClass}">${sc >= 0 ? '+' : ''}${sc.toFixed(2)}</span>` : '';
  const time = new Date(p.timestamp_utc).toLocaleString('en-GB', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }) + ' UTC';
  return `<div class="post-card">
    <div class="post-meta">
      <span class="post-source">${sourceLabel(p.source)}</span>
      <span class="post-time">${time}</span>
      <span class="post-author">@${escHtml(p.author)}</span>
      ${sentLabel}
    </div>
    ${p.title ? `<div class="post-title">${escHtml(p.title)}</div>` : ''}
    ${p.text && p.text !== p.title ? `<div class="post-text">${escHtml(p.text.slice(0, 220))}${p.text.length > 220 ? '...' : ''}</div>` : ''}
    <div class="post-engagement">
      <span>Likes ${p.likes}</span>
      <span>Reposts ${p.reposts}</span>
      <span>Views ${p.views}</span>
    </div>
  </div>`;
}

function buildArticleCard(a) {
  const sc = a.sentiment_score ?? 0;
  const sentClass = sc > 0.08 ? 'sent-pos' : sc < -0.08 ? 'sent-neg' : 'sent-neu';
  const sentLabel = a.sentiment_score != null ? `<span class="sent-badge ${sentClass}">${sc >= 0 ? '+' : ''}${sc.toFixed(2)}</span>` : '';
  const time = new Date(a.published_utc).toLocaleString('en-GB', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }) + ' UTC';
  return `<div class="post-card">
    <div class="post-meta">
      <span class="post-source">${escHtml(a.source_domain || 'News')}</span>
      <span class="post-time">${time}</span>
      ${sentLabel}
    </div>
    <div class="post-title">${escHtml(a.title)}</div>
    ${a.snippet ? `<div class="post-text">${escHtml(a.snippet.slice(0, 220))}${a.snippet.length > 220 ? '...' : ''}</div>` : ''}
    ${a.url ? `<a href="${a.url}" target="_blank" rel="noopener" style="display:inline-block;margin-top:5px;font-size:10px;color:var(--accent);text-decoration:none">Open source article</a>` : ''}
  </div>`;
}

function switchTab(btn, panelId) {
  const container = btn.closest('.deep-dive-body');
  container.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  container.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  const panel = document.getElementById(panelId);
  if (panel) panel.classList.add('active');
}

// ----------------------------------------------------------------
// Deep Dive Canvas Charts (Real OHLC Candlesticks + Volume + EMA + CI)
// ----------------------------------------------------------------
function switchChartTf(btn, tf) {
  btn.parentElement.querySelectorAll('.tf-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  state.chartInterval = tf;
  if (!state.deepDiveData) return;
  const bars = tf === '60m' && state.deepDiveData.bars_60m?.length
    ? state.deepDiveData.bars_60m
    : state.deepDiveData.bars_1d;
  drawPriceChart('priceChart', bars, state.deepDiveData.signal);
}

function calcEmaSeries(vals, period) {
  const k = 2 / (period + 1);
  const out = [];
  vals.forEach((v, i) => {
    out.push(i === 0 ? v : v * k + out[i - 1] * (1 - k));
  });
  return out;
}

function fmtVol(v) {
  if (v >= 1e9) return (v / 1e9).toFixed(2) + 'B';
  if (v >= 1e6) return (v / 1e6).toFixed(2) + 'M';
  if (v >= 1e3) return (v / 1e3).toFixed(1) + 'K';
  return String(Math.round(v));
}

function drawPriceChart(canvasId, bars, sig, hoverIdx = null, opts = {}) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const { ctx, W, H } = setupCanvas(canvas, opts.heightPx || 255);
  const hudId = opts.hudId || 'ohlcHud';

  if (!bars || !bars.length) {
    ctx.fillStyle = '#64748b'; ctx.font = '12px sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('No price bars available', W / 2, H / 2);
    return;
  }

  const PAD = { top: 12, right: 76, bottom: 24, left: 10 };
  const plotW = W - PAD.left - PAD.right;
  const totalH = H - PAD.top - PAD.bottom;
  const volH = Math.round(totalH * 0.20);
  const priceH = totalH - volH - 8;

  const recentBars = bars.slice(-75);
  const closes = recentBars.map(b => b.close);
  const ema9 = calcEmaSeries(closes, 9);
  const ema21 = calcEmaSeries(closes, 21);

  const sr = sig.support_resistance;
  const allLows = recentBars.map(b => b.low || b.close);
  const allHighs = recentBars.map(b => b.high || b.close);
  const minVal = Math.min(...allLows, sig.prediction_ci_low, sr.support_1);
  const maxVal = Math.max(...allHighs, sig.prediction_ci_high, sr.resistance_1);
  const padY = (maxVal - minVal) * 0.06 || 1;
  const lo = minVal - padY;
  const hi = maxVal + padY;
  const range = hi - lo || 1;
  const maxVol = Math.max(...recentBars.map(b => b.volume || 0), 1);

  const forecastReserve = 40;
  const histW = plotW - forecastReserve;
  const stepX = histW / Math.max(1, recentBars.length);
  const candleW = Math.max(2, Math.min(8, stepX * 0.62));

  const xOf = i => PAD.left + (i + 0.5) * stepX;
  const yOf = v => PAD.top + priceH - ((v - lo) / range) * priceH;
  const volTop = PAD.top + priceH + 8;

  ctx.clearRect(0, 0, W, H);

  // Price grid & Y-axis labels
  ctx.strokeStyle = '#1e2636';
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = PAD.top + (priceH * i) / 4;
    ctx.beginPath(); ctx.moveTo(PAD.left, y); ctx.lineTo(PAD.left + plotW, y); ctx.stroke();
    const v = hi - (range * i) / 4;
    ctx.fillStyle = '#64748b'; ctx.font = '10px Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(fmtPrice(v, sig.currency), PAD.left + plotW + 6, y + 3);
  }

  // Volume separator
  ctx.strokeStyle = '#1a2232';
  ctx.beginPath(); ctx.moveTo(PAD.left, volTop); ctx.lineTo(PAD.left + plotW, volTop); ctx.stroke();

  // X date labels
  [0, Math.floor(recentBars.length / 2), recentBars.length - 1].forEach(idx => {
    if (!recentBars[idx]) return;
    const d = new Date(recentBars[idx].timestamp_utc).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
    ctx.fillStyle = '#64748b'; ctx.font = '10px Consolas, monospace';
    ctx.textAlign = idx === 0 ? 'left' : idx === recentBars.length - 1 ? 'right' : 'center';
    ctx.fillText(d, xOf(idx), H - 5);
  });

  // S/R levels with right-axis tags
  [[sr.resistance_2, 'rgba(244,63,94,0.45)', 'R2'],
   [sr.resistance_1, 'rgba(244,63,94,0.75)', 'R1'],
   [sr.support_1, 'rgba(16,185,129,0.75)', 'S1'],
   [sr.support_2, 'rgba(16,185,129,0.45)', 'S2']].forEach(([val, color, lbl]) => {
    const y = yOf(val);
    if (y < PAD.top || y > PAD.top + priceH) return;
    ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(PAD.left, y); ctx.lineTo(PAD.left + plotW, y); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = color; ctx.font = '600 9px Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(lbl, PAD.left + 2, y - 3);
  });

  // Candles + Volume bars
  recentBars.forEach((b, i) => {
    const x = xOf(i);
    const open = b.open || b.close;
    const close = b.close;
    const high = Math.max(b.high || close, open, close);
    const low = Math.min(b.low || close, open, close);
    const up = close >= open;
    const col = up ? '#10b981' : '#f43f5e';

    // Wick
    ctx.strokeStyle = col;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yOf(high));
    ctx.lineTo(x, yOf(low));
    ctx.stroke();

    // Candle body
    const yO = yOf(open);
    const yC = yOf(close);
    const bodyTop = Math.min(yO, yC);
    const bodyH = Math.max(1.5, Math.abs(yC - yO));
    ctx.fillStyle = col;
    ctx.fillRect(x - candleW / 2, bodyTop, candleW, bodyH);

    // Volume bar
    const vH = ((b.volume || 0) / maxVol) * (volH - 2);
    ctx.fillStyle = up ? 'rgba(16,185,129,0.32)' : 'rgba(244,63,94,0.32)';
    ctx.fillRect(x - candleW / 2, volTop + volH - vH, candleW, vH);
  });

  // EMA(9) & EMA(21)
  function drawMa(series, color) {
    ctx.strokeStyle = color; ctx.lineWidth = 1.25; ctx.setLineDash([]);
    ctx.beginPath();
    series.forEach((v, i) => {
      const x = xOf(i), y = yOf(v);
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
  drawMa(ema21, '#f59e0b');
  drawMa(ema9, '#38bdf8');

  // n+1 Forecast CI cone
  const lastX = xOf(recentBars.length - 1);
  const fX = PAD.left + plotW - 6;
  const lastY = yOf(closes[closes.length - 1]);
  const predY = yOf(sig.predicted_next_price);
  const ciLowY = yOf(sig.prediction_ci_low);
  const ciHighY = yOf(sig.prediction_ci_high);
  const fColor = sig.predicted_next_price >= closes[closes.length - 1] ? '#10b981' : '#f43f5e';

  ctx.fillStyle = 'rgba(56, 189, 248, 0.16)';
  ctx.beginPath();
  ctx.moveTo(lastX, lastY); ctx.lineTo(fX, ciHighY); ctx.lineTo(fX, ciLowY); ctx.closePath();
  ctx.fill();

  ctx.strokeStyle = fColor; ctx.lineWidth = 1.8; ctx.setLineDash([4, 3]);
  ctx.beginPath(); ctx.moveTo(lastX, lastY); ctx.lineTo(fX, predY); ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = fColor;
  ctx.beginPath(); ctx.arc(fX, predY, 4, 0, Math.PI * 2); ctx.fill();

  // Crosshair & HUD readout
  const hud = document.getElementById(hudId);
  const activeBar = hoverIdx != null && recentBars[hoverIdx] ? recentBars[hoverIdx] : recentBars[recentBars.length - 1];
  if (hud && activeBar) {
    const dt = new Date(activeBar.timestamp_utc).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' });
    const upCls = activeBar.close >= (activeBar.open || activeBar.close) ? 'pos' : 'neg';
    hud.innerHTML = `<span>${dt} UTC</span>
      <span>O <b>${fmtPrice(activeBar.open || activeBar.close, sig.currency)}</b></span>
      <span>H <b>${fmtPrice(activeBar.high || activeBar.close, sig.currency)}</b></span>
      <span>L <b>${fmtPrice(activeBar.low || activeBar.close, sig.currency)}</b></span>
      <span class="${upCls}">C <b>${fmtPrice(activeBar.close, sig.currency)}</b></span>
      <span>Vol <b>${fmtVol(activeBar.volume || 0)}</b></span>`;
  }
  if (hoverIdx != null && recentBars[hoverIdx]) {
    const hx = xOf(hoverIdx);
    const hy = yOf(recentBars[hoverIdx].close);
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.45)';
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.moveTo(hx, PAD.top); ctx.lineTo(hx, volTop + volH); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(PAD.left, hy); ctx.lineTo(PAD.left + plotW, hy); ctx.stroke();
    ctx.setLineDash([]);
  }

  // Bind hover once per canvas instance
  if (!canvas.dataset.hoverBound) {
    canvas.dataset.hoverBound = '1';
    canvas.addEventListener('mousemove', evt => {
      const rect = canvas.getBoundingClientRect();
      const mx = evt.clientX - rect.left;
      const curBars = opts.getBars ? opts.getBars() : (state.chartInterval === '60m' && state.deepDiveData?.bars_60m?.length
        ? state.deepDiveData.bars_60m
        : state.deepDiveData?.bars_1d || bars);
      const count = Math.min(75, curBars.length);
      const curStepX = histW / Math.max(1, count);
      const idx = Math.max(0, Math.min(count - 1, Math.floor((mx - PAD.left) / curStepX)));
      drawPriceChart(canvasId, curBars, (opts.getSig ? opts.getSig() : sig), idx, opts);
    });
    canvas.addEventListener('mouseleave', () => {
      const curBars = opts.getBars ? opts.getBars() : (state.chartInterval === '60m' && state.deepDiveData?.bars_60m?.length
        ? state.deepDiveData.bars_60m
        : state.deepDiveData?.bars_1d || bars);
      drawPriceChart(canvasId, curBars, (opts.getSig ? opts.getSig() : sig), null, opts);
    });
  }
}

function drawOOSChart(canvasId, points, currency) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !points.length) return;
  const { ctx, W, H } = setupCanvas(canvas, 165);

  const PAD = { top: 10, right: 68, bottom: 24, left: 10 };
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;

  const allVals = points.flatMap(p => [p.actual_close, p.predicted_close, p.technical_only_close]);
  const minV = Math.min(...allVals);
  const maxV = Math.max(...allVals);
  const range = maxV - minV || 1;

  const xOf = i => PAD.left + (i / Math.max(1, points.length - 1)) * plotW;
  const yOf = v => PAD.top + plotH - ((v - minV) / range) * plotH;

  ctx.clearRect(0, 0, W, H);

  ctx.strokeStyle = '#1e2636'; ctx.lineWidth = 1;
  for (let i = 0; i <= 3; i++) {
    const y = PAD.top + (plotH * i) / 3;
    ctx.beginPath(); ctx.moveTo(PAD.left, y); ctx.lineTo(W - PAD.right, y); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.font = '10px Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(fmtPrice(maxV - (range * i) / 3, currency), W - PAD.right + 6, y + 3);
  }

  [0, Math.floor(points.length / 2), points.length - 1].forEach(idx => {
    if (!points[idx]) return;
    const d = new Date(points[idx].target_timestamp_utc).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
    ctx.fillStyle = '#64748b'; ctx.font = '10px Consolas, monospace';
    ctx.textAlign = idx === 0 ? 'left' : idx === points.length - 1 ? 'right' : 'center';
    ctx.fillText(d, xOf(idx), H - 5);
  });

  function drawLine(vals, color, dash = []) {
    ctx.strokeStyle = color; ctx.lineWidth = 1.6; ctx.setLineDash(dash);
    ctx.beginPath();
    vals.forEach((v, i) => {
      const x = xOf(i), y = yOf(v);
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke(); ctx.setLineDash([]);
  }

  drawLine(points.map(p => p.technical_only_close), '#a78bfa', [3, 3]);
  drawLine(points.map(p => p.predicted_close), '#38bdf8');
  drawLine(points.map(p => p.actual_close), '#f8fafc');
}

// ----------------------------------------------------------------
// Out-of-Sample Validation Matrix
// ----------------------------------------------------------------
async function fetchValidation() {
  try {
    state.validationData = await apiFetch('/api/validation');
    renderValidation(state.validationData);
  } catch (err) {
    console.warn('Validation fetch failed:', err.message);
  }
}

function renderValidation(data) {
  const section = document.getElementById('validationSection');
  const content = document.getElementById('validationContent');
  if (!data.summaries || !data.summaries.length) return;

  const summaries = data.summaries;
  const mean = arr => arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null;

  const meanMape = mean(summaries.map(s => s.model_mape_pct));
  const meanDir = mean(summaries.map(s => s.directional_accuracy_pct));
  const meanTechDir = mean(summaries.map(s => s.technical_only_dir_acc_pct));
  const meanIc = mean(summaries.map(s => s.spearman_ic));
  const meanSharpe = mean(summaries.map(s => s.strategy_sharpe));
  const meanLift = mean(summaries.map(s => s.sentiment_lift_rmse_pct));

  content.innerHTML = `
    <div class="val-agg-strip">
      ${aggCard('Mean OOS MAPE', meanMape != null ? meanMape.toFixed(2) + '%' : '--')}
      ${aggCard('Ensemble Dir Acc', meanDir != null ? meanDir.toFixed(1) + '%' : '--')}
      ${aggCard('Tech-Only Dir Acc', meanTechDir != null ? meanTechDir.toFixed(1) + '%' : '--')}
      ${aggCard('Mean Spearman IC', meanIc != null ? (meanIc >= 0 ? '+' : '') + meanIc.toFixed(3) : '--')}
      ${aggCard('Mean Strategy Sharpe', meanSharpe != null ? meanSharpe.toFixed(2) : '--')}
      ${aggCard('Avg RMSE Lift', meanLift != null ? (meanLift >= 0 ? '+' : '') + meanLift.toFixed(2) + '%' : '--', meanLift >= 0 ? 'pos' : 'neg')}
    </div>
    <div class="val-table-wrap">
      <table class="val-table">
        <thead>
          <tr>
            <th>Ticker</th><th>Exch</th><th>Folds</th>
            <th>Ens RMSE</th><th>Ens MAE</th><th>MAPE %</th>
            <th>Dir Acc %</th><th>Spearman IC</th><th>Sharpe</th>
            <th>Tech RMSE</th><th>Tech Dir %</th><th>Naive RMSE</th><th>RMSE Lift %</th>
          </tr>
        </thead>
        <tbody>
          ${summaries.map(v => {
            const liftCls = v.sentiment_lift_rmse_pct >= 0 ? 'pos' : 'neg';
            return `<tr style="cursor:pointer" onclick="openDeepDive('${v.ticker}')">
              <td>${v.ticker}</td><td>${v.exchange}</td><td>${v.n_samples}</td>
              <td>${v.model_rmse.toFixed(2)}</td><td>${v.model_mae.toFixed(2)}</td><td>${v.model_mape_pct.toFixed(2)}%</td>
              <td>${v.directional_accuracy_pct.toFixed(1)}%</td><td>${v.spearman_ic.toFixed(3)}</td><td>${v.strategy_sharpe.toFixed(2)}</td>
              <td>${v.technical_only_rmse.toFixed(2)}</td><td>${v.technical_only_dir_acc_pct.toFixed(1)}%</td>
              <td>${v.naive_rmse.toFixed(2)}</td>
              <td class="${liftCls}">${v.sentiment_lift_rmse_pct >= 0 ? '+' : ''}${v.sentiment_lift_rmse_pct.toFixed(1)}%</td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>
  `;
  section.style.display = '';
}

function aggCard(label, value, cls = '') {
  return `<div class="kpi-card">
    <div class="kpi-label">${label}</div>
    <div class="kpi-value ${cls}" style="font-size:18px">${value}</div>
  </div>`;
}

// ----------------------------------------------------------------
// Pipeline Refresh & Status Polling
// ----------------------------------------------------------------
async function triggerPipeline() {
  const btn = document.getElementById('refreshBtn');
  btn.disabled = true;
  btn.classList.add('spinning');
  btn.querySelector('span').textContent = 'Running...';
  updateRunPill({ status: 'running' });

  try {
    const res = await fetch('/api/pipeline/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: 'full', days: 10 }),
    });
    const data = await res.json();
    updateRunPill({ status: data.status, run_id: data.run_id });
    pollUntilFinished();
  } catch (err) {
    updateRunPill({ status: 'failed' });
    btn.disabled = false;
    btn.classList.remove('spinning');
    btn.querySelector('span').textContent = 'Refresh Live';
  }
}

function pollUntilFinished() {
  if (state.pollTimer) clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    try {
      const h = await apiFetch('/api/health');
      const run = h.latest_run;
      updateRunPill(run);
      if (run && run.status !== 'running') {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        const btn = document.getElementById('refreshBtn');
        btn.disabled = false;
        btn.classList.remove('spinning');
        btn.querySelector('span').textContent = 'Refresh Live';
        await fetchDashboard();
        await fetchValidation();
      }
    } catch (_) {
      // ignore transient error while background job runs
    }
  }, 4000);
}

function updateRunPill(run) {
  const pill = document.getElementById('runPill');
  if (!run) { pill.textContent = 'No runs'; pill.className = 'run-pill'; return; }
  const status = run.status || 'unknown';
  pill.className = 'run-pill ' + (status === 'completed' ? 'ok' : (status === 'running' || status === 'started') ? 'running' : status === 'failed' ? 'failed' : '');
  const ts = run.finished_at_utc || run.started_at_utc || '';
  const timeStr = ts ? new Date(ts).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '';
  pill.textContent = `Run #${run.run_id ?? '?'} · ${status}${timeStr ? ' · ' + timeStr : ''}`;
}

function escHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
