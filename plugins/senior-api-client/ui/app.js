/* Senior X API Client — Frontend offline (Material 3 + CodeMirror 6 Dracula) */
(() => {
  'use strict';

  const JOBCONVO_BASE_URL = 'https://app.jobconvo.com/pt-br/api/v2/';
  const ZOOM_MIN = 60;
  const ZOOM_MAX = 200;
  const ZOOM_STEP = 10;

  let jobconvoSwaggerUrl = 'https://app.jobconvo.com/pt-br/api/v2/public/swagger/';
  let canOpenStractJson = false;

  let reqEditor = null;
  let resEditor = null;
  let lastResponseBody = '';
  let lastErrorItems = [];
  let loadedEndpoints = [];
  let loadedSecuritySchemes = [];
  let allFavorites = [];
  let allHistory = [];
  let allEnvironments = [];
  let editingEnvId = null;
  let editingFavoriteId = null;
  let requestTabs = [];
  let activeTabId = null;
  let tabSeq = 1;

  let lastAuthTab = 'manual';
  let activeAuthStatus = { authenticated: false, expires_at: 0, source: '', login_mode: '', auth_header_name: '', tenant: '', has_refresh_token: false };
  let activeAuthTenant = '';
  let authCountdownTimer = null;
  let activeRequestId = '';
  let endpointFilterTimer = null;
  let toastTimer = null;

  let uiPrefs = {
    theme: 'dark',
    zoom_percent: 100,
    sidebar_collapsed: false,
    split_layout: 'side',
  };

  const $ = (id) => document.getElementById(id);

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function showToast(msg) {
    const el = $('toast');
    if (!el) return;
    el.textContent = String(msg || '');
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 3200);
  }

  function renderIconsSafe(root) {
    if (window.renderIcons) {
      window.renderIcons(root || document);
    }
  }

  async function withButtonLoading(btn, loadingLabel, asyncFn) {
    if (!btn) return asyncFn();
    const prevText = btn.textContent;
    const prevDisabled = btn.disabled;
    btn.disabled = true;
    btn.textContent = loadingLabel;
    try {
      return await asyncFn();
    } finally {
      btn.textContent = prevText;
      btn.disabled = prevDisabled;
    }
  }

  function persistPrefs(patch) {
    uiPrefs = { ...uiPrefs, ...patch };
    const bridge = api();
    if (bridge && typeof bridge.set_ui_prefs === 'function') {
      bridge.set_ui_prefs(patch).catch(() => {});
    }
  }

  /* ───── Tema, Sidebar, Layout & Zoom ───── */
  function applyTheme(theme) {
    const next = theme === 'light' ? 'light' : 'dark';
    uiPrefs.theme = next;
    document.documentElement.setAttribute('data-theme', next);
    const btn = $('btn-theme-toggle');
    if (btn) {
      btn.textContent = '';
      const span = document.createElement('span');
      span.setAttribute('data-icon', next === 'light' ? 'moon' : 'sun');
      btn.appendChild(span);
      renderIconsSafe(btn);
    }
  }

  function applySidebarCollapsed(collapsed) {
    const isCollapsed = Boolean(collapsed);
    uiPrefs.sidebar_collapsed = isCollapsed;
    const sb = $('sidebar');
    if (sb) sb.classList.toggle('is-collapsed', isCollapsed);
    const btn = $('btn-toggle-sidebar');
    if (btn) {
      btn.textContent = '';
      const span = document.createElement('span');
      span.setAttribute('data-icon', isCollapsed ? 'panel-left' : 'panel-left-close');
      btn.appendChild(span);
      renderIconsSafe(btn);
    }
  }

  function applySplitLayout(layout) {
    const next = layout === 'stacked' ? 'stacked' : 'side';
    uiPrefs.split_layout = next;
    const container = $('split-panes');
    if (container) {
      container.classList.toggle('is-stacked', next === 'stacked');
      if (next === 'stacked') {
        container.style.removeProperty('--split-left');
        container.style.removeProperty('--split-right');
      }
    }
  }

  function applyZoom(percent, save = false) {
    const clamped = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, Math.round((Number(percent) || 100) / ZOOM_STEP) * ZOOM_STEP));
    uiPrefs.zoom_percent = clamped;
    document.documentElement.style.setProperty('--zoom-factor', String(clamped / 100));
    const resetBtn = $('btnZoomReset');
    const outBtn = $('btnZoomOut');
    const inBtn = $('btnZoomIn');
    if (resetBtn) resetBtn.textContent = `${clamped}%`;
    if (outBtn) outBtn.disabled = clamped <= ZOOM_MIN;
    if (inBtn) inBtn.disabled = clamped >= ZOOM_MAX;
    if (save) persistPrefs({ zoom_percent: clamped });
    return clamped;
  }

  function initSplitter() {
    const splitter = $('pane-splitter');
    const container = $('split-panes');
    if (!splitter || !container) return;

    splitter.addEventListener('mousedown', (ev) => {
      if (container.classList.contains('is-stacked')) return;
      ev.preventDefault();
      splitter.classList.add('dragging');
      const rect = container.getBoundingClientRect();

      const onMove = (moveEv) => {
        const pct = ((moveEv.clientX - rect.left) / rect.width) * 100;
        const clamped = Math.max(25, Math.min(75, pct));
        container.style.setProperty('--split-left', `${clamped}%`);
        container.style.setProperty('--split-right', `${100 - clamped}%`);
      };
      const onUp = () => {
        splitter.classList.remove('dragging');
        window.removeEventListener('mousemove', onMove);
        window.removeEventListener('mouseup', onUp);
      };
      window.addEventListener('mousemove', onMove);
      window.addEventListener('mouseup', onUp);
    });
  }

  /* ───── Editores CodeMirror 6 ───── */
  function initEditors() {
    const factory = window.StractJsonCodeEditor && window.StractJsonCodeEditor.createEditor;
    if (!factory) return;
    reqEditor = factory($('req-body-editor'), { doc: '{\n  \n}', readOnly: false });
    resEditor = factory($('res-body-editor'), { doc: '', readOnly: true });
  }

  function getReqBody() {
    return reqEditor ? reqEditor.getValue() : '';
  }

  function setReqBody(text) {
    if (reqEditor) {
      reqEditor.setValue(String(text || ''), { resetHistory: false, silent: true });
    }
  }

  function setResBody(text, prettyJson = false) {
    let content = String(text || '');
    if (prettyJson && content.trim()) {
      try {
        content = JSON.stringify(JSON.parse(content), null, 2);
      } catch (_) {}
    }
    lastResponseBody = content;
    if (resEditor) {
      resEditor.setValue(content, { resetHistory: true, silent: true });
    }
  }

  /* ───── Key-Value Rows & Prévia Local de URL Bridge (sem IPC) ───── */
  function collectKvRows(containerId) {
    const out = {};
    const container = $(containerId);
    if (!container) return out;
    container.querySelectorAll('.kv-row').forEach((row) => {
      const inputs = row.querySelectorAll('input');
      const k = (inputs[0].value || '').trim();
      const v = inputs[1].value || '';
      if (k) out[k] = v;
    });
    return out;
  }

  function addKvRow(containerId, key = '', value = '') {
    const row = document.createElement('div');
    row.className = 'kv-row';

    const kInput = document.createElement('input');
    kInput.type = 'text';
    kInput.placeholder = 'Chave';
    kInput.value = key;
    kInput.addEventListener('input', refreshUrlPreviewLocal);

    const vInput = document.createElement('input');
    vInput.type = 'text';
    vInput.placeholder = 'Valor';
    vInput.value = value;
    vInput.addEventListener('input', refreshUrlPreviewLocal);

    const rmBtn = document.createElement('button');
    rmBtn.type = 'button';
    rmBtn.className = 'btn btn-outlined btn-sm';
    rmBtn.textContent = 'Remover';
    rmBtn.addEventListener('click', () => {
      row.remove();
      refreshUrlPreviewLocal();
    });

    row.append(kInput, vInput, rmBtn);
    $(containerId).appendChild(row);
  }

  function setKvRows(containerId, obj) {
    const container = $(containerId);
    container.textContent = '';
    Object.entries(obj || {}).forEach(([k, v]) => addKvRow(containerId, k, String(v ?? '')));
  }

  function buildSeniorXUrlLocal(p) {
    let host = String(p.host || '').trim();
    if (!host) return '';
    if (!/^https?:\/\//i.test(host)) host = `https://${host}`;
    host = host.replace(/\/+$/, '');
    const tenant = String(p.tenant || '').trim().replace(/^\/+|\/+$/g, '');
    const domain = String(p.domain || '').trim().replace(/^\/+|\/+$/g, '');
    const service = String(p.service || '').trim().replace(/^\/+|\/+$/g, '');
    const kind = String(p.kind || 'queries').trim().toLowerCase();
    const primitive = String(p.primitive || '').trim().replace(/^\/+|\/+$/g, '');
    if (!tenant || !domain || !service || !primitive) return '';
    let url = `${host}/t/${tenant}/bridge/1.0/rest/${domain}/${service}/${kind}/${primitive}`;
    const qp = new URLSearchParams();
    Object.entries(p.query_params || {}).forEach(([k, v]) => {
      if (k) qp.append(k, String(v ?? ''));
    });
    const qs = qp.toString();
    if (qs) url += `?${qs}`;
    return url;
  }

  function extractPathParamsLocal(url) {
    const raw = String(url || '');
    const seen = new Set();
    const out = [];
    const re = /(?<!\{)\{([A-Za-z_][A-Za-z0-9_.-]*)\}(?!\})/g;
    let m;
    while ((m = re.exec(raw)) !== null) {
      if (!seen.has(m[1])) {
        seen.add(m[1]);
        out.push(m[1]);
      }
    }
    return out;
  }

  function collectPathParams() {
    const out = {};
    const wrap = $('path-params-rows');
    if (!wrap) return out;
    wrap.querySelectorAll('input[data-path-param]').forEach((inp) => {
      out[inp.getAttribute('data-path-param')] = inp.value;
    });
    return out;
  }

  function syncPathParamsBar(existingValues = null) {
    const bar = $('path-params-bar');
    const rows = $('path-params-rows');
    if (!bar || !rows) return;
    const prev = existingValues || collectPathParams();
    const names = extractPathParamsLocal($('url-input').value);
    if (!names.length) {
      rows.textContent = '';
      bar.classList.add('hidden');
      return;
    }
    rows.textContent = '';
    names.forEach((name) => {
      const lbl = document.createElement('label');
      lbl.className = 'path-param-field';
      const code = document.createElement('code');
      code.textContent = `{${name}}`;
      const inp = document.createElement('input');
      inp.type = 'text';
      inp.setAttribute('data-path-param', name);
      inp.placeholder = name;
      inp.value = prev[name] || '';
      lbl.append(code, inp);
      rows.appendChild(lbl);
    });
    bar.classList.remove('hidden');
  }

  function createEmptyTab(overrides = {}) {
    const id = `tab-${tabSeq++}`;
    return {
      id,
      preset: 'senior-x',
      method: 'POST',
      host: 'platform.senior.com.br',
      tenant: '',
      domain: '',
      service: '',
      kind: 'queries',
      primitive: '',
      url: '',
      headers: {},
      query_params: {},
      path_params: {},
      body_text: '{\n  \n}',
      timeout_sec: 30,
      response: null,
      ...overrides,
    };
  }

  function snapshotActiveTab() {
    const tab = requestTabs.find((t) => t.id === activeTabId);
    if (!tab) return;
    const p = currentPayload();
    tab.preset = p.preset;
    tab.method = p.method;
    tab.host = p.host;
    tab.tenant = p.tenant;
    tab.domain = p.domain;
    tab.service = p.service;
    tab.kind = p.kind;
    tab.primitive = p.primitive;
    tab.url = p.url;
    tab.headers = p.headers;
    tab.query_params = p.query_params;
    tab.path_params = p.path_params;
    tab.body_text = p.body_text;
    tab.timeout_sec = p.timeout_sec;
  }

  function applyTabToUi(tab) {
    if (!tab) return;
    $('preset-select').value = tab.preset || 'custom';
    $('method-select').value = tab.method || 'GET';
    $('sx-host').value = tab.host || 'platform.senior.com.br';
    $('sx-tenant').value = tab.tenant || '';
    $('sx-domain').value = tab.domain || '';
    $('sx-service').value = tab.service || '';
    $('sx-kind').value = tab.kind || 'queries';
    $('sx-primitive').value = tab.primitive || '';
    $('url-input').value = tab.url || '';
    if ($('timeout-select')) $('timeout-select').value = String(tab.timeout_sec || 30);
    setKvRows('headers-rows', tab.headers || {});
    setKvRows('params-rows', tab.query_params || {});
    setReqBody(tab.body_text || '');
    updatePresetVisibility();
    syncPathParamsBar(tab.path_params || {});

    if (tab.response && tab.response.success) {
      const r = tab.response;
      const code = Number(r.status_code) || 0;
      const statusEl = $('resp-status');
      statusEl.textContent = `${code} ${r.reason || ''}`.trim();
      statusEl.className = 'status-pill ' + (code < 300 ? 'ok' : code < 400 ? 'warn' : 'err');
      statusEl.classList.remove('hidden');
      $('resp-time').textContent = `${r.duration_ms ?? 0} ms`;
      $('resp-time').classList.remove('hidden');
      $('resp-size').textContent = formatBytes(r.size_bytes);
      $('resp-size').classList.remove('hidden');
      setResBody(r.body || '', Boolean(r.isJson));
      renderHeadersTable(r.headers || {});
      updateResponseActionButtons(Boolean(r.body));
      renderErrorDiagnostics(r.parsed_error?.summary || '', r.parsed_error?.items || []);
    } else if (tab.response && !tab.response.success) {
      setResBody(tab.response.error || '');
      $('resp-status').textContent = tab.response.cancelled ? 'CANCELADA' : 'ERRO';
      $('resp-status').className = 'status-pill ' + (tab.response.cancelled ? 'warn' : 'err');
      $('resp-status').classList.remove('hidden');
      $('resp-time').classList.add('hidden');
      $('resp-size').classList.add('hidden');
      updateResponseActionButtons(false);
      renderErrorDiagnostics(tab.response.error || '', []);
    } else {
      setResBody('');
      $('resp-status').classList.add('hidden');
      $('resp-time').classList.add('hidden');
      $('resp-size').classList.add('hidden');
      updateResponseActionButtons(false);
      renderHeadersTable({});
      renderErrorDiagnostics('', []);
    }
  }

  function tabLabel(tab) {
    if (tab.primitive) return `${tab.method} ${tab.primitive}`;
    if (tab.url) {
      const clean = String(tab.url).replace(/^https?:\/\/[^/]+/i, '').split('?')[0];
      return `${tab.method} ${clean || tab.url}`;
    }
    return `${tab.method} Nova aba`;
  }

  function renderTabsBar() {
    const list = $('request-tabs-list');
    if (!list) return;
    list.textContent = '';
    requestTabs.forEach((tab) => {
      const chip = document.createElement('div');
      chip.className = 'req-tab-chip' + (tab.id === activeTabId ? ' active' : '');
      chip.setAttribute('role', 'tab');

      const badge = document.createElement('span');
      badge.className = `method-badge ${tab.method}`;
      badge.textContent = tab.method;

      const label = document.createElement('span');
      label.className = 'req-tab-label';
      label.textContent = tabLabel(tab).replace(/^[A-Z]+\s+/, '');

      const closeBtn = document.createElement('button');
      closeBtn.type = 'button';
      closeBtn.className = 'req-tab-close';
      closeBtn.textContent = '✕';
      closeBtn.title = 'Fechar aba';
      closeBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        closeRequestTab(tab.id);
      });

      chip.append(badge, label, closeBtn);
      chip.addEventListener('click', () => switchRequestTab(tab.id));
      list.appendChild(chip);
    });
  }

  function switchRequestTab(tabId) {
    if (tabId === activeTabId) return;
    snapshotActiveTab();
    activeTabId = tabId;
    const next = requestTabs.find((t) => t.id === tabId);
    applyTabToUi(next);
    renderTabsBar();
  }

  function addRequestTab(overrides = {}) {
    snapshotActiveTab();
    const tab = createEmptyTab(overrides);
    requestTabs.push(tab);
    activeTabId = tab.id;
    applyTabToUi(tab);
    renderTabsBar();
  }

  function duplicateActiveTab() {
    snapshotActiveTab();
    const cur = requestTabs.find((t) => t.id === activeTabId);
    if (!cur) return;
    addRequestTab({
      ...cur,
      headers: { ...(cur.headers || {}) },
      query_params: { ...(cur.query_params || {}) },
      path_params: { ...(cur.path_params || {}) },
      response: null,
    });
  }

  function closeRequestTab(tabId) {
    const idx = requestTabs.findIndex((t) => t.id === tabId);
    if (idx === -1) return;
    requestTabs.splice(idx, 1);
    if (!requestTabs.length) {
      const fresh = createEmptyTab();
      requestTabs.push(fresh);
      activeTabId = fresh.id;
      applyTabToUi(fresh);
    } else if (activeTabId === tabId) {
      const next = requestTabs[Math.max(0, idx - 1)];
      activeTabId = next.id;
      applyTabToUi(next);
    }
    renderTabsBar();
  }

  function currentPayload() {
    return {
      preset: $('preset-select').value,
      method: $('method-select').value,
      host: $('sx-host').value.trim(),
      tenant: $('sx-tenant').value.trim(),
      domain: $('sx-domain').value.trim(),
      service: $('sx-service').value.trim(),
      kind: $('sx-kind').value,
      primitive: $('sx-primitive').value.trim(),
      url: $('url-input').value.trim(),
      headers: collectKvRows('headers-rows'),
      query_params: collectKvRows('params-rows'),
      path_params: collectPathParams(),
      timeout_sec: Number($('timeout-select')?.value || 30),
      body_text: getReqBody(),
      openapi_path: $('openapi-endpoint-select').value || $('url-input').value.trim(),
    };
  }

  function refreshUrlPreviewLocal() {
    if ($('preset-select').value !== 'senior-x') return;
    const built = buildSeniorXUrlLocal(currentPayload());
    if (built) $('url-input').value = built;
  }

  function updatePresetVisibility() {
    const preset = $('preset-select').value;
    $('senior-x-fields').classList.toggle('hidden', preset !== 'senior-x');
    $('jobconvo-hint').classList.toggle('hidden', preset !== 'jobconvo');
    if (preset === 'jobconvo' && !$('url-input').value.trim()) {
      $('url-input').value = JOBCONVO_BASE_URL;
    }
    refreshUrlPreviewLocal();
  }

  /* ───── Helpers Auth & Bridge ───── */
  function selectAuthTab(mode) {
    const target = mode || 'manual';
    lastAuthTab = target;
    document.querySelectorAll('[data-auth-mode]').forEach((b) => {
      b.classList.toggle('active', b.getAttribute('data-auth-mode') === target);
    });
    document.querySelectorAll('.auth-pane').forEach((p) => {
      p.classList.toggle('active', p.id === `auth-pane-${target}`);
    });
  }

  function syncAuthLoginModeFields() {
    const isBridge = $('auth-login-mode').value === 'bridge';
    const hostWrap = $('auth-host-wrap');
    const tenantWrap = $('auth-tenant-wrap');
    const hostInput = $('auth-host');
    const tenantInput = $('auth-tenant');
    if (hostWrap) hostWrap.classList.toggle('hidden', !isBridge);
    if (tenantWrap) tenantWrap.classList.toggle('hidden', !isBridge);
    if (hostInput) hostInput.disabled = !isBridge;
    if (tenantInput) tenantInput.disabled = !isBridge;
  }

  function setCatalogStatus(msg) {
    const el = $('senior-catalog-status');
    if (!el) return;
    const text = String(msg || '').trim();
    el.textContent = text;
    el.classList.toggle('hidden', !text);
  }

  function parseSeniorBridgeUrl(rawUrl) {
    const s = String(rawUrl || '').trim();
    const m = s.match(/^(https?:\/\/[^/]+)?\/t\/([^/]+)\/bridge\/1\.0\/rest\/([^/]+)\/([^/]+)\/(queries|actions|entities)\/([^/?#]+)/i);
    if (!m) return null;
    return {
      host: m[1] ? m[1].replace(/^https?:\/\//i, '') : 'platform.senior.com.br',
      tenant: decodeURIComponent(m[2]),
      domain: m[3],
      service: m[4],
      kind: m[5].toLowerCase(),
      primitive: m[6],
    };
  }

  function applyTenantPlaceholder(rawUrl) {
    const url = String(rawUrl || '');
    const activeTenant = ($('sx-tenant').value || '').trim() || activeAuthTenant;
    if (!activeTenant) return url;
    return url
      .replace(/\/t\/senior\.com\.br\//gi, `/t/${activeTenant}/`)
      .replace(/\/t\/\{tenant\}\//gi, `/t/${activeTenant}/`);
  }

  function formatCountdown(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${String(r).padStart(2, '0')}`;
  }

  function authProviderLabel(st) {
    if (!st) return '';
    if (st.source === 'basic') return 'JobConvo';
    if (st.source === 'api-key') return `API Key (${st.auth_header_name || 'X-API-Key'})`;
    if (st.source === 'post-login') return 'JobConvo POST';
    if (st.source === 'manual') return 'Bearer manual';
    return 'Senior X';
  }

  function renderAuthChipLocal() {
    const chip = $('btn-auth-status');
    const label = $('auth-label');
    const refreshBtn = $('btn-auth-refresh');
    const logoutBtn = $('btn-auth-logout');
    const st = activeAuthStatus;

    chip.classList.remove('authenticated', 'expired');
    if (st && st.authenticated) {
      const expiresAt = Number(st.expires_at) || 0;
      const remaining = expiresAt > 0 ? Math.max(0, Math.round(expiresAt - Date.now() / 1000)) : 0;
      const expired = expiresAt > 0 && remaining <= 0;
      const provider = authProviderLabel(st);
      if (expired) {
        chip.classList.add('expired');
        label.textContent = `${provider} · expirado`;
      } else {
        chip.classList.add('authenticated');
        label.textContent = remaining > 0 ? `${provider} · ${formatCountdown(remaining)}` : provider;
      }
      refreshBtn.disabled = !st.has_refresh_token;
      logoutBtn.disabled = false;
    } else {
      label.textContent = 'Não autenticado';
      refreshBtn.disabled = true;
      logoutBtn.disabled = true;
      clearInterval(authCountdownTimer);
      authCountdownTimer = null;
    }
  }

  function startLocalAuthCountdown() {
    clearInterval(authCountdownTimer);
    authCountdownTimer = null;
    if (activeAuthStatus && activeAuthStatus.authenticated && Number(activeAuthStatus.expires_at) > 0) {
      authCountdownTimer = setInterval(renderAuthChipLocal, 1000);
    }
  }

  async function refreshAuthStatus() {
    const bridge = api();
    if (!bridge) return;
    const st = await bridge.auth_get_status();
    activeAuthStatus = st || { authenticated: false, expires_at: 0 };
    activeAuthTenant = (st && st.tenant) ? String(st.tenant).trim() : '';
    renderAuthChipLocal();
    startLocalAuthCountdown();
  }

  function showAuthFeedback(msg, ok) {
    const el = $('auth-feedback');
    el.textContent = String(msg || '');
    el.className = 'auth-feedback ' + (ok ? 'ok' : 'err');
    el.classList.remove('hidden');
  }

  /* ───── Resposta & Diagnóstico ───── */
  function formatBytes(n) {
    const v = Number(n) || 0;
    if (v < 1024) return `${v} B`;
    if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
    return `${(v / (1024 * 1024)).toFixed(2)} MB`;
  }

  function renderHeadersTable(headersObj) {
    const tbody = $('resp-headers-tbody');
    tbody.textContent = '';
    const entries = Object.entries(headersObj || {});
    if (!entries.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 2;
      td.className = 'empty-cell';
      td.textContent = 'Nenhum header retornado.';
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    entries.forEach(([k, v]) => {
      const tr = document.createElement('tr');
      const tdK = document.createElement('td');
      tdK.textContent = k;
      const tdV = document.createElement('td');
      tdV.textContent = String(v ?? '');
      tr.append(tdK, tdV);
      tbody.appendChild(tr);
    });
  }

  function renderErrorDiagnostics(summary, items) {
    lastErrorItems = Array.isArray(items) ? items : [];
    const summaryBox = $('error-summary-box');
    const tbody = $('errors-tbody');
    const badge = $('errors-badge');
    const insertBtn = $('btn-insert-missing');

    if (summary) {
      summaryBox.textContent = summary;
      summaryBox.classList.remove('hidden');
    } else {
      summaryBox.classList.add('hidden');
      summaryBox.textContent = '';
    }

    tbody.textContent = '';
    if (!lastErrorItems.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 4;
      td.className = 'empty-cell';
      td.textContent = summary ? 'Sem erros de campo detalhados.' : 'Nenhum erro diagnosticado.';
      tr.appendChild(td);
      tbody.appendChild(tr);
      badge.classList.add('hidden');
      insertBtn.disabled = true;
      return;
    }

    lastErrorItems.forEach((it) => {
      const tr = document.createElement('tr');
      [it.field, it.issue, it.expected_type, it.received].forEach((val) => {
        const td = document.createElement('td');
        td.textContent = String(val || '—');
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });

    badge.textContent = String(lastErrorItems.length);
    badge.classList.remove('hidden');
    insertBtn.disabled = false;
  }

  function activateTabGroup(attrName, value, idPrefix) {
    document.querySelectorAll(`[data-${attrName}]`).forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute(`data-${attrName}`) === value);
    });
    document.querySelectorAll(`[id^="${idPrefix}"]`).forEach((pane) => {
      pane.classList.toggle('active', pane.id === `${idPrefix}${value}`);
    });
  }

  function updateResponseActionButtons(hasBody) {
    $('btn-copy-response').classList.toggle('hidden', !hasBody);
    $('btn-save-response').classList.toggle('hidden', !hasBody);
    $('btn-open-stract').classList.toggle('hidden', !canOpenStractJson || !hasBody);
  }

  async function handleSend() {
    const bridge = api();
    if (!bridge) return;
    const sendBtn = $('btn-send');
    const cancelBtn = $('btn-cancel-request');
    const rid = `req-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    activeRequestId = rid;
    sendBtn.disabled = true;
    sendBtn.textContent = 'Enviando...';
    cancelBtn.classList.remove('hidden');
    try {
      const payload = currentPayload();
      payload.request_id = rid;
      payload.auto_refresh_401 = Boolean($('auth-auto-refresh-401')?.checked);
      const res = await bridge.send_request(payload);
      if (activeRequestId !== rid) return;
      if (res && res.auto_refreshed) {
        showToast('Token renovado automaticamente após 401.');
        await refreshAuthStatus();
      }
      if (res && Array.isArray(res.unresolved_variables) && res.unresolved_variables.length > 0) {
        showToast(`Variável(is) não resolvida(s): ${res.unresolved_variables.join(', ')}`);
      }
      if (!res || !res.success) {
        const curTab = requestTabs.find((t) => t.id === activeTabId);
        if (curTab) curTab.response = res || { success: false, error: 'Falha na requisição.' };
        setResBody((res && res.error) || 'Falha na requisição.');
        $('resp-status').textContent = res && res.cancelled ? 'CANCELADA' : 'ERRO';
        $('resp-status').className = 'status-pill ' + (res && res.cancelled ? 'warn' : 'err');
        $('resp-status').classList.remove('hidden');
        $('resp-time').classList.add('hidden');
        $('resp-size').classList.add('hidden');
        updateResponseActionButtons(false);
        renderErrorDiagnostics((res && res.error) || 'Falha de conexão.', []);
        return;
      }

      const code = Number(res.status_code) || 0;
      const statusEl = $('resp-status');
      statusEl.textContent = `${code} ${res.reason || ''}`.trim();
      statusEl.className = 'status-pill ' + (code < 300 ? 'ok' : code < 400 ? 'warn' : 'err');
      statusEl.classList.remove('hidden');

      $('resp-time').textContent = `${res.duration_ms ?? 0} ms`;
      $('resp-time').classList.remove('hidden');
      $('resp-size').textContent = formatBytes(res.size_bytes);
      $('resp-size').classList.remove('hidden');

      const isJson = String((res.headers && (res.headers['Content-Type'] || res.headers['content-type'])) || '').toLowerCase().includes('json')
        || String(res.body || '').trim().startsWith('{')
        || String(res.body || '').trim().startsWith('[');
      const curTabOk = requestTabs.find((t) => t.id === activeTabId);
      if (curTabOk) curTabOk.response = { ...res, isJson };
      setResBody(res.body || '', isJson);
      renderHeadersTable(res.headers || {});
      updateResponseActionButtons(Boolean(res.body));

      if (res.parsed_error) {
        renderErrorDiagnostics(res.parsed_error.summary, res.parsed_error.items || []);
        if ((res.parsed_error.items || []).length > 0) {
          activateTabGroup('res-tab', 'errors', 'res-tab-');
        }
      } else {
        renderErrorDiagnostics('', []);
        activateTabGroup('res-tab', 'body', 'res-tab-');
      }

      await loadHistory();
    } finally {
      if (activeRequestId === rid) activeRequestId = '';
      sendBtn.disabled = false;
      sendBtn.textContent = 'Enviar';
      cancelBtn.classList.add('hidden');
    }
  }

  async function handleValidate() {
    const bridge = api();
    if (!bridge) return;
    const p = currentPayload();
    const res = await bridge.validate_payload(p.body_text, p.openapi_path, p.method);
    if (!res || !res.success) {
      showToast((res && res.error) || 'Não foi possível validar.');
      return;
    }
    if (res.valid) {
      renderErrorDiagnostics('', []);
      showToast('Payload válido contra o contrato OpenAPI.');
    } else {
      renderErrorDiagnostics(`Validação pré-envio encontrou ${res.issues.length} problema(s).`, res.issues);
      activateTabGroup('res-tab', 'errors', 'res-tab-');
    }
  }

  async function handleInsertMissing() {
    const bridge = api();
    if (!bridge || !lastErrorItems.length) return;
    const res = await bridge.insert_missing_fields(getReqBody(), lastErrorItems);
    if (res && res.success) {
      setReqBody(res.body_text);
      activateTabGroup('req-tab', 'body', 'req-tab-');
      showToast('Campos faltantes inseridos no JSON.');
    }
  }

  /* ───── OpenAPI / Swagger & Endpoints (debounce + grupos por tag) ───── */
  function renderSecurityHint() {
    const el = $('auth-security-hint');
    if (!el) return;
    if (!loadedSecuritySchemes.length) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    const parts = loadedSecuritySchemes.map((s) => {
      const detail = [s.type, s.scheme, s.header_name || s.in].filter(Boolean).join(', ');
      return detail ? `${s.name} (${detail})` : s.name;
    });
    el.textContent = `Esquema(s) declarado(s) no OpenAPI: ${parts.join(' • ')}`;
    el.classList.remove('hidden');
  }

  function createEndpointRow(ep) {
    const row = document.createElement('div');
    row.className = 'endpoint-row';

    const top = document.createElement('div');
    top.className = 'endpoint-row-top';
    const badge = document.createElement('span');
    badge.className = `method-badge ${ep.method}`;
    badge.textContent = ep.method;
    const pathEl = document.createElement('span');
    pathEl.className = 'endpoint-path';
    pathEl.textContent = ep.path || '';
    top.append(badge, pathEl);
    row.appendChild(top);

    if (ep.summary) {
      const sumEl = document.createElement('div');
      sumEl.className = 'endpoint-summary';
      sumEl.textContent = ep.summary;
      row.appendChild(sumEl);
    }

    row.addEventListener('click', async () => {
      $('method-select').value = ep.method;
      const rawTarget = (ep.full_url && ep.full_url.startsWith('http')) ? ep.full_url : (ep.path || '');
      const resolvedUrl = applyTenantPlaceholder(rawTarget);
      const bridgeParts = parseSeniorBridgeUrl(resolvedUrl);

      if (bridgeParts) {
        $('preset-select').value = 'senior-x';
        $('sx-host').value = bridgeParts.host;
        if (!/^(?:senior\.com\.br|\{tenant\})$/i.test(bridgeParts.tenant)) {
          $('sx-tenant').value = bridgeParts.tenant;
        }
        $('sx-domain').value = bridgeParts.domain;
        $('sx-service').value = bridgeParts.service;
        $('sx-kind').value = bridgeParts.kind;
        $('sx-primitive').value = bridgeParts.primitive;
        $('url-input').value = resolvedUrl;
        updatePresetVisibility();
      } else if (resolvedUrl.startsWith('http')) {
        $('preset-select').value = resolvedUrl.includes('jobconvo.com') ? 'jobconvo' : 'custom';
        $('url-input').value = resolvedUrl;
        updatePresetVisibility();
      } else {
        $('url-input').value = resolvedUrl;
      }
      $('openapi-endpoint-select').value = `${ep.method}::${ep.path}`;
      await loadRulesForSelectedEndpoint();
      activateTabGroup('req-tab', 'rules', 'req-tab-');
    });

    return row;
  }

  function renderEndpointsStatus(message, isError = false, showImportHint = false) {
    const container = $('endpoints-list');
    if (!container) return;
    container.textContent = '';
    const box = document.createElement('div');
    box.className = isError ? 'empty-cell error-hint' : 'empty-cell';
    const textEl = document.createElement('div');
    textEl.textContent = String(message || '');
    box.appendChild(textEl);
    if (showImportHint) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-tonal btn-sm';
      btn.style.marginTop = '8px';
      btn.textContent = 'Importar OpenAPI local (.json/.yaml)';
      btn.addEventListener('click', () => {
        activateTabGroup('req-tab', 'rules', 'req-tab-');
        $('btn-import-openapi')?.click();
      });
      box.appendChild(btn);
    }
    container.appendChild(box);
  }

  function renderEndpointsList() {
    const container = $('endpoints-list');
    const countBadge = $('endpoints-count');
    if (!container) return;

    if (countBadge) {
      countBadge.textContent = String(loadedEndpoints.length);
      countBadge.classList.toggle('hidden', loadedEndpoints.length === 0);
    }

    const query = ($('endpoints-filter-input')?.value || '').trim().toLowerCase();
    const methodFilter = ($('endpoints-method-filter')?.value || 'ALL').toUpperCase();

    const filtered = loadedEndpoints.filter((ep) => {
      if (methodFilter !== 'ALL' && ep.method !== methodFilter) return false;
      if (!query) return true;
      const tagsTxt = Array.isArray(ep.tags) ? ep.tags.join(' ') : '';
      return (
        String(ep.path || '').toLowerCase().includes(query)
        || String(ep.summary || '').toLowerCase().includes(query)
        || tagsTxt.toLowerCase().includes(query)
      );
    });

    container.textContent = '';
    if (!filtered.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-cell';
      empty.textContent = loadedEndpoints.length
        ? 'Nenhum endpoint corresponde ao filtro.'
        : 'Importe um contrato OpenAPI/Swagger na aba Regras da API para navegar pelos endpoints.';
      container.appendChild(empty);
      return;
    }

    // Agrupa em blocos recolhíveis por tag quando houver múltiplas tags
    const groups = new Map();
    filtered.forEach((ep) => {
      const tag = (Array.isArray(ep.tags) && ep.tags.length) ? String(ep.tags[0]) : 'Geral';
      if (!groups.has(tag)) groups.set(tag, []);
      groups.get(tag).push(ep);
    });

    if (groups.size <= 1) {
      filtered.forEach((ep) => container.appendChild(createEndpointRow(ep)));
      return;
    }

    Array.from(groups.entries()).sort((a, b) => a[0].localeCompare(b[0])).forEach(([tag, eps]) => {
      const details = document.createElement('details');
      details.className = 'endpoint-tag-group';
      details.open = true;
      const summary = document.createElement('summary');
      summary.textContent = `${tag} (${eps.length})`;
      const itemsWrap = document.createElement('div');
      itemsWrap.className = 'endpoint-tag-items';
      eps.forEach((ep) => itemsWrap.appendChild(createEndpointRow(ep)));
      details.append(summary, itemsWrap);
      container.appendChild(details);
    });
  }

  function populateEndpoints(endpoints, securitySchemes = []) {
    loadedEndpoints = Array.isArray(endpoints) ? endpoints : [];
    loadedSecuritySchemes = Array.isArray(securitySchemes) ? securitySchemes : [];
    const sel = $('openapi-endpoint-select');
    sel.textContent = '';
    const emptyOpt = document.createElement('option');
    emptyOpt.value = '';
    emptyOpt.textContent = loadedEndpoints.length
      ? `Selecione um endpoint (${loadedEndpoints.length})...`
      : 'Nenhum endpoint encontrado.';
    sel.appendChild(emptyOpt);
    loadedEndpoints.forEach((ep) => {
      const opt = document.createElement('option');
      opt.value = `${ep.method}::${ep.path}`;
      opt.textContent = `${ep.method} ${ep.path}${ep.summary ? ' — ' + ep.summary : ''}`;
      sel.appendChild(opt);
    });
    renderEndpointsList();
    renderSecurityHint();
  }

  function selectedEndpointParts() {
    const raw = $('openapi-endpoint-select').value;
    if (!raw || !raw.includes('::')) return null;
    const [method, path] = raw.split('::');
    return { method, path };
  }

  async function loadRulesForSelectedEndpoint() {
    const bridge = api();
    const parts = selectedEndpointParts();
    const tbody = $('rules-tbody');
    tbody.textContent = '';
    if (!bridge || !parts) return;
    const res = await bridge.get_openapi_rules(parts.path, parts.method);
    const rules = (res && res.rules) || [];
    if (!rules.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 5;
      td.className = 'empty-cell';
      td.textContent = 'Endpoint sem schema de body JSON.';
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    rules.forEach((r) => {
      const tr = document.createElement('tr');
      [r.field, r.type, r.required ? 'Sim' : 'Não', r.format || '—', r.description || '—'].forEach((v) => {
        const td = document.createElement('td');
        td.textContent = String(v);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
  }

  /* ───── Favoritos & Histórico (com filtro instantâneo e modal M3) ───── */
  function applySavedItem(item) {
    $('preset-select').value = item.preset || 'custom';
    $('method-select').value = item.method || 'GET';
    $('sx-host').value = item.host || 'platform.senior.com.br';
    $('sx-tenant').value = item.tenant || '';
    $('sx-domain').value = item.domain || '';
    $('sx-service').value = item.service || '';
    $('sx-kind').value = item.kind || 'queries';
    $('sx-primitive').value = item.primitive || '';
    $('url-input').value = item.url || '';
    setKvRows('headers-rows', item.headers || {});
    setKvRows('params-rows', item.query_params || {});
    if (item.body_text) setReqBody(item.body_text);
    updatePresetVisibility();
  }

  function createFavoriteCard(fav) {
    const card = document.createElement('div');
    card.className = 'sidebar-item';
    const top = document.createElement('div');
    top.className = 'sidebar-item-top';
    const badge = document.createElement('span');
    badge.className = `method-badge ${fav.method}`;
    badge.textContent = fav.method;
    const title = document.createElement('span');
    title.className = 'sidebar-item-title';
    title.textContent = fav.name;

    const editBtn = document.createElement('button');
    editBtn.type = 'button';
    editBtn.className = 'btn-link';
    editBtn.textContent = '✎';
    editBtn.title = 'Editar/renomear favorito';
    editBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      openFavoriteModal(fav);
    });

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn-link danger';
    delBtn.textContent = '✕';
    delBtn.title = 'Remover favorito';
    delBtn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      const bridge = api();
      if (!bridge) return;
      await bridge.delete_favorite(fav.id);
      await loadFavorites();
    });

    top.append(badge, title, editBtn, delBtn);
    const urlEl = document.createElement('div');
    urlEl.className = 'sidebar-item-url';
    urlEl.textContent = fav.url || '';
    card.append(top, urlEl);
    card.addEventListener('click', () => applySavedItem(fav));
    return card;
  }

  function renderFavoritesList() {
    const list = $('favorites-list');
    const q = ($('favorites-search')?.value || '').trim().toLowerCase();
    const filtered = allFavorites.filter((f) => (
      !q
      || String(f.name || '').toLowerCase().includes(q)
      || String(f.folder || '').toLowerCase().includes(q)
      || String(f.url || '').toLowerCase().includes(q)
      || String(f.method || '').toLowerCase().includes(q)
    ));
    list.textContent = '';
    if (!filtered.length) {
      const empty = document.createElement('div');
      empty.className = 'muted small';
      empty.textContent = allFavorites.length ? 'Nenhum favorito encontrado.' : 'Nenhum favorito salvo.';
      list.appendChild(empty);
      return;
    }

    const groups = new Map();
    filtered.forEach((f) => {
      const folder = String(f.folder || '').trim() || 'Geral';
      if (!groups.has(folder)) groups.set(folder, []);
      groups.get(folder).push(f);
    });
    if (groups.size === 1 && groups.has('Geral')) {
      filtered.forEach((fav) => list.appendChild(createFavoriteCard(fav)));
      return;
    }
    Array.from(groups.entries()).sort((a, b) => a[0].localeCompare(b[0])).forEach(([folder, items]) => {
      const details = document.createElement('details');
      details.className = 'endpoint-tag-group';
      details.open = true;
      const summary = document.createElement('summary');
      summary.textContent = `${folder} (${items.length})`;
      const wrap = document.createElement('div');
      wrap.className = 'endpoint-tag-items';
      items.forEach((fav) => wrap.appendChild(createFavoriteCard(fav)));
      details.append(summary, wrap);
      list.appendChild(details);
    });
  }

  function renderHistoryList() {
    const list = $('history-list');
    const q = ($('history-search')?.value || '').trim().toLowerCase();
    const filtered = allHistory.filter((h) => (
      !q
      || String(h.url || '').toLowerCase().includes(q)
      || String(h.method || '').toLowerCase().includes(q)
      || String(h.status_code || '').includes(q)
    ));
    list.textContent = '';
    if (!filtered.length) {
      const empty = document.createElement('div');
      empty.className = 'muted small';
      empty.textContent = allHistory.length ? 'Nenhuma entrada encontrada.' : 'Sem requisições no histórico.';
      list.appendChild(empty);
      return;
    }
    filtered.forEach((h) => {
      const card = document.createElement('div');
      card.className = 'sidebar-item';
      const top = document.createElement('div');
      top.className = 'sidebar-item-top';
      const badge = document.createElement('span');
      badge.className = `method-badge ${h.method}`;
      badge.textContent = h.method;
      const st = document.createElement('span');
      st.className = 'small muted';
      st.textContent = h.status_code ? `${h.status_code} · ${h.duration_ms ?? 0}ms` : 'erro';
      top.append(badge, st);

      const urlEl = document.createElement('div');
      urlEl.className = 'sidebar-item-url';
      urlEl.textContent = h.url || '';
      card.append(top, urlEl);
      card.addEventListener('click', () => applySavedItem(h));
      list.appendChild(card);
    });
  }

  async function loadFavorites() {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.list_favorites();
    allFavorites = (res && res.favorites) || [];
    renderFavoritesList();
  }

  async function loadHistory() {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.list_history(50);
    allHistory = (res && res.history) || [];
    renderHistoryList();
  }

  function openFavoriteModal(existingFav = null) {
    editingFavoriteId = existingFav ? existingFav.id : null;
    $('fav-modal-title').textContent = existingFav ? 'Editar favorito' : 'Salvar favorito';
    $('fav-name-input').value = existingFav ? (existingFav.name || '') : '';
    if ($('fav-folder-input')) $('fav-folder-input').value = existingFav ? (existingFav.folder || '') : '';
    $('fav-modal-error').classList.add('hidden');
    $('modal-favorite').classList.remove('hidden');
    setTimeout(() => $('fav-name-input').focus(), 20);
  }

  function closeAllModals() {
    ['auth-modal', 'modal-favorite', 'modal-confirm-clear', 'modal-environments', 'modal-import-curl'].forEach((id) => {
      const el = $(id);
      if (el) el.classList.add('hidden');
    });
  }

  /* ───── Ambientes & Variáveis de Sessão (#409) ───── */
  function renderEnvSelector() {
    const sel = $('env-select');
    if (!sel) return;
    sel.textContent = '';
    const noneOpt = document.createElement('option');
    noneOpt.value = '';
    noneOpt.textContent = 'Sem ambiente';
    sel.appendChild(noneOpt);
    let activeVal = '';
    allEnvironments.forEach((env) => {
      const opt = document.createElement('option');
      opt.value = String(env.id);
      opt.textContent = env.name;
      if (env.is_active) activeVal = String(env.id);
      sel.appendChild(opt);
    });
    sel.value = activeVal;
  }

  function renderEnvListModal() {
    const list = $('env-list');
    if (!list) return;
    list.textContent = '';
    if (!allEnvironments.length) {
      const empty = document.createElement('div');
      empty.className = 'muted small';
      empty.textContent = 'Nenhum ambiente criado.';
      list.appendChild(empty);
      return;
    }
    allEnvironments.forEach((env) => {
      const item = document.createElement('div');
      item.className = 'sidebar-item';
      const title = document.createElement('div');
      title.className = 'sidebar-item-title';
      title.textContent = env.is_active ? `● ${env.name}` : env.name;
      item.appendChild(title);
      item.addEventListener('click', () => {
        editingEnvId = env.id;
        $('env-name-input').value = env.name || '';
        $('env-vars-input').value = JSON.stringify(env.variables || {}, null, 2);
        $('btn-delete-env').disabled = false;
        $('env-modal-error').classList.add('hidden');
      });
      list.appendChild(item);
    });
  }

  async function loadEnvironments() {
    const bridge = api();
    if (!bridge || typeof bridge.list_environments !== 'function') return;
    const res = await bridge.list_environments();
    allEnvironments = (res && res.environments) || [];
    renderEnvSelector();
    renderEnvListModal();
  }

  async function renderSessionVars() {
    const el = $('session-vars-list');
    const bridge = api();
    if (!el || !bridge || typeof bridge.list_session_vars !== 'function') return;
    const res = await bridge.list_session_vars();
    const vars = (res && res.session_vars) || {};
    const entries = Object.entries(vars);
    el.textContent = entries.length
      ? entries.map(([k, v]) => `{{${k}}} = ${v}`).join(' • ')
      : 'Nenhuma variável de sessão.';
  }

  /* ───── Bindings ───── */
  function bindEvents() {
    $('preset-select').addEventListener('change', updatePresetVisibility);
    ['sx-host', 'sx-tenant', 'sx-domain', 'sx-service', 'sx-kind', 'sx-primitive'].forEach((id) => {
      $(id).addEventListener('input', refreshUrlPreviewLocal);
      $(id).addEventListener('change', refreshUrlPreviewLocal);
    });

    $('btn-send').addEventListener('click', handleSend);
    $('btn-cancel-request').addEventListener('click', async () => {
      const bridge = api();
      if (bridge && activeRequestId && typeof bridge.cancel_request === 'function') {
        await bridge.cancel_request(activeRequestId);
        showToast('Cancelando requisição...');
      }
    });
    $('btn-validate').addEventListener('click', handleValidate);
    $('btn-insert-missing').addEventListener('click', handleInsertMissing);
    $('btn-add-param').addEventListener('click', () => addKvRow('params-rows'));
    $('btn-add-header').addEventListener('click', () => addKvRow('headers-rows'));

    document.querySelectorAll('[data-sidebar]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.getAttribute('data-sidebar');
        document.querySelectorAll('[data-sidebar]').forEach((b) => b.classList.toggle('active', b === btn));
        document.querySelectorAll('.sidebar-panel').forEach((p) => p.classList.toggle('active', p.id === `panel-${key}`));
      });
    });
    $('favorites-search').addEventListener('input', renderFavoritesList);
    $('history-search').addEventListener('input', renderHistoryList);

    document.querySelectorAll('[data-req-tab]').forEach((btn) => {
      btn.addEventListener('click', () => activateTabGroup('req-tab', btn.getAttribute('data-req-tab'), 'req-tab-'));
    });
    document.querySelectorAll('[data-res-tab]').forEach((btn) => {
      btn.addEventListener('click', () => activateTabGroup('res-tab', btn.getAttribute('data-res-tab'), 'res-tab-'));
    });

    // Tema, Sidebar, Layout & Zoom
    $('btn-theme-toggle').addEventListener('click', () => {
      const next = uiPrefs.theme === 'light' ? 'dark' : 'light';
      applyTheme(next);
      persistPrefs({ theme: next });
    });
    $('btn-toggle-sidebar').addEventListener('click', () => {
      const next = !uiPrefs.sidebar_collapsed;
      applySidebarCollapsed(next);
      persistPrefs({ sidebar_collapsed: next });
    });
    $('btn-layout-toggle').addEventListener('click', () => {
      const next = uiPrefs.split_layout === 'stacked' ? 'side' : 'stacked';
      applySplitLayout(next);
      persistPrefs({ split_layout: next });
    });
    $('btnZoomOut').addEventListener('click', () => applyZoom(uiPrefs.zoom_percent - ZOOM_STEP, true));
    $('btnZoomIn').addEventListener('click', () => applyZoom(uiPrefs.zoom_percent + ZOOM_STEP, true));
    $('btnZoomReset').addEventListener('click', () => applyZoom(100, true));
    window.addEventListener('wheel', (ev) => {
      if (ev.ctrlKey || ev.metaKey) {
        ev.preventDefault();
        const delta = ev.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP;
        applyZoom(uiPrefs.zoom_percent + delta, true);
      }
    }, { passive: false });

    // Modal Favorito M3
    $('btn-save-fav').addEventListener('click', () => openFavoriteModal(null));
    $('btn-close-fav-modal').addEventListener('click', () => $('modal-favorite').classList.add('hidden'));
    $('btn-cancel-fav-modal').addEventListener('click', () => $('modal-favorite').classList.add('hidden'));
    $('btn-confirm-fav-modal').addEventListener('click', async () => {
      const bridge = api();
      const name = $('fav-name-input').value.trim();
      if (!name) {
        $('fav-modal-error').textContent = 'Informe um nome para o favorito.';
        $('fav-modal-error').classList.remove('hidden');
        return;
      }
      if (!bridge) return;
      const folder = $('fav-folder-input') ? $('fav-folder-input').value.trim() : '';
      let payload;
      if (editingFavoriteId) {
        const prev = allFavorites.find((f) => f.id === editingFavoriteId) || currentPayload();
        payload = { ...prev, id: editingFavoriteId, name, folder };
      } else {
        payload = { ...currentPayload(), name, folder };
      }
      const res = await bridge.save_favorite(payload);
      if (res && res.success) {
        $('modal-favorite').classList.add('hidden');
        showToast(editingFavoriteId ? 'Favorito atualizado.' : 'Favorito salvo.');
        await loadFavorites();
      } else {
        $('fav-modal-error').textContent = (res && res.error) || 'Erro ao salvar favorito.';
        $('fav-modal-error').classList.remove('hidden');
      }
    });
    $('fav-name-input').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        ev.preventDefault();
        $('btn-confirm-fav-modal').click();
      }
    });

    // Modal Confirmação Limpar Histórico
    $('btn-clear-history').addEventListener('click', () => $('modal-confirm-clear').classList.remove('hidden'));
    $('btn-close-clear-modal').addEventListener('click', () => $('modal-confirm-clear').classList.add('hidden'));
    $('btn-cancel-clear-history').addEventListener('click', () => $('modal-confirm-clear').classList.add('hidden'));
    $('btn-confirm-clear-history').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.clear_history();
      $('modal-confirm-clear').classList.add('hidden');
      if (res && res.success) {
        showToast('Histórico limpo.');
        await loadHistory();
      }
    });

    // Múltiplas abas, Path Params, cURL & Timeout (#408)
    $('btn-new-tab').addEventListener('click', () => addRequestTab());
    $('btn-duplicate-tab').addEventListener('click', duplicateActiveTab);
    $('url-input').addEventListener('input', () => {
      syncPathParamsBar();
      snapshotActiveTab();
      renderTabsBar();
    });
    $('method-select').addEventListener('change', () => {
      snapshotActiveTab();
      renderTabsBar();
    });
    $('btn-copy-curl').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.build_curl !== 'function') return;
      const res = await bridge.build_curl(currentPayload());
      if (res && res.success && res.curl) {
        try {
          await navigator.clipboard.writeText(res.curl);
          showToast('Comando cURL sanitizado copiado!');
        } catch (_) {
          showToast('Não foi possível copiar o cURL.');
        }
      }
    });
    $('btn-import-curl').addEventListener('click', () => {
      $('curl-input').value = '';
      $('curl-modal-error').classList.add('hidden');
      $('modal-import-curl').classList.remove('hidden');
      setTimeout(() => $('curl-input').focus(), 20);
    });
    $('btn-close-curl-modal').addEventListener('click', () => $('modal-import-curl').classList.add('hidden'));
    $('btn-cancel-import-curl').addEventListener('click', () => $('modal-import-curl').classList.add('hidden'));
    $('btn-confirm-import-curl').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.parse_curl !== 'function') return;
      const res = await bridge.parse_curl($('curl-input').value);
      if (!res || !res.success) {
        $('curl-modal-error').textContent = (res && res.error) || 'Comando cURL inválido.';
        $('curl-modal-error').classList.remove('hidden');
        return;
      }
      $('preset-select').value = res.url.includes('jobconvo.com') ? 'jobconvo' : 'custom';
      $('method-select').value = res.method || 'GET';
      $('url-input').value = res.url || '';
      setKvRows('headers-rows', res.headers || {});
      if (res.body_text) setReqBody(res.body_text);
      updatePresetVisibility();
      syncPathParamsBar();

      const moveAuth = Boolean($('curl-move-auth-memory')?.checked);
      if (res.detected_auth && moveAuth) {
        if (res.detected_auth.type === 'bearer') {
          await bridge.auth_set_manual_token(res.detected_auth.token, 0);
          await refreshAuthStatus();
          showToast('cURL importado! Bearer token movido para sessão em memória.');
        } else if (res.detected_auth.type === 'basic') {
          await bridge.auth_set_basic(res.detected_auth.username, res.detected_auth.password);
          await refreshAuthStatus();
          showToast('cURL importado! Credenciais Basic movidas para sessão em memória.');
        }
      } else {
        showToast('cURL importado para a aba atual.');
      }
      snapshotActiveTab();
      renderTabsBar();
      $('modal-import-curl').classList.add('hidden');
    });

    // Fechar modais ao clicar no backdrop
    ['auth-modal', 'modal-favorite', 'modal-confirm-clear', 'modal-environments', 'modal-import-curl'].forEach((id) => {
      const el = $(id);
      if (el) {
        el.addEventListener('click', (ev) => {
          if (ev.target === el) el.classList.add('hidden');
        });
      }
    });

    // Ambientes, Coleções & Extração (#409)
    $('env-select').addEventListener('change', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.set_active_environment !== 'function') return;
      const val = $('env-select').value;
      await bridge.set_active_environment(val ? Number(val) : null);
      await loadEnvironments();
    });
    $('btn-manage-envs').addEventListener('click', async () => {
      editingEnvId = null;
      $('env-name-input').value = '';
      $('env-vars-input').value = '{}';
      $('btn-delete-env').disabled = true;
      $('env-modal-error').classList.add('hidden');
      await loadEnvironments();
      await renderSessionVars();
      $('modal-environments').classList.remove('hidden');
    });
    $('btn-close-env-modal').addEventListener('click', () => $('modal-environments').classList.add('hidden'));
    $('btn-new-env').addEventListener('click', () => {
      editingEnvId = null;
      $('env-name-input').value = '';
      $('env-vars-input').value = '{\n  "host": "platform.senior.com.br",\n  "tenant": ""\n}';
      $('btn-delete-env').disabled = true;
      $('env-modal-error').classList.add('hidden');
    });
    $('btn-save-env').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const name = $('env-name-input').value.trim();
      let vars;
      try {
        vars = JSON.parse($('env-vars-input').value || '{}');
      } catch (err) {
        $('env-modal-error').textContent = `JSON inválido: ${err.message}`;
        $('env-modal-error').classList.remove('hidden');
        return;
      }
      const prevEnv = allEnvironments.find((e) => e.id === editingEnvId);
      const res = await bridge.save_environment({
        id: editingEnvId || undefined,
        name,
        variables: vars,
        is_active: prevEnv ? prevEnv.is_active : (allEnvironments.length === 0),
      });
      if (res && res.success) {
        editingEnvId = res.id;
        $('env-modal-error').classList.add('hidden');
        showToast('Ambiente salvo.');
        await loadEnvironments();
      } else {
        $('env-modal-error').textContent = (res && res.error) || 'Erro ao salvar ambiente.';
        $('env-modal-error').classList.remove('hidden');
      }
    });
    $('btn-delete-env').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || !editingEnvId) return;
      await bridge.delete_environment(editingEnvId);
      editingEnvId = null;
      $('env-name-input').value = '';
      $('env-vars-input').value = '{}';
      $('btn-delete-env').disabled = true;
      showToast('Ambiente removido.');
      await loadEnvironments();
    });
    $('btn-clear-session-vars').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      await bridge.clear_session_vars();
      await renderSessionVars();
      showToast('Variáveis de sessão limpas.');
    });

    $('btn-export-collection').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.export_collection_dialog !== 'function') return;
      const res = await bridge.export_collection_dialog('');
      if (res && res.cancelled) return;
      showToast(res && res.success ? `Coleção exportada (${res.count} favoritos sanitizados).` : ((res && res.error) || 'Erro ao exportar coleção.'));
    });
    $('btn-import-collection').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.import_collection_dialog !== 'function') return;
      const res = await bridge.import_collection_dialog();
      if (res && res.cancelled) return;
      if (res && res.success) {
        showToast(`${res.imported} favorito(s) importado(s) com segurança.`);
        await loadFavorites();
      } else {
        showToast((res && res.error) || 'Erro ao importar coleção.');
      }
    });

    $('btn-extract-copy').addEventListener('click', async () => {
      const bridge = api();
      const expr = $('extract-path-input').value.trim();
      if (!bridge || !lastResponseBody || !expr) return;
      const res = await bridge.extract_response_value(lastResponseBody, expr);
      if (!res || !res.success) {
        showToast((res && res.error) || 'Campo não encontrado.');
        return;
      }
      try {
        await navigator.clipboard.writeText(res.value);
        showToast(`Copiado: ${res.value.slice(0, 60)}`);
      } catch (_) {
        showToast(`Valor: ${res.value.slice(0, 80)}`);
      }
    });
    $('btn-extract-save-var').addEventListener('click', async () => {
      const bridge = api();
      const expr = $('extract-path-input').value.trim();
      if (!bridge || !lastResponseBody || !expr) return;
      const res = await bridge.extract_response_value(lastResponseBody, expr);
      if (!res || !res.success) {
        showToast((res && res.error) || 'Campo não encontrado.');
        return;
      }
      const varName = expr.split('.').pop().replace(/\[\d+\]/g, '') || 'extracted';
      await bridge.set_session_var(varName, res.value);
      await renderSessionVars();
      showToast(`Variável de sessão salva: {{${varName}}}`);
    });

    // Ações da resposta
    $('btn-copy-response').addEventListener('click', async () => {
      if (!lastResponseBody) return;
      try {
        await navigator.clipboard.writeText(lastResponseBody);
        showToast('Resposta copiada para a área de transferência.');
      } catch (_) {
        showToast('Não foi possível copiar automaticamente.');
      }
    });
    $('btn-save-response').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || !lastResponseBody || typeof bridge.save_response_file_dialog !== 'function') return;
      const res = await bridge.save_response_file_dialog(lastResponseBody, 'resposta.json');
      if (res && res.cancelled) return;
      if (res && res.success) {
        showToast('Resposta salva com sucesso.');
      } else {
        showToast((res && res.error) || 'Erro ao salvar resposta.');
      }
    });
    $('btn-open-stract').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || !lastResponseBody) return;
      const res = await bridge.open_in_stract_json(lastResponseBody);
      showToast(res && res.success ? 'Resposta aberta no Stract JSON.' : ((res && res.error) || 'Erro ao abrir no Stract JSON.'));
    });

    /* OpenAPI */
    $('btn-openapi-file').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.import_openapi_file_dialog();
      if (res && res.cancelled) return;
      if (res && res.success) {
        populateEndpoints(res.endpoints || [], res.security_schemes || []);
        showToast(`Contrato carregado: ${res.title}`);
      } else {
        showToast((res && res.error) || 'Erro ao importar contrato.');
      }
    });
    $('btn-openapi-url').addEventListener('click', async () => {
      const bridge = api();
      const url = $('openapi-url-input').value.trim();
      if (!bridge || !url) return;
      const res = await withButtonLoading($('btn-openapi-url'), 'Carregando...', () => bridge.import_openapi_url(url));
      if (res && res.success) {
        populateEndpoints(res.endpoints || [], res.security_schemes || []);
        showToast(`Contrato carregado: ${res.title}`);
      } else {
        showToast((res && res.error) || 'Erro ao carregar contrato pela URL.');
      }
    });
    $('btn-load-jobconvo-swagger').addEventListener('click', async () => {
      $('openapi-url-input').value = jobconvoSwaggerUrl;
      activateTabGroup('req-tab', 'rules', 'req-tab-');
      const bridge = api();
      if (!bridge) return;
      const res = await withButtonLoading($('btn-load-jobconvo-swagger'), 'Carregando...', () => bridge.import_openapi_url(jobconvoSwaggerUrl));
      if (res && res.success) {
        populateEndpoints(res.endpoints || [], res.security_schemes || []);
        showToast('Swagger JobConvo carregado.');
      } else {
        showToast((res && res.error) || 'Falha ao carregar Swagger JobConvo.');
      }
    });

    /* Catálogo em cascata dev.senior.com.br */
    $('btn-load-senior-catalog').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || typeof bridge.fetch_senior_products !== 'function') return;
      setCatalogStatus('Carregando produtos de dev.senior.com.br...');
      const res = await withButtonLoading($('btn-load-senior-catalog'), 'Carregando...', () => bridge.fetch_senior_products());
      const prodSel = $('senior-product-select');
      const catSel = $('senior-category-select');
      catSel.textContent = '';
      const catEmpty = document.createElement('option');
      catEmpty.value = '';
      catEmpty.textContent = 'Categoria...';
      catSel.appendChild(catEmpty);
      catSel.disabled = true;

      if (!res || !res.success) {
        prodSel.disabled = true;
        setCatalogStatus((res && res.error) || 'Falha ao carregar catálogo Senior.');
        return;
      }

      prodSel.textContent = '';
      const emptyOpt = document.createElement('option');
      emptyOpt.value = '';
      emptyOpt.textContent = `Selecione o produto (${res.products.length})...`;
      prodSel.appendChild(emptyOpt);
      res.products.forEach((p) => {
        const opt = document.createElement('option');
        opt.value = p.id;
        opt.textContent = p.label || p.id;
        prodSel.appendChild(opt);
      });
      prodSel.disabled = false;
      setCatalogStatus(`${res.products.length} produto(s) disponível(is)${res.cached ? ' (cache)' : ''}.`);
    });
    $('senior-product-select').addEventListener('change', async () => {
      const bridge = api();
      const prodId = $('senior-product-select').value;
      const catSel = $('senior-category-select');
      catSel.textContent = '';
      const emptyOpt = document.createElement('option');
      emptyOpt.value = '';
      emptyOpt.textContent = 'Categoria...';
      catSel.appendChild(emptyOpt);
      catSel.disabled = true;
      if (!bridge || !prodId) return;

      $('senior-product-select').disabled = true;
      setCatalogStatus(`Carregando categorias de '${prodId}'...`);
      try {
        const res = await bridge.fetch_senior_categories(prodId);
        if (!res || !res.success) {
          setCatalogStatus((res && res.error) || 'Nenhuma categoria encontrada.');
          return;
        }
        emptyOpt.textContent = `Selecione a categoria (${res.categories.length})...`;
        res.categories.forEach((c) => {
          const opt = document.createElement('option');
          opt.value = c.id;
          opt.textContent = c.label || c.id;
          catSel.appendChild(opt);
        });
        catSel.disabled = false;
        setCatalogStatus(`${res.categories.length} categoria(s) em '${prodId}'${res.cached ? ' (cache)' : ''}.`);
      } finally {
        $('senior-product-select').disabled = false;
      }
    });
    $('senior-category-select').addEventListener('change', async () => {
      const bridge = api();
      const prodId = $('senior-product-select').value;
      const catId = $('senior-category-select').value;
      if (!bridge || !prodId || !catId) return;

      $('senior-category-select').disabled = true;
      const loadingMsg = `Baixando spec OpenAPI de ${prodId}/${catId}...`;
      setCatalogStatus(loadingMsg);
      renderEndpointsStatus(loadingMsg, false, false);
      try {
        const res = await bridge.fetch_senior_category_spec(prodId, catId);
        if (!res || !res.success) {
          const errMsg = (res && res.error) || 'Spec não encontrado para esta categoria.';
          setCatalogStatus(errMsg);
          renderEndpointsStatus(errMsg, true, true);
          return;
        }
        const endpoints = res.endpoints || [];
        populateEndpoints(endpoints, res.security_schemes || []);
        if (!endpoints.length) {
          renderEndpointsStatus(
            `Spec carregado (${res.title}), mas nenhum endpoint foi listado.`,
            false,
            true,
          );
        }
        setCatalogStatus(`${res.title}: ${endpoints.length} endpoint(s)${res.cached ? ' (cache)' : ''}.`);
      } finally {
        $('senior-category-select').disabled = false;
      }
    });

    // Debounce de 120ms no filtro de Endpoints
    $('endpoints-filter-input').addEventListener('input', () => {
      clearTimeout(endpointFilterTimer);
      endpointFilterTimer = setTimeout(renderEndpointsList, 120);
    });
    $('endpoints-method-filter').addEventListener('change', renderEndpointsList);
    $('openapi-endpoint-select').addEventListener('change', loadRulesForSelectedEndpoint);

    $('btn-generate-example').addEventListener('click', async () => {
      const bridge = api();
      const parts = selectedEndpointParts();
      if (!bridge || !parts) {
        showToast('Selecione um endpoint do contrato primeiro.');
        return;
      }
      const res = await bridge.generate_example_payload(parts.path, parts.method);
      if (res && res.success) {
        setReqBody(res.payload);
        $('method-select').value = parts.method;
        activateTabGroup('req-tab', 'body', 'req-tab-');
        showToast('Payload exemplo gerado.');
      } else {
        showToast((res && res.error) || 'Falha ao gerar payload exemplo.');
      }
    });

    /* Auth Modal */
    $('auth-login-mode').addEventListener('change', syncAuthLoginModeFields);
    syncAuthLoginModeFields();

    $('btn-auth-status').addEventListener('click', () => {
      $('auth-host').value = $('sx-host').value.trim() || 'platform.senior.com.br';
      $('auth-tenant').value = $('sx-tenant').value.trim();
      $('auth-feedback').classList.add('hidden');
      const preset = $('preset-select').value;
      if (preset === 'senior-x') selectAuthTab('login');
      else if (preset === 'jobconvo') selectAuthTab('basic');
      else selectAuthTab(lastAuthTab || 'manual');
      syncAuthLoginModeFields();
      $('auth-modal').classList.remove('hidden');
    });
    $('btn-close-auth').addEventListener('click', () => $('auth-modal').classList.add('hidden'));

    document.querySelectorAll('[data-auth-mode]').forEach((btn) => {
      btn.addEventListener('click', () => selectAuthTab(btn.getAttribute('data-auth-mode')));
    });

    $('btn-auth-login').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await withButtonLoading($('btn-auth-login'), 'Autenticando...', () =>
        bridge.auth_login({
          login_mode: $('auth-login-mode').value,
          host: $('auth-host').value.trim(),
          tenant: $('auth-tenant').value.trim(),
          username: $('auth-username').value.trim(),
          password: $('auth-password').value,
        })
      );
      $('auth-password').value = '';
      if (res && res.success) {
        showAuthFeedback('Autenticado com sucesso (sessão apenas em memória).', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Falha na autenticação.', false);
      }
    });

    $('btn-auth-refresh').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await withButtonLoading($('btn-auth-refresh'), 'Renovando...', () => bridge.auth_refresh());
      if (res && res.success) {
        showAuthFeedback('Token renovado com sucesso.', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Falha ao renovar token.', false);
      }
    });

    const doLogout = async () => {
      const bridge = api();
      if (!bridge) return;
      await bridge.auth_logout();
      showAuthFeedback('Sessão encerrada e removida da memória.', true);
      await refreshAuthStatus();
    };
    ['btn-auth-logout', 'btn-auth-logout-manual', 'btn-auth-logout-basic', 'btn-auth-logout-post'].forEach((id) => {
      $(id).addEventListener('click', doLogout);
    });

    $('btn-auth-set-manual').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const token = $('auth-manual-token').value.trim();
      const kind = $('auth-manual-kind').value;
      const res = kind === 'api-key'
        ? await bridge.auth_set_api_key(token, $('auth-api-key-header').value.trim() || 'X-API-Key')
        : await bridge.auth_set_manual_token(token, 0);
      $('auth-manual-token').value = '';
      if (res && res.success) {
        showAuthFeedback('Credencial aplicada em memória.', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Credencial inválida.', false);
      }
    });

    $('btn-auth-set-basic').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const user = $('auth-basic-username').value.trim();
      const pwd = $('auth-basic-password').value;
      $('auth-basic-password').value = '';
      const res = await bridge.auth_set_basic(user, pwd);
      if (res && res.success) {
        showAuthFeedback('Auth JobConvo aplicada em memória.', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Credenciais inválidas.', false);
      }
    });

    $('btn-auth-post-login').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const url = $('auth-post-url').value.trim();
      const body = $('auth-post-body').value;
      $('auth-post-body').value = '';
      const res = await withButtonLoading($('btn-auth-post-login'), 'Autenticando...', () =>
        bridge.auth_login_token_endpoint({ url, body })
      );
      if (res && res.success) {
        showAuthFeedback('Login POST concluído (token mantido apenas em memória).', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Falha no login POST.', false);
      }
    });

    // Atalhos globais de teclado
    window.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') {
        closeAllModals();
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
        ev.preventDefault();
        handleSend();
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 's') {
        ev.preventDefault();
        openFavoriteModal(null);
      } else if ((ev.ctrlKey || ev.metaKey) && ev.shiftKey && ev.key.toLowerCase() === 'f') {
        ev.preventDefault();
        activateTabGroup('req-tab', 'endpoints', 'req-tab-');
        $('endpoints-filter-input').focus();
      }
    });
  }

  async function bootstrap() {
    renderIconsSafe(document);
    applyTheme(uiPrefs.theme);
    applyZoom(uiPrefs.zoom_percent, false);
    initEditors();
    initSplitter();
    const initialTab = createEmptyTab();
    requestTabs = [initialTab];
    activeTabId = initialTab.id;
    renderTabsBar();
    bindEvents();
    updatePresetVisibility();

    const bridge = api();
    if (!bridge) return;

    const ver = await bridge.get_plugin_version();
    if (ver && ver.version) {
      $('plugin-version').textContent = `v${ver.version}`;
    }
    const defs = await bridge.get_defaults();
    if (defs && defs.success) {
      jobconvoSwaggerUrl = defs.jobconvo_swagger_url || jobconvoSwaggerUrl;
      canOpenStractJson = Boolean(defs.can_open_stract_json);
    }
    if (typeof bridge.get_ui_prefs === 'function') {
      const pRes = await bridge.get_ui_prefs();
      if (pRes && pRes.success && pRes.prefs) {
        applyTheme(pRes.prefs.theme);
        applyZoom(pRes.prefs.zoom_percent, false);
        applySidebarCollapsed(pRes.prefs.sidebar_collapsed);
        applySplitLayout(pRes.prefs.split_layout);
      }
    }
    await refreshAuthStatus();
    await loadEnvironments();
    await loadFavorites();
    await loadHistory();
  }

  if (window.pywebview) {
    window.addEventListener('pywebviewready', bootstrap);
  } else {
    document.addEventListener('DOMContentLoaded', bootstrap);
  }
})();
