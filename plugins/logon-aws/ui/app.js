/* ============================================================
   Logon AWS Plugin - Client Script (M3 + Cards por Profile)
   ============================================================ */

const CUSTOM_PROFILE_VALUE = '__custom__';

let appInitialized = false;
let statusPollInterval = null;
let autoSaveBadgeTimeout = null;
let rdsAutoSaveBadgeTimeout = null;
let awsProfilesCache = [];
let profileConfigsCache = {};
let rdsProfileOrder = [];
let rdsGeneratedByProfile = {};
let tokenTimersByProfile = {};
let rdsSaveTimersByProfile = {};
let lastSavedProfileRds = {};
let lastSavedGlobals = { local_port: '', region: 'sa-east-1', last_profile: '' };
let currentStatus = { connected: false, process_running: false, sso_running: false, state: "disconnected" };
let pendingStandaloneUpdate = null;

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

    for (const [prof, cfg] of Object.entries(profileConfigsCache)) {
      lastSavedProfileRds[prof] = {
        display_name: (cfg && cfg.display_name) ? String(cfg.display_name).trim() : '',
        rds_hostname: (cfg && cfg.rds_hostname) ? String(cfg.rds_hostname).trim() : '',
        rds_port: Number((cfg && cfg.rds_port) || 5432),
      };
    }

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

    populateProfileSelect(initialProfile);
    renderRdsProfilesList();
    updateProfileRoleHint();
    updateDbeaverHint();
    updateDestHint();

    if (data.logs) {
      renderLogs(data.logs);
    }
    if (data.status) {
      updateStatusUI(data.status);
    }

    renderPrerequisitesBanner(data.prerequisites);
    if (data.standalone_mode) {
      checkStandaloneUpdateInBackground();
    }
  } catch (e) {
    console.error('Erro na inicialização:', e);
  }

  if (!statusPollInterval) {
    statusPollInterval = setInterval(pollStatus, 1500);
  }
}

function getMergedProfiles() {
  const seen = new Set();
  const merged = [];

  for (const p of awsProfilesCache) {
    if (!p || !p.name || seen.has(p.name)) continue;
    seen.add(p.name);
    merged.push({
      name: p.name,
      sso_role_name: p.sso_role_name || '',
    });
  }

  for (const profName of Object.keys(profileConfigsCache).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()))) {
    if (!profName || seen.has(profName)) continue;
    seen.add(profName);
    merged.push({ name: profName, sso_role_name: '' });
  }

  const active = getActiveProfile();
  if (active && !seen.has(active)) {
    seen.add(active);
    merged.push({ name: active, sso_role_name: '' });
  }

  return merged;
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

function extractShortRdsHost(hostname) {
  const clean = String(hostname || '').trim();
  if (!clean) return '';
  const dotIdx = clean.indexOf('.');
  return dotIdx > 0 ? clean.slice(0, dotIdx) : clean;
}

function getProfileDisplayLabel(idx) {
  const profile = rdsProfileOrder[idx] || '';
  const aliasEl = document.getElementById(`rdsAlias_${idx}`);
  const aliasVal = aliasEl ? aliasEl.value.trim() : '';
  return aliasVal || profile;
}

function updateProfileCardHeaderLive(idx, profile, displayName, rdsHostname) {
  const titleEl = document.getElementById(`rdsTitle_${idx}`);
  const profileIdEl = document.getElementById(`rdsProfileId_${idx}`);
  const hostBadgeEl = document.getElementById(`rdsHostBadge_${idx}`);
  const cleanAlias = String(displayName || '').trim();
  const cleanHost = String(rdsHostname || '').trim();
  const shortHost = extractShortRdsHost(cleanHost);

  if (titleEl) {
    titleEl.textContent = cleanAlias || profile;
  }
  if (profileIdEl) {
    profileIdEl.style.display = cleanAlias ? 'inline-flex' : 'none';
  }
  if (hostBadgeEl) {
    if (shortHost) {
      hostBadgeEl.className = 'rds-host-chip';
      hostBadgeEl.textContent = `🗄 ${shortHost}`;
      hostBadgeEl.title = cleanHost;
    } else {
      hostBadgeEl.className = 'rds-host-chip rds-host-chip-empty';
      hostBadgeEl.textContent = 'Host não configurado';
      hostBadgeEl.title = 'Host RDS não configurado';
    }
  }
}

function renderRdsProfilesList() {
  const container = document.getElementById('rdsProfilesList');
  if (!container) return;

  const profiles = getMergedProfiles();
  rdsProfileOrder = profiles.map(p => p.name);

  if (profiles.length === 0) {
    container.innerHTML = `
      <div class="rds-empty-state">
        Nenhum profile encontrado em <code>~/.aws/config</code>. Informe um profile no campo acima ou clique em ↻ para recarregar.
      </div>
    `;
    return;
  }

  container.innerHTML = profiles.map((p, idx) => {
    const cfg = profileConfigsCache[p.name] || {};
    const aliasVal = cfg.display_name || '';
    const hostVal = cfg.rds_hostname || '';
    const shortHost = extractShortRdsHost(hostVal);
    const portVal = cfg.rds_port || 5432;
    const gen = rdsGeneratedByProfile[p.name] || null;
    const roleBadge = p.sso_role_name
      ? `<span class="rds-profile-role">${escapeHtml(p.sso_role_name)}</span>`
      : '';
    const credsDisplay = gen ? 'flex' : 'none';
    const userVal = gen ? (gen.username || '') : '';
    const tokenVal = gen ? (gen.token || '') : '';
    const ssoBtnDisplay = (gen && gen.session_expired) ? 'inline-flex' : 'none';
    const hostChipClass = shortHost ? 'rds-host-chip' : 'rds-host-chip rds-host-chip-empty';
    const hostChipText = shortHost ? `🗄 ${escapeHtml(shortHost)}` : 'Host não configurado';

    return `
      <div class="rds-profile-item" data-profile-index="${idx}">
        <div class="rds-profile-header">
          <div class="rds-profile-title">
            <span id="rdsTitle_${idx}" class="rds-profile-name">${escapeHtml(aliasVal || p.name)}</span>
            <span id="rdsProfileId_${idx}" class="rds-profile-id" style="display: ${aliasVal ? 'inline-flex' : 'none'};">${escapeHtml(p.name)}</span>
            ${roleBadge}
            <span id="rdsHostBadge_${idx}" class="${hostChipClass}" title="${escapeHtmlAttr(hostVal || 'Host RDS não configurado')}">${hostChipText}</span>
          </div>
          <span id="rdsTimer_${idx}" class="token-badge" style="display: none;">⏱ 15:00</span>
        </div>

        <div class="rds-item-inputs">
          <div class="form-group">
            <label for="rdsAlias_${idx}">Apelido</label>
            <input
              type="text"
              id="rdsAlias_${idx}"
              value="${escapeHtmlAttr(aliasVal)}"
              placeholder="ex: eSocial PROD"
              autocomplete="off"
              oninput="scheduleProfileRdsSave(${idx})"
              onchange="flushProfileRdsSave(${idx})"
              onblur="flushProfileRdsSave(${idx})"
            >
          </div>

          <div class="form-group">
            <label for="rdsHost_${idx}">Host RDS (<code>--hostname</code>)</label>
            <input
              type="text"
              id="rdsHost_${idx}"
              value="${escapeHtmlAttr(hostVal)}"
              placeholder="ex: banco.xxxx.sa-east-1.rds.amazonaws.com"
              autocomplete="off"
              oninput="scheduleProfileRdsSave(${idx})"
              onchange="flushProfileRdsSave(${idx})"
              onblur="flushProfileRdsSave(${idx})"
            >
          </div>

          <div class="form-group">
            <label for="rdsPort_${idx}">Porta RDS</label>
            <input
              type="number"
              id="rdsPort_${idx}"
              value="${escapeHtmlAttr(String(portVal))}"
              min="1"
              max="65535"
              placeholder="5432"
              oninput="scheduleProfileRdsSave(${idx})"
              onchange="flushProfileRdsSave(${idx})"
              onblur="flushProfileRdsSave(${idx})"
            >
          </div>

          <div class="rds-item-actions">
            <button class="btn btn-tonal btn-compact" id="btnGenRds_${idx}" onclick="handleGenerateRdsForProfile(${idx})">
              🔑 Gerar
            </button>
            <button class="btn btn-secondary btn-compact" id="btnSsoRds_${idx}" style="display: ${ssoBtnDisplay};" onclick="handleSsoForProfile(${idx})">
              🌐 SSO
            </button>
          </div>
        </div>

        <div id="rdsCreds_${idx}" class="credentials-box" style="display: ${credsDisplay};">
          <div class="form-group">
            <label for="rdsUser_${idx}">Usuário (<code>UserId</code> STS)</label>
            <div class="input-with-action">
              <input type="text" id="rdsUser_${idx}" value="${escapeHtmlAttr(userVal)}" readonly>
              <button class="btn btn-secondary btn-compact" onclick="copyProfileFieldValue('rdsUser_${idx}', ${idx}, 'Usuário')">📋 Copiar</button>
            </div>
          </div>

          <div class="form-group">
            <label for="rdsToken_${idx}">Senha Temporária (Token IAM — 15 min)</label>
            <div class="input-with-action">
              <input type="password" id="rdsToken_${idx}" value="${escapeHtmlAttr(tokenVal)}" readonly>
              <button class="btn btn-secondary btn-icon-compact" id="btnEye_${idx}" onclick="toggleProfileTokenVisibility(${idx})" title="Mostrar/ocultar token">👁</button>
              <button class="btn btn-secondary btn-compact" onclick="copyProfileFieldValue('rdsToken_${idx}', ${idx}, 'Token RDS')">📋 Copiar</button>
            </div>
          </div>
        </div>
      </div>
    `;
  }).join('');

  // Reativa timers ativos caso a lista tenha sido re-renderizada
  profiles.forEach((p, idx) => {
    const gen = rdsGeneratedByProfile[p.name];
    if (gen && gen.expires_at) {
      startProfileTokenCountdown(p.name, idx, gen.expires_at);
    }
  });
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

function flashAutoSaveBadge(message, targetId) {
  const badge = document.getElementById(targetId || 'autoSaveBadge');
  if (!badge) return;
  badge.textContent = message || '✓ Salvo';
  badge.classList.add('visible');

  if (targetId === 'rdsAutoSaveBadge') {
    if (rdsAutoSaveBadgeTimeout) clearTimeout(rdsAutoSaveBadgeTimeout);
    rdsAutoSaveBadgeTimeout = setTimeout(() => badge.classList.remove('visible'), 1800);
  } else {
    if (autoSaveBadgeTimeout) clearTimeout(autoSaveBadgeTimeout);
    autoSaveBadgeTimeout = setTimeout(() => badge.classList.remove('visible'), 1800);
  }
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
  updateProfileRoleHint();

  if (profile) {
    await saveGlobalSettingsPayload({ last_profile: profile }, true);
  }
}

function handleCustomProfileInput() {
  updateProfileRoleHint();
}

async function handleCustomProfileCommit() {
  const profile = getActiveProfile();
  updateProfileRoleHint();
  if (profile) {
    if (!rdsProfileOrder.includes(profile)) {
      renderRdsProfilesList();
    }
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
        flashAutoSaveBadge('✓ Salvo', 'autoSaveBadge');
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

function readProfileRdsInputs(idx) {
  const aliasEl = document.getElementById(`rdsAlias_${idx}`);
  const hostEl = document.getElementById(`rdsHost_${idx}`);
  const portEl = document.getElementById(`rdsPort_${idx}`);
  const displayName = aliasEl ? aliasEl.value.trim() : '';
  const rdsHostname = hostEl ? hostEl.value.trim() : '';
  const portStr = portEl ? portEl.value.trim() : '';
  const rdsPort = portStr ? parseInt(portStr, 10) : 5432;
  return { displayName, rdsHostname, rdsPort };
}

function scheduleProfileRdsSave(idx) {
  const profile = rdsProfileOrder[idx];
  if (!profile) return;

  const { displayName, rdsHostname, rdsPort } = readProfileRdsInputs(idx);
  updateProfileCardHeaderLive(idx, profile, displayName, rdsHostname);

  if (!isNaN(rdsPort) && rdsPort >= 1 && rdsPort <= 65535) {
    profileConfigsCache[profile] = {
      aws_profile: profile,
      display_name: displayName,
      rds_hostname: rdsHostname,
      rds_port: rdsPort,
    };
  }

  if (rdsSaveTimersByProfile[profile]) {
    clearTimeout(rdsSaveTimersByProfile[profile]);
  }
  rdsSaveTimersByProfile[profile] = setTimeout(() => {
    delete rdsSaveTimersByProfile[profile];
    saveProfileRdsNow(profile, idx);
  }, 450);
}

async function flushProfileRdsSave(idx) {
  const profile = rdsProfileOrder[idx];
  if (!profile) return;
  if (rdsSaveTimersByProfile[profile]) {
    clearTimeout(rdsSaveTimersByProfile[profile]);
    delete rdsSaveTimersByProfile[profile];
  }
  await saveProfileRdsNow(profile, idx);
}

async function saveProfileRdsNow(profile, idx) {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_profile_rds_config) return;
  if (!profile) return;

  const { displayName, rdsHostname, rdsPort } = readProfileRdsInputs(idx);
  if (isNaN(rdsPort) || rdsPort < 1 || rdsPort > 65535) {
    showToast(`Porta RDS inválida para '${profile}' (1-65535).`);
    return;
  }

  profileConfigsCache[profile] = {
    aws_profile: profile,
    display_name: displayName,
    rds_hostname: rdsHostname,
    rds_port: rdsPort,
  };

  const prev = lastSavedProfileRds[profile];
  if (
    prev &&
    (prev.display_name || '') === displayName &&
    prev.rds_hostname === rdsHostname &&
    prev.rds_port === rdsPort
  ) {
    return;
  }
  if (!displayName && !rdsHostname && !prev) {
    return;
  }

  try {
    const res = await window.pywebview.api.save_profile_rds_config({
      aws_profile: profile,
      display_name: displayName,
      rds_hostname: rdsHostname,
      rds_port: rdsPort,
    });
    if (res && res.success) {
      if (res.profile_configs) {
        profileConfigsCache = res.profile_configs;
      }
      lastSavedProfileRds[profile] = {
        display_name: displayName,
        rds_hostname: rdsHostname,
        rds_port: rdsPort,
      };
      flashAutoSaveBadge(`✓ Salvo (${displayName || profile})`, 'rdsAutoSaveBadge');
    } else if (res && res.error) {
      showToast(res.error);
    }
  } catch (e) {
    console.error(`Erro no auto-save RDS (${profile}):`, e);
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
      populateProfileSelect(current);
      renderRdsProfilesList();
      updateProfileRoleHint();
      showToast(`${res.profiles.length} profile(s) encontrado(s) em ~/.aws/config.`);
    }
  } catch (e) {
    console.error('Erro ao recarregar profiles AWS:', e);
  }
}

async function handleGenerateRdsForProfile(idx) {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.generate_rds_credentials) return;

  const profile = rdsProfileOrder[idx];
  if (!profile) return;

  const { displayName, rdsHostname, rdsPort } = readProfileRdsInputs(idx);
  const label = displayName || profile;
  const region = document.getElementById('regionInput').value.trim() || 'sa-east-1';

  if (!rdsHostname) {
    showToast(`Informe o Host RDS para '${label}'.`);
    const hostEl = document.getElementById(`rdsHost_${idx}`);
    if (hostEl) hostEl.focus();
    return;
  }

  await flushProfileRdsSave(idx);

  const btn = document.getElementById(`btnGenRds_${idx}`);
  const btnSso = document.getElementById(`btnSsoRds_${idx}`);
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ Gerando...';
  }
  if (btnSso) btnSso.style.display = 'none';

  try {
    const res = await window.pywebview.api.generate_rds_credentials({
      profile: profile,
      display_name: displayName,
      hostname: rdsHostname,
      port: rdsPort,
      region: region,
    });

    if (res && res.success) {
      rdsGeneratedByProfile[profile] = {
        username: res.username || '',
        token: res.token || '',
        expires_at: res.expires_at,
        session_expired: false,
      };

      const userEl = document.getElementById(`rdsUser_${idx}`);
      const tokenEl = document.getElementById(`rdsToken_${idx}`);
      const eyeBtn = document.getElementById(`btnEye_${idx}`);
      const credsBox = document.getElementById(`rdsCreds_${idx}`);

      if (userEl) userEl.value = res.username || '';
      if (tokenEl) {
        tokenEl.value = res.token || '';
        tokenEl.type = 'password';
      }
      if (eyeBtn) eyeBtn.textContent = '👁';
      if (credsBox) credsBox.style.display = 'flex';

      startProfileTokenCountdown(profile, idx, res.expires_at);
      showToast(`Credenciais geradas para '${label}' (válidas por 15 min)!`);
    } else {
      const errMsg = (res && res.error) ? res.error : 'Falha ao gerar credenciais RDS.';
      showToast(errMsg);
      if (res && res.session_expired && btnSso) {
        btnSso.style.display = 'inline-flex';
      }
    }
    setTimeout(pollStatus, 250);
  } catch (e) {
    showToast(`Erro ao gerar credenciais (${label}): ${e}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🔑 Gerar';
    }
  }
}

function copyProfileFieldValue(elementId, idx, fieldLabel) {
  const label = getProfileDisplayLabel(idx);
  copyFieldValue(elementId, `${fieldLabel} (${label}) copiado!`);
}

async function handleSsoForProfile(idx) {
  const profile = rdsProfileOrder[idx];
  if (!profile) return;
  await triggerSsoLogin(profile);
}

function startProfileTokenCountdown(profile, idx, expiresAtEpoch) {
  if (tokenTimersByProfile[profile]) {
    clearInterval(tokenTimersByProfile[profile]);
    delete tokenTimersByProfile[profile];
  }
  const expiresAt = Number(expiresAtEpoch) || (Date.now() / 1000 + 900);
  updateProfileTokenBadge(profile, idx, expiresAt);
  tokenTimersByProfile[profile] = setInterval(() => {
    updateProfileTokenBadge(profile, idx, expiresAt);
  }, 1000);
}

function updateProfileTokenBadge(profile, idx, expiresAt) {
  const badge = document.getElementById(`rdsTimer_${idx}`);
  if (!badge) {
    if (tokenTimersByProfile[profile]) {
      clearInterval(tokenTimersByProfile[profile]);
      delete tokenTimersByProfile[profile];
    }
    return;
  }

  badge.style.display = 'inline-flex';
  const remaining = Math.max(0, Math.floor(expiresAt - (Date.now() / 1000)));
  const mins = String(Math.floor(remaining / 60)).padStart(2, '0');
  const secs = String(remaining % 60).padStart(2, '0');

  badge.className = 'token-badge';
  if (remaining === 0) {
    badge.classList.add('token-expired');
    badge.textContent = '⏱ 00:00 (Expirado)';
    if (tokenTimersByProfile[profile]) {
      clearInterval(tokenTimersByProfile[profile]);
      delete tokenTimersByProfile[profile];
    }
  } else if (remaining <= 120) {
    badge.classList.add('token-warning');
    badge.textContent = `⏱ ${mins}:${secs} (Renove em breve)`;
  } else {
    badge.classList.add('token-valid');
    badge.textContent = `⏱ Válido: ${mins}:${secs}`;
  }
}

function toggleProfileTokenVisibility(idx) {
  const input = document.getElementById(`rdsToken_${idx}`);
  const btn = document.getElementById(`btnEye_${idx}`);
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

async function copyTextToClipboard(text, toastMessage) {
  let copied = false;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (e) {
      copied = false;
    }
  }

  if (!copied && window.pywebview && window.pywebview.api && window.pywebview.api.copy_text) {
    try {
      const res = await window.pywebview.api.copy_text(text);
      copied = Boolean(res && res.success);
    } catch (e) {
      copied = false;
    }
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

async function triggerSsoLogin(profile) {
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

async function handleSsoLogin() {
  await triggerSsoLogin(getActiveProfile());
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
  await copyTextToClipboard(text, 'Logs copiados para a área de transferência!');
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

function renderPrerequisitesBanner(prereqs) {
  const banner = document.getElementById('prereqBanner');
  const msgEl = document.getElementById('prereqMessage');
  if (!banner || !msgEl) return;

  if (!prereqs || prereqs.all_ok) {
    banner.style.display = 'none';
    return;
  }

  const missingList = Array.isArray(prereqs.missing) && prereqs.missing.length > 0
    ? prereqs.missing.join(' e ')
    : 'AWS CLI v2 / AWS Session Manager Plugin';

  msgEl.textContent = `Não encontrado no sistema: ${missingList}. Instale os utilitários externos e adicione-os ao PATH para conectar túneis SSM e gerar tokens RDS.`;
  banner.style.display = 'flex';
}

async function handleRecheckPrerequisites() {
  try {
    const res = await window.pywebview.api.get_prerequisites_status();
    renderPrerequisitesBanner(res);
    if (res && res.all_ok) {
      showToast('Pré-requisitos externos detectados com sucesso!');
    } else {
      showToast('Ainda existem pré-requisitos externos pendentes no PATH.');
    }
  } catch (e) {
    showToast(`Erro ao reverificar pré-requisitos: ${e}`);
  }
}

async function checkStandaloneUpdateInBackground() {
  try {
    const info = await window.pywebview.api.check_standalone_update();
    renderUpdateBanner(info);
  } catch (e) {
    console.warn('Falha silenciosa ao verificar atualização standalone:', e);
  }
}

function renderUpdateBanner(info) {
  const banner = document.getElementById('updateBanner');
  const label = document.getElementById('updateVersionLabel');
  if (!banner || !label) return;

  if (!info || !info.standalone || !info.update_available || !info.download_url) {
    pendingStandaloneUpdate = null;
    banner.style.display = 'none';
    return;
  }

  pendingStandaloneUpdate = {
    version: info.latest_version,
    download_url: info.download_url,
    current_version: info.current_version || '',
  };
  label.textContent = `v${info.current_version} → v${info.latest_version}`;
  banner.style.display = 'flex';
}

function handleDismissUpdate() {
  const banner = document.getElementById('updateBanner');
  if (banner) banner.style.display = 'none';
}

async function handleInstallStandaloneUpdate() {
  if (!pendingStandaloneUpdate) return;
  const installBtn = document.getElementById('btnInstallUpdate');
  const dismissBtn = document.getElementById('btnDismissUpdate');
  const subtitle = document.getElementById('updateSubtitle');

  if (installBtn) {
    installBtn.disabled = true;
    installBtn.textContent = 'Baixando atualização...';
  }
  if (dismissBtn) dismissBtn.disabled = true;
  if (subtitle) {
    subtitle.textContent = `Baixando LogonAWS-Setup-${pendingStandaloneUpdate.version}.exe e iniciando instalador silencioso...`;
  }

  try {
    const res = await window.pywebview.api.install_standalone_update({
      version: pendingStandaloneUpdate.version,
      download_url: pendingStandaloneUpdate.download_url,
    });
    if (!res || !res.success) {
      if (installBtn) {
        installBtn.disabled = false;
        installBtn.textContent = 'Atualizar agora';
      }
      if (dismissBtn) dismissBtn.disabled = false;
      if (subtitle) {
        subtitle.textContent = 'Atualize o aplicativo standalone com um clique (seus perfis e configurações serão mantidos).';
      }
      showToast(`Não foi possível atualizar: ${(res && res.error) || 'erro desconhecido'}`);
      return;
    }
    showToast('Instalador iniciado! O aplicativo será reiniciado na nova versão.');
  } catch (e) {
    if (installBtn) {
      installBtn.disabled = false;
      installBtn.textContent = 'Atualizar agora';
    }
    if (dismissBtn) dismissBtn.disabled = false;
    showToast(`Erro ao atualizar: ${e}`);
  }
}
