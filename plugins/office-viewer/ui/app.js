/* ==========================================================================
 * Office Viewer (Visualizador de Documentos) — Frontend Logic
 * 100% offline, somente leitura, sanitização anti-XSS estrita
 * ========================================================================== */

(function (global) {
  "use strict";

  const PAGE_SIZE = 200;
  const SUPPORTED_EXTS = new Set([".csv", ".xls", ".xlsx", ".docx", ".doc"]);
  const ALLOWED_HTML_TAGS = new Set([
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "br", "hr", "div", "span",
    "strong", "b", "em", "i", "u", "s", "sub", "sup",
    "code", "pre", "blockquote",
    "ul", "ol", "li",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
    "a", "img",
  ]);
  const DROP_WITH_CONTENT_TAGS = new Set([
    "script", "style", "iframe", "object", "embed", "svg", "math", "form", "noscript", "template",
  ]);
  const ALLOWED_ATTRS = {
    a: new Set(["href", "title"]),
    img: new Set(["src", "alt", "title", "width", "height"]),
    th: new Set(["colspan", "rowspan"]),
    td: new Set(["colspan", "rowspan"]),
    ol: new Set(["start"]),
  };
  const SAFE_LINK_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);
  const SAFE_IMG_DATA_RE = /^data:image\/(?:png|jpeg|jpg|gif|webp);base64,[a-z0-9+/=\s]+$/i;
  const FORBIDDEN_SESSION_KEYS = new Set([
    "base64", "content", "text", "html", "bytes", "raw", "rows", "workbook", "data",
  ]);

  /* ------------------------------------------------------------------------
   * Helpers puros (exportados para testes automatizados em Node.js)
   * ------------------------------------------------------------------------ */

  function escapeHtmlAttr(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function isSafeHref(url) {
    const trimmed = String(url || "").trim();
    if (!trimmed) return false;
    if (trimmed.startsWith("#")) return true;
    const compact = trimmed.replace(/[\x00-\x20]+/g, "").toLowerCase();
    for (const proto of SAFE_LINK_PROTOCOLS) {
      if (compact.startsWith(proto)) return true;
    }
    return false;
  }

  function isSafeImgSrc(src) {
    const trimmed = String(src || "").trim();
    if (!trimmed) return false;
    if (SAFE_IMG_DATA_RE.test(trimmed)) return true;
    return false;
  }

  /**
   * Sanitizador anti-XSS baseado em allowlist (independente de DOM,
   * funcionando identicamente no WebView2 e em testes Node.js).
   */
  function sanitizeDocHtml(rawHtml) {
    if (!rawHtml || typeof rawHtml !== "string") return "";

    // 1. Remove blocos perigosos inteiros com conteúdo (inclusive aninhados/case-insensitive)
    let input = rawHtml.replace(/<!--[\s\S]*?-->/g, "");
    for (const tag of DROP_WITH_CONTENT_TAGS) {
      const pairRe = new RegExp(`<${tag}\\b[^>]*>[\\s\\S]*?<\\/${tag}>`, "gi");
      const openRe = new RegExp(`<${tag}\\b[^>]*\\/?>`, "gi");
      input = input.replace(pairRe, "").replace(openRe, "");
    }

    // 2. Percorre tags aplicando allowlist de nomes e atributos
    const tagRe = /<\/?([a-zA-Z][a-zA-Z0-9:-]*)((?:\s+[^<>]*?)?)\s*(\/?)>/g;
    const attrRe = /([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;

    return input.replace(tagRe, (fullMatch, rawTagName, rawAttrs, selfClose) => {
      const isClosing = fullMatch.startsWith("</");
      const tag = String(rawTagName).toLowerCase();
      if (!ALLOWED_HTML_TAGS.has(tag)) {
        return "";
      }
      if (isClosing) {
        return `</${tag}>`;
      }

      const allowed = ALLOWED_ATTRS[tag];
      const safeAttrs = [];
      if (allowed && rawAttrs) {
        attrRe.lastIndex = 0;
        let m;
        while ((m = attrRe.exec(rawAttrs)) !== null) {
          const attrName = m[1].toLowerCase();
          if (attrName.startsWith("on") || attrName === "style" || !allowed.has(attrName)) {
            continue;
          }
          const rawVal = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : (m[4] || ""));
          if (attrName === "href") {
            if (!isSafeHref(rawVal)) continue;
            safeAttrs.push(`href="${escapeHtmlAttr(rawVal)}"`);
            if (!rawVal.trim().startsWith("#")) {
              safeAttrs.push('rel="noopener noreferrer"');
            }
          } else if (attrName === "src") {
            if (!isSafeImgSrc(rawVal)) continue;
            safeAttrs.push(`src="${escapeHtmlAttr(rawVal)}"`);
          } else if (attrName === "colspan" || attrName === "rowspan" || attrName === "start" || attrName === "width" || attrName === "height") {
            const num = parseInt(rawVal, 10);
            if (!Number.isFinite(num) || num < 0) continue;
            safeAttrs.push(`${attrName}="${num}"`);
          } else {
            safeAttrs.push(`${attrName}="${escapeHtmlAttr(rawVal)}"`);
          }
        }
      }

      const attrStr = safeAttrs.length ? ` ${safeAttrs.join(" ")}` : "";
      const closeSlash = (tag === "br" || tag === "hr" || tag === "img") && selfClose ? " /" : "";
      return `<${tag}${attrStr}${closeSlash}>`;
    });
  }

  /**
   * Defesa em profundidade: revalida o DOM após parse no navegador.
   */
  function sanitizeContainerDom(rootEl) {
    if (!rootEl || typeof rootEl.querySelectorAll !== "function") return;
    const all = Array.from(rootEl.querySelectorAll("*"));
    for (const el of all) {
      const tag = el.tagName.toLowerCase();
      if (DROP_WITH_CONTENT_TAGS.has(tag)) {
        el.remove();
        continue;
      }
      if (!ALLOWED_HTML_TAGS.has(tag)) {
        const parent = el.parentNode;
        if (parent) {
          while (el.firstChild) parent.insertBefore(el.firstChild, el);
          parent.removeChild(el);
        }
        continue;
      }
      const allowed = ALLOWED_ATTRS[tag] || new Set();
      for (const attr of Array.from(el.attributes)) {
        const name = attr.name.toLowerCase();
        if (name === "rel" && tag === "a") continue;
        if (name.startsWith("on") || name === "style" || !allowed.has(name)) {
          el.removeAttribute(attr.name);
        } else if (name === "href" && !isSafeHref(attr.value)) {
          el.removeAttribute(attr.name);
        } else if (name === "src" && !isSafeImgSrc(attr.value)) {
          el.removeAttribute(attr.name);
        }
      }
    }
  }

  function detectCsvDelimiter(text) {
    if (!text || typeof text !== "string") return ",";
    const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim().length > 0).slice(0, 20);
    if (!lines.length) return ",";

    const candidates = [",", ";", "\t"];
    let bestDelim = ",";
    let bestScore = -1;

    for (const delim of candidates) {
      const counts = lines.map((line) => {
        let count = 0;
        let inQuotes = false;
        for (let i = 0; i < line.length; i++) {
          const ch = line[i];
          if (ch === '"') {
            if (inQuotes && line[i + 1] === '"') {
              i++;
            } else {
              inQuotes = !inQuotes;
            }
          } else if (ch === delim && !inQuotes) {
            count++;
          }
        }
        return count;
      });
      const total = counts.reduce((a, b) => a + b, 0);
      if (total === 0) continue;
      const nonZero = counts.filter((c) => c > 0).length;
      const first = counts[0];
      const consistent = counts.filter((c) => c === first).length;
      const score = total * 2 + nonZero * 10 + consistent * 15;
      if (score > bestScore) {
        bestScore = score;
        bestDelim = delim;
      }
    }
    return bestDelim;
  }

  function escapeMarkdownCell(value) {
    return String(value ?? "")
      .replace(/\r?\n/g, " ")
      .replace(/\|/g, "\\|")
      .trim();
  }

  function rowsToMarkdownTable(headers, rows, maxRows = 500) {
    const safeHeaders = (headers && headers.length ? headers : []).map((h) => escapeMarkdownCell(h));
    if (!safeHeaders.length) return "";
    const sep = safeHeaders.map(() => "---");
    const lines = [
      `| ${safeHeaders.join(" | ")} |`,
      `| ${sep.join(" | ")} |`,
    ];
    const slice = Array.isArray(rows) ? rows.slice(0, maxRows) : [];
    for (const row of slice) {
      const cells = safeHeaders.map((_, idx) => escapeMarkdownCell(row[idx] ?? ""));
      lines.push(`| ${cells.join(" | ")} |`);
    }
    return lines.join("\n");
  }

  function escapeCsvField(value, delimiter) {
    const s = String(value ?? "");
    if (s.includes(delimiter) || s.includes('"') || s.includes("\n") || s.includes("\r")) {
      return `"${s.replace(/"/g, '""')}"`;
    }
    return s;
  }

  function rowsToCsv(rows, delimiter = ",") {
    if (!Array.isArray(rows)) return "";
    return rows.map((row) => row.map((cell) => escapeCsvField(cell, delimiter)).join(delimiter)).join("\n");
  }

  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function compareCellValues(a, b) {
    const sa = String(a ?? "").trim();
    const sb = String(b ?? "").trim();
    if (!sa && !sb) return 0;
    if (!sa) return 1;
    if (!sb) return -1;

    const na = Number(sa.replace(/\./g, "").replace(",", "."));
    const nb = Number(sb.replace(/\./g, "").replace(",", "."));
    if (!Number.isNaN(na) && !Number.isNaN(nb) && /^[+-]?[\d.,]+$/.test(sa) && /^[+-]?[\d.,]+$/.test(sb)) {
      return na - nb;
    }
    return sa.localeCompare(sb, "pt-BR", { numeric: true, sensitivity: "base" });
  }

  function normalizeFilePath(p) {
    return String(p || "").replace(/\\/g, "/").toLowerCase();
  }

  function getFileExtension(name) {
    const idx = String(name || "").lastIndexOf(".");
    return idx >= 0 ? String(name).slice(idx).toLowerCase() : "";
  }

  function buildSessionPayload(tabs, activeTabId, theme) {
    const cleanTabs = (Array.isArray(tabs) ? tabs : [])
      .filter((t) => t && t.path)
      .slice(0, 50)
      .map((t) => {
        const entry = {
          id: String(t.id || ""),
          path: String(t.path || ""),
          filename: String(t.filename || ""),
          fileType: String(t.type || ""),
          csvEncoding: String(t.csvEncoding || "auto"),
          activeSheet: String(t.activeSheet || ""),
          zoom: Number(t.zoom) || 100,
          mtime: Number(t.mtime) || 0,
        };
        for (const forbidden of FORBIDDEN_SESSION_KEYS) {
          delete entry[forbidden];
        }
        return entry;
      });

    return {
      activeTabId: String(activeTabId || ""),
      theme: theme === "light" ? "light" : "dark",
      tabs: cleanTabs,
    };
  }

  const ZOOM_MIN = 60;
  const ZOOM_MAX = 200;
  const ZOOM_STEP = 10;

  function clampZoom(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return 100;
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(num)));
  }

  const OfficeViewerHelpers = {
    PAGE_SIZE,
    ZOOM_MIN,
    ZOOM_MAX,
    ZOOM_STEP,
    clampZoom,
    sanitizeDocHtml,
    detectCsvDelimiter,
    escapeMarkdownCell,
    rowsToMarkdownTable,
    rowsToCsv,
    formatBytes,
    compareCellValues,
    buildSessionPayload,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = OfficeViewerHelpers;
  }
  if (global) {
    global.OfficeViewerHelpers = OfficeViewerHelpers;
  }

  // Interrompe inicialização DOM quando importado por testes Node.js
  if (typeof document === "undefined" || typeof window === "undefined") {
    return;
  }

  /* ------------------------------------------------------------------------
   * Estado & Referências DOM
   * ------------------------------------------------------------------------ */

  const state = {
    tabs: [],
    activeTabId: null,
    theme: localStorage.getItem("office_viewer_theme") || "dark",
    docSearchHits: [],
    docSearchIndex: -1,
    watchTimer: null,
    pendingConfirm: null,
    tabCounter: 0,
  };

  const els = {};

  function cacheElements() {
    [
      "pluginVersionBadge", "btnOpenFile", "btnEmptyOpen", "activeDocTitle",
      "btnThemeToggle", "themeIcon", "tabBar",
      "liveWatchBanner", "liveWatchText", "btnReloadFile", "btnDismissWatch",
      "legacyDocBanner",
      "sheetToolbar", "csvEncodingWrap", "csvEncodingSelect", "sheetSearchInput",
      "btnCopyMarkdown", "btnExportCsv",
      "docToolbar", "docSearchInput", "docSearchCount", "docSearchNav",
      "btnDocFindPrev", "btnDocFindNext", "btnZoomOut", "btnZoomReset", "btnZoomIn", "docMetaSummary",
      "statusBar", "zoomControlWidget",
      "emptyState", "sheetView", "tableScrollContainer", "sheetTable", "sheetThead", "sheetTbody",
      "sheetEmptyFilter", "sheetTabsBar", "sheetMetaInfo", "btnPagePrev", "pageIndicator", "btnPageNext",
      "docView", "docPaper", "docContent",
      "dropOverlay",
      "confirmModal", "confirmModalMessage", "btnConfirmCancel", "btnConfirmProceed",
      "toastContainer",
    ].forEach((id) => {
      els[id] = document.getElementById(id);
    });
  }

  function hasPywebview() {
    return Boolean(window.pywebview && window.pywebview.api);
  }

  function getActiveTab() {
    return state.tabs.find((t) => t.id === state.activeTabId) || null;
  }

  function showToast(message, type = "info") {
    const el = document.createElement("div");
    el.className = `toast is-${type}`;
    el.textContent = message;
    els.toastContainer.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3400);
  }

  function applyTheme(theme) {
    state.theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    localStorage.setItem("office_viewer_theme", state.theme);
    if (els.themeIcon) {
      els.themeIcon.setAttribute("data-icon", state.theme === "dark" ? "sun" : "moon");
      if (window.renderIcons) window.renderIcons(els.btnThemeToggle);
    }
  }

  function toggleTheme() {
    applyTheme(state.theme === "dark" ? "light" : "dark");
    persistSession();
  }

  let sessionSaveTimer = null;

  function persistSession() {
    if (!hasPywebview() || !window.pywebview.api.save_session) return;
    const payload = buildSessionPayload(state.tabs, state.activeTabId, state.theme);
    window.pywebview.api.save_session(payload).catch(() => {});
  }

  function schedulePersistSession(delayMs = 300) {
    clearTimeout(sessionSaveTimer);
    sessionSaveTimer = setTimeout(persistSession, delayMs);
  }

  /* ------------------------------------------------------------------------
   * Conversão de dados & SheetJS / Mammoth
   * ------------------------------------------------------------------------ */

  function base64ToUint8Array(b64) {
    const bin = atob(b64);
    const len = bin.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    return bytes;
  }

  function colIndexToLetter(idx) {
    let label = "";
    let n = idx + 1;
    while (n > 0) {
      const rem = (n - 1) % 26;
      label = String.fromCharCode(65 + rem) + label;
      n = Math.floor((n - 1) / 26);
    }
    return label;
  }

  function formatCellValue(cell) {
    if (!cell) return "";
    if (cell.w !== undefined && cell.w !== null) return String(cell.w);
    if (cell.v instanceof Date && !Number.isNaN(cell.v.getTime())) {
      return cell.v.toLocaleDateString("pt-BR");
    }
    if (cell.v === undefined || cell.v === null) return "";
    return String(cell.v);
  }

  function parseSheetMatrix(worksheet) {
    if (!worksheet || !worksheet["!ref"]) {
      return { headers: [], rows: [], formulas: {}, merges: [], totalCols: 0 };
    }
    const range = global.XLSX.utils.decode_range(worksheet["!ref"]);
    const maxRow = Math.min(range.e.r, range.s.r + 50000);
    const maxCol = Math.min(range.e.c, range.s.c + 200);
    const totalCols = maxCol - range.s.c + 1;

    const matrix = [];
    const formulas = {};

    for (let r = range.s.r; r <= maxRow; r++) {
      const row = [];
      for (let c = range.s.c; c <= maxCol; c++) {
        const addr = global.XLSX.utils.encode_cell({ r, c });
        const cell = worksheet[addr];
        row.push(formatCellValue(cell));
        if (cell && cell.f) {
          formulas[`${r - range.s.r}:${c - range.s.c}`] = String(cell.f);
        }
      }
      matrix.push(row);
    }

    const headers = matrix.length
      ? matrix[0].map((v, i) => (String(v).trim() ? String(v) : colIndexToLetter(i)))
      : [];
    const rows = matrix.length > 1 ? matrix.slice(1) : [];
    const merges = (worksheet["!merges"] || []).map((m) => ({
      s: { r: m.s.r - range.s.r, c: m.s.c - range.s.c },
      e: { r: m.e.r - range.s.r, c: m.e.c - range.s.c },
    }));

    return { headers, rows, formulas, merges, totalCols };
  }

  function parseWorkbookFromPayload(payload) {
    if (!global.XLSX) {
      throw new Error("Biblioteca SheetJS (xlsx.full.min.js) não carregada.");
    }
    let workbook;
    let delimiter = ",";
    if (payload.type === "csv") {
      delimiter = detectCsvDelimiter(payload.text || "");
      workbook = global.XLSX.read(payload.text || "", {
        type: "string",
        FS: delimiter,
        raw: false,
        cellDates: true,
      });
    } else {
      const bytes = base64ToUint8Array(payload.base64 || "");
      workbook = global.XLSX.read(bytes, {
        type: "array",
        cellDates: true,
        cellNF: true,
        cellText: true,
        cellFormula: true,
      });
    }

    const sheets = {};
    for (const name of workbook.SheetNames) {
      sheets[name] = parseSheetMatrix(workbook.Sheets[name]);
    }
    return {
      sheetNames: workbook.SheetNames,
      sheets,
      delimiter,
    };
  }

  async function parseDocxFromPayload(payload) {
    if (!global.mammoth) {
      throw new Error("Biblioteca Mammoth.js (mammoth.browser.min.js) não carregada.");
    }
    const bytes = base64ToUint8Array(payload.base64 || "");
    const result = await global.mammoth.convertToHtml({ arrayBuffer: bytes.buffer });
    const safeHtml = sanitizeDocHtml(result.value || "");
    return {
      safeHtml,
      messages: result.messages || [],
    };
  }

  /* ------------------------------------------------------------------------
   * Renderização de abas, planilhas e documentos
   * ------------------------------------------------------------------------ */

  function renderTabs() {
    els.tabBar.innerHTML = "";
    for (const tab of state.tabs) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `file-tab${tab.id === state.activeTabId ? " active" : ""}`;
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", tab.id === state.activeTabId ? "true" : "false");
      btn.title = tab.path || tab.filename;

      const isSheet = tab.type === "csv" || tab.type === "xls" || tab.type === "xlsx";
      const iconSpan = document.createElement("span");
      iconSpan.className = `file-tab-icon ${isSheet ? "is-sheet" : "is-doc"}`;
      iconSpan.setAttribute("data-icon", isSheet ? "table" : "file-text");

      const labelSpan = document.createElement("span");
      labelSpan.className = "file-tab-label";
      labelSpan.textContent = tab.filename;

      const closeBtn = document.createElement("span");
      closeBtn.className = "file-tab-close";
      closeBtn.setAttribute("role", "button");
      closeBtn.setAttribute("aria-label", `Fechar ${tab.filename}`);
      closeBtn.setAttribute("data-icon", "x");
      closeBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeTab(tab.id);
      });

      btn.appendChild(iconSpan);
      btn.appendChild(labelSpan);
      btn.appendChild(closeBtn);
      btn.addEventListener("click", () => selectTab(tab.id));
      els.tabBar.appendChild(btn);
    }
    if (window.renderIcons) window.renderIcons(els.tabBar);
  }

  function highlightMatchFragment(text, query) {
    const frag = document.createDocumentFragment();
    const s = String(text ?? "");
    if (!query) {
      frag.appendChild(document.createTextNode(s));
      return frag;
    }
    const low = s.toLowerCase();
    const q = query.toLowerCase();
    let idx = 0;
    let found = low.indexOf(q, idx);
    while (found !== -1) {
      if (found > idx) {
        frag.appendChild(document.createTextNode(s.slice(idx, found)));
      }
      const mark = document.createElement("mark");
      mark.className = "find-hit";
      mark.textContent = s.slice(found, found + q.length);
      frag.appendChild(mark);
      idx = found + q.length;
      found = low.indexOf(q, idx);
    }
    if (idx < s.length) {
      frag.appendChild(document.createTextNode(s.slice(idx)));
    }
    return frag;
  }

  function getFilteredAndSortedRows(tab, sheetData) {
    const query = (tab.search || "").trim().toLowerCase();
    let indexed = sheetData.rows.map((row, idx) => ({ row, origRowIndex: idx + 1 }));

    if (query) {
      indexed = indexed.filter((item) =>
        item.row.some((cell) => String(cell ?? "").toLowerCase().includes(query))
      );
    }

    if (tab.sortCol !== null && tab.sortDir) {
      const col = tab.sortCol;
      const mult = tab.sortDir === "asc" ? 1 : -1;
      indexed.sort((a, b) => mult * compareCellValues(a.row[col], b.row[col]));
    }

    return indexed;
  }

  function renderSpreadsheetView(tab) {
    const sheetData = tab.sheets[tab.activeSheet];
    if (!sheetData) return;

    els.csvEncodingWrap.classList.toggle("hidden", tab.type !== "csv");
    if (tab.type === "csv") {
      els.csvEncodingSelect.value = tab.csvEncoding || "auto";
    }
    els.sheetSearchInput.value = tab.search || "";

    // Abas internas da planilha
    els.sheetTabsBar.innerHTML = "";
    for (const sName of tab.sheetNames) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `sheet-tab-btn${sName === tab.activeSheet ? " active" : ""}`;
      btn.textContent = sName;
      btn.addEventListener("click", () => {
        tab.activeSheet = sName;
        tab.page = 1;
        tab.sortCol = null;
        tab.sortDir = null;
        renderActiveTab();
        persistSession();
      });
      els.sheetTabsBar.appendChild(btn);
    }

    // Cabeçalho
    els.sheetThead.innerHTML = "";
    const headRow = document.createElement("tr");
    const numTh = document.createElement("th");
    numTh.className = "row-num-col";
    numTh.textContent = "#";
    headRow.appendChild(numTh);

    sheetData.headers.forEach((header, colIdx) => {
      const th = document.createElement("th");
      th.title = `Ordenar por "${header}"`;
      const inner = document.createElement("span");
      inner.className = "th-inner";
      const textSpan = document.createElement("span");
      textSpan.textContent = header;
      const sortSpan = document.createElement("span");
      sortSpan.className = "sort-indicator";
      if (tab.sortCol === colIdx) {
        sortSpan.textContent = tab.sortDir === "asc" ? "▲" : "▼";
      }
      inner.appendChild(textSpan);
      inner.appendChild(sortSpan);
      th.appendChild(inner);
      th.addEventListener("click", () => {
        if (tab.sortCol !== colIdx) {
          tab.sortCol = colIdx;
          tab.sortDir = "asc";
        } else if (tab.sortDir === "asc") {
          tab.sortDir = "desc";
        } else {
          tab.sortCol = null;
          tab.sortDir = null;
        }
        tab.page = 1;
        renderSpreadsheetView(tab);
      });
      headRow.appendChild(th);
    });
    els.sheetThead.appendChild(headRow);

    // Linhas filtradas/ordenadas e paginadas
    const filtered = getFilteredAndSortedRows(tab, sheetData);
    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    tab.page = Math.min(Math.max(1, tab.page || 1), totalPages);
    const start = (tab.page - 1) * PAGE_SIZE;
    const pageItems = filtered.slice(start, start + PAGE_SIZE);

    // Mapa de células mescladas apenas quando sem filtro/ordenação
    const useMerges = !tab.search && tab.sortCol === null && sheetData.merges.length > 0;
    const skipCells = new Set();
    const mergeSpans = new Map();
    if (useMerges) {
      for (const m of sheetData.merges) {
        if (m.s.r <= 0) continue; // ignora cabeçalho
        const rs = m.e.r - m.s.r + 1;
        const cs = m.e.c - m.s.c + 1;
        if (rs > 1 || cs > 1) {
          mergeSpans.set(`${m.s.r}:${m.s.c}`, { rs, cs });
          for (let rr = m.s.r; rr <= m.e.r; rr++) {
            for (let cc = m.s.c; cc <= m.e.c; cc++) {
              if (rr !== m.s.r || cc !== m.s.c) skipCells.add(`${rr}:${cc}`);
            }
          }
        }
      }
    }

    const query = (tab.search || "").trim();
    els.sheetTbody.innerHTML = "";
    els.sheetEmptyFilter.classList.toggle("hidden", pageItems.length > 0);

    const frag = document.createDocumentFragment();
    for (const item of pageItems) {
      const tr = document.createElement("tr");
      const numTd = document.createElement("td");
      numTd.className = "row-num-cell";
      numTd.textContent = String(item.origRowIndex);
      tr.appendChild(numTd);

      for (let c = 0; c < sheetData.headers.length; c++) {
        const key = `${item.origRowIndex}:${c}`;
        if (useMerges && skipCells.has(key)) continue;

        const td = document.createElement("td");
        const val = item.row[c] ?? "";
        td.title = String(val);
        td.appendChild(highlightMatchFragment(val, query));

        if (useMerges && mergeSpans.has(key)) {
          const sp = mergeSpans.get(key);
          if (sp.rs > 1) td.rowSpan = sp.rs;
          if (sp.cs > 1) td.colSpan = sp.cs;
        }

        const formula = sheetData.formulas[key];
        if (formula) {
          td.classList.add("has-formula");
          td.title = `=${formula}\nValor: ${val}`;
          const fx = document.createElement("span");
          fx.className = "formula-badge";
          fx.textContent = "fx";
          td.appendChild(fx);
        }

        tr.appendChild(td);
      }
      frag.appendChild(tr);
    }
    els.sheetTbody.appendChild(frag);

    // Barra de metadados e paginação
    const encLabel = tab.type === "csv" ? ` • ${tab.detectedEncoding || tab.csvEncoding}` : "";
    const filteredLabel = filtered.length !== sheetData.rows.length
      ? ` (${filtered.length} filtradas)`
      : "";
    els.sheetMetaInfo.textContent = `${tab.activeSheet} • ${sheetData.rows.length}×${sheetData.headers.length}${filteredLabel}${encLabel} • ${formatBytes(tab.size)}`;
    els.pageIndicator.textContent = `Pág. ${tab.page} / ${totalPages}`;
    els.btnPagePrev.disabled = tab.page <= 1;
    els.btnPageNext.disabled = tab.page >= totalPages;
    applyZoom(tab);
  }

  function isSpreadsheetType(type) {
    return type === "csv" || type === "xls" || type === "xlsx";
  }

  function applyZoom(tab) {
    if (!tab) {
      if (els.zoomControlWidget) els.zoomControlWidget.classList.add("hidden");
      if (els.btnZoomOut) els.btnZoomOut.disabled = true;
      if (els.btnZoomReset) els.btnZoomReset.disabled = true;
      if (els.btnZoomIn) els.btnZoomIn.disabled = true;
      return null;
    }

    const z = clampZoom(tab.zoom);
    tab.zoom = z;

    if (els.zoomControlWidget) els.zoomControlWidget.classList.remove("hidden");
    if (els.btnZoomReset) {
      els.btnZoomReset.disabled = false;
      els.btnZoomReset.textContent = `${z}%`;
    }
    if (els.btnZoomOut) els.btnZoomOut.disabled = z <= ZOOM_MIN;
    if (els.btnZoomIn) els.btnZoomIn.disabled = z >= ZOOM_MAX;

    if (isSpreadsheetType(tab.type)) {
      if (typeof document !== "undefined" && document.documentElement && document.documentElement.style) {
        document.documentElement.style.setProperty("--sheet-zoom-factor", String(z / 100));
      }
    } else if (els.docPaper) {
      els.docPaper.style.zoom = `${z}%`;
    }
    return z;
  }

  function adjustZoom(delta) {
    const tab = getActiveTab();
    if (!tab) return null;
    tab.zoom = clampZoom((Number(tab.zoom) || 100) + delta);
    const applied = applyZoom(tab);
    schedulePersistSession(300);
    return applied;
  }

  function resetZoom() {
    const tab = getActiveTab();
    if (!tab) return null;
    tab.zoom = 100;
    const applied = applyZoom(tab);
    schedulePersistSession(300);
    return applied;
  }

  function clearDocHighlights() {
    state.docSearchHits = [];
    state.docSearchIndex = -1;
    const marks = els.docContent.querySelectorAll("mark.find-hit");
    for (const mark of marks) {
      const parent = mark.parentNode;
      if (parent) {
        parent.replaceChild(document.createTextNode(mark.textContent), mark);
        parent.normalize();
      }
    }
    els.docSearchCount.textContent = "";
    els.docSearchNav.classList.add("hidden");
  }

  function runDocSearch(query) {
    clearDocHighlights();
    const q = (query || "").trim();
    if (!q) return;

    const qLow = q.toLowerCase();
    const walker = document.createTreeWalker(els.docContent, NodeFilter.SHOW_TEXT, null);
    const nodes = [];
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeValue && node.nodeValue.toLowerCase().includes(qLow)) {
        nodes.push(node);
      }
    }

    const hits = [];
    for (const textNode of nodes) {
      const val = textNode.nodeValue;
      const low = val.toLowerCase();
      const frag = document.createDocumentFragment();
      let idx = 0;
      let found = low.indexOf(qLow, idx);
      while (found !== -1) {
        if (found > idx) frag.appendChild(document.createTextNode(val.slice(idx, found)));
        const mark = document.createElement("mark");
        mark.className = "find-hit";
        mark.textContent = val.slice(found, found + q.length);
        frag.appendChild(mark);
        hits.push(mark);
        idx = found + q.length;
        found = low.indexOf(qLow, idx);
      }
      if (idx < val.length) frag.appendChild(document.createTextNode(val.slice(idx)));
      if (textNode.parentNode) textNode.parentNode.replaceChild(frag, textNode);
    }

    state.docSearchHits = hits;
    if (hits.length > 0) {
      state.docSearchIndex = 0;
      updateActiveDocHit();
      els.docSearchNav.classList.remove("hidden");
    } else {
      els.docSearchCount.textContent = "0 resultados";
    }
  }

  function updateActiveDocHit() {
    const hits = state.docSearchHits;
    if (!hits.length) return;
    hits.forEach((h, i) => h.classList.toggle("is-current", i === state.docSearchIndex));
    const cur = hits[state.docSearchIndex];
    if (cur && cur.scrollIntoView) {
      cur.scrollIntoView({ block: "center", behavior: "smooth" });
    }
    els.docSearchCount.textContent = `${state.docSearchIndex + 1} / ${hits.length}`;
  }

  function stepDocHit(delta) {
    const len = state.docSearchHits.length;
    if (!len) return;
    state.docSearchIndex = (state.docSearchIndex + delta + len) % len;
    updateActiveDocHit();
  }

  function renderDocumentView(tab) {
    clearDocHighlights();
    els.docContent.innerHTML = "";
    if (tab.type === "docx") {
      // Defesa em profundidade: já sanitizado por sanitizeDocHtml + revalidação DOM
      els.docContent.innerHTML = tab.safeHtml || "";
      sanitizeContainerDom(els.docContent);
      els.legacyDocBanner.classList.add("hidden");
    } else {
      const pre = document.createElement("pre");
      pre.className = "doc-legacy-text";
      pre.textContent = tab.text || "(Nenhum texto legível encontrado neste arquivo .doc)";
      els.docContent.appendChild(pre);
      els.legacyDocBanner.classList.toggle("hidden", !tab.legacyWarning);
    }
    els.docMetaSummary.textContent = `${tab.type.toUpperCase()} • ${formatBytes(tab.size)}`;
    els.docSearchInput.value = tab.docSearch || "";
    applyZoom(tab);
    if (tab.docSearch) runDocSearch(tab.docSearch);
  }

  function renderActiveTab() {
    renderTabs();
    const tab = getActiveTab();
    if (!tab) {
      els.activeDocTitle.textContent = "Nenhum arquivo aberto";
      els.emptyState.classList.remove("hidden");
      els.sheetView.classList.add("hidden");
      els.docView.classList.add("hidden");
      els.sheetToolbar.classList.add("hidden");
      els.docToolbar.classList.add("hidden");
      els.legacyDocBanner.classList.add("hidden");
      els.liveWatchBanner.classList.add("hidden");
      applyZoom(null);
      return;
    }

    els.activeDocTitle.textContent = tab.filename;
    els.emptyState.classList.add("hidden");

    const isSheet = tab.type === "csv" || tab.type === "xls" || tab.type === "xlsx";
    els.liveWatchBanner.classList.toggle("hidden", !tab.externallyModified);

    if (isSheet) {
      els.legacyDocBanner.classList.add("hidden");
      els.docView.classList.add("hidden");
      els.docToolbar.classList.add("hidden");
      els.sheetToolbar.classList.remove("hidden");
      els.sheetView.classList.remove("hidden");
      renderSpreadsheetView(tab);
    } else {
      els.sheetToolbar.classList.add("hidden");
      els.sheetView.classList.add("hidden");
      els.docToolbar.classList.remove("hidden");
      els.docView.classList.remove("hidden");
      renderDocumentView(tab);
    }
  }

  /* ------------------------------------------------------------------------
   * Abertura, abas e ações
   * ------------------------------------------------------------------------ */

  async function ingestFilePayload(payload, options = {}) {
    if (!payload) return;
    if (payload.requiresConfirmation) {
      askLargeFileConfirmation(payload);
      return;
    }
    if (!payload.success) {
      showToast(payload.error || "Não foi possível abrir o arquivo.", "error");
      return;
    }

    const norm = payload.path ? normalizeFilePath(payload.path) : "";
    let existing = norm ? state.tabs.find((t) => normalizeFilePath(t.path) === norm) : null;

    if (existing && !options.reload) {
      state.activeTabId = existing.id;
      renderActiveTab();
      persistSession();
      showToast(`Aba já aberta: ${existing.filename}`, "info");
      return;
    }

    const tab = existing || {
      id: `tab_${Date.now()}_${++state.tabCounter}`,
      path: payload.path || "",
      filename: payload.filename || "documento",
      type: payload.type,
      csvEncoding: options.encoding || "auto",
      zoom: options.zoom || 100,
      search: "",
      docSearch: "",
      page: 1,
      sortCol: null,
      sortDir: null,
    };

    tab.type = payload.type;
    tab.size = payload.size || 0;
    tab.mtime = payload.mtime || 0;
    tab.externallyModified = false;
    tab.detectedEncoding = payload.encoding || "";

    try {
      if (tab.type === "csv" || tab.type === "xls" || tab.type === "xlsx") {
        const parsed = parseWorkbookFromPayload(payload);
        tab.sheetNames = parsed.sheetNames;
        tab.sheets = parsed.sheets;
        tab.delimiter = parsed.delimiter;
        const preferred = options.activeSheet || tab.activeSheet;
        tab.activeSheet = parsed.sheetNames.includes(preferred)
          ? preferred
          : (parsed.sheetNames[0] || "");
      } else if (tab.type === "docx") {
        const doc = await parseDocxFromPayload(payload);
        tab.safeHtml = doc.safeHtml;
      } else if (tab.type === "doc") {
        tab.text = payload.text || "";
        tab.legacyWarning = Boolean(payload.legacyWarning);
      }
    } catch (err) {
      showToast(`Erro ao processar ${tab.filename}: ${err.message}`, "error");
      return;
    }

    if (!existing) {
      state.tabs.push(tab);
    }
    state.activeTabId = tab.id;
    renderActiveTab();
    persistSession();
  }

  function selectTab(tabId) {
    if (state.activeTabId === tabId) return;
    state.activeTabId = tabId;
    renderActiveTab();
    persistSession();
  }

  function closeTab(tabId) {
    const idx = state.tabs.findIndex((t) => t.id === tabId);
    if (idx === -1) return;
    state.tabs.splice(idx, 1);
    if (state.activeTabId === tabId) {
      const next = state.tabs[idx] || state.tabs[idx - 1] || null;
      state.activeTabId = next ? next.id : null;
    }
    renderActiveTab();
    persistSession();
  }

  async function handleOpenFileDialog() {
    if (!hasPywebview()) {
      showToast("Diálogo nativo disponível apenas dentro do Toolbox.", "warning");
      return;
    }
    const res = await window.pywebview.api.open_file_dialog();
    if (res && res.cancelled) return;
    if (!res || !res.success) {
      showToast((res && res.error) || "Erro ao abrir arquivo.", "error");
      return;
    }
    for (const filePayload of res.files || []) {
      await ingestFilePayload(filePayload);
    }
    if (res.errors && res.errors.length) {
      showToast(res.errors[0], "warning");
    }
  }

  async function reloadActiveTab(encodingOverride) {
    const tab = getActiveTab();
    if (!tab || !tab.path || !hasPywebview()) return;
    const enc = encodingOverride || tab.csvEncoding || "auto";
    tab.csvEncoding = enc;
    const res = await window.pywebview.api.read_file(tab.path, enc, false);
    await ingestFilePayload(res, { reload: true, encoding: enc, activeSheet: tab.activeSheet, zoom: tab.zoom });
    if (res && res.success) {
      showToast(`${tab.filename} recarregado.`, "success");
    }
  }

  function askLargeFileConfirmation(payload) {
    state.pendingConfirm = payload;
    els.confirmModalMessage.textContent =
      `${payload.error || "Arquivo grande detectado."} Abrir arquivos muito grandes pode deixar a visualização mais lenta. Deseja continuar em modo somente leitura?`;
    els.confirmModal.classList.remove("hidden");
  }

  async function confirmLargeFileOpen() {
    const pending = state.pendingConfirm;
    state.pendingConfirm = null;
    els.confirmModal.classList.add("hidden");
    if (!pending || !pending.path || !hasPywebview()) return;
    const res = await window.pywebview.api.read_file(pending.path, "auto", true);
    await ingestFilePayload(res);
  }

  async function handleCopyMarkdown() {
    const tab = getActiveTab();
    if (!tab || !tab.sheets || !tab.activeSheet) return;
    const sheetData = tab.sheets[tab.activeSheet];
    const filtered = getFilteredAndSortedRows(tab, sheetData).map((i) => i.row);
    const md = rowsToMarkdownTable(sheetData.headers, filtered, 500);
    if (!md) {
      showToast("Nada para copiar.", "warning");
      return;
    }
    try {
      if (hasPywebview() && window.pywebview.api.copy_text) {
        const res = await window.pywebview.api.copy_text(md);
        if (res && res.success) {
          showToast("Tabela copiada como Markdown (GFM)!", "success");
          return;
        }
      }
      await navigator.clipboard.writeText(md);
      showToast("Tabela copiada como Markdown (GFM)!", "success");
    } catch {
      showToast("Não foi possível copiar para a área de transferência.", "error");
    }
  }

  async function handleExportCsv() {
    const tab = getActiveTab();
    if (!tab || !tab.sheets || !tab.activeSheet) return;
    const sheetData = tab.sheets[tab.activeSheet];
    const allRows = [sheetData.headers, ...sheetData.rows];
    const csvText = rowsToCsv(allRows, ",");
    const baseName = tab.filename.replace(/\.[^.]+$/, "");
    const suggested = `${baseName}_${tab.activeSheet}.csv`.replace(/[^\w.\-]/g, "_");

    if (hasPywebview() && window.pywebview.api.export_csv_dialog) {
      const res = await window.pywebview.api.export_csv_dialog(csvText, suggested);
      if (res && res.cancelled) return;
      if (res && res.success) {
        showToast(`CSV exportado: ${res.filename || suggested}`, "success");
      } else {
        showToast((res && res.error) || "Erro ao exportar CSV.", "error");
      }
    }
  }

  /* ------------------------------------------------------------------------
   * Drag & Drop e Live Watch
   * ------------------------------------------------------------------------ */

  function setupDragAndDrop() {
    let dragDepth = 0;
    window.addEventListener("dragenter", (ev) => {
      ev.preventDefault();
      dragDepth++;
      els.dropOverlay.classList.remove("hidden");
    });
    window.addEventListener("dragover", (ev) => {
      ev.preventDefault();
    });
    window.addEventListener("dragleave", (ev) => {
      ev.preventDefault();
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) els.dropOverlay.classList.add("hidden");
    });
    window.addEventListener("drop", async (ev) => {
      ev.preventDefault();
      dragDepth = 0;
      els.dropOverlay.classList.add("hidden");
      const files = Array.from(ev.dataTransfer ? ev.dataTransfer.files : []);
      for (const file of files) {
        const ext = getFileExtension(file.name);
        if (!SUPPORTED_EXTS.has(ext)) {
          showToast(`Formato não suportado: ${file.name}`, "warning");
          continue;
        }
        if (file.path && hasPywebview()) {
          const res = await window.pywebview.api.read_file(file.path, "auto", false);
          await ingestFilePayload(res);
          continue;
        }
        // Fallback offline via FileReader (somente leitura em memória)
        if (ext === ".csv") {
          const text = await file.text();
          await ingestFilePayload({
            success: true,
            type: "csv",
            path: "",
            filename: file.name,
            text,
            encoding: "utf-8",
            size: file.size,
            mtime: file.lastModified / 1000,
          });
        } else if (ext === ".xls" || ext === ".xlsx" || ext === ".docx") {
          const buf = new Uint8Array(await file.arrayBuffer());
          let bin = "";
          for (let i = 0; i < buf.length; i += 0x8000) {
            bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
          }
          await ingestFilePayload({
            success: true,
            type: ext.slice(1),
            path: "",
            filename: file.name,
            base64: btoa(bin),
            size: file.size,
            mtime: file.lastModified / 1000,
          });
        } else {
          showToast("Para arquivos .doc legados, use o botão Abrir.", "warning");
        }
      }
    });
  }

  function startLiveWatch() {
    if (state.watchTimer) clearInterval(state.watchTimer);
    state.watchTimer = setInterval(async () => {
      const tab = getActiveTab();
      if (!tab || !tab.path || !tab.mtime || !hasPywebview()) return;
      try {
        const info = await window.pywebview.api.get_file_info(tab.path);
        if (info && info.success && info.exists && info.mtime > tab.mtime) {
          if (!tab.externallyModified) {
            tab.externallyModified = true;
            els.liveWatchText.textContent = `"${tab.filename}" foi alterado externamente no disco.`;
            els.liveWatchBanner.classList.remove("hidden");
          }
        }
      } catch {
        // silencioso
      }
    }, 4000);
  }

  /* ------------------------------------------------------------------------
   * Event Listeners & Inicialização
   * ------------------------------------------------------------------------ */

  function bindEvents() {
    els.btnOpenFile.addEventListener("click", handleOpenFileDialog);
    els.btnEmptyOpen.addEventListener("click", handleOpenFileDialog);
    els.btnThemeToggle.addEventListener("click", toggleTheme);

    els.btnReloadFile.addEventListener("click", () => reloadActiveTab());
    els.btnDismissWatch.addEventListener("click", () => {
      const tab = getActiveTab();
      if (tab) tab.externallyModified = false;
      els.liveWatchBanner.classList.add("hidden");
    });

    els.csvEncodingSelect.addEventListener("change", (ev) => {
      reloadActiveTab(ev.target.value);
    });

    els.sheetSearchInput.addEventListener("input", (ev) => {
      const tab = getActiveTab();
      if (!tab) return;
      tab.search = ev.target.value;
      tab.page = 1;
      renderSpreadsheetView(tab);
    });

    els.btnPagePrev.addEventListener("click", () => {
      const tab = getActiveTab();
      if (!tab) return;
      tab.page = Math.max(1, (tab.page || 1) - 1);
      renderSpreadsheetView(tab);
    });
    els.btnPageNext.addEventListener("click", () => {
      const tab = getActiveTab();
      if (!tab) return;
      tab.page = (tab.page || 1) + 1;
      renderSpreadsheetView(tab);
    });

    els.btnCopyMarkdown.addEventListener("click", handleCopyMarkdown);
    els.btnExportCsv.addEventListener("click", handleExportCsv);

    els.docSearchInput.addEventListener("input", (ev) => {
      const tab = getActiveTab();
      if (!tab) return;
      tab.docSearch = ev.target.value;
      runDocSearch(tab.docSearch);
    });
    els.docSearchInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        stepDocHit(ev.shiftKey ? -1 : 1);
      }
    });
    els.btnDocFindPrev.addEventListener("click", () => stepDocHit(-1));
    els.btnDocFindNext.addEventListener("click", () => stepDocHit(1));

    els.btnZoomOut.addEventListener("click", () => adjustZoom(-ZOOM_STEP));
    els.btnZoomReset.addEventListener("click", () => resetZoom());
    els.btnZoomIn.addEventListener("click", () => adjustZoom(ZOOM_STEP));

    window.addEventListener("wheel", (ev) => {
      if (!ev || (!ev.ctrlKey && !ev.metaKey)) return;
      const tab = getActiveTab();
      if (!tab) return;
      ev.preventDefault();
      if (!ev.deltaY) return;
      adjustZoom(ev.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP);
    }, { passive: false });

    // Links externos abrem apenas no navegador padrão do sistema
    els.docContent.addEventListener("click", (ev) => {
      const link = ev.target && ev.target.closest ? ev.target.closest("a") : null;
      if (!link) return;
      const href = link.getAttribute("href") || "";
      if (!href || href.startsWith("#")) return;
      ev.preventDefault();
      if (!isSafeHref(href)) {
        showToast("Link bloqueado por política de segurança.", "warning");
        return;
      }
      if (hasPywebview() && window.pywebview.api.open_external_url) {
        window.pywebview.api.open_external_url(href);
      }
    });

    // Modal de confirmação de arquivo grande
    els.btnConfirmCancel.addEventListener("click", () => {
      state.pendingConfirm = null;
      els.confirmModal.classList.add("hidden");
    });
    els.btnConfirmProceed.addEventListener("click", confirmLargeFileOpen);

    // Atalhos de teclado
    window.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "o") {
        ev.preventDefault();
        handleOpenFileDialog();
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "f") {
        const tab = getActiveTab();
        if (!tab) return;
        ev.preventDefault();
        const isSheet = tab.type === "csv" || tab.type === "xls" || tab.type === "xlsx";
        if (isSheet) {
          els.sheetSearchInput.focus();
          els.sheetSearchInput.select();
        } else {
          els.docSearchInput.focus();
          els.docSearchInput.select();
        }
      }
    });
  }

  async function initBackend() {
    if (!hasPywebview()) return;

    try {
      const ver = await window.pywebview.api.get_plugin_version();
      if (ver && ver.success && ver.version) {
        els.pluginVersionBadge.textContent = `v${ver.version}`;
      }
    } catch {
      // ignora
    }

    try {
      const sess = await window.pywebview.api.load_session();
      if (sess && sess.success && sess.hasSession && sess.data) {
        if (sess.data.theme) applyTheme(sess.data.theme);
        const savedTabs = sess.data.tabs || [];
        let desiredActivePath = "";
        for (const st of savedTabs) {
          if (st.id === sess.data.activeTabId) desiredActivePath = st.path;
          const res = await window.pywebview.api.read_file(st.path, st.csvEncoding || "auto", false);
          if (res && res.success) {
            await ingestFilePayload(res, {
              encoding: st.csvEncoding || "auto",
              activeSheet: st.activeSheet || "",
              zoom: st.zoom || 100,
            });
          }
        }
        if (desiredActivePath) {
          const found = state.tabs.find((t) => normalizeFilePath(t.path) === normalizeFilePath(desiredActivePath));
          if (found) {
            state.activeTabId = found.id;
            renderActiveTab();
          }
        }
      }
    } catch {
      // ignora erro de sessão
    }

    try {
      const init = await window.pywebview.api.get_initial_file();
      if (init && init.success) {
        await ingestFilePayload(init);
      }
    } catch {
      // ignora
    }

    startLiveWatch();
  }

  document.addEventListener("DOMContentLoaded", () => {
    cacheElements();
    applyTheme(state.theme);
    bindEvents();
    setupDragAndDrop();
    renderActiveTab();
    if (window.renderIcons) window.renderIcons(document);

    if (hasPywebview()) {
      initBackend();
    } else {
      window.addEventListener("pywebviewready", initBackend, { once: true });
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
