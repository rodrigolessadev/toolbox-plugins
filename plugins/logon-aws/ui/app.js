/* ============================================================
   Logon AWS Plugin - Client Script (M3 + One-Click + RDS IAM)
   ============================================================ */

let appInitialized = false;
let statusPollInterval = null;
let tokenTimerInterval = null;
let tokenExpiresAt = null;
let awsProfilesCache = [];
let connectionsCache = [];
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
    if (data.aws_profiles) {
      renderAwsProfiles(data.aws_profiles);
    }
    if (data.connections) {
      connectionsCache = data.connections;
      renderConnectionsDropdown(data.connections, data.active_connection ? data.active_connection.id : null);
    }

    if (data.active_connection) {
      applyConnectionToForm(data.active_connection);
    } else if (data.config) {
      if (data.config.profile) {
        document.getElementById('profileInput').value = data.config.profile;
      }
      if (data.config.local_port) {
        document.getElementById('localPortInput').value = data.config.local_port;
      }
    }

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

function renderAwsProfiles(profiles) {
  awsProfilesCache = Array.isArray(profiles) ? profiles : [];
  const datalist = document.getElementById('awsProfilesList');
  if (!datalist) return;
  datalist.innerHTML = awsProfilesCache.map(p => {
    const roleLabel = p.sso_role_name ? ` (${p.sso_role_name})` : '';
    return `<option value="${escapeHtmlAttr(p.name)}" label="${escapeHtmlAttr(p.name + roleLabel)}"></option>`;
  }).join('');
}

function renderConnectionsDropdown(connections, selectedId) {
  connectionsCache = Array.isArray(connections) ? connections : [];
  const select = document.getElementById('connectionSelect');
  const btnDelete = document.getElementById('btnDeleteConnection');
  if (!select) return;

  const optionsHtml = ['<option value="">-- Nova / Personalizada --</option>'];
  for (const conn of connectionsCache) {
    const selectedAttr = selectedId && Number(conn.id) === Number(selectedId) ? ' selected' : '';
    const label = `${conn.name} (${conn.aws_profile})`;
    optionsHtml.push(`<option value="${conn.id}"${selectedAttr}>${escapeHtml(label)}</option>`);
  }
  select.innerHTML = optionsHtml.join('');

  if (btnDelete) {
    btnDelete.disabled = !select.value;
  }
}

function applyConnectionToForm(conn) {
  if (!conn) return;
  const presetNameEl = document.getElementById('presetNameInput');
  const profileEl = document.getElementById('profileInput');
  const localPortEl = document.getElementById('localPortInput');
  const regionEl = document.getElementById('regionInput');
  const rdsHostEl = document.getElementById('rdsHostInput');
  const rdsPortEl = document.getElementById('rdsPortInput');

  if (presetNameEl) presetNameEl.value = conn.name || '';
  if (profileEl) profileEl.value = conn.aws_profile || '';
  if (localPortEl) localPortEl.value = conn.local_port || '';
  if (regionEl) regionEl.value = conn.region || 'sa-east-1';
  if (rdsHostEl) rdsHostEl.value = conn.rds_hostname || '';
  if (rdsPortEl) rdsPortEl.value = conn.rds_port || 5432;

  updateProfileRoleHint();
  updateDbeaverHint();
  updateDestHint();
}

function updateProfileRoleHint() {
  const hint = document.getElementById('profileRoleHint');
  const profileInput = document.getElementById('profileInput');
  if (!hint || !profileInput) return;

  const val = profileInput.value.trim();
  const match = awsProfilesCache.find(p => p.name === val);
  if (match && match.sso_role_name) {
    hint.textContent = `Role SSO: ${match.sso_role_name}`;
    const regionInput = document.getElementById('regionInput');
    if (match.region && regionInput && !regionInput.value.trim()) {
      regionInput.value = match.region;
      updateDestHint();
    }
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

async function handleSelectConnection() {
  const select = document.getElementById('connectionSelect');
  const btnDelete = document.getElementById('btnDeleteConnection');
  if (!select) return;

  const selectedId = select.value;
  if (btnDelete) btnDelete.disabled = !selectedId;

  if (!selectedId) {
    document.getElementById('presetNameInput').value = '';
    return;
  }

  const conn = connectionsCache.find(c => String(c.id) === String(selectedId));
  if (conn) {
    applyConnectionToForm(conn);
    clearRdsCredentialsDisplay();
  }

  if (window.pywebview && window.pywebview.api && window.pywebview.api.select_connection) {
    try {
      await window.pywebview.api.select_connection({ id: Number(selectedId) });
    } catch (e) {
      console.error('Erro ao marcar conexão selecionada:', e);
    }
  }
}

async function handleSaveConnection() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_connection) return;

  const select = document.getElementById('connectionSelect');
  const presetNameEl = document.getElementById('presetNameInput');
  const profile = document.getElementById('profileInput').value.trim();
  const localPort = document.getElementById('localPortInput').value.trim();
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';
  const rdsHost = document.getElementById('rdsHostInput').value.trim();
  const rdsPort = document.getElementById('rdsPortInput').value.trim() || 5432;

  const name = (presetNameEl.value.trim() || profile);
  if (!name) {
    showToast('Informe um nome para o preset ou um profile AWS.');
    presetNameEl.focus();
    return;
  }
  if (!profile) {
    showToast('Informe o profile AWS antes de salvar o preset.');
    document.getElementById('profileInput').focus();
    return;
  }

  const selectedId = select && select.value ? Number(select.value) : null;
  const selectedConn = selectedId ? connectionsCache.find(c => Number(c.id) === selectedId) : null;
  const updateExistingId = (selectedConn && selectedConn.name === name) ? selectedId : null;

  try {
    const res = await window.pywebview.api.save_connection({
      id: updateExistingId,
      name: name,
      aws_profile: profile,
      rds_hostname: rdsHost,
      rds_port: rdsPort,
      local_port: localPort || 56789,
      region: region,
    });
    if (res.success) {
      presetNameEl.value = res.connection.name;
      if (res.connections) {
        renderConnectionsDropdown(res.connections, res.connection.id);
      }
      showToast(`Preset '${res.connection.name}' salvo!`);
    } else if (res.error) {
      showToast(res.error);
    }
  } catch (e) {
    showToast(`Erro ao salvar preset: ${e}`);
  }
}

async function handleDeleteConnection() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.delete_connection) return;
  const select = document.getElementById('connectionSelect');
  if (!select || !select.value) return;

  const connId = Number(select.value);
  try {
    const res = await window.pywebview.api.delete_connection({ id: connId });
    if (res.success) {
      const nextId = res.active_connection ? res.active_connection.id : null;
      renderConnectionsDropdown(res.connections || [], nextId);
      if (res.active_connection) {
        applyConnectionToForm(res.active_connection);
      } else {
        document.getElementById('presetNameInput').value = '';
      }
      showToast('Preset removido.');
    } else if (res.error) {
      showToast(res.error);
    }
  } catch (e) {
    showToast(`Erro ao excluir preset: ${e}`);
  }
}

async function handleRefreshAwsProfiles() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.list_aws_profiles) return;
  try {
    const res = await window.pywebview.api.list_aws_profiles();
    if (res && res.profiles) {
      renderAwsProfiles(res.profiles);
      updateProfileRoleHint();
      showToast(`${res.profiles.length} profile(s) encontrado(s) em ~/.aws/config.`);
    }
  } catch (e) {
    console.error('Erro ao recarregar profiles AWS:', e);
  }
}

async function handleSavePreferences() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_preferences) return;
  const profile = document.getElementById('profileInput').value.trim();
  const localPortStr = document.getElementById('localPortInput').value.trim();
  const localPort = localPortStr ? parseInt(localPortStr, 10) : "";
  try {
    await window.pywebview.api.save_preferences({
      profile: profile,
      local_port: localPort
    });
  } catch (e) {
    console.error('Erro ao salvar preferências:', e);
  }
}

async function handleGenerateRdsCredentials() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.generate_rds_credentials) return;

  const profile = document.getElementById('profileInput').value.trim();
  const hostname = document.getElementById('rdsHostInput').value.trim();
  const port = document.getElementById('rdsPortInput').value.trim() || 5432;
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';

  if (!profile) {
    showToast('Por favor, informe o profile AWS.');
    document.getElementById('profileInput').focus();
    return;
  }
  if (!hostname) {
    showToast('Por favor, informe o Host RDS (--hostname).');
    document.getElementById('rdsHostInput').focus();
    return;
  }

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
  const profileInput = document.getElementById('profileInput');
  const profile = profileInput.value.trim();
  const localPortInput = document.getElementById('localPortInput');
  const localPort = localPortInput.value.trim();
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';

  if (!profile) {
    showToast('Por favor, informe seu profile AWS.');
    profileInput.focus();
    return;
  }

  if (!localPort || isNaN(parseInt(localPort, 10)) || parseInt(localPort, 10) <= 0) {
    showToast('Por favor, informe uma porta local válida (ex: 56789).');
    localPortInput.focus();
    return;
  }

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
  const profileInput = document.getElementById('profileInput');
  const profile = profileInput.value.trim();

  if (!profile) {
    showToast('Por favor, informe seu profile AWS.');
    profileInput.focus();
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
