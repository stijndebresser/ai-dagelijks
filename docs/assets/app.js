/* AI Dagelijks — front-end (vanilla JS, geen buildstap) */
(() => {
  'use strict';

  const PAGE_SIZE = 24;
  const CATEGORIES = ['Alles', 'Onderzoek', 'Producten', 'Bedrijven', 'Beleid', 'Samenleving', 'Open source', 'Overig'];
  const CAT_SLUG = {
    'Onderzoek': 'onderzoek', 'Producten': 'producten', 'Bedrijven': 'bedrijven',
    'Beleid': 'beleid', 'Samenleving': 'samenleving', 'Open source': 'opensource', 'Overig': 'overig'
  };
  const ICONS = {
    bookmark: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4.5h12a1 1 0 0 1 1 1V20l-7-4.2L5 20V5.5a1 1 0 0 1 1-1Z"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>'
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const els = {
    todayLabel: $('#todayLabel'), editionSelect: $('#editionSelect'),
    themeToggle: $('#themeToggle'), refreshBtn: $('#refreshBtn'), brandLink: $('#brandLink'),
    tabs: $$('.tab'), savedCount: $('#savedCount'), statusText: $('#statusText'),
    editionBanner: $('#editionBanner'), heroSection: $('#heroSection'), heroGrid: $('#heroGrid'),
    heroNote: $('#heroNote'), feedHeading: $('#feedHeading'), resultCount: $('#resultCount'),
    searchInput: $('#searchInput'), searchKbd: $('#searchKbd'), sourceSelect: $('#sourceSelect'),
    sortSelect: $('#sortSelect'), clearFilters: $('#clearFilters'), categoryChips: $('#categoryChips'),
    feed: $('#feed'), emptyState: $('#emptyState'), loadMoreWrap: $('#loadMoreWrap'),
    loadMore: $('#loadMore'), footerSources: $('#footerSources'), footerMeta: $('#footerMeta'),
    year: $('#year'), toast: $('#toast')
  };

  const store = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem(key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* opslag vol of geblokkeerd */ }
    }
  };

  const state = {
    latest: null,
    view: null,
    items: [],
    edition: 'latest',
    archivedEditions: [],
    query: '',
    category: 'Alles',
    sourceId: 'all',
    sort: 'nieuw',
    tab: 'voorpagina',
    limit: PAGE_SIZE,
    saved: store.get('aid:saved', {}),
    read: new Set(store.get('aid:read', [])),
    refreshing: false,
    loaded: false
  };
  let heroIds = new Set();
  let sourceNames = new Map();
  let toastTimer = null;
  let searchTimer = null;

  /* ---------- Hulpjes ---------- */
  const esc = (value = '') => String(value).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
  const cap = (s = '') => s.charAt(0).toUpperCase() + s.slice(1);
  const norm = (s = '') => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim();

  function parseDateOnly(iso) {
    return new Date(`${iso}T12:00:00`);
  }
  const fmtLong = new Intl.DateTimeFormat('nl-NL', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const fmtDayMonthLong = new Intl.DateTimeFormat('nl-NL', { day: 'numeric', month: 'long' });
  const fmtShort = new Intl.DateTimeFormat('nl-NL', { day: 'numeric', month: 'short' });
  const fmtTime = new Intl.DateTimeFormat('nl-NL', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Amsterdam' });

  function relTime(iso) {
    const ts = new Date(iso).getTime();
    if (Number.isNaN(ts)) return '';
    const diffMin = Math.round((Date.now() - ts) / 60000);
    if (diffMin < 1) return 'net nu';
    if (diffMin < 60) return `${diffMin} min geleden`;
    const hours = Math.round(diffMin / 60);
    if (hours < 24) return `${hours} uur geleden`;
    const days = Math.round(hours / 24);
    if (days === 1) return 'gisteren';
    if (days < 7) return `${days} dagen geleden`;
    return fmtShort.format(new Date(ts));
  }

  function toast(message) {
    els.toast.textContent = message;
    els.toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove('is-visible'), 3200);
  }

  async function fetchJSON(url) {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function currentItem(id) {
    return state.items.find((i) => i.id === id)
      || (state.saved[id] && state.saved[id].item)
      || null;
  }

  /* ---------- Weergavestaat ---------- */
  function isDefaultView() {
    return state.tab === 'voorpagina' && !state.query && state.category === 'Alles'
      && state.sourceId === 'all' && state.sort === 'nieuw';
  }
  function hasActiveFilters() {
    return Boolean(state.query) || state.category !== 'Alles' || state.sourceId !== 'all' || state.sort !== 'nieuw';
  }
  function baseItems() {
    if (state.tab === 'bewaard') {
      return Object.values(state.saved)
        .sort((a, b) => b.savedAt - a.savedAt)
        .map((entry) => entry.item);
    }
    return state.items;
  }
  function matchesQuery(item, tokens) {
    if (!tokens.length) return true;
    const hay = norm(`${item.title} ${item.summary || ''} ${item.source || ''} ${item.category || ''}`);
    return tokens.every((token) => hay.includes(token));
  }
  function getFiltered() {
    const tokens = norm(state.query).split(' ').filter(Boolean);
    let items = baseItems().filter((item) => matchesQuery(item, tokens));
    if (state.category !== 'Alles') items = items.filter((item) => item.category === state.category);
    if (state.sourceId !== 'all') items = items.filter((item) => item.sourceId === state.sourceId);
    if (state.sort === 'relevant' && state.tab !== 'bewaard') {
      items = [...items].sort((a, b) => (b.score || 0) - (a.score || 0)
        || new Date(b.publishedAt) - new Date(a.publishedAt));
    }
    return items;
  }
  function pickHero(items) {
    const sorted = [...items].sort((a, b) => (b.score || 0) - (a.score || 0));
    const picks = [];
    const usedSources = new Set();
    const usedCats = new Set();
    for (const item of sorted) {
      if (picks.length >= 3) break;
      if (usedSources.has(item.source)) continue;
      if (picks.length >= 2 && usedCats.has(item.category)) continue;
      picks.push(item);
      usedSources.add(item.source);
      usedCats.add(item.category);
    }
    for (const item of sorted) {
      if (picks.length >= 3) break;
      if (!picks.includes(item)) picks.push(item);
    }
    return picks;
  }

  /* ---------- Templates ---------- */
  function coverHTML(item, eager = false) {
    const slug = CAT_SLUG[item.category] || 'overig';
    const monoSource = (item.source || 'AI').replace(/^www\./i, '');
    const mono = monoSource.split(/\s+/).map((w) => w[0]).join('').slice(0, 3).toUpperCase() || 'AI';
    const img = item.image
      ? `<img class="cover-img" src="${esc(item.image)}" alt="" loading="${eager ? 'eager' : 'lazy'}" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">`
      : '';
    return `<div class="cover cover--${slug}">${img}<div class="cover-fallback" aria-hidden="true">
      <span class="cover-kicker">AI·DAGELIJKS</span><span class="cover-mono">${esc(mono)}</span>
    </div></div>`;
  }

  function metaHTML(item) {
    const hn = item.points
      ? `<span class="hn" title="Hacker News-punten">▲ ${Number(item.points).toLocaleString('nl-NL')}</span>`
      : '';
    return `<div class="meta">
      <span class="cat-tag">${esc(item.category)}</span>
      <span class="src">${esc(item.source)}</span>
      ${hn}
      <span class="sep" aria-hidden="true">·</span>
      <time datetime="${esc(item.publishedAt)}" data-ts="${esc(item.publishedAt)}">${esc(relTime(item.publishedAt))}</time>
    </div>`;
  }

  function actionButtons(item, { compact = false } = {}) {
    const saved = Boolean(state.saved[item.id]);
    return `<div class="${compact ? 'card-foot' : 'hero-foot'}">
      <button class="action-btn${saved ? ' is-on' : ''}" type="button" data-save="${item.id}"
        aria-pressed="${saved}" aria-label="${saved ? 'Verwijder uit bewaard' : 'Bewaar dit artikel'}">
        ${ICONS.bookmark}<span>${saved ? 'Bewaard' : 'Bewaar'}</span>
      </button>
      <a class="read-link" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer" data-open="${item.id}">
        Lees artikel ${ICONS.arrow}
      </a>
    </div>`;
  }

  function heroCardHTML(item, lead) {
    const slug = CAT_SLUG[item.category] || 'overig';
    return `<article class="hero-card${lead ? ' hero-lead' : ' hero-side'} cat-${slug}" data-id="${item.id}">
      <a class="hero-main" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer" data-open="${item.id}" aria-label="${esc(item.title)}">
        ${coverHTML(item, lead)}
        <div class="hero-body">
          ${metaHTML(item)}
          <h2 class="hero-title">${esc(item.title)}</h2>
          ${item.summary ? `<p class="hero-summary">${esc(item.summary)}</p>` : ''}
        </div>
      </a>
      ${actionButtons(item)}
    </article>`;
  }

  function cardHTML(item) {
    const slug = CAT_SLUG[item.category] || 'overig';
    const isRead = state.read.has(item.id);
    return `<article class="card cat-${slug}${isRead ? ' is-read' : ''}" data-id="${item.id}">
      <a class="card-main" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer" data-open="${item.id}">
        ${coverHTML(item)}
        <div class="card-body">
          ${metaHTML(item)}
          <h3 class="card-title">${esc(item.title)}</h3>
          ${item.summary ? `<p class="card-summary">${esc(item.summary)}</p>` : ''}
        </div>
      </a>
      ${actionButtons(item, { compact: true })}
    </article>`;
  }

  /* ---------- Renderen ---------- */
  function renderTopline() {
    els.todayLabel.textContent = cap(fmtLong.format(new Date()));
    els.year.textContent = String(new Date().getFullYear());
  }

  function renderStatus() {
    if (!state.view) return;
    const stats = state.view.stats || {};
    const generated = new Date(state.view.generatedAt);
    const time = Number.isNaN(generated.getTime()) ? '' : ` · bijgewerkt ${fmtTime.format(generated)}`;
    const archive = state.edition !== 'latest' ? ` · editie ${fmtDayMonthLong.format(parseDateOnly(state.view.edition))}` : '';
    els.statusText.textContent = `${stats.items || state.items.length} artikelen · ${stats.sources || 0} bronnen${time}${archive}`;
  }

  function renderTabs() {
    const count = Object.keys(state.saved).length;
    els.savedCount.textContent = String(count);
    $$('.tab').forEach((tab) => {
      const active = tab.dataset.tab === state.tab;
      tab.classList.toggle('is-active', active);
      tab.setAttribute('aria-selected', String(active));
    });
  }

  function renderHero() {
    const show = isDefaultView() && state.items.length > 0;
    els.heroSection.hidden = !show;
    if (!show) { heroIds = new Set(); els.heroGrid.innerHTML = ''; return; }
    const hero = pickHero(state.items);
    heroIds = new Set(hero.map((i) => i.id));
    els.heroGrid.innerHTML = hero.map((item, idx) => heroCardHTML(item, idx === 0)).join('');
    els.heroNote.textContent = `${fmtLong.format(parseDateOnly(state.view.edition))}`;
  }

  function renderChips() {
    const tokens = norm(state.query).split(' ').filter(Boolean);
    const scoped = baseItems().filter((item) => matchesQuery(item, tokens)
      && (state.sourceId === 'all' || item.sourceId === state.sourceId));
    const counts = new Map();
    scoped.forEach((item) => counts.set(item.category, (counts.get(item.category) || 0) + 1));
    const total = scoped.length;
    const html = CATEGORIES.filter((cat) => cat === 'Alles' || cat === state.category || (counts.get(cat) || 0) > 0)
      .map((cat) => {
        const n = cat === 'Alles' ? total : (counts.get(cat) || 0);
        const active = state.category === cat;
        return `<button class="chip${active ? ' is-active' : ''}" type="button" data-cat="${esc(cat)}"
          aria-pressed="${active}"${n === 0 && !active ? ' disabled' : ''}>${esc(cat)}<span class="n">${n}</span></button>`;
      }).join('');
    els.categoryChips.innerHTML = html;
  }

  function renderSourceSelect() {
    const sources = (state.view && state.view.sources) || [];
    if (state.sourceId !== 'all' && !sources.some((s) => s.id === state.sourceId)) state.sourceId = 'all';
    const options = ['<option value="all">Alle bronnen</option>']
      .concat(sources.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`));
    els.sourceSelect.innerHTML = options.join('');
    els.sourceSelect.value = state.sourceId;
    els.sortSelect.value = state.sort;
    els.clearFilters.hidden = !hasActiveFilters();
  }

  function renderHeading(filtered) {
    let title = 'De rest van het nieuws';
    if (state.tab === 'bewaard') title = 'Bewaard';
    else if (state.query) title = 'Zoekresultaten';
    else if (state.category !== 'Alles') title = state.category;
    else if (state.sourceId !== 'all') title = sourceNames.get(state.sourceId) || 'Bron';
    els.feedHeading.textContent = title;
    els.resultCount.textContent = `${filtered.length} ${filtered.length === 1 ? 'artikel' : 'artikelen'}`;
  }

  function renderFeed() {
    const filtered = getFiltered();
    const defaultView = isDefaultView();
    const list = defaultView ? filtered.filter((item) => !heroIds.has(item.id)) : filtered;
    renderHeading(list);

    if (!list.length) {
      els.feed.innerHTML = '';
      els.loadMoreWrap.hidden = true;
      showEmptyForCurrentView();
      return;
    }
    els.emptyState.hidden = true;
    els.feed.innerHTML = list.slice(0, state.limit).map(cardHTML).join('');
    els.loadMoreWrap.hidden = list.length <= state.limit;
    elLoadMoreText(list.length - state.limit);
  }

  function elLoadMoreText(remaining) {
    els.loadMore.textContent = remaining > 0 ? `Meer artikelen laden (${remaining})` : 'Meer artikelen laden';
  }

  function showEmpty(html) {
    els.emptyState.innerHTML = html;
    els.emptyState.hidden = false;
    els.feed.innerHTML = '';
    els.loadMoreWrap.hidden = true;
  }

  function showEmptyForCurrentView() {
    if (state.tab === 'bewaard' && Object.keys(state.saved).length === 0) {
      showEmpty(`<div class="empty-icon">${ICONS.bookmark}</div>
        <h3>Nog niets bewaard</h3>
        <p>Klik op het bookmark-icoon bij een artikel om het hier te bewaren. Bewaarde stukken blijven staan, ook als ze uit de nieuwste editie verdwijnen.</p>
        <button class="btn" type="button" data-empty-action="home">Verken de voorpagina</button>`);
      return;
    }
    const detail = state.query
      ? ` voor “${esc(state.query)}”`
      : (state.category !== 'Alles' ? ` in ${esc(state.category)}` : '');
    showEmpty(`<div class="empty-icon"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg></div>
      <h3>Geen artikelen gevonden</h3>
      <p>Er is niets gevonden${detail}${state.sourceId !== 'all' ? ` bij ${esc(sourceNames.get(state.sourceId) || 'deze bron')}` : ''}. Probeer een andere zoekterm of wis de filters.</p>
      <button class="btn" type="button" data-empty-action="clear">Wis filters</button>`);
  }

  function renderFooter() {
    if (!state.view) return;
    sourceNames = new Map((state.view.sources || []).map((s) => [s.id, s.name]));
    els.footerSources.innerHTML = (state.view.sources || [])
      .map((s) => `<li>${esc(s.name)}</li>`).join('');
    const generated = new Date(state.view.generatedAt);
    const when = Number.isNaN(generated.getTime()) ? '—' : cap(fmtLong.format(generated)) + `, ${fmtTime.format(generated)}`;
    els.footerMeta.textContent = `Laatste refresh: ${when} · ${state.view.stats.items} artikelen uit ${state.view.stats.sources} bronnen.`;
  }

  function renderEditionSelect() {
    if (!state.latest) return;
    const latestEdition = state.latest.edition;
    const archived = state.archivedEditions || [];
    const options = [`<option value="latest">Nieuwste editie · ${esc(fmtShort.format(parseDateOnly(latestEdition)))}</option>`];
    archived.forEach((entry) => {
      if (entry.date === latestEdition) return;
      options.push(`<option value="${esc(entry.date)}">${esc(fmtDayMonthLong.format(parseDateOnly(entry.date)))} · ${entry.items} art.</option>`);
    });
    els.editionSelect.innerHTML = options.join('');
    els.editionSelect.value = state.edition;
    els.editionSelect.disabled = options.length <= 1;
  }

  function renderBanner() {
    if (state.edition === 'latest') {
      els.editionBanner.hidden = true;
      els.editionBanner.innerHTML = '';
      return;
    }
    els.editionBanner.hidden = false;
    els.editionBanner.innerHTML = `<span>Je leest de editie van <strong>${esc(cap(fmtLong.format(parseDateOnly(state.edition))))}</strong>.</span>
      <button class="btn" type="button" data-latest>Terug naar de nieuwste editie</button>`;
  }

  function refreshView({ resetLimit = false } = {}) {
    if (resetLimit) state.limit = PAGE_SIZE;
    renderTopline();
    renderStatus();
    renderTabs();
    renderSourceSelect();
    renderHero();
    renderChips();
    renderFeed();
    renderFooter();
    renderEditionSelect();
    renderBanner();
    els.searchInput.value = state.query;
    $('.search').classList.toggle('has-value', Boolean(state.query));
    els.feedHeading.dataset.mode = state.tab;
  }

  /* ---------- Acties ---------- */
  function toggleSave(id) {
    const item = currentItem(id);
    if (!item) return;
    if (state.saved[id]) {
      delete state.saved[id];
      toast('Verwijderd uit bewaard');
    } else {
      state.saved[id] = { item, savedAt: Date.now() };
      toast('Bewaard — terug te vinden onder ‘Bewaard’');
    }
    store.set('aid:saved', state.saved);
    const cardEl = document.querySelector(`[data-id="${CSS.escape(id)}"]`);
    if (cardEl && state.tab === 'bewaard') {
      refreshView();
    } else {
      renderTabs();
      // Werk alleen de knoppen en chips bij zodat de scrollpositie niet verspringt.
      $$(`[data-save="${CSS.escape(id)}"]`).forEach((btn) => {
        const saved = Boolean(state.saved[id]);
        btn.classList.toggle('is-on', saved);
        btn.setAttribute('aria-pressed', String(saved));
        btn.setAttribute('aria-label', saved ? 'Verwijder uit bewaard' : 'Bewaar dit artikel');
        const label = $('span', btn);
        if (label) label.textContent = saved ? 'Bewaard' : 'Bewaar';
      });
      renderChips();
    }
  }

  function markRead(id) {
    if (!id || state.read.has(id)) return;
    state.read.add(id);
    store.set('aid:read', Array.from(state.read).slice(-600));
    document.querySelectorAll(`[data-id="${CSS.escape(id)}"].card`).forEach((el) => el.classList.add('is-read'));
  }

  function setTab(tab) {
    if (state.tab === tab) return;
    state.tab = tab;
    state.limit = PAGE_SIZE;
    refreshView({ resetLimit: true });
  }

  function clearFilters() {
    state.query = '';
    state.category = 'Alles';
    state.sourceId = 'all';
    state.sort = 'nieuw';
    refreshView({ resetLimit: true });
  }

  async function switchEdition(value) {
    if (value === state.edition) return;
    try {
      let data;
      if (value === 'latest') data = state.latest;
      else data = await fetchJSON(`data/archive/${value}.json`);
      state.edition = value;
      state.view = data;
      state.items = data.items || [];
      state.limit = PAGE_SIZE;
      store.set('aid:edition', value);
      refreshView({ resetLimit: true });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch {
      toast('Die editie kon niet worden geladen');
      els.editionSelect.value = state.edition;
    }
  }

  async function onRefresh() {
    if (state.refreshing) return;
    state.refreshing = true;
    els.refreshBtn.classList.add('is-spinning');
    els.refreshBtn.disabled = true;
    try {
      const fresh = await fetchJSON(`data/news.json?ts=${Date.now()}`);
      const changed = !state.latest || fresh.generatedAt !== state.latest.generatedAt;
      let index = null;
      try { index = await fetchJSON(`data/archive/index.json?ts=${Date.now()}`); } catch { /* geen index */ }
      if (index && Array.isArray(index.editions)) state.archivedEditions = index.editions;
      if (changed) {
        state.latest = fresh;
        if (state.edition === 'latest') {
          state.view = fresh;
          state.items = fresh.items || [];
        }
        refreshView();
        toast(state.edition === 'latest'
          ? `Nieuwe editie geladen · ${fresh.stats.items} artikelen`
          : 'Een nieuwe editie staat klaar — kies ‘Nieuwste editie’');
      } else {
        toast('Je bent helemaal bij — geen nieuwe editie');
      }
    } catch {
      toast('Vernieuwen mislukt. Probeer het zo opnieuw.');
    } finally {
      state.refreshing = false;
      els.refreshBtn.classList.remove('is-spinning');
      els.refreshBtn.disabled = false;
    }
  }

  /* ---------- Thema ---------- */
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'light' ? '#f4f1e8' : '#0b0c0f');
    els.themeToggle.setAttribute('aria-label', theme === 'light' ? 'Schakel naar donker thema' : 'Schakel naar licht thema');
    store.set('aid:theme', theme);
  }

  /* ---------- Events ---------- */
  function bindEvents() {
    els.themeToggle.addEventListener('click', () => {
      applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
    });

    els.refreshBtn.addEventListener('click', onRefresh);

    els.brandLink.addEventListener('click', (event) => {
      event.preventDefault();
      state.tab = 'voorpagina';
      state.query = '';
      state.category = 'Alles';
      state.sourceId = 'all';
      state.sort = 'nieuw';
      if (state.edition !== 'latest') switchEdition('latest');
      else refreshView({ resetLimit: true });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    els.tabs.forEach((tab) => tab.addEventListener('click', () => setTab(tab.dataset.tab)));

    els.searchInput.addEventListener('input', () => {
      clearTimeout(searchTimer);
      const value = els.searchInput.value;
      $('.search').classList.toggle('has-value', Boolean(value));
      searchTimer = setTimeout(() => {
        state.query = value.trim();
        refreshView({ resetLimit: true });
      }, 110);
    });

    els.categoryChips.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-cat]');
      if (!btn || btn.disabled) return;
      state.category = btn.dataset.cat;
      refreshView({ resetLimit: true });
    });

    els.sourceSelect.addEventListener('change', () => {
      state.sourceId = els.sourceSelect.value;
      refreshView({ resetLimit: true });
    });

    els.sortSelect.addEventListener('change', () => {
      state.sort = els.sortSelect.value;
      refreshView({ resetLimit: true });
    });

    els.clearFilters.addEventListener('click', clearFilters);

    els.loadMore.addEventListener('click', () => {
      state.limit += PAGE_SIZE;
      renderFeed();
    });

    els.editionSelect.addEventListener('change', () => switchEdition(els.editionSelect.value));

    document.addEventListener('click', (event) => {
      const latestBtn = event.target.closest('[data-latest]');
      if (latestBtn) {
        switchEdition('latest');
        return;
      }
      const emptyBtn = event.target.closest('[data-empty-action]');
      if (emptyBtn) {
        const action = emptyBtn.dataset.emptyAction;
        if (action === 'clear') clearFilters();
        else if (action === 'home') { state.tab = 'voorpagina'; state.limit = PAGE_SIZE; refreshView({ resetLimit: true }); }
        else if (action === 'retry') window.location.reload();
        return;
      }
      const saveBtn = event.target.closest('[data-save]');
      if (saveBtn) {
        event.preventDefault();
        toggleSave(saveBtn.dataset.save);
        return;
      }
      const openEl = event.target.closest('[data-open]');
      if (openEl) markRead(openEl.dataset.open);
    });

    document.addEventListener('keydown', (event) => {
      const target = event.target;
      const typing = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
      if (event.key === '/' && !typing) {
        event.preventDefault();
        els.searchInput.focus();
        els.searchInput.select();
      } else if (event.key === 'Escape' && typing && target === els.searchInput) {
        if (els.searchInput.value) {
          els.searchInput.value = '';
          state.query = '';
          $('.search').classList.remove('has-value');
          refreshView({ resetLimit: true });
        } else {
          els.searchInput.blur();
        }
      }
    });

    setInterval(() => {
      $$('time[data-ts]').forEach((el) => { el.textContent = relTime(el.dataset.ts); });
      renderTopline();
    }, 60000);
  }

  /* ---------- Start ---------- */
  async function init() {
    applyTheme(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark');
    bindEvents();
    renderTopline();
    try {
      const [data, index] = await Promise.all([
        fetchJSON('data/news.json'),
        fetchJSON('data/archive/index.json').catch(() => ({ editions: [] }))
      ]);
      state.latest = data;
      state.view = data;
      state.items = data.items || [];
      state.archivedEditions = Array.isArray(index.editions) ? index.editions : [];
      state.loaded = true;
      state.limit = PAGE_SIZE;
      refreshView({ resetLimit: true });
    } catch (error) {
      els.heroSection.hidden = true;
      els.feedHeading.textContent = 'De krant kon niet worden geladen';
      els.resultCount.textContent = '';
      showEmpty(`<div class="empty-icon"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 8v5M12 16.5v.2"/><circle cx="12" cy="12" r="9"/></svg></div>
        <h3>Geen verbinding met de redactie</h3>
        <p>De nieuwseditie kon niet worden opgehaald. Controleer je internetverbinding en probeer het opnieuw.</p>
        <button class="btn" type="button" data-empty-action="retry">Opnieuw proberen</button>`);
      els.statusText.textContent = 'Niet geladen';
      console.error('AI Dagelijks: laden mislukt', error);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
