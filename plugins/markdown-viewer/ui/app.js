/**
 * Markdown Viewer Application Logic — Suporte a Múltiplas Abas (M3)
 */

let tabs = [];
let activeTabId = null;
let tabIdSeq = 1;
let contextMenuTabId = null;
let pendingCloseTabId = null;

let globalState = {
  viewMode: 'split', // 'reader' | 'split' | 'editor'
  isTocCollapsed: false,
  theme: 'dark',
  wrapMode: 'total', // 'total' | 'tables' | 'none'
  focusMode: false,
  editorTheme: 'dracula', // 'm3' | 'dracula' | 'custom' | 'imported:<id>'
  openedFolder: '',
  sidebarSplitRatio: 0.45,
  isExplorerCollapsed: false,
  explorerMdOnly: true,
  zoomPercent: 100,
};

let isSyncingScroll = false;
let currentCursorStatus = { line: 1, col: 1, selectedLength: 0, cursorCount: 1 };

let cmEditor = null;
let explorerTree = [];
let explorerExpandedDirs = new Set();

const CM_THEME_TOKENS = [
  { key: 'bg', label: 'Fundo' },
  { key: 'fg', label: 'Texto' },
  { key: 'selection', label: 'Seleção' },
  { key: 'caret', label: 'Cursor' },
  { key: 'heading', label: 'Títulos' },
  { key: 'link', label: 'Links' },
  { key: 'code', label: 'Código' },
  { key: 'strong', label: 'Negrito' },
  { key: 'em', label: 'Itálico' },
  { key: 'table', label: 'Tabelas' },
  { key: 'comment', label: 'Comentários' },
  { key: 'quote', label: 'Citações' },
  { key: 'keyword', label: 'Palavras-chave' },
  { key: 'list', label: 'Listas' },
];

const DRACULA_THEME_DEFAULTS = {
  bg: '#282a36',
  fg: '#f8f8f2',
  selection: '#44475a',
  caret: '#f8f8f2',
  heading: '#bd93f9',
  link: '#8be9fd',
  code: '#50fa7b',
  strong: '#ffb86c',
  em: '#f1fa8c',
  table: '#8be9fd',
  comment: '#6272a4',
  quote: '#6272a4',
  keyword: '#ff79c6',
  list: '#ff79c6',
};

function getEditorValue() {
  if (cmEditor) return cmEditor.getValue();
  const textarea = document.getElementById('editorTextarea');
  return textarea ? textarea.value : '';
}

function setEditorValue(text, opts = {}) {
  const val = String(text ?? '');
  if (cmEditor) {
    cmEditor.setValue(val, opts);
    return;
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea) textarea.value = val;
}

function getEditorSelection() {
  if (cmEditor) return cmEditor.getSelection();
  const textarea = document.getElementById('editorTextarea');
  if (!textarea) return { start: 0, end: 0 };
  return { start: textarea.selectionStart, end: textarea.selectionEnd };
}

function setEditorSelection(start, end) {
  if (cmEditor) {
    cmEditor.setSelection(start, end);
    return;
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea && typeof textarea.setSelectionRange === 'function') {
    textarea.setSelectionRange(start, end);
  }
}

function getEditorScrollMetrics() {
  if (cmEditor) return cmEditor.getScrollMetrics();
  const textarea = document.getElementById('editorTextarea');
  if (!textarea) return { scrollTop: 0, scrollHeight: 1, clientHeight: 1 };
  return {
    scrollTop: textarea.scrollTop,
    scrollHeight: textarea.scrollHeight,
    clientHeight: textarea.clientHeight,
  };
}

function setEditorScrollTop(top) {
  if (cmEditor) {
    cmEditor.setScrollTop(top);
    return;
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea) textarea.scrollTop = Number(top) || 0;
}

function focusEditor() {
  if (cmEditor) {
    cmEditor.focus();
    return;
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea) textarea.focus();
}

let pendingSavedEditorTheme = null;
let importedThemesCache = null;

function initEditorThemeAndWrap() {
  const savedWrap = localStorage.getItem('mdv_wrap_mode');
  if (savedWrap === 'total' || savedWrap === 'tables' || savedWrap === 'none') {
    globalState.wrapMode = savedWrap;
  }
  globalState.focusMode = localStorage.getItem('mdv_focus_mode') === 'true';
  refreshEditorThemeSelect();
  const savedEditorTheme = localStorage.getItem('mdv_editor_theme');
  if (
    savedEditorTheme === 'm3' ||
    savedEditorTheme === 'dracula' ||
    savedEditorTheme === 'custom' ||
    (savedEditorTheme && savedEditorTheme.startsWith('imported:'))
  ) {
    globalState.editorTheme = savedEditorTheme;
    if (savedEditorTheme.startsWith('imported:')) {
      // Preserva o ID até que syncImportedThemesFromDisk() carregue os temas do disco
      pendingSavedEditorTheme = savedEditorTheme;
    }
  }
  applyEditorTheme(globalState.editorTheme, { deferFallback: Boolean(pendingSavedEditorTheme) });
  updateWrapModeButtons();
  updateFocusModeButton();
}

function updateFocusModeButton() {
  const btn = document.getElementById('btnFocusMode');
  if (btn) {
    btn.classList.toggle('is-active', Boolean(globalState.focusMode));
    btn.setAttribute('aria-pressed', String(Boolean(globalState.focusMode)));
  }
}

function toggleFocusMode() {
  globalState.focusMode = !globalState.focusMode;
  localStorage.setItem('mdv_focus_mode', String(globalState.focusMode));
  if (cmEditor && typeof cmEditor.setFocusMode === 'function') {
    cmEditor.setFocusMode(globalState.focusMode);
  }
  updateFocusModeButton();
  showToast(globalState.focusMode ? 'Modo Foco ativado.' : 'Modo Foco desativado.');
}

// ─────────────────────── Importação / Exportação de Temas (#328) ───────────────────────

const IMPORTED_THEMES_STORAGE_KEY = 'md_viewer_imported_themes';
const SAFE_HEX_COLOR_RE = /^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;
const SAFE_RGB_COLOR_RE = /^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$/i;

const M3_LIGHT_EDITOR_DEFAULTS = {
  bg: '#ffffff',
  fg: '#1f2937',
  selection: 'rgba(59, 130, 246, 0.22)',
  caret: '#2563eb',
  heading: '#1d4ed8',
  link: '#0284c7',
  code: '#047857',
  strong: '#b45309',
  em: '#4b5563',
  table: '#0369a1',
  comment: '#6b7280',
  quote: '#6b7280',
  keyword: '#7c3aed',
  list: '#7c3aed',
};

function isSafeCssColor(value) {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 64) return false;
  return SAFE_HEX_COLOR_RE.test(trimmed) || SAFE_RGB_COLOR_RE.test(trimmed);
}

/**
 * Remove comentários (// e /* *\/) e trailing commas de JSONC (comum em temas VS Code)
 * preservando strings literais intactas, sem uso de eval.
 */
function stripJsonCommentsAndTrailingCommas(raw) {
  const src = String(raw || '');
  let out = '';
  let inString = false;
  let escape = false;

  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    const next = src[i + 1];

    if (inString) {
      out += ch;
      if (escape) {
        escape = false;
      } else if (ch === '\\') {
        escape = true;
      } else if (ch === '"') {
        inString = false;
      }
      continue;
    }

    if (ch === '"') {
      inString = true;
      out += ch;
      continue;
    }
    if (ch === '/' && next === '/') {
      i += 2;
      while (i < src.length && src[i] !== '\n') i += 1;
      if (i < src.length) out += '\n';
      continue;
    }
    if (ch === '/' && next === '*') {
      i += 2;
      while (i < src.length && !(src[i] === '*' && src[i + 1] === '/')) i += 1;
      i += 1;
      continue;
    }
    out += ch;
  }

  return out.replace(/,\s*([}\]])/g, '$1');
}

function findVsCodeTokenColor(tokenColors, scopeCandidates) {
  if (!Array.isArray(tokenColors)) return null;
  for (const targetScope of scopeCandidates) {
    for (const rule of tokenColors) {
      if (!rule || !rule.settings || !rule.settings.foreground) continue;
      const fg = rule.settings.foreground;
      if (!isSafeCssColor(fg)) continue;
      const scopes = Array.isArray(rule.scope)
        ? rule.scope
        : typeof rule.scope === 'string'
          ? rule.scope.split(',').map((s) => s.trim())
          : [];
      if (scopes.some((s) => s === targetScope || s.startsWith(`${targetScope}.`))) {
        return fg.trim();
      }
    }
  }
  return null;
}

function parseImportedEditorTheme(rawText, fallbackName = 'Tema Importado') {
  if (!rawText || typeof rawText !== 'string') {
    throw new Error('Arquivo de tema vazio ou inválido.');
  }

  let parsed;
  try {
    parsed = JSON.parse(stripJsonCommentsAndTrailingCommas(rawText));
  } catch (err) {
    throw new Error(`JSON inválido: ${err.message}`);
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Estrutura de tema inválida: esperado um objeto JSON.');
  }

  const rawColors = parsed.colors && typeof parsed.colors === 'object' ? parsed.colors : {};
  const isVsCode = Boolean(
    Array.isArray(parsed.tokenColors) ||
    rawColors['editor.background'] ||
    rawColors['editor.foreground'] ||
    parsed.type === 'dark' ||
    parsed.type === 'light'
  );

  const base = parsed.base === 'light' || parsed.type === 'light' ? 'light' : 'dark';
  const fallbackPalette = base === 'light' ? M3_LIGHT_EDITOR_DEFAULTS : DRACULA_THEME_DEFAULTS;
  const name = String(parsed.name || fallbackName || 'Tema Importado').trim().slice(0, 60) || 'Tema Importado';
  const mapped = { ...fallbackPalette };
  let recognizedCount = 0;

  if (isVsCode) {
    const pickColor = (k, target) => {
      if (isSafeCssColor(rawColors[k])) {
        mapped[target] = rawColors[k].trim();
        recognizedCount += 1;
      }
    };
    pickColor('editor.background', 'bg');
    pickColor('editor.foreground', 'fg');
    pickColor('editor.selectionBackground', 'selection');
    pickColor('editorCursor.foreground', 'caret');
    const hasTextLink = isSafeCssColor(rawColors['textLink.foreground']);
    if (hasTextLink) {
      mapped.link = rawColors['textLink.foreground'].trim();
      recognizedCount += 1;
    }

    const tc = parsed.tokenColors;
    const tokenMappings = [
      ['heading', ['markup.heading', 'entity.name.section']],
      ['strong', ['markup.bold']],
      ['em', ['markup.italic']],
      ['code', ['markup.inline.raw', 'string']],
      ['comment', ['comment']],
      ['quote', ['markup.quote']],
      ['keyword', ['keyword', 'storage']],
      ['list', ['punctuation.definition.list.begin.markdown', 'punctuation.definition.list', 'markup.list']],
      ['table', ['punctuation.definition.table', 'meta.separator', 'entity.name.tag']],
    ];
    if (!hasTextLink) {
      tokenMappings.push(['link', ['markup.underline.link', 'string.other.link']]);
    }
    const foundTokens = new Set();
    for (const [tokenKey, scopes] of tokenMappings) {
      const found = findVsCodeTokenColor(tc, scopes);
      if (found) {
        mapped[tokenKey] = found;
        foundTokens.add(tokenKey);
        recognizedCount += 1;
      }
    }
    // Fallbacks retroativos caso o tema VS Code não defina quote ou list explicitamente
    if (!foundTokens.has('quote')) mapped.quote = mapped.comment;
    if (!foundTokens.has('list')) mapped.list = mapped.keyword;
    return { name, base, colors: mapped, source: 'vscode', recognizedCount };
  }

  for (const { key } of CM_THEME_TOKENS) {
    if (isSafeCssColor(rawColors[key])) {
      mapped[key] = rawColors[key].trim();
      recognizedCount += 1;
    }
  }
  if (!isSafeCssColor(rawColors.quote) && isSafeCssColor(rawColors.comment)) {
    mapped.quote = mapped.comment;
  }
  if (!isSafeCssColor(rawColors.list) && isSafeCssColor(rawColors.keyword)) {
    mapped.list = mapped.keyword;
  }
  if (recognizedCount === 0) {
    throw new Error('Nenhum token de cor válido foi encontrado no arquivo de tema.');
  }

  return { name, base, colors: mapped, source: 'toolbox', recognizedCount };
}

function loadImportedThemes() {
  if (Array.isArray(importedThemesCache)) {
    return importedThemesCache;
  }
  try {
    const raw = localStorage.getItem(IMPORTED_THEMES_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    const list = Array.isArray(parsed) ? parsed : [];
    importedThemesCache = list;
    return list;
  } catch (e) {
    return [];
  }
}

function saveImportedThemes(list) {
  importedThemesCache = Array.isArray(list) ? list : [];
  try {
    localStorage.setItem(IMPORTED_THEMES_STORAGE_KEY, JSON.stringify(importedThemesCache));
  } catch (e) {
    // Ignora falha de quota
  }
}

async function syncImportedThemesFromDisk() {
  const api = window.pywebview && window.pywebview.api;
  const localList = (() => {
    try {
      const raw = localStorage.getItem(IMPORTED_THEMES_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  })();

  if (!api || typeof api.list_editor_themes !== 'function') {
    importedThemesCache = localList;
    refreshEditorThemeSelect();
    renderImportedThemesList();
    return localList;
  }

  try {
    const res = await api.list_editor_themes();
    const diskList = res && res.success && Array.isArray(res.themes) ? res.themes : [];
    const byId = new Map();
    diskList.forEach((t) => {
      if (t && t.id && t.colors) byId.set(String(t.id), t);
    });

    // Migra temas que existiam apenas no localStorage para persistência real em disco
    for (const lt of localList) {
      if (lt && lt.id && lt.colors && !byId.has(String(lt.id))) {
        byId.set(String(lt.id), lt);
        if (typeof api.save_editor_theme === 'function') {
          try { await api.save_editor_theme(lt); } catch { /* noop */ }
        }
      }
    }

    const merged = Array.from(byId.values()).sort((a, b) =>
      String(a.name || '').localeCompare(String(b.name || ''), 'pt-BR', { sensitivity: 'base' })
    );
    saveImportedThemes(merged);
    refreshEditorThemeSelect();
    renderImportedThemesList();
    return merged;
  } catch (err) {
    console.warn('[MarkdownViewer] Falha ao sincronizar temas do disco:', err);
    importedThemesCache = localList;
    refreshEditorThemeSelect();
    renderImportedThemesList();
    return localList;
  }
}

function refreshEditorThemeSelect() {
  const sel = document.getElementById('editorThemeSelect');
  if (!sel || typeof document.createElement !== 'function') return;
  const current = globalState.editorTheme || sel.value || 'dracula';
  sel.innerHTML = '';

  const builtins = [
    { value: 'm3', label: 'Padrão M3' },
    { value: 'dracula', label: 'Dracula' },
    { value: 'custom', label: 'Customizado' },
  ];
  builtins.forEach(({ value, label }) => {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = label;
    sel.appendChild(opt);
  });

  const imported = loadImportedThemes();
  imported.forEach((t) => {
    const opt = document.createElement('option');
    opt.value = `imported:${t.id}`;
    opt.textContent = `${t.name} (${t.source === 'vscode' ? 'VS Code' : 'JSON'})`;
    sel.appendChild(opt);
  });

  sel.value = current;
}

function setImportedThemeError(msg) {
  const errEl = document.getElementById('importedThemeError');
  if (!errEl) return;
  if (msg) {
    errEl.textContent = msg;
    errEl.classList.remove('hidden');
  } else {
    errEl.textContent = '';
    errEl.classList.add('hidden');
  }
}

function renderImportedThemesList() {
  const container = document.getElementById('importedThemesList');
  if (!container || typeof document.createElement !== 'function') return;
  const list = loadImportedThemes();
  container.innerHTML = '';
  list.forEach((t) => {
    const row = document.createElement('div');
    row.className = 'cm-imported-item';
    const name = document.createElement('span');
    name.className = 'cm-imported-item-name';
    name.textContent = `${t.name} (${t.source === 'vscode' ? 'VS Code' : 'Toolbox'})`;
    const btnRemove = document.createElement('button');
    btnRemove.type = 'button';
    btnRemove.className = 'btn btn-secondary btn-sm';
    btnRemove.textContent = 'Remover';
    btnRemove.addEventListener('click', () => handleRemoveImportedTheme(t.id));
    row.appendChild(name);
    row.appendChild(btnRemove);
    container.appendChild(row);
  });
}

async function handleImportThemeFile(event) {
  setImportedThemeError('');
  const file = event?.target?.files?.[0];
  if (!file) return;
  try {
    const raw = await file.text();
    const fallbackName = file.name.replace(/\.json$/i, '');
    const parsed = parseImportedEditorTheme(raw, fallbackName);
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    let entry = { id, ...parsed };

    // Persiste uma cópia em disco para sobreviver à exclusão do arquivo original e atualizações
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.save_editor_theme === 'function') {
      const saveRes = await window.pywebview.api.save_editor_theme(entry);
      if (saveRes && saveRes.success && saveRes.theme) {
        entry = saveRes.theme;
      }
    }

    const list = loadImportedThemes().filter((t) => t.id !== entry.id);
    list.push(entry);
    saveImportedThemes(list);
    refreshEditorThemeSelect();
    applyEditorTheme(`imported:${entry.id}`);
    renderImportedThemesList();
    persistCurrentSession();
    showToast(`Tema "${entry.name}" importado e salvo!`);
  } catch (err) {
    setImportedThemeError(err instanceof Error ? err.message : String(err));
  } finally {
    if (event?.target) event.target.value = '';
  }
}

function getCurrentEditorThemePalette() {
  const mode = globalState.editorTheme || 'dracula';
  if (mode.startsWith('imported:')) {
    const targetId = mode.slice('imported:'.length);
    const found = loadImportedThemes().find((t) => t.id === targetId);
    if (found && found.colors) {
      return { name: found.name, base: found.base || 'dark', colors: { ...found.colors } };
    }
  }
  if (mode === 'custom') {
    return { name: 'Customizado', base: 'dark', colors: loadCustomEditorColors() };
  }
  if (mode === 'm3') {
    const isLight = globalState.theme === 'light';
    return {
      name: isLight ? 'Toolbox M3 Claro' : 'Toolbox M3 Escuro',
      base: isLight ? 'light' : 'dark',
      colors: isLight ? { ...M3_LIGHT_EDITOR_DEFAULTS } : { ...DRACULA_THEME_DEFAULTS },
    };
  }
  return { name: 'Dracula', base: 'dark', colors: { ...DRACULA_THEME_DEFAULTS } };
}

function handleExportCurrentTheme() {
  const palette = getCurrentEditorThemePalette();
  const payload = JSON.stringify(
    {
      name: palette.name,
      base: palette.base,
      colors: palette.colors,
    },
    null,
    2
  );
  const slug = palette.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'tema';
  const blob = new Blob([`${payload}\n`], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${slug}.toolbox-theme.json`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  showToast(`Tema exportado: ${slug}.toolbox-theme.json`);
}

async function handleRemoveImportedTheme(themeId) {
  if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.delete_editor_theme === 'function') {
    try { await window.pywebview.api.delete_editor_theme(themeId); } catch { /* noop */ }
  }
  const next = loadImportedThemes().filter((t) => t.id !== themeId);
  saveImportedThemes(next);
  if (globalState.editorTheme === `imported:${themeId}`) {
    applyEditorTheme('dracula');
  }
  refreshEditorThemeSelect();
  renderImportedThemesList();
  persistCurrentSession();
  showToast('Tema importado removido.');
}

function loadCustomEditorColors() {
  try {
    const raw = localStorage.getItem('mdv_editor_custom_colors');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        return { ...DRACULA_THEME_DEFAULTS, ...parsed };
      }
    }
  } catch (e) {
    // Fallback para Dracula padrão
  }
  return { ...DRACULA_THEME_DEFAULTS };
}

function saveCustomEditorColors(colors) {
  try {
    localStorage.setItem('mdv_editor_custom_colors', JSON.stringify(colors));
  } catch (e) {
    // Ignora falha de quota
  }
}

function clearCustomCmCssVars() {
  const root = document.documentElement;
  CM_THEME_TOKENS.forEach(({ key }) => root.style.removeProperty(`--cm-${key}`));
}

function applyCustomCmCssVars(colors) {
  const root = document.documentElement;
  CM_THEME_TOKENS.forEach(({ key }) => {
    if (colors[key]) root.style.setProperty(`--cm-${key}`, colors[key]);
  });
}

function applyEditorTheme(themeName, options = {}) {
  const raw = String(themeName || 'dracula');
  let mode = 'dracula';
  if (raw === 'm3' || raw === 'dracula' || raw === 'custom' || raw.startsWith('imported:')) {
    mode = raw;
  }
  globalState.editorTheme = mode;

  const root = document.documentElement;
  if (mode.startsWith('imported:')) {
    const targetId = mode.slice('imported:'.length);
    const found = loadImportedThemes().find((t) => t.id === targetId);
    if (found && found.colors) {
      pendingSavedEditorTheme = null;
      localStorage.setItem('mdv_editor_theme', mode);
      root.setAttribute('data-editor-theme', found.base === 'light' ? 'm3' : 'dracula');
      applyCustomCmCssVars(found.colors);
    } else if (options.deferFallback) {
      // Aguarda carregamento assíncrono dos temas do disco antes de reverter
      root.setAttribute('data-editor-theme', 'dracula');
      return;
    } else {
      mode = 'dracula';
      globalState.editorTheme = 'dracula';
      localStorage.setItem('mdv_editor_theme', 'dracula');
      root.setAttribute('data-editor-theme', 'dracula');
      clearCustomCmCssVars();
    }
  } else {
    pendingSavedEditorTheme = null;
    localStorage.setItem('mdv_editor_theme', mode);
    root.setAttribute('data-editor-theme', mode === 'custom' ? 'dracula' : mode);
    if (mode === 'custom') {
      applyCustomCmCssVars(loadCustomEditorColors());
    } else {
      clearCustomCmCssVars();
    }
  }

  const sel = document.getElementById('editorThemeSelect');
  if (sel) sel.value = mode;
}

function handleEditorThemeChange(themeName) {
  applyEditorTheme(themeName);
  persistCurrentSession();
}

function openEditorThemeModal() {
  const grid = document.getElementById('editorThemeColorGrid');
  if (grid) {
    const colors = loadCustomEditorColors();
    grid.innerHTML = '';
    CM_THEME_TOKENS.forEach(({ key, label }) => {
      const item = document.createElement('label');
      item.className = 'cm-color-item';
      const title = document.createElement('span');
      title.textContent = label;
      const input = document.createElement('input');
      input.type = 'color';
      input.value = /^#[0-9a-fA-F]{6}$/.test(colors[key] || '') ? colors[key] : DRACULA_THEME_DEFAULTS[key];
      input.dataset.cmToken = key;
      input.addEventListener('input', () => {
        const next = loadCustomEditorColors();
        next[key] = input.value;
        saveCustomEditorColors(next);
        applyEditorTheme('custom');
      });
      item.appendChild(title);
      item.appendChild(input);
      grid.appendChild(item);
    });
  }
  const modal = document.getElementById('modalEditorTheme');
  if (modal) modal.style.display = 'flex';
  setImportedThemeError('');
  renderImportedThemesList();
}

function closeEditorThemeModal() {
  const modal = document.getElementById('modalEditorTheme');
  if (modal) modal.style.display = 'none';
}

function resetEditorThemeDracula() {
  saveCustomEditorColors({ ...DRACULA_THEME_DEFAULTS });
  applyEditorTheme('dracula');
  const grid = document.getElementById('editorThemeColorGrid');
  if (grid) {
    grid.querySelectorAll('input[data-cm-token]').forEach((input) => {
      const k = input.dataset.cmToken;
      if (DRACULA_THEME_DEFAULTS[k]) input.value = DRACULA_THEME_DEFAULTS[k];
    });
  }
  showToast('Tema Dracula padrão restaurado!');
}

function updateWrapModeButtons() {
  const btnTotal = document.getElementById('btnWrapTotal');
  const btnTables = document.getElementById('btnWrapTables');
  const isTotal = globalState.wrapMode === 'total';
  const isTables = globalState.wrapMode === 'tables';
  if (btnTotal) {
    btnTotal.classList.toggle('is-active', isTotal);
    btnTotal.setAttribute('aria-pressed', String(isTotal));
  }
  if (btnTables) {
    btnTables.classList.toggle('is-active', isTables);
    btnTables.setAttribute('aria-pressed', String(isTables));
  }
}

function toggleWrapMode(target) {
  let nextMode = globalState.wrapMode;
  if (target === 'total') {
    nextMode = globalState.wrapMode === 'total' ? 'none' : 'total';
  } else if (target === 'tables') {
    nextMode = globalState.wrapMode === 'tables' ? 'none' : 'tables';
  }
  globalState.wrapMode = nextMode;
  localStorage.setItem('mdv_wrap_mode', nextMode);
  if (cmEditor) {
    cmEditor.setWrapMode(nextMode);
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea) {
    textarea.style.whiteSpace = nextMode === 'none' ? 'pre' : 'pre-wrap';
  }
  updateWrapModeButtons();
}

const SAMPLE_MARKDOWN = `# 🚀 Visualizador de Markdown — Toolbox

Bem-vindo ao **Visualizador & Editor de Markdown** no padrão oficial **Material Design 3 (M3)**.

> [!NOTE]
> Você pode abrir múltiplos arquivos locais, arrastar e soltar arquivos \`.md\` nesta janela ou alternar entre abas simultaneamente!

---

## 📌 Principais Recursos

- **Múltiplas Abas (Tabs):** Trabalhe com vários documentos abertos em abas concorrentes.
- **Visualização Rica:** Suporte a GitHub Flavored Markdown (GFM), tabelas, alertas e listas.
  - Sub-níveis e recuo de listas aninhadas
  - Caixas de seleção e *task lists*
- **Destaque de Sintaxe:** Blocos de código coloridos com botão de cópia rápida em 1 clique.
- **Table of Contents (TOC) Retrátil:** Sumário lateral navegável nos modos Leitor, Dividido e Editor.
- **Live Hot-Reload:** Qualquer alteração feita externamente no arquivo aberto reflete em tempo real nesta janela.
- **Temas Claro & Escuro:** Alterne entre os temas Claro e Escuro clicando no ícone do sol/lua na barra superior.
- **Modos de Exibição:** Modo Leitor (*Zen View*), Modo Dividido (*Split-View*) e Modo Editor Puro.

---

### 💻 Exemplo de Código Python

\`\`\`python
def calcular_metricas(dados: list) -> dict:
    """Calcula média e total de dados analíticos."""
    total = sum(dados)
    media = total / len(dados) if dados else 0.0
    return {"total": total, "media": media, "status": "OK"}

resultado = calcular_metricas([10, 20, 30, 40, 50])
print(f"Média apurada: {resultado['media']}")
\`\`\`

---

### 📊 Exemplo de Tabela

| Módulo | Versão | Status | Compatibilidade |
| :--- | :---: | :---: | ---: |
| **Toolbox Core** | \`v1.22.3\` | 🟢 Ativo | Windows 10/11 |
| **Marketplace** | \`v4.5.0\` | 🟢 Ativo | Multi-plugins |
| **Theme System** | \`M3\` | 🎨 Dark & Light M3 | Full CSS Tokens |

---

### ✅ Lista de Tarefas (Task List)

- [x] Suporte a Múltiplas Abas com isolamento de estado
- [x] Detecção inteligente de alterações não salvas (*dirty state*)
- [x] Menu de contexto completo e atalhos de teclado produtivos
- [x] Arrastar e soltar múltiplos arquivos \`.md\`
- [x] Sincronização e Hot-reload de arquivos em tempo real
- [x] Alternador de tema Claro / Escuro com persistência

> [!TIP]
> Use os atalhos de teclado **Ctrl+T** / **Ctrl+N** (Nova Aba), **Ctrl+W** (Fechar Aba), **Ctrl+Tab** (Alternar Aba) e **Ctrl+S** (Salvar).
`;

let isRestoringSession = false;

function waitForApi(timeoutMs = 4000) {
  return new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.load_session) {
      return resolve(window.pywebview.api);
    }
    const start = Date.now();
    const interval = setInterval(() => {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.load_session) {
        clearInterval(interval);
        resolve(window.pywebview.api);
      } else if (Date.now() - start > timeoutMs) {
        clearInterval(interval);
        resolve(null);
      }
    }, 50);
    window.addEventListener('pywebviewready', () => {
      if (window.pywebview && window.pywebview.api) {
        clearInterval(interval);
        resolve(window.pywebview.api);
      }
    }, { once: true });
  });
}

async function init() {
  initTheme();
  initEditorThemeAndWrap();
  initCodeMirrorIfAvailable();
  setupEventListeners();
  setupSidebarSplitter();

  isRestoringSession = true;
  try {
    const api = await waitForApi();
    if (api) {
      await loadPluginVersion();
      await syncImportedThemesFromDisk();
    }

    let hasInitialFile = false;
    if (api && api.get_initial_file) {
      try {
        const initFileRes = await api.get_initial_file();
        if (initFileRes && initFileRes.success && initFileRes.readOnly) {
          hasInitialFile = true;
          openOrFocusPreviewFile(initFileRes);
        } else if (initFileRes && initFileRes.success && initFileRes.content !== undefined) {
          hasInitialFile = true;
          createTab(initFileRes.filename, initFileRes.path, initFileRes.content, initFileRes.content, false, initFileRes.mtime || 0, true);
        }
      } catch (e) {
        console.error('Erro ao ler arquivo inicial:', e);
      }
    }

    if (!hasInitialFile) {
      const restored = await restoreSession();
      if (!restored && tabs.length === 0) {
        createTab('sem-titulo-1.md', '', SAMPLE_MARKDOWN, SAMPLE_MARKDOWN, false, 0, true);
      }
    }

    // Reaplica o último tema após os temas importados estarem carregados do disco
    refreshEditorThemeSelect();
    applyEditorTheme(pendingSavedEditorTheme || globalState.editorTheme || localStorage.getItem('mdv_editor_theme') || 'dracula');

    if (api && globalState.openedFolder) {
      await loadFolderTree(globalState.openedFolder, { silent: true });
    }
  } finally {
    isRestoringSession = false;
  }

  applySidebarSplitRatio(globalState.sidebarSplitRatio);
  updateViewMode(globalState.viewMode || 'split');
  applyTextZoomFactor(globalState.zoomPercent);
  syncZoomControlUi();
  startFileWatcher();
}

function initCodeMirrorIfAvailable() {
  if (!window.ToolboxCodeEditor || typeof window.ToolboxCodeEditor.createEditor !== 'function') {
    return;
  }
  const host = document.getElementById('codeMirrorHost');
  const pane = document.getElementById('editorPane');
  if (!host || !pane) return;

  try {
    cmEditor = window.ToolboxCodeEditor.createEditor(host, {
      doc: '',
      wrapMode: globalState.wrapMode,
      focusMode: globalState.focusMode,
      onChange: () => syncEditorStateAfterChange(),
      onScroll: () => syncScroll(),
      onPaste: (event) => handleEditorPaste(event),
      onKeyDown: (event) => handleEditorKeyDown(event),
      onSelectionChange: (info) => updateCursorStatus(info),
    });
    pane.classList.add('cm-active');
  } catch (err) {
    console.error('[MarkdownViewer] Falha ao iniciar CodeMirror 6, usando textarea:', err);
    cmEditor = null;
    pane.classList.remove('cm-active');
  }
}

function initTheme() {
  const savedTheme = localStorage.getItem('toolbox_theme') || 'dark';
  applyTheme(savedTheme);
}

function applyTheme(theme) {
  globalState.theme = theme;
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('toolbox_theme', theme);

  const iconEl = document.getElementById('themeIcon');
  if (iconEl) {
    iconEl.setAttribute('data-icon', theme === 'dark' ? 'sun' : 'moon');
  }
  if (window.renderIcons) window.renderIcons();
}

function toggleTheme() {
  const newTheme = globalState.theme === 'dark' ? 'light' : 'dark';
  applyTheme(newTheme);
}

let appVersion = '';

async function loadPluginVersion() {
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.get_plugin_version) {
      const res = await window.pywebview.api.get_plugin_version();
      if (res.success && res.version) {
        appVersion = `v${res.version}`;
        const badge = document.getElementById('pluginVersionBadge');
        if (badge) badge.textContent = appVersion;
        updateTitle();
      }
    }
  } catch (e) {
    console.error(e);
  }
}

// ─────────────────────── Persistência de Sessão & Hot Exit ───────────────────────

let sessionSaveDebounceTimer = null;

function scheduleSessionSave(delay = 750) {
  if (isRestoringSession) {
    return;
  }
  if (sessionSaveDebounceTimer) {
    clearTimeout(sessionSaveDebounceTimer);
  }
  sessionSaveDebounceTimer = setTimeout(() => {
    persistCurrentSession();
  }, delay);
}

async function persistCurrentSession() {
  if (isRestoringSession) {
    return;
  }
  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_session) {
      return;
    }

    const currentTab = getActiveTab();
    if (currentTab && !isReadOnlyTab(currentTab)) {
      currentTab.content = getEditorValue();
      const metrics = getEditorScrollMetrics();
      currentTab.scrollTop = metrics.scrollTop;
      currentTab.cursorPos = getEditorSelection();
    }

    const sessionData = {
      activeTabId: activeTabId,
      viewMode: globalState.viewMode,
      theme: globalState.theme,
      editorTheme: globalState.editorTheme || 'dracula',
      customEditorColors: loadCustomEditorColors(),
      isTocCollapsed: globalState.isTocCollapsed,
      openedFolder: globalState.openedFolder || '',
      sidebarSplitRatio: globalState.sidebarSplitRatio || 0.45,
      isExplorerCollapsed: Boolean(globalState.isExplorerCollapsed),
      explorerMdOnly: Boolean(globalState.explorerMdOnly),
      zoomPercent: clampZoomValue(globalState.zoomPercent, TEXT_ZOOM_RANGE),
      tabs: tabs.map(t => {
        if (isReadOnlyTab(t)) {
          return {
            id: t.id,
            title: t.title,
            filename: t.title,
            filePath: t.filePath,
            path: t.filePath,
            fileType: t.fileType || getClientFileType(t.filePath || t.title),
            readOnly: true,
            lastMtime: t.lastMtime || 0,
            csvEncoding: t.csvEncoding || 'auto',
            activeSheet: t.activeSheet || '',
            zoom: Number(t.imageZoom) || 100
          };
        }
        return {
          id: t.id,
          title: t.title,
          filePath: t.filePath,
          savedContent: t.savedContent,
          isDirty: t.isDirty,
          lastMtime: t.lastMtime,
          scrollTop: t.scrollTop || 0,
          cursorPos: t.cursorPos || { start: 0, end: 0 }
        };
      })
    };

    const snapshots = {};
    tabs.forEach(t => {
      if (!isReadOnlyTab(t)) {
        snapshots[t.id] = t.content || '';
      }
    });

    await window.pywebview.api.save_session(sessionData, snapshots);
  } catch (err) {
    console.error('[MarkdownViewer] Falha ao persistir sessão:', err);
  }
}

async function restoreSession() {
  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.load_session) {
      return false;
    }

    const res = await window.pywebview.api.load_session();
    if (res && res.success && res.hasSession && res.data && Array.isArray(res.data.tabs) && res.data.tabs.length > 0) {
      const data = res.data;
      tabs = [];

      data.tabs.forEach(t => {
        const isRO = Boolean(t.readOnly) || READ_ONLY_FILE_TYPES.has(String(t.fileType || '').toLowerCase());
        const filePath = t.filePath || t.path || '';
        const title = t.title || t.filename || (isRO && filePath ? filePath.split(/[\\/]/).pop() : 'sem-titulo.md');
        const tab = isRO
          ? {
              id: t.id || `tab-${tabIdSeq++}`,
              title,
              filePath,
              fileType: String(t.fileType || getClientFileType(filePath || title)),
              readOnly: true,
              content: '',
              savedContent: '',
              isDirty: false,
              lastMtime: t.lastMtime || 0,
              pendingExternalContent: null,
              pendingExternalMtime: 0,
              scrollTop: 0,
              cursorPos: { start: 0, end: 0 },
              lastToc: [],
              needsHydration: true,
              loadingPreview: false,
              previewError: '',
              officeViewerMissing: false,
              officeViewerMessage: '',
              dataUrl: '',
              blobUrl: '',
              imageZoom: Number(t.zoom) || 100,
              imageFit: true,
              csvEncoding: t.csvEncoding || 'auto',
              activeSheet: t.activeSheet || '',
              sheetData: null,
              sheetSearch: '',
              sheetPage: 1,
              sheetSortCol: null,
              sheetSortDir: null,
              docHtml: '',
              docText: '',
              legacyWarning: false,
              previewSize: 0,
              previewExt: '',
              previewSubType: '',
            }
          : {
              id: t.id || `tab-${tabIdSeq++}`,
              title,
              filePath,
              content: t.content || '',
              savedContent: t.savedContent || '',
              isDirty: Boolean(t.isDirty),
              lastMtime: t.lastMtime || 0,
              pendingExternalContent: null,
              pendingExternalMtime: 0,
              scrollTop: t.scrollTop || 0,
              cursorPos: t.cursorPos || { start: 0, end: 0 },
              lastToc: []
            };
        const num = parseInt((tab.id || '').replace('tab-', ''), 10);
        if (!isNaN(num) && num >= tabIdSeq) {
          tabIdSeq = num + 1;
        }
        tabs.push(tab);
      });

      if (data.viewMode) {
        globalState.viewMode = data.viewMode;
      }
      if (data.isTocCollapsed) {
        globalState.isTocCollapsed = data.isTocCollapsed;
      }
      if (typeof data.openedFolder === 'string') {
        globalState.openedFolder = data.openedFolder;
      }
      if (typeof data.sidebarSplitRatio === 'number' && data.sidebarSplitRatio >= 0.15 && data.sidebarSplitRatio <= 0.85) {
        globalState.sidebarSplitRatio = data.sidebarSplitRatio;
      }
      if (typeof data.isExplorerCollapsed === 'boolean') {
        globalState.isExplorerCollapsed = data.isExplorerCollapsed;
      }
      if (typeof data.explorerMdOnly === 'boolean') {
        globalState.explorerMdOnly = data.explorerMdOnly;
      }
      if (typeof data.zoomPercent === 'number' && !isNaN(data.zoomPercent)) {
        globalState.zoomPercent = clampZoomValue(data.zoomPercent, TEXT_ZOOM_RANGE);
      }
      if (data.customEditorColors && typeof data.customEditorColors === 'object') {
        saveCustomEditorColors({ ...DRACULA_THEME_DEFAULTS, ...data.customEditorColors });
      }
      if (typeof data.editorTheme === 'string' && data.editorTheme) {
        globalState.editorTheme = data.editorTheme;
        pendingSavedEditorTheme = data.editorTheme.startsWith('imported:') ? data.editorTheme : null;
      }

      renderTabs();

      const targetActiveId = data.activeTabId && tabs.some(t => t.id === data.activeTabId)
        ? data.activeTabId
        : tabs[0].id;

      activateTab(targetActiveId);
      return true;
    }
  } catch (err) {
    console.error('[MarkdownViewer] Falha ao restaurar sessão:', err);
  }
  return false;
}

// ─────────────────────── Resolução Dinâmica de Títulos de Abas ───────────────────────

function extractFirstMarkdownTitle(content) {
  if (!content || !content.trim()) return null;

  // 1. Títulos ATX (# Título, ## Título, etc.)
  const atxMatch = content.match(/^(?:#{1,6})\s+(.+)$/m);
  if (atxMatch && atxMatch[1]) {
    const cleaned = sanitizeHeadingText(atxMatch[1]);
    if (cleaned) return cleaned;
  }

  // 2. Títulos Setext (Linha seguida por === ou ---)
  const setextMatch = content.match(/^([^\r\n]+)\r?\n(?:={2,}|-{2,})$/m);
  if (setextMatch && setextMatch[1]) {
    const cleaned = sanitizeHeadingText(setextMatch[1]);
    if (cleaned) return cleaned;
  }

  return null;
}

function sanitizeHeadingText(raw) {
  if (!raw) return '';
  return raw
    .replace(/[*_~`\[\]]/g, '')    // Remove marcadores de formatação inline (bold, italic, code, brackets)
    .replace(/<[^>]*>/g, '')        // Remove tags HTML
    .replace(/\s+/g, ' ')           // Normaliza múltiplos espaços
    .trim();
}

function getTabDisplayName(tab) {
  if (!tab) return 'Sem título';
  if (tab.filePath) {
    return tab.title;
  }
  const extracted = extractFirstMarkdownTitle(tab.content);
  if (extracted) {
    return extracted;
  }
  return tab.title || 'Sem título';
}

function getSuggestedFilename(tab) {
  const name = getTabDisplayName(tab);
  let sanitized = name.replace(/[<>:"/\\|?*]/g, '').trim();
  if (!sanitized) sanitized = 'documento';
  if (!sanitized.toLowerCase().endsWith('.md')) {
    sanitized += '.md';
  }
  return sanitized;
}

// ─────────────────────── Gerenciamento de Abas ───────────────────────

function getActiveTab() {
  return tabs.find(t => t.id === activeTabId) || null;
}

function createTab(title, filePath = '', content = '', savedContent = '', isDirty = false, lastMtime = 0, activate = true, forcedId = null) {
  const tabId = forcedId || `tab-${tabIdSeq++}`;
  if (forcedId) {
    const num = parseInt(forcedId.replace('tab-', ''), 10);
    if (!isNaN(num) && num >= tabIdSeq) {
      tabIdSeq = num + 1;
    }
  }

  const newTab = {
    id: tabId,
    title: title || `sem-titulo-${tabIdSeq - 1}.md`,
    filePath: filePath || '',
    content: content,
    savedContent: savedContent,
    isDirty: isDirty,
    lastMtime: lastMtime || 0,
    pendingExternalContent: null,
    pendingExternalMtime: 0,
    scrollTop: 0,
    cursorPos: { start: 0, end: 0 },
    lastToc: [],
  };

  tabs.push(newTab);
  renderTabs();

  if (activate) {
    activateTab(tabId);
  }

  scheduleSessionSave(300);
  return newTab;
}

function renderTabs() {
  const tabsList = document.getElementById('tabsList');
  if (!tabsList) return;

  tabsList.innerHTML = tabs.map(tab => {
    const isActive = tab.id === activeTabId;
    const isRO = isReadOnlyTab(tab);
    const isDirty = !isRO && tab.isDirty;
    const displayName = getTabDisplayName(tab);
    const iconName = getTabIconName(tab);
    const tooltip = isRO
      ? `${tab.filePath || displayName} (Somente leitura)`
      : (tab.filePath ? tab.filePath : `${displayName} (Não salvo no disco)`);
    const roBadge = isRO
      ? '<span class="tab-readonly-pill" title="Somente leitura"><span data-icon="lock"></span></span>'
      : '';

    return `
      <div class="tab-item ${isActive ? 'active' : ''} ${isDirty ? 'dirty' : ''}${isRO ? ' is-readonly' : ''}"
           id="tabElement_${tab.id}"
           data-tab-id="${tab.id}"
           title="${escapeHtml(tooltip)}"
           onclick="handleTabClick('${tab.id}', event)"
           oncontextmenu="handleTabContextMenu('${tab.id}', event)">
        <span class="tab-icon" data-icon="${iconName}"></span>
        <span class="tab-title">${escapeHtml(displayName)}</span>
        ${roBadge}
        <span class="tab-dirty-indicator" title="Alterações não salvas"></span>
        <button type="button" class="tab-close-btn"
                title="Fechar (Ctrl+W)"
                aria-label="Fechar aba ${escapeHtml(displayName)}"
                onclick="handleTabCloseClick('${tab.id}', event)">✕</button>
      </div>
    `;
  }).join('');

  if (window.renderIcons) window.renderIcons();
}


function activateTab(tabId) {
  const currentTab = getActiveTab();

  // Salva o estado atual da aba ativa anterior apenas se for editável
  if (currentTab && currentTab.id !== tabId && !isReadOnlyTab(currentTab)) {
    currentTab.content = getEditorValue();
    const metrics = getEditorScrollMetrics();
    currentTab.scrollTop = metrics.scrollTop;
    currentTab.cursorPos = getEditorSelection();
    if (cmEditor) {
      currentTab.cmViewState = cmEditor.saveViewState();
    }
  }

  const targetTab = tabs.find(t => t.id === tabId);
  if (!targetTab) return;

  dismissAllContextMenus();
  hideReaderSelectionToolbar();
  activeTabId = tabId;

  if (isReadOnlyTab(targetTab)) {
    applyReadOnlyUiState(true);
    dismissExternalBanner();
    updateTitle();
    updateStats();
    renderTabs();
    syncZoomControlUi();
    if (globalState.openedFolder) renderFileTree();
    renderMediaPreviewTab(targetTab);
    if (targetTab.needsHydration && !targetTab.loadingPreview && targetTab.filePath) {
      hydrateReadOnlyTab(targetTab);
    }

    const tabElRo = document.getElementById(`tabElement_${tabId}`);
    if (tabElRo) {
      tabElRo.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
    }
    scheduleSessionSave(200);
    return;
  }

  applyReadOnlyUiState(false);
  syncZoomControlUi();

  // Carrega os dados da nova aba Markdown
  if (cmEditor) {
    cmEditor.restoreViewState(
      targetTab.cmViewState || null,
      targetTab.content,
      targetTab.cursorPos,
      targetTab.scrollTop
    );
  } else {
    const textarea = document.getElementById('editorTextarea');
    if (textarea) {
      textarea.value = targetTab.content;
      textarea.scrollTop = targetTab.scrollTop || 0;
      if (targetTab.cursorPos) {
        textarea.setSelectionRange(targetTab.cursorPos.start || 0, targetTab.cursorPos.end || 0);
      }
    }
  }

  updateTitle();
  renderDocument();
  renderTabs();
  if (globalState.openedFolder) renderFileTree();

  // Scroll suave da barra de abas até a aba ativada
  const tabEl = document.getElementById(`tabElement_${tabId}`);
  if (tabEl) {
    tabEl.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
  }

  // Verifica banner externo para a aba ativada
  if (targetTab.pendingExternalContent !== null) {
    showExternalModifiedBanner();
  } else {
    dismissExternalBanner();
  }

  scheduleSessionSave(200);
}

function handleTabClick(tabId, e) {
  if (e.target.closest('.tab-close-btn')) return;
  activateTab(tabId);
}

function handleTabCloseClick(tabId, e) {
  if (e) e.stopPropagation();
  handleCloseTab(tabId);
}

function handleCloseTab(tabId) {
  const tab = tabs.find(t => t.id === tabId);
  if (!tab) return;

  // Abas somente leitura nunca devem disparar confirmação de salvamento
  if (isReadOnlyTab(tab)) {
    closeTabImmediately(tabId);
    return;
  }

  // Sincroniza o conteúdo antes de checar se está sujo
  if (tab.id === activeTabId) {
    tab.content = getEditorValue();
    tab.isDirty = tab.content !== tab.savedContent;
  }

  if (tab.isDirty) {
    openCloseConfirmModal(tabId);
  } else {
    closeTabImmediately(tabId);
  }
}

function closeTabImmediately(tabId) {
  const tabIndex = tabs.findIndex(t => t.id === tabId);
  if (tabIndex === -1) return;

  const wasActive = tabId === activeTabId;
  const [removed] = tabs.splice(tabIndex, 1);
  if (removed) revokeTabBlobUrl(removed);

  if (window.pywebview && window.pywebview.api && window.pywebview.api.delete_tab_snapshot) {
    window.pywebview.api.delete_tab_snapshot(tabId);
  }

  if (tabs.length === 0) {
    // Se fechou todas as abas, cria uma aba limpa imediatamente
    createTab('sem-titulo-1.md', '', '', '', false, 0, true);
    scheduleSessionSave(50);
    return;
  }

  if (wasActive) {
    // Ativa a aba anterior ou a próxima
    const nextIndex = Math.min(tabIndex, tabs.length - 1);
    activateTab(tabs[nextIndex].id);
  } else {
    renderTabs();
  }

  scheduleSessionSave(50);
}


function openCloseConfirmModal(tabId) {
  pendingCloseTabId = tabId;
  const tab = tabs.find(t => t.id === tabId);
  const msgEl = document.getElementById('closeConfirmMessage');
  if (msgEl && tab) {
    msgEl.textContent = `O arquivo '${tab.title}' possui alterações não salvas. Deseja salvar as alterações antes de fechar?`;
  }
  const modal = document.getElementById('modalCloseConfirm');
  if (modal) modal.style.display = 'flex';
}

function dismissCloseConfirmModal() {
  pendingCloseTabId = null;
  const modal = document.getElementById('modalCloseConfirm');
  if (modal) modal.style.display = 'none';
}

async function confirmCloseWithSave() {
  const tabId = pendingCloseTabId;
  dismissCloseConfirmModal();

  if (!tabId) return;
  const tab = tabs.find(t => t.id === tabId);
  if (!tab) return;

  activateTab(tabId);
  const saved = await handleSaveFile();
  if (saved) {
    closeTabImmediately(tabId);
  }
}

function confirmCloseWithoutSave() {
  const tabId = pendingCloseTabId;
  dismissCloseConfirmModal();

  if (tabId) {
    closeTabImmediately(tabId);
  }
}

function handleTabContextMenu(tabId, e) {
  if (e) {
    e.preventDefault();
    e.stopPropagation();
  }
  contextMenuTabId = tabId;
  openTabContextMenu(e.clientX, e.clientY);
}

function positionContextMenu(menuEl, x, y) {
  if (!menuEl) return;
  menuEl.style.display = 'flex';
  const rect = typeof menuEl.getBoundingClientRect === 'function'
    ? menuEl.getBoundingClientRect()
    : { width: 210, height: 220 };
  const vw = typeof window !== 'undefined' ? (window.innerWidth || 1024) : 1024;
  const vh = typeof window !== 'undefined' ? (window.innerHeight || 768) : 768;
  const width = rect.width || 210;
  const height = rect.height || 220;
  const margin = 8;
  const clampedX = Math.max(margin, Math.min(Number(x) || 0, vw - width - margin));
  const clampedY = Math.max(margin, Math.min(Number(y) || 0, vh - height - margin));
  menuEl.style.left = `${clampedX}px`;
  menuEl.style.top = `${clampedY}px`;
}

function openTabContextMenu(x, y) {
  dismissAllContextMenus();
  const menu = document.getElementById('tabContextMenu');
  if (!menu) return;

  positionContextMenu(menu, x, y);
  if (window.renderIcons) window.renderIcons(menu);
}

function dismissTabContextMenu() {
  const menu = document.getElementById('tabContextMenu');
  if (menu) menu.style.display = 'none';
  contextMenuTabId = null;
}

let lastPreviewContextSel = null;
let lastReaderSelectionCtx = null;

function dismissAllContextMenus() {
  dismissTabContextMenu();
  const edMenu = document.getElementById('editorContextMenu');
  if (edMenu) edMenu.style.display = 'none';
  const pvMenu = document.getElementById('previewContextMenu');
  if (pvMenu) pvMenu.style.display = 'none';
  const exMenu = document.getElementById('explorerContextMenu');
  if (exMenu) exMenu.style.display = 'none';
}

function logPluginEvent(level, target, message) {
  const normLevel = String(level || 'INFO').toUpperCase();
  const normTarget = String(target || 'markdown-viewer.ui');
  const normMessage = String(message || '');
  try {
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.log_event === 'function') {
      const maybePromise = window.pywebview.api.log_event(normLevel, normTarget, normMessage);
      if (maybePromise && typeof maybePromise.catch === 'function') {
        maybePromise.catch(() => {});
      }
      return;
    }
  } catch { /* fallback console */ }
  if (normLevel === 'ERROR') console.error(`[${normTarget}] ${normMessage}`);
  else if (normLevel === 'WARN') console.warn(`[${normTarget}] ${normMessage}`);
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('error', (event) => {
    const loc = event && event.filename ? ` (${event.filename}:${event.lineno || 0})` : '';
    const msg = (event && event.message) ? event.message : 'Erro de runtime não tratado';
    logPluginEvent('ERROR', 'markdown-viewer.ui.error', `${msg}${loc}`);
  });
  window.addEventListener('unhandledrejection', (event) => {
    const reason = event && event.reason ? (event.reason.stack || event.reason.message || String(event.reason)) : 'Promise rejeitada sem tratamento';
    logPluginEvent('ERROR', 'markdown-viewer.ui.promise', reason);
  });
}

async function readClipboardTextWithFallback() {
  let clipText = '';
  try {
    if (navigator.clipboard && navigator.clipboard.readText) {
      clipText = await navigator.clipboard.readText();
    }
  } catch (err) {
    console.warn('navigator.clipboard.readText falhou, usando fallback nativo:', err);
    logPluginEvent('WARN', 'markdown-viewer.clipboard', `navigator.clipboard.readText falhou: ${err && err.message ? err.message : err}`);
  }
  if (!clipText && window.pywebview && window.pywebview.api && window.pywebview.api.get_clipboard_text) {
    try {
      const res = await window.pywebview.api.get_clipboard_text();
      if (res && res.success && res.text) {
        clipText = res.text;
      } else if (res && res.error) {
        console.error('Fallback nativo de clipboard retornou erro:', res.error);
        logPluginEvent('ERROR', 'markdown-viewer.clipboard', `Fallback nativo retornou erro: ${res.error}`);
      }
    } catch (err) {
      console.error('Erro ao acionar get_clipboard_text nativo:', err);
      logPluginEvent('ERROR', 'markdown-viewer.clipboard', `Erro ao chamar get_clipboard_text: ${err && err.message ? err.message : err}`);
    }
  }
  return clipText || '';
}

function isCursorOnGfmTableLine() {
  const value = getEditorValue();
  const sel = getEditorSelection();
  const lines = value.split(/\r?\n/);
  const cursorLine = value.slice(0, sel.start).split(/\r?\n/).length - 1;
  return Boolean(lines[cursorLine] && lines[cursorLine].includes('|'));
}

function openEditorContextMenu(x, y) {
  dismissAllContextMenus();
  hideReaderSelectionToolbar();
  const menu = document.getElementById('editorContextMenu');
  if (!menu) return;

  const fmtTableItem = document.getElementById('ctxFormatTableItem');
  if (fmtTableItem) {
    const inTable = isCursorOnGfmTableLine();
    fmtTableItem.classList.toggle('is-disabled', !inTable);
  }

  positionContextMenu(menu, x, y);
  if (window.renderIcons) window.renderIcons(menu);
}

function openPreviewContextMenu(x, y) {
  dismissAllContextMenus();
  hideReaderSelectionToolbar();
  const menu = document.getElementById('previewContextMenu');
  if (!menu) return;

  lastPreviewContextSel = capturePreviewSelectionContext();
  const fmtSection = document.getElementById('previewCtxFormatSection');
  if (fmtSection) {
    const hasSel = Boolean(lastPreviewContextSel && lastPreviewContextSel.selectedText.trim());
    fmtSection.style.display = hasSel ? 'block' : 'none';
  }

  positionContextMenu(menu, x, y);
  if (window.renderIcons) window.renderIcons(menu);
}

async function handleEditorContextAction(action) {
  dismissAllContextMenus();
  switch (action) {
    case 'cut':
      try { document.execCommand('cut'); } catch { /* noop */ }
      break;
    case 'copy': {
      const val = getEditorValue();
      const sel = getEditorSelection();
      const selected = val.substring(sel.start, sel.end);
      if (selected) {
        await copyTextWithFallback(selected);
      } else {
        try { document.execCommand('copy'); } catch { /* noop */ }
      }
      break;
    }
    case 'paste':
      try {
        if (navigator.clipboard && navigator.clipboard.readText) {
          const text = await navigator.clipboard.readText();
          if (text) {
            const handled = handleEditorPaste({
              clipboardData: { getData: () => text },
              preventDefault() {},
            });
            if (!handled) {
              if (cmEditor) {
                cmEditor.focus();
                cmEditor.replaceSelection(text);
              } else {
                const ta = document.getElementById('editorTextarea');
                if (ta) insertTextPreservingUndo(ta, text);
              }
              syncEditorStateAfterChange();
            }
          }
        } else {
          document.execCommand('paste');
        }
      } catch {
        showToast('Use Ctrl+V para colar conteúdo da área de transferência.');
      }
      break;
    case 'paste-cbds': {
      try {
        const clipText = await readClipboardTextWithFallback();
        if (!clipText) {
          showToast('Área de transferência vazia ou inacessível. Cole o texto CBDS no modal.');
          openCbdsModal('');
          break;
        }
        const value = getEditorValue();
        const sel = getEditorSelection();
        if (typeof isInsideFencedCodeBlock === 'function' && isInsideFencedCodeBlock(value, sel.start)) {
          showToast('Cursor dentro de bloco de código: conversão automática ignorada. Use o modal CBDS se desejar converter.');
          openCbdsModal(clipText);
          break;
        }
        const lineCount = clipText.split(/\r?\n/).length;
        if (clipText.length > CBDS_AUTO_PASTE_MAX_CHARS || lineCount > CBDS_AUTO_PASTE_MAX_LINES) {
          showToast('Conteúdo acima do limite automático. Pré-carregado no conversor CBDS.');
          openCbdsModal(clipText);
          break;
        }
        if (looksLikeCbdsSample(clipText)) {
          const cbdsRes = convertCbdsToMarkdownTable(clipText);
          if (cbdsRes.changed) {
            if (cmEditor) {
              cmEditor.focus();
              cmEditor.replaceSelection(cbdsRes.text);
            } else {
              const ta = document.getElementById('editorTextarea');
              if (ta) insertTextPreservingUndo(ta, cbdsRes.text);
            }
            syncEditorStateAfterChange();
            showToast('Tabela CBDS convertida para Markdown!');
            break;
          }
        }
        showToast('Conteúdo não reconhecido automaticamente como CBDS. Revise no conversor.');
        openCbdsModal(clipText);
      } catch (err) {
        console.error('Erro em paste-cbds:', err);
        logPluginEvent('ERROR', 'markdown-viewer.cbds', `Erro em paste-cbds: ${err && err.message ? err.message : err}`);
        showToast('Falha ao ler/converter conteúdo CBDS da área de transferência.');
        openCbdsModal('');
      }
      break;
    }
    case 'bold':
    case 'italic':
    case 'strike':
    case 'inline-code':
    case 'table':
      if (EDITOR_INSERT_SPECS[action]) applyEditorInsert(EDITOR_INSERT_SPECS[action]);
      break;
    case 'link':
      insertLinkAction();
      break;
    case 'sql-block':
      insertCodeBlock('sql');
      break;
    case 'format-table':
      handleFormatTableAtCursor();
      break;
    case 'find': {
      focusEditor();
      const target = document.querySelector('#codeMirrorHost .cm-content') || document.getElementById('editorTextarea');
      if (target && typeof KeyboardEvent === 'function') {
        target.dispatchEvent(new KeyboardEvent('keydown', { key: 'f', ctrlKey: true, bubbles: true, cancelable: true }));
      }
      break;
    }
    default:
      break;
  }
}

async function handlePreviewContextAction(action) {
  const captured = lastPreviewContextSel;
  dismissAllContextMenus();
  lastPreviewContextSel = null;

  switch (action) {
    case 'copy': {
      const selText = (captured && captured.selectedText) || (window.getSelection ? window.getSelection().toString() : '');
      if (selText) {
        await copyTextWithFallback(selText);
        showToast('Texto copiado!');
      }
      break;
    }
    case 'jump-editor':
      jumpFromPreviewToEditor(captured);
      break;
    case 'bold':
    case 'italic':
    case 'strike':
    case 'inline-code':
    case 'link':
      applyFormatFromPreviewSelection(action, captured);
      break;
    default:
      break;
  }
}

function handleContextMenuAction(action) {
  const targetId = contextMenuTabId || activeTabId;
  dismissTabContextMenu();

  if (!targetId) return;

  switch (action) {
    case 'close':
      handleCloseTab(targetId);
      break;
    case 'close-others':
      closeOtherTabs(targetId);
      break;
    case 'close-right':
      closeTabsToRight(targetId);
      break;
    case 'close-all':
      closeAllTabs();
      break;
    case 'save':
      activateTab(targetId);
      handleSaveFile();
      break;
    case 'save-as':
      activateTab(targetId);
      handleSaveFileAs();
      break;
  }
}

function closeOtherTabs(targetTabId) {
  const dirtyOthers = tabs.filter(t => t.id !== targetTabId && !isReadOnlyTab(t) && t.isDirty);
  if (dirtyOthers.length > 0) {
    if (!confirm(`Existem ${dirtyOthers.length} aba(s) com alterações não salvas. Deseja fechar mesmo assim?`)) {
      return;
    }
  }
  tabs = tabs.filter(t => t.id === targetTabId);
  activateTab(targetTabId);
}

function closeTabsToRight(targetTabId) {
  const targetIdx = tabs.findIndex(t => t.id === targetTabId);
  if (targetIdx === -1) return;

  const rightTabs = tabs.slice(targetIdx + 1);
  const dirtyRight = rightTabs.filter(t => !isReadOnlyTab(t) && t.isDirty);
  if (dirtyRight.length > 0) {
    if (!confirm(`Existem ${dirtyRight.length} aba(s) à direita com alterações não salvas. Deseja fechar mesmo assim?`)) {
      return;
    }
  }

  tabs = tabs.slice(0, targetIdx + 1);
  const activeStillExists = tabs.some(t => t.id === activeTabId);
  if (!activeStillExists) {
    activateTab(targetTabId);
  } else {
    renderTabs();
  }
}

function closeAllTabs() {
  const dirtyTabs = tabs.filter(t => !isReadOnlyTab(t) && t.isDirty);
  if (dirtyTabs.length > 0) {
    if (!confirm(`Existem ${dirtyTabs.length} aba(s) com alterações não salvas. Deseja fechar todas?`)) {
      return;
    }
  }
  tabs = [];
  createTab('sem-titulo-1.md', '', '', '', false, 0, true);
}

function handleCycleTab(direction) {
  if (tabs.length <= 1) return;
  const currentIdx = tabs.findIndex(t => t.id === activeTabId);
  let nextIdx = (currentIdx + direction) % tabs.length;
  if (nextIdx < 0) nextIdx = tabs.length - 1;
  activateTab(tabs[nextIdx].id);
}

function handleSelectTabByIndex(idx) {
  if (idx >= 0 && idx < tabs.length) {
    activateTab(tabs[idx].id);
  }
}

// ─────────────────────── Event Listeners & Editor ───────────────────────

function reportPasteError(flow, err, meta = {}) {
  const normFlow = flow === 'cbds' || flow === 'pipe-table' || flow === 'list' ? flow : 'paste';
  const errName = err && err.name ? String(err.name) : 'Error';
  const errMsg = err && err.message ? String(err.message) : String(err || '');
  const payload = {
    flow: normFlow,
    errorName: errName,
    errorMessage: errMsg,
    textLength: Number(meta.textLength) || 0,
    lineCount: Number(meta.lineCount) || 0,
    hasCrlf: Boolean(meta.hasCrlf),
    cursorFrom: Number(meta.cursorFrom) || 0,
    cursorTo: Number(meta.cursorTo) || 0,
    docLength: Number(meta.docLength) || 0,
  };
  logPluginEvent('ERROR', 'plugin::markdown-viewer::paste', JSON.stringify(payload));
  if (normFlow === 'cbds') {
    showToast(`Erro ao colar CBDS: ${errMsg}`, { label: 'Abrir CBDS', onClick: () => openCbdsModal() });
  } else if (normFlow === 'pipe-table') {
    showToast(`Erro ao converter tabela Markdown: ${errMsg}`);
  } else if (normFlow === 'list') {
    showToast(`Erro ao colar lista: ${errMsg}`);
  } else {
    showToast(`Erro ao processar colagem: ${errMsg}`);
  }
}

function handleEditorPaste(e) {
  let currentFlow = 'paste';
  let meta = {
    textLength: 0,
    lineCount: 0,
    hasCrlf: false,
    cursorFrom: 0,
    cursorTo: 0,
    docLength: 0,
  };
  try {
    if (e && e.__tbPasteHandled) return false;
    if (e) e.__tbPasteHandled = true;

    const pasted = e?.clipboardData?.getData('text/plain');
    if (!pasted) {
      if (console && console.warn) {
        console.warn('[MarkdownViewer] clipboardData text/plain vazio no evento paste.');
      }
      if (navigator?.clipboard?.readText) {
        const savedSel = getEditorSelection();
        navigator.clipboard.readText().then((clipText) => {
          const fbMeta = {
            textLength: clipText ? clipText.length : 0,
            lineCount: clipText ? clipText.split(/\r?\n/).length : 0,
            hasCrlf: Boolean(clipText && clipText.includes('\r')),
            cursorFrom: savedSel.start,
            cursorTo: savedSel.end,
            docLength: getEditorValue().length,
          };
          try {
            if (!clipText || !looksLikeCbdsSample(clipText)) return;
            const curVal = getEditorValue();
            fbMeta.docLength = curVal.length;
            const curLineIdx = curVal.substring(0, savedSel.start).split(/\r?\n/).length - 1;
            if (isInsideFencedCodeBlock(curVal.split(/\r?\n/), curLineIdx)) {
              showToast('Conversão automática CBDS ignorada: o cursor está dentro de um bloco de código.');
              return;
            }
            const lineCount = clipText.split(/\r?\n/).length;
            if (clipText.length > CBDS_AUTO_PASTE_MAX_CHARS || lineCount > CBDS_AUTO_PASTE_MAX_LINES) {
              const mb = (clipText.length / 1_000_000).toFixed(2);
              showToast(
                `Conteúdo CBDS muito grande para colagem automática (${mb} MB / ${lineCount} linhas). Use o botão CBDS para processar com barra de progresso.`,
                { label: 'Abrir CBDS', onClick: () => openCbdsModal() }
              );
              return;
            }
            const cbdsRes = convertCbdsToMarkdownTable(clipText);
            if (!cbdsRes.changed) return;

            // Se o texto bruto já foi colado antes da leitura assíncrona concluir, substitui o trecho colado
            const rawEnd = savedSel.start + clipText.length;
            const hasRawInserted = curVal.slice(savedSel.start, rawEnd) === clipText;
            const from = savedSel.start;
            const to = hasRawInserted ? rawEnd : savedSel.end;
            if (cmEditor) {
              cmEditor.focus();
              if (typeof cmEditor.replaceRange === 'function') {
                cmEditor.replaceRange(from, to, cbdsRes.text);
              } else {
                cmEditor.setSelection(from, to);
                cmEditor.replaceSelection(cbdsRes.text);
              }
            } else {
              const ta = document.getElementById('editorTextarea');
              if (ta) {
                ta.setSelectionRange(from, to);
                insertTextPreservingUndo(ta, cbdsRes.text);
              }
            }
            syncEditorStateAfterChange();
            const label =
              cbdsRes.blockCount > 1
                ? `${cbdsRes.blockCount} tabelas CBDS convertidas para Markdown!`
                : 'Tabela CBDS convertida para Markdown!';
            showToast(label);
          } catch (fbErr) {
            reportPasteError('cbds', fbErr, fbMeta);
          }
        }).catch((readErr) => {
          if (console && console.warn) {
            console.warn('[MarkdownViewer] Falha no fallback navigator.clipboard.readText():', readErr);
          }
        });
      }
      return false;
    }

    const value = getEditorValue();
    const sel = getEditorSelection();
    meta = {
      textLength: pasted.length,
      lineCount: pasted.split(/\r?\n/).length,
      hasCrlf: pasted.includes('\r'),
      cursorFrom: sel.start,
      cursorTo: sel.end,
      docLength: value.length,
    };
    const beforeCursor = value.substring(0, sel.start);
    const currentLineIdx = beforeCursor.split(/\r?\n/).length - 1;
    const isCbds = looksLikeCbdsSample(pasted);

    if (isInsideFencedCodeBlock(value.split(/\r?\n/), currentLineIdx)) {
      if (isCbds) {
        showToast('Conversão automática CBDS ignorada: o cursor está dentro de um bloco de código.');
      }
      return false;
    }

    if (isCbds) {
      currentFlow = 'cbds';
      const pastedLineCount = pasted.split(/\r?\n/).length;
      if (pasted.length > CBDS_AUTO_PASTE_MAX_CHARS || pastedLineCount > CBDS_AUTO_PASTE_MAX_LINES) {
        e.preventDefault();
        const mb = (pasted.length / 1_000_000).toFixed(2);
        showToast(
          `Conteúdo CBDS muito grande para colagem automática (${mb} MB / ${pastedLineCount} linhas). Use o botão CBDS para processar com barra de progresso.`,
          { label: 'Abrir CBDS', onClick: () => openCbdsModal() }
        );
        return true;
      }

      const cbdsRes = convertCbdsToMarkdownTable(pasted);
      if (cbdsRes.changed) {
        e.preventDefault();
        const savedSel = { start: sel.start, end: sel.end };
        const savedMeta = { ...meta };
        setTimeout(() => {
          try {
            if (cmEditor) {
              cmEditor.focus();
              if (typeof cmEditor.replaceRange === 'function') {
                cmEditor.replaceRange(savedSel.start, savedSel.end, cbdsRes.text);
              } else {
                cmEditor.replaceSelection(cbdsRes.text);
              }
            } else {
              const textarea = document.getElementById('editorTextarea');
              if (textarea) {
                if (typeof textarea.setSelectionRange === 'function') {
                  textarea.setSelectionRange(savedSel.start, savedSel.end);
                }
                insertTextPreservingUndo(textarea, cbdsRes.text);
              }
            }
            syncEditorStateAfterChange();
            const label =
              cbdsRes.blockCount > 1
                ? `${cbdsRes.blockCount} tabelas CBDS convertidas para Markdown!`
                : 'Tabela CBDS convertida para Markdown!';
            showToast(label);
          } catch (innerErr) {
            reportPasteError('cbds', innerErr, savedMeta);
          }
        }, 0);
        return true;
      }
    }

    currentFlow = 'pipe-table';
    const { changed, text } = fixPipeDelimitedTable(pasted);
    if (changed) {
      e.preventDefault();
      if (cmEditor) {
        cmEditor.replaceSelection(text);
      } else {
        const textarea = document.getElementById('editorTextarea');
        if (textarea) insertTextPreservingUndo(textarea, text);
      }
      syncEditorStateAfterChange();
      showToast('Tabela Markdown corrigida automaticamente!');
      return true;
    }

    if (window.EditorLists) {
      currentFlow = 'list';
      const listRes = window.EditorLists.handleListPaste(value, sel.start, sel.end, pasted);
      if (listRes.handled) {
        e.preventDefault();
        if (cmEditor) {
          cmEditor.applyFullUpdate(listRes.text, listRes.selectionStart, listRes.selectionEnd);
        } else {
          const textarea = document.getElementById('editorTextarea');
          if (textarea) applyEditorTextUpdate(textarea, listRes.text, listRes.selectionStart, listRes.selectionEnd);
        }
        syncEditorStateAfterChange();
        return true;
      }
    }
    return false;
  } catch (err) {
    reportPasteError(currentFlow, err, meta);
    return false;
  }
}

function handleEditorKeyDown(e) {
  const keyLow = (e.key || '').toLowerCase();
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && keyLow === 'k') {
    e.preventDefault();
    insertCodeBlock('');
    return true;
  }
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey) {
    if (keyLow === 'b') {
      e.preventDefault();
      applyEditorInsert(EDITOR_INSERT_SPECS.bold);
      return true;
    }
    if (keyLow === 'i') {
      e.preventDefault();
      applyEditorInsert(EDITOR_INSERT_SPECS.italic);
      return true;
    }
  }

  const value = getEditorValue();
  const sel = getEditorSelection();

  if (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && window.EditorLists) {
    const res = window.EditorLists.handleListEnter(value, sel.start, sel.end);
    if (res.handled) {
      e.preventDefault();
      if (cmEditor) {
        cmEditor.applyFullUpdate(res.text, res.selectionStart, res.selectionEnd);
      } else {
        const textarea = document.getElementById('editorTextarea');
        if (textarea) applyEditorTextUpdate(textarea, res.text, res.selectionStart, res.selectionEnd);
      }
      syncEditorStateAfterChange();
      return true;
    }
  }

  if ((e.key === 'Backspace' || e.key === 'Delete') && window.EditorLists) {
    const beforeLines = value.split('\n');
    const beforeLineIdx = value.slice(0, sel.start).split('\n').length - 1;
    const wasList = Boolean(window.EditorLists.parseListLine(beforeLines[beforeLineIdx] || '')) ||
      (beforeLineIdx > 0 && Boolean(window.EditorLists.parseListLine(beforeLines[beforeLineIdx - 1] || '')));
    if (wasList) {
      setTimeout(() => {
        const curVal = getEditorValue();
        const curPos = getEditorSelection().start;
        const curLineIdx = curVal.slice(0, curPos).split('\n').length - 1;
        const renum = window.EditorLists.renumberOrderedLists(curVal, curLineIdx);
        if (renum.changed) {
          if (cmEditor) {
            cmEditor.applyFullUpdate(renum.text, curPos, curPos);
          } else {
            const textarea = document.getElementById('editorTextarea');
            if (textarea) applyEditorTextUpdate(textarea, renum.text, curPos, curPos);
          }
          syncEditorStateAfterChange();
        }
      }, 0);
    }
  }

  if (e.key === 'Tab') {
    e.preventDefault();
    if (window.EditorLists) {
      const res = window.EditorLists.handleListTab(value, sel.start, sel.end, e.shiftKey);
      if (res.handled) {
        if (cmEditor) {
          cmEditor.applyFullUpdate(res.text, res.selectionStart, res.selectionEnd);
        } else {
          const textarea = document.getElementById('editorTextarea');
          if (textarea) applyEditorTextUpdate(textarea, res.text, res.selectionStart, res.selectionEnd);
        }
        syncEditorStateAfterChange();
        return true;
      }
    }

    const start = sel.start;
    const end = sel.end;
    if (e.shiftKey) {
      const lineStart = value.lastIndexOf('\n', start - 1) + 1;
      if (value.substring(lineStart, lineStart + 2) === '  ') {
        const nextVal = value.substring(0, lineStart) + value.substring(lineStart + 2);
        const ns = Math.max(lineStart, start - 2);
        const ne = Math.max(lineStart, end - 2);
        if (cmEditor) cmEditor.applyFullUpdate(nextVal, ns, ne);
        else {
          const textarea = document.getElementById('editorTextarea');
          if (textarea) { textarea.value = nextVal; textarea.setSelectionRange(ns, ne); }
        }
      } else if (value.charAt(lineStart) === ' ' || value.charAt(lineStart) === '\t') {
        const nextVal = value.substring(0, lineStart) + value.substring(lineStart + 1);
        const ns = Math.max(lineStart, start - 1);
        const ne = Math.max(lineStart, end - 1);
        if (cmEditor) cmEditor.applyFullUpdate(nextVal, ns, ne);
        else {
          const textarea = document.getElementById('editorTextarea');
          if (textarea) { textarea.value = nextVal; textarea.setSelectionRange(ns, ne); }
        }
      }
    } else {
      const nextVal = value.substring(0, start) + '  ' + value.substring(end);
      if (cmEditor) cmEditor.applyFullUpdate(nextVal, start + 2, start + 2);
      else {
        const textarea = document.getElementById('editorTextarea');
        if (textarea) { textarea.value = nextVal; textarea.setSelectionRange(start + 2, start + 2); }
      }
    }
    syncEditorStateAfterChange();
    return true;
  }
  return false;
}

function setupEventListeners() {
  const textarea = document.getElementById('editorTextarea');
  if (textarea && !cmEditor) {
    textarea.addEventListener('input', syncEditorStateAfterChange);
    textarea.addEventListener('scroll', syncScroll);
    textarea.addEventListener('paste', handleEditorPaste);
    textarea.addEventListener('keydown', handleEditorKeyDown);
  }

  setupEditorToolbar();

  const previewContent = document.getElementById('previewContent');
  if (previewContent) {
    previewContent.addEventListener('click', (e) => {
      const copyBtn = e.target.closest('.tb-btn-copy-code, .btn-copy-code');
      if (copyBtn) {
        e.preventDefault();
        copyCode(copyBtn);
      }
    });
    previewContent.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      openPreviewContextMenu(e.clientX, e.clientY);
    });
    previewContent.addEventListener('mouseup', () => {
      setTimeout(updateReaderSelectionToolbar, 0);
    });
    previewContent.addEventListener('keyup', () => {
      setTimeout(updateReaderSelectionToolbar, 0);
    });
    previewContent.addEventListener('change', (e) => {
      const target = e.target;
      if (!target || target.tagName !== 'INPUT' || target.type !== 'checkbox') return;
      if (!target.classList.contains('tb-checkbox') && !target.classList.contains('tb-task-checkbox')) return;
      const idxRaw = target.getAttribute('data-task-index');
      const taskIndex = parseInt(idxRaw, 10);
      if (!Number.isInteger(taskIndex) || taskIndex < 0) return;

      const currentMd = getEditorValue();
      const res = toggleTaskCheckboxInMarkdown(currentMd, taskIndex, Boolean(target.checked));
      if (!res.changed) return;

      if (cmEditor && typeof cmEditor.replaceRange === 'function') {
        cmEditor.replaceRange(res.from, res.to, res.nextChar);
      } else {
        const ta = document.getElementById('editorTextarea');
        if (ta) {
          const prevStart = ta.selectionStart;
          const prevEnd = ta.selectionEnd;
          ta.setSelectionRange(res.from, res.to);
          insertTextPreservingUndo(ta, res.nextChar);
          ta.setSelectionRange(prevStart, prevEnd);
        }
      }
      syncEditorStateAfterChange();
    });
  }

  const themeSelectEl = document.getElementById('editorThemeSelect');
  if (themeSelectEl) {
    themeSelectEl.addEventListener('focus', () => refreshEditorThemeSelect());
    themeSelectEl.addEventListener('mousedown', () => refreshEditorThemeSelect());
  }

  const cmHost = document.getElementById('codeMirrorHost');
  if (cmHost) {
    cmHost.addEventListener('paste', handleEditorPaste, { capture: true });
    cmHost.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      openEditorContextMenu(e.clientX, e.clientY);
    });
  }
  if (textarea) {
    textarea.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      openEditorContextMenu(e.clientX, e.clientY);
    });
  }

  const readerToolbar = document.getElementById('readerSelectionToolbar');
  if (readerToolbar) {
    readerToolbar.addEventListener('mousedown', (e) => {
      e.preventDefault();
    });
    readerToolbar.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-reader-format]');
      if (!btn) return;
      const action = btn.getAttribute('data-reader-format');
      if (action === 'jump-editor') {
        jumpFromPreviewToEditor(lastReaderSelectionCtx);
      } else {
        applyFormatFromPreviewSelection(action, lastReaderSelectionCtx);
      }
    });
  }

  const previewPaneEl = document.getElementById('previewPane');
  if (previewPaneEl) {
    previewPaneEl.addEventListener('scroll', () => {
      hideReaderSelectionToolbar();
    }, { passive: true });
  }

  // Duplo clique na barra de abas cria uma nova aba (estilo VS Code / navegadores)
  const tabBarContainer = document.getElementById('tabBarContainer');
  if (tabBarContainer) {
    tabBarContainer.addEventListener('dblclick', (e) => {
      // Não cria aba se clicou sobre uma aba existente ou sobre um botão de controle
      if (!e.target.closest('.tab-item') && !e.target.closest('button')) {
        handleNewTab();
      }
    });
  }

  // Persistir sessão ao fechar a janela (Hot Exit)
  window.addEventListener('beforeunload', () => {
    persistCurrentSession();
  });

  // Fechar menus de contexto e barra do leitor ao clicar fora
  window.addEventListener('click', (e) => {
    if (!e.target.closest('#tabContextMenu') && !e.target.closest('#editorContextMenu') && !e.target.closest('#previewContextMenu')) {
      dismissAllContextMenus();
    }
    if (!e.target.closest('#readerSelectionToolbar') && !e.target.closest('#previewContent')) {
      hideReaderSelectionToolbar();
    }
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      dismissAllContextMenus();
      hideReaderSelectionToolbar();
      closeInsertLinkModal();
      closeShortcutsModal();
    } else if (e.key === 'F1') {
      e.preventDefault();
      openShortcutsModal();
    } else if (e.key === 'F2') {
      const target = e.target;
      const isEditable = Boolean(
        target && (
          target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable ||
          (target.closest && target.closest('.cm-editor'))
        )
      );
      const hasOpenModal = Boolean(document.querySelector('.modal-overlay[style*="flex"]'));
      if (!isEditable && !hasOpenModal) {
        e.preventDefault();
        handleExplorerF2Rename();
      }
    }
  });

  // Drag & Drop (externo do SO — ignora drag interno do Explorador)
  window.addEventListener('dragover', (e) => {
    if (isExplorerInternalDragEvent(e)) return;
    e.preventDefault();
    document.body.classList.add('drag-over');
  });

  window.addEventListener('dragleave', (e) => {
    if (isExplorerInternalDragEvent(e)) return;
    e.preventDefault();
    document.body.classList.remove('drag-over');
  });

  window.addEventListener('drop', async (e) => {
    if (isExplorerInternalDragEvent(e)) return;
    e.preventDefault();
    document.body.classList.remove('drag-over');

    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        if (file.path && isPreviewFilename(file.path || file.name) && window.pywebview && window.pywebview.api && window.pywebview.api.read_preview_file) {
          const res = await window.pywebview.api.read_preview_file(file.path);
          if (res && res.success) {
            await openOrFocusPreviewFile(res);
          } else if (res && res.error) {
            showToast(res.error);
          }
          continue;
        }
        if (isPreviewFilename(file.name)) {
          showToast('Use o botão Abrir ou o Explorador para pré-visualizar este arquivo.');
          continue;
        }
        const text = await file.text();
        openOrFocusFile(file.name, file.path || '', text, Date.now());
      }
    }
  });

  // Atalhos de teclado
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey) {
      const key = e.key.toLowerCase();

      if (key === 't' || key === 'n') {
        e.preventDefault();
        handleNewTab();
      } else if (key === 'w') {
        e.preventDefault();
        if (activeTabId) handleCloseTab(activeTabId);
      } else if (e.key === 'Tab') {
        e.preventDefault();
        handleCycleTab(e.shiftKey ? -1 : 1);
      } else if (key === 'o') {
        e.preventDefault();
        handleOpenFile();
      } else if (key === 's') {
        e.preventDefault();
        if (e.shiftKey) {
          handleSaveAllFiles();
        } else {
          handleSaveFile();
        }
      } else if (key === 'k' && !e.shiftKey) {
        e.preventDefault();
        openInsertLinkModal();
      } else if (e.key === '/' && !e.shiftKey) {
        e.preventDefault();
        openShortcutsModal();
      } else if (/^[1-9]$/.test(e.key)) {
        e.preventDefault();
        const tabIdx = parseInt(e.key, 10) - 1;
        handleSelectTabByIndex(tabIdx);
      }
    }
  });
}

function buildPreviewLineMap(previewEl, rawMarkdown) {
  if (!previewEl || !rawMarkdown) return [];
  const lines = String(rawMarkdown).split(/\r?\n/);
  const anchors = [];
  let inFence = false;
  let fenceChar = null;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);
    if (fenceMatch) {
      const ch = fenceMatch[1][0];
      if (!inFence) {
        inFence = true;
        fenceChar = ch;
        anchors.push({ lineIndex: i, type: 'code' });
      } else if (ch === fenceChar && /^\s*(`{3,}|~{3,})\s*$/.test(line)) {
        inFence = false;
        fenceChar = null;
      }
      continue;
    }
    if (inFence) continue;
    if (/^(#{1,6})\s+/.test(line)) {
      anchors.push({ lineIndex: i, type: 'heading' });
    } else if (/^\[#{5,}\s+/.test(line)) {
      anchors.push({ lineIndex: i, type: 'section', raw: line.trim() });
    } else if (GFM_TABLE_SEP_LINE_RE.test(line) && i > 0) {
      anchors.push({ lineIndex: i - 1, type: 'table' });
    }
  }

  const domAnchors = [];
  const headings = Array.from(previewEl.querySelectorAll('h1, h2, h3, h4, h5, h6'));
  const tables = Array.from(previewEl.querySelectorAll('table'));
  const pres = Array.from(previewEl.querySelectorAll('pre'));
  let hIdx = 0;
  let tIdx = 0;
  let pIdx = 0;

  for (const a of anchors) {
    let el = null;
    if (a.type === 'heading' && hIdx < headings.length) el = headings[hIdx++];
    else if (a.type === 'table' && tIdx < tables.length) el = tables[tIdx++];
    else if (a.type === 'code' && pIdx < pres.length) el = pres[pIdx++];
    else if (a.type === 'section') {
      const candidates = previewEl.querySelectorAll('p, div, li');
      for (const node of candidates) {
        if ((node.textContent || '').includes(a.raw)) {
          el = node;
          break;
        }
      }
    }
    if (el && typeof el.offsetTop === 'number') {
      domAnchors.push({ lineIndex: a.lineIndex, offsetTop: el.offsetTop });
    }
  }
  return domAnchors.sort((x, y) => x.lineIndex - y.lineIndex);
}

function syncScroll() {
  if (globalState.viewMode !== 'split' || isSyncingScroll) return;
  const preview = document.getElementById('previewPane');
  if (!preview) return;

  isSyncingScroll = true;
  try {
    if (cmEditor && typeof cmEditor.getTopVisibleLine === 'function') {
      const previewContent = document.getElementById('previewContent');
      const activeTab = getActiveTab();
      const raw = activeTab ? activeTab.content : '';
      const anchors = buildPreviewLineMap(previewContent, raw);
      if (anchors.length >= 2) {
        const topLine = cmEditor.getTopVisibleLine();
        const totalLines = Math.max(1, raw.split(/\r?\n/).length - 1);
        const maxScroll = Math.max(0, preview.scrollHeight - preview.clientHeight);
        let targetScroll = null;

        if (topLine <= anchors[0].lineIndex) {
          const frac = anchors[0].lineIndex > 0 ? topLine / anchors[0].lineIndex : 0;
          targetScroll = frac * anchors[0].offsetTop;
        } else if (topLine >= anchors[anchors.length - 1].lineIndex) {
          const last = anchors[anchors.length - 1];
          const remain = Math.max(1, totalLines - last.lineIndex);
          const frac = Math.min(1, (topLine - last.lineIndex) / remain);
          targetScroll = last.offsetTop + frac * Math.max(0, maxScroll - last.offsetTop);
        } else {
          for (let i = 0; i < anchors.length - 1; i++) {
            const a = anchors[i];
            const b = anchors[i + 1];
            if (topLine >= a.lineIndex && topLine <= b.lineIndex) {
              const span = Math.max(1, b.lineIndex - a.lineIndex);
              const frac = (topLine - a.lineIndex) / span;
              targetScroll = a.offsetTop + frac * (b.offsetTop - a.offsetTop);
              break;
            }
          }
        }
        if (targetScroll !== null) {
          preview.scrollTop = Math.max(0, Math.min(maxScroll, targetScroll));
          return;
        }
      }
    }

    const metrics = getEditorScrollMetrics();
    const pct = metrics.scrollTop / (metrics.scrollHeight - metrics.clientHeight || 1);
    preview.scrollTop = pct * (preview.scrollHeight - preview.clientHeight);
  } finally {
    setTimeout(() => {
      isSyncingScroll = false;
    }, 0);
  }
}

function updateCursorStatus(info) {
  if (info && typeof info === 'object') {
    currentCursorStatus = {
      line: info.line || 1,
      col: info.col || 1,
      selectedLength: info.selectedLength || 0,
      cursorCount: info.cursorCount || 1,
    };
  }
  const el = document.getElementById('statCursor');
  if (!el) return;
  if (globalState.viewMode === 'reader') {
    el.textContent = '—';
    return;
  }
  const { line, col, selectedLength, cursorCount } = currentCursorStatus;
  if (cursorCount > 1) {
    el.textContent = selectedLength > 0
      ? `${cursorCount} cursores (${selectedLength} selec.)`
      : `${cursorCount} cursores`;
    return;
  }
  el.textContent = selectedLength > 0
    ? `Ln ${line}, Col ${col} (${selectedLength} selec.)`
    : `Ln ${line}, Col ${col}`;
}

const BRACKET_SECTION_REGEX = /^\[#{5,}\s+(.+?)\s*#*\s*\]\s*$/;
const BRACKET_SECTION_OPEN_REGEX = /^\[#{5,}\s+(.+?)\s*$/;

function extractBracketSections(content) {
  const lines = String(content || '').split(/\r?\n/);
  const items = [];
  let inFence = false;
  let fenceChar = null;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);
    if (fenceMatch) {
      const ch = fenceMatch[1][0];
      if (!inFence) {
        inFence = true;
        fenceChar = ch;
      } else if (ch === fenceChar && /^\s*(`{3,}|~{3,})\s*$/.test(line)) {
        inFence = false;
        fenceChar = null;
      }
      continue;
    }
    if (inFence) continue;

    const match = line.match(BRACKET_SECTION_REGEX) || line.match(BRACKET_SECTION_OPEN_REGEX);
    if (match) {
      const cleanTitle = match[1].replace(/\s*#+\s*$/, '').trim();
      if (cleanTitle) {
        items.push({
          id: `section-line-${i}`,
          text: cleanTitle,
          rawLine: line.trim(),
          lineIndex: i,
          level: 1,
          isBracketSection: true,
        });
      }
    }
  }
  return items;
}

function mergeTocWithBracketSections(content, baseToc) {
  const sections = extractBracketSections(content);
  const stdItems = Array.isArray(baseToc) ? baseToc.map((item) => ({ ...item })) : [];
  if (sections.length === 0) return stdItems;

  // Mapeia lineIndex de headings ATX (#–######) em ordem, ignorando blocos cercados
  const lines = String(content || '').split(/\r?\n/);
  const atxLines = [];
  let inFence = false;
  let fenceChar = null;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);
    if (fenceMatch) {
      const ch = fenceMatch[1][0];
      if (!inFence) {
        inFence = true;
        fenceChar = ch;
      } else if (ch === fenceChar && /^\s*(`{3,}|~{3,})\s*$/.test(line)) {
        inFence = false;
        fenceChar = null;
      }
      continue;
    }
    if (inFence) continue;
    const m = line.match(/^(#{1,6})\s+(.+)$/);
    if (m) {
      atxLines.push({ lineIndex: i, level: m[1].length, text: m[2].trim() });
    }
  }

  let cursor = 0;
  stdItems.forEach((item) => {
    const foundIdx = atxLines.findIndex(
      (h, idx) => idx >= cursor && h.level === item.level
    );
    if (foundIdx !== -1) {
      item.lineIndex = atxLines[foundIdx].lineIndex;
      cursor = foundIdx + 1;
    } else {
      item.lineIndex = Number.MAX_SAFE_INTEGER;
    }
  });

  return [...stdItems, ...sections].sort((a, b) => a.lineIndex - b.lineIndex);
}

function renderDocument() {
  const preview = document.getElementById('previewContent');
  if (!preview) return;

  const activeTab = getActiveTab();
  const content = activeTab ? activeTab.content : '';

  const parseFn = (window.ToolboxMarkdown && window.ToolboxMarkdown.parseMarkdown) || window.parseMarkdown;
  const { html, toc: rawToc } = parseFn(content, { highlight: true });
  const toc = mergeTocWithBracketSections(content, rawToc);
  if (activeTab) activeTab.lastToc = toc;
  preview.innerHTML = html;
  enableInteractiveCheckboxes(preview);
  decorateSemanticCallouts(preview);
  resolvePreviewImages(preview, activeTab ? activeTab.filePath : '');

  renderTOC(toc);
  updateStats();
  if (window.renderIcons) window.renderIcons();
}

const TASK_CHECKBOX_LINE_RE = /^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\]\s*)/;

/**
 * Alterna o estado do checkbox na taskIndex-ésima tarefa do Markdown bruto,
 * ignorando blocos de código cercados (``` / ~~~).
 */
function toggleTaskCheckboxInMarkdown(markdown, taskIndex, checked) {
  const md = String(markdown ?? '');
  const targetIdx = Number(taskIndex);
  if (!Number.isInteger(targetIdx) || targetIdx < 0) {
    return { changed: false, from: -1, to: -1, nextChar: '', text: md };
  }

  const lineRe = /[^\n]*(\n|$)/g;
  let offset = 0;
  let currentTask = 0;
  let inFence = false;
  let fenceChar = null;
  let fenceLen = 0;
  let m;

  while ((m = lineRe.exec(md)) !== null) {
    const rawLine = m[0];
    if (!rawLine && m.index >= md.length) break;
    const lineNoNl = rawLine.replace(/\r?\n$/, '');
    const fenceMatch = lineNoNl.match(/^\s*(`{3,}|~{3,})/);

    if (!inFence) {
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
      } else {
        const taskMatch = lineNoNl.match(TASK_CHECKBOX_LINE_RE);
        if (taskMatch) {
          if (currentTask === targetIdx) {
            const from = offset + taskMatch[1].length;
            const to = from + 1;
            const curChar = taskMatch[2];
            const nextChar = checked ? 'x' : ' ';
            if (curChar.toLowerCase() === nextChar) {
              return { changed: false, from, to, nextChar, text: md };
            }
            const text = md.slice(0, from) + nextChar + md.slice(to);
            return { changed: true, from, to, nextChar, text };
          }
          currentTask += 1;
        }
      }
    } else if (fenceMatch && fenceMatch[1][0] === fenceChar && fenceMatch[1].length >= fenceLen && /^\s*(`{3,}|~{3,})\s*$/.test(lineNoNl)) {
      inFence = false;
      fenceChar = null;
      fenceLen = 0;
    }

    offset += rawLine.length;
    if (m.index === lineRe.lastIndex) lineRe.lastIndex++;
  }

  return { changed: false, from: -1, to: -1, nextChar: '', text: md };
}

function enableInteractiveCheckboxes(container) {
  if (!container || typeof container.querySelectorAll !== 'function') return;
  const boxes = container.querySelectorAll('input.tb-checkbox, input.tb-task-checkbox');
  boxes.forEach((box, idx) => {
    box.removeAttribute('disabled');
    box.disabled = false;
    box.setAttribute('data-task-index', String(idx));
    if (box.style) box.style.cursor = 'pointer';
  });
}

function decorateSemanticCallouts(container) {
  if (!container || typeof container.querySelectorAll !== 'function') return;
  const quotes = container.querySelectorAll('blockquote');
  quotes.forEach((bq) => {
    const raw = (bq.textContent || '').trimStart();
    if (/^(?:erro|error|perigo|danger|caution)\s*:/i.test(raw)) {
      bq.classList.add('tb-callout', 'tb-callout-error');
    } else if (/^(?:atenção|atencao|aviso|warning)\s*:/i.test(raw)) {
      bq.classList.add('tb-callout', 'tb-callout-warning');
    } else if (/^(?:sucesso|success)\s*:/i.test(raw)) {
      bq.classList.add('tb-callout', 'tb-callout-success');
    }
  });
}

function renderTOC(toc) {
  const tocList = document.getElementById('tocList');
  if (!tocList) return;

  if (!toc || toc.length === 0) {
    tocList.innerHTML = '<div class="toc-empty">Nenhum cabeçalho detectado.</div>';
    return;
  }

  tocList.innerHTML = toc.map(item => `
    <a href="#${item.id}" class="toc-item toc-level-${item.level}${item.isBracketSection ? ' toc-item-section' : ''}" onclick="scrollToHeading(event, '${item.id}')">
      ${escapeHtml(item.text)}
    </a>
  `).join('');
}

function scrollToHeading(e, id) {
  if (e) e.preventDefault();

  const activeTab = getActiveTab();
  const headingItem = activeTab ? (activeTab.lastToc || []).find(h => h.id === id) : null;

  if (globalState.viewMode === 'reader' || globalState.viewMode === 'split') {
    const pane = document.getElementById('previewPane');
    let el = document.getElementById(id);
    if (!el && headingItem && headingItem.isBracketSection && pane) {
      const previewContent = document.getElementById('previewContent');
      if (previewContent) {
        const candidates = previewContent.querySelectorAll('p, div, h1, h2, h3, h4, h5, h6, li');
        for (const node of candidates) {
          if ((node.textContent || '').includes(headingItem.rawLine)) {
            el = node;
            break;
          }
        }
      }
    }
    if (el && pane) {
      if (typeof el.scrollIntoView === 'function' && headingItem && headingItem.isBracketSection) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      } else {
        pane.scrollTo({
          top: el.offsetTop - 20,
          behavior: 'smooth'
        });
      }
    }
  }

  if (globalState.viewMode === 'editor' || globalState.viewMode === 'split') {
    if (activeTab) {
      const content = getEditorValue();
      const lines = content.split(/\r?\n/);
      let targetLineIndex = -1;

      if (headingItem && typeof headingItem.lineIndex === 'number' && headingItem.lineIndex < lines.length) {
        targetLineIndex = headingItem.lineIndex;
      } else {
        const targetText = headingItem ? headingItem.text.trim().toLowerCase() : '';
        for (let i = 0; i < lines.length; i++) {
          const headingMatch = lines[i].match(/^(#{1,6})\s+(.+)$/);
          if (headingMatch) {
            const matchText = headingMatch[2].trim();
            if (headingItem && matchText === headingItem.text) {
              targetLineIndex = i;
              break;
            }
            if (targetText && matchText.toLowerCase() === targetText) {
              targetLineIndex = i;
              break;
            }
          }
        }
      }

      if (targetLineIndex !== -1) {
        if (cmEditor) {
          cmEditor.scrollToLine(targetLineIndex);
        } else {
          const textarea = document.getElementById('editorTextarea');
          if (textarea) {
            let charPos = 0;
            for (let i = 0; i < targetLineIndex; i++) charPos += lines[i].length + 1;
            textarea.focus();
            const lineLen = lines[targetLineIndex] ? lines[targetLineIndex].length : 0;
            textarea.setSelectionRange(charPos, charPos + lineLen);
            const totalLines = lines.length || 1;
            const targetScrollTop = (targetLineIndex / totalLines) * (textarea.scrollHeight - textarea.clientHeight);
            textarea.scrollTo({ top: targetScrollTop, behavior: 'smooth' });
          }
        }
      }
    }
  }
}

function updateStats() {
  const activeTab = getActiveTab();
  const linesEl = document.getElementById('statLines');
  const wordsEl = document.getElementById('statWords');
  const charsEl = document.getElementById('statChars');
  if (activeTab && isReadOnlyTab(activeTab)) {
    const labelMap = { image: 'Imagem', pdf: 'PDF', spreadsheet: 'Planilha', document: 'Documento' };
    if (linesEl) linesEl.textContent = 'Somente leitura';
    if (wordsEl) wordsEl.textContent = labelMap[activeTab.fileType] || 'Pré-visualização';
    if (charsEl) charsEl.textContent = activeTab.previewSize ? formatPreviewBytes(activeTab.previewSize) : '';
    return;
  }
  const text = activeTab ? activeTab.content : '';
  const lines = text.split(/\r?\n/).length;
  const words = (text.match(/\b\w+\b/g) || []).length;
  const chars = text.length;

  if (linesEl) linesEl.textContent = `${lines} linhas`;
  if (wordsEl) wordsEl.textContent = `${words} palavras`;
  if (charsEl) charsEl.textContent = `${chars} caracteres`;
}

function updateTitle() {
  const el = document.getElementById('docTitle');
  const activeTab = getActiveTab();
  const displayName = activeTab ? getTabDisplayName(activeTab) : 'sem-titulo.md';
  const mod = (activeTab && !isReadOnlyTab(activeTab) && activeTab.isDirty) ? ' •' : '';
  
  if (el) {
    el.textContent = `${displayName}${mod}`;
    el.title = (activeTab && activeTab.filePath) ? activeTab.filePath : displayName;
  }

  const versionSuffix = appVersion ? ` ${appVersion}` : '';
  const fullTitle = `${displayName}${mod} — Visualizador de Markdown${versionSuffix}`;
  document.title = fullTitle;

  if (window.pywebview && window.pywebview.api && window.pywebview.api.set_window_title) {
    try {
      window.pywebview.api.set_window_title(fullTitle);
    } catch (e) {
      // Ignora falhas se a janela já estiver fechando
    }
  }
}

function updateViewMode(mode) {
  dismissAllContextMenus();
  hideReaderSelectionToolbar();
  const activeTab = getActiveTab();
  if (activeTab && isReadOnlyTab(activeTab)) {
    applyReadOnlyUiState(true);
    return;
  }
  globalState.viewMode = mode;
  const main = document.getElementById('mainLayout');
  const btnReader = document.getElementById('btnModeReader');
  const btnSplit = document.getElementById('btnModeSplit');
  const btnEditor = document.getElementById('btnModeEditor');

  [btnReader, btnSplit, btnEditor].forEach(b => b && b.classList.remove('active'));
  main.classList.remove('layout-reader', 'layout-split', 'layout-editor', 'layout-media-preview', 'no-sidebar');

  if (mode === 'reader') {
    main.classList.add('layout-reader');
    if (btnReader) btnReader.classList.add('active');
  } else if (mode === 'editor') {
    main.classList.add('layout-editor');
    if (btnEditor) btnEditor.classList.add('active');
  } else {
    main.classList.add('layout-split');
    if (btnSplit) btnSplit.classList.add('active');
  }
  updateCursorStatus(cmEditor && cmEditor.getCursorStatus ? cmEditor.getCursorStatus() : null);
}

function toggleTocCollapse() {
  globalState.isTocCollapsed = !globalState.isTocCollapsed;
  const layout = document.getElementById('mainLayout');
  const iconToggle = document.getElementById('tocIconToggle');

  if (globalState.isTocCollapsed) {
    layout.classList.add('toc-collapsed');
    if (iconToggle) iconToggle.setAttribute('data-icon', 'chevron-right');
  } else {
    layout.classList.remove('toc-collapsed');
    if (iconToggle) iconToggle.setAttribute('data-icon', 'chevron-left');
  }
  if (window.renderIcons) window.renderIcons();
}

// ─────────────────────── Operações de Arquivo ───────────────────────

function handleNewTab() {
  createTab(`sem-titulo-${tabIdSeq}.md`, '', '# Novo Documento\n\nComece a digitar seu markdown aqui...', '', false, 0, true);
}

function handleNewFile() {
  handleNewTab();
}

async function handleOpenFile() {
  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_file_dialog) {
      return;
    }
    const res = await window.pywebview.api.open_file_dialog();
    if (res.success) {
      if (res.files && Array.isArray(res.files)) {
        for (const file of res.files) {
          if (file.readOnly || isPreviewFilename(file.filename || file.path)) {
            await openOrFocusPreviewFile(file);
          } else {
            openOrFocusFile(file.filename, file.path, file.content, file.mtime || 0);
          }
        }
      } else if (res.path) {
        if (res.readOnly || isPreviewFilename(res.filename || res.path)) {
          await openOrFocusPreviewFile(res);
        } else {
          openOrFocusFile(res.filename, res.path, res.content, res.mtime || 0);
        }
      }
    }
  } catch (err) {
    console.error('Erro ao abrir arquivo:', err);
  }
}

function openOrFocusFile(filename, filePath, content, mtime = 0) {
  // Se o arquivo com este caminho já estiver aberto, foca na aba existente
  if (filePath) {
    const existingTab = tabs.find(t => t.filePath && t.filePath.toLowerCase() === filePath.toLowerCase());
    if (existingTab) {
      activateTab(existingTab.id);
      showToast(`Aba focada: ${filename}`);
      return existingTab;
    }
  }

  // Se a aba ativa for virgem (sem caminho, não modificada e vazia ou sample), reaproveita-a
  const activeTab = getActiveTab();
  if (activeTab && !activeTab.filePath && !activeTab.isDirty && (activeTab.content === SAMPLE_MARKDOWN || activeTab.content === '')) {
    activeTab.title = filename;
    activeTab.filePath = filePath;
    activeTab.content = content;
    activeTab.savedContent = content;
    activeTab.isDirty = false;
    activeTab.lastMtime = mtime;
    activeTab.pendingExternalContent = null;
    activeTab.cmViewState = null;

    setEditorValue(content, { resetHistory: true });

    renderTabs();
    activateTab(activeTab.id);
    return activeTab;
  }

  // Caso contrário, cria uma nova aba
  return createTab(filename, filePath, content, content, false, mtime, true);
}

async function handleSaveFile() {
  const activeTab = getActiveTab();
  if (!activeTab) return false;
  if (isReadOnlyTab(activeTab)) {
    showToast('Arquivo em modo somente leitura: apenas arquivos .md podem ser salvos.');
    return false;
  }

  activeTab.content = getEditorValue();

  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_file_dialog) {
      return false;
    }

    if (activeTab.filePath) {
      const res = await window.pywebview.api.save_file(activeTab.filePath, activeTab.content);
      if (res && res.success) {
        activeTab.savedContent = activeTab.content;
        activeTab.isDirty = false;
        const info = await window.pywebview.api.get_file_info(activeTab.filePath);
        if (info && info.mtime) activeTab.lastMtime = info.mtime;

        renderTabs();
        updateTitle();
        showToast('Arquivo salvo com sucesso!');
        scheduleSessionSave(50);
        return true;
      }
    } else {
      const suggestedName = getSuggestedFilename(activeTab);
      const res = await window.pywebview.api.save_file_dialog(activeTab.content, activeTab.filePath, suggestedName);
      if (res && res.success) {
        activeTab.filePath = res.path;
        activeTab.title = res.filename;
        activeTab.savedContent = activeTab.content;
        activeTab.isDirty = false;

        const info = await window.pywebview.api.get_file_info(res.path);
        if (info && info.mtime) activeTab.lastMtime = info.mtime;

        renderTabs();
        updateTitle();
        showToast('Arquivo salvo com sucesso!');
        scheduleSessionSave(50);
        return true;
      }
    }
  } catch (err) {
    console.error('Erro ao salvar:', err);
  }
  return false;
}

async function handleSaveFileAs() {
  const activeTab = getActiveTab();
  if (!activeTab) return;
  if (isReadOnlyTab(activeTab)) {
    showToast('Arquivo em modo somente leitura: apenas arquivos .md podem ser salvos.');
    return;
  }

  activeTab.content = getEditorValue();

  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.save_file_dialog) return;

    const suggestedName = getSuggestedFilename(activeTab);
    const res = await window.pywebview.api.save_file_dialog(activeTab.content, '', suggestedName);
    if (res && res.success) {
      activeTab.filePath = res.path;
      activeTab.title = res.filename;
      activeTab.savedContent = activeTab.content;
      activeTab.isDirty = false;

      const info = await window.pywebview.api.get_file_info(res.path);
      if (info && info.mtime) activeTab.lastMtime = info.mtime;

      renderTabs();
      updateTitle();
      showToast(`Salvo como: ${res.filename}`);
      scheduleSessionSave(50);
    }
  } catch (err) {
    console.error('Erro ao salvar como:', err);
  }
}

async function handleSaveAllFiles() {
  const dirtyTabs = tabs.filter(t => !isReadOnlyTab(t) && t.isDirty);
  if (dirtyTabs.length === 0) {
    showToast('Nenhum documento com alterações pendentes.');
    return;
  }

  let savedCount = 0;
  for (const tab of dirtyTabs) {
    if (tab.filePath) {
      const res = await window.pywebview.api.save_file(tab.filePath, tab.content);
      if (res && res.success) {
        tab.savedContent = tab.content;
        tab.isDirty = false;
        savedCount++;
      }
    }
  }

  renderTabs();
  updateTitle();
  showToast(`${savedCount} arquivo(s) salvo(s) com sucesso!`);
  scheduleSessionSave(50);
}

async function handleExportHtml() {
  const activeTab = getActiveTab();
  if (!activeTab) return;
  if (isReadOnlyTab(activeTab)) {
    showToast('Exportação HTML disponível apenas para arquivos Markdown (.md).');
    return;
  }

  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.export_html_dialog) return;
    const preview = document.getElementById('previewContent');
    const res = await window.pywebview.api.export_html_dialog(activeTab.title, preview.innerHTML);
    if (res.success) {
      showToast('HTML exportado com sucesso!');
    }
  } catch (err) {
    console.error('Erro ao exportar HTML:', err);
  }
}

async function copyTextToClipboard(text) {
  if (text === undefined || text === null) return false;

  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.copy_text) {
      const res = await window.pywebview.api.copy_text(text);
      if (res && res.success) return true;
    }
  } catch (e) {
    console.warn('Falha em copy_text:', e);
  }

  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) {
    console.warn('Falha em navigator.clipboard:', e);
  }

  try {
    const tempTextArea = document.createElement('textarea');
    tempTextArea.value = text;
    tempTextArea.style.position = 'fixed';
    tempTextArea.style.left = '-9999px';
    tempTextArea.style.top = '0';
    tempTextArea.style.opacity = '0';
    tempTextArea.setAttribute('readonly', '');
    document.body.appendChild(tempTextArea);
    tempTextArea.focus();
    tempTextArea.select();
    const successful = document.execCommand('copy');
    document.body.removeChild(tempTextArea);
    if (successful) return true;
  } catch (e) {
    console.error('Falha no fallback:', e);
  }

  return false;
}

async function copyRawMarkdown() {
  const activeTab = getActiveTab();
  if (activeTab && isReadOnlyTab(activeTab)) {
    showToast('Cópia de Markdown bruto disponível apenas para arquivos .md.');
    return;
  }
  const text = activeTab ? activeTab.content : '';
  const success = await copyTextToClipboard(text);
  if (success) {
    showToast('Markdown bruto copiado!');
  } else {
    showToast('Não foi possível copiar o Markdown.');
  }
}

async function copyCode(btn) {
  if (!btn) return;
  const wrapper = btn.closest('.tb-code-block, .code-block-wrapper');
  if (!wrapper) return;
  const code = wrapper.querySelector('pre code, code');
  if (!code) return;

  const txt = typeof code.innerText === 'string' ? code.innerText : (code.textContent || '');
  const success = await copyTextToClipboard(txt);

  if (success) {
    if (!btn.dataset.origHtml) {
      btn.dataset.origHtml = btn.innerHTML;
    }
    if (btn._copyResetTimer) {
      clearTimeout(btn._copyResetTimer);
    }

    btn.innerHTML = `<span data-icon="check" style="color:var(--success);"></span> <span class="tb-copy-label">Copiado!</span>`;
    btn.classList.add('copied', 'tb-copied');
    if (window.renderIcons) window.renderIcons(btn);

    btn._copyResetTimer = setTimeout(() => {
      btn.innerHTML = btn.dataset.origHtml;
      delete btn.dataset.origHtml;
      btn.classList.remove('copied', 'tb-copied');
      btn._copyResetTimer = null;
      if (window.renderIcons) window.renderIcons(btn);
    }, 1500);
  } else {
    showToast('Não foi possível copiar o código.');
  }
}

// ─────────────────────── Live Watcher / Hot-Reload ───────────────────────

function startFileWatcher() {
  setInterval(async () => {
    const activeTab = getActiveTab();
    if (!activeTab || !activeTab.filePath || isReadOnlyTab(activeTab)) return;

    try {
      if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_file_info) return;

      const info = await window.pywebview.api.get_file_info(activeTab.filePath);
      if (info && info.success && info.exists && info.mtime) {
        if (activeTab.lastMtime === 0) {
          activeTab.lastMtime = info.mtime;
          return;
        }

        if (info.mtime > activeTab.lastMtime) {
          const res = await window.pywebview.api.read_file(activeTab.filePath);
          if (res && res.success) {
            if (!activeTab.isDirty) {
              activeTab.content = res.content;
              activeTab.savedContent = res.content;
              activeTab.lastMtime = info.mtime;
              setEditorValue(res.content);
              renderDocument();
              showToast('⚡ Documento atualizado em tempo real!');
            } else {
              activeTab.pendingExternalContent = res.content;
              activeTab.pendingExternalMtime = info.mtime;
              showExternalModifiedBanner();
            }
          }
        }
      }
    } catch (e) {
      console.warn('Erro no file watcher:', e);
    }
  }, 1200);
}

function showExternalModifiedBanner() {
  const banner = document.getElementById('externalBanner');
  if (banner) banner.classList.add('show');
}

function dismissExternalBanner() {
  const banner = document.getElementById('externalBanner');
  if (banner) banner.classList.remove('show');
  const activeTab = getActiveTab();
  if (activeTab) activeTab.pendingExternalContent = null;
}

function applyExternalReload() {
  const activeTab = getActiveTab();
  if (activeTab && activeTab.pendingExternalContent !== null) {
    activeTab.content = activeTab.pendingExternalContent;
    activeTab.savedContent = activeTab.pendingExternalContent;
    activeTab.lastMtime = activeTab.pendingExternalMtime;
    activeTab.isDirty = false;
    activeTab.pendingExternalContent = null;

    setEditorValue(activeTab.content);

    dismissExternalBanner();
    renderDocument();
    renderTabs();
    updateTitle();
    showToast('Arquivo recarregado com o conteúdo do disco!');
  }
}

let toastHideTimer = null;

function showToast(msg, action = null) {
  let toast = document.getElementById('toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'toast';
    toast.className = 'toast';
    document.body.appendChild(toast);
  }
  toast.textContent = msg;
  if (action && action.label && typeof action.onClick === 'function' && typeof document.createElement === 'function') {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-action-btn';
    btn.textContent = action.label;
    btn.addEventListener('click', () => {
      toast.classList.remove('show');
      action.onClick();
    });
    toast.appendChild(btn);
  }
  toast.classList.add('show');
  if (toastHideTimer) clearTimeout(toastHideTimer);
  toastHideTimer = setTimeout(() => {
    toast.classList.remove('show');
    toastHideTimer = null;
  }, action ? 5500 : 2200);
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function syncEditorStateAfterChange() {
  const activeTab = getActiveTab();
  if (!activeTab || isReadOnlyTab(activeTab)) return;
  if (!cmEditor && !document.getElementById('editorTextarea')) return;

  activeTab.content = getEditorValue();
  activeTab.isDirty = activeTab.content !== activeTab.savedContent;

  renderDocument();
  updateStats();
  updateTitle();

  const tabEl = document.getElementById(`tabElement_${activeTab.id}`);
  if (tabEl) {
    if (activeTab.isDirty) tabEl.classList.add('dirty');
    else tabEl.classList.remove('dirty');
    const tabTitleEl = tabEl.querySelector('.tab-title');
    if (tabTitleEl) {
      tabTitleEl.textContent = getTabDisplayName(activeTab);
    }
  }

  scheduleSessionSave();
}

function insertTextPreservingUndo(textarea, text) {
  textarea.focus();
  let inserted = false;
  try {
    if (typeof document.execCommand === 'function') {
      inserted = document.execCommand('insertText', false, text);
    }
  } catch (e) {
    inserted = false;
  }
  if (!inserted) {
    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    if (typeof textarea.setRangeText === 'function') {
      textarea.setRangeText(text, start, end, 'end');
    } else {
      textarea.value = textarea.value.substring(0, start) + text + textarea.value.substring(end);
      textarea.selectionStart = textarea.selectionEnd = start + text.length;
    }
  }
}

function applyEditorTextUpdate(textarea, newText, selStart, selEnd) {
  textarea.focus();
  let updated = false;
  try {
    if (typeof document.execCommand === 'function') {
      textarea.setSelectionRange(0, textarea.value.length);
      updated = document.execCommand('insertText', false, newText);
    }
  } catch (e) {
    updated = false;
  }
  if (!updated) {
    if (typeof textarea.setRangeText === 'function') {
      textarea.setRangeText(newText, 0, textarea.value.length, 'end');
    } else {
      textarea.value = newText;
    }
  }
  if (typeof textarea.setSelectionRange === 'function') {
    textarea.setSelectionRange(selStart, selEnd);
  } else {
    textarea.selectionStart = selStart;
    textarea.selectionEnd = selEnd;
  }
}

function isInsideFencedCodeBlock(lines, targetLineIdx) {
  let inFence = false;
  let fenceChar = '';
  for (let i = 0; i <= targetLineIdx && i < lines.length; i++) {
    const trimmed = lines[i].trim();
    if (!inFence) {
      const m = trimmed.match(/^(`{3,}|~{3,})/);
      if (m) {
        inFence = true;
        fenceChar = m[1][0];
      }
    } else {
      const closeRe = fenceChar === '~' ? /^~{3,}\s*$/ : /^`{3,}\s*$/;
      if (closeRe.test(trimmed)) {
        inFence = false;
        fenceChar = '';
      }
    }
  }
  return inFence;
}

const GFM_TABLE_SEP_LINE_RE = /^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/;
const MAX_FORMAT_TABLE_COLS = 30;
const MAX_FORMAT_TABLE_CELLS = 2000;

/**
 * Divide uma linha de tabela GFM respeitando pipes escapados (`\|`).
 * @param {string} line
 * @returns {string[]}
 */
function splitGfmRow(line) {
  let raw = String(line || '').trim();
  if (raw.startsWith('|')) raw = raw.slice(1);
  if (raw.endsWith('|') && !raw.endsWith('\\|')) raw = raw.slice(0, -1);

  const cells = [];
  let buf = '';
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (ch === '\\' && raw[i + 1] === '|') {
      buf += '\\|';
      i += 1;
    } else if (ch === '|') {
      cells.push(buf.trim());
      buf = '';
    } else {
      buf += ch;
    }
  }
  cells.push(buf.trim());
  return cells;
}

/**
 * Alinha colunas de um bloco de tabela GFM respeitando `:---`, `:---:` e `---:`.
 * Retorna `{ formatted: false, reason }` se exceder os limites de segurança.
 */
function formatGfmTableBlock(tableLines) {
  if (!Array.isArray(tableLines) || tableLines.length < 2) {
    return { formatted: false, reason: 'not_a_table', text: '' };
  }
  const sepIdx = tableLines.findIndex((l, idx) => idx > 0 && GFM_TABLE_SEP_LINE_RE.test(l));
  if (sepIdx === -1) {
    return { formatted: false, reason: 'missing_separator', text: '' };
  }

  const rows = tableLines.map((l) => splitGfmRow(l));
  const colCount = Math.max(...rows.map((r) => r.length));
  const cellCount = rows.length * colCount;

  if (colCount > MAX_FORMAT_TABLE_COLS) {
    return { formatted: false, reason: 'too_many_cols', colCount, cellCount, text: '' };
  }
  if (cellCount > MAX_FORMAT_TABLE_CELLS) {
    return { formatted: false, reason: 'too_many_cells', colCount, cellCount, text: '' };
  }

  // Normaliza número de colunas em todas as linhas
  const normRows = rows.map((r) => {
    const copy = [...r];
    while (copy.length < colCount) copy.push('');
    return copy;
  });

  const aligns = normRows[sepIdx].map((cell) => {
    const t = cell.trim();
    const left = t.startsWith(':');
    const right = t.endsWith(':');
    if (left && right) return 'center';
    if (right) return 'right';
    if (left) return 'left';
    return 'none';
  });

  const widths = new Array(colCount).fill(3);
  normRows.forEach((row, rIdx) => {
    if (rIdx === sepIdx) return;
    row.forEach((cell, cIdx) => {
      if (cell.length > widths[cIdx]) widths[cIdx] = cell.length;
    });
  });

  const outLines = normRows.map((row, rIdx) => {
    if (rIdx === sepIdx) {
      const sepCells = widths.map((w, cIdx) => {
        const a = aligns[cIdx];
        if (a === 'center') return `:${'-'.repeat(Math.max(1, w - 2))}:`;
        if (a === 'right') return `${'-'.repeat(Math.max(2, w - 1))}:`;
        if (a === 'left') return `:${'-'.repeat(Math.max(2, w - 1))}`;
        return '-'.repeat(w);
      });
      return `| ${sepCells.join(' | ')} |`;
    }
    const dataCells = row.map((cell, cIdx) => cell.padEnd(widths[cIdx], ' '));
    return `| ${dataCells.join(' | ')} |`;
  });

  return { formatted: true, reason: 'ok', colCount, cellCount, text: outLines.join('\n') };
}

function handleFormatTableAtCursor() {
  const value = getEditorValue();
  const sel = getEditorSelection();
  const lines = value.split(/\r?\n/);
  const cursorLine = value.slice(0, sel.start).split(/\r?\n/).length - 1;

  if (!lines[cursorLine] || !lines[cursorLine].includes('|')) {
    showToast('Posicione o cursor dentro de uma tabela GFM para alinhar.');
    return;
  }

  let startLine = cursorLine;
  while (startLine > 0 && lines[startLine - 1].includes('|') && lines[startLine - 1].trim().length > 0) {
    startLine -= 1;
  }
  let endLine = cursorLine;
  while (endLine + 1 < lines.length && lines[endLine + 1].includes('|') && lines[endLine + 1].trim().length > 0) {
    endLine += 1;
  }

  const blockLines = lines.slice(startLine, endLine + 1);
  const res = formatGfmTableBlock(blockLines);
  if (!res.formatted) {
    if (res.reason === 'too_many_cols' || res.reason === 'too_many_cells') {
      showToast(
        `Tabela muito larga (${res.colCount} colunas / ${res.cellCount} células). Mantida compacta para preservar performance.`
      );
    } else {
      showToast('Nenhuma tabela GFM válida encontrada na posição do cursor.');
    }
    return;
  }

  let fromOffset = 0;
  for (let i = 0; i < startLine; i++) fromOffset += lines[i].length + 1;
  let toOffset = fromOffset;
  for (let i = startLine; i <= endLine; i++) {
    toOffset += lines[i].length + (i < endLine ? 1 : 0);
  }

  if (cmEditor && typeof cmEditor.replaceRange === 'function') {
    cmEditor.replaceRange(fromOffset, toOffset, res.text);
  } else {
    const textarea = document.getElementById('editorTextarea');
    if (textarea) {
      if (typeof textarea.setSelectionRange === 'function') {
        textarea.setSelectionRange(fromOffset, toOffset);
      }
      insertTextPreservingUndo(textarea, res.text);
    }
  }
  syncEditorStateAfterChange();
  showToast('Tabela GFM alinhada!');
}

const SEPARATOR_LINE_REGEX = /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

/**
 * Detecta se um bloco de texto representa uma tabela delimitada por pipe
 * com linhas sem o pipe inicial e retorna o texto corrigido.
 * @param {string} rawText
 * @returns {{ changed: boolean, text: string }}
 */
function fixPipeDelimitedTable(rawText) {
  if (!rawText || !rawText.includes('|')) {
    return { changed: false, text: rawText };
  }

  const lineEnding = rawText.includes('\r\n') ? '\r\n' : '\n';
  const lines = rawText.split(/\r?\n/);
  const nonEmptyLines = lines.filter((l) => l.trim().length > 0);

  if (nonEmptyLines.length < 2) {
    return { changed: false, text: rawText };
  }

  const hasSeparator = nonEmptyLines.some(
    (l) => l.includes('|') && l.includes('-') && SEPARATOR_LINE_REGEX.test(l.trim())
  );
  if (!hasSeparator) {
    return { changed: false, text: rawText };
  }

  const allHavePipe = nonEmptyLines.every((l) => l.includes('|'));
  if (!allHavePipe) {
    return { changed: false, text: rawText };
  }

  let changed = false;
  const fixedLines = lines.map((line) => {
    if (line.trim().length === 0) return line;
    if (line.startsWith('|')) return line;
    changed = true;
    return `|${line}`;
  });

  return {
    changed,
    text: changed ? fixedLines.join(lineEnding) : rawText,
  };
}

const CBDS_SEPARATOR_REGEX = /^={2,}(?:\s+={2,})*\s*$/;
const CBDS_FOOTER_REGEX = /^\s*\d+\s+linha\(s\)\s+processada\(s\)\s*$/i;
const CBDS_BLOCK_DIVIDER_REGEX = /^-{3,}\s*$/;
const CBDS_AUTO_PASTE_MAX_CHARS = 1_500_000;
const CBDS_AUTO_PASTE_MAX_LINES = 500;
const CBDS_SAMPLE_CHARS = 100_000;

let pendingCbdsCursor = null;
let cbdsProcessingCancelled = false;
let cbdsIsProcessing = false;

function looksLikeCbdsSample(rawText) {
  if (!rawText || typeof rawText !== 'string') return false;
  const sample = rawText.slice(0, CBDS_SAMPLE_CHARS);
  if (!sample.includes('==')) return false;
  const lines = sample.split(/\r?\n/);
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i];
    if (!CBDS_SEPARATOR_REGEX.test(line)) continue;
    const segments = line.match(/=+/g);
    if (segments && segments.length >= 2 && (lines[i - 1] || '').trim().length > 0) {
      return true;
    }
  }
  return false;
}

function escapeMarkdownCell(value) {
  return String(value || '')
    .replace(/\|/g, '\\|')
    .replace(/\r/g, '')
    .replace(/\n/g, ' ');
}

function extractCbdsBlockDescriptors(rawText) {
  if (!rawText || !rawText.includes('==')) {
    return { lineEnding: '\n', descriptors: [], totalRows: 0 };
  }

  const lineEnding = rawText.includes('\r\n') ? '\r\n' : '\n';
  const lines = rawText.split(/\r?\n/);
  const descriptors = [];
  let totalRows = 0;
  let searchFrom = 0;
  let i = 1;

  while (i < lines.length) {
    const sepLine = lines[i];
    if (!CBDS_SEPARATOR_REGEX.test(sepLine)) {
      i += 1;
      continue;
    }

    const starts = [];
    const rulerRe = /=+/g;
    let m;
    while ((m = rulerRe.exec(sepLine)) !== null) {
      starts.push(m.index);
    }

    const headerIdx = i - 1;
    const headerLine = lines[headerIdx] || '';
    if (starts.length < 2 || headerLine.trim().length === 0) {
      i += 1;
      continue;
    }

    const rawDataRows = [];
    let j = i + 1;
    let footer = '';

    while (j < lines.length) {
      const cur = lines[j];
      if (cur.trim().length === 0) {
        if (j + 1 < lines.length && CBDS_FOOTER_REGEX.test(lines[j + 1])) {
          footer = lines[j + 1].trim();
          j += 2;
        }
        break;
      }
      if (CBDS_FOOTER_REGEX.test(cur)) {
        footer = cur.trim();
        j += 1;
        break;
      }
      if (CBDS_BLOCK_DIVIDER_REGEX.test(cur)) {
        break;
      }
      rawDataRows.push(cur);
      j += 1;
    }

    if (rawDataRows.length === 0) {
      i += 1;
      continue;
    }

    const sqlCandidates = [];
    for (let k = headerIdx - 1; k >= searchFrom; k--) {
      const prev = lines[k];
      if (prev.trim().length === 0 || CBDS_BLOCK_DIVIDER_REGEX.test(prev)) {
        if (sqlCandidates.length > 0) break;
        continue;
      }
      sqlCandidates.unshift(prev.trim());
    }

    descriptors.push({
      starts,
      headerLine,
      rawDataRows,
      sqlText: sqlCandidates.join(lineEnding).trim(),
      footer,
    });
    totalRows += rawDataRows.length;
    searchFrom = j;
    i = j + 1;
  }

  return { lineEnding, descriptors, totalRows };
}

function sliceCbdsRow(rowLine, starts) {
  const cells = [];
  for (let c = 0; c < starts.length; c++) {
    const startPos = starts[c];
    const endPos = c + 1 < starts.length ? starts[c + 1] : undefined;
    cells.push(escapeMarkdownCell(rowLine.slice(startPos, endPos).trim()));
  }
  return cells;
}

function assembleCbdsBlock(desc, formattedRows, lineEnding, { keepSql = true, keepFooter = true } = {}) {
  const headerCells = sliceCbdsRow(desc.headerLine, desc.starts);
  const parts = [];
  if (keepSql && desc.sqlText) {
    parts.push(`\`\`\`sql${lineEnding}${desc.sqlText}${lineEnding}\`\`\``);
  }
  const mdLines = [
    `| ${headerCells.join(' | ')} |`,
    `| ${headerCells.map(() => '---').join(' | ')} |`,
    ...formattedRows,
  ];
  parts.push(mdLines.join(lineEnding));
  if (keepFooter && desc.footer) {
    parts.push(`*${desc.footer}*`);
  }
  return parts.join(`${lineEnding}${lineEnding}`);
}

/**
 * Detecta e converte um ou mais blocos de retorno tabular do CBDS (largura fixa com régua `====`)
 * para tabelas Markdown GFM preservando SQL (```sql) e rodapé (*N linha(s) processada(s)*).
 * @param {string} rawText
 * @param {{ keepSql?: boolean, keepFooter?: boolean }} [options]
 * @returns {{ changed: boolean, text: string, blockCount: number }}
 */
function convertCbdsToMarkdownTable(rawText, options = {}) {
  const { keepSql = true, keepFooter = true } = options;
  const { lineEnding, descriptors } = extractCbdsBlockDescriptors(rawText);
  if (descriptors.length === 0) {
    return { changed: false, text: rawText, blockCount: 0 };
  }

  const blocks = descriptors.map((desc) => {
    const formattedRows = desc.rawDataRows.map((row) => `| ${sliceCbdsRow(row, desc.starts).join(' | ')} |`);
    return assembleCbdsBlock(desc, formattedRows, lineEnding, { keepSql, keepFooter });
  });

  const separator = `${lineEnding}${lineEnding}---${lineEnding}${lineEnding}`;
  return {
    changed: true,
    text: blocks.join(separator),
    blockCount: blocks.length,
  };
}

/**
 * Versão assíncrona em chunks para processamento de retornos CBDS grandes com barra de progresso e cancelamento.
 */
async function convertCbdsToMarkdownTableAsync(rawText, options = {}) {
  const {
    keepSql = true,
    keepFooter = true,
    chunkSize = 100,
    onProgress = null,
    isCancelled = null,
  } = options;

  const yieldTick = () => new Promise((resolve) => setTimeout(resolve, 0));

  if (typeof onProgress === 'function') {
    onProgress({ percent: 5, label: 'Identificando blocos CBDS...' });
  }
  await yieldTick();

  if (typeof isCancelled === 'function' && isCancelled()) {
    return { changed: false, cancelled: true, text: rawText, blockCount: 0 };
  }

  const { lineEnding, descriptors, totalRows } = extractCbdsBlockDescriptors(rawText);
  if (descriptors.length === 0) {
    return { changed: false, cancelled: false, text: rawText, blockCount: 0 };
  }

  const safeChunk = Math.max(1, Number(chunkSize) || 100);
  const blocks = [];
  let processedRows = 0;

  for (const desc of descriptors) {
    const formattedRows = [];
    for (let r = 0; r < desc.rawDataRows.length; r += safeChunk) {
      if (typeof isCancelled === 'function' && isCancelled()) {
        return { changed: false, cancelled: true, text: rawText, blockCount: 0 };
      }
      const end = Math.min(r + safeChunk, desc.rawDataRows.length);
      for (let idx = r; idx < end; idx++) {
        formattedRows.push(`| ${sliceCbdsRow(desc.rawDataRows[idx], desc.starts).join(' | ')} |`);
      }
      processedRows += end - r;
      if (typeof onProgress === 'function') {
        const pct = Math.min(95, Math.round(10 + (processedRows / Math.max(1, totalRows)) * 85));
        onProgress({
          percent: pct,
          label: `Processando linhas ${processedRows}/${totalRows}...`,
        });
      }
      await yieldTick();
    }
    blocks.push(assembleCbdsBlock(desc, formattedRows, lineEnding, { keepSql, keepFooter }));
  }

  if (typeof onProgress === 'function') {
    onProgress({ percent: 98, label: 'Inserindo tabela no editor...' });
  }

  const separator = `${lineEnding}${lineEnding}---${lineEnding}${lineEnding}`;
  return {
    changed: true,
    cancelled: false,
    text: blocks.join(separator),
    blockCount: blocks.length,
  };
}

function setCbdsModalError(msg) {
  const errEl = document.getElementById('cbdsModalError');
  if (!errEl) return;
  if (msg) {
    errEl.textContent = msg;
    errEl.classList.remove('hidden');
  } else {
    errEl.textContent = '';
    errEl.classList.add('hidden');
  }
}

function setCbdsProgress(visible, percent = 0, label = '') {
  const wrap = document.getElementById('cbdsProgressWrap');
  const fill = document.getElementById('cbdsProgressFill');
  const lbl = document.getElementById('cbdsProgressLabel');
  if (wrap) wrap.classList.toggle('hidden', !visible);
  if (fill) fill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  if (lbl) lbl.textContent = label;
}

function setCbdsProcessingUi(isBusy) {
  cbdsIsProcessing = isBusy;
  const btnProcess = document.getElementById('btnCbdsProcess');
  const btnCancel = document.getElementById('btnCbdsCancel');
  const btnClose = document.getElementById('btnCbdsClose');
  const btnPaste = document.getElementById('btnCbdsPasteClipboard');
  if (btnProcess) btnProcess.disabled = isBusy;
  if (btnPaste) btnPaste.disabled = isBusy;
  if (btnClose) btnClose.disabled = isBusy;
  if (btnCancel) btnCancel.classList.toggle('hidden', !isBusy);
}

function openCbdsModal(prefillText = '') {
  pendingCbdsCursor = getEditorSelection();
  cbdsProcessingCancelled = false;
  setCbdsModalError('');
  setCbdsProgress(false, 0, '');
  setCbdsProcessingUi(false);

  const modal = document.getElementById('modalCbdsConverter');
  if (modal) modal.style.display = 'flex';
  const input = document.getElementById('cbdsRawInput');
  if (input) {
    if (typeof prefillText === 'string') {
      input.value = prefillText;
    }
    input.focus();
  }
  if (window.renderIcons && modal) window.renderIcons(modal);
}

function closeCbdsModal() {
  if (cbdsIsProcessing) {
    cbdsProcessingCancelled = true;
  }
  const modal = document.getElementById('modalCbdsConverter');
  if (modal) modal.style.display = 'none';
}

function handleCbdsCancel() {
  cbdsProcessingCancelled = true;
}

async function handleCbdsPasteFromClipboard() {
  setCbdsModalError('');
  const input = document.getElementById('cbdsRawInput');
  if (!input) return;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.readText === 'function') {
      const text = await navigator.clipboard.readText();
      if (!text) {
        setCbdsModalError('A área de transferência está vazia.');
        return;
      }
      input.value = text;
      return;
    }
    setCbdsModalError('Leitura direta da área de transferência indisponível. Cole manualmente com Ctrl+V no campo acima.');
  } catch (err) {
    setCbdsModalError('Permissão negada ao ler a área de transferência. Cole manualmente com Ctrl+V no campo acima.');
  }
}

async function handleCbdsProcess() {
  const input = document.getElementById('cbdsRawInput');
  const keepSqlEl = document.getElementById('cbdsKeepSql');
  const keepFooterEl = document.getElementById('cbdsKeepFooter');
  const raw = input ? input.value : '';

  setCbdsModalError('');
  if (!raw || !raw.trim()) {
    setCbdsModalError('Cole um retorno do CBDS antes de processar.');
    return;
  }

  const keepSql = keepSqlEl ? Boolean(keepSqlEl.checked) : true;
  const keepFooter = keepFooterEl ? Boolean(keepFooterEl.checked) : true;

  cbdsProcessingCancelled = false;
  setCbdsProcessingUi(true);
  setCbdsProgress(true, 0, 'Iniciando processamento...');

  try {
    const res = await convertCbdsToMarkdownTableAsync(raw, {
      keepSql,
      keepFooter,
      chunkSize: 100,
      onProgress: ({ percent, label }) => setCbdsProgress(true, percent, label),
      isCancelled: () => cbdsProcessingCancelled,
    });

    if (res.cancelled) {
      setCbdsProgress(false, 0, '');
      setCbdsModalError('Processamento cancelado.');
      return;
    }

    if (!res.changed) {
      setCbdsProgress(false, 0, '');
      setCbdsModalError('Nenhum bloco CBDS válido encontrado (esperado cabeçalho seguido de régua ==== com 2+ colunas).');
      return;
    }

    if (cmEditor) {
      if (pendingCbdsCursor) {
        cmEditor.setSelection(pendingCbdsCursor.start, pendingCbdsCursor.end);
      }
      cmEditor.focus();
      cmEditor.replaceSelection(res.text);
    } else {
      const textarea = document.getElementById('editorTextarea');
      if (textarea) {
        if (pendingCbdsCursor && typeof textarea.setSelectionRange === 'function') {
          textarea.setSelectionRange(pendingCbdsCursor.start, pendingCbdsCursor.end);
        }
        insertTextPreservingUndo(textarea, res.text);
      }
    }

    syncEditorStateAfterChange();
    setCbdsProgress(true, 100, 'Concluído!');
    const toastMsg =
      res.blockCount > 1
        ? `${res.blockCount} tabelas CBDS inseridas com sucesso!`
        : 'Tabela CBDS inserida com sucesso!';
    if (input) input.value = '';
    setCbdsProcessingUi(false);
    closeCbdsModal();
    showToast(toastMsg);
    return;
  } finally {
    setCbdsProcessingUi(false);
  }
}

// ─────────────────────── Explorador de Arquivos (#317) ───────────────────────

function applySidebarSplitRatio(ratio) {
  const safe = Math.max(0.15, Math.min(0.85, Number(ratio) || 0.45));
  globalState.sidebarSplitRatio = safe;
  const explorerPane = document.getElementById('fileExplorerPane');
  if (explorerPane && !explorerPane.classList.contains('hidden') && !globalState.isExplorerCollapsed) {
    explorerPane.style.height = `${Math.round(safe * 100)}%`;
  }
}

function applyExplorerCollapseState() {
  const pane = document.getElementById('fileExplorerPane');
  const splitter = document.getElementById('sidebarSplitter');
  const btn = document.getElementById('btnToggleExplorer');
  const icon = document.getElementById('explorerIconToggle');
  const hasFolder = Boolean(globalState.openedFolder);
  const collapsed = Boolean(globalState.isExplorerCollapsed);

  if (pane) pane.classList.toggle('explorer-collapsed', collapsed);
  if (splitter) splitter.classList.toggle('hidden', !hasFolder || collapsed);
  if (btn) btn.setAttribute('aria-expanded', String(!collapsed));
  if (icon) {
    icon.setAttribute('data-icon', collapsed ? 'chevron-right' : 'chevron-down');
    if (window.renderIcons && btn) window.renderIcons(btn);
  }
  if (hasFolder && !collapsed) {
    applySidebarSplitRatio(globalState.sidebarSplitRatio);
  }
}

function toggleExplorerCollapse() {
  globalState.isExplorerCollapsed = !globalState.isExplorerCollapsed;
  applyExplorerCollapseState();
  scheduleSessionSave(150);
}

function updateExplorerVisibility() {
  const pane = document.getElementById('fileExplorerPane');
  const splitter = document.getElementById('sidebarSplitter');
  const hasFolder = Boolean(globalState.openedFolder);
  if (pane) pane.classList.toggle('hidden', !hasFolder);
  if (splitter) splitter.classList.toggle('hidden', !hasFolder || Boolean(globalState.isExplorerCollapsed));
  applyExplorerCollapseState();
  const mdBtn = document.getElementById('btnToggleMdOnly');
  if (mdBtn) {
    mdBtn.classList.toggle('is-active', Boolean(globalState.explorerMdOnly));
    const badge = mdBtn.querySelector('.explorer-filter-badge');
    if (badge) badge.textContent = globalState.explorerMdOnly ? '.md' : 'Tudo';
  }
  const activeTab = getActiveTab();
  if (activeTab && isReadOnlyTab(activeTab)) {
    const main = document.getElementById('mainLayout');
    if (main) main.classList.toggle('no-sidebar', !hasFolder);
  }
}

function setupSidebarSplitter() {
  const splitter = document.getElementById('sidebarSplitter');
  const sidebar = document.getElementById('tocSidebar');
  if (!splitter || !sidebar) return;

  let dragging = false;
  splitter.addEventListener('mousedown', (e) => {
    e.preventDefault();
    dragging = true;
    splitter.classList.add('dragging');
  });

  window.addEventListener('mousemove', (e) => {
    if (!dragging) return;
    const rect = sidebar.getBoundingClientRect();
    if (rect.height <= 0) return;
    const ratio = (e.clientY - rect.top) / rect.height;
    applySidebarSplitRatio(ratio);
  });

  window.addEventListener('mouseup', () => {
    if (!dragging) return;
    dragging = false;
    splitter.classList.remove('dragging');
    scheduleSessionSave(150);
  });
}

async function handleOpenFolder() {
  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_folder_dialog) {
      return;
    }
    const res = await window.pywebview.api.open_folder_dialog(globalState.explorerMdOnly);
    if (res && res.success && res.path) {
      globalState.openedFolder = res.path;
      explorerTree = Array.isArray(res.tree) ? res.tree : [];
      explorerExpandedDirs = new Set();
      const nameEl = document.getElementById('explorerFolderName');
      const titleEl = document.getElementById('explorerFolderTitle');
      if (nameEl) nameEl.textContent = res.name || res.path;
      if (titleEl) titleEl.title = res.path;
      updateExplorerVisibility();
      renderFileTree();
      scheduleSessionSave(150);
    } else if (res && res.error && !res.cancelled) {
      showToast(res.error);
    }
  } catch (err) {
    console.error('Erro ao abrir pasta:', err);
  }
}

async function loadFolderTree(folderPath, { silent = false } = {}) {
  if (!folderPath) return;
  try {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.list_folder) {
      return;
    }
    const res = await window.pywebview.api.list_folder(folderPath, globalState.explorerMdOnly);
    if (res && res.success) {
      globalState.openedFolder = res.path;
      explorerTree = Array.isArray(res.tree) ? res.tree : [];
      const nameEl = document.getElementById('explorerFolderName');
      const titleEl = document.getElementById('explorerFolderTitle');
      if (nameEl) nameEl.textContent = res.name || res.path;
      if (titleEl) titleEl.title = res.path;
      updateExplorerVisibility();
      renderFileTree();
    } else if (!silent && res && res.error) {
      showToast(res.error);
    } else if (silent) {
      globalState.openedFolder = '';
      explorerTree = [];
      updateExplorerVisibility();
    }
  } catch (err) {
    if (!silent) console.error('Erro ao listar pasta:', err);
  }
}

async function refreshExplorerFolder() {
  if (!globalState.openedFolder) return;
  await loadFolderTree(globalState.openedFolder);
  showToast('Árvore de arquivos atualizada.');
}

async function toggleExplorerMdOnly() {
  globalState.explorerMdOnly = !globalState.explorerMdOnly;
  updateExplorerVisibility();
  if (globalState.openedFolder) {
    await loadFolderTree(globalState.openedFolder);
  }
  scheduleSessionSave(150);
}

function handleCloseFolder() {
  globalState.openedFolder = '';
  explorerTree = [];
  explorerExpandedDirs = new Set();
  const filterInput = document.getElementById('explorerFilterInput');
  if (filterInput) filterInput.value = '';
  updateExplorerVisibility();
  renderFileTree();
  scheduleSessionSave(150);
}

function filterTreeNodes(nodes, query) {
  if (!query) return nodes;
  const q = query.toLowerCase();
  const result = [];
  for (const node of nodes || []) {
    if (node.type === 'dir') {
      const children = filterTreeNodes(node.children || [], q);
      if (children.length > 0 || node.name.toLowerCase().includes(q)) {
        result.push({ ...node, children });
      }
    } else if (node.name.toLowerCase().includes(q)) {
      result.push(node);
    }
  }
  return result;
}

function renderFileTree() {
  const container = document.getElementById('fileTreeList');
  if (!container) return;

  const filterInput = document.getElementById('explorerFilterInput');
  const query = filterInput ? filterInput.value.trim() : '';
  const visibleNodes = filterTreeNodes(explorerTree, query);

  if (!visibleNodes || visibleNodes.length === 0) {
    container.innerHTML = '<div class="file-tree-empty">Nenhum arquivo encontrado.</div>';
    return;
  }

  const activeTab = getActiveTab();
  const activePath = activeTab && activeTab.filePath ? activeTab.filePath.toLowerCase() : '';
  const rows = [];

  const buildActionButtons = (itemPath, itemName, isDir) => (
    `<span class="file-tree-actions">` +
      (isDir
        ? `<button type="button" class="file-tree-action-btn" data-explorer-action="create-file" data-target-path="${escapeHtml(itemPath)}" data-target-name="${escapeHtml(itemName)}" data-target-is-dir="1" title="Novo Arquivo nesta pasta"><span data-icon="file-plus"></span></button>` +
          `<button type="button" class="file-tree-action-btn" data-explorer-action="create-dir" data-target-path="${escapeHtml(itemPath)}" data-target-name="${escapeHtml(itemName)}" data-target-is-dir="1" title="Nova Pasta aqui"><span data-icon="folder-plus"></span></button>`
        : '') +
      `<button type="button" class="file-tree-action-btn" data-explorer-action="rename" data-target-path="${escapeHtml(itemPath)}" data-target-name="${escapeHtml(itemName)}" data-target-is-dir="${isDir ? '1' : '0'}" title="Renomear"><span data-icon="edit-3"></span></button>` +
      `<button type="button" class="file-tree-action-btn" data-explorer-action="move" data-target-path="${escapeHtml(itemPath)}" data-target-name="${escapeHtml(itemName)}" data-target-is-dir="${isDir ? '1' : '0'}" title="Mover"><span data-icon="corner-down-right"></span></button>` +
      `<button type="button" class="file-tree-action-btn file-tree-action-btn--danger" data-explorer-action="delete" data-target-path="${escapeHtml(itemPath)}" data-target-name="${escapeHtml(itemName)}" data-target-is-dir="${isDir ? '1' : '0'}" title="Apagar"><span data-icon="trash-2"></span></button>` +
    `</span>`
  );

  const selectedLower = explorerSelectedTarget && explorerSelectedTarget.path
    ? explorerSelectedTarget.path.toLowerCase()
    : '';

  const renderNodes = (nodes, depth) => {
    for (const node of nodes) {
      const padLeft = 6 + depth * 12;
      const isSelected = Boolean(selectedLower && node.path && node.path.toLowerCase() === selectedLower);
      if (node.type === 'dir') {
        const isExpanded = Boolean(query) || explorerExpandedDirs.has(node.path);
        const iconName = isExpanded ? 'chevron-down' : 'chevron-right';
        rows.push(
          `<div class="file-tree-row file-tree-dir${isSelected ? ' is-selected' : ''}" role="treeitem" tabindex="0" draggable="true" aria-expanded="${isExpanded}" style="padding-left:${padLeft}px" data-dir-path="${escapeHtml(node.path)}" data-item-name="${escapeHtml(node.name)}" data-item-is-dir="1" title="${escapeHtml(node.path)}">` +
            `<span data-icon="${iconName}"></span>` +
            `<span class="file-tree-label">${escapeHtml(node.name)}</span>` +
            buildActionButtons(node.path, node.name, true) +
          `</div>`
        );
        if (isExpanded) {
          renderNodes(node.children || [], depth + 1);
        }
      } else {
        const isActive = activePath && node.path.toLowerCase() === activePath;
        const nodeType = node.file_type || getClientFileType(node.name);
        const nodeIcon = getIconForFileType(nodeType);
        rows.push(
          `<div class="file-tree-row file-tree-file${isActive ? ' is-active' : ''}${isSelected ? ' is-selected' : ''}" role="treeitem" tabindex="0" draggable="true" style="padding-left:${padLeft + 14}px" data-file-path="${escapeHtml(node.path)}" data-file-name="${escapeHtml(node.name)}" data-file-type="${escapeHtml(nodeType)}" data-item-name="${escapeHtml(node.name)}" data-item-is-dir="0" title="${escapeHtml(node.path)}">` +
            `<span data-icon="${nodeIcon}"></span>` +
            `<span class="file-tree-label">${escapeHtml(node.name)}</span>` +
            buildActionButtons(node.path, node.name, false) +
          `</div>`
        );
      }
    }
  };

  renderNodes(visibleNodes, 0);
  container.innerHTML = rows.join('');

  container.onclick = async (e) => {
    const actionBtn = e.target.closest('[data-explorer-action]');
    if (actionBtn) {
      e.stopPropagation();
      const action = actionBtn.getAttribute('data-explorer-action');
      const target = {
        path: actionBtn.getAttribute('data-target-path'),
        name: actionBtn.getAttribute('data-target-name'),
        isDir: actionBtn.getAttribute('data-target-is-dir') === '1',
      };
      triggerExplorerAction(action, target);
      return;
    }
    const dirRow = e.target.closest('[data-dir-path]');
    if (dirRow) {
      const dPath = dirRow.getAttribute('data-dir-path');
      explorerSelectedTarget = {
        path: dPath,
        name: dirRow.getAttribute('data-item-name') || '',
        isDir: true,
      };
      if (explorerExpandedDirs.has(dPath)) explorerExpandedDirs.delete(dPath);
      else explorerExpandedDirs.add(dPath);
      renderFileTree();
      return;
    }
    const fileRow = e.target.closest('[data-file-path]');
    if (fileRow) {
      const fPath = fileRow.getAttribute('data-file-path');
      const fName = fileRow.getAttribute('data-file-name');
      explorerSelectedTarget = {
        path: fPath,
        name: fName || fileRow.getAttribute('data-item-name') || '',
        isDir: false,
      };
      container.querySelectorAll('.file-tree-row.is-selected').forEach((el) => el.classList.remove('is-selected'));
      fileRow.classList.add('is-selected');
      const existing = tabs.find(t => t.filePath && t.filePath.toLowerCase() === fPath.toLowerCase());
      if (existing) {
        activateTab(existing.id);
        return;
      }
      if (isPreviewFilename(fPath || fName) && window.pywebview && window.pywebview.api && window.pywebview.api.read_preview_file) {
        const res = await window.pywebview.api.read_preview_file(fPath);
        if (res && res.success) {
          await openOrFocusPreviewFile(res);
        } else if (res && res.error) {
          showToast(res.error);
        }
        return;
      }
      if (window.pywebview && window.pywebview.api && window.pywebview.api.read_file) {
        const res = await window.pywebview.api.read_file(fPath);
        if (res && res.success) {
          openOrFocusFile(res.filename || fName, res.path || fPath, res.content, res.mtime || 0);
        } else if (res && res.error) {
          showToast(res.error);
        }
      }
    }
  };

  container.oncontextmenu = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const row = e.target.closest('.file-tree-row');
    if (!row) {
      if (!globalState.openedFolder) return;
      explorerContextTarget = { path: globalState.openedFolder, name: '', isDir: true, isEmptyArea: true };
      openExplorerContextMenu(e.clientX, e.clientY);
      return;
    }
    const isDir = row.getAttribute('data-item-is-dir') === '1';
    const path = isDir ? row.getAttribute('data-dir-path') : row.getAttribute('data-file-path');
    const name = row.getAttribute('data-item-name') || '';
    explorerSelectedTarget = { path, name, isDir };
    explorerContextTarget = { path, name, isDir, isEmptyArea: false };
    openExplorerContextMenu(e.clientX, e.clientY);
  };

  container.ondragstart = (e) => {
    const row = e.target.closest('.file-tree-row');
    if (!row || e.target.closest('[data-explorer-action]')) return;
    const isDir = row.getAttribute('data-item-is-dir') === '1';
    const sourcePath = isDir ? row.getAttribute('data-dir-path') : row.getAttribute('data-file-path');
    if (!sourcePath || !e.dataTransfer) return;
    explorerDraggedPath = sourcePath;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData(EXPLORER_DRAG_MIME, sourcePath);
    e.dataTransfer.setData('text/plain', sourcePath);
    row.classList.add('is-dragging');
  };

  container.ondragover = (e) => {
    if (!isExplorerInternalDragEvent(e)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';

    container.querySelectorAll('.file-tree-row.is-drop-target').forEach((el) => el.classList.remove('is-drop-target'));
    container.classList.remove('is-root-drop-target');

    const sourcePath = explorerDraggedPath;
    const dirRow = e.target.closest('.file-tree-dir');
    if (dirRow) {
      const destDir = dirRow.getAttribute('data-dir-path');
      if (destDir && (!sourcePath || !isPathSameOrInside(sourcePath, destDir))) {
        dirRow.classList.add('is-drop-target');
      }
      return;
    }
    if (!e.target.closest('.file-tree-row') && globalState.openedFolder) {
      container.classList.add('is-root-drop-target');
    }
  };

  container.ondragleave = (e) => {
    if (!isExplorerInternalDragEvent(e)) return;
    const dirRow = e.target.closest('.file-tree-dir');
    if (dirRow && !dirRow.contains(e.relatedTarget)) {
      dirRow.classList.remove('is-drop-target');
    }
    if (e.target === container && !container.contains(e.relatedTarget)) {
      container.classList.remove('is-root-drop-target');
    }
  };

  container.ondrop = async (e) => {
    if (!isExplorerInternalDragEvent(e)) return;
    e.preventDefault();
    e.stopPropagation();
    const sourcePath = (e.dataTransfer && e.dataTransfer.getData(EXPLORER_DRAG_MIME)) || explorerDraggedPath;
    clearExplorerDragStyles(container);
    explorerDraggedPath = '';
    if (!sourcePath || !globalState.openedFolder) return;

    const dirRow = e.target.closest('.file-tree-dir');
    const destDir = dirRow ? dirRow.getAttribute('data-dir-path') : globalState.openedFolder;
    if (!destDir || isPathSameOrInside(sourcePath, destDir)) return;

    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.move_path) return;
    try {
      const res = await window.pywebview.api.move_path(sourcePath, destDir, globalState.openedFolder);
      if (res && res.success) {
        if (!res.unchanged) {
          _syncTabsAfterPathChange(res.old_path, res.new_path, Boolean(res.is_dir));
          if (explorerSelectedTarget && explorerSelectedTarget.path && explorerSelectedTarget.path.toLowerCase() === String(res.old_path || '').toLowerCase()) {
            explorerSelectedTarget = { ...explorerSelectedTarget, path: res.new_path };
          }
          await refreshExplorerFolder();
          showToast(`Movido para ${dirRow ? dirRow.getAttribute('data-item-name') || 'pasta' : 'raiz'}.`);
        }
      } else if (res && res.error) {
        showToast(res.error);
      }
    } catch (err) {
      showToast(`Falha ao mover: ${err.message || err}`);
    }
  };

  container.ondragend = () => {
    explorerDraggedPath = '';
    clearExplorerDragStyles(container);
  };

  if (window.renderIcons) window.renderIcons(container);
}

const EXPLORER_DRAG_MIME = 'application/x-toolbox-explorer-path';
let explorerContextTarget = null;
let explorerSelectedTarget = null;
let explorerDraggedPath = '';
let explorerCreateState = { kind: 'file', parentDir: '' };

function isExplorerInternalDragEvent(e) {
  if (explorerDraggedPath) return true;
  const types = e && e.dataTransfer && e.dataTransfer.types;
  if (!types) return false;
  return Array.from(types).includes(EXPLORER_DRAG_MIME);
}

function isPathSameOrInside(sourcePath, candidateDestDir) {
  const norm = (p) => String(p || '').replace(/[\\]+/g, '/').replace(/\/+$/, '').toLowerCase();
  const src = norm(sourcePath);
  const dst = norm(candidateDestDir);
  if (!src || !dst) return false;
  return src === dst || dst.startsWith(`${src}/`);
}

function clearExplorerDragStyles(container) {
  const root = container || document.getElementById('fileTreeList');
  if (!root) return;
  root.classList.remove('is-root-drop-target');
  root.querySelectorAll('.is-dragging, .is-drop-target').forEach((el) => {
    el.classList.remove('is-dragging', 'is-drop-target');
  });
}

function handleExplorerF2Rename() {
  if (explorerSelectedTarget && explorerSelectedTarget.path) {
    openExplorerRenameModal(explorerSelectedTarget);
    return;
  }
  const activeTab = getActiveTab();
  const rootFolder = globalState.openedFolder || '';
  if (activeTab && activeTab.filePath && rootFolder) {
    const norm = (p) => String(p || '').replace(/[\\]+/g, '/').replace(/\/+$/, '').toLowerCase();
    const fileNorm = norm(activeTab.filePath);
    const rootNorm = norm(rootFolder);
    if (fileNorm.startsWith(`${rootNorm}/`)) {
      const name = String(activeTab.filePath).replace(/^.*[\\/]/, '');
      openExplorerRenameModal({ path: activeTab.filePath, name, isDir: false });
    }
  }
}

function _resolveParentDirFromPath(target) {
  const rootPath = globalState.openedFolder || '';
  if (!target || !target.path || target.isEmptyArea) return rootPath;
  if (target.isDir) return target.path;
  const normalized = String(target.path).replace(/[\\/]+$/, '');
  const idx = Math.max(normalized.lastIndexOf('/'), normalized.lastIndexOf('\\'));
  if (idx <= 0) return rootPath;
  return normalized.slice(0, idx);
}

function openExplorerContextMenu(x, y) {
  dismissAllContextMenus();
  hideReaderSelectionToolbar();
  const menu = document.getElementById('explorerContextMenu');
  if (!menu) return;
  const manageSection = document.getElementById('explorerCtxManageSection');
  if (manageSection) {
    const showManage = Boolean(explorerContextTarget && !explorerContextTarget.isEmptyArea && explorerContextTarget.path);
    manageSection.style.display = showManage ? 'block' : 'none';
  }
  positionContextMenu(menu, x, y);
  if (window.renderIcons) window.renderIcons(menu);
}

function handleExplorerContextAction(action) {
  const target = explorerContextTarget;
  dismissAllContextMenus();
  if (action === 'create-file' || action === 'create-dir') {
    const parentDir = _resolveParentDirFromPath(target);
    openExplorerCreateModal(action === 'create-file' ? 'file' : 'dir', parentDir);
    return;
  }
  if (!target || !target.path) return;
  triggerExplorerAction(action, target);
}

function triggerExplorerAction(action, target) {
  explorerContextTarget = target;
  if (action === 'create-file') {
    openExplorerCreateModal('file', _resolveParentDirFromPath(target));
  } else if (action === 'create-dir') {
    openExplorerCreateModal('dir', _resolveParentDirFromPath(target));
  } else if (action === 'rename') {
    openExplorerRenameModal(target);
  } else if (action === 'move') {
    openExplorerMoveModal(target);
  } else if (action === 'delete') {
    openExplorerDeleteModal(target);
  }
}

function openExplorerCreateModal(kind, parentDir = '') {
  if (!globalState.openedFolder) {
    showToast('Abra uma pasta no Explorador primeiro.');
    return;
  }
  const safeKind = kind === 'dir' ? 'dir' : 'file';
  const resolvedParent = parentDir || globalState.openedFolder;
  explorerCreateState = { kind: safeKind, parentDir: resolvedParent };

  const modal = document.getElementById('modalExplorerCreate');
  const titleEl = document.getElementById('explorerCreateTitle');
  const labelEl = document.getElementById('explorerCreateLabel');
  const input = document.getElementById('explorerCreateInput');
  if (!modal || !input) return;

  if (titleEl) {
    titleEl.innerHTML = safeKind === 'dir'
      ? '<span data-icon="folder-plus"></span> Nova Pasta'
      : '<span data-icon="file-plus"></span> Novo Arquivo';
  }
  if (labelEl) {
    const shortParent = resolvedParent.split(/[\\/]/).filter(Boolean).pop() || resolvedParent;
    labelEl.textContent = safeKind === 'dir'
      ? `Criar pasta em "${shortParent}" (suporta caminhos como a/b/c):`
      : `Criar arquivo em "${shortParent}" (suporta caminhos como teste/teste.md):`;
  }
  input.placeholder = safeKind === 'dir' ? 'Ex.: docs ou docs/subpasta' : 'Ex.: nota.md ou teste/teste.md';
  input.value = '';
  input.onkeydown = (ev) => {
    if (ev.key === 'Enter') {
      ev.preventDefault();
      confirmExplorerCreate();
    } else if (ev.key === 'Escape') {
      ev.preventDefault();
      closeExplorerCreateModal();
    }
  };

  modal.style.display = 'flex';
  input.focus();
  if (window.renderIcons) window.renderIcons(modal);
}

function closeExplorerCreateModal() {
  const modal = document.getElementById('modalExplorerCreate');
  if (modal) modal.style.display = 'none';
}

async function confirmExplorerCreate() {
  const input = document.getElementById('explorerCreateInput');
  if (!input) return;
  const relPath = input.value.trim();
  if (!relPath) {
    showToast('Informe um nome ou caminho relativo.');
    return;
  }
  const { kind, parentDir } = explorerCreateState;
  const rootPath = globalState.openedFolder || '';
  if (!window.pywebview || !window.pywebview.api) return;

  try {
    const res = kind === 'dir'
      ? await window.pywebview.api.create_directory(parentDir, relPath, rootPath)
      : await window.pywebview.api.create_file(parentDir, relPath, rootPath, '');
    if (res && res.success) {
      closeExplorerCreateModal();
      if (parentDir) explorerExpandedDirs.add(parentDir);
      if (Array.isArray(res.created_dirs)) {
        res.created_dirs.forEach((d) => explorerExpandedDirs.add(d));
      }
      if (kind === 'dir' && res.path) explorerExpandedDirs.add(res.path);
      if (globalState.isExplorerCollapsed) {
        globalState.isExplorerCollapsed = false;
        applyExplorerCollapseState();
      }
      await refreshExplorerFolder();
      if (kind === 'file' && res.path) {
        openOrFocusFile(res.name || 'sem-titulo.md', res.path, '', Date.now());
        showToast(`Arquivo criado: ${res.name}`);
      } else {
        showToast(`Pasta criada: ${res.name}`);
      }
    } else {
      showToast((res && res.error) || 'Falha ao criar item.');
    }
  } catch (err) {
    console.error('Erro ao criar item no Explorador:', err);
    logPluginEvent('ERROR', 'markdown-viewer.explorer', `Erro ao criar item: ${err && err.message ? err.message : err}`);
    showToast('Erro ao criar item no Explorador.');
  }
}

function _normalizePathCmp(p) {
  return String(p || '').replace(/[\\/]+$/, '').toLowerCase();
}

function _syncTabsAfterPathChange(oldPath, newPath, isDir) {
  const oldNorm = _normalizePathCmp(oldPath);
  const oldPrefix = oldNorm + (oldPath.includes('\\') ? '\\' : '/');
  for (const tab of tabs) {
    if (!tab.filePath) continue;
    const tNorm = _normalizePathCmp(tab.filePath);
    if (!isDir && tNorm === oldNorm) {
      tab.filePath = newPath;
      const parts = newPath.split(/[\\/]/);
      tab.title = parts[parts.length - 1] || tab.title;
    } else if (isDir && (tNorm === oldNorm || tNorm.startsWith(oldPrefix))) {
      const suffix = tab.filePath.slice(oldPath.replace(/[\\/]+$/, '').length);
      tab.filePath = newPath.replace(/[\\/]+$/, '') + suffix;
    }
  }
  renderTabs();
  scheduleSessionSave(150);
}

function _syncTabsAfterDelete(deletedPath, isDir) {
  const delNorm = _normalizePathCmp(deletedPath);
  const delPrefix = delNorm + (deletedPath.includes('\\') ? '\\' : '/');
  let affected = 0;
  for (const tab of tabs) {
    if (!tab.filePath) continue;
    const tNorm = _normalizePathCmp(tab.filePath);
    const match = isDir ? (tNorm === delNorm || tNorm.startsWith(delPrefix)) : tNorm === delNorm;
    if (match) {
      tab.filePath = '';
      tab.isDirty = true;
      affected += 1;
    }
  }
  if (affected > 0) {
    renderTabs();
    scheduleSessionSave(150);
    showToast(`${affected} aba(s) desvinculada(s) do item removido.`);
  }
}

function _collectDirsFromTree(nodes, out = []) {
  for (const node of nodes || []) {
    if (node.type === 'dir') {
      out.push({ path: node.path, name: node.name });
      _collectDirsFromTree(node.children || [], out);
    }
  }
  return out;
}

function openExplorerRenameModal(target) {
  const modal = document.getElementById('modalExplorerRename');
  const label = document.getElementById('explorerRenameLabel');
  const input = document.getElementById('explorerRenameInput');
  if (!modal || !input || !target) return;
  explorerContextTarget = target;
  if (label) label.textContent = `Renomear ${target.isDir ? 'pasta' : 'arquivo'} "${target.name}":`;
  input.value = target.name || '';
  modal.style.display = 'flex';
  input.focus();
  input.select();
  if (window.renderIcons) window.renderIcons(modal);
}

function closeExplorerRenameModal() {
  const modal = document.getElementById('modalExplorerRename');
  if (modal) modal.style.display = 'none';
}

async function confirmExplorerRename() {
  const target = explorerContextTarget;
  const input = document.getElementById('explorerRenameInput');
  if (!target || !input) return;
  const newName = input.value.trim();
  if (!newName) {
    showToast('Informe um nome válido.');
    return;
  }
  try {
    const res = await window.pywebview.api.rename_path(target.path, newName, globalState.openedFolder);
    if (res && res.success) {
      closeExplorerRenameModal();
      if (!res.unchanged) {
        _syncTabsAfterPathChange(res.old_path, res.new_path, Boolean(res.is_dir));
      }
      await refreshExplorerFolder();
      showToast(`Renomeado para "${res.name}".`);
    } else {
      showToast((res && res.error) || 'Falha ao renomear.');
    }
  } catch (err) {
    console.error('Erro ao renomear:', err);
    logPluginEvent('ERROR', 'markdown-viewer.explorer', `Erro ao renomear: ${err && err.message ? err.message : err}`);
    showToast('Erro ao renomear item.');
  }
}

function openExplorerMoveModal(target) {
  const modal = document.getElementById('modalExplorerMove');
  const label = document.getElementById('explorerMoveLabel');
  const select = document.getElementById('explorerMoveSelect');
  if (!modal || !select) return;
  if (label) label.textContent = `Mover "${target.name}" para:`;
  const rootPath = globalState.openedFolder || '';
  const dirs = [{ path: rootPath, name: '(Raiz)' }, ..._collectDirsFromTree(explorerTree)];
  const srcNorm = _normalizePathCmp(target.path);
  select.innerHTML = dirs
    .filter((d) => {
      if (!target.isDir) return true;
      const dNorm = _normalizePathCmp(d.path);
      return dNorm !== srcNorm && !dNorm.startsWith(srcNorm + '\\') && !dNorm.startsWith(srcNorm + '/');
    })
    .map((d) => `<option value="${escapeHtml(d.path)}">${escapeHtml(d.name)} — ${escapeHtml(d.path)}</option>`)
    .join('');
  modal.style.display = 'flex';
  select.focus();
  if (window.renderIcons) window.renderIcons(modal);
}

function closeExplorerMoveModal() {
  const modal = document.getElementById('modalExplorerMove');
  if (modal) modal.style.display = 'none';
}

async function confirmExplorerMove() {
  const target = explorerContextTarget;
  const select = document.getElementById('explorerMoveSelect');
  if (!target || !select) return;
  const destDir = select.value;
  try {
    const res = await window.pywebview.api.move_path(target.path, destDir, globalState.openedFolder);
    if (res && res.success) {
      closeExplorerMoveModal();
      if (!res.unchanged) {
        _syncTabsAfterPathChange(res.old_path, res.new_path, Boolean(res.is_dir));
      }
      await refreshExplorerFolder();
      showToast(`"${res.name}" movido com sucesso.`);
    } else {
      showToast((res && res.error) || 'Falha ao mover.');
    }
  } catch (err) {
    console.error('Erro ao mover:', err);
    logPluginEvent('ERROR', 'markdown-viewer.explorer', `Erro ao mover: ${err && err.message ? err.message : err}`);
    showToast('Erro ao mover item.');
  }
}

function openExplorerDeleteModal(target) {
  const modal = document.getElementById('modalExplorerDelete');
  const msg = document.getElementById('explorerDeleteMessage');
  if (!modal) return;
  if (msg) {
    msg.textContent = target.isDir
      ? `Tem certeza de que deseja apagar a pasta "${target.name}" e todo o seu conteúdo?`
      : `Tem certeza de que deseja apagar o arquivo "${target.name}"?`;
  }
  modal.style.display = 'flex';
  if (window.renderIcons) window.renderIcons(modal);
}

function closeExplorerDeleteModal() {
  const modal = document.getElementById('modalExplorerDelete');
  if (modal) modal.style.display = 'none';
}

async function confirmExplorerDelete() {
  const target = explorerContextTarget;
  if (!target) return;
  try {
    const res = await window.pywebview.api.delete_path(target.path, globalState.openedFolder);
    if (res && res.success) {
      closeExplorerDeleteModal();
      _syncTabsAfterDelete(res.path, Boolean(res.is_dir));
      await refreshExplorerFolder();
      showToast(`"${res.name}" removido.`);
    } else {
      showToast((res && res.error) || 'Falha ao apagar.');
    }
  } catch (err) {
    console.error('Erro ao apagar:', err);
    logPluginEvent('ERROR', 'markdown-viewer.explorer', `Erro ao apagar: ${err && err.message ? err.message : err}`);
    showToast('Erro ao apagar item.');
  }
}

const CODE_BLOCK_LANGUAGES = [
  { id: 'sql', label: 'SQL' },
  { id: 'json', label: 'JSON' },
  { id: 'xml', label: 'XML' },
  { id: 'yaml', label: 'YAML' },
  { id: 'javascript', label: 'JavaScript' },
  { id: 'powershell', label: 'PowerShell' },
  { id: 'bash', label: 'Bash' },
  { id: 'log', label: 'Log' },
  { id: 'text', label: 'Texto' },
  { id: '', label: 'Texto Simples (sem linguagem)' },
];

const EDITOR_INSERT_SPECS = {
  bold: { before: '**', after: '**', placeholder: 'texto em negrito', block: false, toggleMarker: true },
  italic: { before: '*', after: '*', placeholder: 'texto em itálico', block: false, toggleMarker: true },
  strike: { before: '~~', after: '~~', placeholder: 'texto tachado', block: false, toggleMarker: true },
  h1: { before: '# ', after: '', placeholder: 'Título Principal', block: true },
  h2: { before: '## ', after: '', placeholder: 'Seção', block: true },
  h3: { before: '### ', after: '', placeholder: 'Subseção', block: true },
  ul: {
    before: '',
    after: '',
    placeholder: '- Item 1\n- Item 2\n- Item 3',
    block: true,
    transformSelection: (sel) => sel.split(/\r?\n/).map((l) => (l.trim() ? `- ${l}` : l)).join('\n'),
  },
  ol: {
    before: '',
    after: '',
    placeholder: '1. Primeiro item\n2. Segundo item\n3. Terceiro item',
    block: true,
    transformSelection: (sel) => {
      let idx = 1;
      return sel.split(/\r?\n/).map((l) => (l.trim() ? `${idx++}. ${l}` : l)).join('\n');
    },
  },
  task: {
    before: '',
    after: '',
    placeholder: '- [ ] ',
    block: true,
    cursorAtEnd: true,
    transformSelection: (sel) => sel.split(/\r?\n/).map((l) => (l.trim() ? `- [ ] ${l}` : l)).join('\n'),
  },
  quote: {
    before: '> ',
    after: '',
    placeholder: 'Texto da citação',
    block: true,
    transformSelection: (sel) => sel.split(/\r?\n/).join('\n> '),
  },
  'callout-note': { before: '> **Nota:** ', after: '', placeholder: 'Descrição da nota.', block: true },
  'callout-important': { before: '> **Importante:** ', after: '', placeholder: 'Informação relevante.', block: true },
  'callout-warning': { before: '> **Atenção:** ', after: '', placeholder: 'Esta ação pode causar impactos.', block: true },
  'callout-tip': { before: '> **Dica:** ', after: '', placeholder: 'Utilize esta abordagem para otimizar o processo.', block: true },
  'callout-obs': { before: '> **Observação:** ', after: '', placeholder: 'Informação complementar.', block: true },
  'callout-error': { before: '> **Erro:** ', after: '', placeholder: 'Descreva o problema encontrado.', block: true },
  'callout-success': { before: '> **Sucesso:** ', after: '', placeholder: 'Operação realizada com sucesso.', block: true },
  image: { before: '![', after: '](imagem.png)', placeholder: 'Descrição da imagem', block: false },
  hr: { before: '---', after: '', placeholder: '', block: true },
  table: {
    before: '',
    after: '',
    placeholder: '| Coluna 1 | Coluna 2 |\n|----------|----------|\n| Valor 1  | Valor 2  |',
    block: true,
  },
  details: {
    before: '<details>\n<summary>Clique para expandir</summary>\n\n',
    after: '\n\n</details>',
    placeholder: 'Conteúdo oculto.',
    block: true,
  },
  'inline-code': { before: '`', after: '`', placeholder: 'código', block: false, toggleMarker: true },
};

function computeInlineToggle(value, start, end, before, after) {
  const bLen = before.length;
  const aLen = after.length;
  const selected = value.substring(start, end);
  if (!selected) return null;

  const isItalicStar = before === '*' && after === '*';

  // Caso 1: marcadores estão incluídos dentro da seleção
  if (selected.length >= bLen + aLen && selected.startsWith(before) && selected.endsWith(after)) {
    const inner = selected.slice(bLen, selected.length - aLen);
    const falseBoldMatch = isItalicStar
      && selected.startsWith('**')
      && selected.endsWith('**')
      && !(selected.startsWith('***') && selected.endsWith('***'));
    if (!falseBoldMatch) {
      return {
        from: start,
        to: end,
        replacement: inner,
        selStart: start,
        selEnd: start + inner.length,
      };
    }
  }

  // Caso 2: marcadores estão imediatamente ao redor da seleção
  if (start >= bLen && end + aLen <= value.length) {
    const prev = value.slice(start - bLen, start);
    const next = value.slice(end, end + aLen);
    if (prev === before && next === after) {
      const falseOuterBold = isItalicStar
        && start >= 2
        && end + 2 <= value.length
        && value.slice(start - 2, start) === '**'
        && value.slice(end, end + 2) === '**'
        && !(start >= 3 && value.slice(start - 3, start) === '***');
      if (!falseOuterBold) {
        return {
          from: start - bLen,
          to: end + aLen,
          replacement: selected,
          selStart: start - bLen,
          selEnd: start - bLen + selected.length,
        };
      }
    }
  }
  return null;
}

/**
 * Insere ou envolve texto selecionado no editor (com suporte a toggle inline),
 * posicionando o cursor/seleção na região editável e sincronizando o estado da aba.
 * @param {object} spec
 */
function applyEditorInsert(spec) {
  if (!spec) return;
  if (cmEditor) {
    cmEditor.focus();
    const sel = cmEditor.getSelection();
    const start = sel.start;
    const end = sel.end;
    const value = cmEditor.getValue();
    const selected = value.substring(start, end);

    if (spec.toggleMarker && selected) {
      const toggled = computeInlineToggle(value, start, end, spec.before, spec.after);
      if (toggled) {
        if (typeof cmEditor.replaceRange === 'function') {
          cmEditor.replaceRange(toggled.from, toggled.to, toggled.replacement);
        } else {
          cmEditor.setSelection(toggled.from, toggled.to);
          cmEditor.replaceSelection(toggled.replacement);
        }
        cmEditor.setSelection(toggled.selStart, toggled.selEnd);
        syncEditorStateAfterChange();
        return;
      }
    }

    const needsLeadingNewline = spec.block && start > 0 && value[start - 1] !== '\n';
    const needsTrailingNewline = spec.block && end < value.length && value[end] !== '\n';

    const body = selected
      ? (spec.transformSelection ? spec.transformSelection(selected) : selected)
      : spec.placeholder;

    const prefix = (needsLeadingNewline ? '\n' : '') + spec.before;
    const suffix = spec.after + (needsTrailingNewline ? '\n' : '');
    const insertion = prefix + body + suffix;

    cmEditor.replaceSelection(insertion);
    const contentStart = start + prefix.length;
    const contentEnd = contentStart + body.length;
    const placeAtEnd = Boolean(selected || spec.cursorAtEnd);
    cmEditor.setSelection(placeAtEnd ? contentEnd : contentStart, contentEnd);
    syncEditorStateAfterChange();
    return;
  }

  const textarea = document.getElementById('editorTextarea');
  if (!textarea) return;

  textarea.focus();
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const value = textarea.value;
  const selected = value.substring(start, end);

  if (spec.toggleMarker && selected) {
    const toggled = computeInlineToggle(value, start, end, spec.before, spec.after);
    if (toggled) {
      textarea.setSelectionRange(toggled.from, toggled.to);
      insertTextPreservingUndo(textarea, toggled.replacement);
      textarea.setSelectionRange(toggled.selStart, toggled.selEnd);
      syncEditorStateAfterChange();
      return;
    }
  }

  const needsLeadingNewline = spec.block && start > 0 && value[start - 1] !== '\n';
  const needsTrailingNewline = spec.block && end < value.length && value[end] !== '\n';

  const body = selected
    ? (spec.transformSelection ? spec.transformSelection(selected) : selected)
    : spec.placeholder;

  const prefix = (needsLeadingNewline ? '\n' : '') + spec.before;
  const suffix = spec.after + (needsTrailingNewline ? '\n' : '');
  const insertion = prefix + body + suffix;

  insertTextPreservingUndo(textarea, insertion);

  const contentStart = start + prefix.length;
  const contentEnd = contentStart + body.length;
  const placeAtEnd = Boolean(selected || spec.cursorAtEnd);
  textarea.setSelectionRange(placeAtEnd ? contentEnd : contentStart, contentEnd);

  syncEditorStateAfterChange();
}

function insertLinkAction() {
  if (cmEditor) {
    cmEditor.focus();
    const sel = cmEditor.getSelection();
    const selected = cmEditor.getValue().substring(sel.start, sel.end);
    if (!selected) {
      applyEditorInsert({ before: '[', after: '](https://exemplo.com)', placeholder: 'Texto do Link', block: false });
      return;
    }
    if (/^https?:\/\/\S+$/i.test(selected.trim())) {
      const url = selected.trim();
      cmEditor.replaceSelection(`[Texto do Link](${url})`);
      cmEditor.setSelection(sel.start + 1, sel.start + 1 + 'Texto do Link'.length);
    } else {
      const defaultUrl = 'https://exemplo.com';
      cmEditor.replaceSelection(`[${selected}](${defaultUrl})`);
      const urlStart = sel.start + selected.length + 3;
      cmEditor.setSelection(urlStart, urlStart + defaultUrl.length);
    }
    syncEditorStateAfterChange();
    return;
  }

  const textarea = document.getElementById('editorTextarea');
  if (!textarea) return;

  textarea.focus();
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const selected = textarea.value.substring(start, end);

  if (!selected) {
    applyEditorInsert({ before: '[', after: '](https://exemplo.com)', placeholder: 'Texto do Link', block: false });
    return;
  }

  if (/^https?:\/\/\S+$/i.test(selected.trim())) {
    const url = selected.trim();
    const insertion = `[Texto do Link](${url})`;
    insertTextPreservingUndo(textarea, insertion);
    textarea.setSelectionRange(start + 1, start + 1 + 'Texto do Link'.length);
  } else {
    const defaultUrl = 'https://exemplo.com';
    const insertion = `[${selected}](${defaultUrl})`;
    insertTextPreservingUndo(textarea, insertion);
    const urlStart = start + selected.length + 3;
    textarea.setSelectionRange(urlStart, urlStart + defaultUrl.length);
  }

  syncEditorStateAfterChange();
}

/**
 * Insere um bloco de código cercado na posição do cursor ou envolve o texto selecionado.
 * @param {string} language - Identificador da linguagem (ex.: 'sql', 'json', '')
 */
function insertCodeBlock(language = '') {
  if (cmEditor) {
    cmEditor.focus();
    const sel = cmEditor.getSelection();
    const start = sel.start;
    const end = sel.end;
    const value = cmEditor.getValue();
    const selected = value.substring(start, end);

    const fence = selected.includes('```') ? '~~~~' : '```';
    const leadingNewline = start > 0 && value[start - 1] !== '\n' ? '\n' : '';
    const trailingNewline = end < value.length && value[end] !== '\n' ? '\n' : '';
    const openLine = `${fence}${language}\n`;
    const closeLine = selected.endsWith('\n') ? fence : `\n${fence}`;
    const insertion = `${leadingNewline}${openLine}${selected}${closeLine}${trailingNewline}`;

    cmEditor.replaceSelection(insertion);
    const innerStart = start + leadingNewline.length + openLine.length;
    const cursorPos = innerStart + selected.length;
    cmEditor.setSelection(cursorPos, cursorPos);
    syncEditorStateAfterChange();
    return;
  }

  const textarea = document.getElementById('editorTextarea');
  if (!textarea) return;

  textarea.focus();
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const value = textarea.value;
  const selected = value.substring(start, end);

  const fence = selected.includes('```') ? '~~~~' : '```';
  const leadingNewline = start > 0 && value[start - 1] !== '\n' ? '\n' : '';
  const trailingNewline = end < value.length && value[end] !== '\n' ? '\n' : '';

  const openLine = `${fence}${language}\n`;
  const closeLine = selected.endsWith('\n') ? fence : `\n${fence}`;

  const insertion = `${leadingNewline}${openLine}${selected}${closeLine}${trailingNewline}`;

  insertTextPreservingUndo(textarea, insertion);

  const innerStart = start + leadingNewline.length + openLine.length;
  const cursorPos = innerStart + selected.length;
  textarea.setSelectionRange(cursorPos, cursorPos);

  syncEditorStateAfterChange();
}

function closeAllEditorDropdowns() {
  document.querySelectorAll('.editor-dropdown.open').forEach((dd) => {
    dd.classList.remove('open');
    const trigger = dd.querySelector('.editor-dropdown-trigger');
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
  });
}

function setupEditorToolbar() {
  const toolbar = document.getElementById('editorToolbar');
  if (!toolbar) return;

  // Popular menu de linguagens dinamicamente a partir de CODE_BLOCK_LANGUAGES
  const codeMenu = document.getElementById('codeBlockDropdownMenu');
  if (codeMenu && codeMenu.children.length === 0) {
    CODE_BLOCK_LANGUAGES.forEach((lang) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'editor-dropdown-item';
      btn.setAttribute('role', 'menuitem');
      btn.setAttribute('data-code-lang', lang.id);

      const labelSpan = document.createElement('span');
      labelSpan.textContent = lang.label;
      btn.appendChild(labelSpan);

      if (lang.id) {
        const tagSpan = document.createElement('span');
        tagSpan.className = 'editor-dropdown-item-tag';
        tagSpan.textContent = lang.id;
        btn.appendChild(tagSpan);
      }

      codeMenu.appendChild(btn);
    });
  }

  toolbar.addEventListener('click', (e) => {
    const trigger = e.target.closest('.editor-dropdown-trigger');
    if (trigger) {
      e.stopPropagation();
      const dropdown = trigger.closest('.editor-dropdown');
      const wasOpen = dropdown?.classList.contains('open');
      closeAllEditorDropdowns();
      if (dropdown && !wasOpen) {
        dropdown.classList.add('open');
        trigger.setAttribute('aria-expanded', 'true');
      }
      return;
    }

    const codeLangBtn = e.target.closest('[data-code-lang]');
    if (codeLangBtn) {
      const lang = codeLangBtn.getAttribute('data-code-lang') || '';
      closeAllEditorDropdowns();
      insertCodeBlock(lang);
      return;
    }

    const insertBtn = e.target.closest('[data-insert-action]');
    if (insertBtn) {
      const action = insertBtn.getAttribute('data-insert-action');
      closeAllEditorDropdowns();
      if (action === 'link') {
        if (e.ctrlKey || e.metaKey) {
          e.preventDefault();
          openInsertLinkModal();
        } else {
          insertLinkAction();
        }
      } else if (action === 'image' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        handleInsertImageFromDisk();
      } else if (EDITOR_INSERT_SPECS[action]) {
        applyEditorInsert(EDITOR_INSERT_SPECS[action]);
      }
    }
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.editor-dropdown')) {
      closeAllEditorDropdowns();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeAllEditorDropdowns();
    }
  });
}

// ─────────────────── Formatação Direta no Modo Leitor (#334) ───────────────────

function buildFencedCodeRanges(markdown) {
  const ranges = [];
  if (!markdown) return ranges;
  const lineRe = /[^\n]*(\n|$)/g;
  let offset = 0;
  let inFence = false;
  let fenceChar = null;
  let fenceLen = 0;
  let blockStart = 0;
  let m;

  while ((m = lineRe.exec(markdown)) !== null) {
    const rawLine = m[0];
    if (!rawLine && m.index >= markdown.length) break;
    const lineNoNl = rawLine.replace(/\r?\n$/, '');
    const fenceMatch = lineNoNl.match(/^\s*(`{3,}|~{3,})/);

    if (!inFence) {
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
        blockStart = offset;
      }
    } else if (fenceMatch && fenceMatch[1][0] === fenceChar && fenceMatch[1].length >= fenceLen && /^\s*(`{3,}|~{3,})\s*$/.test(lineNoNl)) {
      ranges.push([blockStart, offset + rawLine.length]);
      inFence = false;
      fenceChar = null;
      fenceLen = 0;
    }

    offset += rawLine.length;
    if (m.index === lineRe.lastIndex) lineRe.lastIndex++;
  }

  if (inFence) {
    ranges.push([blockStart, markdown.length]);
  }
  return ranges;
}

function isRangeInFencedCode(start, end, fencedRanges) {
  for (let i = 0; i < fencedRanges.length; i++) {
    const [rs, re] = fencedRanges[i];
    if (start < re && end > rs) return true;
  }
  return false;
}

/**
 * Localiza de forma inequívoca uma seleção de texto do Preview no Markdown bruto,
 * ignorando blocos de código cercados (``` / ~~~).
 */
function findUniqueMarkdownSpan(markdown, selectedText, beforeContext = '', afterContext = '') {
  const md = String(markdown ?? '');
  const sel = String(selectedText ?? '');
  if (!sel || !sel.trim()) {
    return { found: false, reason: 'empty' };
  }

  const fencedRanges = buildFencedCodeRanges(md);
  const findAllOutsideFence = (needle, targetOffset, targetLen) => {
    const hits = [];
    if (!needle) return hits;
    let from = 0;
    while (from <= md.length - needle.length) {
      const idx = md.indexOf(needle, from);
      if (idx === -1) break;
      const tStart = idx + targetOffset;
      const tEnd = tStart + targetLen;
      if (!isRangeInFencedCode(tStart, tEnd, fencedRanges)) {
        hits.push({ start: tStart, end: tEnd });
      }
      from = idx + 1;
    }
    return hits;
  };

  const before = String(beforeContext ?? '');
  const after = String(afterContext ?? '');

  // 1. Match com contexto completo (before + sel + after)
  if (before || after) {
    const ctxHits = findAllOutsideFence(before + sel + after, before.length, sel.length);
    if (ctxHits.length === 1) {
      return { found: true, start: ctxHits[0].start, end: ctxHits[0].end };
    }
    if (ctxHits.length > 1) {
      return { found: false, reason: 'ambiguous' };
    }
  }

  // 2. Fallback: ocorrência única exata apenas de selectedText fora de code blocks
  const directHits = findAllOutsideFence(sel, 0, sel.length);
  if (directHits.length === 1) {
    return { found: true, start: directHits[0].start, end: directHits[0].end };
  }
  if (directHits.length > 1) {
    return { found: false, reason: 'ambiguous' };
  }
  return { found: false, reason: 'not_found' };
}

function capturePreviewSelectionContext() {
  const preview = document.getElementById('previewContent');
  if (!preview || !window.getSelection) return null;
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
  const range = sel.getRangeAt(0);
  if (!preview.contains(range.commonAncestorContainer)) return null;

  const selectedText = sel.toString();
  if (!selectedText || !selectedText.trim()) return null;

  const blockTags = new Set(['P', 'LI', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'TD', 'TH', 'BLOCKQUOTE', 'DIV', 'PRE']);
  let blockEl = range.commonAncestorContainer.nodeType === 1
    ? range.commonAncestorContainer
    : range.commonAncestorContainer.parentElement;
  while (blockEl && blockEl !== preview && !blockTags.has(blockEl.tagName)) {
    blockEl = blockEl.parentElement;
  }

  let beforeContext = '';
  let afterContext = '';
  if (blockEl && blockEl !== preview && typeof document.createRange === 'function') {
    try {
      const preRange = document.createRange();
      preRange.selectNodeContents(blockEl);
      preRange.setEnd(range.startContainer, range.startOffset);
      beforeContext = preRange.toString().slice(-20);

      const postRange = document.createRange();
      postRange.selectNodeContents(blockEl);
      postRange.setStart(range.endContainer, range.endOffset);
      afterContext = postRange.toString().slice(0, 20);
    } catch {
      beforeContext = '';
      afterContext = '';
    }
  }

  const rect = typeof range.getBoundingClientRect === 'function'
    ? range.getBoundingClientRect()
    : null;

  return { selectedText, beforeContext, afterContext, rect };
}

function hideReaderSelectionToolbar() {
  const toolbar = document.getElementById('readerSelectionToolbar');
  if (toolbar) toolbar.style.display = 'none';
}

function updateReaderSelectionToolbar() {
  const toolbar = document.getElementById('readerSelectionToolbar');
  if (!toolbar) return;
  if (globalState.viewMode !== 'reader') {
    hideReaderSelectionToolbar();
    return;
  }
  const captured = capturePreviewSelectionContext();
  if (!captured || !captured.rect || (captured.rect.width === 0 && captured.rect.height === 0)) {
    hideReaderSelectionToolbar();
    lastReaderSelectionCtx = null;
    return;
  }
  lastReaderSelectionCtx = captured;
  toolbar.style.display = 'flex';
  const tbRect = typeof toolbar.getBoundingClientRect === 'function'
    ? toolbar.getBoundingClientRect()
    : { width: 240, height: 36 };
  const vw = window.innerWidth || 1024;
  const vh = window.innerHeight || 768;
  const margin = 8;
  const rawLeft = captured.rect.left + (captured.rect.width / 2) - ((tbRect.width || 240) / 2);
  let rawTop = captured.rect.top - (tbRect.height || 36) - 8;
  if (rawTop < margin) rawTop = captured.rect.bottom + 8;

  toolbar.style.left = `${Math.max(margin, Math.min(rawLeft, vw - (tbRect.width || 240) - margin))}px`;
  toolbar.style.top = `${Math.max(margin, Math.min(rawTop, vh - (tbRect.height || 36) - margin))}px`;
  if (window.renderIcons) window.renderIcons(toolbar);
}

function applyFormatFromPreviewSelection(action, capturedCtx = null) {
  const ctx = capturedCtx || capturePreviewSelectionContext();
  if (!ctx || !ctx.selectedText || !ctx.selectedText.trim()) {
    hideReaderSelectionToolbar();
    return { applied: false, reason: 'empty' };
  }

  const markdown = getEditorValue();
  const span = findUniqueMarkdownSpan(markdown, ctx.selectedText, ctx.beforeContext, ctx.afterContext);
  if (!span.found) {
    showToast('Seleção ambígua no modo Leitor. Use o modo Dividido/Editor para formatar com precisão.');
    hideReaderSelectionToolbar();
    return { applied: false, reason: span.reason };
  }

  let replacement = '';
  if (action === 'link') {
    const selected = markdown.slice(span.start, span.end);
    if (/^https?:\/\/\S+$/i.test(selected.trim())) {
      replacement = `[Texto do Link](${selected.trim()})`;
    } else {
      replacement = `[${selected}](https://exemplo.com)`;
    }
  } else {
    const spec = EDITOR_INSERT_SPECS[action];
    if (!spec) return { applied: false, reason: 'unknown_action' };
    const toggled = spec.toggleMarker
      ? computeInlineToggle(markdown, span.start, span.end, spec.before, spec.after)
      : null;
    if (toggled) {
      if (cmEditor && typeof cmEditor.replaceRange === 'function') {
        cmEditor.replaceRange(toggled.from, toggled.to, toggled.replacement);
      } else {
        const ta = document.getElementById('editorTextarea');
        if (ta) {
          ta.setSelectionRange(toggled.from, toggled.to);
          insertTextPreservingUndo(ta, toggled.replacement);
        }
      }
      syncEditorStateAfterChange();
      hideReaderSelectionToolbar();
      return { applied: true, toggled: true, start: toggled.from, end: toggled.to };
    }
    replacement = `${spec.before}${markdown.slice(span.start, span.end)}${spec.after}`;
  }

  if (cmEditor && typeof cmEditor.replaceRange === 'function') {
    cmEditor.replaceRange(span.start, span.end, replacement);
  } else {
    const ta = document.getElementById('editorTextarea');
    if (ta) {
      ta.setSelectionRange(span.start, span.end);
      insertTextPreservingUndo(ta, replacement);
    }
  }

  syncEditorStateAfterChange();
  hideReaderSelectionToolbar();
  lastReaderSelectionCtx = null;
  if (window.getSelection) {
    try { window.getSelection().removeAllRanges(); } catch { /* noop */ }
  }
  return { applied: true, start: span.start, end: span.end, replacement };
}

function jumpFromPreviewToEditor(capturedCtx = null) {
  const ctx = capturedCtx || lastReaderSelectionCtx || capturePreviewSelectionContext();
  hideReaderSelectionToolbar();
  updateViewMode('split');
  focusEditor();
  if (!ctx || !ctx.selectedText) return;
  const markdown = getEditorValue();
  const span = findUniqueMarkdownSpan(markdown, ctx.selectedText, ctx.beforeContext, ctx.afterContext);
  let targetStart = -1;
  let targetEnd = -1;
  if (span.found) {
    targetStart = span.start;
    targetEnd = span.end;
  } else {
    const idx = markdown.indexOf(ctx.selectedText);
    if (idx !== -1) {
      targetStart = idx;
      targetEnd = idx + ctx.selectedText.length;
    }
  }
  if (targetStart >= 0) {
    const lineIndex = markdown.slice(0, targetStart).split(/\r?\n/).length - 1;
    if (cmEditor && typeof cmEditor.scrollToLine === 'function') {
      cmEditor.scrollToLine(lineIndex);
    }
    setEditorSelection(targetStart, targetEnd);
  }
}

document.addEventListener('DOMContentLoaded', init);

// Exports globais para chamadas inline no HTML
window.copyCode = copyCode;
window.toggleTheme = toggleTheme;
window.toggleTocCollapse = toggleTocCollapse;
window.applyExternalReload = applyExternalReload;
window.dismissExternalBanner = dismissExternalBanner;
window.handleNewTab = handleNewTab;
window.handleNewFile = handleNewFile;
window.handleOpenFile = handleOpenFile;
window.handleSaveFile = handleSaveFile;
window.handleExportHtml = handleExportHtml;
window.copyRawMarkdown = copyRawMarkdown;
window.updateViewMode = updateViewMode;
window.handleTabClick = handleTabClick;
window.handleTabCloseClick = handleTabCloseClick;
window.handleTabContextMenu = handleTabContextMenu;
window.handleContextMenuAction = handleContextMenuAction;
window.handleEditorContextAction = handleEditorContextAction;
window.handlePreviewContextAction = handlePreviewContextAction;
window.positionContextMenu = positionContextMenu;
window.findUniqueMarkdownSpan = findUniqueMarkdownSpan;
window.applyFormatFromPreviewSelection = applyFormatFromPreviewSelection;
window.hideReaderSelectionToolbar = hideReaderSelectionToolbar;
window.handleEditorKeyDown = handleEditorKeyDown;
window.EDITOR_INSERT_SPECS = EDITOR_INSERT_SPECS;
window.confirmCloseWithSave = confirmCloseWithSave;
window.confirmCloseWithoutSave = confirmCloseWithoutSave;
window.dismissCloseConfirmModal = dismissCloseConfirmModal;
window.applyEditorInsert = applyEditorInsert;
window.insertCodeBlock = insertCodeBlock;
window.fixPipeDelimitedTable = fixPipeDelimitedTable;
window.splitGfmRow = splitGfmRow;
window.formatGfmTableBlock = formatGfmTableBlock;
window.handleFormatTableAtCursor = handleFormatTableAtCursor;
window.MAX_FORMAT_TABLE_COLS = MAX_FORMAT_TABLE_COLS;
window.MAX_FORMAT_TABLE_CELLS = MAX_FORMAT_TABLE_CELLS;
window.buildPreviewLineMap = buildPreviewLineMap;
window.updateCursorStatus = updateCursorStatus;
window.toggleFocusMode = toggleFocusMode;
window.isSafeCssColor = isSafeCssColor;
window.stripJsonCommentsAndTrailingCommas = stripJsonCommentsAndTrailingCommas;
window.parseImportedEditorTheme = parseImportedEditorTheme;
window.handleImportThemeFile = handleImportThemeFile;
window.handleExportCurrentTheme = handleExportCurrentTheme;
window.handleRemoveImportedTheme = handleRemoveImportedTheme;
window.convertCbdsToMarkdownTable = convertCbdsToMarkdownTable;
window.convertCbdsToMarkdownTableAsync = convertCbdsToMarkdownTableAsync;
window.looksLikeCbdsSample = looksLikeCbdsSample;
window.CBDS_AUTO_PASTE_MAX_CHARS = CBDS_AUTO_PASTE_MAX_CHARS;
window.CBDS_AUTO_PASTE_MAX_LINES = CBDS_AUTO_PASTE_MAX_LINES;
window.openCbdsModal = openCbdsModal;
window.closeCbdsModal = closeCbdsModal;
window.handleCbdsPasteFromClipboard = handleCbdsPasteFromClipboard;
window.handleCbdsProcess = handleCbdsProcess;
window.handleCbdsCancel = handleCbdsCancel;
window.handleEditorPaste = handleEditorPaste;
window.extractBracketSections = extractBracketSections;
window.mergeTocWithBracketSections = mergeTocWithBracketSections;
window.toggleWrapMode = toggleWrapMode;
window.handleEditorThemeChange = handleEditorThemeChange;
window.openEditorThemeModal = openEditorThemeModal;
window.closeEditorThemeModal = closeEditorThemeModal;
window.resetEditorThemeDracula = resetEditorThemeDracula;
window.handleOpenFolder = handleOpenFolder;
window.handleCloseFolder = handleCloseFolder;
window.refreshExplorerFolder = refreshExplorerFolder;
window.toggleExplorerMdOnly = toggleExplorerMdOnly;
window.renderFileTree = renderFileTree;
window.toggleTaskCheckboxInMarkdown = toggleTaskCheckboxInMarkdown;
window.enableInteractiveCheckboxes = enableInteractiveCheckboxes;
window.decorateSemanticCallouts = decorateSemanticCallouts;
window.CODE_BLOCK_LANGUAGES = CODE_BLOCK_LANGUAGES;
window.readClipboardTextWithFallback = readClipboardTextWithFallback;
window.handleExplorerContextAction = handleExplorerContextAction;
window.toggleExplorerCollapse = toggleExplorerCollapse;
window.openExplorerCreateModal = openExplorerCreateModal;
window.closeExplorerCreateModal = closeExplorerCreateModal;
window.confirmExplorerCreate = confirmExplorerCreate;
window.openExplorerRenameModal = openExplorerRenameModal;
window.closeExplorerRenameModal = closeExplorerRenameModal;
window.confirmExplorerRename = confirmExplorerRename;
window.openExplorerMoveModal = openExplorerMoveModal;
window.closeExplorerMoveModal = closeExplorerMoveModal;
window.confirmExplorerMove = confirmExplorerMove;
window.openExplorerDeleteModal = openExplorerDeleteModal;
window.closeExplorerDeleteModal = closeExplorerDeleteModal;
window.confirmExplorerDelete = confirmExplorerDelete;
window.logPluginEvent = logPluginEvent;

// ─────────────────────── Pré-visualização Somente Leitura (#368) ───────────────────────

const MEDIA_IMAGE_EXTS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.ico', '.svg']);
const MEDIA_PDF_EXTS = new Set(['.pdf']);
const MEDIA_SHEET_EXTS = new Set(['.csv', '.xls', '.xlsx']);
const MEDIA_DOC_EXTS = new Set(['.docx', '.doc']);
const READ_ONLY_FILE_TYPES = new Set(['image', 'pdf', 'spreadsheet', 'document']);
const MEDIA_PAGE_SIZE = 200;

const PREVIEW_ALLOWED_TAGS = new Set([
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'p', 'br', 'hr', 'div', 'span',
  'strong', 'b', 'em', 'i', 'u', 's', 'sub', 'sup',
  'code', 'pre', 'blockquote',
  'ul', 'ol', 'li',
  'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
  'a', 'img',
]);
const PREVIEW_DROP_TAGS = new Set([
  'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math', 'form', 'noscript', 'template',
]);
const PREVIEW_ALLOWED_ATTRS = {
  a: new Set(['href', 'title']),
  img: new Set(['src', 'data-local-src', 'alt', 'title', 'width', 'height']),
  th: new Set(['colspan', 'rowspan']),
  td: new Set(['colspan', 'rowspan']),
  ol: new Set(['start']),
};
const PREVIEW_SAFE_IMG_DATA_RE = /^data:image\/(?:png|jpeg|jpg|gif|webp|bmp|x-icon|vnd\.microsoft\.icon|svg\+xml);base64,[a-z0-9+/=\s]+$/i;
const officeAssetLoadPromises = {};

function getFileExtLower(name) {
  const s = String(name || '');
  const idx = s.lastIndexOf('.');
  return idx >= 0 ? s.slice(idx).toLowerCase() : '';
}

function getClientFileType(name) {
  const ext = getFileExtLower(name);
  if (ext === '.md' || ext === '.markdown' || ext === '.mdown' || ext === '.mkd') return 'markdown';
  if (MEDIA_IMAGE_EXTS.has(ext)) return 'image';
  if (MEDIA_PDF_EXTS.has(ext)) return 'pdf';
  if (MEDIA_SHEET_EXTS.has(ext)) return 'spreadsheet';
  if (MEDIA_DOC_EXTS.has(ext)) return 'document';
  return 'text';
}

function isPreviewFilename(name) {
  const t = getClientFileType(name);
  return READ_ONLY_FILE_TYPES.has(t);
}

function isReadOnlyTab(tab) {
  if (!tab) return false;
  return Boolean(tab.readOnly) || READ_ONLY_FILE_TYPES.has(String(tab.fileType || '').toLowerCase());
}

function getIconForFileType(fileType) {
  if (fileType === 'image') return 'image';
  if (fileType === 'spreadsheet') return 'file-spreadsheet';
  return 'file-text';
}

function getTabIconName(tab) {
  if (!tab) return 'file-text';
  if (isReadOnlyTab(tab)) return getIconForFileType(tab.fileType || getClientFileType(tab.filePath || tab.title));
  return 'file-text';
}

function formatPreviewBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function escapePreviewAttr(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function isSafePreviewHref(url) {
  const trimmed = String(url || '').trim();
  if (!trimmed) return false;
  if (trimmed.startsWith('#')) return true;
  const compact = trimmed.replace(/[\x00-\x20]+/g, '').toLowerCase();
  return compact.startsWith('http:') || compact.startsWith('https:') || compact.startsWith('mailto:');
}

function isSafeLocalImgSrc(url) {
  const trimmed = String(url || '').trim();
  if (!trimmed) return false;
  const compact = trimmed.replace(/[\x00-\x20]+/g, '').toLowerCase();
  if (
    compact.startsWith('//') ||
    compact.startsWith('javascript:') ||
    compact.startsWith('vbscript:') ||
    compact.startsWith('data:') ||
    compact.startsWith('http:') ||
    compact.startsWith('https:') ||
    compact.startsWith('ftp:')
  ) {
    return false;
  }
  return true;
}

function sanitizePreviewHtml(rawHtml) {
  if (!rawHtml || typeof rawHtml !== 'string') return '';
  let input = rawHtml.replace(/<!--[\s\S]*?-->/g, '');
  for (const tag of PREVIEW_DROP_TAGS) {
    const pairRe = new RegExp(`<${tag}\\b[^>]*>[\\s\\S]*?<\\/${tag}>`, 'gi');
    const openRe = new RegExp(`<${tag}\\b[^>]*\\/?>`, 'gi');
    input = input.replace(pairRe, '').replace(openRe, '');
  }
  const tagRe = /<\/?([a-zA-Z][a-zA-Z0-9:-]*)((?:\s+[^<>]*?)?)\s*(\/?)>/g;
  const attrRe = /([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
  return input.replace(tagRe, (fullMatch, rawTagName, rawAttrs, selfClose) => {
    const isClosing = fullMatch.startsWith('</');
    const tag = String(rawTagName).toLowerCase();
    if (!PREVIEW_ALLOWED_TAGS.has(tag)) return '';
    if (isClosing) return `</${tag}>`;
    const allowed = PREVIEW_ALLOWED_ATTRS[tag];
    const safeAttrs = [];
    if (allowed && rawAttrs) {
      attrRe.lastIndex = 0;
      let m;
      while ((m = attrRe.exec(rawAttrs)) !== null) {
        const attrName = m[1].toLowerCase();
        if (attrName.startsWith('on') || attrName === 'style' || !allowed.has(attrName)) continue;
        const rawVal = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : (m[4] || ''));
        if (attrName === 'href') {
          if (!isSafePreviewHref(rawVal)) continue;
          safeAttrs.push(`href="${escapePreviewAttr(rawVal)}"`);
          if (!rawVal.trim().startsWith('#')) safeAttrs.push('rel="noopener noreferrer"');
        } else if (attrName === 'src') {
          const trimmedSrc = rawVal.trim();
          if (PREVIEW_SAFE_IMG_DATA_RE.test(trimmedSrc)) {
            safeAttrs.push(`src="${escapePreviewAttr(trimmedSrc)}"`);
          } else if (tag === 'img' && isSafeLocalImgSrc(trimmedSrc)) {
            safeAttrs.push(`data-local-src="${escapePreviewAttr(trimmedSrc)}"`);
          } else {
            continue;
          }
        } else if (attrName === 'data-local-src') {
          const trimmedLocal = rawVal.trim();
          if (tag === 'img' && isSafeLocalImgSrc(trimmedLocal)) {
            safeAttrs.push(`data-local-src="${escapePreviewAttr(trimmedLocal)}"`);
          } else {
            continue;
          }
        } else if (attrName === 'colspan' || attrName === 'rowspan' || attrName === 'start' || attrName === 'width' || attrName === 'height') {
          const num = parseInt(rawVal, 10);
          if (!Number.isFinite(num) || num < 0) continue;
          safeAttrs.push(`${attrName}="${num}"`);
        } else {
          safeAttrs.push(`${attrName}="${escapePreviewAttr(rawVal)}"`);
        }
      }
    }
    const attrStr = safeAttrs.length ? ` ${safeAttrs.join(' ')}` : '';
    const closeSlash = (tag === 'br' || tag === 'hr' || tag === 'img') && selfClose ? ' /' : '';
    return `<${tag}${attrStr}${closeSlash}>`;
  });
}

function sanitizePreviewDom(rootEl) {
  if (!rootEl || typeof rootEl.querySelectorAll !== 'function') return;
  const all = Array.from(rootEl.querySelectorAll('*'));
  for (const el of all) {
    const tag = el.tagName.toLowerCase();
    if (PREVIEW_DROP_TAGS.has(tag)) {
      el.remove();
      continue;
    }
    if (!PREVIEW_ALLOWED_TAGS.has(tag)) {
      const parent = el.parentNode;
      if (parent) {
        while (el.firstChild) parent.insertBefore(el.firstChild, el);
        parent.removeChild(el);
      }
      continue;
    }
    const allowed = PREVIEW_ALLOWED_ATTRS[tag] || new Set();
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      if (name === 'rel' && tag === 'a') continue;
      if (name.startsWith('on') || name === 'style' || !allowed.has(name)) {
        el.removeAttribute(attr.name);
      } else if (name === 'href' && !isSafePreviewHref(attr.value)) {
        el.removeAttribute(attr.name);
      } else if (name === 'src') {
        const trimmedSrc = String(attr.value || '').trim();
        if (!PREVIEW_SAFE_IMG_DATA_RE.test(trimmedSrc)) {
          if (tag === 'img' && isSafeLocalImgSrc(trimmedSrc)) {
            el.setAttribute('data-local-src', trimmedSrc);
          }
          el.removeAttribute(attr.name);
        }
      } else if (name === 'data-local-src') {
        const trimmedLocal = String(attr.value || '').trim();
        if (tag !== 'img' || !isSafeLocalImgSrc(trimmedLocal)) {
          el.removeAttribute(attr.name);
        }
      }
    }
  }
}

function base64ToUint8ArrayPreview(b64) {
  const bin = atob(b64 || '');
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

function createBlobUrlFromBase64(b64, mime) {
  const bytes = base64ToUint8ArrayPreview(b64);
  const blob = new Blob([bytes], { type: mime });
  return URL.createObjectURL(blob);
}

function revokeTabBlobUrl(tab) {
  if (tab && tab.blobUrl) {
    try { URL.revokeObjectURL(tab.blobUrl); } catch (_) {}
    tab.blobUrl = '';
  }
}

function applyReadOnlyUiState(isRO) {
  const main = document.getElementById('mainLayout');
  const roBadge = document.getElementById('readOnlyHeaderBadge');
  const mediaPane = document.getElementById('mediaPreviewPane');
  const btnSave = document.getElementById('btnSaveFile');
  const btnCopyMd = document.getElementById('btnCopyMd');
  const btnExportHtml = document.getElementById('btnExportHtml');
  const modeSwitcher = document.getElementById('modeSwitcher');

  if (roBadge) roBadge.classList.toggle('hidden', !isRO);
  if (mediaPane) mediaPane.classList.toggle('hidden', !isRO);

  [btnSave, btnCopyMd, btnExportHtml].forEach(btn => {
    if (!btn) return;
    btn.disabled = Boolean(isRO);
    btn.classList.toggle('is-readonly-disabled', Boolean(isRO));
  });
  if (modeSwitcher) {
    modeSwitcher.classList.toggle('is-readonly-disabled', Boolean(isRO));
    modeSwitcher.querySelectorAll('button').forEach(b => { b.disabled = Boolean(isRO); });
  }

  if (main) {
    if (isRO) {
      main.classList.remove('layout-split', 'layout-reader', 'layout-editor');
      main.classList.add('layout-media-preview');
      main.classList.toggle('no-sidebar', !globalState.openedFolder);
    } else {
      main.classList.remove('layout-media-preview', 'no-sidebar');
      const mode = globalState.viewMode || 'split';
      main.classList.toggle('layout-reader', mode === 'reader');
      main.classList.toggle('layout-editor', mode === 'editor');
      main.classList.toggle('layout-split', mode !== 'reader' && mode !== 'editor');
    }
  }
}

async function ensureOfficeAssetLoaded(assetName) {
  if (assetName === 'xlsx' && window.XLSX) return true;
  if (assetName === 'mammoth' && window.mammoth) return true;
  if (officeAssetLoadPromises[assetName]) return officeAssetLoadPromises[assetName];

  officeAssetLoadPromises[assetName] = (async () => {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_office_viewer_asset) {
      throw new Error('API do office-viewer indisponível.');
    }
    const res = await window.pywebview.api.get_office_viewer_asset(assetName);
    if (!res || !res.success || !res.content) {
      throw new Error((res && res.error) || `Falha ao carregar asset ${assetName}.`);
    }
    const script = document.createElement('script');
    script.setAttribute('data-office-asset', assetName);
    script.textContent = res.content;
    document.head.appendChild(script);
    return true;
  })();

  try {
    return await officeAssetLoadPromises[assetName];
  } catch (err) {
    delete officeAssetLoadPromises[assetName];
    throw err;
  }
}

function detectPreviewCsvDelimiter(text) {
  const lines = String(text || '').replace(/^\uFEFF/, '').split(/\r?\n/).filter(l => l.trim().length > 0).slice(0, 20);
  if (!lines.length) return ',';
  let best = ',', bestScore = -1;
  for (const delim of [',', ';', '\t']) {
    const counts = lines.map(line => {
      let c = 0, inQ = false;
      for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '"') { if (inQ && line[i + 1] === '"') i++; else inQ = !inQ; }
        else if (ch === delim && !inQ) c++;
      }
      return c;
    });
    const total = counts.reduce((a, b) => a + b, 0);
    if (!total) continue;
    const score = total * 2 + counts.filter(c => c > 0).length * 10 + counts.filter(c => c === counts[0]).length * 15;
    if (score > bestScore) { bestScore = score; best = delim; }
  }
  return best;
}

function parsePreviewWorkbook(payload) {
  let workbook;
  if (payload.type === 'csv') {
    const delim = detectPreviewCsvDelimiter(payload.text || '');
    workbook = window.XLSX.read(payload.text || '', { type: 'string', FS: delim, raw: false, cellDates: true });
  } else {
    const bytes = base64ToUint8ArrayPreview(payload.base64 || '');
    workbook = window.XLSX.read(bytes, { type: 'array', cellDates: true, cellNF: true, cellText: true });
  }
  const sheets = {};
  for (const name of workbook.SheetNames) {
    const ws = workbook.Sheets[name];
    if (!ws || !ws['!ref']) {
      sheets[name] = { headers: [], rows: [] };
      continue;
    }
    const range = window.XLSX.utils.decode_range(ws['!ref']);
    const maxR = Math.min(range.e.r, range.s.r + 25000);
    const maxC = Math.min(range.e.c, range.s.c + 150);
    const matrix = [];
    for (let r = range.s.r; r <= maxR; r++) {
      const row = [];
      for (let c = range.s.c; c <= maxC; c++) {
        const cell = ws[window.XLSX.utils.encode_cell({ r, c })];
        if (!cell) row.push('');
        else if (cell.w !== undefined && cell.w !== null) row.push(String(cell.w));
        else if (cell.v instanceof Date && !Number.isNaN(cell.v.getTime())) row.push(cell.v.toLocaleDateString('pt-BR'));
        else row.push(cell.v !== undefined && cell.v !== null ? String(cell.v) : '');
      }
      matrix.push(row);
    }
    const headers = matrix.length ? matrix[0].map((v, i) => (String(v).trim() ? String(v) : `Col ${i + 1}`)) : [];
    const rows = matrix.length > 1 ? matrix.slice(1) : [];
    sheets[name] = { headers, rows };
  }
  return { sheetNames: workbook.SheetNames, sheets };
}

async function applyPreviewPayloadToTab(tab, payload) {
  revokeTabBlobUrl(tab);
  tab.needsHydration = false;
  tab.loadingPreview = false;
  tab.previewError = '';
  tab.officeViewerMissing = false;
  tab.officeViewerMessage = '';
  tab.previewSize = payload.size || 0;
  tab.lastMtime = payload.mtime || tab.lastMtime || 0;
  tab.previewExt = payload.extension || getFileExtLower(payload.filename || payload.path);
  tab.previewSubType = payload.type || '';
  tab.fileType = payload.fileType || getClientFileType(payload.filename || payload.path);

  if (!payload.success) {
    tab.previewError = payload.error || 'Não foi possível pré-visualizar este arquivo.';
    return;
  }

  if (payload.officeViewerMissing) {
    tab.officeViewerMissing = true;
    tab.officeViewerMessage = payload.message || 'Instale o plugin Visualizador de Documentos (office-viewer) pelo Marketplace do Toolbox para visualizar este arquivo.';
    return;
  }

  if (tab.fileType === 'image') {
    tab.dataUrl = payload.data_url || '';
    tab.imageZoom = tab.imageZoom || 100;
    tab.imageFit = tab.imageFit !== false;
    return;
  }

  if (tab.fileType === 'pdf') {
    tab.blobUrl = payload.base64 ? createBlobUrlFromBase64(payload.base64, 'application/pdf') : '';
    return;
  }

  if (tab.fileType === 'spreadsheet') {
    try {
      await ensureOfficeAssetLoaded('xlsx');
      tab.sheetData = parsePreviewWorkbook(payload);
      tab.detectedEncoding = payload.encoding || tab.csvEncoding || 'auto';
      if (!tab.activeSheet || !tab.sheetData.sheets[tab.activeSheet]) {
        tab.activeSheet = tab.sheetData.sheetNames[0] || '';
      }
      tab.sheetPage = 1;
    } catch (err) {
      tab.previewError = `Falha ao renderizar planilha: ${err.message || err}`;
    }
    return;
  }

  if (tab.fileType === 'document') {
    if (payload.type === 'docx') {
      try {
        await ensureOfficeAssetLoaded('mammoth');
        const bytes = base64ToUint8ArrayPreview(payload.base64 || '');
        const res = await window.mammoth.convertToHtml({ arrayBuffer: bytes.buffer });
        tab.docHtml = sanitizePreviewHtml(res.value || '');
        tab.docText = '';
        tab.legacyWarning = false;
      } catch (err) {
        tab.previewError = `Falha ao renderizar documento .docx: ${err.message || err}`;
      }
    } else {
      tab.docHtml = '';
      tab.docText = payload.text || '(Nenhum texto legível encontrado neste arquivo .doc)';
      tab.legacyWarning = Boolean(payload.legacyWarning);
    }
  }
}

async function openOrFocusPreviewFile(payload) {
  if (!payload || !payload.path) return null;
  const existing = tabs.find(t => t.filePath && t.filePath.toLowerCase() === payload.path.toLowerCase());
  const tab = existing || {
    id: `tab-${tabIdSeq++}`,
    title: payload.filename || payload.path.split(/[\\/]/).pop(),
    filePath: payload.path,
    fileType: payload.fileType || getClientFileType(payload.filename || payload.path),
    readOnly: true,
    content: '',
    savedContent: '',
    isDirty: false,
    lastMtime: payload.mtime || 0,
    pendingExternalContent: null,
    pendingExternalMtime: 0,
    scrollTop: 0,
    cursorPos: { start: 0, end: 0 },
    lastToc: [],
    imageZoom: 100,
    imageFit: true,
    csvEncoding: 'auto',
    activeSheet: '',
    sheetSearch: '',
    sheetPage: 1,
    sheetSortCol: null,
    sheetSortDir: null,
    dataUrl: '',
    blobUrl: '',
    sheetData: null,
    docHtml: '',
    docText: '',
    legacyWarning: false,
    previewError: '',
    officeViewerMissing: false,
    officeViewerMessage: '',
    previewSize: 0,
    previewExt: '',
    previewSubType: '',
    needsHydration: false,
    loadingPreview: false,
  };

  if (!existing) tabs.push(tab);
  await applyPreviewPayloadToTab(tab, payload);
  renderTabs();
  activateTab(tab.id);
  scheduleSessionSave(150);
  return tab;
}

async function hydrateReadOnlyTab(tab, encoding = null) {
  if (!tab || !tab.filePath || !window.pywebview || !window.pywebview.api || !window.pywebview.api.read_preview_file) return;
  tab.loadingPreview = true;
  try {
    const res = await window.pywebview.api.read_preview_file(tab.filePath, encoding || tab.csvEncoding || 'auto');
    await applyPreviewPayloadToTab(tab, res || { success: false, error: 'Resposta vazia ao ler arquivo.' });
  } catch (err) {
    tab.loadingPreview = false;
    tab.previewError = `Falha ao abrir arquivo: ${err.message || err}`;
  }
  if (activeTabId === tab.id) {
    renderMediaPreviewTab(tab);
    updateStats();
  }
}

function renderMediaPreviewTab(tab) {
  if (!tab) return;
  const metaEl = document.getElementById('mediaPreviewMeta');
  const imgControls = document.getElementById('mediaImageControls');
  const pdfControls = document.getElementById('mediaPdfControls');
  const sheetControls = document.getElementById('mediaSheetControls');
  const stages = ['mediaImageWrap', 'mediaPdfWrap', 'mediaSheetWrap', 'mediaDocWrap', 'mediaMissingOfficeCard', 'mediaErrorCard'];
  stages.forEach(id => {
    const el = document.getElementById(id);
    if (el) el.classList.add('hidden');
  });
  [imgControls, pdfControls, sheetControls].forEach(el => { if (el) el.classList.add('hidden'); });

  const sizeLabel = tab.previewSize ? ` • ${formatPreviewBytes(tab.previewSize)}` : '';
  if (metaEl) metaEl.textContent = `${tab.title}${sizeLabel}`;

  if (tab.loadingPreview) {
    const errCard = document.getElementById('mediaErrorCard');
    const errMsg = document.getElementById('mediaErrorMsg');
    if (errCard && errMsg) {
      errMsg.textContent = 'Carregando pré-visualização...';
      errCard.classList.remove('hidden');
    }
    return;
  }

  if (tab.officeViewerMissing) {
    const card = document.getElementById('mediaMissingOfficeCard');
    const msg = document.getElementById('mediaMissingOfficeMsg');
    if (msg && tab.officeViewerMessage) msg.textContent = tab.officeViewerMessage;
    if (card) card.classList.remove('hidden');
    if (window.renderIcons) window.renderIcons(card);
    return;
  }

  if (tab.previewError) {
    const card = document.getElementById('mediaErrorCard');
    const msg = document.getElementById('mediaErrorMsg');
    if (msg) msg.textContent = tab.previewError;
    if (card) card.classList.remove('hidden');
    if (window.renderIcons) window.renderIcons(card);
    return;
  }

  if (tab.fileType === 'image') {
    const wrap = document.getElementById('mediaImageWrap');
    const img = document.getElementById('mediaPreviewImg');
    if (img) {
      img.src = tab.dataUrl || '';
      img.alt = tab.title;
      applyMediaImageZoomUi(tab);
    }
    if (wrap) wrap.classList.remove('hidden');
    if (imgControls) imgControls.classList.remove('hidden');
    return;
  }

  if (tab.fileType === 'pdf') {
    const wrap = document.getElementById('mediaPdfWrap');
    const frame = document.getElementById('mediaPdfFrame');
    if (frame && frame.src !== (tab.blobUrl || '')) frame.src = tab.blobUrl || 'about:blank';
    if (wrap) wrap.classList.remove('hidden');
    if (pdfControls) pdfControls.classList.remove('hidden');
    if (window.renderIcons) window.renderIcons(pdfControls);
    return;
  }

  if (tab.fileType === 'spreadsheet') {
    const wrap = document.getElementById('mediaSheetWrap');
    const csvWrap = document.getElementById('mediaCsvEncodingWrap');
    const csvSel = document.getElementById('mediaCsvEncodingSelect');
    const searchInput = document.getElementById('mediaSheetSearchInput');
    if (csvWrap) csvWrap.classList.toggle('hidden', tab.previewSubType !== 'csv' && getFileExtLower(tab.filePath || tab.title) !== '.csv');
    if (csvSel) csvSel.value = tab.csvEncoding || 'auto';
    if (searchInput) searchInput.value = tab.sheetSearch || '';
    if (sheetControls) sheetControls.classList.remove('hidden');
    if (wrap) wrap.classList.remove('hidden');
    renderMediaSpreadsheet(tab);
    return;
  }

  if (tab.fileType === 'document') {
    const wrap = document.getElementById('mediaDocWrap');
    const banner = document.getElementById('mediaLegacyDocBanner');
    const content = document.getElementById('mediaDocContent');
    if (content) {
      content.innerHTML = '';
      if (tab.docHtml) {
        content.innerHTML = tab.docHtml;
        sanitizePreviewDom(content);
      } else {
        const pre = document.createElement('pre');
        pre.className = 'doc-legacy-text';
        pre.textContent = tab.docText || '';
        content.appendChild(pre);
      }
    }
    if (banner) banner.classList.toggle('hidden', !tab.legacyWarning);
    if (wrap) wrap.classList.remove('hidden');
    if (window.renderIcons) window.renderIcons(wrap);
  }
}

function applyMediaImageZoomUi(tab) {
  const img = document.getElementById('mediaPreviewImg');
  const resetBtn = document.getElementById('btnMediaImageZoomReset');
  const fitBtn = document.getElementById('btnMediaImageFit');
  const zoom = Math.min(400, Math.max(20, Number(tab.imageZoom) || 100));
  tab.imageZoom = zoom;
  if (img) {
    img.classList.toggle('is-fit', Boolean(tab.imageFit));
    img.style.width = tab.imageFit ? '' : `${zoom}%`;
  }
  if (resetBtn) resetBtn.textContent = `${zoom}%`;
  if (fitBtn) fitBtn.classList.toggle('is-active', Boolean(tab.imageFit));
  syncZoomControlUi();
}

const TEXT_ZOOM_RANGE = { mode: 'text', min: 60, max: 200, step: 10 };
const IMAGE_ZOOM_RANGE = { mode: 'image', min: 20, max: 400, step: 20 };

function getActiveZoomRange(tab = getActiveTab()) {
  if (tab && String(tab.fileType || '').toLowerCase() === 'pdf') {
    return { mode: 'pdf', disabled: true, min: 100, max: 100, step: 0 };
  }
  if (tab && String(tab.fileType || '').toLowerCase() === 'image') {
    return IMAGE_ZOOM_RANGE;
  }
  return TEXT_ZOOM_RANGE;
}

function clampZoomValue(value, range) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return 100;
  return Math.min(range.max, Math.max(range.min, Math.round(numeric)));
}

function applyTextZoomFactor(percent) {
  const safe = clampZoomValue(percent, TEXT_ZOOM_RANGE);
  globalState.zoomPercent = safe;
  if (typeof document !== 'undefined' && document.documentElement && document.documentElement.style) {
    document.documentElement.style.setProperty('--editor-zoom-factor', String(safe / 100));
  }
  if (cmEditor && cmEditor.view && typeof cmEditor.view.requestMeasure === 'function') {
    try {
      cmEditor.view.requestMeasure();
    } catch (_) {
      // ignora caso a view esteja em teardown
    }
  }
  return safe;
}

function syncZoomControlUi(tab = getActiveTab()) {
  if (typeof document === 'undefined' || !document.getElementById) return;
  const widget = document.getElementById('zoomControlWidget');
  const sep = document.getElementById('zoomControlSep');
  const btnOut = document.getElementById('btnZoomOut');
  const btnReset = document.getElementById('btnZoomReset');
  const btnIn = document.getElementById('btnZoomIn');
  if (!widget) return;

  const range = getActiveZoomRange(tab);
  if (range.disabled) {
    widget.classList.add('hidden');
    if (sep) sep.classList.add('hidden');
    if (btnOut) btnOut.disabled = true;
    if (btnReset) btnReset.disabled = true;
    if (btnIn) btnIn.disabled = true;
    return;
  }

  widget.classList.remove('hidden');
  if (sep) sep.classList.remove('hidden');

  const current = range.mode === 'image'
    ? clampZoomValue(tab ? tab.imageZoom : 100, range)
    : clampZoomValue(globalState.zoomPercent, range);

  if (btnReset) {
    btnReset.disabled = false;
    btnReset.textContent = `${current}%`;
  }
  if (btnOut) btnOut.disabled = current <= range.min;
  if (btnIn) btnIn.disabled = current >= range.max;
}

function applyZoom(value, tab = getActiveTab()) {
  const range = getActiveZoomRange(tab);
  if (range.disabled) {
    syncZoomControlUi(tab);
    return null;
  }
  const next = clampZoomValue(value, range);
  if (range.mode === 'image' && tab) {
    tab.imageFit = false;
    tab.imageZoom = next;
    applyMediaImageZoomUi(tab);
    return next;
  }
  applyTextZoomFactor(next);
  syncZoomControlUi(tab);
  scheduleSessionSave(300);
  return next;
}

function adjustZoom(direction) {
  const tab = getActiveTab();
  const range = getActiveZoomRange(tab);
  if (range.disabled) return null;
  const dir = Number(direction) < 0 ? -1 : 1;
  const current = range.mode === 'image'
    ? clampZoomValue(tab ? tab.imageZoom : 100, range)
    : clampZoomValue(globalState.zoomPercent, range);
  return applyZoom(current + dir * range.step, tab);
}

function resetZoom() {
  return applyZoom(100, getActiveTab());
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('wheel', (e) => {
    if (!e || (!e.ctrlKey && !e.metaKey)) return;
    const range = getActiveZoomRange(getActiveTab());
    if (range.disabled) return;
    if (typeof e.preventDefault === 'function') e.preventDefault();
    if (!e.deltaY) return;
    adjustZoom(e.deltaY < 0 ? 1 : -1);
  }, { passive: false });
}

function adjustMediaImageZoom(delta) {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'image') return;
  tab.imageFit = false;
  tab.imageZoom = Math.min(400, Math.max(20, (Number(tab.imageZoom) || 100) + delta));
  applyMediaImageZoomUi(tab);
}

function resetMediaImageZoom() {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'image') return;
  tab.imageFit = false;
  tab.imageZoom = 100;
  applyMediaImageZoomUi(tab);
}

function toggleMediaImageFit() {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'image') return;
  tab.imageFit = !tab.imageFit;
  applyMediaImageZoomUi(tab);
}

async function handleOpenPreviewExternal() {
  const tab = getActiveTab();
  if (!tab || !tab.filePath) return;
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_preview_external) return;
  const res = await window.pywebview.api.open_preview_external(tab.filePath);
  if (!res || !res.success) {
    showToast((res && res.error) || 'Não foi possível abrir no visualizador do sistema.');
  }
}

async function handleMediaCsvEncodingChange(encoding) {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'spreadsheet') return;
  tab.csvEncoding = encoding || 'auto';
  await hydrateReadOnlyTab(tab, tab.csvEncoding);
  scheduleSessionSave(150);
}

function handleMediaSheetSearch(query) {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'spreadsheet') return;
  tab.sheetSearch = String(query || '');
  tab.sheetPage = 1;
  renderMediaSpreadsheet(tab);
}

function stepMediaSheetPage(delta) {
  const tab = getActiveTab();
  if (!tab || tab.fileType !== 'spreadsheet') return;
  tab.sheetPage = (tab.sheetPage || 1) + delta;
  renderMediaSpreadsheet(tab);
}

function renderMediaSpreadsheet(tab) {
  const data = tab.sheetData;
  const tabsBar = document.getElementById('mediaSheetTabs');
  const thead = document.getElementById('mediaSheetThead');
  const tbody = document.getElementById('mediaSheetTbody');
  const emptyEl = document.getElementById('mediaSheetEmpty');
  const footerInfo = document.getElementById('mediaSheetFooterInfo');
  const pageInd = document.getElementById('mediaPageIndicator');
  const btnPrev = document.getElementById('btnMediaPagePrev');
  const btnNext = document.getElementById('btnMediaPageNext');
  if (!data || !tabsBar || !thead || !tbody) return;

  tabsBar.innerHTML = '';
  for (const name of data.sheetNames) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `media-sheet-tab-btn${name === tab.activeSheet ? ' active' : ''}`;
    b.textContent = name;
    b.onclick = () => {
      tab.activeSheet = name;
      tab.sheetPage = 1;
      tab.sheetSortCol = null;
      tab.sheetSortDir = null;
      renderMediaSpreadsheet(tab);
      scheduleSessionSave(150);
    };
    tabsBar.appendChild(b);
  }

  const sheet = data.sheets[tab.activeSheet] || { headers: [], rows: [] };
  thead.innerHTML = '';
  const htr = document.createElement('tr');
  const numTh = document.createElement('th');
  numTh.className = 'row-num-col';
  numTh.textContent = '#';
  htr.appendChild(numTh);

  sheet.headers.forEach((h, colIdx) => {
    const th = document.createElement('th');
    const indicator = tab.sheetSortCol === colIdx ? (tab.sheetSortDir === 'asc' ? ' ▲' : ' ▼') : '';
    th.textContent = `${h}${indicator}`;
    th.onclick = () => {
      if (tab.sheetSortCol !== colIdx) { tab.sheetSortCol = colIdx; tab.sheetSortDir = 'asc'; }
      else if (tab.sheetSortDir === 'asc') { tab.sheetSortDir = 'desc'; }
      else { tab.sheetSortCol = null; tab.sheetSortDir = null; }
      tab.sheetPage = 1;
      renderMediaSpreadsheet(tab);
    };
    htr.appendChild(th);
  });
  thead.appendChild(htr);

  const q = String(tab.sheetSearch || '').trim().toLowerCase();
  let rows = sheet.rows.map((r, i) => ({ row: r, idx: i + 1 }));
  if (q) rows = rows.filter(item => item.row.some(cell => String(cell ?? '').toLowerCase().includes(q)));
  if (tab.sheetSortCol !== null && tab.sheetSortDir) {
    const col = tab.sheetSortCol;
    const mult = tab.sheetSortDir === 'asc' ? 1 : -1;
    rows.sort((a, b) => mult * String(a.row[col] ?? '').localeCompare(String(b.row[col] ?? ''), 'pt-BR', { numeric: true, sensitivity: 'base' }));
  }

  const totalPages = Math.max(1, Math.ceil(rows.length / MEDIA_PAGE_SIZE));
  tab.sheetPage = Math.min(Math.max(1, tab.sheetPage || 1), totalPages);
  const start = (tab.sheetPage - 1) * MEDIA_PAGE_SIZE;
  const pageItems = rows.slice(start, start + MEDIA_PAGE_SIZE);

  tbody.innerHTML = '';
  if (emptyEl) emptyEl.classList.toggle('hidden', pageItems.length > 0);
  const frag = document.createDocumentFragment();
  for (const item of pageItems) {
    const tr = document.createElement('tr');
    const nTd = document.createElement('td');
    nTd.className = 'row-num-cell';
    nTd.textContent = String(item.idx);
    tr.appendChild(nTd);
    for (let c = 0; c < sheet.headers.length; c++) {
      const td = document.createElement('td');
      const v = String(item.row[c] ?? '');
      td.textContent = v;
      td.title = v;
      tr.appendChild(td);
    }
    frag.appendChild(tr);
  }
  tbody.appendChild(frag);

  if (footerInfo) {
    const filteredTxt = rows.length !== sheet.rows.length ? ` (${rows.length} filtradas)` : '';
    const encTxt = tab.previewSubType === 'csv' ? ` • ${tab.detectedEncoding || tab.csvEncoding || 'auto'}` : '';
    footerInfo.textContent = `${tab.activeSheet} • ${sheet.rows.length}×${sheet.headers.length}${filteredTxt}${encTxt}`;
  }
  if (pageInd) pageInd.textContent = `Pág. ${tab.sheetPage} / ${totalPages}`;
  if (btnPrev) btnPrev.disabled = tab.sheetPage <= 1;
  if (btnNext) btnNext.disabled = tab.sheetPage >= totalPages;
}

window.getClientFileType = getClientFileType;
window.isPreviewFilename = isPreviewFilename;
window.isReadOnlyTab = isReadOnlyTab;
window.sanitizePreviewHtml = sanitizePreviewHtml;
window.adjustMediaImageZoom = adjustMediaImageZoom;
window.resetMediaImageZoom = resetMediaImageZoom;
window.toggleMediaImageFit = toggleMediaImageFit;
window.getActiveZoomRange = getActiveZoomRange;
window.applyZoom = applyZoom;
window.adjustZoom = adjustZoom;
window.resetZoom = resetZoom;
window.handleOpenPreviewExternal = handleOpenPreviewExternal;
window.handleMediaCsvEncodingChange = handleMediaCsvEncodingChange;
window.handleMediaSheetSearch = handleMediaSheetSearch;
window.stepMediaSheetPage = stepMediaSheetPage;

// ─────────────────── Modal Inserir Link & Modal Atalhos (#393) ───────────────────

function validateSafeLinkUrl(rawUrl) {
  const url = String(rawUrl || '').trim();
  if (!url) {
    return { valid: false, url: '', error: 'Informe uma URL ou caminho de destino.' };
  }
  if (/[\u0000-\u001f\u007f]/.test(url)) {
    return { valid: false, url: '', error: 'URL contém caracteres de controle inválidos.' };
  }
  const lower = url.replace(/\s+/g, '').toLowerCase();
  if (lower.startsWith('javascript:') || lower.startsWith('data:') || lower.startsWith('vbscript:')) {
    return { valid: false, url: '', error: 'Esquema de URL inseguro bloqueado. Use https://, http://, mailto:, âncora (#) ou caminho relativo.' };
  }
  if (/^[a-z][a-z0-9+.-]*:/i.test(url)) {
    if (!/^(https?:|mailto:)/i.test(url)) {
      return { valid: false, url: '', error: 'Esquema de URL não permitido. Use https://, http:// ou mailto:.' };
    }
  }
  return { valid: true, url, error: '' };
}

function getEditorSelectionText() {
  if (cmEditor) {
    const sel = cmEditor.getSelection();
    return cmEditor.getValue().substring(sel.start, sel.end);
  }
  const textarea = document.getElementById('editorTextarea');
  if (textarea) {
    return textarea.value.substring(textarea.selectionStart, textarea.selectionEnd);
  }
  return '';
}

function openInsertLinkModal() {
  const modal = document.getElementById('modalInsertLink');
  const textInput = document.getElementById('inputLinkText');
  const urlInput = document.getElementById('inputLinkUrl');
  const errEl = document.getElementById('insertLinkError');
  if (!modal || !textInput || !urlInput) return;

  const selected = getEditorSelectionText().trim();
  if (/^https?:\/\/\S+$/i.test(selected)) {
    textInput.value = '';
    urlInput.value = selected;
  } else {
    textInput.value = selected;
    urlInput.value = '';
  }

  if (errEl) {
    errEl.textContent = '';
    errEl.classList.add('hidden');
  }

  const onKey = (ev) => {
    if (ev.key === 'Enter') {
      ev.preventDefault();
      confirmInsertLink();
    } else if (ev.key === 'Escape') {
      ev.preventDefault();
      closeInsertLinkModal();
    }
  };
  textInput.onkeydown = onKey;
  urlInput.onkeydown = onKey;

  modal.style.display = 'flex';
  if (window.renderIcons) window.renderIcons(modal);
  setTimeout(() => {
    if (textInput.value && !urlInput.value) {
      urlInput.focus();
    } else {
      textInput.focus();
    }
  }, 20);
}

function closeInsertLinkModal() {
  const modal = document.getElementById('modalInsertLink');
  if (modal) modal.style.display = 'none';
}

function confirmInsertLink() {
  const textInput = document.getElementById('inputLinkText');
  const urlInput = document.getElementById('inputLinkUrl');
  const errEl = document.getElementById('insertLinkError');
  if (!textInput || !urlInput) return;

  const check = validateSafeLinkUrl(urlInput.value);
  if (!check.valid) {
    if (errEl) {
      errEl.textContent = check.error;
      errEl.classList.remove('hidden');
    }
    urlInput.focus();
    return;
  }

  const label = textInput.value.trim() || check.url;
  const markdown = `[${label}](${check.url})`;
  closeInsertLinkModal();

  if (cmEditor) {
    cmEditor.focus();
    cmEditor.replaceSelection(markdown);
    syncEditorStateAfterChange();
    return;
  }

  const textarea = document.getElementById('editorTextarea');
  if (textarea) {
    textarea.focus();
    insertTextPreservingUndo(textarea, markdown);
    syncEditorStateAfterChange();
  }
}

function openShortcutsModal() {
  const modal = document.getElementById('modalShortcuts');
  if (!modal) return;
  modal.style.display = 'flex';
  if (window.renderIcons) window.renderIcons(modal);
}

function closeShortcutsModal() {
  const modal = document.getElementById('modalShortcuts');
  if (modal) modal.style.display = 'none';
}

window.validateSafeLinkUrl = validateSafeLinkUrl;
window.openInsertLinkModal = openInsertLinkModal;
window.closeInsertLinkModal = closeInsertLinkModal;
window.confirmInsertLink = confirmInsertLink;
window.openShortcutsModal = openShortcutsModal;
window.closeShortcutsModal = closeShortcutsModal;

// ─────────────────── Imagens no Editor & Preview (#402) ───────────────────

const _previewImageCache = new Map();

async function handleInsertImageFromDisk() {
  const activeTab = getActiveTab();
  const mdPath = activeTab ? String(activeTab.filePath || '') : '';
  if (!mdPath) {
    showToast('Salve o arquivo Markdown antes de inserir uma imagem local com caminho relativo.');
    return;
  }
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.select_and_prepare_image !== 'function') {
    applyEditorInsert(EDITOR_INSERT_SPECS.image);
    return;
  }
  const res = await bridge.select_and_prepare_image(mdPath);
  if (!res || res.cancelled) return;
  if (!res.success) {
    showToast(res.error || 'Falha ao inserir imagem.');
    return;
  }

  const selText = getEditorSelectionText().trim();
  const rawAlt = selText || res.alt_text || 'imagem';
  const alt = rawAlt.replace(/([\[\]])/g, '\\$1');
  const rawPath = String(res.markdown_path || '').trim();
  const safePath = /[\s()]/.test(rawPath)
    ? rawPath
        .split('/')
        .map((seg) => encodeURIComponent(seg).replace(/[!'()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase()))
        .join('/')
    : rawPath;
  const snippet = `![${alt}](${safePath})`;

  if (cmEditor) {
    cmEditor.focus();
    cmEditor.replaceSelection(snippet);
    syncEditorStateAfterChange();
  } else {
    const textarea = document.getElementById('editorTextarea');
    if (textarea) {
      textarea.focus();
      insertTextPreservingUndo(textarea, snippet);
      syncEditorStateAfterChange();
    }
  }
  if (res.copied) {
    showToast(`Imagem copiada para ${res.markdown_path}.`);
  }
}

async function resolvePreviewImages(previewEl, mdPath) {
  if (!previewEl) return;
  const imgs = Array.from(previewEl.querySelectorAll('img'));
  if (!imgs.length) return;
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.resolve_preview_image !== 'function') return;

  const basePath = String(mdPath || '');
  await Promise.all(imgs.map(async (img) => {
    const rawSrc = String(img.getAttribute('data-local-src') || img.getAttribute('src') || '').trim();
    if (!rawSrc) return;
    if (/^(?:https?:\/\/|data:image\/)/i.test(rawSrc)) return;

    const cacheKey = `${basePath}::${rawSrc}`;
    if (_previewImageCache.has(cacheKey)) {
      const cached = _previewImageCache.get(cacheKey);
      if (cached && PREVIEW_SAFE_IMG_DATA_RE.test(cached)) {
        img.src = cached;
        img.removeAttribute('data-local-src');
        img.classList.remove('md-img-missing');
        return;
      }
    }

    try {
      const res = await bridge.resolve_preview_image(basePath, rawSrc);
      if (res && res.success && res.data_url && PREVIEW_SAFE_IMG_DATA_RE.test(res.data_url)) {
        _previewImageCache.set(cacheKey, res.data_url);
        img.src = res.data_url;
        img.removeAttribute('data-local-src');
        img.classList.remove('md-img-missing');
      } else {
        img.classList.add('md-img-missing');
        if (res && res.error) img.title = res.error;
      }
    } catch (_) {
      img.classList.add('md-img-missing');
    }
  }));
}

window.handleInsertImageFromDisk = handleInsertImageFromDisk;
window.resolvePreviewImages = resolvePreviewImages;
