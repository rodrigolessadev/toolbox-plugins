/**
 * CodeMirror 6 wrapper offline para o plugin markdown-viewer.
 * Inclui: GFM/Markdown + linguagens extras (#322), bracket matching/close brackets (#322),
 * code folding + seções [#####... (#323), scroll sync por linha (#325),
 * multi-cursor Ctrl+D + indicador Ln/Col (#326), destaque de tabelas GFM + Modo Foco (#327).
 * Compilado via esbuild em ui/vendor/codemirror.bundle.js -> window.ToolboxCodeEditor.
 */
import { Compartment, EditorState, Prec, RangeSetBuilder } from '@codemirror/state';
import {
  Decoration,
  EditorView,
  ViewPlugin,
  crosshairCursor,
  drawSelection,
  highlightActiveLine,
  keymap,
  lineNumbers,
  rectangularSelection,
} from '@codemirror/view';
import {
  cursorLineEnd,
  defaultKeymap,
  history,
  historyKeymap,
  redo,
  selectLineEnd,
} from '@codemirror/commands';
import {
  highlightSelectionMatches,
  search,
  searchKeymap,
  selectNextOccurrence,
} from '@codemirror/search';
import {
  HighlightStyle,
  LanguageDescription,
  StreamLanguage,
  bracketMatching,
  codeFolding,
  foldGutter,
  foldKeymap,
  foldService,
  syntaxHighlighting,
} from '@codemirror/language';
import { closeBrackets, closeBracketsKeymap } from '@codemirror/autocomplete';
import { markdown, markdownLanguage } from '@codemirror/lang-markdown';
import { sql } from '@codemirror/lang-sql';
import { json } from '@codemirror/lang-json';
import { python } from '@codemirror/lang-python';
import { javascript } from '@codemirror/lang-javascript';
import { xml } from '@codemirror/lang-xml';
import { html } from '@codemirror/lang-html';
import { yaml } from '@codemirror/lang-yaml';
import { css } from '@codemirror/lang-css';
import { shell } from '@codemirror/legacy-modes/mode/shell';
import { powerShell } from '@codemirror/legacy-modes/mode/powershell';
import { tags as t } from '@lezer/highlight';

const DRACULA_DEFAULTS = {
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

const TABLE_LINE_RE = /^\s*\|/;
const GFM_SEP_LINE_RE = /^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/;
const BRACKET_SECTION_RE = /^\[#{5,}\s+/;

function normalizeNewlines(text) {
  return String(text ?? '').replace(/\r\n?/g, '\n');
}

/**
 * Code folding customizado para seções `[######### ... #########]` (#323).
 * Dobra até a linha anterior à próxima seção `[#####...` ou fim do documento.
 */
function bracketSectionFoldService(state, lineStart) {
  const line = state.doc.lineAt(lineStart);
  if (!BRACKET_SECTION_RE.test(line.text)) return null;
  const totalLines = state.doc.lines;
  let endLineNum = totalLines;
  for (let n = line.number + 1; n <= totalLines; n++) {
    const nextLine = state.doc.line(n);
    if (BRACKET_SECTION_RE.test(nextLine.text)) {
      endLineNum = n - 1;
      break;
    }
  }
  while (endLineNum > line.number && state.doc.line(endLineNum).text.trim().length === 0) {
    endLineNum -= 1;
  }
  if (endLineNum <= line.number) return null;
  return { from: line.to, to: state.doc.line(endLineNum).to };
}

/**
 * Constrói decorações de tabela (header, separator e opcional no-wrap)
 * em ordem estritamente crescente de `from` (exigência do RangeSetBuilder).
 */
function buildTableDecorations(view, includeNoWrap) {
  const doc = view.state.doc;
  const classMap = new Map(); // lineNumber -> Set<string>

  const addClass = (lineObj, cls) => {
    let set = classMap.get(lineObj.number);
    if (!set) {
      set = new Set();
      classMap.set(lineObj.number, set);
    }
    set.add(cls);
  };

  const visited = new Set();
  for (const { from, to } of view.visibleRanges) {
    let pos = from;
    while (pos <= to) {
      const line = doc.lineAt(pos);
      if (!visited.has(line.number)) {
        visited.add(line.number);
        if (includeNoWrap && TABLE_LINE_RE.test(line.text)) {
          addClass(line, 'cm-no-wrap-table-line');
        }
        if (GFM_SEP_LINE_RE.test(line.text)) {
          addClass(line, 'cm-table-sep-line');
          if (line.number > 1) {
            const prev = doc.line(line.number - 1);
            if (prev.text.includes('|')) {
              addClass(prev, 'cm-table-header-line');
              if (includeNoWrap && TABLE_LINE_RE.test(prev.text)) {
                addClass(prev, 'cm-no-wrap-table-line');
              }
            }
          }
        }
      }
      if (line.to >= to) break;
      pos = line.to + 1;
    }
  }

  const ordered = Array.from(classMap.entries()).sort((a, b) => a[0] - b[0]);
  const builder = new RangeSetBuilder();
  for (const [lineNum, classes] of ordered) {
    const lineObj = doc.line(lineNum);
    builder.add(
      lineObj.from,
      lineObj.from,
      Decoration.line({ class: Array.from(classes).join(' ') })
    );
  }
  return builder.finish();
}

function createTablePlugin(includeNoWrap) {
  return ViewPlugin.fromClass(
    class {
      constructor(view) {
        this.decorations = buildTableDecorations(view, includeNoWrap);
      }
      update(update) {
        if (update.docChanged || update.viewportChanged) {
          this.decorations = buildTableDecorations(update.view, includeNoWrap);
        }
      }
    },
    { decorations: (v) => v.decorations }
  );
}

const tableHighlightPlugin = createTablePlugin(false);
const tableHighlightNoWrapPlugin = createTablePlugin(true);

function buildFocusDecorations(view) {
  const doc = view.state.doc;
  const cursorLine = doc.lineAt(view.state.selection.main.head).number;

  // Encontra limites do parágrafo/bloco contíguo não vazio em torno do cursor
  let blockStart = cursorLine;
  while (blockStart > 1 && doc.line(blockStart - 1).text.trim().length > 0) {
    blockStart -= 1;
  }
  let blockEnd = cursorLine;
  while (blockEnd < doc.lines && doc.line(blockEnd + 1).text.trim().length > 0) {
    blockEnd += 1;
  }

  const builder = new RangeSetBuilder();
  const activeDeco = Decoration.line({ class: 'cm-focus-active' });
  const visited = new Set();

  for (const { from, to } of view.visibleRanges) {
    let pos = from;
    while (pos <= to) {
      const line = doc.lineAt(pos);
      if (!visited.has(line.number)) {
        visited.add(line.number);
        if (line.number >= blockStart && line.number <= blockEnd) {
          builder.add(line.from, line.from, activeDeco);
        }
      }
      if (line.to >= to) break;
      pos = line.to + 1;
    }
  }
  return builder.finish();
}

const focusModePlugin = ViewPlugin.fromClass(
  class {
    constructor(view) {
      this.decorations = buildFocusDecorations(view);
    }
    update(update) {
      if (update.docChanged || update.viewportChanged || update.selectionSet) {
        this.decorations = buildFocusDecorations(update.view);
      }
    }
  },
  { decorations: (v) => v.decorations }
);

function getFocusExtensions(enabled) {
  if (!enabled) return [];
  return [
    EditorView.editorAttributes.of({ class: 'cm-focus-mode' }),
    focusModePlugin,
  ];
}

function getWrapExtensions(mode) {
  if (mode === 'none') return [tableHighlightPlugin];
  if (mode === 'tables') {
    return [
      EditorView.editorAttributes.of({ class: 'cm-wrap-tables' }),
      EditorView.lineWrapping,
      tableHighlightNoWrapPlugin,
    ];
  }
  return [EditorView.lineWrapping, tableHighlightPlugin];
}

const codeLanguages = [
  LanguageDescription.of({
    name: 'sql',
    alias: ['sql', 'postgres', 'postgresql', 'mysql', 'sqlite', 'mssql'],
    load: async () => sql(),
  }),
  LanguageDescription.of({
    name: 'json',
    alias: ['json', 'jsonc'],
    load: async () => json(),
  }),
  LanguageDescription.of({
    name: 'python',
    alias: ['py', 'python', 'python3'],
    load: async () => python(),
  }),
  LanguageDescription.of({
    name: 'javascript',
    alias: ['js', 'javascript', 'jsx', 'mjs', 'cjs'],
    load: async () => javascript({ jsx: true }),
  }),
  LanguageDescription.of({
    name: 'typescript',
    alias: ['ts', 'typescript', 'tsx'],
    load: async () => javascript({ jsx: true, typescript: true }),
  }),
  LanguageDescription.of({
    name: 'xml',
    alias: ['xml', 'svg'],
    load: async () => xml(),
  }),
  LanguageDescription.of({
    name: 'html',
    alias: ['html', 'htm'],
    load: async () => html(),
  }),
  LanguageDescription.of({
    name: 'yaml',
    alias: ['yaml', 'yml'],
    load: async () => yaml(),
  }),
  LanguageDescription.of({
    name: 'css',
    alias: ['css', 'scss'],
    load: async () => css(),
  }),
  LanguageDescription.of({
    name: 'shell',
    alias: ['bash', 'sh', 'shell', 'zsh'],
    load: async () => StreamLanguage.define(shell),
  }),
  LanguageDescription.of({
    name: 'powershell',
    alias: ['powershell', 'ps1', 'pwsh'],
    load: async () => StreamLanguage.define(powerShell),
  }),
];

const cssVarTheme = EditorView.theme({
  '&': {
    backgroundColor: 'var(--cm-bg)',
    color: 'var(--cm-fg)',
    height: '100%',
    fontSize: '13.5px',
    fontFamily: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', Consolas, monospace",
  },
  '.cm-scroller': {
    overflow: 'auto',
    fontFamily: 'inherit',
    lineHeight: '1.65',
  },
  '.cm-content': {
    padding: '16px 20px',
    caretColor: 'var(--cm-caret)',
  },
  '.cm-cursor, .cm-dropCursor': {
    borderLeftColor: 'var(--cm-caret)',
    borderLeftWidth: '2px',
  },
  '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': {
    backgroundColor: 'var(--cm-selection) !important',
  },
  '.cm-activeLine': {
    backgroundColor: 'var(--cm-active-line, rgba(255, 255, 255, 0.03))',
  },
  '.cm-gutters': {
    backgroundColor: 'var(--cm-gutter-bg, var(--cm-bg))',
    color: 'var(--cm-comment)',
    borderRight: '1px solid var(--border-subtle)',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'var(--cm-active-line, rgba(255, 255, 255, 0.05))',
    color: 'var(--cm-fg)',
  },
  '.cm-panels': {
    backgroundColor: 'var(--bg-surface)',
    color: 'var(--fg)',
    borderBottom: '1px solid var(--border-subtle)',
  },
  '.cm-panels input, .cm-panels button': {
    fontSize: '12px',
  },
  '.cm-searchMatch': {
    backgroundColor: 'rgba(241, 250, 140, 0.28)',
    outline: '1px solid rgba(241, 250, 140, 0.5)',
  },
  '.cm-searchMatch.cm-searchMatch-selected': {
    backgroundColor: 'rgba(255, 184, 108, 0.45)',
  },
  '&.cm-focused .cm-matchingBracket': {
    backgroundColor: 'var(--cm-selection)',
    outline: '1px solid var(--cm-link)',
    color: 'var(--cm-fg)',
  },
  '&.cm-focused .cm-nonmatchingBracket': {
    backgroundColor: 'rgba(255, 85, 85, 0.25)',
    outline: '1px solid #ff5555',
  },
  '.cm-no-wrap-table-line': {
    whiteSpace: 'pre !important',
  },
});

const cssVarHighlightStyle = HighlightStyle.define([
  { tag: t.heading, color: 'var(--cm-heading)', fontWeight: '700' },
  { tag: [t.heading1, t.heading2, t.heading3], color: 'var(--cm-heading)', fontWeight: '700' },
  { tag: [t.strong], color: 'var(--cm-strong)', fontWeight: '700' },
  { tag: [t.emphasis], color: 'var(--cm-em)', fontStyle: 'italic' },
  { tag: [t.link, t.url], color: 'var(--cm-link)', textDecoration: 'underline' },
  { tag: [t.monospace, t.string], color: 'var(--cm-code)' },
  { tag: [t.quote], color: 'var(--cm-quote, var(--cm-comment))', fontStyle: 'italic' },
  { tag: [t.comment, t.meta], color: 'var(--cm-comment)' },
  { tag: [t.keyword, t.operatorKeyword, t.controlKeyword], color: 'var(--cm-keyword)', fontWeight: '600' },
  { tag: [t.bool, t.number, t.atom], color: 'var(--cm-heading)' },
  { tag: [t.propertyName, t.attributeName], color: 'var(--cm-table)' },
  { tag: [t.processingInstruction, t.contentSeparator], color: 'var(--cm-table)' },
  { tag: [t.list], color: 'var(--cm-list, var(--cm-keyword))' },
  { tag: [t.invalid], color: '#ff5555' },
]);

function computeCursorStatus(state) {
  const sel = state.selection;
  const main = sel.main;
  const lineObj = state.doc.lineAt(main.head);
  const selectedLength = sel.ranges.reduce((acc, r) => acc + Math.abs(r.to - r.from), 0);
  return {
    line: lineObj.number,
    col: main.head - lineObj.from + 1,
    selectedLength,
    cursorCount: sel.ranges.length,
  };
}

const ptBrPhrases = EditorState.phrases.of({
  'Go to line': 'Ir para linha',
  go: 'Ir',
  Find: 'Buscar',
  Replace: 'Substituir',
  next: 'próxima',
  previous: 'anterior',
  all: 'todas',
  'match case': 'maiúsc./minúsc.',
  'by word': 'palavra inteira',
  replace: 'substituir',
  'replace all': 'substituir todas',
  close: 'fechar',
  'current match': 'ocorrência atual',
  'on line': 'na linha',
  'replaced match on line $': 'ocorrência substituída na linha $',
  'replaced $ matches': '$ ocorrências substituídas',
  regexp: 'regex',
});

function createEditor(container, options = {}) {
  const {
    doc = '',
    onChange = null,
    onScroll = null,
    onPaste = null,
    onKeyDown = null,
    onSelectionChange = null,
    wrapMode = 'total',
    focusMode = false,
  } = options;

  let currentWrapMode = wrapMode || 'total';
  let currentFocusMode = Boolean(focusMode);
  let suppressChange = false;
  const wrapCompartment = new Compartment();
  const focusModeCompartment = new Compartment();

  function buildExtensions() {
    return [
      ptBrPhrases,
      EditorState.allowMultipleSelections.of(true),
      EditorView.contentAttributes.of({ spellcheck: 'true', autocorrect: 'on' }),
      lineNumbers(),
      codeFolding({ placeholderText: '⋯' }),
      foldGutter(),
      foldService.of(bracketSectionFoldService),
      history(),
      drawSelection(),
      rectangularSelection(),
      crosshairCursor(),
      highlightActiveLine(),
      highlightSelectionMatches(),
      bracketMatching(),
      closeBrackets(),
      search({ top: true }),
      markdown({ base: markdownLanguage, codeLanguages }),
      syntaxHighlighting(cssVarHighlightStyle),
      cssVarTheme,
      wrapCompartment.of(getWrapExtensions(currentWrapMode)),
      focusModeCompartment.of(getFocusExtensions(currentFocusMode)),
      Prec.highest(
        EditorView.domEventHandlers({
          paste(event, view) {
            if (typeof onPaste === 'function') {
              return Boolean(onPaste(event, view));
            }
            return false;
          },
          keydown(event, view) {
            if (typeof onKeyDown === 'function') {
              return Boolean(onKeyDown(event, view));
            }
            return false;
          },
        })
      ),
      keymap.of([
        { key: 'Mod-d', run: selectNextOccurrence, preventDefault: true },
        { key: 'Ctrl-Shift-z', run: redo, preventDefault: true },
        { key: 'Ctrl-Shift-Z', run: redo, preventDefault: true },
        { key: 'End', run: cursorLineEnd, preventDefault: true },
        { key: 'Shift-End', run: selectLineEnd, preventDefault: true },
        ...closeBracketsKeymap,
        ...foldKeymap,
        ...searchKeymap,
        ...defaultKeymap,
        ...historyKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged && !suppressChange && typeof onChange === 'function') {
          onChange(update.state.doc.toString());
        }
        if ((update.selectionSet || update.docChanged) && typeof onSelectionChange === 'function') {
          onSelectionChange(computeCursorStatus(update.state));
        }
      }),
    ];
  }

  const initialState = EditorState.create({
    doc: String(doc || ''),
    extensions: buildExtensions(),
  });

  const view = new EditorView({
    state: initialState,
    parent: container,
  });

  if (typeof onScroll === 'function') {
    view.scrollDOM.addEventListener('scroll', () => onScroll());
  }

  function clampPos(pos) {
    const len = view.state.doc.length;
    const n = Number(pos) || 0;
    return Math.max(0, Math.min(len, n));
  }

  const controller = {
    view,
    getValue() {
      return view.state.doc.toString();
    },
    setValue(text, { resetHistory = false } = {}) {
      const nextText = String(text ?? '');
      if (resetHistory) {
        const nextState = EditorState.create({
          doc: nextText,
          extensions: buildExtensions(),
        });
        suppressChange = true;
        try {
          view.setState(nextState);
        } finally {
          suppressChange = false;
        }
        return;
      }
      if (view.state.doc.toString() === nextText) return;
      suppressChange = true;
      try {
        view.dispatch({
          changes: { from: 0, to: view.state.doc.length, insert: nextText },
        });
      } finally {
        suppressChange = false;
      }
    },
    getSelection() {
      const sel = view.state.selection.main;
      return { start: sel.from, end: sel.to };
    },
    getCursorStatus() {
      return computeCursorStatus(view.state);
    },
    setSelection(from, to) {
      const a = clampPos(from);
      const b = clampPos(to ?? from);
      view.dispatch({
        selection: { anchor: a, head: b },
        scrollIntoView: false,
      });
    },
    replaceSelection(text) {
      const sel = view.state.selection.main;
      const insert = normalizeNewlines(text);
      view.dispatch({
        changes: { from: sel.from, to: sel.to, insert },
        selection: { anchor: sel.from + insert.length },
        userEvent: 'input',
        scrollIntoView: true,
      });
    },
    replaceRange(from, to, text) {
      const a = clampPos(from);
      const b = clampPos(to);
      const insert = normalizeNewlines(text);
      view.dispatch({
        changes: { from: a, to: b, insert },
        selection: { anchor: a + insert.length },
        userEvent: 'input',
      });
    },
    applyFullUpdate(newText, selStart, selEnd) {
      const rawText = String(newText ?? '');
      const nextText = normalizeNewlines(rawText);
      const maxLen = nextText.length;
      const mapOffset = (pos) => {
        const clampedRaw = Math.max(0, Math.min(rawText.length, Number(pos) || 0));
        return Math.max(0, Math.min(maxLen, normalizeNewlines(rawText.slice(0, clampedRaw)).length));
      };
      const a = mapOffset(selStart);
      const b = mapOffset(selEnd ?? selStart);
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: nextText },
        selection: { anchor: a, head: b },
        userEvent: 'input',
      });
    },
    scrollToLine(lineIndex) {
      const lineNum = Math.max(1, Math.min(view.state.doc.lines, (Number(lineIndex) || 0) + 1));
      const line = view.state.doc.line(lineNum);
      view.dispatch({
        selection: { anchor: line.from, head: line.to },
        effects: EditorView.scrollIntoView(line.from, { y: 'start', yMargin: 24 }),
      });
      view.focus();
    },
    scrollToLineTop(lineIndex) {
      const lineNum = Math.max(1, Math.min(view.state.doc.lines, (Number(lineIndex) || 0) + 1));
      const line = view.state.doc.line(lineNum);
      const block = view.lineBlockAt(line.from);
      view.scrollDOM.scrollTop = block.top;
    },
    getTopVisibleLine() {
      const block = view.lineBlockAtHeight(view.scrollDOM.scrollTop);
      return view.state.doc.lineAt(block.from).number - 1;
    },
    getScrollTop() {
      return view.scrollDOM.scrollTop;
    },
    setScrollTop(top) {
      view.scrollDOM.scrollTop = Number(top) || 0;
    },
    getScrollMetrics() {
      return {
        scrollTop: view.scrollDOM.scrollTop,
        scrollHeight: view.scrollDOM.scrollHeight,
        clientHeight: view.scrollDOM.clientHeight,
      };
    },
    setWrapMode(mode) {
      currentWrapMode = mode === 'none' || mode === 'tables' ? mode : 'total';
      view.dispatch({
        effects: wrapCompartment.reconfigure(getWrapExtensions(currentWrapMode)),
      });
      view.requestMeasure();
    },
    getWrapMode() {
      return currentWrapMode;
    },
    setFocusMode(enabled) {
      currentFocusMode = Boolean(enabled);
      view.dispatch({
        effects: focusModeCompartment.reconfigure(getFocusExtensions(currentFocusMode)),
      });
    },
    getFocusMode() {
      return currentFocusMode;
    },
    saveViewState() {
      return {
        editorState: view.state,
        scrollTop: view.scrollDOM.scrollTop,
        cursorPos: {
          start: view.state.selection.main.from,
          end: view.state.selection.main.to,
        },
      };
    },
    restoreViewState(saved, fallbackDoc = '', fallbackCursor = null, fallbackScrollTop = 0) {
      suppressChange = true;
      try {
        if (saved && saved.editorState) {
          view.setState(saved.editorState);
          view.dispatch({
            effects: [
              wrapCompartment.reconfigure(getWrapExtensions(currentWrapMode)),
              focusModeCompartment.reconfigure(getFocusExtensions(currentFocusMode)),
            ],
          });
          view.scrollDOM.scrollTop = saved.scrollTop || 0;
        } else {
          const docText = String(fallbackDoc ?? '');
          const len = docText.length;
          const a = Math.max(0, Math.min(len, Number(fallbackCursor?.start) || 0));
          const b = Math.max(0, Math.min(len, Number(fallbackCursor?.end ?? a) || 0));
          const nextState = EditorState.create({
            doc: docText,
            selection: { anchor: a, head: b },
            extensions: buildExtensions(),
          });
          view.setState(nextState);
          view.scrollDOM.scrollTop = Number(fallbackScrollTop) || 0;
        }
      } finally {
        suppressChange = false;
      }
      if (typeof onSelectionChange === 'function') {
        onSelectionChange(computeCursorStatus(view.state));
      }
    },
    focus() {
      view.focus();
    },
    destroy() {
      view.destroy();
    },
  };

  return controller;
}

window.ToolboxCodeEditor = {
  createEditor,
  DRACULA_DEFAULTS,
  bracketSectionFoldService,
};
