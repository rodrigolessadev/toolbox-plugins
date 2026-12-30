/* Senior X API Client — Frontend offline (Material 3 + CodeMirror 6 Dracula) */
(() => {
  'use strict';

  const JOBCONVO_BASE_URL = 'https://app.jobconvo.com/pt-br/api/v2/';
  let jobconvoSwaggerUrl = 'https://app.jobconvo.com/pt-br/api/v2/public/swagger/';
  let canOpenStractJson = false;

  let reqEditor = null;
  let resEditor = null;
  let lastResponseBody = '';
  let lastErrorItems = [];
  let loadedEndpoints = [];
  let loadedSecuritySchemes = [];
  let lastAuthTab = 'manual';
  let activeAuthTenant = '';
  let authPollTimer = null;
  let toastTimer = null;

  const $ = (id) => document.getElementById(id);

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

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function showToast(msg) {
    const el = $('toast');
    el.textContent = String(msg || '');
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 3200);
  }

  function initEditors() {
    const factory = window.StractJsonCodeEditor && window.StractJsonCodeEditor.createEditor;
    if (!factory) return;
    reqEditor = factory($('req-body-editor'), {
      doc: '{\n  \n}',
      readOnly: false,
    });
    resEditor = factory($('res-body-editor'), {
      doc: '',
      readOnly: true,
    });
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
      } catch (_) {
        // mantém texto bruto
      }
    }
    lastResponseBody = content;
    if (resEditor) {
      resEditor.setValue(content, { resetHistory: true, silent: true });
    }
  }

  function collectKvRows(containerId) {
    const out = {};
    const container = $(containerId);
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
    kInput.addEventListener('input', refreshUrlPreview);

    const vInput = document.createElement('input');
    vInput.type = 'text';
    vInput.placeholder = 'Valor';
    vInput.value = value;
    vInput.addEventListener('input', refreshUrlPreview);

    const rmBtn = document.createElement('button');
    rmBtn.type = 'button';
    rmBtn.className = 'btn btn-outlined btn-sm';
    rmBtn.textContent = 'Remover';
    rmBtn.addEventListener('click', () => {
      row.remove();
      refreshUrlPreview();
    });

    row.append(kInput, vInput, rmBtn);
    $(containerId).appendChild(row);
  }

  function setKvRows(containerId, obj) {
    const container = $(containerId);
    container.textContent = '';
    const entries = Object.entries(obj || {});
    entries.forEach(([k, v]) => addKvRow(containerId, k, String(v ?? '')));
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
      body_text: getReqBody(),
      openapi_path: $('openapi-endpoint-select').value || $('url-input').value.trim(),
    };
  }

  function updatePresetVisibility() {
    const preset = $('preset-select').value;
    $('senior-x-fields').classList.toggle('hidden', preset !== 'senior-x');
    $('jobconvo-hint').classList.toggle('hidden', preset !== 'jobconvo');
    if (preset === 'jobconvo' && !$('url-input').value.trim()) {
      $('url-input').value = JOBCONVO_BASE_URL;
    }
    refreshUrlPreview();
  }

  async function refreshUrlPreview() {
    const bridge = api();
    const preset = $('preset-select').value;
    if (!bridge || preset !== 'senior-x') return;
    const p = currentPayload();
    if (!p.host || !p.tenant || !p.domain || !p.service || !p.primitive) return;
    const res = await bridge.build_url(p);
    if (res && res.success) {
      $('url-input').value = res.url;
    }
  }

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

  async function handleSend() {
    const bridge = api();
    if (!bridge) return;
    const sendBtn = $('btn-send');
    sendBtn.disabled = true;
    sendBtn.textContent = 'Enviando...';
    try {
      const res = await bridge.send_request(currentPayload());
      if (!res || !res.success) {
        setResBody((res && res.error) || 'Falha na requisição.');
        $('resp-status').textContent = 'ERRO';
        $('resp-status').className = 'status-pill err';
        $('resp-time').classList.add('hidden');
        $('resp-size').classList.add('hidden');
        $('btn-open-stract').classList.add('hidden');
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
      setResBody(res.body || '', isJson);
      renderHeadersTable(res.headers || {});
      $('btn-open-stract').classList.toggle('hidden', !canOpenStractJson || !res.body);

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
      sendBtn.disabled = false;
      sendBtn.textContent = 'Enviar';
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

  /* ───── OpenAPI / Swagger ───── */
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

    filtered.forEach((ep) => {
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

      container.appendChild(row);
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

  /* ───── Autenticação em Memória ───── */
  function formatCountdown(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${String(r).padStart(2, '0')}`;
  }

  async function refreshAuthStatus() {
    const bridge = api();
    if (!bridge) return;
    const st = await bridge.auth_get_status();
    activeAuthTenant = (st && st.tenant) ? String(st.tenant).trim() : '';
    const chip = $('btn-auth-status');
    const label = $('auth-label');
    const refreshBtn = $('btn-auth-refresh');
    const logoutBtn = $('btn-auth-logout');

    chip.classList.remove('authenticated', 'expired');
    if (st && st.authenticated) {
      if (st.expired) {
        chip.classList.add('expired');
        label.textContent = 'Token expirado';
      } else {
        chip.classList.add('authenticated');
        const rem = st.expires_in_remaining > 0 ? ` (${formatCountdown(st.expires_in_remaining)})` : '';
        label.textContent = `Autenticado${rem}`;
      }
      refreshBtn.disabled = !st.has_refresh_token;
      logoutBtn.disabled = false;
    } else {
      label.textContent = 'Não autenticado';
      refreshBtn.disabled = true;
      logoutBtn.disabled = true;
    }
  }

  function showAuthFeedback(msg, ok) {
    const el = $('auth-feedback');
    el.textContent = String(msg || '');
    el.className = 'auth-feedback ' + (ok ? 'ok' : 'err');
    el.classList.remove('hidden');
  }

  /* ───── Favoritos & Histórico ───── */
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

  async function loadFavorites() {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.list_favorites();
    const list = $('favorites-list');
    list.textContent = '';
    const items = (res && res.favorites) || [];
    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'muted small';
      empty.textContent = 'Nenhum favorito salvo.';
      list.appendChild(empty);
      return;
    }
    items.forEach((fav) => {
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
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn-link danger';
      del.textContent = '✕';
      del.title = 'Remover favorito';
      del.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        await bridge.delete_favorite(fav.id);
        await loadFavorites();
      });
      top.append(badge, title, del);

      const urlEl = document.createElement('div');
      urlEl.className = 'sidebar-item-url';
      urlEl.textContent = fav.url || '';

      card.append(top, urlEl);
      card.addEventListener('click', () => applySavedItem(fav));
      list.appendChild(card);
    });
  }

  async function loadHistory() {
    const bridge = api();
    if (!bridge) return;
    const res = await bridge.list_history(50);
    const list = $('history-list');
    list.textContent = '';
    const items = (res && res.history) || [];
    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'muted small';
      empty.textContent = 'Sem requisições no histórico.';
      list.appendChild(empty);
      return;
    }
    items.forEach((h) => {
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

  /* ───── Bindings ───── */
  function bindEvents() {
    $('preset-select').addEventListener('change', updatePresetVisibility);
    ['sx-host', 'sx-tenant', 'sx-domain', 'sx-service', 'sx-kind', 'sx-primitive'].forEach((id) => {
      $(id).addEventListener('input', refreshUrlPreview);
      $(id).addEventListener('change', refreshUrlPreview);
    });

    $('btn-send').addEventListener('click', handleSend);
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

    document.querySelectorAll('[data-req-tab]').forEach((btn) => {
      btn.addEventListener('click', () => activateTabGroup('req-tab', btn.getAttribute('data-req-tab'), 'req-tab-'));
    });
    document.querySelectorAll('[data-res-tab]').forEach((btn) => {
      btn.addEventListener('click', () => activateTabGroup('res-tab', btn.getAttribute('data-res-tab'), 'res-tab-'));
    });

    $('btn-theme-toggle').addEventListener('click', () => {
      document.documentElement.classList.toggle('light-theme');
    });

    $('btn-save-fav').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const name = window.prompt('Nome do favorito:');
      if (!name || !name.trim()) return;
      const payload = currentPayload();
      payload.name = name.trim();
      const res = await bridge.save_favorite(payload);
      if (res && res.success) {
        showToast('Favorito salvo.');
        await loadFavorites();
      } else {
        showToast((res && res.error) || 'Erro ao salvar favorito.');
      }
    });

    $('btn-clear-history').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.clear_history();
      if (res && res.success) {
        showToast('Histórico limpo.');
        await loadHistory();
      }
    });

    $('btn-open-stract').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge || !lastResponseBody) return;
      const res = await bridge.open_in_stract_json(lastResponseBody);
      if (res && res.success) {
        showToast('Resposta aberta no Stract JSON.');
      } else {
        showToast((res && res.error) || 'Não foi possível abrir no Stract JSON.');
      }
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

    /* Catálogo em cascata dev.senior.com.br (#406) */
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
      setCatalogStatus(`Baixando spec OpenAPI de ${prodId}/${catId}...`);
      try {
        const res = await bridge.fetch_senior_category_spec(prodId, catId);
        if (!res || !res.success) {
          setCatalogStatus((res && res.error) || 'Spec não encontrado para esta categoria.');
          return;
        }
        populateEndpoints(res.endpoints || [], res.security_schemes || []);
        setCatalogStatus(`${res.title}: ${(res.endpoints || []).length} endpoint(s)${res.cached ? ' (cache)' : ''}.`);
      } finally {
        $('senior-category-select').disabled = false;
      }
    });

    $('endpoints-filter-input').addEventListener('input', renderEndpointsList);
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
      if (preset === 'senior-x') {
        selectAuthTab('login');
      } else if (preset === 'jobconvo') {
        selectAuthTab('basic');
      } else {
        selectAuthTab(lastAuthTab || 'manual');
      }
      syncAuthLoginModeFields();
      $('auth-modal').classList.remove('hidden');
    });
    $('btn-close-auth').addEventListener('click', () => $('auth-modal').classList.add('hidden'));

    document.querySelectorAll('[data-auth-mode]').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectAuthTab(btn.getAttribute('data-auth-mode'));
      });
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
    $('btn-auth-logout').addEventListener('click', doLogout);
    $('btn-auth-logout-manual').addEventListener('click', doLogout);
    $('btn-auth-logout-basic').addEventListener('click', doLogout);
    $('btn-auth-logout-post').addEventListener('click', doLogout);

    $('btn-auth-set-manual').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const token = $('auth-manual-token').value.trim();
      const kind = $('auth-manual-kind').value;
      let res;
      if (kind === 'api-key') {
        const headerName = $('auth-api-key-header').value.trim() || 'X-API-Key';
        res = await bridge.auth_set_api_key(token, headerName);
      } else {
        res = await bridge.auth_set_manual_token(token, 0);
      }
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
        showAuthFeedback('Basic Auth aplicado em memória.', true);
        await refreshAuthStatus();
      } else {
        showAuthFeedback((res && res.error) || 'Credenciais Basic inválidas.', false);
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
  }

  async function bootstrap() {
    if (window.ToolboxIcons && typeof window.ToolboxIcons.getSvg === 'function') {
      $('brand-icon').innerHTML = window.ToolboxIcons.getSvg('send', 18);
    }
    initEditors();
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
    await refreshAuthStatus();
    await loadFavorites();
    await loadHistory();

    clearInterval(authPollTimer);
    authPollTimer = setInterval(refreshAuthStatus, 1000);
  }

  if (window.pywebview) {
    window.addEventListener('pywebviewready', bootstrap);
  } else {
    document.addEventListener('DOMContentLoaded', bootstrap);
  }
})();
