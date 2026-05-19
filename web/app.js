/* app.js — GlobeNewsWire Signal Pipeline Live Visualization */
'use strict';

// ── Constants ─────────────────────────────────────────────────────────────

const NODE_DEFS = [
  { id: 'build_url',     label: 'Build URL' },
  { id: 'scrape_pages',  label: 'Scrape Pages' },
  { id: 'fetch_bodies',  label: 'Fetch Bodies' },
  { id: 'save_articles', label: 'Save Articles' },
  { id: 'run_signals',   label: 'Run Signals' },
  { id: 'merge_output',  label: 'Merge Output' },
];

const SIGNAL_LABELS = {
  speculative_bullish: 'Spec. Bullish',
  bullish:             'Bullish',
  mildly_bullish:      'Mild Bull',
  neutral:             'Neutral',
  mildly_bearish:      'Mild Bear',
  bearish:             'Bearish',
  speculative_bearish: 'Spec. Bearish',
};

// SVG layout
const N_W  = 140, N_H = 66, GAP = 48, MX = 20, MY = 14;
const BRANCH_H = 44;
const SVG_H = MY + N_H + BRANCH_H + 6;

// ── App state ─────────────────────────────────────────────────────────────

const state = {
  ui:              'idle',
  runId:           null,
  evtSource:       null,
  counters:        { articles: 0, fetched: 0, signals: 0 },
  cardsByLink:     new Map(),
  exportFile:      null,
  articleData:     new Map(),   // link → full article from export JSON
  articleDataReady: false,
};

// ── Init ──────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', async () => {
  initTheme();
  buildPipelineSVG();
  startClock();

  try {
    const [opts, cfg] = await Promise.all([
      fetch('/api/filter-options').then(r => r.json()),
      fetch('/api/config').then(r => r.json()),
    ]);
    populateFilterOptions(opts);
    applyConfig(cfg);
  } catch (e) {
    console.warn('Could not load config/options:', e);
  }

  bindControls();
  setUiState('idle');
});

// ── Clock ─────────────────────────────────────────────────────────────────

function startClock() {
  const el = document.getElementById('clock');
  function tick() {
    el.textContent = new Date().toLocaleTimeString('en-US', {
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    });
  }
  tick();
  setInterval(tick, 1000);
}

// ── Theme ─────────────────────────────────────────────────────────────────

const THEME_KEY = 'gnw-pipeline-theme';

function initTheme() {
  const saved = localStorage.getItem(THEME_KEY) || 'dark';
  applyTheme(saved, false);
}

function applyTheme(theme, save = true) {
  document.documentElement.setAttribute('data-theme', theme);
  if (save) localStorage.setItem(THEME_KEY, theme);
  const icon = document.getElementById('theme-icon');
  if (icon) icon.textContent = theme === 'dark' ? '☀' : '☾';
}

// ── SVG pipeline builder ──────────────────────────────────────────────────

function buildPipelineSVG() {
  const n    = NODE_DEFS.length;
  const svgW = MX * 2 + n * N_W + (n - 1) * GAP;
  const cy   = MY + N_H / 2;

  const svg = svgEl('svg');
  svg.setAttribute('viewBox', `0 0 ${svgW} ${SVG_H}`);
  svg.setAttribute('width',  '100%');
  svg.setAttribute('height', SVG_H);
  svg.id = 'pipeline-svg';

  NODE_DEFS.forEach((node, i) => {
    const x = MX + i * (N_W + GAP);

    if (i < n - 1) {
      const x1 = x + N_W, x2 = x + N_W + GAP;

      const line = svgEl('line');
      setAttrs(line, { x1, y1: cy, x2, y2: cy, 'stroke-width': '1.5' });
      line.classList.add('pipeline-edge');
      line.dataset.from = node.id; line.dataset.to = NODE_DEFS[i + 1].id;
      line.dataset.state = 'pending';
      svg.appendChild(line);

      const tip = x2 - 2;
      const ah = svgEl('polygon');
      ah.setAttribute('points', `${tip-6},${cy-4} ${tip},${cy} ${tip-6},${cy+4}`);
      ah.classList.add('pipeline-arrow');
      ah.dataset.from = node.id; ah.dataset.to = NODE_DEFS[i + 1].id;
      ah.dataset.state = 'pending';
      svg.appendChild(ah);

      const particle = svgEl('circle');
      setAttrs(particle, { r: '3.5', fill: '#00d4ff' });
      particle.classList.add('edge-particle');
      particle.dataset.from = node.id; particle.dataset.to = NODE_DEFS[i + 1].id;
      particle.style.opacity = '0';
      const am = svgEl('animateMotion');
      am.setAttribute('dur', '1.6s');
      am.setAttribute('repeatCount', 'indefinite');
      am.setAttribute('path', `M ${x1},${cy} L ${x2-10},${cy}`);
      particle.appendChild(am);
      svg.appendChild(particle);
    }

    // Conditional branch below scrape_pages
    if (i === 1) {
      const bx = x + N_W / 2, by = MY + N_H, ey = by + BRANCH_H - 10;
      const dim = 'rgba(255,255,255,0.18)';

      const vline = svgEl('line');
      setAttrs(vline, { x1: bx, y1: by, x2: bx, y2: ey - 8,
        stroke: dim, 'stroke-width': '1', 'stroke-dasharray': '3 3' });
      svg.appendChild(vline);

      const dArr = svgEl('polygon');
      dArr.setAttribute('points', `${bx-4},${ey-8} ${bx},${ey-2} ${bx+4},${ey-8}`);
      dArr.setAttribute('fill', dim);
      svg.appendChild(dArr);

      const noTxt = svgEl('text');
      setAttrs(noTxt, { x: bx + 7, y: by + 18, 'font-size': '9',
        fill: 'rgba(255,255,255,0.3)', 'font-family': 'JetBrains Mono, monospace' });
      noTxt.textContent = 'no articles';
      svg.appendChild(noTxt);

      const endBox = svgEl('rect');
      setAttrs(endBox, { x: bx - 18, y: ey - 2, width: 36, height: 15, rx: 2,
        fill: 'none', stroke: dim, 'stroke-width': '1' });
      svg.appendChild(endBox);

      const endTxt = svgEl('text');
      setAttrs(endTxt, { x: bx, y: ey + 9, 'text-anchor': 'middle', 'font-size': '9',
        fill: 'rgba(255,255,255,0.3)', 'font-family': 'JetBrains Mono, monospace' });
      endTxt.textContent = 'END';
      svg.appendChild(endTxt);
    }

    const g = svgEl('g');
    g.classList.add('pipeline-node');
    g.dataset.node  = node.id;
    g.dataset.state = 'pending';

    const rect = svgEl('rect');
    setAttrs(rect, { x, y: MY, width: N_W, height: N_H, rx: 4 });
    rect.classList.add('node-rect');

    const labelTxt = svgEl('text');
    setAttrs(labelTxt, {
      x: x + N_W / 2, y: MY + N_H / 2 - 8,
      'text-anchor': 'middle', 'dominant-baseline': 'middle',
      'font-size': '9.5', 'font-family': 'JetBrains Mono, monospace',
      'letter-spacing': '0.8',
    });
    labelTxt.classList.add('node-label');
    labelTxt.textContent = node.label.toUpperCase();

    const statsTxt = svgEl('text');
    setAttrs(statsTxt, {
      x: x + N_W / 2, y: MY + N_H / 2 + 10,
      'text-anchor': 'middle', 'dominant-baseline': 'middle',
      'font-size': '8.5', 'font-family': 'JetBrains Mono, monospace',
    });
    statsTxt.classList.add('node-stats');

    g.appendChild(rect); g.appendChild(labelTxt); g.appendChild(statsTxt);
    svg.appendChild(g);
  });

  document.getElementById('pipeline-container').appendChild(svg);
}

// ── Node state ────────────────────────────────────────────────────────────

function setNodeState(nodeId, newState, statsText = '') {
  const g = document.querySelector(`.pipeline-node[data-node="${nodeId}"]`);
  if (!g) return;
  g.dataset.state = newState;
  if (statsText) {
    const st = g.querySelector('.node-stats');
    if (st) st.textContent = statsText;
  }
  // Edge particle opacity
  const particle = document.querySelector(`.edge-particle[data-to="${nodeId}"]`);
  if (particle) particle.style.opacity =
    (newState === 'running' || newState === 'complete') ? '1' : '0';

  // Edge/arrow color — drive via data-state so CSS variables apply on theme change
  document.querySelectorAll(
    `.pipeline-edge[data-to="${nodeId}"], .pipeline-arrow[data-to="${nodeId}"]`
  ).forEach(el => { el.dataset.state = newState; });
}

function resetPipelineNodes() {
  NODE_DEFS.forEach(n => {
    setNodeState(n.id, 'pending', '');
    const g = document.querySelector(`.pipeline-node[data-node="${n.id}"]`);
    if (g) { const st = g.querySelector('.node-stats'); if (st) st.textContent = ''; }
  });
  // Reset all edges to pending state
  document.querySelectorAll('.pipeline-edge, .pipeline-arrow').forEach(el => {
    el.dataset.state = 'pending';
  });
}

// ── Config population ─────────────────────────────────────────────────────

function populateFilterOptions(opts) {
  const mapping = [
    ['exchanges', 'exchanges-chips'], ['languages', 'languages-chips'],
    ['subjects',  'subjects-chips'],  ['industries','industries-chips'],
    ['tags',      'tags-chips'],      ['continents','continents-chips'],
    ['countries', 'countries-chips'],
  ];
  mapping.forEach(([key, chipId]) => {
    const list = opts[key] || [];
    const container = document.getElementById(chipId);
    if (!container || !list.length) return;
    list.forEach(val => {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.dataset.value = val;
      chip.textContent = val;
      chip.addEventListener('click', () => {
        if (!chip.classList.contains('chip--disabled'))
          chip.classList.toggle('chip--selected');
      });
      container.appendChild(chip);
    });
  });
}

function applyConfig(cfg) {
  setSegmentValue('run-mode-segment', cfg.run_mode || 'backtest');
  if (cfg.date_range?.length === 2) {
    document.getElementById('date-start').value = cfg.date_range[0] || '';
    document.getElementById('date-end').value   = cfg.date_range[1] || '';
  }
  const prov = document.getElementById('llm-provider-display');
  if (prov) prov.textContent = cfg.llm_provider || 'qgenie';

  // Pre-select chips for remaining configurable fields
  const preSelect = {
    'exchanges-chips': cfg.exchanges || [],
    'subjects-chips':  cfg.subjects  || [],
  };
  Object.entries(preSelect).forEach(([chipId, selected]) => {
    document.getElementById(chipId)?.querySelectorAll('.chip').forEach(chip => {
      if (selected.includes(chip.dataset.value)) chip.classList.add('chip--selected');
    });
  });
  toggleDateRange();
}

function setSegmentValue(segId, value) {
  document.getElementById(segId)?.querySelectorAll('.segment__btn').forEach(btn => {
    btn.classList.toggle('segment__btn--active', btn.dataset.value === value);
  });
}
function getSegmentValue(segId) {
  return document.getElementById(segId)?.querySelector('.segment__btn--active')?.dataset.value || null;
}
function toggleDateRange() {
  const field = document.getElementById('date-range-field');
  if (field) field.style.display = getSegmentValue('run-mode-segment') === 'live' ? 'none' : '';
}

// ── Chip search ───────────────────────────────────────────────────────────

function bindChipSearch() {
  document.querySelectorAll('.chip-search').forEach(input => {
    const container = document.getElementById(input.dataset.target);
    if (!container) return;
    input.addEventListener('input', () => {
      const q = input.value.toLowerCase();
      container.querySelectorAll('.chip').forEach(chip => {
        chip.classList.toggle('chip--hidden', !chip.dataset.value.toLowerCase().includes(q));
      });
    });
  });
}

// ── Controls ──────────────────────────────────────────────────────────────

function bindControls() {
  // Theme toggle
  document.getElementById('theme-toggle').addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme') || 'dark';
    applyTheme(current === 'dark' ? 'light' : 'dark');
  });

  // Mobile config toggle
  const mobileToggle = document.getElementById('config-mobile-toggle');
  const configFields  = document.getElementById('config-fields');
  if (mobileToggle && configFields) {
    mobileToggle.addEventListener('click', () => {
      const open = configFields.classList.toggle('config-fields--open');
      mobileToggle.setAttribute('aria-expanded', String(open));
    });
  }

  // Run mode segment
  document.getElementById('run-mode-segment').querySelectorAll('.segment__btn').forEach(btn => {
    btn.addEventListener('click', () => {
      if (!btn.disabled) { setSegmentValue('run-mode-segment', btn.dataset.value); toggleDateRange(); }
    });
  });
  bindChipSearch();
  document.getElementById('execute-btn').addEventListener('click', onExecuteClick);

  // Filter bar
  bindFilterControls();

  // Feed click delegation — opens modal when pipeline is complete
  document.getElementById('feed').addEventListener('click', e => {
    if (state.ui !== 'complete' || !state.articleDataReady) return;
    const card = e.target.closest('.card');
    if (card?.dataset.link) openModal(card.dataset.link);
  });

  // Modal close
  document.getElementById('modal-close').addEventListener('click', closeModal);
  document.getElementById('modal-backdrop').addEventListener('click', e => {
    if (e.target === e.currentTarget) closeModal();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeModal();
  });
}

// ── Execute / Cancel ──────────────────────────────────────────────────────

async function onExecuteClick() {
  if (state.ui === 'running') { cancelRun(); return; }
  setUiState('running');
  try {
    const res = await fetch('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(collectConfig()),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Server error ${res.status}`);
    }
    const { run_id } = await res.json();
    state.runId = run_id;
    openSSE(run_id);
  } catch (err) {
    setUiState('error', { message: err.message });
  }
}

function cancelRun() {
  if (state.evtSource) { state.evtSource.close(); state.evtSource = null; }
  setUiState('idle');
}

function collectConfig() {
  const getChips = id => {
    const sel = Array.from(document.getElementById(id)?.querySelectorAll('.chip--selected') || [])
                     .map(c => c.dataset.value);
    return sel.length ? sel : null;
  };
  const mode = getSegmentValue('run-mode-segment');
  const cfg = {
    run_mode:   mode,
    // languages and page_size intentionally omitted — server uses CONFIG defaults (English, 50)
    exchanges:  getChips('exchanges-chips'),
    subjects:   getChips('subjects-chips'),
    industries: getChips('industries-chips'),
    tags:       getChips('tags-chips'),
  };
  if (mode !== 'live') {
    cfg.date_range_start = document.getElementById('date-start').value || null;
    cfg.date_range_end   = document.getElementById('date-end').value   || null;
  }
  return cfg;
}

// ── Feed filters ──────────────────────────────────────────────────────────

function bindFilterControls() {
  const searchEl = document.getElementById('filter-search');
  const tickerEl = document.getElementById('filter-ticker');
  const signalEl = document.getElementById('filter-signal');
  const confEl   = document.getElementById('filter-confidence');
  const clearEl  = document.getElementById('filter-clear');
  if (!searchEl) return;

  [searchEl, tickerEl].forEach(el => el.addEventListener('input', applyFilters));
  [signalEl, confEl].forEach(el => el.addEventListener('change', applyFilters));

  clearEl.addEventListener('click', () => {
    searchEl.value = '';
    tickerEl.value = '';
    signalEl.value = '';
    confEl.value   = '';
    applyFilters();
    searchEl.focus();
  });
}

function applyFilters() {
  const searchRaw = (document.getElementById('filter-search')?.value  || '').toLowerCase().trim();
  const tickerRaw = (document.getElementById('filter-ticker')?.value  || '').toLowerCase().trim();
  const signalVal =  document.getElementById('filter-signal')?.value  || '';
  const confVal   =  document.getElementById('filter-confidence')?.value || '';

  const active = searchRaw || tickerRaw || signalVal || confVal;

  // Toggle visual indicator on bar and clear button
  document.getElementById('feed-filters')?.classList.toggle('filters-active', !!active);
  document.getElementById('filter-clear')?.classList.toggle('filter-clear--active', !!active);

  let visible = 0;
  let total   = 0;
  document.getElementById('feed').querySelectorAll('.card').forEach(card => {
    total++;
    const title  = (card.querySelector('.card__title')?.textContent || '').toLowerCase();
    const ticker = (card.dataset.ticker || '').toLowerCase();
    const source = (card.querySelector('.card__meta')?.textContent || '').toLowerCase();
    const signal = card.dataset.signal     || '';
    const conf   = card.dataset.confidence || '';

    const ok = (
      (!searchRaw || title.includes(searchRaw) || ticker.includes(searchRaw) || source.includes(searchRaw)) &&
      (!tickerRaw || ticker.includes(tickerRaw)) &&
      (!signalVal || signal === signalVal) &&
      (!confVal   || conf === confVal)
    );

    card.classList.toggle('card--filtered', !ok);
    if (ok) visible++;
  });

  updateFeedCount(visible, total);
}

function resetFilters() {
  ['filter-search','filter-ticker'].forEach(id => {
    const el = document.getElementById(id); if (el) el.value = '';
  });
  ['filter-signal','filter-confidence'].forEach(id => {
    const el = document.getElementById(id); if (el) el.value = '';
  });
  document.getElementById('feed-filters')?.classList.remove('filters-active');
  document.getElementById('filter-clear')?.classList.remove('filter-clear--active');
}

function updateFeedCount(visible, total) {
  const el = document.getElementById('feed-count');
  if (!el) return;
  if (visible == null) {
    // Called without args — just count
    const feed = document.getElementById('feed');
    total   = feed.querySelectorAll('.card').length;
    visible = feed.querySelectorAll('.card:not(.card--filtered)').length;
  }
  el.textContent = (visible < total)
    ? `${visible} / ${total} items`
    : `${total} items`;
}

// ── SSE ───────────────────────────────────────────────────────────────────

function openSSE(runId) {
  if (state.evtSource) state.evtSource.close();
  const es = new EventSource(`/api/stream/${runId}`);
  state.evtSource = es;
  const handlers = {
    run_started:      onRunStarted,
    node_start:       onNodeStart,
    node_complete:    onNodeComplete,
    article_fetched:  onArticleFetched,
    signal_processed: onSignalProcessed,
    run_complete:     onRunComplete,
    run_error:        onRunError,
  };
  Object.entries(handlers).forEach(([evt, fn]) => {
    es.addEventListener(evt, e => { try { fn(JSON.parse(e.data)); } catch (err) { console.error(evt, err); } });
  });
  es.onerror = () => {
    if (state.ui === 'running') setUiState('error', { message: 'SSE connection lost.' });
    es.close(); state.evtSource = null;
  };
}

function onRunStarted() {}
function onNodeStart(data) {
  setNodeState(data.node, 'running');
  setBadge('running', data.label + '…');
}
function onNodeComplete(data) {
  setNodeState(data.node, 'complete', formatNodeStats(data.node, data.stats || {}));
  if (data.node === 'build_url' && data.stats?.base_url) showUrlPreview(data.stats.base_url);
  if (data.node === 'scrape_pages' && data.stats) animateCounter('stat-articles', data.stats.article_count || 0);
}
function onArticleFetched(data) {
  prependCard(buildFetchCard(data), data.link);
  if (data.status === 'fetched') animateCounter('stat-fetched', ++state.counters.fetched);
}
function onSignalProcessed(data) {
  if (data.status !== 'processing') animateCounter('stat-signals', ++state.counters.signals);
  updateOrCreateSignalCard(data);
  const sigNode = document.querySelector('.pipeline-node[data-node="run_signals"]');
  if (sigNode && data.index && data.total) {
    const st = sigNode.querySelector('.node-stats');
    if (st) st.textContent = `${data.index} / ${data.total}`;
  }
}
function onRunComplete(data) {
  setUiState('complete');
  if (data.export_filename) {
    state.exportFile = data.export_filename;
    const link = document.getElementById('export-link');
    link.href   = `/api/export/${encodeURIComponent(data.export_filename)}`;
    link.hidden = false;
    prefetchArticleData(data.export_filename);
  }
  prependSummaryCard(data.summary);
  if (state.evtSource) { state.evtSource.close(); state.evtSource = null; }
}
function onRunError(data) {
  setUiState('error', { message: data.message });
  prependErrorCard(data.message);
  if (state.evtSource) { state.evtSource.close(); state.evtSource = null; }
}

// ── Article data prefetch ─────────────────────────────────────────────────

function prefetchArticleData(filename) {
  fetch(`/api/export/${encodeURIComponent(filename)}`)
    .then(r => r.json())
    .then(data => {
      state.articleData.clear();
      (data.articles || []).forEach(a => state.articleData.set(a.link, a));
      state.articleDataReady = true;
      document.getElementById('feed').classList.add('feed--clickable');
      const hint = document.getElementById('feed-hint');
      if (hint) hint.hidden = false;
    })
    .catch(e => console.warn('Prefetch failed:', e));
}

// ── Cards ─────────────────────────────────────────────────────────────────

function buildFetchCard(data) {
  const card = document.createElement('div');
  card.className  = 'card';
  card.dataset.link       = data.link;
  card.dataset.status     = data.status;
  card.dataset.ticker     = '';
  card.dataset.confidence = '';
  card.innerHTML = `
    <div class="card__header">
      <div class="card__badges">
        <span class="pill pill--${data.status}">${data.status.toUpperCase()}</span>
      </div>
      <span class="card__meta" style="margin:0">${esc(data.source)} · ${data.index}/${data.total}</span>
    </div>
    <div class="card__title">${esc(data.title)}</div>
    <div class="card__meta">${esc(data.date)}</div>`;
  return card;
}

function updateOrCreateSignalCard(data) {
  let card = state.cardsByLink.get(data.link);
  if (card) {
    card.dataset.status     = data.status;
    if (data.signal)     card.dataset.signal     = data.signal;
    if (data.ticker)     card.dataset.ticker     = data.ticker.toLowerCase();
    if (data.confidence) card.dataset.confidence = data.confidence;
    const badges = card.querySelector('.card__badges');
    if (badges) badges.innerHTML = buildBadgesHTML(data);
    if (data.status === 'processing') {
      document.getElementById('feed').insertBefore(card, document.getElementById('feed').firstChild);
    }
  } else {
    card = document.createElement('div');
    card.className = 'card';
    card.dataset.link       = data.link;
    card.dataset.status     = data.status;
    card.dataset.ticker     = data.ticker     ? data.ticker.toLowerCase() : '';
    card.dataset.confidence = data.confidence || '';
    if (data.signal) card.dataset.signal = data.signal;
    card.innerHTML = `
      <div class="card__header">
        <div class="card__badges">${buildBadgesHTML(data)}</div>
        <span class="card__meta" style="margin:0">${esc(data.source)} · ${data.index}/${data.total}</span>
      </div>
      <div class="card__title">${esc(data.title)}</div>
      <div class="card__meta">${esc(data.date)}</div>`;
    prependCard(card, data.link);
  }
  // Re-check filters on every signal update
  applyFilters();
}

function buildBadgesHTML(data) {
  const parts = [];
  parts.push(`<span class="pill pill--${data.status}">${data.status.toUpperCase()}</span>`);
  if (data.ticker) parts.push(`<span class="card__ticker">${esc(data.ticker)}</span>`);
  if (data.signal) {
    const cls   = data.signal.replace(/_/g, '-');
    const label = SIGNAL_LABELS[data.signal] || data.signal;
    parts.push(`<span class="pill pill--${cls}">${esc(label)}</span>`);
  }
  if (data.confidence) parts.push(`<span class="pill pill--${data.confidence}">${esc(data.confidence)}</span>`);
  return parts.join('');
}

function prependCard(card, link) {
  const feed = document.getElementById('feed');
  feed.insertBefore(card, feed.firstChild);
  state.cardsByLink.set(link, card);
  while (feed.children.length > 300) {
    const last = feed.lastChild;
    if (last?.dataset.link) state.cardsByLink.delete(last.dataset.link);
    feed.removeChild(last);
  }
  // Apply active filters to newly added card
  applyFilters();
}

function prependSummaryCard(summary) {
  if (!summary) return;
  const card = document.createElement('div');
  card.className = 'summary-card';
  card.innerHTML = `
    <div class="summary-card__title">Pipeline complete</div>
    <div class="summary-card__body">
      Total articles &nbsp; ${summary.total || 0}<br>
      Processed &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; ${summary.processed || 0}<br>
      Skipped &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; ${summary.skipped || 0}<br>
      Strategy &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; ${esc(summary.strategy || '')}
    </div>`;
  document.getElementById('feed').insertBefore(card, document.getElementById('feed').firstChild);
}

function prependErrorCard(message) {
  const card = document.createElement('div');
  card.className = 'error-card';
  card.innerHTML = `<div class="error-card__title">Error</div><div class="error-card__msg">${esc(message)}</div>`;
  document.getElementById('feed').insertBefore(card, document.getElementById('feed').firstChild);
}

// ── Node stats formatting ─────────────────────────────────────────────────

function formatNodeStats(nodeId, stats) {
  switch (nodeId) {
    case 'build_url':     return stats.base_url ? 'url ready' : '';
    case 'scrape_pages':  return stats.article_count != null ? `${stats.article_count} articles` : '';
    case 'fetch_bodies':  return [
      stats.fetched != null ? `${stats.fetched} new` : '',
      stats.cached  != null ? `${stats.cached} cached` : '',
    ].filter(Boolean).join(' · ');
    case 'save_articles': return 'saved';
    case 'run_signals':   return [
      stats.done    ? `${stats.done} done`     : '',
      stats.cached  ? `${stats.cached} cached` : '',
      stats.skipped ? `${stats.skipped} skip`  : '',
    ].filter(Boolean).join(' · ');
    case 'merge_output':  return stats.total != null ? `${stats.total} merged` : '';
    default: return '';
  }
}

// ── URL preview ───────────────────────────────────────────────────────────

function showUrlPreview(url) {
  const preview = document.getElementById('url-preview');
  const valueEl = document.getElementById('url-value');
  const openBtn = document.getElementById('url-open-btn');
  if (!preview) return;
  valueEl.textContent = url;
  if (openBtn) openBtn.href = url;
  preview.classList.remove('url-preview--hidden');
}

// ── Counter animation ─────────────────────────────────────────────────────

function animateCounter(elemId, target) {
  const el = document.getElementById(elemId);
  if (!el) return;
  const start = parseInt(el.textContent, 10) || 0;
  if (start === target) return;
  const dur = 380, ts = performance.now();
  el.classList.add('flash');
  el.addEventListener('animationend', () => el.classList.remove('flash'), { once: true });
  function tick(now) {
    const t = Math.min((now - ts) / dur, 1);
    el.textContent = Math.round(start + (target - start) * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

// ── UI state machine ──────────────────────────────────────────────────────

function setUiState(newState, meta = {}) {
  state.ui = newState;
  const badge   = document.getElementById('status-badge');
  const execBtn = document.getElementById('execute-btn');
  const panel   = document.getElementById('config-panel');

  const inputs  = panel.querySelectorAll('input, button:not(#execute-btn), .chip, .segment__btn');
  const locked  = newState === 'running';
  inputs.forEach(el => {
    el.disabled = locked;
    el.classList.toggle('chip--disabled', locked && el.classList.contains('chip'));
  });

  switch (newState) {
    case 'idle':
      badge.className = 'badge badge--idle'; badge.textContent = 'IDLE';
      execBtn.textContent = 'Execute Pipeline';
      execBtn.className   = 'btn-primary';
      execBtn.disabled    = false;
      resetPipelineNodes();
      resetFilters();
      document.getElementById('feed').innerHTML = '';
      document.getElementById('feed-count').textContent = '0 items';
      document.getElementById('feed-hint').hidden = true;
      document.getElementById('feed').classList.remove('feed--clickable');
      const expLink = document.getElementById('export-link');
      expLink.href = '#'; expLink.hidden = true;
      document.getElementById('url-preview').classList.add('url-preview--hidden');
      state.counters = { articles: 0, fetched: 0, signals: 0 };
      state.cardsByLink.clear(); state.articleData.clear();
      state.exportFile = null; state.articleDataReady = false;
      ['stat-articles','stat-fetched','stat-signals'].forEach(id => {
        const el = document.getElementById(id); if (el) el.textContent = '0';
      });
      break;

    case 'running':
      badge.className = 'badge badge--running'; badge.textContent = 'RUNNING';
      execBtn.textContent = 'Cancel';
      execBtn.className   = 'btn-primary btn-primary--running';
      execBtn.disabled    = false;
      resetFilters();
      document.getElementById('feed').innerHTML = '';
      document.getElementById('feed-count').textContent = '0 items';
      document.getElementById('feed-hint').hidden = true;
      document.getElementById('feed').classList.remove('feed--clickable');
      document.getElementById('export-link').hidden = true;
      document.getElementById('url-preview').classList.add('url-preview--hidden');
      state.counters = { articles: 0, fetched: 0, signals: 0 };
      state.cardsByLink.clear(); state.articleData.clear();
      state.exportFile = null; state.articleDataReady = false;
      ['stat-articles','stat-fetched','stat-signals'].forEach(id => {
        const el = document.getElementById(id); if (el) el.textContent = '0';
      });
      break;

    case 'complete':
      badge.className = 'badge badge--complete'; badge.textContent = 'COMPLETE';
      execBtn.textContent = 'New Run';
      execBtn.className   = 'btn-primary';
      execBtn.disabled    = false;
      break;

    case 'error':
      badge.className = 'badge badge--error'; badge.textContent = 'ERROR';
      execBtn.textContent = 'Retry';
      execBtn.className   = 'btn-primary';
      execBtn.disabled    = false;
      if (meta.message) prependErrorCard(meta.message);
      break;
  }
}

function setBadge(cls, text) {
  const b = document.getElementById('status-badge');
  if (b) { b.className = `badge badge--${cls}`; b.textContent = text; }
}

// ── Article modal ─────────────────────────────────────────────────────────

function openModal(link) {
  const article = state.articleData.get(link);
  if (!article) return;
  buildModalContent(article);
  document.getElementById('modal-backdrop').hidden = false;
  document.body.style.overflow = 'hidden';
}

function closeModal() {
  document.getElementById('modal-backdrop').hidden = true;
  document.body.style.overflow = '';
}

function buildModalContent(a) {
  // Top badges: ticker + signal + confidence
  const topBadges = document.getElementById('modal-top-badges');
  const parts = [];
  if (a.extracted?.ticker) {
    parts.push(`<span class="pill" style="color:var(--amber);border-color:var(--amber);font-size:11px;padding:3px 10px">${esc(a.extracted.ticker)}</span>`);
  }
  if (a.signal?.signal) {
    const s = a.signal.signal; const cls = s.replace(/_/g, '-');
    parts.push(`<span class="pill pill--${cls}" style="font-size:11px;padding:3px 10px">${esc(SIGNAL_LABELS[s] || s)}</span>`);
  }
  if (a.signal?.confidence) {
    parts.push(`<span class="pill pill--${a.signal.confidence}" style="font-size:11px;padding:3px 10px">${esc(a.signal.confidence)} conf</span>`);
  }
  if (!a.extracted?.ticker && !a.signal) {
    parts.push(`<span class="pill pill--skipped" style="font-size:11px;padding:3px 10px">No Signal</span>`);
  }
  topBadges.innerHTML = parts.join('');

  // Title + meta
  document.getElementById('modal-title').textContent = a.title || '';
  const meta = document.getElementById('modal-meta');
  const metaParts = [];
  if (a.source) metaParts.push(`<span>${esc(a.source)}</span>`);
  if (a.published_date) metaParts.push(`<span>${esc(a.published_date)}</span>`);
  if (a.link) metaParts.push(`<a href="${esc(a.link)}" target="_blank" rel="noopener" class="modal__meta-link">Open article ↗</a>`);
  meta.innerHTML = metaParts.join('<span class="modal__sep"> · </span>');

  // Sections
  const sections = [];

  // Signal analysis
  if (a.signal?.reasoning || a.signal?.goods?.length || a.signal?.bads?.length) {
    const sig = a.signal;
    const goodsHTML = (sig.goods || []).map(g => `<div class="modal__good">${esc(g)}</div>`).join('');
    const badsHTML  = (sig.bads  || []).map(b => `<div class="modal__bad">${esc(b)}</div>`).join('');
    sections.push(`
      <div class="modal__section">
        <div class="modal__section-title">Signal Analysis</div>
        ${sig.reasoning ? `<p class="modal__reasoning">${esc(sig.reasoning)}</p>` : ''}
        ${(goodsHTML || badsHTML) ? `<div class="modal__goods-bads">${goodsHTML}${badsHTML}</div>` : ''}
      </div>`);
  }

  // Extracted facts
  if (a.extracted) {
    const ex = a.extracted;
    const fmt = v => v == null || v === '' ? null : String(v);
    const fmtMoney = v => v ? `$${Number(v).toLocaleString()}` : null;
    const fmtShares = v => v ? Number(v).toLocaleString() : null;
    const rows = [
      ['Event Category',   fmt(ex.event_category)],
      ['Event Subtype',    fmt(ex.event_subtype)],
      ['Exchange',         fmt(ex.exchange)],
      ['Deal Size',        fmtMoney(ex.deal_size_usd)],
      ['Offering Price',   ex.offering_price_usd ? `$${ex.offering_price_usd}` : null],
      ['Shares Issued',    fmtShares(ex.shares_issued)],
      ['Overallotment',    ex.overallotment_exercised ? 'Exercised' : null],
      ['Dilutive',         ex.dilutive != null ? (ex.dilutive ? 'Yes' : 'No') : null],
      ['Binding',          ex.is_binding != null ? (ex.is_binding ? 'Yes' : 'No') : null],
      ['Use of Proceeds',  fmt(ex.use_of_proceeds)],
      ['Published Time',   ex.published_time_et ? fmt(ex.published_time_et) + ' ET' : null],
      ['After Hours',      ex.after_hours ? 'Yes' : null],
      ['Pre-Market',       ex.pre_market ? 'Yes' : null],
    ].filter(([, v]) => v !== null);
    if (rows.length) {
      sections.push(`
        <div class="modal__section">
          <div class="modal__section-title">Extracted Facts</div>
          <div class="modal__kv-grid">
            ${rows.map(([k, v]) => `<div class="modal__kv-key">${esc(k)}</div><div class="modal__kv-val">${esc(v)}</div>`).join('')}
          </div>
        </div>`);
    }
  }

  // Market data
  if (a.enriched && Object.values(a.enriched).some(v => v != null)) {
    const en = a.enriched;
    const pct = (v, d=2) => v != null ? `${Number(v).toFixed(d)}%` : null;
    const usd = v => v ? `$${Number(v).toLocaleString(undefined,{maximumFractionDigits:2})}` : null;
    const metrics = [
      ['Prev Close',    usd(en.prev_close)],
      ['Market Cap',    en.market_cap_usd ? `$${(en.market_cap_usd/1e9).toFixed(2)}B` : null],
      ['52W Low',       usd(en['52w_low'])],
      ['52W High',      usd(en['52w_high'])],
      ['Vs 52W Range',  pct(en.price_vs_52w_range)],
      ['Deal % MCap',   pct(en.deal_pct_market_cap)],
      ['Dilution',      pct(en.dilution_pct)],
      ['Offering Disc.', pct(en.offering_discount_pct)],
      ['Beta',          en.beta != null ? Number(en.beta).toFixed(2) : null],
      ['Avg Vol 30d',   en.avg_volume_30d ? Number(en.avg_volume_30d).toLocaleString() : null],
      ['Shares Out.',   en.shares_outstanding ? `${(en.shares_outstanding/1e6).toFixed(1)}M` : null],
    ].filter(([, v]) => v != null);
    if (metrics.length) {
      sections.push(`
        <div class="modal__section">
          <div class="modal__section-title">Market Data</div>
          <div class="modal__metrics-grid">
            ${metrics.map(([k, v]) => `
              <div class="modal__metric">
                <div class="modal__metric-val">${esc(v)}</div>
                <div class="modal__metric-key">${esc(k)}</div>
              </div>`).join('')}
          </div>
        </div>`);
    }
  }

  // Article body
  if (a.body) {
    sections.push(`
      <div class="modal__section">
        <div class="modal__section-title">Article</div>
        <div class="modal__body-text">${esc(a.body)}</div>
      </div>`);
  }

  document.getElementById('modal-sections').innerHTML = sections.join('') || '<div class="modal__section"><div class="modal__section-title">No data available</div></div>';

  // Reset scroll
  document.getElementById('article-modal').querySelector('.modal__scroll').scrollTop = 0;
}

// ── SVG helpers ───────────────────────────────────────────────────────────

function svgEl(tag) { return document.createElementNS('http://www.w3.org/2000/svg', tag); }
function setAttrs(el, attrs) { Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v)); }
function esc(str) {
  if (!str) return '';
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
