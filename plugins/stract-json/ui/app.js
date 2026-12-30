/* ==========================================================================
   Stract JSON — Editor/Visualizador de JSON & Logs Kibana (Vanilla ES6+)
   Exporta helpers puros em window.StractJsonHelpers / module.exports
   ========================================================================== */

(function (globalScope) {
  'use strict';

  const DEFAULT_COLOR_KEYS = ['bg', 'fg', 'gutter', 'key', 'string', 'number', 'boolean', 'null', 'punct', 'accent'];

  const THEME_PRESETS = {
    m3: null, // usa tokens CSS de [data-theme="dark|light"]
    dracula: {
      bg: '#282a36',
      fg: '#f8f8f2',
      gutter: '#6272a4',
      key: '#8be9fd',
      string: '#50fa7b',
      number: '#bd93f9',
      boolean: '#ff79c6',
      null: '#ffb86c',
      punct: '#f8f8f2',
      accent: '#8be9fd',
      selection: '#44475a',
      bracket0: '#f1fa8c',
      bracket1: '#ff79c6',
      bracket2: '#8be9fd',
      bracket3: '#bd93f9',
      bracket4: '#50fa7b',
      bracket5: '#ffb86c',
    },
  };

  // ─────────────────────── Helpers Puros (Testáveis via Node) ───────────────────────

  function isSafeCssColor(value) {
    if (typeof value !== 'string') return false;
    const v = value.trim();
    if (!v || v.length > 48) return false;
    if (/^#[0-9a-fA-F]{3,8}$/.test(v)) return true;
    if (/^(rgb|rgba|hsl|hsla)\(\s*[\d.,\s/%+\-deg]+\)$/i.test(v)) return true;
    return false;
  }

  function stripJsonCommentsAndTrailingCommas(raw) {
    const src = String(raw || '');
    let out = '';
    let inString = false;
    let escaped = false;
    for (let i = 0; i < src.length; i++) {
      const ch = src[i];
      const next = src[i + 1];
      if (inString) {
        out += ch;
        if (escaped) {
          escaped = false;
        } else if (ch === '\\') {
          escaped = true;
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
        while (i < src.length && src[i] !== '\n') i++;
        if (i < src.length) out += '\n';
        continue;
      }
      if (ch === '/' && next === '*') {
        i += 2;
        while (i < src.length && !(src[i] === '*' && src[i + 1] === '/')) i++;
        i++;
        continue;
      }
      out += ch;
    }
    return out.replace(/,\s*([}\]])/g, '$1');
  }

  function _findTokenColor(tokenColors, scopes) {
    if (!Array.isArray(tokenColors)) return null;
    for (const target of scopes) {
      for (const rule of tokenColors) {
        if (!rule || !rule.settings || !rule.settings.foreground) continue;
        const ruleScopes = Array.isArray(rule.scope)
          ? rule.scope
          : (typeof rule.scope === 'string' ? rule.scope.split(',').map((s) => s.trim()) : []);
        if (ruleScopes.some((s) => s === target || s.startsWith(target + '.'))) {
          if (isSafeCssColor(rule.settings.foreground)) return rule.settings.foreground.trim();
        }
      }
    }
    return null;
  }

  function parseImportedEditorTheme(rawText, fallbackName) {
    const cleaned = stripJsonCommentsAndTrailingCommas(rawText);
    const data = JSON.parse(cleaned);
    if (!data || typeof data !== 'object') {
      throw new Error('JSON de tema inválido.');
    }

    const name = String(data.name || fallbackName || 'Tema Importado').trim().slice(0, 60) || 'Tema Importado';
    const rawColors = data.colors && typeof data.colors === 'object' ? data.colors : null;
    const isVsCode = Boolean(
      data.tokenColors ||
      (rawColors && (rawColors['editor.background'] || rawColors['editor.foreground'])) ||
      (data.type && (data.type === 'dark' || data.type === 'light'))
    );

    const mapped = {};
    let recognizedCount = 0;

    if (isVsCode) {
      const c = rawColors || {};
      const tc = data.tokenColors || [];
      const setIf = (k, val) => {
        if (isSafeCssColor(val)) {
          mapped[k] = val.trim();
          recognizedCount++;
        }
      };
      setIf('bg', c['editor.background']);
      setIf('fg', c['editor.foreground']);
      setIf('gutter', c['editorLineNumber.foreground']);
      setIf('accent', c['editorCursor.foreground'] || c['focusBorder'] || c['textLink.foreground']);
      setIf('key', c['support.type.property-name.json'] || _findTokenColor(tc, ['support.type.property-name.json', 'support.type.property-name', 'variable.other.property', 'entity.name.tag']));
      setIf('string', _findTokenColor(tc, ['string.quoted.double.json', 'string.quoted', 'string']));
      setIf('number', _findTokenColor(tc, ['constant.numeric.json', 'constant.numeric']));
      setIf('boolean', _findTokenColor(tc, ['constant.language.boolean', 'constant.language.json', 'keyword']));
      setIf('null', _findTokenColor(tc, ['constant.language.null', 'constant.language']));
      setIf('punct', _findTokenColor(tc, ['punctuation.support.type.property-name', 'punctuation.separator', 'punctuation']) || c['editorBracketHighlight.foreground1']);
    } else {
      const sourceColors = rawColors || data;
      for (const k of DEFAULT_COLOR_KEYS) {
        if (isSafeCssColor(sourceColors[k])) {
          mapped[k] = sourceColors[k].trim();
          recognizedCount++;
        }
      }
      // Compatibilidade completa com chaves usadas no markdown-viewer
      const aliasMap = {
        keyword: 'boolean',
        list: 'boolean',
        comment: 'gutter',
        quote: 'gutter',
        heading: 'key',
        table: 'key',
        code: 'string',
        em: 'string',
        strong: 'null',
        link: 'accent',
        caret: 'accent',
      };
      for (const [oldKey, newKey] of Object.entries(aliasMap)) {
        if (!mapped[newKey] && isSafeCssColor(sourceColors[oldKey])) {
          mapped[newKey] = sourceColors[oldKey].trim();
          recognizedCount++;
        }
      }
      if (isSafeCssColor(sourceColors.selection)) {
        mapped.selection = sourceColors.selection.trim();
      }
    }

    if (recognizedCount === 0) {
      throw new Error('Nenhuma cor reconhecida no arquivo de tema.');
    }

    const base = data.base === 'light' || data.type === 'light' ? 'light' : 'dark';
    const id = name.toLowerCase().replace(/[^a-z0-9_\-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60) || 'tema_importado';

    return {
      id,
      name,
      base,
      source: isVsCode ? 'vscode' : 'toolbox',
      colors: mapped,
      recognizedCount,
    };
  }

  function hasEscapedContent(str) {
    if (typeof str !== 'string' || !str) return false;
    return /\\(?:[nrtbf"'\\/]|u[0-9a-fA-F]{4})/.test(str);
  }

  function shouldExpandStringValue(str) {
    if (typeof str !== 'string' || !str) return false;
    if (/[\r\n\t]/.test(str)) return true;
    return hasEscapedContent(str);
  }

  function unescapeDisplayString(str) {
    if (typeof str !== 'string' || !str) return '';
    let out = '';
    const len = str.length;
    for (let i = 0; i < len; i++) {
      const ch = str[i];
      if (ch !== '\\' || i + 1 >= len) {
        out += ch;
        continue;
      }
      const next = str[i + 1];
      if (next === 'r') {
        if (i + 3 < len && str[i + 2] === '\\' && str[i + 3] === 'n') {
          out += '\n';
          i += 3;
        } else {
          out += '\n';
          i += 1;
        }
      } else if (next === 'n') {
        out += '\n';
        i += 1;
      } else if (next === 't') {
        out += '\t';
        i += 1;
      } else if (next === '"') {
        out += '"';
        i += 1;
      } else if (next === "'") {
        out += "'";
        i += 1;
      } else if (next === '\\') {
        out += '\\';
        i += 1;
      } else if (next === '/') {
        out += '/';
        i += 1;
      } else if (next === 'b') {
        out += '\b';
        i += 1;
      } else if (next === 'f') {
        out += '\f';
        i += 1;
      } else if (next === 'u' && i + 5 < len) {
        const hex = str.slice(i + 2, i + 6);
        if (/^[0-9a-fA-F]{4}$/.test(hex)) {
          const codeUnit = parseInt(hex, 16);
          out += String.fromCharCode(codeUnit);
          i += 5;
        } else {
          out += ch;
        }
      } else {
        out += ch;
      }
    }
    return out;
  }

  function _summarizeOutlineValue(val) {
    if (val === null) return { kind: 'null', summary: 'null' };
    if (Array.isArray(val)) return { kind: 'array', summary: `[ ${val.length} ]` };
    const t = typeof val;
    if (t === 'object') return { kind: 'object', summary: `{ ${Object.keys(val).length} }` };
    if (t === 'number') return { kind: 'number', summary: String(val) };
    if (t === 'boolean') return { kind: 'boolean', summary: String(val) };
    if (t === 'string') {
      const compact = val.replace(/\s+/g, ' ').trim();
      const preview = compact.length > 26 ? compact.slice(0, 23) + '...' : compact;
      return { kind: 'string', summary: `"${preview}"` };
    }
    return { kind: 'string', summary: String(val) };
  }

  function _findNextKeyOffset(raw, key, fromOffset) {
    if (!raw || key === null || key === undefined) return -1;
    const token = `${JSON.stringify(String(key))}`;
    const idx = raw.indexOf(token, Math.max(0, fromOffset));
    return idx;
  }

  function _extractKibanaLevel(obj) {
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
    const src = (obj._source && typeof obj._source === 'object' && !Array.isArray(obj._source)) ? obj._source : obj;
    const rawLevel = src.level ?? obj.level ?? (src.log && typeof src.log === 'object' ? src.log.level : undefined);
    if (rawLevel === undefined || rawLevel === null || typeof rawLevel === 'object') return null;
    const upper = String(rawLevel).trim().toUpperCase();
    if (!upper) return null;
    if (upper.includes('ERR') || upper.includes('FATAL') || upper.includes('CRIT')) return { text: upper, kind: 'error' };
    if (upper.includes('WARN')) return { text: upper, kind: 'warn' };
    if (upper.includes('INFO')) return { text: upper, kind: 'info' };
    return { text: upper, kind: 'default' };
  }

  function buildOutlineEntries(rawText, readerResult, options) {
    const raw = String(rawText || '');
    const opts = options || {};
    const maxDepth = Number.isFinite(opts.maxDepth) ? opts.maxDepth : 5;
    const maxEntries = Number.isFinite(opts.maxEntries) ? opts.maxEntries : 300;
    const res = readerResult || extractJsonClient(raw, '');
    if (!res || !res.success || !Array.isArray(res.parsed) || res.parsed.length === 0) {
      return [];
    }

    const entries = [];
    let searchCursor = 0;

    function pushEntry(entry) {
      if (entries.length >= maxEntries) return false;
      entries.push(entry);
      return true;
    }

    function walkValue(label, val, pathStr, depth, fallbackOffset) {
      if (entries.length >= maxEntries || depth > maxDepth) return;
      let offset = fallbackOffset;
      if (typeof label === 'string' && !label.startsWith('#')) {
        const found = _findNextKeyOffset(raw, label, searchCursor);
        if (found !== -1) {
          offset = found;
          searchCursor = found + label.length + 2;
        }
      }
      const { line, column } = computeLineCol(raw, offset >= 0 ? offset : 0);
      const { kind, summary } = _summarizeOutlineValue(val);
      const nested = typeof val === 'string' ? tryParseNestedJson(val) : null;
      const escaped = typeof val === 'string' && !nested && shouldExpandStringValue(val);

      const ok = pushEntry({
        id: `ol_${entries.length}_${pathStr}`,
        label: String(label),
        path: pathStr,
        kind,
        summary: nested ? 'JSON aninhado' : summary,
        line,
        column,
        hasNestedJson: Boolean(nested),
        hasEscaped: Boolean(escaped),
        kibanaLevel: null,
        depth,
      });
      if (!ok) return;

      if (val && typeof val === 'object') {
        if (Array.isArray(val)) {
          val.forEach((item, idx) => {
            if (entries.length >= maxEntries) return;
            if (item && typeof item === 'object') {
              walkValue(`#${idx}`, item, `${pathStr}[${idx}]`, depth + 1, offset);
            }
          });
        } else {
          Object.entries(val).forEach(([k, v]) => {
            if (entries.length >= maxEntries) return;
            walkValue(k, v, `${pathStr}.${k}`, depth + 1, offset);
          });
        }
      } else if (nested && depth < maxDepth) {
        Object.entries(nested).forEach(([k, v]) => {
          if (entries.length >= maxEntries) return;
          walkValue(k, v, `${pathStr}__nested.${k}`, depth + 1, offset);
        });
      }
    }

    if (res.mode === 'valid' && res.parsed.length === 1) {
      const root = res.parsed[0];
      if (root && typeof root === 'object') {
        if (Array.isArray(root)) {
          root.forEach((item, idx) => walkValue(`#${idx}`, item, `$[${idx}]`, 0, 0));
        } else {
          Object.entries(root).forEach(([k, v]) => walkValue(k, v, `$.${k}`, 0, 0));
        }
      }
      return entries;
    }

    // Modo mixed (logs Kibana com múltiplos JSONs embutidos)
    res.parsed.forEach((obj, idx) => {
      if (entries.length >= maxEntries) return;
      const braceIdx = raw.indexOf('{', searchCursor);
      const bracketIdx = raw.indexOf('[', searchCursor);
      let startOff = searchCursor;
      if (braceIdx !== -1 && bracketIdx !== -1) startOff = Math.min(braceIdx, bracketIdx);
      else if (braceIdx !== -1) startOff = braceIdx;
      else if (bracketIdx !== -1) startOff = bracketIdx;
      searchCursor = startOff + 1;

      const { line, column } = computeLineCol(raw, startOff);
      const meta = detectKibanaMetadata(obj);
      const metaMap = Object.fromEntries(meta.map((m) => [m.label, m]));
      const kibanaLevel = _extractKibanaLevel(obj);
      const summaryParts = [];
      if (metaMap.contextId) summaryParts.push(metaMap.contextId.value);
      else if (metaMap.tenant) summaryParts.push(metaMap.tenant.value);
      else if (metaMap['@timestamp']) summaryParts.push(metaMap['@timestamp'].value);
      else if (obj && typeof obj === 'object' && !Array.isArray(obj)) {
        const firstKey = Object.keys(obj)[0];
        if (firstKey) summaryParts.push(firstKey);
      }

      const rootPath = `$${idx}`;
      pushEntry({
        id: `ol_${entries.length}_${rootPath}`,
        label: `JSON #${idx + 1}`,
        path: rootPath,
        kind: meta.length > 0 ? 'kibana-log' : (Array.isArray(obj) ? 'array' : 'object'),
        summary: summaryParts.join(' · ') || _summarizeOutlineValue(obj).summary,
        line,
        column,
        hasNestedJson: false,
        hasEscaped: false,
        kibanaLevel,
        depth: 0,
      });

      if (obj && typeof obj === 'object' && !Array.isArray(obj)) {
        Object.entries(obj).slice(0, 12).forEach(([k, v]) => {
          walkValue(k, v, `${rootPath}.${k}`, 1, startOff);
        });
      }
    });

    return entries;
  }

  function tryParseNestedJson(str) {
    if (typeof str !== 'string') return null;
    const trimmed = str.trim();
    if (trimmed.length < 2) return null;
    const first = trimmed[0];
    const last = trimmed[trimmed.length - 1];
    if (!((first === '{' && last === '}') || (first === '[' && last === ']'))) {
      return null;
    }
    try {
      const parsed = JSON.parse(trimmed);
      if (parsed !== null && typeof parsed === 'object') return parsed;
    } catch (_) {
      // fallback se string tiver escapes literais \\"
      if (trimmed.includes('\\"')) {
        try {
          const unesc = unescapeDisplayString(trimmed);
          const parsed = JSON.parse(unesc);
          if (parsed !== null && typeof parsed === 'object') return parsed;
        } catch (__) {
          return null;
        }
      }
    }
    return null;
  }

  function _readDeep(obj, pathParts) {
    let cur = obj;
    for (const part of pathParts) {
      if (cur === null || cur === undefined || typeof cur !== 'object') return undefined;
      cur = cur[part];
    }
    return cur;
  }

  function detectKibanaMetadata(data) {
    if (!data || typeof data !== 'object' || Array.isArray(data)) return [];
    const src = (data._source && typeof data._source === 'object' && !Array.isArray(data._source)) ? data._source : data;
    const badges = [];
    const seen = new Set();

    const addBadge = (label, value, kind) => {
      if (value === undefined || value === null || value === '' || typeof value === 'object') return;
      const text = String(value).trim();
      if (!text || seen.has(label)) return;
      seen.add(label);
      badges.push({ label, value: text.length > 80 ? text.slice(0, 77) + '...' : text, fullValue: text, kind: kind || 'default' });
    };

    const level = src.level ?? data.level ?? _readDeep(src, ['log', 'level']);
    if (level !== undefined && level !== null) {
      const upper = String(level).toUpperCase();
      let kind = 'default';
      if (upper.includes('ERR') || upper.includes('FATAL') || upper.includes('CRIT')) kind = 'error';
      else if (upper.includes('WARN')) kind = 'warn';
      else if (upper.includes('INFO')) kind = 'info';
      addBadge('level', level, kind);
    }

    addBadge('tenant', src.tenant ?? data.tenant ?? _readDeep(src, ['tenantId']) ?? _readDeep(src, ['fields', 'tenant']));
    addBadge('contextId', src.contextId ?? data.contextId ?? _readDeep(src, ['trace', 'id']) ?? _readDeep(src, ['context', 'id']));
    addBadge('requestId', src.requestId ?? data.requestId ?? src.reqId ?? _readDeep(src, ['http', 'request', 'id']));
    addBadge('pod', _readDeep(src, ['kubernetes', 'pod_name']) ?? _readDeep(data, ['kubernetes', 'pod_name']) ?? _readDeep(src, ['kubernetes', 'pod', 'name']));
    addBadge('@timestamp', src['@timestamp'] ?? data['@timestamp'] ?? src.timestamp ?? data.timestamp);

    return badges;
  }

  function extractFieldClient(data, field) {
    const results = [];
    const target = String(field || '').trim();
    if (!target) return results;

    function walk(node) {
      if (node === null || node === undefined) return;
      if (Array.isArray(node)) {
        for (const item of node) walk(item);
        return;
      }
      if (typeof node === 'object') {
        for (const [k, v] of Object.entries(node)) {
          if (k === target) {
            results.push(typeof v === 'object' && v !== null ? JSON.stringify(v, null, 2) : String(v));
          }
          if (typeof v === 'object' && v !== null) {
            walk(v);
          } else if (typeof v === 'string') {
            const nested = tryParseNestedJson(v);
            if (nested !== null) walk(nested);
          }
        }
      }
    }

    walk(data);
    return results;
  }

  function _findMatchingJsonEnd(text, startIdx) {
    const openChar = text[startIdx];
    const closeChar = openChar === '{' ? '}' : ']';
    let depth = 0;
    let inString = false;
    let escaped = false;
    for (let i = startIdx; i < text.length; i++) {
      const ch = text[i];
      if (inString) {
        if (escaped) escaped = false;
        else if (ch === '\\') escaped = true;
        else if (ch === '"') inString = false;
        continue;
      }
      if (ch === '"') {
        inString = true;
      } else if (ch === openChar) {
        depth++;
      } else if (ch === closeChar) {
        depth--;
        if (depth === 0) return i + 1;
      }
    }
    return -1;
  }

  function extractJsonClient(rawText, targetField) {
    const raw = String(rawText || '').trim();
    if (!raw) return { success: false, mode: 'empty', parsed: [], items: [], count: 0 };

    // 1. JSON completo válido
    try {
      const parsed = JSON.parse(raw);
      const target = String(targetField || '').trim();
      const items = target
        ? extractFieldClient(parsed, target)
        : [JSON.stringify(parsed, null, 2)];
      return { success: true, mode: 'valid', parsed: [parsed], items, count: items.length };
    } catch (_) {
      // continua para extração mista
    }

    // 2. Log misto com JSONs embutidos
    const extracted = [];
    let pos = 0;
    while (pos < raw.length) {
      const braceIdx = raw.indexOf('{', pos);
      const bracketIdx = raw.indexOf('[', pos);
      let start = -1;
      if (braceIdx !== -1 && bracketIdx !== -1) start = Math.min(braceIdx, bracketIdx);
      else start = braceIdx !== -1 ? braceIdx : bracketIdx;
      if (start === -1) break;

      const end = _findMatchingJsonEnd(raw, start);
      if (end !== -1) {
        const candidate = raw.slice(start, end);
        try {
          const obj = JSON.parse(candidate);
          extracted.push(obj);
          pos = end;
          continue;
        } catch (__) {
          // tenta avançar 1 caractere
        }
      }
      pos = start + 1;
    }

    if (extracted.length > 0) {
      const target = String(targetField || '').trim();
      const items = [];
      for (const obj of extracted) {
        if (target) items.push(...extractFieldClient(obj, target));
        else items.push(JSON.stringify(obj, null, 2));
      }
      return { success: true, mode: 'mixed', parsed: extracted, items, count: items.length };
    }

    // 3. String escapada isolada (não-JSON)
    if (hasEscapedContent(raw)) {
      return {
        success: true,
        mode: 'escaped',
        parsed: [],
        items: [unescapeDisplayString(raw)],
        count: 1,
      };
    }

    return { success: false, mode: 'invalid', parsed: [], items: [], count: 0 };
  }

  function computeLineCol(text, index) {
    const safeIdx = Math.max(0, Math.min(index || 0, text.length));
    const slice = text.slice(0, safeIdx);
    const lines = slice.split('\n');
    return { line: lines.length, column: lines[lines.length - 1].length + 1 };
  }

  function lineColToOffset(text, line, column) {
    const lines = text.split('\n');
    const targetLine = Math.max(1, Math.min(Number(line) || 1, lines.length));
    let offset = 0;
    for (let i = 0; i < targetLine - 1; i++) {
      offset += lines[i].length + 1;
    }
    const maxCol = lines[targetLine - 1].length;
    const targetCol = Math.max(0, Math.min((Number(column) || 1) - 1, maxCol));
    return offset + targetCol;
  }

  function formatVisualValue(value, depth, maxDepth) {
    const pad = '  '.repeat(depth);
    const childPad = '  '.repeat(depth + 1);
    if (value === null || value === undefined) return 'null';
    if (typeof value === 'boolean' || typeof value === 'number') return String(value);
    if (typeof value === 'string') {
      if (depth < maxDepth) {
        const nested = tryParseNestedJson(value);
        if (nested !== null) {
          return formatVisualValue(nested, depth, maxDepth);
        }
      }
      if (shouldExpandStringValue(value)) {
        const expanded = unescapeDisplayString(value);
        if (expanded.includes('\n')) {
          return expanded
            .split('\n')
            .map((line, idx) => (idx === 0 ? line : childPad + line))
            .join('\n');
        }
        return JSON.stringify(expanded);
      }
      return JSON.stringify(value);
    }
    if (Array.isArray(value)) {
      if (!value.length) return '[]';
      const inner = value.map((item) => `${childPad}${formatVisualValue(item, depth + 1, maxDepth)}`).join(',\n');
      return `[\n${inner}\n${pad}]`;
    }
    const entries = Object.entries(value);
    if (!entries.length) return '{}';
    const inner = entries
      .map(([k, v]) => `${childPad}${JSON.stringify(k)}: ${formatVisualValue(v, depth + 1, maxDepth)}`)
      .join(',\n');
    return `{\n${inner}\n${pad}}`;
  }

  function formatVisualReaderText(readerResult, field, options) {
    const res = readerResult;
    if (!res || !res.success) return '';
    const maxDepth = (options && Number.isFinite(options.maxDepth)) ? options.maxDepth : 4;
    const cleanField = String(field || '').trim();

    if (res.mode === 'escaped') {
      return (res.items && res.items[0]) ? String(res.items[0]) : '';
    }

    if (cleanField) {
      const items = Array.isArray(res.items) ? res.items : [];
      if (!items.length) return '';
      return items
        .map((itemStr) => {
          const nested = tryParseNestedJson(itemStr);
          if (nested !== null) return formatVisualValue(nested, 0, maxDepth);
          if (shouldExpandStringValue(itemStr)) return unescapeDisplayString(itemStr);
          return String(itemStr);
        })
        .join('\n\n');
    }

    const parsedList = Array.isArray(res.parsed) ? res.parsed : [];
    if (!parsedList.length) return '';
    return parsedList.map((obj) => formatVisualValue(obj, 0, maxDepth)).join('\n\n');
  }

  // ─────────────────────── Helpers de Pré-visualização Somente Leitura (#369) ───────────────────────

  const MEDIA_IMAGE_EXTS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.ico', '.svg']);
  const MEDIA_PDF_EXTS = new Set(['.pdf']);
  const MEDIA_SHEET_EXTS = new Set(['.csv', '.xls', '.xlsx']);
  const MEDIA_DOC_EXTS = new Set(['.docx', '.doc']);
  const MEDIA_PREVIEW_TYPES = new Set(['image', 'pdf', 'spreadsheet', 'document']);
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
    img: new Set(['src', 'alt', 'title', 'width', 'height']),
    th: new Set(['colspan', 'rowspan']),
    td: new Set(['colspan', 'rowspan']),
    ol: new Set(['start']),
  };
  const PREVIEW_SAFE_IMG_DATA_RE = /^data:image\/(?:png|jpeg|jpg|gif|webp);base64,[a-z0-9+/=\s]+$/i;

  function getFileExtLower(name) {
    const s = String(name || '');
    const idx = s.lastIndexOf('.');
    return idx >= 0 ? s.slice(idx).toLowerCase() : '';
  }

  function getClientFileType(name) {
    const ext = getFileExtLower(name);
    if (ext === '.json') return 'json';
    if (MEDIA_IMAGE_EXTS.has(ext)) return 'image';
    if (MEDIA_PDF_EXTS.has(ext)) return 'pdf';
    if (MEDIA_SHEET_EXTS.has(ext)) return 'spreadsheet';
    if (MEDIA_DOC_EXTS.has(ext)) return 'document';
    return 'text';
  }

  function isMediaPreviewType(fileType) {
    return MEDIA_PREVIEW_TYPES.has(String(fileType || '').toLowerCase());
  }

  function isPreviewFilename(name) {
    return isMediaPreviewType(getClientFileType(name));
  }

  function _escapePreviewAttr(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/"/g, '&quot;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function _isSafePreviewHref(url) {
    const trimmed = String(url || '').trim();
    if (!trimmed) return false;
    if (trimmed.startsWith('#')) return true;
    const compact = trimmed.replace(/[\x00-\x20]+/g, '').toLowerCase();
    return compact.startsWith('http:') || compact.startsWith('https:') || compact.startsWith('mailto:');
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
            if (!_isSafePreviewHref(rawVal)) continue;
            safeAttrs.push(`href="${_escapePreviewAttr(rawVal)}"`);
            if (!rawVal.trim().startsWith('#')) safeAttrs.push('rel="noopener noreferrer"');
          } else if (attrName === 'src') {
            if (!PREVIEW_SAFE_IMG_DATA_RE.test(rawVal.trim())) continue;
            safeAttrs.push(`src="${_escapePreviewAttr(rawVal.trim())}"`);
          } else if (attrName === 'colspan' || attrName === 'rowspan' || attrName === 'start' || attrName === 'width' || attrName === 'height') {
            const num = parseInt(rawVal, 10);
            if (!Number.isFinite(num) || num < 0) continue;
            safeAttrs.push(`${attrName}="${num}"`);
          } else {
            safeAttrs.push(`${attrName}="${_escapePreviewAttr(rawVal)}"`);
          }
        }
      }
      const attrStr = safeAttrs.length ? ` ${safeAttrs.join(' ')}` : '';
      const closeSlash = (tag === 'br' || tag === 'hr' || tag === 'img') && selfClose ? ' /' : '';
      return `<${tag}${attrStr}${closeSlash}>`;
    });
  }

  const StractJsonHelpers = {
    DEFAULT_COLOR_KEYS,
    THEME_PRESETS,
    isSafeCssColor,
    stripJsonCommentsAndTrailingCommas,
    parseImportedEditorTheme,
    hasEscapedContent,
    shouldExpandStringValue,
    unescapeDisplayString,
    tryParseNestedJson,
    detectKibanaMetadata,
    extractFieldClient,
    extractJsonClient,
    formatVisualReaderText,
    buildOutlineEntries,
    computeLineCol,
    lineColToOffset,
    getClientFileType,
    isMediaPreviewType,
    isPreviewFilename,
    sanitizePreviewHtml,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = StractJsonHelpers;
  }
  if (globalScope) {
    globalScope.StractJsonHelpers = StractJsonHelpers;
  }

  // Se estiver rodando em Node (testes unitários), encerra após exportar helpers
  if (typeof document === 'undefined' || typeof window === 'undefined') {
    return;
  }

  // ─────────────────────── Estado da Aplicação Frontend ───────────────────────

  const MAX_NESTED_DEPTH = 4;

  const state = {
    api: null,
    tabs: [],
    activeTabId: null,
    viewMode: 'split', // split | reader | editor
    appTheme: 'dark',  // dark | light
    editorTheme: 'dracula', // dracula (padrão alinhado ao markdown-viewer) | m3 | custom | <id salvo>
    customEditorColors: null,
    savedThemes: [],
    openedFolder: null,
    folderTree: [],
    folderName: 'Explorador',
    jsonOnly: false,
    jsonOnlyUserSet: false,
    zoomPercent: 100,
    isExplorerCollapsed: false,
    isOutlineCollapsed: false,
    isSidebarVisible: true,
    sidebarWidth: 240,
    editorSplitPercent: 48,
    expandedDirs: new Set(),
    collapsedPaths: new Set(), // nós da árvore JSON recolhidos
    outlineEntries: [],
    activeOutlineId: null,
    cmEditor: null,
    lastFocusRegion: 'editor', // 'editor' | 'reader' | 'other'
    readerSelectAllActive: false,
    readerSelectAllTs: 0,
    lastValidation: { valid: false, empty: true, line: 0, column: 0, pos: -1, snippet: '', error: '' },
    lastReaderResult: { success: false, mode: 'empty', items: [] },
    contextTabId: null,
    contextExplorerNode: null, // null = área vazia / raiz
    pendingCloseTabIds: [],
    sessionSaveTimer: null,
    readerRenderTimer: null,
    validateTimer: null,
    toastTimer: null,
    tabCounter: 1,
    activeError: null,
  };

  const els = {};

  function cacheElements() {
    const ids = [
      'pluginVersionBadge', 'readOnlyHeaderBadge', 'btnToggleSidebar', 'btnNewFile', 'btnOpenFile', 'btnOpenFolder',
      'btnSaveFile', 'btnFormat2', 'btnFormat4', 'btnMinify', 'btnExtractToTab', 'modeSwitcher',
      'btnModeSplit', 'btnModeReader', 'btnModeEditor', 'btnToggleAppTheme', 'appThemeIcon',
      'tabsList', 'btnNewTab', 'fileExplorerPane', 'btnToggleExplorer', 'explorerChevron',
      'explorerFolderTitle', 'btnNewExplorerFile', 'btnNewExplorerDir', 'btnToggleJsonOnly',
      'btnRefreshExplorer', 'btnCloseExplorer', 'explorerFilterInput', 'fileTreeList',
      'sidebarSplitter', 'editorPane', 'editorActiveFileLabel', 'editorThemeSelect',
      'btnOpenThemeModal', 'jsonErrorBanner', 'jsonErrorTitle', 'jsonErrorSnippet',
      'editorCmHost', 'outlineSection', 'btnToggleOutline', 'outlineChevron',
      'outlineCountBadge', 'outlineFilterInput', 'outlineList',
      'paneSplitter', 'readerPane', 'readerModeBadge',
      'btnExpandAllTree', 'btnCollapseAllTree', 'readerFieldFilter', 'btnCopyAllReader',
      'btnExtractReaderToTab', 'kibanaMetaBar', 'readerContent',
      'mediaPreviewPane', 'mediaPreviewMeta', 'mediaImageControls', 'btnMediaZoomOut',
      'btnMediaZoomReset', 'btnMediaZoomIn', 'btnMediaImageFit', 'mediaPdfControls',
      'btnOpenPdfExternal', 'mediaSheetControls', 'mediaCsvEncodingWrap', 'mediaCsvEncodingSelect',
      'mediaSheetSearchInput', 'mediaImageWrap', 'mediaPreviewImg', 'mediaPdfWrap',
      'mediaPdfFrame', 'btnOpenPdfFallback', 'mediaSheetWrap', 'mediaSheetTabs',
      'mediaSheetTable', 'mediaSheetThead', 'mediaSheetTbody', 'mediaSheetEmpty',
      'mediaSheetFooterInfo', 'btnMediaPagePrev', 'mediaPageIndicator', 'btnMediaPageNext',
      'mediaDocWrap', 'mediaLegacyDocBanner', 'mediaDocContent', 'mediaMissingOfficeCard',
      'mediaMissingOfficeMsg', 'btnOpenMissingExternal', 'mediaErrorCard', 'mediaErrorMsg',
      'btnOpenErrorExternal',
      'statJsonStatus', 'statCursor', 'statLines', 'statChars', 'statTabInfo',
      'zoomControlWidget', 'btnZoomOut', 'btnZoomReset', 'btnZoomIn',
      'dropOverlay', 'tabContextMenu', 'explorerContextMenu', 'explorerCtxManageSection',
      'modalCloseConfirm', 'modalCloseText', 'btnCloseCancel', 'btnCloseDiscard', 'btnCloseSave',
      'modalExplorerCreate', 'modalCreateTitle', 'modalCreateLabel', 'explorerCreateInput',
      'modalCreateParentHint', 'btnCreateCancel', 'btnCreateConfirm',
      'modalExplorerRename', 'explorerRenameInput', 'btnRenameCancel', 'btnRenameConfirm',
      'modalExplorerMove', 'explorerMoveSelect', 'btnMoveCancel', 'btnMoveConfirm',
      'modalExplorerDelete', 'modalDeleteText', 'btnDeleteCancel', 'btnDeleteConfirm',
      'modalEditorTheme', 'btnThemeClose', 'btnImportThemeFile', 'themeFileInput',
      'btnExportThemeFile', 'btnSaveCustomTheme', 'btnResetCustomTheme', 'savedThemesList',
      'toast',
    ];
    for (const id of ids) {
      els[id] = document.getElementById(id);
    }
  }

  // ─────────────────────── Logging & Utilitários ───────────────────────

  function logPluginEvent(level, target, message) {
    try {
      if (state.api && typeof state.api.log_event === 'function') {
        Promise.resolve(state.api.log_event(String(level || 'INFO'), String(target || 'stract-json.ui'), String(message || ''))).catch(() => {});
      }
    } catch (_) {
      // nunca quebra a UI por falha de log
    }
  }

  function installGlobalErrorHandlers() {
    window.addEventListener('error', (ev) => {
      logPluginEvent('ERROR', 'stract-json.ui', `${ev.message || 'Erro JS'} (${ev.filename || ''}:${ev.lineno || 0})`);
    });
    window.addEventListener('unhandledrejection', (ev) => {
      const reason = ev.reason ? (ev.reason.stack || ev.reason.message || String(ev.reason)) : 'Promise rejeitada';
      logPluginEvent('ERROR', 'stract-json.ui', `UnhandledRejection: ${reason}`);
    });
  }

  function showToast(msg, type) {
    if (!els.toast) return;
    els.toast.textContent = msg;
    els.toast.className = `toast ${type ? 'toast-' + type : ''}`;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => {
      els.toast.classList.add('hidden');
    }, 2800);
  }

  async function copyTextSafe(text, feedbackMsg) {
    const val = text === undefined || text === null ? '' : String(text);
    // Prioriza navigator.clipboard.writeText (Unicode nativo no WebView2/Chromium)
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(val);
        showToast(feedbackMsg || 'Copiado!', 'success');
        return true;
      }
    } catch (_) {
      // fallback bridge Python/Win32 CF_UNICODETEXT
    }
    try {
      if (state.api && typeof state.api.copy_text === 'function') {
        const res = await state.api.copy_text(val);
        if (res && res.success) {
          showToast(feedbackMsg || 'Copiado!', 'success');
          return true;
        }
      }
    } catch (_) {
      // ignora
    }
    showToast('Não foi possível copiar para a área de transferência.', 'error');
    return false;
  }

  function getBasename(filePath) {
    if (!filePath) return '';
    return String(filePath).replace(/\\/g, '/').split('/').pop() || filePath;
  }

  function getParentDir(filePath) {
    if (!filePath) return '';
    const norm = String(filePath).replace(/[\\/]+$/, '');
    const idx = Math.max(norm.lastIndexOf('/'), norm.lastIndexOf('\\'));
    return idx > 0 ? norm.slice(0, idx) : norm;
  }

  function generateTabId() {
    return `tab_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  }

  function getActiveTab() {
    return state.tabs.find((t) => t.id === state.activeTabId) || null;
  }

  // ─────────────────────── Ponte IPC (pywebview) ───────────────────────

  function waitForApi(timeoutMs = 3000) {
    return new Promise((resolve) => {
      if (window.pywebview && window.pywebview.api) {
        resolve(window.pywebview.api);
        return;
      }
      let done = false;
      const finish = (api) => {
        if (done) return;
        done = true;
        resolve(api || null);
      };
      const timer = setTimeout(() => finish(window.pywebview ? window.pywebview.api : null), timeoutMs);
      window.addEventListener('pywebviewready', () => {
        clearTimeout(timer);
        finish(window.pywebview ? window.pywebview.api : null);
      }, { once: true });
    });
  }

  // ─────────────────────── Temas (App + Editor Compartilhado) ───────────────────────

  function applyAppTheme(theme) {
    state.appTheme = theme === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', state.appTheme);
    if (els.appThemeIcon) {
      els.appThemeIcon.setAttribute('data-icon', state.appTheme === 'light' ? 'moon' : 'sun');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.btnToggleAppTheme);
    }
    if (state.editorTheme === 'm3') applyEditorColors(null);
    scheduleSessionSave();
  }

  function applyEditorColors(colorsObj) {
    const rootStyle = document.documentElement.style;
    for (const k of DEFAULT_COLOR_KEYS) {
      rootStyle.removeProperty(`--cm-${k}`);
    }
    rootStyle.removeProperty('--cm-selection');
    for (let i = 0; i < 6; i++) rootStyle.removeProperty(`--cm-bracket-${i}`);
    if (colorsObj && typeof colorsObj === 'object') {
      for (const k of DEFAULT_COLOR_KEYS) {
        if (isSafeCssColor(colorsObj[k])) {
          rootStyle.setProperty(`--cm-${k}`, colorsObj[k].trim());
        }
      }
      if (isSafeCssColor(colorsObj.selection)) {
        rootStyle.setProperty('--cm-selection', colorsObj.selection.trim());
      }
      for (let i = 0; i < 6; i++) {
        const bKey = `bracket${i}`;
        if (isSafeCssColor(colorsObj[bKey])) {
          rootStyle.setProperty(`--cm-bracket-${i}`, colorsObj[bKey].trim());
        }
      }
    }
  }

  function getActiveEditorColorsMap() {
    if (state.editorTheme === 'dracula') return { ...THEME_PRESETS.dracula };
    if (state.editorTheme === 'custom' && state.customEditorColors) return { ...state.customEditorColors };
    const saved = state.savedThemes.find((t) => t.id === state.editorTheme);
    if (saved && saved.colors) return { ...saved.colors };
    return {};
  }

  function applyEditorTheme(themeId, skipSave) {
    state.editorTheme = themeId || 'dracula';
    if (state.editorTheme === 'm3') {
      applyEditorColors(null);
    } else if (state.editorTheme === 'dracula') {
      applyEditorColors(THEME_PRESETS.dracula);
    } else if (state.editorTheme === 'custom') {
      applyEditorColors(state.customEditorColors || null);
    } else {
      const found = state.savedThemes.find((t) => t.id === state.editorTheme);
      if (found && found.colors) {
        applyEditorColors(found.colors);
      } else {
        state.editorTheme = 'dracula';
        applyEditorColors(THEME_PRESETS.dracula);
      }
    }
    if (els.editorThemeSelect) els.editorThemeSelect.value = state.editorTheme;
    if (!skipSave) scheduleSessionSave();
  }

  function rebuildThemeSelect() {
    if (!els.editorThemeSelect) return;
    const prev = state.editorTheme;
    els.editorThemeSelect.innerHTML = '';
    const builtins = [
      { value: 'm3', label: 'Padrão M3' },
      { value: 'dracula', label: 'Dracula' },
      { value: 'custom', label: 'Customizado' },
    ];
    for (const b of builtins) {
      const opt = document.createElement('option');
      opt.value = b.value;
      opt.textContent = b.label;
      els.editorThemeSelect.appendChild(opt);
    }
    if (state.savedThemes.length > 0) {
      const group = document.createElement('optgroup');
      group.label = 'Compartilhados';
      for (const t of state.savedThemes) {
        const opt = document.createElement('option');
        opt.value = t.id;
        opt.textContent = t.readonlyFallback ? `${t.name} (MD Viewer)` : t.name;
        group.appendChild(opt);
      }
      els.editorThemeSelect.appendChild(group);
    }
    const exists = Array.from(els.editorThemeSelect.options).some((o) => o.value === prev);
    els.editorThemeSelect.value = exists ? prev : 'm3';
  }

  function renderSavedThemesList() {
    if (!els.savedThemesList) return;
    els.savedThemesList.innerHTML = '';
    if (!state.savedThemes.length) {
      const empty = document.createElement('div');
      empty.className = 'modal-hint';
      empty.textContent = 'Nenhum tema compartilhado salvo ainda.';
      els.savedThemesList.appendChild(empty);
      return;
    }
    for (const t of state.savedThemes) {
      const row = document.createElement('div');
      row.className = 'saved-theme-row';

      const meta = document.createElement('div');
      meta.className = 'saved-theme-meta';
      const nameEl = document.createElement('strong');
      nameEl.textContent = t.name;
      meta.appendChild(nameEl);
      const badge = document.createElement('span');
      badge.className = 'saved-theme-badge';
      badge.textContent = t.readonlyFallback ? 'somente-leitura (MD)' : (t.source === 'vscode' ? 'VS Code' : 'Toolbox');
      meta.appendChild(badge);
      row.appendChild(meta);

      const actions = document.createElement('div');
      actions.style.display = 'flex';
      actions.style.gap = '4px';

      const btnApply = document.createElement('button');
      btnApply.className = 'btn btn-secondary btn-sm';
      btnApply.type = 'button';
      btnApply.textContent = 'Aplicar';
      btnApply.addEventListener('click', () => {
        applyEditorTheme(t.id);
        syncColorInputsFromCurrentTheme();
        showToast(`Tema '${t.name}' aplicado.`, 'success');
      });
      actions.appendChild(btnApply);

      if (!t.readonlyFallback) {
        const btnDel = document.createElement('button');
        btnDel.className = 'btn btn-danger btn-sm';
        btnDel.type = 'button';
        btnDel.textContent = 'Remover';
        btnDel.addEventListener('click', async () => {
          if (!state.api || !state.api.delete_editor_theme) return;
          const res = await state.api.delete_editor_theme(t.id);
          if (res && res.success) {
            await syncImportedThemesFromDisk();
            if (state.editorTheme === t.id) applyEditorTheme('m3');
            showToast(`Tema '${t.name}' removido.`, 'success');
          } else {
            showToast((res && res.error) || 'Falha ao remover tema.', 'error');
          }
        });
        actions.appendChild(btnDel);
      }

      row.appendChild(actions);
      els.savedThemesList.appendChild(row);
    }
  }

  async function syncImportedThemesFromDisk() {
    if (!state.api || typeof state.api.list_editor_themes !== 'function') return;
    try {
      const res = await state.api.list_editor_themes();
      if (res && res.success && Array.isArray(res.themes)) {
        state.savedThemes = res.themes;
        rebuildThemeSelect();
        renderSavedThemesList();
        applyEditorTheme(state.editorTheme, true);
      }
    } catch (err) {
      logPluginEvent('WARN', 'stract-json.themes', `Falha ao listar temas: ${err}`);
    }
  }

  function _cssColorToHex(val, fallback) {
    if (!val) return fallback;
    const v = val.trim();
    if (/^#[0-9a-fA-F]{6}$/.test(v)) return v;
    if (/^#[0-9a-fA-F]{3}$/.test(v)) {
      return '#' + v[1] + v[1] + v[2] + v[2] + v[3] + v[3];
    }
    return fallback;
  }

  function syncColorInputsFromCurrentTheme() {
    const computed = getComputedStyle(document.documentElement);
    const activeMap = getActiveEditorColorsMap();
    document.querySelectorAll('[data-color-key]').forEach((input) => {
      const key = input.getAttribute('data-color-key');
      const val = activeMap[key] || computed.getPropertyValue(`--cm-${key}`).trim();
      input.value = _cssColorToHex(val, '#3b82f6');
    });
  }

  // ─────────────────────── Modos de Exibição & Layout ───────────────────────

  function applyViewMode(mode) {
    const valid = ['split', 'reader', 'editor'].includes(mode) ? mode : 'split';
    state.viewMode = valid;
    const activeTab = getActiveTab();
    if (isMediaPreviewTab(activeTab)) {
      applyReadOnlyUiState(activeTab);
      scheduleSessionSave();
      return;
    }
    document.body.classList.remove('layout-split', 'layout-reader', 'layout-editor', 'layout-media-preview');
    document.body.classList.add(`layout-${valid}`);
    [els.btnModeSplit, els.btnModeReader, els.btnModeEditor].forEach((btn) => {
      if (!btn) return;
      btn.classList.toggle('active', btn.getAttribute('data-mode') === valid);
    });
    if (valid === 'split') {
      els.editorPane.style.width = `${state.editorSplitPercent}%`;
    } else {
      els.editorPane.style.width = '';
    }
    scheduleSessionSave();
  }

  // ─────────────────────── Pré-visualização Somente Leitura (Runtime) ───────────────────────

  const officeAssetLoadPromises = {};

  function isMediaPreviewTab(tab) {
    if (!tab) return false;
    return isMediaPreviewType(tab.fileType || (tab.filePath ? getClientFileType(tab.filePath) : ''));
  }

  function isReadOnlyTab(tab) {
    if (!tab) return false;
    if (tab.readOnly) return true;
    if (isMediaPreviewTab(tab)) return true;
    if (tab.filePath && getClientFileType(tab.filePath) !== 'json') return true;
    return false;
  }

  function getIconForFileType(fileType, filename) {
    const t = fileType || getClientFileType(filename);
    if (t === 'image') return 'image';
    if (t === 'spreadsheet') return 'file-spreadsheet';
    if (t === 'json') return 'code';
    return 'file-text';
  }

  function formatPreviewBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function sanitizePreviewDom(rootEl) {
    if (!rootEl || typeof rootEl.querySelectorAll !== 'function') return;
    for (const el of Array.from(rootEl.querySelectorAll('*'))) {
      const tag = el.tagName.toLowerCase();
      if (PREVIEW_DROP_TAGS.has(tag)) { el.remove(); continue; }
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
        } else if (name === 'href' && !_isSafePreviewHref(attr.value)) {
          el.removeAttribute(attr.name);
        } else if (name === 'src' && !PREVIEW_SAFE_IMG_DATA_RE.test(String(attr.value || '').trim())) {
          el.removeAttribute(attr.name);
        }
      }
    }
  }

  function base64ToUint8ArrayPreview(b64) {
    const bin = atob(b64 || '');
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
  }

  function createBlobUrlFromBase64(b64, mime) {
    const bytes = base64ToUint8ArrayPreview(b64);
    return URL.createObjectURL(new Blob([bytes], { type: mime }));
  }

  function revokeTabBlobUrl(tab) {
    if (tab && tab.blobUrl) {
      try { URL.revokeObjectURL(tab.blobUrl); } catch (_) {}
      tab.blobUrl = '';
    }
  }

  function applyReadOnlyUiState(tab) {
    const isMedia = isMediaPreviewTab(tab);
    const isRO = isReadOnlyTab(tab);

    if (els.readOnlyHeaderBadge) els.readOnlyHeaderBadge.classList.toggle('hidden', !isRO);
    if (els.mediaPreviewPane) els.mediaPreviewPane.classList.toggle('hidden', !isMedia);

    const setBtnDisabled = (btn, disabled, hide = false) => {
      if (!btn) return;
      btn.disabled = Boolean(disabled);
      btn.classList.toggle('is-readonly-disabled', Boolean(disabled));
      btn.classList.toggle('is-readonly-hidden', Boolean(hide));
    };

    if (isMedia) {
      document.body.classList.remove('layout-split', 'layout-reader', 'layout-editor');
      document.body.classList.add('layout-media-preview');
      setBtnDisabled(els.btnSaveFile, true, true);
      setBtnDisabled(els.btnFormat2, true, true);
      setBtnDisabled(els.btnFormat4, true, true);
      setBtnDisabled(els.btnMinify, true, true);
      setBtnDisabled(els.btnExtractToTab, true, true);
      if (els.modeSwitcher) {
        els.modeSwitcher.classList.add('is-readonly-disabled');
        els.modeSwitcher.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      }
      if (els.statJsonStatus) {
        els.statJsonStatus.textContent = 'Somente leitura';
        els.statJsonStatus.className = 'status-pill status-neutral';
      }
      if (els.statCursor) els.statCursor.textContent = '';
      if (els.statLines) {
        const labelMap = { image: 'Imagem', pdf: 'PDF', spreadsheet: 'Planilha', document: 'Documento' };
        els.statLines.textContent = labelMap[tab.fileType] || 'Pré-visualização';
      }
      if (els.statChars) els.statChars.textContent = tab.previewSize ? formatPreviewBytes(tab.previewSize) : '';
      return;
    }

    document.body.classList.remove('layout-media-preview');
    const mode = ['split', 'reader', 'editor'].includes(state.viewMode) ? state.viewMode : 'split';
    document.body.classList.add(`layout-${mode}`);
    if (els.modeSwitcher) {
      els.modeSwitcher.classList.remove('is-readonly-disabled');
      els.modeSwitcher.querySelectorAll('button').forEach((b) => { b.disabled = false; });
    }
    if (mode === 'split' && els.editorPane) {
      els.editorPane.style.width = `${state.editorSplitPercent}%`;
    } else if (els.editorPane) {
      els.editorPane.style.width = '';
    }

    setBtnDisabled(els.btnSaveFile, isRO, false);
    setBtnDisabled(els.btnFormat2, isRO, false);
    setBtnDisabled(els.btnFormat4, isRO, false);
    setBtnDisabled(els.btnMinify, isRO, false);
    setBtnDisabled(els.btnExtractToTab, false, false);

    if (state.cmEditor && typeof state.cmEditor.setReadOnly === 'function') {
      state.cmEditor.setReadOnly(isRO);
    }
  }

  async function ensureOfficeAssetLoaded(assetName) {
    if (assetName === 'xlsx' && window.XLSX) return true;
    if (assetName === 'mammoth' && window.mammoth) return true;
    if (officeAssetLoadPromises[assetName]) return officeAssetLoadPromises[assetName];

    officeAssetLoadPromises[assetName] = (async () => {
      if (!state.api || typeof state.api.get_office_viewer_asset !== 'function') {
        throw new Error('API do office-viewer indisponível.');
      }
      const res = await state.api.get_office_viewer_asset(assetName);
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
    const lines = String(text || '').replace(/^\uFEFF/, '').split(/\r?\n/).filter((l) => l.trim().length > 0).slice(0, 20);
    if (!lines.length) return ',';
    let best = ',', bestScore = -1;
    for (const delim of [',', ';', '\t']) {
      const counts = lines.map((line) => {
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
      const score = total * 2 + counts.filter((c) => c > 0).length * 10 + counts.filter((c) => c === counts[0]).length * 15;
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
      if (!ws || !ws['!ref']) { sheets[name] = { headers: [], rows: [] }; continue; }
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
    tab.mtime = payload.mtime || tab.mtime || 0;
    tab.previewSubType = payload.type || '';
    tab.fileType = payload.fileType || getClientFileType(payload.filename || payload.path);
    tab.readOnly = true;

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
    const existing = state.tabs.find((t) => t.filePath && t.filePath.toLowerCase() === payload.path.toLowerCase());
    const tab = existing || {
      id: generateTabId(),
      title: payload.filename || getBasename(payload.path),
      filePath: payload.path,
      fileType: payload.fileType || getClientFileType(payload.filename || payload.path),
      readOnly: true,
      content: '',
      savedContent: '',
      dirty: false,
      mtime: payload.mtime || 0,
      scrollTop: 0,
      cursorPos: 0,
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
      previewSubType: '',
      needsHydration: false,
      loadingPreview: false,
    };
    if (!existing) state.tabs.push(tab);
    await applyPreviewPayloadToTab(tab, payload);
    renderTabs();
    activateTab(tab.id);
    scheduleSessionSave();
    return tab;
  }

  async function hydrateReadOnlyTab(tab, encoding = null) {
    if (!tab || !tab.filePath || !state.api || typeof state.api.read_preview_file !== 'function') return;
    tab.loadingPreview = true;
    try {
      const res = await state.api.read_preview_file(tab.filePath, encoding || tab.csvEncoding || 'auto');
      await applyPreviewPayloadToTab(tab, res || { success: false, error: 'Resposta vazia ao ler arquivo.' });
    } catch (err) {
      tab.loadingPreview = false;
      tab.previewError = `Falha ao abrir arquivo: ${err.message || err}`;
    }
    if (state.activeTabId === tab.id) {
      renderMediaPreviewTab(tab);
      applyReadOnlyUiState(tab);
    }
  }

  function applyMediaImageZoomUi(tab) {
    const zoom = Math.min(400, Math.max(20, Number(tab.imageZoom) || 100));
    tab.imageZoom = zoom;
    if (els.mediaPreviewImg) {
      els.mediaPreviewImg.classList.toggle('is-fit', Boolean(tab.imageFit));
      els.mediaPreviewImg.style.width = tab.imageFit ? '' : `${zoom}%`;
    }
    if (els.btnMediaZoomReset) els.btnMediaZoomReset.textContent = `${zoom}%`;
    if (els.btnMediaImageFit) els.btnMediaImageFit.classList.toggle('active', Boolean(tab.imageFit));
    syncZoomControlUi(tab);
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
    state.zoomPercent = safe;
    if (typeof document !== 'undefined' && document.documentElement && document.documentElement.style) {
      document.documentElement.style.setProperty('--zoom-factor', String(safe / 100));
    }
    if (state.cmEditor && state.cmEditor.view && typeof state.cmEditor.view.requestMeasure === 'function') {
      try {
        state.cmEditor.view.requestMeasure();
      } catch (_) {
        // ignora caso a view esteja em teardown
      }
    }
    return safe;
  }

  function syncZoomControlUi(tab = getActiveTab()) {
    if (!els.zoomControlWidget) return;
    const range = getActiveZoomRange(tab);
    if (range.disabled) {
      els.zoomControlWidget.classList.add('hidden');
      if (els.btnZoomOut) els.btnZoomOut.disabled = true;
      if (els.btnZoomReset) els.btnZoomReset.disabled = true;
      if (els.btnZoomIn) els.btnZoomIn.disabled = true;
      return;
    }
    els.zoomControlWidget.classList.remove('hidden');
    const current = range.mode === 'image'
      ? clampZoomValue(tab ? tab.imageZoom : 100, range)
      : clampZoomValue(state.zoomPercent, range);
    if (els.btnZoomReset) {
      els.btnZoomReset.disabled = false;
      els.btnZoomReset.textContent = `${current}%`;
    }
    if (els.btnZoomOut) els.btnZoomOut.disabled = current <= range.min;
    if (els.btnZoomIn) els.btnZoomIn.disabled = current >= range.max;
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
    scheduleSessionSave();
    return next;
  }

  function adjustZoom(direction) {
    const tab = getActiveTab();
    const range = getActiveZoomRange(tab);
    if (range.disabled) return null;
    const dir = Number(direction) < 0 ? -1 : 1;
    const current = range.mode === 'image'
      ? clampZoomValue(tab ? tab.imageZoom : 100, range)
      : clampZoomValue(state.zoomPercent, range);
    return applyZoom(current + dir * range.step, tab);
  }

  function resetZoom() {
    return applyZoom(100, getActiveTab());
  }

  function renderMediaSpreadsheet(tab) {
    const data = tab.sheetData;
    if (!data || !els.mediaSheetTabs || !els.mediaSheetThead || !els.mediaSheetTbody) return;

    els.mediaSheetTabs.innerHTML = '';
    for (const name of data.sheetNames) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `media-sheet-tab-btn${name === tab.activeSheet ? ' active' : ''}`;
      b.textContent = name;
      b.addEventListener('click', () => {
        tab.activeSheet = name;
        tab.sheetPage = 1;
        tab.sheetSortCol = null;
        tab.sheetSortDir = null;
        renderMediaSpreadsheet(tab);
        scheduleSessionSave();
      });
      els.mediaSheetTabs.appendChild(b);
    }

    const sheet = data.sheets[tab.activeSheet] || { headers: [], rows: [] };
    els.mediaSheetThead.innerHTML = '';
    const htr = document.createElement('tr');
    const numTh = document.createElement('th');
    numTh.className = 'row-num-col';
    numTh.textContent = '#';
    htr.appendChild(numTh);

    sheet.headers.forEach((h, colIdx) => {
      const th = document.createElement('th');
      const indicator = tab.sheetSortCol === colIdx ? (tab.sheetSortDir === 'asc' ? ' ▲' : ' ▼') : '';
      th.textContent = `${h}${indicator}`;
      th.addEventListener('click', () => {
        if (tab.sheetSortCol !== colIdx) { tab.sheetSortCol = colIdx; tab.sheetSortDir = 'asc'; }
        else if (tab.sheetSortDir === 'asc') { tab.sheetSortDir = 'desc'; }
        else { tab.sheetSortCol = null; tab.sheetSortDir = null; }
        tab.sheetPage = 1;
        renderMediaSpreadsheet(tab);
      });
      htr.appendChild(th);
    });
    els.mediaSheetThead.appendChild(htr);

    const q = String(tab.sheetSearch || '').trim().toLowerCase();
    let rows = sheet.rows.map((r, i) => ({ row: r, idx: i + 1 }));
    if (q) rows = rows.filter((item) => item.row.some((cell) => String(cell ?? '').toLowerCase().includes(q)));
    if (tab.sheetSortCol !== null && tab.sheetSortDir) {
      const col = tab.sheetSortCol;
      const mult = tab.sheetSortDir === 'asc' ? 1 : -1;
      rows.sort((a, b) => mult * String(a.row[col] ?? '').localeCompare(String(b.row[col] ?? ''), 'pt-BR', { numeric: true, sensitivity: 'base' }));
    }

    const totalPages = Math.max(1, Math.ceil(rows.length / MEDIA_PAGE_SIZE));
    tab.sheetPage = Math.min(Math.max(1, tab.sheetPage || 1), totalPages);
    const start = (tab.sheetPage - 1) * MEDIA_PAGE_SIZE;
    const pageItems = rows.slice(start, start + MEDIA_PAGE_SIZE);

    els.mediaSheetTbody.innerHTML = '';
    if (els.mediaSheetEmpty) els.mediaSheetEmpty.classList.toggle('hidden', pageItems.length > 0);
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
    els.mediaSheetTbody.appendChild(frag);

    if (els.mediaSheetFooterInfo) {
      const filteredTxt = rows.length !== sheet.rows.length ? ` (${rows.length} filtradas)` : '';
      const encTxt = tab.previewSubType === 'csv' ? ` • ${tab.detectedEncoding || tab.csvEncoding || 'auto'}` : '';
      els.mediaSheetFooterInfo.textContent = `${tab.activeSheet} • ${sheet.rows.length}×${sheet.headers.length}${filteredTxt}${encTxt}`;
    }
    if (els.mediaPageIndicator) els.mediaPageIndicator.textContent = `Pág. ${tab.sheetPage} / ${totalPages}`;
    if (els.btnMediaPagePrev) els.btnMediaPagePrev.disabled = tab.sheetPage <= 1;
    if (els.btnMediaPageNext) els.btnMediaPageNext.disabled = tab.sheetPage >= totalPages;
  }

  function renderMediaPreviewTab(tab) {
    if (!tab) return;
    [els.mediaImageWrap, els.mediaPdfWrap, els.mediaSheetWrap, els.mediaDocWrap, els.mediaMissingOfficeCard, els.mediaErrorCard]
      .forEach((el) => { if (el) el.classList.add('hidden'); });
    [els.mediaImageControls, els.mediaPdfControls, els.mediaSheetControls]
      .forEach((el) => { if (el) el.classList.add('hidden'); });

    const sizeLabel = tab.previewSize ? ` • ${formatPreviewBytes(tab.previewSize)}` : '';
    if (els.mediaPreviewMeta) els.mediaPreviewMeta.textContent = `${tab.title}${sizeLabel}`;

    if (tab.loadingPreview) {
      if (els.mediaErrorMsg) els.mediaErrorMsg.textContent = 'Carregando pré-visualização...';
      if (els.mediaErrorCard) els.mediaErrorCard.classList.remove('hidden');
      return;
    }
    if (tab.officeViewerMissing) {
      if (els.mediaMissingOfficeMsg && tab.officeViewerMessage) els.mediaMissingOfficeMsg.textContent = tab.officeViewerMessage;
      if (els.mediaMissingOfficeCard) els.mediaMissingOfficeCard.classList.remove('hidden');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.mediaMissingOfficeCard);
      return;
    }
    if (tab.previewError) {
      if (els.mediaErrorMsg) els.mediaErrorMsg.textContent = tab.previewError;
      if (els.mediaErrorCard) els.mediaErrorCard.classList.remove('hidden');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.mediaErrorCard);
      return;
    }
    if (tab.fileType === 'image') {
      if (els.mediaPreviewImg) {
        els.mediaPreviewImg.src = tab.dataUrl || '';
        els.mediaPreviewImg.alt = tab.title;
        applyMediaImageZoomUi(tab);
      }
      if (els.mediaImageWrap) els.mediaImageWrap.classList.remove('hidden');
      if (els.mediaImageControls) els.mediaImageControls.classList.remove('hidden');
      return;
    }
    if (tab.fileType === 'pdf') {
      if (els.mediaPdfFrame && els.mediaPdfFrame.src !== (tab.blobUrl || '')) {
        els.mediaPdfFrame.src = tab.blobUrl || 'about:blank';
      }
      if (els.mediaPdfWrap) els.mediaPdfWrap.classList.remove('hidden');
      if (els.mediaPdfControls) els.mediaPdfControls.classList.remove('hidden');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.mediaPdfWrap);
      return;
    }
    if (tab.fileType === 'spreadsheet') {
      if (els.mediaCsvEncodingWrap) {
        els.mediaCsvEncodingWrap.classList.toggle('hidden', tab.previewSubType !== 'csv' && getFileExtLower(tab.filePath || tab.title) !== '.csv');
      }
      if (els.mediaCsvEncodingSelect) els.mediaCsvEncodingSelect.value = tab.csvEncoding || 'auto';
      if (els.mediaSheetSearchInput) els.mediaSheetSearchInput.value = tab.sheetSearch || '';
      if (els.mediaSheetControls) els.mediaSheetControls.classList.remove('hidden');
      if (els.mediaSheetWrap) els.mediaSheetWrap.classList.remove('hidden');
      renderMediaSpreadsheet(tab);
      return;
    }
    if (tab.fileType === 'document') {
      if (els.mediaDocContent) {
        els.mediaDocContent.innerHTML = '';
        if (tab.docHtml) {
          els.mediaDocContent.innerHTML = tab.docHtml;
          sanitizePreviewDom(els.mediaDocContent);
        } else {
          const pre = document.createElement('pre');
          pre.className = 'doc-legacy-text';
          pre.textContent = tab.docText || '';
          els.mediaDocContent.appendChild(pre);
        }
      }
      if (els.mediaLegacyDocBanner) els.mediaLegacyDocBanner.classList.toggle('hidden', !tab.legacyWarning);
      if (els.mediaDocWrap) els.mediaDocWrap.classList.remove('hidden');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.mediaDocWrap);
    }
  }

  async function openActivePreviewExternal() {
    const tab = getActiveTab();
    if (!tab || !tab.filePath || !state.api || typeof state.api.open_preview_external !== 'function') return;
    const res = await state.api.open_preview_external(tab.filePath);
    if (!res || !res.success) {
      showToast((res && res.error) || 'Não foi possível abrir no visualizador do sistema.', 'error');
    }
  }

  function applyExplorerCollapsed(collapsed) {
    state.isExplorerCollapsed = Boolean(collapsed);
    if (els.fileExplorerPane) {
      els.fileExplorerPane.classList.toggle('explorer-collapsed', state.isExplorerCollapsed);
    }
    if (els.explorerChevron) {
      els.explorerChevron.setAttribute('data-icon', state.isExplorerCollapsed ? 'chevron-right' : 'chevron-down');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.btnToggleExplorer);
    }
    scheduleSessionSave();
  }

  function applySidebarVisibility(visible) {
    state.isSidebarVisible = Boolean(visible);
    if (els.fileExplorerPane) {
      els.fileExplorerPane.classList.toggle('sidebar-hidden', !state.isSidebarVisible);
    }
    if (els.sidebarSplitter) {
      els.sidebarSplitter.classList.toggle('hidden', !state.isSidebarVisible);
    }
    if (state.isSidebarVisible && els.fileExplorerPane) {
      els.fileExplorerPane.style.width = `${state.sidebarWidth}px`;
    }
    scheduleSessionSave();
  }

  // ─────────────────────── Abas & Hot Exit ───────────────────────

  function createTab(opts = {}) {
    const id = opts.id || generateTabId();
    const title = opts.title || (opts.filePath ? getBasename(opts.filePath) : `sem-titulo-${state.tabCounter++}.json`);
    const tab = {
      id,
      title,
      filePath: opts.filePath || '',
      fileType: opts.fileType || (opts.filePath ? getClientFileType(opts.filePath) : 'json'),
      readOnly: opts.readOnly !== undefined ? Boolean(opts.readOnly) : (Boolean(opts.filePath) && getClientFileType(opts.filePath) !== 'json'),
      content: opts.content !== undefined ? String(opts.content) : '',
      savedContent: opts.savedContent !== undefined ? String(opts.savedContent) : (opts.filePath ? String(opts.content || '') : ''),
      dirty: opts.dirty !== undefined ? Boolean(opts.dirty) : false,
      mtime: opts.mtime || 0,
      scrollTop: opts.scrollTop || 0,
      cursorPos: opts.cursorPos || 0,
    };
    if (tab.readOnly) {
      tab.dirty = false;
    } else if (opts.savedContent === undefined && !opts.filePath && tab.content) {
      tab.dirty = true;
    }
    state.tabs.push(tab);
    renderTabs();
    activateTab(tab.id);
    scheduleSessionSave();
    return tab;
  }

  function renderTabs() {
    if (!els.tabsList) return;
    els.tabsList.innerHTML = '';
    for (const tab of state.tabs) {
      const el = document.createElement('div');
      el.className = `tab-item${tab.id === state.activeTabId ? ' active' : ''}`;
      el.setAttribute('role', 'tab');
      el.setAttribute('aria-selected', tab.id === state.activeTabId ? 'true' : 'false');
      const isRO = isReadOnlyTab(tab);
      el.title = isRO ? `${tab.filePath || tab.title} (Somente leitura)` : (tab.filePath || tab.title);

      const iconSpan = document.createElement('span');
      iconSpan.className = 'icon-sm';
      iconSpan.setAttribute('data-icon', getIconForFileType(tab.fileType, tab.filePath || tab.title));
      el.appendChild(iconSpan);

      const titleSpan = document.createElement('span');
      titleSpan.className = 'tab-title';
      titleSpan.textContent = tab.title;
      el.appendChild(titleSpan);

      if (isRO) {
        const roPill = document.createElement('span');
        roPill.className = 'tab-readonly-pill';
        roPill.title = 'Somente leitura';
        roPill.innerHTML = '<span data-icon="lock"></span>';
        el.appendChild(roPill);
      } else if (tab.dirty) {
        const dot = document.createElement('span');
        dot.className = 'tab-dirty-dot';
        dot.title = 'Alterações não salvas';
        el.appendChild(dot);
      }

      const closeBtn = document.createElement('button');
      closeBtn.className = 'tab-close-btn';
      closeBtn.type = 'button';
      closeBtn.title = 'Fechar aba (Ctrl+W)';
      closeBtn.innerHTML = '<span data-icon="x"></span>';
      closeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        requestCloseTabs([tab.id]);
      });
      el.appendChild(closeBtn);

      el.addEventListener('click', () => activateTab(tab.id));
      el.addEventListener('auxclick', (e) => {
        if (e.button === 1) {
          e.preventDefault();
          requestCloseTabs([tab.id]);
        }
      });
      el.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        openTabContextMenu(e.clientX, e.clientY, tab.id);
      });

      els.tabsList.appendChild(el);
    }
    if (typeof window.renderIcons === 'function') window.renderIcons(els.tabsList);
  }

  function updateWindowTitle() {
    const tab = getActiveTab();
    const label = tab ? `${(!isReadOnlyTab(tab) && tab.dirty) ? '● ' : ''}${tab.title} — Stract JSON` : 'Stract JSON';
    document.title = label;
    if (els.editorActiveFileLabel) {
      els.editorActiveFileLabel.textContent = tab ? (tab.filePath || tab.title) : '';
    }
    if (state.api && typeof state.api.set_window_title === 'function') {
      Promise.resolve(state.api.set_window_title(label)).catch(() => {});
    }
  }

  // ─────────────────────── Adapter CodeMirror 6 ───────────────────────

  function getEditorText() {
    return state.cmEditor ? state.cmEditor.getValue() : '';
  }

  function setEditorText(text, opts = {}) {
    if (state.cmEditor) {
      state.cmEditor.setValue(text, opts);
    }
  }

  function initCodeMirrorEditor() {
    if (!els.editorCmHost) return;
    if (window.StractJsonCodeEditor && typeof window.StractJsonCodeEditor.createEditor === 'function') {
      state.cmEditor = window.StractJsonCodeEditor.createEditor(els.editorCmHost, {
        doc: '',
        useJsonLanguage: true,
        onChange: (nextVal) => {
          const tab = getActiveTab();
          if (tab && !isReadOnlyTab(tab)) {
            tab.content = nextVal;
            tab.dirty = tab.content !== tab.savedContent;
            renderTabs();
            updateWindowTitle();
          }
          updateGutterAndStats();
          scheduleValidation();
          scheduleReaderRender(false);
          scheduleSessionSave();
        },
        onSelectionChange: () => {
          updateGutterAndStats();
        },
      });
    }
  }

  function applyOutlineCollapsed(collapsed) {
    state.isOutlineCollapsed = Boolean(collapsed);
    if (els.outlineSection) {
      els.outlineSection.classList.toggle('outline-collapsed', state.isOutlineCollapsed);
    }
    if (els.outlineChevron) {
      els.outlineChevron.setAttribute('data-icon', state.isOutlineCollapsed ? 'chevron-right' : 'chevron-down');
      if (typeof window.renderIcons === 'function') window.renderIcons(els.btnToggleOutline);
    }
    scheduleSessionSave();
  }

  function activateTab(tabId) {
    const current = getActiveTab();
    if (current && !isMediaPreviewTab(current) && state.cmEditor) {
      current.content = state.cmEditor.getValue();
      current.scrollTop = state.cmEditor.getScrollTop();
      current.cursorPos = state.cmEditor.getSelection().start || 0;
      current.viewState = state.cmEditor.saveViewState();
    }
    const next = state.tabs.find((t) => t.id === tabId);
    if (!next) return;
    state.activeTabId = next.id;
    state.collapsedPaths.clear();
    state.activeOutlineId = null;

    if (isMediaPreviewTab(next)) {
      applyReadOnlyUiState(next);
      renderMediaPreviewTab(next);
      renderOutline();
      renderTabs();
      renderExplorerTree();
      updateWindowTitle();
      syncZoomControlUi(next);
      if (next.needsHydration && !next.loadingPreview && next.filePath) {
        hydrateReadOnlyTab(next);
      }
      scheduleSessionSave();
      return;
    }

    applyReadOnlyUiState(next);
    if (state.cmEditor) {
      state.cmEditor.restoreViewState(next.viewState || null, next.content, next.cursorPos || 0, next.scrollTop || 0);
      if (typeof state.cmEditor.setReadOnly === 'function') {
        state.cmEditor.setReadOnly(isReadOnlyTab(next));
      }
    }
    updateGutterAndStats();
    scheduleValidation();
    scheduleReaderRender(true);
    renderTabs();
    renderExplorerTree();
    updateWindowTitle();
    syncZoomControlUi(next);
    scheduleSessionSave();
  }

  async function saveTab(tab, forceSaveAs = false) {
    if (!tab) return false;
    if (isReadOnlyTab(tab)) {
      showToast('Arquivo em modo somente leitura: apenas arquivos .json podem ser salvos.', 'info');
      return false;
    }
    if (!state.api) {
      showToast('API desktop indisponível para salvar.', 'error');
      return false;
    }
    try {
      let res;
      if (forceSaveAs || !tab.filePath) {
        res = await state.api.save_file_dialog(tab.content, forceSaveAs ? '' : tab.filePath, tab.title || 'dados.json');
      } else {
        res = await state.api.save_file(tab.filePath, tab.content);
      }
      if (!res || res.cancelled) return false;
      if (!res.success) {
        showToast(res.error || 'Erro ao salvar arquivo.', 'error');
        return false;
      }
      tab.filePath = res.path;
      tab.title = res.filename || getBasename(res.path);
      tab.savedContent = tab.content;
      tab.dirty = false;
      tab.mtime = res.mtime || Date.now() / 1000;
      renderTabs();
      updateWindowTitle();
      scheduleSessionSave();
      showToast(`Salvo: ${tab.title}`, 'success');
      if (state.openedFolder) refreshExplorer();
      return true;
    } catch (err) {
      showToast(`Erro ao salvar: ${err}`, 'error');
      return false;
    }
  }

  function closeTabImmediate(tabId) {
    const idx = state.tabs.findIndex((t) => t.id === tabId);
    if (idx === -1) return;
    const [removed] = state.tabs.splice(idx, 1);
    if (removed) revokeTabBlobUrl(removed);
    if (state.api && typeof state.api.delete_tab_snapshot === 'function') {
      Promise.resolve(state.api.delete_tab_snapshot(tabId)).catch(() => {});
    }
    if (state.tabs.length === 0) {
      createTab({ content: '' });
      return;
    }
    if (state.activeTabId === tabId) {
      const nextIdx = Math.min(idx, state.tabs.length - 1);
      activateTab(state.tabs[nextIdx].id);
    } else {
      renderTabs();
      scheduleSessionSave();
    }
  }

  function requestCloseTabs(tabIds) {
    const ids = tabIds.filter((id) => state.tabs.some((t) => t.id === id));
    if (!ids.length) return;
    const dirtyTabs = ids.map((id) => state.tabs.find((t) => t.id === id)).filter((t) => t && !isReadOnlyTab(t) && t.dirty);
    if (dirtyTabs.length === 0) {
      ids.forEach((id) => closeTabImmediate(id));
      return;
    }
    state.pendingCloseTabIds = ids;
    const names = dirtyTabs.map((t) => `"${t.title}"`).join(', ');
    els.modalCloseText.textContent = dirtyTabs.length === 1
      ? `A aba ${names} possui alterações não salvas. Deseja salvar antes de fechar?`
      : `As abas ${names} possuem alterações não salvas. Deseja salvar antes de fechar?`;
    els.modalCloseConfirm.classList.remove('hidden');
  }

  function scheduleSessionSave() {
    clearTimeout(state.sessionSaveTimer);
    state.sessionSaveTimer = setTimeout(saveSessionNow, 450);
  }

  async function saveSessionNow() {
    if (!state.api || typeof state.api.save_session !== 'function') return;
    const current = getActiveTab();
    if (current && !isMediaPreviewTab(current) && state.cmEditor) {
      current.content = state.cmEditor.getValue();
      current.scrollTop = state.cmEditor.getScrollTop();
      current.cursorPos = state.cmEditor.getSelection().start || 0;
    }
    const snapshots = {};
    const sessionTabs = state.tabs.map((t) => {
      if (isMediaPreviewTab(t)) {
        return {
          id: t.id,
          title: t.title,
          filename: t.title,
          filePath: t.filePath,
          path: t.filePath,
          fileType: t.fileType || getClientFileType(t.filePath || t.title),
          readOnly: true,
          mtime: t.mtime || 0,
          csvEncoding: t.csvEncoding || 'auto',
          activeSheet: t.activeSheet || '',
          zoom: Number(t.imageZoom) || 100,
        };
      }
      snapshots[t.id] = t.content;
      return {
        id: t.id,
        title: t.title,
        filePath: t.filePath,
        fileType: t.fileType || getClientFileType(t.filePath || t.title),
        readOnly: isReadOnlyTab(t),
        dirty: isReadOnlyTab(t) ? false : t.dirty,
        savedContent: (!isReadOnlyTab(t) && t.dirty) ? t.savedContent : '',
        scrollTop: t.scrollTop || 0,
        cursorPos: t.cursorPos || 0,
      };
    });
    const sessionData = {
      activeTabId: state.activeTabId,
      viewMode: state.viewMode,
      theme: state.appTheme,
      editorTheme: state.editorTheme,
      customEditorColors: state.customEditorColors,
      openedFolder: state.openedFolder,
      sidebarWidth: state.sidebarWidth,
      sidebarSplitRatio: state.editorSplitPercent,
      isExplorerCollapsed: state.isExplorerCollapsed,
      isOutlineCollapsed: state.isOutlineCollapsed,
      isSidebarVisible: state.isSidebarVisible,
      jsonOnly: state.jsonOnly,
      jsonOnlyUserSet: state.jsonOnlyUserSet,
      zoomPercent: clampZoomValue(state.zoomPercent, TEXT_ZOOM_RANGE),
      tabs: sessionTabs,
    };
    try {
      await state.api.save_session(sessionData, snapshots);
    } catch (_) {
      // silencioso
    }
  }

  function syncJsonOnlyButtonUi() {
    if (!els.btnToggleJsonOnly) return;
    els.btnToggleJsonOnly.classList.toggle('active', state.jsonOnly);
    els.btnToggleJsonOnly.textContent = state.jsonOnly ? '.json' : 'Tudo';
    els.btnToggleJsonOnly.title = state.jsonOnly
      ? 'Filtrando apenas .json/.ndjson/.jsonl. Clique para exibir todos os arquivos suportados (texto, logs, código, imagens, PDF e Office).'
      : 'Exibindo todos os arquivos suportados (texto, logs, código, imagens, PDF e Office). Clique para filtrar apenas .json/.ndjson/.jsonl.';
  }

  function applyRestoredJsonOnlyPref(sessionData) {
    if (sessionData && sessionData.jsonOnlyUserSet === true && typeof sessionData.jsonOnly === 'boolean') {
      state.jsonOnly = sessionData.jsonOnly;
      state.jsonOnlyUserSet = true;
    } else {
      // Migração de sessões legadas (pré-v2.3.1 gravavam jsonOnly: true como default automático)
      state.jsonOnly = false;
      state.jsonOnlyUserSet = false;
    }
    syncJsonOnlyButtonUi();
  }

  async function restoreSessionAndInitialFile() {
    syncJsonOnlyButtonUi();
    if (!state.api) {
      createTab({ content: '' });
      return;
    }
    try {
      const sRes = await state.api.load_session();
      if (sRes && sRes.success && sRes.hasSession && sRes.data) {
        const d = sRes.data;
        if (d.theme) applyAppTheme(d.theme);
        if (d.customEditorColors && typeof d.customEditorColors === 'object') {
          state.customEditorColors = d.customEditorColors;
        }
        if (d.editorTheme) state.editorTheme = d.editorTheme;
        if (typeof d.sidebarWidth === 'number') state.sidebarWidth = Math.max(160, Math.min(480, d.sidebarWidth));
        if (typeof d.sidebarSplitRatio === 'number') state.editorSplitPercent = Math.max(20, Math.min(80, d.sidebarSplitRatio));
        if (typeof d.zoomPercent === 'number' && !isNaN(d.zoomPercent)) {
          state.zoomPercent = clampZoomValue(d.zoomPercent, TEXT_ZOOM_RANGE);
        }
        applyRestoredJsonOnlyPref(d);
        if (typeof d.isExplorerCollapsed === 'boolean') applyExplorerCollapsed(d.isExplorerCollapsed);
        if (typeof d.isOutlineCollapsed === 'boolean') applyOutlineCollapsed(d.isOutlineCollapsed);
        if (typeof d.isSidebarVisible === 'boolean') applySidebarVisibility(d.isSidebarVisible);
        if (d.viewMode) applyViewMode(d.viewMode);

        for (const t of d.tabs || []) {
          const fp = t.filePath || t.path || '';
          const ft = String(t.fileType || (fp ? getClientFileType(fp) : 'json'));
          if (isMediaPreviewType(ft)) {
            state.tabs.push({
              id: t.id || generateTabId(),
              title: t.title || t.filename || getBasename(fp),
              filePath: fp,
              fileType: ft,
              readOnly: true,
              content: '',
              savedContent: '',
              dirty: false,
              mtime: t.mtime || 0,
              scrollTop: 0,
              cursorPos: 0,
              needsHydration: true,
              loadingPreview: false,
              imageZoom: Number(t.zoom) || 100,
              imageFit: true,
              csvEncoding: t.csvEncoding || 'auto',
              activeSheet: t.activeSheet || '',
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
              previewSubType: '',
            });
          } else {
            const isRO = Boolean(t.readOnly) || (Boolean(fp) && getClientFileType(fp) !== 'json');
            state.tabs.push({
              id: t.id || generateTabId(),
              title: t.title || 'sem-titulo.json',
              filePath: fp,
              fileType: ft,
              readOnly: isRO,
              content: t.content !== undefined ? String(t.content) : '',
              savedContent: (!isRO && t.dirty) ? String(t.savedContent || '') : String(t.content || ''),
              dirty: isRO ? false : Boolean(t.dirty),
              mtime: 0,
              scrollTop: t.scrollTop || 0,
              cursorPos: t.cursorPos || 0,
            });
          }
        }
        if (d.openedFolder) {
          state.openedFolder = d.openedFolder;
          await refreshExplorer(true);
        }
        const targetId = d.activeTabId && state.tabs.some((t) => t.id === d.activeTabId)
          ? d.activeTabId
          : (state.tabs[0] && state.tabs[0].id);
        if (targetId) activateTab(targetId);
      }
    } catch (err) {
      logPluginEvent('WARN', 'stract-json.session', `Erro ao restaurar sessão: ${err}`);
    }

    // Arquivo passado via CLI
    try {
      const initRes = await state.api.get_initial_file();
      if (initRes && initRes.success && initRes.path) {
        openLoadedFile(initRes);
      }
    } catch (_) {
      // ignora
    }

    if (state.tabs.length === 0) {
      createTab({ content: '' });
    }
  }

  function openLoadedFile(fileRes) {
    if (!fileRes || !fileRes.success) return;
    if (isMediaPreviewType(fileRes.fileType || getClientFileType(fileRes.filename || fileRes.path))) {
      openOrFocusPreviewFile(fileRes);
      return;
    }
    const existing = state.tabs.find((t) => t.filePath && t.filePath === fileRes.path);
    if (existing) {
      activateTab(existing.id);
      return;
    }
    const ft = fileRes.fileType || getClientFileType(fileRes.path || fileRes.filename);
    const isRO = fileRes.readOnly !== undefined ? Boolean(fileRes.readOnly) : (Boolean(fileRes.path) && ft !== 'json');
    createTab({
      title: fileRes.filename || getBasename(fileRes.path),
      filePath: fileRes.path,
      fileType: ft,
      readOnly: isRO,
      content: fileRes.content || '',
      savedContent: fileRes.content || '',
      dirty: false,
      mtime: fileRes.mtime || 0,
    });
  }

  // ─────────────────────── Explorador Lateral ───────────────────────

  async function openFolderDialog() {
    if (!state.api || !state.api.open_folder_dialog) return;
    const res = await state.api.open_folder_dialog(state.jsonOnly);
    if (!res || res.cancelled) return;
    if (!res.success) {
      showToast(res.error || 'Falha ao abrir pasta.', 'error');
      return;
    }
    state.openedFolder = res.path;
    state.folderName = res.name || getBasename(res.path);
    state.folderTree = res.tree || [];
    state.expandedDirs.add(res.path);
    applySidebarVisibility(true);
    applyExplorerCollapsed(false);
    renderExplorerTree();
    scheduleSessionSave();
  }

  async function refreshExplorer(silent = false) {
    if (!state.openedFolder || !state.api || !state.api.list_folder) return;
    const res = await state.api.list_folder(state.openedFolder, state.jsonOnly);
    if (!res || !res.success) {
      if (!silent) showToast((res && res.error) || 'Não foi possível atualizar a pasta.', 'error');
      return;
    }
    state.folderName = res.name || getBasename(res.path);
    state.folderTree = res.tree || [];
    renderExplorerTree();
  }

  function _filterTreeNodes(nodes, query) {
    if (!query) return nodes;
    const q = query.toLowerCase();
    const out = [];
    for (const node of nodes) {
      if (node.type === 'file') {
        if (node.name.toLowerCase().includes(q)) out.push(node);
      } else if (node.type === 'dir') {
        const filteredChildren = _filterTreeNodes(node.children || [], query);
        if (node.name.toLowerCase().includes(q) || filteredChildren.length > 0) {
          out.push({ ...node, children: filteredChildren });
        }
      }
    }
    return out;
  }

  function renderExplorerTree() {
    if (els.explorerFolderTitle) {
      els.explorerFolderTitle.textContent = state.openedFolder ? state.folderName : 'Explorador';
      els.explorerFolderTitle.title = state.openedFolder || 'Nenhuma pasta aberta';
    }
    if (!els.fileTreeList) return;
    els.fileTreeList.innerHTML = '';

    if (!state.openedFolder) {
      const empty = document.createElement('div');
      empty.className = 'tree-empty-hint';
      empty.innerHTML = '<span>Nenhuma pasta aberta.</span>';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-secondary btn-sm';
      btn.textContent = 'Abrir Pasta';
      btn.addEventListener('click', openFolderDialog);
      empty.appendChild(btn);
      els.fileTreeList.appendChild(empty);
      return;
    }

    const query = (els.explorerFilterInput && els.explorerFilterInput.value || '').trim();
    const nodes = _filterTreeNodes(state.folderTree, query);
    if (!nodes.length) {
      const empty = document.createElement('div');
      empty.className = 'tree-empty-hint';
      empty.textContent = query ? 'Nenhum arquivo corresponde ao filtro.' : 'Pasta vazia para o filtro atual.';
      els.fileTreeList.appendChild(empty);
      return;
    }

    const activeTab = getActiveTab();
    const activePath = activeTab ? activeTab.filePath : '';

    function build(items, depth) {
      for (const node of items) {
        const row = document.createElement('div');
        row.className = `tree-node-row${node.type === 'file' && node.path === activePath ? ' active-file' : ''}`;
        row.style.paddingLeft = `${8 + depth * 14}px`;
        row.setAttribute('role', 'treeitem');
        row.title = node.path;

        if (node.type === 'dir') {
          const isExpanded = Boolean(query) || state.expandedDirs.has(node.path);
          const chev = document.createElement('span');
          chev.className = 'tree-node-icon';
          chev.setAttribute('data-icon', isExpanded ? 'chevron-down' : 'chevron-right');
          row.appendChild(chev);

          const icon = document.createElement('span');
          icon.className = 'tree-node-icon';
          icon.setAttribute('data-icon', isExpanded ? 'folder-open' : 'folder');
          row.appendChild(icon);

          const name = document.createElement('span');
          name.className = 'tree-node-name';
          name.textContent = node.name;
          row.appendChild(name);

          row.addEventListener('click', () => {
            if (state.expandedDirs.has(node.path)) state.expandedDirs.delete(node.path);
            else state.expandedDirs.add(node.path);
            renderExplorerTree();
          });
          row.addEventListener('contextmenu', (e) => {
            e.preventDefault();
            e.stopPropagation();
            openExplorerContextMenu(e.clientX, e.clientY, node);
          });
          els.fileTreeList.appendChild(row);
          if (isExpanded && node.children && node.children.length) {
            build(node.children, depth + 1);
          }
        } else {
          const spacer = document.createElement('span');
          spacer.style.width = '14px';
          spacer.style.flexShrink = '0';
          row.appendChild(spacer);

          const icon = document.createElement('span');
          icon.className = 'tree-node-icon';
          icon.setAttribute('data-icon', getIconForFileType(node.file_type, node.name));
          row.appendChild(icon);

          const name = document.createElement('span');
          name.className = 'tree-node-name';
          name.textContent = node.name;
          row.appendChild(name);

          row.addEventListener('click', async () => {
            if (!state.api) return;
            if (isPreviewFilename(node.path || node.name) && typeof state.api.read_preview_file === 'function') {
              const res = await state.api.read_preview_file(node.path);
              if (res && res.success) await openOrFocusPreviewFile(res);
              else showToast((res && res.error) || 'Falha ao abrir pré-visualização.', 'error');
              return;
            }
            if (!state.api.read_file) return;
            const res = await state.api.read_file(node.path);
            if (res && res.success) openLoadedFile(res);
            else showToast((res && res.error) || 'Falha ao abrir arquivo.', 'error');
          });
          row.addEventListener('contextmenu', (e) => {
            e.preventDefault();
            e.stopPropagation();
            openExplorerContextMenu(e.clientX, e.clientY, node);
          });
          els.fileTreeList.appendChild(row);
        }
      }
    }

    build(nodes, 0);
    if (typeof window.renderIcons === 'function') window.renderIcons(els.fileTreeList);
  }

  function _collectAllDirs(nodes, acc) {
    for (const node of nodes || []) {
      if (node.type === 'dir') {
        acc.push(node.path);
        _collectAllDirs(node.children, acc);
      }
    }
  }

  function _isPathInside(childPath, parentPath) {
    const normChild = String(childPath).replace(/\\/g, '/').replace(/\/+$/, '');
    const normParent = String(parentPath).replace(/\\/g, '/').replace(/\/+$/, '');
    return normChild === normParent || normChild.startsWith(normParent + '/');
  }

  function _syncTabsAfterPathChange(oldPath, newPath, isDir, deleted = false) {
    const normOld = String(oldPath).replace(/\\/g, '/').replace(/\/+$/, '');
    const normNew = newPath ? String(newPath).replace(/\\/g, '/').replace(/\/+$/, '') : '';
    let changed = false;
    for (const tab of state.tabs) {
      if (!tab.filePath) continue;
      const normTab = tab.filePath.replace(/\\/g, '/');
      const hit = isDir ? _isPathInside(normTab, normOld) : normTab === normOld;
      if (!hit) continue;
      if (deleted) {
        tab.filePath = '';
        tab.dirty = true;
      } else {
        const suffix = isDir ? normTab.slice(normOld.length) : '';
        tab.filePath = (normNew + suffix).replace(/\//g, oldPath.includes('\\') ? '\\' : '/');
        tab.title = getBasename(tab.filePath);
      }
      changed = true;
    }
    if (changed) {
      renderTabs();
      updateWindowTitle();
      scheduleSessionSave();
    }
  }

  // Modais CRUD do Explorador
  let createModalState = { kind: 'file', parentDir: '' };

  function openCreateModal(kind, parentDir) {
    if (!state.openedFolder) {
      showToast('Abra uma pasta primeiro para criar arquivos ou pastas.', 'warn');
      return;
    }
    createModalState = { kind, parentDir: parentDir || state.openedFolder };
    els.modalCreateTitle.textContent = kind === 'dir' ? 'Nova pasta' : 'Novo arquivo';
    els.modalCreateLabel.textContent = kind === 'dir'
      ? 'Nome ou caminho relativo (ex.: logs/2026)'
      : 'Nome ou caminho relativo (ex.: logs/erro.json)';
    els.modalCreateParentHint.textContent = `Destino base: ${createModalState.parentDir}`;
    els.explorerCreateInput.value = '';
    els.modalExplorerCreate.classList.remove('hidden');
    setTimeout(() => els.explorerCreateInput.focus(), 20);
  }

  async function confirmCreateModal() {
    const rel = (els.explorerCreateInput.value || '').trim();
    if (!rel) return;
    if (!state.api) return;
    const fn = createModalState.kind === 'dir' ? state.api.create_directory : state.api.create_file;
    const res = createModalState.kind === 'dir'
      ? await fn(createModalState.parentDir, rel, state.openedFolder)
      : await fn(createModalState.parentDir, rel, state.openedFolder, '');
    if (!res || !res.success) {
      showToast((res && res.error) || 'Falha ao criar item.', 'error');
      return;
    }
    els.modalExplorerCreate.classList.add('hidden');
    (res.created_dirs || []).forEach((d) => state.expandedDirs.add(d));
    if (createModalState.kind === 'dir') {
      state.expandedDirs.add(res.path);
    }
    await refreshExplorer();
    if (createModalState.kind === 'file') {
      const readRes = await state.api.read_file(res.path);
      if (readRes && readRes.success) openLoadedFile(readRes);
    }
    showToast(`Criado: ${res.name}`, 'success');
  }

  let activeCrudNode = null;

  function openRenameModal(node) {
    if (!node) return;
    activeCrudNode = node;
    els.explorerRenameInput.value = node.name;
    els.modalExplorerRename.classList.remove('hidden');
    setTimeout(() => {
      els.explorerRenameInput.focus();
      els.explorerRenameInput.select();
    }, 20);
  }

  async function confirmRenameModal() {
    if (!activeCrudNode || !state.api) return;
    const newName = (els.explorerRenameInput.value || '').trim();
    if (!newName) return;
    const res = await state.api.rename_path(activeCrudNode.path, newName, state.openedFolder);
    if (!res || !res.success) {
      showToast((res && res.error) || 'Falha ao renomear.', 'error');
      return;
    }
    els.modalExplorerRename.classList.add('hidden');
    if (!res.unchanged) {
      _syncTabsAfterPathChange(res.old_path, res.new_path, res.is_dir, false);
      showToast(`Renomeado para '${res.name}'.`, 'success');
    }
    await refreshExplorer();
  }

  function openMoveModal(node) {
    if (!node) return;
    activeCrudNode = node;
    const dirs = [state.openedFolder];
    _collectAllDirs(state.folderTree, dirs);
    const parentOfNode = getParentDir(node.path);
    els.explorerMoveSelect.innerHTML = '';
    for (const dir of dirs) {
      if (node.type === 'dir' && _isPathInside(dir, node.path)) continue;
      const opt = document.createElement('option');
      opt.value = dir;
      opt.textContent = dir === state.openedFolder ? '/ (raiz)' : dir.replace(state.openedFolder, '').replace(/^[\\/]/, '');
      if (dir === parentOfNode) opt.selected = true;
      els.explorerMoveSelect.appendChild(opt);
    }
    els.modalExplorerMove.classList.remove('hidden');
  }

  async function confirmMoveModal() {
    if (!activeCrudNode || !state.api) return;
    const destDir = els.explorerMoveSelect.value;
    if (!destDir) return;
    const res = await state.api.move_path(activeCrudNode.path, destDir, state.openedFolder);
    if (!res || !res.success) {
      showToast((res && res.error) || 'Falha ao mover item.', 'error');
      return;
    }
    els.modalExplorerMove.classList.add('hidden');
    if (!res.unchanged) {
      _syncTabsAfterPathChange(res.old_path, res.new_path, res.is_dir, false);
      state.expandedDirs.add(destDir);
      showToast(`Movido '${res.name}'.`, 'success');
    }
    await refreshExplorer();
  }

  function openDeleteModal(node) {
    if (!node) return;
    activeCrudNode = node;
    els.modalDeleteText.textContent = node.type === 'dir'
      ? `Excluir a pasta "${node.name}" e todo o seu conteúdo?`
      : `Excluir o arquivo "${node.name}" permanentemente?`;
    els.modalExplorerDelete.classList.remove('hidden');
  }

  async function confirmDeleteModal() {
    if (!activeCrudNode || !state.api) return;
    const res = await state.api.delete_path(activeCrudNode.path, state.openedFolder);
    if (!res || !res.success) {
      showToast((res && res.error) || 'Falha ao excluir.', 'error');
      return;
    }
    els.modalExplorerDelete.classList.add('hidden');
    _syncTabsAfterPathChange(res.path, '', res.is_dir, true);
    await refreshExplorer();
    showToast(`Excluído: ${activeCrudNode.name}`, 'success');
  }

  // ─────────────────────── Menus de Contexto ───────────────────────

  function hideAllContextMenus() {
    if (els.tabContextMenu) els.tabContextMenu.classList.add('hidden');
    if (els.explorerContextMenu) els.explorerContextMenu.classList.add('hidden');
  }

  function _positionMenu(menu, x, y) {
    menu.classList.remove('hidden');
    const rect = menu.getBoundingClientRect();
    const maxX = Math.max(8, window.innerWidth - rect.width - 8);
    const maxY = Math.max(8, window.innerHeight - rect.height - 8);
    menu.style.left = `${Math.min(x, maxX)}px`;
    menu.style.top = `${Math.min(y, maxY)}px`;
  }

  function openTabContextMenu(x, y, tabId) {
    hideAllContextMenus();
    state.contextTabId = tabId;
    _positionMenu(els.tabContextMenu, x, y);
  }

  function openExplorerContextMenu(x, y, node) {
    hideAllContextMenus();
    state.contextExplorerNode = node || null;
    if (els.explorerCtxManageSection) {
      els.explorerCtxManageSection.classList.toggle('hidden', !node);
    }
    _positionMenu(els.explorerContextMenu, x, y);
  }

  // ─────────────────────── Editor: Gutter, Validação & Formatação ───────────────────────

  function updateGutterAndStats() {
    const text = getEditorText();
    const lineCount = text.length === 0 ? 1 : text.split('\n').length;
    const cursor = state.cmEditor ? state.cmEditor.getCursorStatus() : { line: 1, column: 1 };
    if (els.statCursor) els.statCursor.textContent = `Ln ${cursor.line}, Col ${cursor.column}`;
    if (els.statLines) els.statLines.textContent = `${lineCount} ${lineCount === 1 ? 'linha' : 'linhas'}`;
    if (els.statChars) els.statChars.textContent = `${text.length} chars`;
  }

  function applyValidationUI(res) {
    state.lastValidation = res;
    if (!els.statJsonStatus || !els.jsonErrorBanner) return;

    if (res.empty) {
      els.statJsonStatus.textContent = 'Vazio';
      els.statJsonStatus.className = 'status-pill status-neutral';
      els.jsonErrorBanner.classList.add('hidden');
      state.activeError = null;
      return;
    }

    if (res.valid) {
      els.statJsonStatus.textContent = 'JSON válido';
      els.statJsonStatus.className = 'status-pill status-valid';
      els.jsonErrorBanner.classList.add('hidden');
      state.activeError = null;
      return;
    }

    const line = res.line || 1;
    const col = res.column || 1;
    state.activeError = { line, column: col, pos: res.pos };
    els.statJsonStatus.textContent = `Erro Ln ${line}, Col ${col}`;
    els.statJsonStatus.className = 'status-pill status-error';
    els.jsonErrorTitle.textContent = `Ln ${line}, Col ${col} — ${res.error || 'JSON inválido'}`;
    els.jsonErrorSnippet.textContent = res.snippet || '';
    els.jsonErrorBanner.classList.remove('hidden');
  }

  function scheduleValidation() {
    clearTimeout(state.validateTimer);
    state.validateTimer = setTimeout(async () => {
      const raw = getEditorText();
      if (!raw.trim()) {
        applyValidationUI({ valid: false, empty: true });
        return;
      }
      if (state.api && typeof state.api.validate_json === 'function') {
        try {
          const res = await state.api.validate_json(raw);
          applyValidationUI(res);
          return;
        } catch (_) {
          // fallback local
        }
      }
      try {
        JSON.parse(raw);
        applyValidationUI({ valid: true, empty: false });
      } catch (err) {
        applyValidationUI({ valid: false, empty: false, line: 1, column: 1, error: err.message, snippet: '' });
      }
    }, 180);
  }

  function jumpToError(errInfo) {
    const info = errInfo || state.activeError;
    if (!info || !state.cmEditor) return;
    if (state.viewMode === 'reader') applyViewMode('split');
    state.cmEditor.scrollToLineCol(info.line, info.column);
    updateGutterAndStats();
  }

  async function runFormat(indent) {
    const activeTab = getActiveTab();
    if (isReadOnlyTab(activeTab)) {
      showToast('Formatação disponível apenas para arquivos .json editáveis.', 'info');
      return;
    }
    const raw = getEditorText();
    if (!raw.trim()) return;
    let res = null;
    if (state.api && typeof state.api.format_json === 'function') {
      res = await state.api.format_json(raw, indent);
    } else {
      try {
        res = { success: true, text: JSON.stringify(JSON.parse(raw), null, indent) };
      } catch (err) {
        res = { success: false, error: err.message, line: 1, column: 1 };
      }
    }
    if (res && res.success) {
      replaceEditorContent(res.text);
      showToast(`Formatado (${indent} espaços).`, 'success');
    } else if (res) {
      applyValidationUI({ valid: false, empty: false, line: res.line || 1, column: res.column || 1, snippet: res.snippet || '', error: res.error });
      showToast(res.error || 'JSON inválido para formatar.', 'error');
    }
  }

  async function runMinify() {
    const activeTab = getActiveTab();
    if (isReadOnlyTab(activeTab)) {
      showToast('Minificação disponível apenas para arquivos .json editáveis.', 'info');
      return;
    }
    const raw = getEditorText();
    if (!raw.trim()) return;
    let res = null;
    if (state.api && typeof state.api.minify_json === 'function') {
      res = await state.api.minify_json(raw);
    } else {
      try {
        res = { success: true, text: JSON.stringify(JSON.parse(raw)) };
      } catch (err) {
        res = { success: false, error: err.message, line: 1, column: 1 };
      }
    }
    if (res && res.success) {
      replaceEditorContent(res.text);
      showToast('JSON minificado.', 'success');
    } else if (res) {
      applyValidationUI({ valid: false, empty: false, line: res.line || 1, column: res.column || 1, snippet: res.snippet || '', error: res.error });
      showToast(res.error || 'JSON inválido para minificar.', 'error');
    }
  }

  function replaceEditorContent(newText) {
    const tab = getActiveTab();
    if (!tab || !state.cmEditor) return;
    setEditorText(newText, { silent: true });
    tab.content = newText;
    tab.dirty = tab.content !== tab.savedContent;
    updateGutterAndStats();
    scheduleValidation();
    scheduleReaderRender(true);
    renderTabs();
    updateWindowTitle();
    scheduleSessionSave();
  }

  async function extractToNewTab() {
    const raw = getEditorText();
    const field = (els.readerFieldFilter && els.readerFieldFilter.value || '').trim();
    if (!raw.trim()) {
      showToast('Cole algum conteúdo antes de extrair.', 'warn');
      return;
    }
    let items = [];
    if (state.api && typeof state.api.extract_json === 'function') {
      try {
        const res = await state.api.extract_json(raw, field);
        if (res && res.success && Array.isArray(res.items)) items = res.items;
      } catch (_) {
        // fallback client
      }
    }
    if (!items.length) {
      const local = extractJsonClient(raw, field);
      if (local.success) items = local.items;
    }
    if (!items.length) {
      showToast('Nenhum JSON válido encontrado para extrair.', 'warn');
      return;
    }
    let newContent = '';
    if (field) {
      newContent = items.join('\n\n');
    } else if (items.length === 1) {
      newContent = items[0];
    } else {
      const parsed = items.map((s) => {
        try { return JSON.parse(s); } catch (_) { return s; }
      });
      newContent = JSON.stringify(parsed, null, 2);
    }
    const tabTitle = field ? `extraido-${field}.txt` : `extraido-${state.tabCounter++}.json`;
    createTab({ title: tabTitle, content: newContent, savedContent: '', dirty: true });
    showToast(`${items.length} ${items.length === 1 ? 'item extraído' : 'itens extraídos'} em nova aba.`, 'success');
  }

  // ─────────────────────── Leitor Inteligente Kibana ───────────────────────

  function scheduleReaderRender(immediate = false) {
    clearTimeout(state.readerRenderTimer);
    if (immediate) {
      renderReader();
      return;
    }
    state.readerRenderTimer = setTimeout(renderReader, 140);
  }

  function renderKibanaMetaBar(parsedList) {
    if (!els.kibanaMetaBar) return;
    els.kibanaMetaBar.innerHTML = '';
    const badges = [];
    const seen = new Set();
    for (const obj of parsedList || []) {
      for (const b of detectKibanaMetadata(obj)) {
        if (!seen.has(b.label)) {
          seen.add(b.label);
          badges.push(b);
        }
      }
    }
    if (!badges.length) {
      els.kibanaMetaBar.classList.add('hidden');
      return;
    }
    for (const b of badges) {
      const el = document.createElement('button');
      el.type = 'button';
      el.className = `kibana-badge${b.kind !== 'default' ? ' level-' + b.kind : ''}`;
      el.title = `Clique para copiar ${b.label}: ${b.fullValue}`;
      const kSpan = document.createElement('span');
      kSpan.className = 'kibana-badge-key';
      kSpan.textContent = `${b.label}:`;
      const vSpan = document.createElement('span');
      vSpan.textContent = b.value;
      el.appendChild(kSpan);
      el.appendChild(vSpan);
      el.addEventListener('click', () => copyTextSafe(b.fullValue, `${b.label} copiado!`));
      els.kibanaMetaBar.appendChild(el);
    }
    els.kibanaMetaBar.classList.remove('hidden');
  }

  function makeMiniBtn(label, title, onClick) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'mini-action-btn';
    btn.textContent = label;
    btn.title = title;
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      onClick();
    });
    return btn;
  }

  function buildJsonNode(key, value, pathStr, depth, isLast) {
    const container = document.createElement('div');
    container.className = 'json-node';
    if (pathStr) container.setAttribute('data-json-path', pathStr);
    const isObj = value !== null && typeof value === 'object';

    const line = document.createElement('div');
    line.className = 'json-line';

    if (isObj) {
      const isArr = Array.isArray(value);
      const entries = isArr ? value : Object.entries(value);
      const count = entries.length;
      const isCollapsed = state.collapsedPaths.has(pathStr);

      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'json-toggle';
      toggle.textContent = isCollapsed ? '▸' : '▾';
      toggle.title = isCollapsed ? 'Expandir' : 'Recolher';
      toggle.addEventListener('click', () => {
        if (state.collapsedPaths.has(pathStr)) state.collapsedPaths.delete(pathStr);
        else state.collapsedPaths.add(pathStr);
        renderReader();
      });
      line.appendChild(toggle);

      if (key !== null) {
        const keyEl = document.createElement('span');
        keyEl.className = 'json-key';
        keyEl.textContent = `${JSON.stringify(key)}`;
        line.appendChild(keyEl);
        const colon = document.createElement('span');
        colon.className = 'json-punct';
        colon.textContent = ': ';
        line.appendChild(colon);
      }

      const bracketCls = `bracket-depth-${depth % 6}`;
      const openP = document.createElement('span');
      openP.className = `json-punct ${bracketCls}`;
      openP.textContent = isArr ? '[' : '{';
      line.appendChild(openP);

      if (isCollapsed || count === 0) {
        const summary = document.createElement('span');
        summary.className = 'json-summary';
        summary.textContent = count === 0 ? '' : `${count} ${count === 1 ? 'item' : 'itens'}`;
        if (count > 0) line.appendChild(summary);
        const closeP = document.createElement('span');
        closeP.className = `json-punct ${bracketCls}`;
        closeP.textContent = isArr ? ']' : '}';
        line.appendChild(closeP);
        if (!isLast) {
          const comma = document.createElement('span');
          comma.className = 'json-punct';
          comma.textContent = ',';
          line.appendChild(comma);
        }
      }

      const actions = document.createElement('span');
      actions.className = 'json-node-actions';
      actions.appendChild(makeMiniBtn('Copiar JSON', 'Copiar este objeto formatado', () => copyTextSafe(JSON.stringify(value, null, 2), 'Bloco JSON copiado!')));
      if (pathStr) {
        actions.appendChild(makeMiniBtn('Caminho', `Copiar caminho: ${pathStr}`, () => copyTextSafe(pathStr, 'Caminho copiado!')));
      }
      line.appendChild(actions);
      container.appendChild(line);

      if (!isCollapsed && count > 0) {
        const childrenWrap = document.createElement('div');
        childrenWrap.className = 'json-children';
        if (isArr) {
          entries.forEach((item, idx) => {
            const childPath = pathStr ? `${pathStr}[${idx}]` : `[${idx}]`;
            childrenWrap.appendChild(buildJsonNode(null, item, childPath, depth + 1, idx === count - 1));
          });
        } else {
          entries.forEach(([k, v], idx) => {
            const childPath = pathStr ? `${pathStr}.${k}` : k;
            childrenWrap.appendChild(buildJsonNode(k, v, childPath, depth + 1, idx === count - 1));
          });
        }
        container.appendChild(childrenWrap);

        const closeLine = document.createElement('div');
        closeLine.className = 'json-line';
        const sp = document.createElement('span');
        sp.className = 'json-toggle-spacer';
        closeLine.appendChild(sp);
        const closeP = document.createElement('span');
        closeP.className = `json-punct ${bracketCls}`;
        closeP.textContent = isArr ? ']' : '}';
        closeLine.appendChild(closeP);
        if (!isLast) {
          const comma = document.createElement('span');
          comma.className = 'json-punct';
          comma.textContent = ',';
          closeLine.appendChild(comma);
        }
        container.appendChild(closeLine);
      }
      return container;
    }

    // Valor primitivo
    const spacer = document.createElement('span');
    spacer.className = 'json-toggle-spacer';
    line.appendChild(spacer);

    if (key !== null) {
      const keyEl = document.createElement('span');
      keyEl.className = 'json-key';
      keyEl.textContent = `${JSON.stringify(key)}`;
      line.appendChild(keyEl);
      const colon = document.createElement('span');
      colon.className = 'json-punct';
      colon.textContent = ': ';
      line.appendChild(colon);
    }

    const valEl = document.createElement('span');
    let nestedObj = null;
    let isEscaped = false;
    let expandedText = '';

    if (typeof value === 'string') {
      valEl.className = 'json-string';
      if (depth < MAX_NESTED_DEPTH) {
        nestedObj = tryParseNestedJson(value);
      }
      isEscaped = !nestedObj && shouldExpandStringValue(value);
      if (isEscaped) {
        expandedText = unescapeDisplayString(value);
        const firstLine = expandedText.split('\n')[0] || '';
        const preview = firstLine.length > 72 ? firstLine.slice(0, 69) + '...' : firstLine;
        const lineTotal = expandedText.split('\n').length;
        valEl.className = 'json-preview-muted';
        valEl.textContent = lineTotal > 1 ? `"${preview}" (${lineTotal} linhas)` : `"${preview}"`;
      } else if (nestedObj) {
        const isArrNested = Array.isArray(nestedObj);
        const countNested = isArrNested ? nestedObj.length : Object.keys(nestedObj).length;
        valEl.className = 'json-preview-muted';
        valEl.textContent = isArrNested ? `"[ ${countNested} itens ]"` : `"{ ${countNested} chaves }"`;
      } else {
        valEl.textContent = value.length > 220 ? JSON.stringify(value.slice(0, 217) + '...') : JSON.stringify(value);
      }
    } else if (typeof value === 'number') {
      valEl.className = 'json-number';
      valEl.textContent = String(value);
    } else if (typeof value === 'boolean') {
      valEl.className = 'json-boolean';
      valEl.textContent = String(value);
    } else {
      valEl.className = 'json-null';
      valEl.textContent = 'null';
    }
    line.appendChild(valEl);

    if (!isLast) {
      const comma = document.createElement('span');
      comma.className = 'json-punct';
      comma.textContent = ',';
      line.appendChild(comma);
    }

    const actions = document.createElement('span');
    actions.className = 'json-node-actions';
    actions.appendChild(makeMiniBtn('Copiar', 'Copiar valor bruto', () => copyTextSafe(typeof value === 'string' ? value : String(value), 'Valor copiado!')));
    if (pathStr) {
      actions.appendChild(makeMiniBtn('Caminho', `Copiar caminho: ${pathStr}`, () => copyTextSafe(pathStr, 'Caminho copiado!')));
    }
    line.appendChild(actions);
    container.appendChild(line);

    // Expansão automática de JSON stringificado aninhado
    if (nestedObj !== null) {
      const block = document.createElement('div');
      block.className = 'json-expanded-block is-nested-json';
      const header = document.createElement('div');
      header.className = 'json-block-header';
      const tag = document.createElement('span');
      tag.className = 'json-block-tag';
      tag.textContent = 'JSON stringificado detectado';
      header.appendChild(tag);
      const bActions = document.createElement('span');
      bActions.className = 'json-node-actions';
      bActions.appendChild(makeMiniBtn('Copiar Expandido', 'Copiar JSON formatado', () => copyTextSafe(JSON.stringify(nestedObj, null, 2), 'JSON expandido copiado!')));
      bActions.appendChild(makeMiniBtn('Copiar Bruto', 'Copiar string original', () => copyTextSafe(value, 'String bruta copiada!')));
      header.appendChild(bActions);
      block.appendChild(header);

      const treeWrap = document.createElement('div');
      treeWrap.className = 'json-block-tree';
      treeWrap.appendChild(buildJsonNode(null, nestedObj, `${pathStr || '$'}__nested`, depth + 1, true));
      block.appendChild(treeWrap);
      container.appendChild(block);
    } else if (isEscaped) {
      // Expansão automática de string escapada (\n, \t, \", \\)
      const block = document.createElement('div');
      block.className = 'json-expanded-block';
      const header = document.createElement('div');
      header.className = 'json-block-header';
      const tag = document.createElement('span');
      tag.className = 'json-block-tag';
      tag.textContent = 'String expandida';
      header.appendChild(tag);
      const bActions = document.createElement('span');
      bActions.className = 'json-node-actions';
      bActions.appendChild(makeMiniBtn('Copiar Expandido', 'Copiar texto com quebras reais', () => copyTextSafe(expandedText, 'Texto expandido copiado!')));
      bActions.appendChild(makeMiniBtn('Copiar Bruto', 'Copiar string com escapes originais', () => copyTextSafe(value, 'String bruta copiada!')));
      header.appendChild(bActions);
      block.appendChild(header);

      const pre = document.createElement('pre');
      pre.className = 'json-block-pre';
      pre.textContent = expandedText;
      block.appendChild(pre);
      container.appendChild(block);
    }

    return container;
  }

  function renderOutline() {
    if (!els.outlineList) return;
    const activeTab = getActiveTab();
    if (isMediaPreviewTab(activeTab)) {
      state.outlineEntries = [];
      if (els.outlineCountBadge) els.outlineCountBadge.textContent = '0';
      els.outlineList.innerHTML = '';
      const info = document.createElement('div');
      info.className = 'outline-empty';
      info.textContent = 'Pré-visualização somente leitura (sem estrutura JSON).';
      els.outlineList.appendChild(info);
      return;
    }
    const raw = getEditorText();
    const entries = buildOutlineEntries(raw, state.lastReaderResult);
    state.outlineEntries = entries;

    const filterQ = (els.outlineFilterInput && els.outlineFilterInput.value || '').trim().toLowerCase();
    const filtered = filterQ
      ? entries.filter((e) => e.label.toLowerCase().includes(filterQ) || e.path.toLowerCase().includes(filterQ) || (e.summary || '').toLowerCase().includes(filterQ))
      : entries;

    if (els.outlineCountBadge) {
      els.outlineCountBadge.textContent = String(entries.length);
    }

    els.outlineList.innerHTML = '';
    if (!raw.trim()) {
      const empty = document.createElement('div');
      empty.className = 'outline-empty';
      empty.textContent = 'Cole um JSON ou log para navegar.';
      els.outlineList.appendChild(empty);
      return;
    }

    if (!entries.length) {
      const empty = document.createElement('div');
      empty.className = 'outline-empty';
      if (state.activeError) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'mini-action-btn';
        btn.textContent = `Ir ao erro Ln ${state.activeError.line}, Col ${state.activeError.column}`;
        btn.addEventListener('click', () => jumpToError());
        empty.appendChild(btn);
      } else {
        empty.textContent = 'Sem entradas estruturadas.';
      }
      els.outlineList.appendChild(empty);
      return;
    }

    if (!filtered.length) {
      const empty = document.createElement('div');
      empty.className = 'outline-empty';
      empty.textContent = 'Nenhuma chave corresponde ao filtro.';
      els.outlineList.appendChild(empty);
      return;
    }

    for (const entry of filtered) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `outline-item${entry.id === state.activeOutlineId ? ' active' : ''}`;
      btn.style.paddingLeft = `${8 + entry.depth * 12}px`;
      btn.title = `${entry.path} (Ln ${entry.line}, Col ${entry.column})`;

      const badge = document.createElement('span');
      badge.className = `outline-kind-badge kind-${entry.kind}`;
      badge.textContent = entry.kind === 'object' ? '{}' : entry.kind === 'array' ? '[]' : entry.kind === 'kibana-log' ? 'LOG' : entry.kind.slice(0, 3).toUpperCase();
      btn.appendChild(badge);

      const label = document.createElement('span');
      label.className = 'outline-item-label';
      label.textContent = entry.label;
      btn.appendChild(label);

      if (entry.kibanaLevel) {
        const pill = document.createElement('span');
        pill.className = `outline-level-pill${entry.kibanaLevel.kind !== 'default' ? ' level-' + entry.kibanaLevel.kind : ''}`;
        pill.textContent = entry.kibanaLevel.text;
        btn.appendChild(pill);
      }

      if (entry.hasNestedJson) {
        const dot = document.createElement('span');
        dot.className = 'outline-nested-dot';
        dot.title = 'Contém JSON stringificado aninhado';
        btn.appendChild(dot);
      }

      if (entry.summary) {
        const sum = document.createElement('span');
        sum.className = 'outline-item-summary';
        sum.textContent = entry.summary;
        btn.appendChild(sum);
      }

      btn.addEventListener('click', () => navigateToOutlineEntry(entry));
      els.outlineList.appendChild(btn);
    }
  }

  function _expandAncestorsForPath(pathStr) {
    if (!pathStr) return false;
    let changed = false;
    for (const collapsed of Array.from(state.collapsedPaths)) {
      if (pathStr === collapsed || pathStr.startsWith(collapsed + '.') || pathStr.startsWith(collapsed + '[') || pathStr.startsWith(collapsed + '__')) {
        state.collapsedPaths.delete(collapsed);
        changed = true;
      }
    }
    return changed;
  }

  function navigateToOutlineEntry(entry) {
    if (!entry) return;
    state.activeOutlineId = entry.id;
    renderOutline();

    if (state.viewMode !== 'reader' && state.cmEditor) {
      state.cmEditor.scrollToLineCol(entry.line, entry.column);
    }

    if (state.viewMode !== 'editor' && els.readerContent) {
      const expanded = _expandAncestorsForPath(entry.path);
      if (expanded) renderReader();
      requestAnimationFrame(() => {
        const escapedPath = entry.path.replace(/"/g, '\\"');
        const target = els.readerContent.querySelector(`[data-json-path="${escapedPath}"]`);
        if (target) {
          target.scrollIntoView({ behavior: 'smooth', block: 'center' });
          target.classList.remove('json-flash-highlight');
          void target.offsetWidth;
          target.classList.add('json-flash-highlight');
        }
      });
    }
  }

  function renderReader() {
    if (!els.readerContent || !els.readerModeBadge) return;
    const raw = getEditorText();
    const field = (els.readerFieldFilter && els.readerFieldFilter.value || '').trim();

    if (!raw.trim()) {
      state.lastReaderResult = { success: false, mode: 'empty', items: [] };
      els.readerModeBadge.textContent = 'Aguardando';
      els.readerModeBadge.className = 'reader-mode-badge';
      renderKibanaMetaBar([]);
      els.readerContent.innerHTML = `
        <div class="reader-empty">
          <span class="reader-empty-icon" data-icon="code"></span>
          <p>Cole um JSON, log misto do Kibana ou string escapada no Editor.</p>
          <p class="reader-empty-sub">Strings com <code>\\n</code>, <code>\\t</code>, <code>\\"</code>, <code>\\uXXXX</code> e JSONs stringificados aninhados serão expandidos automaticamente sem alterar o bruto.</p>
        </div>`;
      if (typeof window.renderIcons === 'function') window.renderIcons(els.readerContent);
      renderOutline();
      return;
    }

    const res = extractJsonClient(raw, field);
    state.lastReaderResult = res;
    els.readerContent.innerHTML = '';

    if (res.mode === 'valid') {
      els.readerModeBadge.textContent = field ? `Campo "${field}" (${res.count})` : 'JSON válido';
      els.readerModeBadge.className = 'reader-mode-badge badge-valid';
      renderKibanaMetaBar(res.parsed);
    } else if (res.mode === 'mixed') {
      els.readerModeBadge.textContent = field ? `Log misto · ${res.count} valor(es)` : `Log misto · ${res.parsed.length} JSON(s)`;
      els.readerModeBadge.className = 'reader-mode-badge badge-mixed';
      renderKibanaMetaBar(res.parsed);
    } else if (res.mode === 'escaped') {
      els.readerModeBadge.textContent = 'String escapada';
      els.readerModeBadge.className = 'reader-mode-badge badge-escaped';
      renderKibanaMetaBar([]);
    } else {
      els.readerModeBadge.textContent = 'JSON inválido';
      els.readerModeBadge.className = 'reader-mode-badge';
      renderKibanaMetaBar([]);
      const empty = document.createElement('div');
      empty.className = 'reader-empty';
      empty.innerHTML = '<span class="reader-empty-icon" data-icon="alert-circle"></span><p>Nenhum JSON válido detectado no texto atual.</p><p class="reader-empty-sub">Verifique o banner de erro no Editor ou cole uma linha contendo JSON/escapes.</p>';
      els.readerContent.appendChild(empty);
      if (typeof window.renderIcons === 'function') window.renderIcons(els.readerContent);
      renderOutline();
      return;
    }

    if (res.mode === 'escaped') {
      const card = document.createElement('div');
      card.className = 'extracted-card';
      const header = document.createElement('div');
      header.className = 'extracted-card-header';
      header.innerHTML = '<span>Visualização expandida (string isolada)</span>';
      const act = document.createElement('div');
      act.style.display = 'flex';
      act.style.gap = '4px';
      act.appendChild(makeMiniBtn('Copiar Expandido', 'Copiar texto legível', () => copyTextSafe(res.items[0], 'Texto expandido copiado!')));
      act.appendChild(makeMiniBtn('Copiar Bruto', 'Copiar original', () => copyTextSafe(raw, 'Texto bruto copiado!')));
      header.appendChild(act);
      card.appendChild(header);
      const pre = document.createElement('pre');
      pre.className = 'json-block-pre';
      pre.textContent = res.items[0];
      card.appendChild(pre);
      els.readerContent.appendChild(card);
      renderOutline();
      return;
    }

    if (field) {
      if (!res.items.length) {
        const empty = document.createElement('div');
        empty.className = 'reader-empty';
        empty.textContent = `Nenhuma ocorrência encontrada para o campo "${field}".`;
        els.readerContent.appendChild(empty);
        renderOutline();
        return;
      }
      res.items.forEach((itemStr, idx) => {
        const card = document.createElement('div');
        card.className = 'extracted-card';
        const header = document.createElement('div');
        header.className = 'extracted-card-header';
        const title = document.createElement('span');
        title.textContent = `${field} #${idx + 1}`;
        header.appendChild(title);
        const act = document.createElement('div');
        act.style.display = 'flex';
        act.style.gap = '4px';
        const nested = tryParseNestedJson(itemStr);
        if (nested) {
          act.appendChild(makeMiniBtn('Copiar JSON', 'Copiar JSON formatado', () => copyTextSafe(JSON.stringify(nested, null, 2), 'Copiado!')));
        } else if (shouldExpandStringValue(itemStr)) {
          act.appendChild(makeMiniBtn('Copiar Expandido', 'Copiar texto expandido', () => copyTextSafe(unescapeDisplayString(itemStr), 'Expandido copiado!')));
        }
        act.appendChild(makeMiniBtn('Copiar Bruto', 'Copiar valor bruto', () => copyTextSafe(itemStr, 'Valor copiado!')));
        header.appendChild(act);
        card.appendChild(header);

        const body = document.createElement('div');
        body.className = 'extracted-card-body';
        if (nested) {
          body.appendChild(buildJsonNode(null, nested, `${field}_${idx}`, 0, true));
        } else if (shouldExpandStringValue(itemStr)) {
          const pre = document.createElement('pre');
          pre.className = 'json-block-pre';
          pre.textContent = unescapeDisplayString(itemStr);
          body.appendChild(pre);
        } else {
          const val = document.createElement('div');
          val.className = 'extracted-primitive';
          val.textContent = itemStr;
          body.appendChild(val);
        }
        card.appendChild(body);
        els.readerContent.appendChild(card);
      });
      return;
    }

    if (res.mode === 'valid' && res.parsed.length === 1) {
      const tree = document.createElement('div');
      tree.className = 'json-tree';
      tree.appendChild(buildJsonNode(null, res.parsed[0], '$', 0, true));
      els.readerContent.appendChild(tree);
    } else {
      res.parsed.forEach((obj, idx) => {
        const card = document.createElement('div');
        card.className = 'extracted-card';
        const header = document.createElement('div');
        header.className = 'extracted-card-header';
        header.innerHTML = `<span>JSON #${idx + 1}</span>`;
        header.appendChild(makeMiniBtn('Copiar', 'Copiar este JSON', () => copyTextSafe(JSON.stringify(obj, null, 2), `JSON #${idx + 1} copiado!`)));
        card.appendChild(header);
        const body = document.createElement('div');
        body.className = 'extracted-card-body';
        const tree = document.createElement('div');
        tree.className = 'json-tree';
        tree.appendChild(buildJsonNode(null, obj, `$${idx}`, 0, true));
        body.appendChild(tree);
        card.appendChild(body);
        els.readerContent.appendChild(card);
      });
    }
    renderOutline();
  }

  function collapseAllNodes() {
    state.collapsedPaths.clear();
    const res = state.lastReaderResult;
    if (!res || !res.parsed) return;
    function walk(node, pathStr, depth) {
      if (node === null || typeof node !== 'object') return;
      if (depth >= 1) state.collapsedPaths.add(pathStr);
      if (Array.isArray(node)) {
        node.forEach((item, idx) => walk(item, `${pathStr}[${idx}]`, depth + 1));
      } else {
        Object.entries(node).forEach(([k, v]) => walk(v, `${pathStr}.${k}`, depth + 1));
      }
    }
    if (res.mode === 'valid' && res.parsed.length === 1) walk(res.parsed[0], '$', 0);
    else res.parsed.forEach((obj, idx) => walk(obj, `$${idx}`, 0));
    renderReader();
  }

  // ─────────────────────── Splitters ───────────────────────

  function initSplitters() {
    if (els.sidebarSplitter) {
      els.sidebarSplitter.addEventListener('mousedown', (e) => {
        e.preventDefault();
        els.sidebarSplitter.classList.add('dragging');
        const startX = e.clientX;
        const startW = els.fileExplorerPane.getBoundingClientRect().width;
        const onMove = (ev) => {
          const w = Math.max(160, Math.min(480, startW + (ev.clientX - startX)));
          state.sidebarWidth = w;
          els.fileExplorerPane.style.width = `${w}px`;
        };
        const onUp = () => {
          els.sidebarSplitter.classList.remove('dragging');
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          scheduleSessionSave();
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }

    if (els.paneSplitter) {
      els.paneSplitter.addEventListener('mousedown', (e) => {
        e.preventDefault();
        els.paneSplitter.classList.add('dragging');
        const contentRect = els.editorPane.parentElement.getBoundingClientRect();
        const onMove = (ev) => {
          const pct = ((ev.clientX - contentRect.left) / contentRect.width) * 100;
          const clamped = Math.max(20, Math.min(80, pct));
          state.editorSplitPercent = clamped;
          els.editorPane.style.width = `${clamped}%`;
        };
        const onUp = () => {
          els.paneSplitter.classList.remove('dragging');
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          scheduleSessionSave();
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }
  }

  // ─────────────────────── Eventos & Atalhos ───────────────────────

  function bindEvents() {
    els.btnToggleSidebar.addEventListener('click', () => applySidebarVisibility(!state.isSidebarVisible));
    els.btnCloseExplorer.addEventListener('click', () => applySidebarVisibility(false));
    els.btnToggleExplorer.addEventListener('click', () => applyExplorerCollapsed(!state.isExplorerCollapsed));
    els.btnNewFile.addEventListener('click', () => createTab({ content: '' }));
    els.btnNewTab.addEventListener('click', () => createTab({ content: '' }));

    els.btnOpenFile.addEventListener('click', async () => {
      if (!state.api || !state.api.open_file_dialog) return;
      const res = await state.api.open_file_dialog();
      if (!res || res.cancelled) return;
      if (!res.success) {
        showToast(res.error || 'Erro ao abrir arquivo.', 'error');
        return;
      }
      for (const f of res.files || []) openLoadedFile(f);
    });

    els.btnOpenFolder.addEventListener('click', openFolderDialog);
    els.btnSaveFile.addEventListener('click', () => saveTab(getActiveTab(), false));
    els.btnFormat2.addEventListener('click', () => runFormat(2));
    els.btnFormat4.addEventListener('click', () => runFormat(4));
    els.btnMinify.addEventListener('click', runMinify);
    els.btnExtractToTab.addEventListener('click', extractToNewTab);
    els.btnExtractReaderToTab.addEventListener('click', extractToNewTab);

    els.btnModeSplit.addEventListener('click', () => applyViewMode('split'));
    els.btnModeReader.addEventListener('click', () => applyViewMode('reader'));
    els.btnModeEditor.addEventListener('click', () => applyViewMode('editor'));
    els.btnToggleAppTheme.addEventListener('click', () => applyAppTheme(state.appTheme === 'light' ? 'dark' : 'light'));

    els.btnNewExplorerFile.addEventListener('click', () => openCreateModal('file', state.openedFolder));
    els.btnNewExplorerDir.addEventListener('click', () => openCreateModal('dir', state.openedFolder));
    els.btnToggleJsonOnly.addEventListener('click', async () => {
      state.jsonOnly = !state.jsonOnly;
      state.jsonOnlyUserSet = true;
      syncJsonOnlyButtonUi();
      if (state.openedFolder) await refreshExplorer();
      scheduleSessionSave();
    });
    if (els.btnZoomOut) {
      els.btnZoomOut.addEventListener('click', () => adjustZoom(-1));
    }
    if (els.btnZoomReset) {
      els.btnZoomReset.addEventListener('click', () => resetZoom());
    }
    if (els.btnZoomIn) {
      els.btnZoomIn.addEventListener('click', () => adjustZoom(1));
    }
    if (els.btnMediaZoomOut) {
      els.btnMediaZoomOut.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'image') return;
        t.imageFit = false;
        t.imageZoom = Math.max(20, (Number(t.imageZoom) || 100) - 20);
        applyMediaImageZoomUi(t);
      });
    }
    if (els.btnMediaZoomIn) {
      els.btnMediaZoomIn.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'image') return;
        t.imageFit = false;
        t.imageZoom = Math.min(400, (Number(t.imageZoom) || 100) + 20);
        applyMediaImageZoomUi(t);
      });
    }
    if (els.btnMediaZoomReset) {
      els.btnMediaZoomReset.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'image') return;
        t.imageFit = false;
        t.imageZoom = 100;
        applyMediaImageZoomUi(t);
      });
    }
    if (els.btnMediaImageFit) {
      els.btnMediaImageFit.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'image') return;
        t.imageFit = !t.imageFit;
        applyMediaImageZoomUi(t);
      });
    }
    [els.btnOpenPdfExternal, els.btnOpenPdfFallback, els.btnOpenMissingExternal, els.btnOpenErrorExternal].forEach((b) => {
      if (b) b.addEventListener('click', openActivePreviewExternal);
    });
    if (els.mediaCsvEncodingSelect) {
      els.mediaCsvEncodingSelect.addEventListener('change', async (e) => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'spreadsheet') return;
        t.csvEncoding = e.target.value || 'auto';
        await hydrateReadOnlyTab(t, t.csvEncoding);
        scheduleSessionSave();
      });
    }
    if (els.mediaSheetSearchInput) {
      els.mediaSheetSearchInput.addEventListener('input', (e) => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'spreadsheet') return;
        t.sheetSearch = String(e.target.value || '');
        t.sheetPage = 1;
        renderMediaSpreadsheet(t);
      });
    }
    if (els.btnMediaPagePrev) {
      els.btnMediaPagePrev.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'spreadsheet') return;
        t.sheetPage = Math.max(1, (t.sheetPage || 1) - 1);
        renderMediaSpreadsheet(t);
      });
    }
    if (els.btnMediaPageNext) {
      els.btnMediaPageNext.addEventListener('click', () => {
        const t = getActiveTab();
        if (!t || t.fileType !== 'spreadsheet') return;
        t.sheetPage = (t.sheetPage || 1) + 1;
        renderMediaSpreadsheet(t);
      });
    }
    els.btnRefreshExplorer.addEventListener('click', () => refreshExplorer(false));
    els.explorerFilterInput.addEventListener('input', () => renderExplorerTree());
    if (els.btnToggleOutline) {
      els.btnToggleOutline.addEventListener('click', () => applyOutlineCollapsed(!state.isOutlineCollapsed));
    }
    if (els.outlineFilterInput) {
      els.outlineFilterInput.addEventListener('input', () => renderOutline());
    }
    els.fileTreeList.addEventListener('contextmenu', (e) => {
      if (e.target === els.fileTreeList && state.openedFolder) {
        e.preventDefault();
        openExplorerContextMenu(e.clientX, e.clientY, null);
      }
    });

    els.jsonErrorBanner.addEventListener('click', () => jumpToError());
    els.statJsonStatus.addEventListener('click', () => {
      if (state.activeError) jumpToError();
    });

    els.readerFieldFilter.addEventListener('input', () => scheduleReaderRender(false));
    els.btnExpandAllTree.addEventListener('click', () => {
      state.collapsedPaths.clear();
      renderReader();
    });
    els.btnCollapseAllTree.addEventListener('click', collapseAllNodes);
    els.btnCopyAllReader.addEventListener('click', () => {
      const field = (els.readerFieldFilter && els.readerFieldFilter.value || '').trim();
      const formatted = formatVisualReaderText(state.lastReaderResult, field);
      if (!formatted) {
        showToast('Nenhum conteúdo válido para copiar no Leitor.', 'warn');
        return;
      }
      copyTextSafe(formatted, 'Conteúdo formatado copiado!');
    });

    document.addEventListener('pointerdown', (e) => {
      state.readerSelectAllActive = false;
      const target = e.target;
      if (els.readerContent && els.readerContent.contains(target)) {
        state.lastFocusRegion = 'reader';
      } else if (els.editorCmHost && els.editorCmHost.contains(target)) {
        state.lastFocusRegion = 'editor';
      } else {
        state.lastFocusRegion = 'other';
      }
    }, true);

    document.addEventListener('selectionchange', () => {
      if (state.readerSelectAllActive && (Date.now() - state.readerSelectAllTs > 80)) {
        state.readerSelectAllActive = false;
      }
    });

    // Tema do editor
    els.editorThemeSelect.addEventListener('change', () => applyEditorTheme(els.editorThemeSelect.value));
    els.btnOpenThemeModal.addEventListener('click', () => {
      syncColorInputsFromCurrentTheme();
      renderSavedThemesList();
      els.modalEditorTheme.classList.remove('hidden');
    });
    els.btnThemeClose.addEventListener('click', () => els.modalEditorTheme.classList.add('hidden'));

    document.querySelectorAll('[data-color-key]').forEach((input) => {
      input.addEventListener('input', () => {
        const key = input.getAttribute('data-color-key');
        const next = { ...(state.customEditorColors || getActiveEditorColorsMap()) };
        next[key] = input.value;
        state.customEditorColors = next;
        applyEditorTheme('custom');
      });
    });

    els.btnResetCustomTheme.addEventListener('click', () => {
      state.customEditorColors = null;
      applyEditorTheme('m3');
      syncColorInputsFromCurrentTheme();
      showToast('Cores restauradas para o Padrão M3.', 'success');
    });

    els.btnImportThemeFile.addEventListener('click', () => els.themeFileInput.click());
    els.themeFileInput.addEventListener('change', async () => {
      const file = els.themeFileInput.files && els.themeFileInput.files[0];
      if (!file) return;
      try {
        const text = await file.text();
        const theme = parseImportedEditorTheme(text, file.name.replace(/\.(json|jsonc)$/i, ''));
        state.customEditorColors = { ...theme.colors };
        if (state.api && typeof state.api.save_editor_theme === 'function') {
          const saved = await state.api.save_editor_theme(theme);
          if (saved && saved.success) {
            await syncImportedThemesFromDisk();
            applyEditorTheme(saved.theme.id);
          } else {
            applyEditorTheme('custom');
          }
        } else {
          applyEditorTheme('custom');
        }
        syncColorInputsFromCurrentTheme();
        showToast(`Tema '${theme.name}' importado (${theme.recognizedCount} cores).`, 'success');
      } catch (err) {
        showToast(`Falha ao importar tema: ${err.message}`, 'error');
      } finally {
        els.themeFileInput.value = '';
      }
    });

    els.btnExportThemeFile.addEventListener('click', async () => {
      const colors = getActiveEditorColorsMap();
      const payload = {
        name: `stract-json-${state.editorTheme}`,
        base: state.appTheme,
        source: 'toolbox',
        colors,
      };
      const jsonStr = JSON.stringify(payload, null, 2);
      if (state.api && typeof state.api.save_file_dialog === 'function') {
        const res = await state.api.save_file_dialog(jsonStr, '', `${payload.name}.json`);
        if (res && res.success) showToast('Tema exportado!', 'success');
      } else {
        await copyTextSafe(jsonStr, 'JSON do tema copiado!');
      }
    });

    els.btnSaveCustomTheme.addEventListener('click', async () => {
      const colors = state.customEditorColors || getActiveEditorColorsMap();
      if (!Object.keys(colors).length) {
        showToast('Edite alguma cor antes de salvar.', 'warn');
        return;
      }
      const themeName = `Custom ${state.appTheme === 'light' ? 'Light' : 'Dark'}`;
      const themeObj = {
        id: `custom_${state.appTheme}_${Date.now().toString(36)}`,
        name: themeName,
        base: state.appTheme,
        source: 'toolbox',
        colors,
        recognizedCount: Object.keys(colors).length,
      };
      if (state.api && typeof state.api.save_editor_theme === 'function') {
        const res = await state.api.save_editor_theme(themeObj);
        if (res && res.success) {
          await syncImportedThemesFromDisk();
          applyEditorTheme(res.theme.id);
          showToast(`Tema '${res.theme.name}' salvo em editor_themes/.`, 'success');
          return;
        }
        showToast((res && res.error) || 'Falha ao salvar tema.', 'error');
      }
    });

    // Modais: fechar aba suja
    els.btnCloseCancel.addEventListener('click', () => {
      state.pendingCloseTabIds = [];
      els.modalCloseConfirm.classList.add('hidden');
    });
    els.btnCloseDiscard.addEventListener('click', () => {
      const ids = [...state.pendingCloseTabIds];
      state.pendingCloseTabIds = [];
      els.modalCloseConfirm.classList.add('hidden');
      ids.forEach((id) => closeTabImmediate(id));
    });
    els.btnCloseSave.addEventListener('click', async () => {
      const ids = [...state.pendingCloseTabIds];
      state.pendingCloseTabIds = [];
      els.modalCloseConfirm.classList.add('hidden');
      for (const id of ids) {
        const tab = state.tabs.find((t) => t.id === id);
        if (!tab) continue;
        if (!isReadOnlyTab(tab) && tab.dirty) {
          const ok = await saveTab(tab, false);
          if (!ok) return;
        }
        closeTabImmediate(id);
      }
    });

    // Modais: CRUD explorador
    els.btnCreateCancel.addEventListener('click', () => els.modalExplorerCreate.classList.add('hidden'));
    els.btnCreateConfirm.addEventListener('click', confirmCreateModal);
    els.explorerCreateInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') confirmCreateModal();
    });

    els.btnRenameCancel.addEventListener('click', () => els.modalExplorerRename.classList.add('hidden'));
    els.btnRenameConfirm.addEventListener('click', confirmRenameModal);
    els.explorerRenameInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') confirmRenameModal();
    });

    els.btnMoveCancel.addEventListener('click', () => els.modalExplorerMove.classList.add('hidden'));
    els.btnMoveConfirm.addEventListener('click', confirmMoveModal);

    els.btnDeleteCancel.addEventListener('click', () => els.modalExplorerDelete.classList.add('hidden'));
    els.btnDeleteConfirm.addEventListener('click', confirmDeleteModal);

    // Menus de contexto: ações
    els.tabContextMenu.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = btn.getAttribute('data-action');
      const tabId = state.contextTabId;
      const tab = state.tabs.find((t) => t.id === tabId);
      const idx = state.tabs.findIndex((t) => t.id === tabId);
      hideAllContextMenus();
      if (!tab) return;
      if (action === 'save') saveTab(tab, false);
      else if (action === 'save-as') saveTab(tab, true);
      else if (action === 'close') requestCloseTabs([tabId]);
      else if (action === 'close-others') requestCloseTabs(state.tabs.filter((t) => t.id !== tabId).map((t) => t.id));
      else if (action === 'close-right') requestCloseTabs(state.tabs.slice(idx + 1).map((t) => t.id));
      else if (action === 'close-all') requestCloseTabs(state.tabs.map((t) => t.id));
    });

    els.explorerContextMenu.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = btn.getAttribute('data-action');
      const node = state.contextExplorerNode;
      hideAllContextMenus();
      const targetDir = !node ? state.openedFolder : (node.type === 'dir' ? node.path : getParentDir(node.path));
      if (action === 'create-file') openCreateModal('file', targetDir);
      else if (action === 'create-dir') openCreateModal('dir', targetDir);
      else if (action === 'rename') openRenameModal(node);
      else if (action === 'move') openMoveModal(node);
      else if (action === 'delete') openDeleteModal(node);
    });

    document.addEventListener('click', hideAllContextMenus);

    // Drag & Drop
    let dragCounter = 0;
    window.addEventListener('dragenter', (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
        e.preventDefault();
        dragCounter++;
        els.dropOverlay.classList.remove('hidden');
      }
    });
    window.addEventListener('dragover', (e) => e.preventDefault());
    window.addEventListener('dragleave', () => {
      dragCounter = Math.max(0, dragCounter - 1);
      if (dragCounter === 0) els.dropOverlay.classList.add('hidden');
    });
    window.addEventListener('drop', async (e) => {
      e.preventDefault();
      dragCounter = 0;
      els.dropOverlay.classList.add('hidden');
      const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
      for (const file of files) {
        try {
          if (file.path && isPreviewFilename(file.path || file.name) && state.api && typeof state.api.read_preview_file === 'function') {
            const res = await state.api.read_preview_file(file.path);
            if (res && res.success) await openOrFocusPreviewFile(res);
            else showToast((res && res.error) || 'Falha ao pré-visualizar arquivo.', 'error');
            continue;
          }
          if (isPreviewFilename(file.name)) {
            showToast('Use o botão Abrir ou o Explorador para pré-visualizar este arquivo.', 'info');
            continue;
          }
          const text = await file.text();
          const ft = getClientFileType(file.path || file.name);
          createTab({
            title: file.name,
            filePath: file.path || '',
            fileType: ft,
            readOnly: Boolean(file.path) && ft !== 'json',
            content: text,
            savedContent: '',
            dirty: !(Boolean(file.path) && ft !== 'json'),
          });
        } catch (_) {
          // ignora
        }
      }
    });

    // Atalhos globais
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        hideAllContextMenus();
        [
          els.modalCloseConfirm,
          els.modalExplorerCreate,
          els.modalExplorerRename,
          els.modalExplorerMove,
          els.modalExplorerDelete,
          els.modalEditorTheme,
        ].forEach((m) => m && m.classList.add('hidden'));
        return;
      }

      const mod = e.ctrlKey || e.metaKey;
      if (!mod) return;
      const key = e.key.toLowerCase();

      const activeEl = document.activeElement;
      const isTextInput = activeEl && (
        activeEl.tagName === 'INPUT' ||
        activeEl.tagName === 'TEXTAREA' ||
        activeEl.tagName === 'SELECT' ||
        activeEl.isContentEditable ||
        (activeEl.closest && activeEl.closest('.cm-editor'))
      );

      if (!isTextInput && els.readerContent) {
        const sel = window.getSelection();
        const focusInReader = activeEl === els.readerContent || els.readerContent.contains(activeEl) || state.lastFocusRegion === 'reader';
        if (key === 'a' && focusInReader) {
          e.preventDefault();
          const range = document.createRange();
          range.selectNodeContents(els.readerContent);
          if (sel) {
            sel.removeAllRanges();
            sel.addRange(range);
          }
          state.readerSelectAllActive = true;
          state.readerSelectAllTs = Date.now();
          return;
        }
        if (key === 'c' && sel && !sel.isCollapsed) {
          const anchorInReader = sel.anchorNode && els.readerContent.contains(sel.anchorNode);
          const focusNodeInReader = sel.focusNode && els.readerContent.contains(sel.focusNode);
          if (anchorInReader || focusNodeInReader) {
            e.preventDefault();
            if (state.readerSelectAllActive) {
              const field = (els.readerFieldFilter && els.readerFieldFilter.value || '').trim();
              const formatted = formatVisualReaderText(state.lastReaderResult, field);
              if (formatted) {
                copyTextSafe(formatted, 'Copiado!');
                return;
              }
            }
            copyTextSafe(sel.toString(), 'Copiado!');
            return;
          }
        }
      }

      if (key === 't' || key === 'n') {
        e.preventDefault();
        createTab({ content: '' });
      } else if (key === 'o') {
        e.preventDefault();
        els.btnOpenFile.click();
      } else if (key === 's' && e.shiftKey) {
        e.preventDefault();
        saveTab(getActiveTab(), true);
      } else if (key === 's') {
        e.preventDefault();
        saveTab(getActiveTab(), false);
      } else if (key === 'w') {
        e.preventDefault();
        if (state.activeTabId) requestCloseTabs([state.activeTabId]);
      } else if (e.key === 'Tab') {
        e.preventDefault();
        if (state.tabs.length > 1) {
          const curIdx = state.tabs.findIndex((t) => t.id === state.activeTabId);
          const dir = e.shiftKey ? -1 : 1;
          const nextIdx = (curIdx + dir + state.tabs.length) % state.tabs.length;
          activateTab(state.tabs[nextIdx].id);
        }
      } else if (/^[1-9]$/.test(key)) {
        const idx = parseInt(key, 10) - 1;
        if (idx < state.tabs.length) {
          e.preventDefault();
          activateTab(state.tabs[idx].id);
        }
      }
    });

    window.addEventListener('wheel', (e) => {
      if (!e || (!e.ctrlKey && !e.metaKey)) return;
      const range = getActiveZoomRange(getActiveTab());
      if (range.disabled) return;
      if (typeof e.preventDefault === 'function') e.preventDefault();
      if (!e.deltaY) return;
      adjustZoom(e.deltaY < 0 ? 1 : -1);
    }, { passive: false });

    window.addEventListener('beforeunload', () => {
      saveSessionNow();
    });
  }

  // ─────────────────────── Inicialização ───────────────────────

  async function init() {
    cacheElements();
    initCodeMirrorEditor();
    installGlobalErrorHandlers();
    initSplitters();
    bindEvents();
    if (typeof window.renderIcons === 'function') window.renderIcons(document);
    applyEditorTheme(state.editorTheme, true);

    state.api = await waitForApi();

    if (state.api && typeof state.api.get_plugin_version === 'function') {
      try {
        const vRes = await state.api.get_plugin_version();
        if (vRes && vRes.success && vRes.version && els.pluginVersionBadge) {
          els.pluginVersionBadge.textContent = `v${vRes.version}`;
        }
      } catch (_) {
        // mantém badge padrão
      }
    }

    await syncImportedThemesFromDisk();
    await restoreSessionAndInitialFile();
    applyTextZoomFactor(state.zoomPercent);
    syncZoomControlUi();
    applyEditorTheme(state.editorTheme, true);
    renderExplorerTree();
    logPluginEvent('INFO', 'stract-json.ui', 'Frontend inicializado.');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})(typeof window !== 'undefined' ? window : globalThis);
