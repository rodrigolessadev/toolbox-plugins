/**
 * Engine estrutural e inteligente para edição de listas Markdown no #editorTextarea.
 * Funções puras compatíveis com Browser (window) e Node.js (module.exports).
 */
(function (root) {
  const LIST_PATTERNS = {
    task: /^(\s*)([-*+])\s+\[([ xX])\](?:\s(.*))?$/,
    ordered: /^(\s*)(\d+)([.)])\s(.*)$/,
    unordered: /^(\s*)([-*+])\s(.*)$/,
  };

  function isInsideFencedCodeBlock(lines, targetLineIdx) {
    let inFence = false;
    let fenceChar = '';
    for (let i = 0; i < targetLineIdx && i < lines.length; i++) {
      const m = lines[i].match(/^\s*(`{3,}|~{3,})/);
      if (m) {
        if (!inFence) {
          inFence = true;
          fenceChar = m[1][0];
        } else if (m[1][0] === fenceChar && /^\s*(?:`{3,}|~{3,})\s*$/.test(lines[i])) {
          inFence = false;
          fenceChar = '';
        }
      }
    }
    return inFence;
  }

  function parseListLine(line) {
    if (typeof line !== 'string') return null;

    const taskMatch = line.match(LIST_PATTERNS.task);
    if (taskMatch) {
      const indent = taskMatch[1];
      const marker = taskMatch[2];
      const checked = taskMatch[3];
      const content = taskMatch[4] ?? '';
      const prefix = `${indent}${marker} [${checked}] `;
      return {
        type: 'task',
        indent,
        marker,
        checked,
        content,
        prefix,
        prefixLen: Math.min(line.length, prefix.length),
      };
    }

    const orderedMatch = line.match(LIST_PATTERNS.ordered);
    if (orderedMatch) {
      const indent = orderedMatch[1];
      const numStr = orderedMatch[2];
      const delimiter = orderedMatch[3];
      const content = orderedMatch[4] ?? '';
      const prefix = `${indent}${numStr}${delimiter} `;
      return {
        type: 'ordered',
        indent,
        num: parseInt(numStr, 10),
        delimiter,
        content,
        prefix,
        prefixLen: prefix.length,
      };
    }

    const unorderedMatch = line.match(LIST_PATTERNS.unordered);
    if (unorderedMatch) {
      const indent = unorderedMatch[1];
      const marker = unorderedMatch[2];
      const content = unorderedMatch[3] ?? '';
      const prefix = `${indent}${marker} `;
      return {
        type: 'unordered',
        indent,
        marker,
        content,
        prefix,
        prefixLen: prefix.length,
      };
    }

    return null;
  }

  function getLineBounds(text, index) {
    const start = text.lastIndexOf('\n', index - 1) + 1;
    let end = text.indexOf('\n', index);
    if (end === -1) end = text.length;
    return { start, end };
  }

  function getLineIndexAt(text, index) {
    return text.slice(0, index).split('\n').length - 1;
  }

  function getLineStartOffset(lines, lineIdx) {
    let offset = 0;
    for (let i = 0; i < lineIdx && i < lines.length; i++) {
      offset += lines[i].length + 1;
    }
    return offset;
  }

  /**
   * Recalcula a numeração sequencial de listas ordenadas por nível hierárquico
   * dentro do bloco contíguo de linhas contendo anchorLineIndex.
   */
  function renumberOrderedLists(text, anchorLineIndex) {
    const lines = String(text || '').split('\n');
    if (anchorLineIndex < 0 || anchorLineIndex >= lines.length) {
      return { text, changed: false };
    }
    if (isInsideFencedCodeBlock(lines, anchorLineIndex)) {
      return { text, changed: false };
    }
    if (!parseListLine(lines[anchorLineIndex])) {
      return { text, changed: false };
    }

    let blockStart = anchorLineIndex;
    while (blockStart > 0 && !isInsideFencedCodeBlock(lines, blockStart - 1) && parseListLine(lines[blockStart - 1])) {
      blockStart--;
    }

    let blockEnd = anchorLineIndex;
    while (
      blockEnd < lines.length - 1 &&
      !isInsideFencedCodeBlock(lines, blockEnd + 1) &&
      parseListLine(lines[blockEnd + 1])
    ) {
      blockEnd++;
    }

    const stack = [];
    let changed = false;

    for (let i = blockStart; i <= blockEnd; i++) {
      const parsed = parseListLine(lines[i]);
      if (!parsed) continue;
      const indentLen = parsed.indent.replace(/\t/g, '  ').length;

      if (parsed.type === 'ordered') {
        while (stack.length > 0 && stack[stack.length - 1].indentLen > indentLen) {
          stack.pop();
        }
        if (stack.length > 0 && stack[stack.length - 1].indentLen === indentLen) {
          stack[stack.length - 1].count += 1;
        } else {
          stack.push({ indentLen, count: 1 });
        }
        const expectedNum = stack[stack.length - 1].count;
        const nextLine = `${parsed.indent}${expectedNum}${parsed.delimiter} ${parsed.content}`;
        if (nextLine !== lines[i]) {
          lines[i] = nextLine;
          changed = true;
        }
      } else {
        while (stack.length > 0 && stack[stack.length - 1].indentLen >= indentLen) {
          stack.pop();
        }
      }
    }

    return { text: changed ? lines.join('\n') : text, changed };
  }

  function handleListEnter(text, selectionStart, selectionEnd) {
    const lines = text.split('\n');
    const lineIdx = getLineIndexAt(text, selectionStart);
    if (isInsideFencedCodeBlock(lines, lineIdx)) {
      return { handled: false };
    }

    const { start: lineStart, end: lineEnd } = getLineBounds(text, selectionStart);
    const line = text.slice(lineStart, lineEnd);
    const parsed = parseListLine(line);
    if (!parsed) {
      return { handled: false };
    }

    if (selectionStart - lineStart < parsed.prefixLen) {
      return { handled: false };
    }

    // Item vazio: reduz nível (se aninhado) ou encerra a lista (se raiz)
    if (parsed.content.trim() === '' && selectionStart === selectionEnd) {
      if (parsed.indent.length > 0) {
        const removeCount = line.startsWith('\t') ? 1 : Math.min(2, parsed.indent.length);
        const newLine = line.slice(removeCount);
        let newText = text.slice(0, lineStart) + newLine + text.slice(lineEnd);
        let cursor = lineStart + newLine.length;

        if (parsed.type === 'ordered') {
          const renum = renumberOrderedLists(newText, lineIdx);
          if (renum.changed) {
            newText = renum.text;
            const updatedLines = newText.split('\n');
            const updatedParsed = parseListLine(updatedLines[lineIdx]);
            cursor = getLineStartOffset(updatedLines, lineIdx) + (updatedParsed ? updatedParsed.prefixLen : updatedLines[lineIdx].length);
          }
        }
        return { handled: true, text: newText, selectionStart: cursor, selectionEnd: cursor };
      }

      // Nível raiz: remove marcador e encerra lista
      let newText = text.slice(0, lineStart) + text.slice(lineEnd);
      const cursor = lineStart;
      if (parsed.type === 'ordered') {
        const nextIdx = lineIdx + 1;
        if (nextIdx < newText.split('\n').length) {
          const renum = renumberOrderedLists(newText, nextIdx);
          if (renum.changed) newText = renum.text;
        }
      }
      return { handled: true, text: newText, selectionStart: cursor, selectionEnd: cursor };
    }

    // Item não vazio: continua lista e move texto após cursor para o novo item
    const beforeCursor = text.slice(0, selectionStart);
    const afterCursor = text.slice(selectionEnd);

    let nextPrefix;
    if (parsed.type === 'task') {
      nextPrefix = `${parsed.indent}${parsed.marker} [ ] `;
    } else if (parsed.type === 'ordered') {
      nextPrefix = `${parsed.indent}${parsed.num + 1}${parsed.delimiter} `;
    } else {
      nextPrefix = `${parsed.indent}${parsed.marker} `;
    }

    let newText = `${beforeCursor}\n${nextPrefix}${afterCursor}`;
    let cursor = selectionStart + 1 + nextPrefix.length;

    if (parsed.type === 'ordered') {
      const renum = renumberOrderedLists(newText, lineIdx + 1);
      if (renum.changed) {
        newText = renum.text;
        const updatedLines = newText.split('\n');
        const updatedParsed = parseListLine(updatedLines[lineIdx + 1]);
        cursor = getLineStartOffset(updatedLines, lineIdx + 1) + (updatedParsed ? updatedParsed.prefixLen : nextPrefix.length);
      }
    }

    return { handled: true, text: newText, selectionStart: cursor, selectionEnd: cursor };
  }

  function handleListTab(text, selectionStart, selectionEnd, isShift) {
    const lines = text.split('\n');
    const startLineIdx = getLineIndexAt(text, selectionStart);
    const endPosForIdx = selectionEnd > selectionStart && text[selectionEnd - 1] === '\n'
      ? selectionEnd - 1
      : selectionEnd;
    const endLineIdx = getLineIndexAt(text, endPosForIdx);

    if (isInsideFencedCodeBlock(lines, startLineIdx)) {
      return { handled: false };
    }

    let hasListLine = false;
    for (let i = startLineIdx; i <= endLineIdx; i++) {
      if (parseListLine(lines[i])) {
        hasListLine = true;
        break;
      }
    }
    if (!hasListLine) {
      return { handled: false };
    }

    const startLineOffset = getLineStartOffset(lines, startLineIdx);
    const endLineOffset = getLineStartOffset(lines, endLineIdx);
    const relStart = selectionStart - startLineOffset;
    const relEnd = selectionEnd - endLineOffset;

    let startDelta = 0;
    let endDelta = 0;

    for (let i = startLineIdx; i <= endLineIdx; i++) {
      if (isShift) {
        let removed = 0;
        if (lines[i].startsWith('  ')) {
          lines[i] = lines[i].slice(2);
          removed = 2;
        } else if (lines[i].startsWith(' ') || lines[i].startsWith('\t')) {
          lines[i] = lines[i].slice(1);
          removed = 1;
        }
        if (i === startLineIdx) startDelta = -removed;
        if (i === endLineIdx) endDelta = -removed;
      } else {
        lines[i] = '  ' + lines[i];
        if (i === startLineIdx) startDelta = 2;
        if (i === endLineIdx) endDelta = 2;
      }
    }

    let newText = lines.join('\n');
    const renum = renumberOrderedLists(newText, startLineIdx);
    if (renum.changed) {
      newText = renum.text;
    }

    const finalLines = newText.split('\n');
    const newStartLineOffset = getLineStartOffset(finalLines, startLineIdx);
    const newEndLineOffset = getLineStartOffset(finalLines, endLineIdx);

    const nextStart = Math.max(newStartLineOffset, newStartLineOffset + Math.max(0, relStart + startDelta));
    const nextEnd = Math.max(nextStart, newEndLineOffset + Math.max(0, relEnd + endDelta));

    return {
      handled: true,
      text: newText,
      selectionStart: nextStart,
      selectionEnd: nextEnd,
    };
  }

  function handleListPaste(text, selectionStart, selectionEnd, pastedText) {
    if (!pastedText || !pastedText.includes('\n')) {
      return { handled: false };
    }

    const lines = text.split('\n');
    const lineIdx = getLineIndexAt(text, selectionStart);
    if (isInsideFencedCodeBlock(lines, lineIdx)) {
      return { handled: false };
    }

    const { start: lineStart, end: lineEnd } = getLineBounds(text, selectionStart);
    const currentLine = text.slice(lineStart, lineEnd);
    const currentParsed = parseListLine(currentLine);
    if (!currentParsed) {
      return { handled: false };
    }

    const rawPastedLines = pastedText.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
    if (rawPastedLines.length > 1 && rawPastedLines[rawPastedLines.length - 1] === '') {
      rawPastedLines.pop();
    }
    const nonEmptyPasted = rawPastedLines.filter(l => l.trim() !== '');
    if (nonEmptyPasted.length < 2 || !nonEmptyPasted.every(l => parseListLine(l) !== null)) {
      return { handled: false };
    }

    const minIndent = Math.min(...nonEmptyPasted.map(l => l.match(/^\s*/)[0].length));
    const normalizedLines = rawPastedLines.map((l) => {
      if (l.trim() === '') return '';
      const relIndent = l.slice(minIndent);
      return `${currentParsed.indent}${relIndent}`;
    });

    const isCurrentEmpty = currentParsed.content.trim() === '' && selectionStart === selectionEnd;
    let newText;
    let cursorOffset;
    if (isCurrentEmpty) {
      const block = normalizedLines.join('\n');
      newText = text.slice(0, lineStart) + block + text.slice(lineEnd);
      cursorOffset = lineStart + block.length;
    } else {
      const block = '\n' + normalizedLines.join('\n');
      newText = text.slice(0, selectionStart) + block + text.slice(selectionEnd);
      cursorOffset = selectionStart + block.length;
    }

    const renum = renumberOrderedLists(newText, lineIdx);
    if (renum.changed) {
      newText = renum.text;
    }

    return {
      handled: true,
      text: newText,
      selectionStart: cursorOffset,
      selectionEnd: cursorOffset,
    };
  }

  const api = {
    LIST_PATTERNS,
    isInsideFencedCodeBlock,
    parseListLine,
    renumberOrderedLists,
    handleListEnter,
    handleListTab,
    handleListPaste,
  };

  root.EditorLists = api;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
})(typeof window !== 'undefined' ? window : globalThis);
