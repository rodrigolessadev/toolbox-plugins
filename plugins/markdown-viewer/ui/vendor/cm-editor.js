/**
 * CodeMirror 6 wrapper offline para o plugin markdown-viewer.
 * Compilado via esbuild em ui/vendor/codemirror.bundle.js -> window.ToolboxCodeEditor.
 */
import { Compartment, EditorState, RangeSetBuilder } from '@codemirror/state';
import {
  Decoration,
  EditorView,
  ViewPlugin,
  drawSelection,
  highlightActiveLine,
  keymap,
  lineNumbers,
} from '@codemirror/view';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import { highlightSelectionMatches, search, searchKeymap } from '@codemirror/search';
import {
  HighlightStyle,
  LanguageDescription,
  syntaxHighlighting,
} from '@codemirror/language';
import { markdown, markdownLanguage } from '@codemirror/lang-markdown';
import { sql } from '@codemirror/lang-sql';
import { json } from '@codemirror/lang-json';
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
  keyword: '#ff79c6',
};

const TABLE_LINE_RE = /^\s*\|/;

function buildTableDecorations(view) {
  const builder = new RangeSetBuilder();
  const lineDeco = Decoration.line({ class: 'cm-no-wrap-table-line' });
  const seen = new Set();

  for (const { from, to } of view.visibleRanges) {
    let pos = from;
    while (pos <= to) {
      const line = view.state.doc.lineAt(pos);
      if (!seen.has(line.number)) {
        seen.add(line.number);
        if (TABLE_LINE_RE.test(line.text)) {
          builder.add(line.from, line.from, lineDeco);
        }
      }
      if (line.to >= to) break;
      pos = line.to + 1;
    }
  }
  return builder.finish();
}

const tableNoWrapPlugin = ViewPlugin.fromClass(
  class {
    constructor(view) {
      this.decorations = buildTableDecorations(view);
    }
    update(update) {
      if (update.docChanged || update.viewportChanged) {
        this.decorations = buildTableDecorations(update.view);
      }
    }
  },
  {
    decorations: (v) => v.decorations,
  }
);

function getWrapExtensions(mode) {
  if (mode === 'none') return [];
  if (mode === 'tables') return [EditorView.lineWrapping, tableNoWrapPlugin];
  return [EditorView.lineWrapping];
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
  { tag: [t.quote], color: 'var(--cm-comment)', fontStyle: 'italic' },
  { tag: [t.comment, t.meta], color: 'var(--cm-comment)' },
  { tag: [t.keyword, t.operatorKeyword, t.controlKeyword], color: 'var(--cm-keyword)', fontWeight: '600' },
  { tag: [t.bool, t.number, t.atom], color: 'var(--cm-heading)' },
  { tag: [t.propertyName, t.attributeName], color: 'var(--cm-table)' },
  { tag: [t.processingInstruction, t.contentSeparator], color: 'var(--cm-table)' },
  { tag: [t.list], color: 'var(--cm-keyword)' },
  { tag: [t.invalid], color: '#ff5555' },
]);

function createEditor(container, options = {}) {
  const {
    doc = '',
    onChange = null,
    onScroll = null,
    onPaste = null,
    onKeyDown = null,
    wrapMode = 'total',
  } = options;

  let currentWrapMode = wrapMode || 'total';
  let suppressChange = false;
  const wrapCompartment = new Compartment();

  function buildExtensions() {
    return [
      lineNumbers(),
      history(),
      drawSelection(),
      highlightActiveLine(),
      highlightSelectionMatches(),
      search({ top: true }),
      markdown({ base: markdownLanguage, codeLanguages }),
      syntaxHighlighting(cssVarHighlightStyle),
      cssVarTheme,
      wrapCompartment.of(getWrapExtensions(currentWrapMode)),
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
      }),
      keymap.of([...searchKeymap, ...defaultKeymap, ...historyKeymap]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged && !suppressChange && typeof onChange === 'function') {
          onChange(update.state.doc.toString());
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
      const insert = String(text ?? '');
      view.dispatch({
        changes: { from: sel.from, to: sel.to, insert },
        selection: { anchor: sel.from + insert.length },
        userEvent: 'input',
        scrollIntoView: true,
      });
    },
    applyFullUpdate(newText, selStart, selEnd) {
      const nextText = String(newText ?? '');
      const len = nextText.length;
      const a = Math.max(0, Math.min(len, Number(selStart) || 0));
      const b = Math.max(0, Math.min(len, Number(selEnd ?? selStart) || 0));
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
    },
    getWrapMode() {
      return currentWrapMode;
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
          // Garante wrapMode atual mesmo após restaurar state antigo
          view.dispatch({
            effects: wrapCompartment.reconfigure(getWrapExtensions(currentWrapMode)),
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
};
