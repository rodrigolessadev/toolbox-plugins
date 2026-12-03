/**
 * Marked Parser Bridge for Markdown Viewer
 * Consome o componente compartilhado oficial @toolbox-plugins/shared-markdown
 * eliminando duplicação de regras de parsing e sanitização.
 */

(function (root) {
  function getShared() {
    if (typeof window !== 'undefined' && window.ToolboxMarkdown) {
      return window.ToolboxMarkdown;
    }
    if (typeof require !== 'undefined') {
      try {
        return require('./markdown-field.js');
      } catch (_) {
        try {
          return require('../../../shared/ui/markdown/markdown-field.js');
        } catch (__) {}
      }
    }
    return null;
  }

  function extractDetailsBlocks(mdText, opts) {
    const lines = String(mdText || '').split(/\r?\n/);
    const outLines = [];
    const blocks = [];
    let inFence = false;
    let fenceChar = '';

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);
      if (fenceMatch) {
        const ch = fenceMatch[1][0];
        if (!inFence) {
          inFence = true;
          fenceChar = ch;
        } else if (ch === fenceChar && /^\s*(?:`{3,}|~{3,})\s*$/.test(line)) {
          inFence = false;
          fenceChar = '';
        }
        const normalizedLine = !inFence
        ? line.replace(/^(\s*)(\d+)\)\s+(.+)$/, '$1$2. $3')
        : line;
      outLines.push(normalizedLine);
        continue;
      }

      const detailsOpenMatch = !inFence && line.trim().match(/^<details(\s+open)?>$/i);
      if (detailsOpenMatch) {
        let depth = 1;
        let j = i + 1;
        const innerLines = [];
        while (j < lines.length) {
          const trimmed = lines[j].trim();
          if (/^<details(?:\s+open)?>$/i.test(trimmed)) {
            depth++;
          } else if (/^<\/details>$/i.test(trimmed)) {
            depth--;
            if (depth === 0) break;
          }
          innerLines.push(lines[j]);
          j++;
        }
        if (depth === 0) {
          let summaryText = 'Detalhes';
          const bodyLines = [];
          let foundSummary = false;
          for (let k = 0; k < innerLines.length; k++) {
            const sumMatch = !foundSummary && innerLines[k].trim().match(/^<summary>([\s\S]*?)<\/summary>$/i);
            if (sumMatch) {
              summaryText = sumMatch[1].trim() || 'Detalhes';
              foundSummary = true;
            } else {
              bodyLines.push(innerLines[k]);
            }
          }
          const openAttr = detailsOpenMatch[1] ? ' open' : '';
          const parsedBody = parseMarkdown(bodyLines.join('\n'), opts).html;
          const summaryRes = parseMarkdown(summaryText, opts).html
            .replace(/^<p(?:\s+[^>]*)?>([\s\S]*)<\/p>\s*$/i, '$1');
          const token = `TBDETAILSBLOCK${blocks.length}END`;
          blocks.push({
            token,
            html: `<details${openAttr}><summary>${summaryRes}</summary><div class="details-body">${parsedBody}</div></details>`,
          });
          outLines.push('');
          outLines.push(token);
          outLines.push('');
          i = j;
          continue;
        }
      }

      const normalizedLine = !inFence
        ? line.replace(/^(\s*)(\d+)\)\s+(.+)$/, '$1$2. $3')
        : line;
      outLines.push(normalizedLine);
    }

    return { text: outLines.join('\n'), blocks };
  }

  function parseMarkdown(md, options = { highlight: true }) {
    const shared = getShared();
    const opts = Object.assign({ highlight: true }, options);
    const { text: preprocessed, blocks } = extractDetailsBlocks(md, opts);

    if (shared && typeof shared.parseMarkdown === 'function') {
      const result = shared.parseMarkdown(preprocessed, opts);
      let html = result.html || '';
      for (const blk of blocks) {
        html = html.replace(new RegExp(`<p(?:\\s+[^>]*)?>${blk.token}<\\/p>`, 'g'), blk.html);
        html = html.replace(new RegExp(blk.token, 'g'), blk.html);
      }
      if (opts.highlight !== false) {
        html = html.replace(
          /<pre class="tb-pre"><code class="language-(xml|html|yaml|yml|bash|sh|powershell|ps1|log)">([\s\S]*?)<\/code><\/pre>/gi,
          (_, lang, code) => `<pre class="tb-pre"><code class="language-${lang}">${highlightExtendedSyntax(code, lang.toLowerCase())}</code></pre>`
        );
      }
      return { html, toc: result.toc || [] };
    }
    // Fallback de segurança se o bundle compartilhado ainda não estiver disponível
    const str = String(md || '');
    return {
      html: `<pre class="tb-pre"><code>${escapeHtml(str)}</code></pre>`,
      toc: []
    };
  }

  function escapeHtml(str) {
    const shared = getShared();
    if (shared && typeof shared.escapeHtml === 'function') {
      return shared.escapeHtml(str);
    }
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function slugify(text) {
    const shared = getShared();
    if (shared && typeof shared.slugify === 'function') {
      return shared.slugify(text);
    }
    return String(text ?? '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim()
      .replace(/[^\w\s-]/g, '')
      .replace(/[\s_-]+/g, '-')
      .replace(/^-+|-+$/g, '');
  }

  function highlightExtendedSyntax(code, lang) {
    if (!code) return '';

    if (lang === 'xml' || lang === 'html') {
      return code.replace(
        /(&lt;!--[\s\S]*?--&gt;)|(&lt;\/?[\w:-]+)([\s\S]*?)(\/?&gt;)/g,
        (m, comment, tagOpen, attrs, tagClose) => {
          if (comment) return `<span class="tok-comment">${comment}</span>`;
          const styledAttrs = attrs.replace(
            /([\w:-]+)=(&quot;[^&]*&quot;|&#039;[^&]*&#039;)/g,
            '<span class="tok-key">$1</span>=<span class="tok-string">$2</span>'
          );
          return `<span class="tok-keyword">${tagOpen}</span>${styledAttrs}<span class="tok-keyword">${tagClose}</span>`;
        }
      );
    }

    if (lang === 'yaml' || lang === 'yml') {
      return code.replace(
        /(#.*$)|^(\s*(?:-\s+)?)([\w.-]+)(:)|(&quot;.*?&quot;|&#039;.*?&#039;)|\b(true|false|null|yes|no)\b|\b(\d+\.?\d*)\b/gm,
        (m, comment, prefix, key, colon, str, bool, num) => {
          if (comment) return `<span class="tok-comment">${comment}</span>`;
          if (key) return `${prefix}<span class="tok-key">${key}</span>${colon}`;
          if (str) return `<span class="tok-string">${str}</span>`;
          if (bool) return `<span class="tok-keyword">${bool}</span>`;
          if (num) return `<span class="tok-number">${num}</span>`;
          return m;
        }
      );
    }

    if (lang === 'bash' || lang === 'sh') {
      const shKws = ['if', 'then', 'else', 'elif', 'fi', 'for', 'while', 'do', 'done', 'case', 'esac', 'export', 'local', 'return', 'echo', 'grep', 'awk', 'sed', 'curl', 'cd', 'ls', 'cat', 'exit'];
      const shRegex = new RegExp(`(#.*$)|(&quot;.*?&quot;|&#039;.*?&#039;)|(\\$\\{?[\\w]+\\}?)|\\b(${shKws.join('|')})\\b`, 'gm');
      return code.replace(shRegex, (m, comment, str, variable, kw) => {
        if (comment) return `<span class="tok-comment">${comment}</span>`;
        if (str) return `<span class="tok-string">${str}</span>`;
        if (variable) return `<span class="tok-key">${variable}</span>`;
        if (kw) return `<span class="tok-keyword">${kw}</span>`;
        return m;
      });
    }

    if (lang === 'powershell' || lang === 'ps1') {
      const psRegex = /(#.*$)|(&quot;.*?&quot;|&#039;.*?&#039;)|(\$[\w:]+)|\b((?:Get|Set|New|Remove|Add|Select|Where|ForEach|Write|Invoke|Test|Start|Stop)-[A-Za-z]+)\b|\b(function|param|if|elseif|else|foreach|for|while|switch|return|try|catch|finally|throw)\b/gim;
      return code.replace(psRegex, (m, comment, str, variable, cmdlet, kw) => {
        if (comment) return `<span class="tok-comment">${comment}</span>`;
        if (str) return `<span class="tok-string">${str}</span>`;
        if (variable) return `<span class="tok-key">${variable}</span>`;
        if (cmdlet || kw) return `<span class="tok-keyword">${cmdlet || kw}</span>`;
        return m;
      });
    }

    if (lang === 'log') {
      return code.replace(
        /(\b\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?\b)|\b(ERROR|FATAL|CRITICAL|FAIL|FAILED)\b|\b(WARN|WARNING|INFO|DEBUG|TRACE)\b/gm,
        (m, ts, err, info) => {
          if (ts) return `<span class="tok-comment">${ts}</span>`;
          if (err) return `<span class="tok-keyword">${err}</span>`;
          if (info) return `<span class="tok-key">${info}</span>`;
          return m;
        }
      );
    }

    return code;
  }

  function highlightSyntax(code, lang) {
    const shared = getShared();
    if (shared && typeof shared.highlightSyntax === 'function') {
      const base = shared.highlightSyntax(code, lang);
      if (base !== code) return base;
    }
    return highlightExtendedSyntax(code, lang);
  }

  root.parseMarkdown = parseMarkdown;
  root.escapeHtml = escapeHtml;
  root.slugify = slugify;
  root.highlightSyntax = highlightSyntax;

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { parseMarkdown, escapeHtml, slugify, highlightSyntax };
  }
})(typeof window !== 'undefined' ? window : globalThis);
