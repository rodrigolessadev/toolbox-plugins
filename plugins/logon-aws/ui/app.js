/* ============================================================
   Logon AWS Plugin - Client Script (M3 + Auto-Save por Profile)
   ============================================================ */

const CUSTOM_PROFILE_VALUE = '__custom__';

let appInitialized = false;
let statusPollInterval = null;
let tokenTimerInterval = null;
let autoSaveBadgeTimeout = null;
let tokenExpiresAt = null;
let awsProfilesCache = [];
let profileConfigsCache = {};
let lastSavedGlobals = { local_port: '', region: 'sa-east-1', last_profile: '' };
let currentStatus = { connected: false, process_running: false, sso_running: false, state: "disconnected" };

document.addEventListener('DOMContentLoaded', () => {
  window.addEventListener('pywebviewready', () => {
    initApp();
  });
  setTimeout(() => {
    if (window.pywebview && window.pywebview.api) {
      initApp();
    }
  }, 300);
});

async function initApp() {
  if (appInitialized) return;
  appInitialized = true;

  try {
    const data = await window.pywebview.api.get_initial_data();
    awsProfilesCache = Array.isArray(data.aws_profiles) ? data.aws_profiles : [];
    profileConfigsCache = (data.profile_configs && typeof data.profile_configs === 'object') ? data.profile_configs : {};

    const settings = data.settings || {};
    const legacyConfig = data.config || {};

    const initialPort = (settings.local_port !== undefined && settings.local_port !== '')
      ? String(settings.local_port)
      : (legacyConfig.local_port ? String(legacyConfig.local_port) : '');
    const initialRegion = (settings.region || 'sa-east-1').trim();
    const initialProfile = (settings.last_profile || legacyConfig.profile || '').trim();

    document.getElementById('localPortInput').value = initialPort;
    document.getElementById('regionInput').value = initialRegion;

    lastSavedGlobals = {
      local_port: initialPort,
      region: initialRegion,
      last_profile: initialProfile,
    };

    const resolvedProfile = populateProfileSelect(initialProfile);
    applyProfileRdsFields(resolvedProfile);
    updateProfileRoleHint();
    updateDbeaverHint();
    updateDestHint();

    if (data.logs) {
      renderLogs(data.logs);
    }
    if (data.status) {
      updateStatusUI(data.status);
    }
  } catch (e) {
    console.error('Erro na inicialização:', e);
  }

  if (!statusPollInterval) {
    statusPollInterval = setInterval(pollStatus, 1500);
  }
}

function populateProfileSelect(preferredProfile) {
  const select = document.getElementById('profileSelect');
  const customInput = document.getElementById('customProfileInput');
  if (!select) return '';

  const seen = new Set();
  const options = [];

  for (const p of awsProfilesCache) {
    if (!p || !p.name || seen.has(p.name)) continue;
    seen.add(p.name);
    const label = p.sso_role_name ? `${p.name} — ${p.sso_role_name}` : p.name;
    options.push({ value: p.name, label });
  }

  for (const profName of Object.keys(profileConfigsCache).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()))) {
    if (!profName || seen.has(profName)) continue;
    seen.add(profName);
    options.push({ value: profName, label: profName });
  }

  const optionsHtml = options.map(opt =>
    `<option value="${escapeHtmlAttr(opt.value)}">${escapeHtml(opt.label)}</option>`
  );
  optionsHtml.push(`<option value="${CUSTOM_PROFILE_VALUE}">+ Outro profile (digitar)...</option>`);
  select.innerHTML = optionsHtml.join('');

  let targetProfile = (preferredProfile || '').trim();
  if (!targetProfile && options.length > 0) {
    targetProfile = options[0].value;
  }

  if (targetProfile && seen.has(targetProfile)) {
    select.value = targetProfile;
    if (customInput) {
      customInput.style.display = 'none';
      customInput.value = '';
    }
    return targetProfile;
  }

  if (targetProfile) {
    select.value = CUSTOM_PROFILE_VALUE;
    if (customInput) {
      customInput.style.display = 'block';
      customInput.value = targetProfile;
    }
    return targetProfile;
  }

  select.value = CUSTOM_PROFILE_VALUE;
  if (customInput) {
    customInput.style.display = 'block';
    customInput.value = '';
  }
  return '';
}

function getActiveProfile() {
  const select = document.getElementById('profileSelect');
  const customInput = document.getElementById('customProfileInput');
  if (!select) return '';
  if (select.value === CUSTOM_PROFILE_VALUE) {
    return customInput ? customInput.value.trim() : '';
  }
  return select.value.trim();
}

function applyProfileRdsFields(profileName) {
  const hostInput = document.getElementById('rdsHostInput');
  const portInput = document.getElementById('rdsPortInput');
  if (!hostInput || !portInput) return;

  const clean = (profileName || '').trim();
  const cfg = clean ? profileConfigsCache[clean] : null;
  if (cfg) {
    hostInput.value = cfg.rds_hostname || '';
    portInput.value = cfg.rds_port || 5432;
  } else {
    hostInput.value = '';
    portInput.value = 5432;
  }
}

function updateProfileRoleHint() {
  const hint = document.getElementById('profileRoleHint');
  if (!hint) return;
  const active = getActiveProfile();
  const match = awsProfilesCache.find(p => p.name === active);
  if (match && match.sso_role_name) {
    hint.textContent = `Role SSO: ${match.sso_role_name}`;
  } else {
    hint.textContent = '';
  }
}

function updateDbeaverHint() {
  const portInput = document.getElementById('localPortInput');
  const label = document.getElementById('dbeaverPortLabel');
  if (!label) return;
  const portVal = portInput && portInput.value.trim() ? portInput.value.trim() : '56789';
  label.textContent = portVal;
}

function updateDestHint() {
  const regionInput = document.getElementById('regionInput');
  const destHint = document.getElementById('destHint');
  if (!destHint) return;
  const region = regionInput && regionInput.value.trim() ? regionInput.value.trim() : 'sa-east-1';
  destHint.innerHTML = `📌 <strong>Destino Automático:</strong> <code>SSH Tunneling Instance</code> (Região: <code>${escapeHtml(region)}</code> | Porta Remota: <code>22</code>)`;
}

function flashAutoSaveBadge(message) {
  const badge = document.getElementById('autoSaveBadge');
  if (!badge) return;
  badge.textContent = message || '✓ Salvo';
  badge.classList.add('visible');
  if (autoSaveBadgeTimeout) {
    clearTimeout(autoSaveBadgeTimeout);
  }
  autoSaveBadgeTimeout = setTimeout(() => {
    badge.classList.remove('visible');
  }, 1800);
}

async function handleProfileSelectChange() {
  const select = document.getElementById('profileSelect');
  const customInput = document.getElementById('customProfileInput');
  if (!select) return;

  const isCustom = select.value === CUSTOM_PROFILE_VALUE;
  if (customInput) {
    customInput.style.display = isCustom ? 'block' : 'none';
    if (isCustom) {
      customInput.focus();
    }
  }

  const profile = getActiveProfile();
  applyProfileRdsFields(profile);
  updateProfileRoleHint();
  clearRdsCredentialsDisplay();

  if (profile) {
    await saveGlobalSettingsPayload({ last_profile: profile }, true);
  }
}

function handleCustomProfileInput() {
  const profile = getActiveProfile();
  applyProfileRdsFields(profile);
  updateProfileRoleHint();
}

async function handleCustomProfileCommit() {
  const profile = getActiveProfile();
  applyProfileRdsFields(profile);
  updateProfileRoleHint();
  clearRdsCredentialsDisplay();
  if (profile) {
    await saveGlobalSettingsPayload({ last_profile: profile }, true);
  }
}

async function saveGlobalSettingsPayload(partial, showBadge) {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_global_settings) return;
  try {
    const res = await window.pywebview.api.save_global_settings(partial);
    if (res && res.success && res.settings) {
      lastSavedGlobals = {
        local_port: res.settings.local_port !== undefined && res.settings.local_port !== '' ? String(res.settings.local_port) : '',
        region: res.settings.region || 'sa-east-1',
        last_profile: res.settings.last_profile || '',
      };
      if (showBadge) {
        flashAutoSaveBadge('✓ Salvo');
      }
    } else if (res && res.error) {
      showToast(res.error);
    }
  } catch (e) {
    console.error('Erro no auto-save de configurações globais:', e);
  }
}

async function handleAutoSaveGlobalSettings() {
  const localPort = document.getElementById('localPortInput').value.trim();
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';
  const lastProfile = getActiveProfile();

  if (
    localPort === lastSavedGlobals.local_port &&
    region === lastSavedGlobals.region &&
    lastProfile === lastSavedGlobals.last_profile
  ) {
    return;
  }

  if (localPort) {
    const num = parseInt(localPort, 10);
    if (isNaN(num) || num < 1 || num > 65535) {
      showToast('Porta local deve estar entre 1 e 65535.');
      return;
    }
  }

  await saveGlobalSettingsPayload({
    local_port: localPort,
    region: region,
    last_profile: lastProfile,
  }, true);
}

async function handleAutoSaveProfileRds() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_profile_rds_config) return;

  const profile = getActiveProfile();
  if (!profile) return;

  const rdsHostname = document.getElementById('rdsHostInput').value.trim();
  const rdsPortStr = document.getElementById('rdsPortInput').value.trim();
  const rdsPort = rdsPortStr ? parseInt(rdsPortStr, 10) : 5432;

  if (isNaN(rdsPort) || rdsPort < 1 || rdsPort > 65535) {
    showToast('Porta RDS deve estar entre 1 e 65535.');
    return;
  }

  const prev = profileConfigsCache[profile];
  if (prev && (prev.rds_hostname || '') === rdsHostname && Number(prev.rds_port || 5432) === rdsPort) {
    return;
  }

  if (!rdsHostname && !prev) {
    return;
  }

  try {
    const res = await window.pywebview.api.save_profile_rds_config({
      aws_profile: profile,
      rds_hostname: rdsHostname,
      rds_port: rdsPort,
    });
    if (res && res.success) {
      if (res.profile_configs) {
        profileConfigsCache = res.profile_configs;
      } else if (res.profile_config) {
        profileConfigsCache[profile] = res.profile_config;
      }
      lastSavedGlobals.last_profile = profile;
      flashAutoSaveBadge('✓ Salvo');
    } else if (res && res.error) {
      showToast(res.error);
    }
  } catch (e) {
    console.error('Erro no auto-save do RDS por profile:', e);
  }
}

async function handleRefreshAwsProfiles() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.list_aws_profiles) return;
  const current = getActiveProfile();
  try {
    const res = await window.pywebview.api.list_aws_profiles();
    if (res && res.profiles) {
      awsProfilesCache = res.profiles;
      if (res.profile_configs) {
        profileConfigsCache = res.profile_configs;
      }
      const resolved = populateProfileSelect(current);
      applyProfileRdsFields(resolved);
      updateProfileRoleHint();
      showToast(`${res.profiles.length} profile(s) encontrado(s) em ~/.aws/config.`);
    }
  } catch (e) {
    console.error('Erro ao recarregar profiles AWS:', e);
  }
}

async function handleGenerateRdsCredentials() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.generate_rds_credentials) return;

  const profile = getActiveProfile();
  const hostname = document.getElementById('rdsHostInput').value.trim();
  const port = document.getElementById('rdsPortInput').value.trim() || 5432;
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';

  if (!profile) {
    showToast('Por favor, selecione ou informe o profile AWS.');
    return;
  }
  if (!hostname) {
    showToast('Por favor, informe o Host RDS (--hostname).');
    document.getElementById('rdsHostInput').focus();
    return;
  }

  await handleAutoSaveProfileRds();

  const btn = document.getElementById('btnGenerateRds');
  const btnQuickSso = document.getElementById('btnQuickSso');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ Gerando credenciais...';
  }
  if (btnQuickSso) btnQuickSso.style.display = 'none';

  try {
    const res = await window.pywebview.api.generate_rds_credentials({
      profile: profile,
      hostname: hostname,
      port: port,
      region: region,
    });

    if (res && res.success) {
      document.getElementById('rdsUserOutput').value = res.username || '';
      const tokenInput = document.getElementById('rdsTokenOutput');
      tokenInput.value = res.token || '';
      tokenInput.type = 'password';
      const toggleBtn = document.getElementById('btnToggleToken');
      if (toggleBtn) toggleBtn.textContent = '👁';

      document.getElementById('rdsCredentialsBox').style.display = 'flex';
      startTokenCountdown(res.expires_at);
      showToast('Credenciais temporárias RDS geradas (válidas por 15 min)!');
    } else {
      const errMsg = (res && res.error) ? res.error : 'Falha ao gerar credenciais RDS.';
      showToast(errMsg);
      if (res && res.session_expired && btnQuickSso) {
        btnQuickSso.style.display = 'inline-flex';
      }
    }
    setTimeout(pollStatus, 250);
  } catch (e) {
    showToast(`Erro ao gerar credenciais RDS: ${e}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🔑 Gerar / Renovar Credenciais RDS';
    }
  }
}

function clearRdsCredentialsDisplay() {
  if (tokenTimerInterval) {
    clearInterval(tokenTimerInterval);
    tokenTimerInterval = null;
  }
  tokenExpiresAt = null;
  const box = document.getElementById('rdsCredentialsBox');
  const badge = document.getElementById('tokenTimerBadge');
  const userOut = document.getElementById('rdsUserOutput');
  const tokenOut = document.getElementById('rdsTokenOutput');
  if (box) box.style.display = 'none';
  if (badge) badge.style.display = 'none';
  if (userOut) userOut.value = '';
  if (tokenOut) tokenOut.value = '';
}

function startTokenCountdown(expiresAtEpoch) {
  if (tokenTimerInterval) {
    clearInterval(tokenTimerInterval);
    tokenTimerInterval = null;
  }
  tokenExpiresAt = Number(expiresAtEpoch) || (Date.now() / 1000 + 900);
  updateTokenTimerBadge();
  tokenTimerInterval = setInterval(updateTokenTimerBadge, 1000);
}

function updateTokenTimerBadge() {
  const badge = document.getElementById('tokenTimerBadge');
  if (!badge || !tokenExpiresAt) return;

  badge.style.display = 'inline-flex';
  const remaining = Math.max(0, Math.floor(tokenExpiresAt - (Date.now() / 1000)));
  const mins = String(Math.floor(remaining / 60)).padStart(2, '0');
  const secs = String(remaining % 60).padStart(2, '0');

  badge.className = 'token-badge';
  if (remaining === 0) {
    badge.classList.add('token-expired');
    badge.textContent = '⏱ 00:00 (Expirado)';
    clearInterval(tokenTimerInterval);
    tokenTimerInterval = null;
  } else if (remaining <= 120) {
    badge.classList.add('token-warning');
    badge.textContent = `⏱ ${mins}:${secs} (Renove em breve)`;
  } else {
    badge.classList.add('token-valid');
    badge.textContent = `⏱ Válido: ${mins}:${secs}`;
  }
}

function toggleTokenVisibility() {
  const input = document.getElementById('rdsTokenOutput');
  const btn = document.getElementById('btnToggleToken');
  if (!input) return;
  const isHidden = input.type === 'password';
  input.type = isHidden ? 'text' : 'password';
  if (btn) btn.textContent = isHidden ? '🙈' : '👁';
}

function copyFieldValue(elementId, toastMessage) {
  const el = document.getElementById(elementId);
  if (!el || !el.value) {
    showToast('Nada para copiar.');
    return;
  }
  copyTextToClipboard(el.value, toastMessage);
}

function copyTextToClipboard(text, toastMessage) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).catch(() => {});
  }
  if (window.pywebview && window.pywebview.api && window.pywebview.api.copy_text) {
    window.pywebview.api.copy_text(text);
  }
  showToast(toastMessage || 'Copiado para a área de transferência!');
}

async function pollStatus() {
  if (!window.pywebview || !window.pywebview.api) return;
  const localPort = document.getElementById('localPortInput').value.trim();
  try {
    const status = await window.pywebview.api.check_status({ local_port: localPort });
    updateStatusUI(status);

    const logs = await window.pywebview.api.get_logs();
    renderLogs(logs);
  } catch (e) {
    console.error('Erro no poll de status:', e);
  }
}

function updateStatusUI(status) {
  currentStatus = status;
  const pill = document.getElementById('statusPill');
  const text = document.getElementById('statusText');
  const btnConnect = document.getElementById('btnConnect');
  const btnDisconnect = document.getElementById('btnDisconnect');
  const btnCancelSso = document.getElementById('btnCancelSso');

  pill.className = 'status-pill';

  if (status.connected) {
    pill.classList.add('status-connected');
    text.textContent = `Conectado (: ${status.port})`;
    if (btnConnect) btnConnect.disabled = true;
    if (btnDisconnect) btnDisconnect.disabled = false;
    if (btnCancelSso) btnCancelSso.style.display = 'none';
  } else if (status.state === 'checking_sts') {
    pill.classList.add('status-working');
    text.textContent = 'Verificando Sessão AWS...';
    if (btnConnect) btnConnect.disabled = true;
    if (btnDisconnect) btnDisconnect.disabled = true;
    if (btnCancelSso) btnCancelSso.style.display = 'none';
  } else if (status.sso_running || status.state === 'authenticating_sso') {
    pill.classList.add('status-working');
    text.textContent = 'Autenticando no Navegador...';
    if (btnConnect) btnConnect.disabled = true;
    if (btnDisconnect) btnDisconnect.disabled = true;
    if (btnCancelSso) btnCancelSso.style.display = 'inline-flex';
  } else if (status.process_running || status.state === 'starting_tunnel') {
    pill.classList.add('status-working');
    text.textContent = 'Iniciando Túnel SSM...';
    if (btnConnect) btnConnect.disabled = true;
    if (btnDisconnect) btnDisconnect.disabled = false;
    if (btnCancelSso) btnCancelSso.style.display = 'none';
  } else {
    pill.classList.add('status-disconnected');
    text.textContent = 'Desconectado';
    if (btnConnect) btnConnect.disabled = false;
    if (btnDisconnect) btnDisconnect.disabled = true;
    if (btnCancelSso) btnCancelSso.style.display = 'none';
  }
}

function renderLogs(logs) {
  const container = document.getElementById('consoleLog');
  if (!container || !logs || !logs.length) return;

  const isAtBottom = container.scrollHeight - container.clientHeight <= container.scrollTop + 30;

  container.innerHTML = logs.map(l => {
    let colorStyle = '';
    if (l.includes('✔') || l.includes('sucesso') || l.includes('concluído')) colorStyle = 'color: var(--md-sys-color-success);';
    else if (l.includes('✖') || l.includes('Erro') || l.includes('error') || l.includes('Falha')) colorStyle = 'color: var(--md-sys-color-error);';
    else if (l.includes('⚠️') || l.includes('Aviso')) colorStyle = 'color: var(--md-sys-color-warning);';
    else if (l.includes('Iniciando') || l.includes('Comando:') || l.includes('🚀') || l.includes('Navegador') || l.includes('Gerando')) colorStyle = 'color: var(--md-sys-color-primary);';

    return `<div class="console-line" style="${colorStyle}">${escapeHtml(l)}</div>`;
  }).join('');

  if (isAtBottom) {
    container.scrollTop = container.scrollHeight;
  }
}

async function handleConnect() {
  const profile = getActiveProfile();
  const localPortInput = document.getElementById('localPortInput');
  const localPort = localPortInput.value.trim();
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';

  if (!profile) {
    showToast('Por favor, selecione ou informe seu profile AWS.');
    return;
  }

  if (!localPort || isNaN(parseInt(localPort, 10)) || parseInt(localPort, 10) <= 0) {
    showToast('Por favor, informe uma porta local válida (ex: 56789).');
    localPortInput.focus();
    return;
  }

  await handleAutoSaveGlobalSettings();

  updateStatusUI({ connected: false, process_running: false, sso_running: false, state: 'checking_sts', port: localPort });
  showToast(`Verificando credenciais e conectando (${profile})...`);

  try {
    const res = await window.pywebview.api.one_click_connect({
      profile: profile,
      local_port: localPort,
      region: region,
    });
    if (!res.success && res.error) {
      showToast(`Aviso: ${res.error}`);
    }
    setTimeout(pollStatus, 400);
  } catch (e) {
    showToast(`Erro ao iniciar One-Click Connect: ${e}`);
  }
}

async function handleSsoLogin() {
  const profile = getActiveProfile();

  if (!profile) {
    showToast('Por favor, selecione ou informe seu profile AWS.');
    return;
  }

  updateStatusUI({ connected: false, process_running: false, sso_running: true, state: 'authenticating_sso' });
  showToast(`Iniciando Login AWS SSO (${profile})...`);

  try {
    const res = await window.pywebview.api.sso_login({
      profile: profile,
    });
    if (!res.success && res.error) {
      showToast(`Aviso: ${res.error}`);
    }
    setTimeout(pollStatus, 400);
  } catch (e) {
    showToast(`Erro ao iniciar SSO: ${e}`);
  }
}

async function handleCancelSso() {
  showToast('Cancelando autenticação SSO...');
  try {
    await window.pywebview.api.cancel_sso();
    setTimeout(pollStatus, 400);
  } catch (e) {
    console.error('Erro ao cancelar SSO:', e);
  }
}

async function handleDisconnect() {
  showToast('Encerrando túnel SSM...');
  try {
    await window.pywebview.api.disconnect_tunnel();
    setTimeout(pollStatus, 400);
  } catch (e) {
    showToast(`Erro ao desconectar: ${e}`);
  }
}

async function handleCopyLogs() {
  const logs = await window.pywebview.api.get_logs();
  const text = logs.join('\n');
  copyTextToClipboard(text, 'Logs copiados para a área de transferência!');
}

async function handleClearLogs() {
  await window.pywebview.api.clear_logs();
  renderLogs(['[Logs limpos]']);
  showToast('Histórico de logs limpo.');
}

function toggleTheme() {
  const html = document.documentElement;
  const isDark = html.getAttribute('data-theme') === 'dark';
  html.setAttribute('data-theme', isDark ? 'light' : 'dark');
  const btn = document.getElementById('themeBtn');
  if (btn) btn.textContent = isDark ? '🌙 Tema' : '☀️ Tema';
}

function showToast(message) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 2100);
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function escapeHtmlAttr(text) {
  return escapeHtml(text).replace(/"/g, "&quot;");
}
