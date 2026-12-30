/**
 * CodeMirror 6 wrapper offline para o plugin stract-json.
 * Syntax highlighting JSON + folding + busca pt-BR + navegação Ln/Col + tokens --cm-*.
 * Compilado via esbuild em ui/vendor/codemirror.bundle.js -> window.StractJsonCodeEditor.
 */
import { Compartment, EditorState, Prec, RangeSetBuilder } from '@codemirror/state';
import {
  Decoration,
  EditorView,
  ViewPlugin,
  drawSelection,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
} from '@codemirror/view';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import {
  highlightSelectionMatches,
  search,
  searchKeymap,
  selectNextOccurrence,
} from '@codemirror/search';
import {
  HighlightStyle,
  bracketMatching,
  codeFolding,
  foldGutter,
  foldKeymap,
  syntaxHighlighting,
} from '@codemirror/language';
import { closeBrackets, closeBracketsKeymap } from '@codemirror/autocomplete';
import { json } from '@codemirror/lang-json';
import { tags as t } from '@lezer/highlight';

const DRACULA_DEFAULTS = {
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
};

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

const cssVarTheme = EditorView.theme({
  '&': {
    backgroundColor: 'var(--cm-bg)',
    color: 'var(--cm-fg)',
    height: '100%',
    width: '100%',
    fontSize: '12.5px',
    fontFamily: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', Consolas, monospace",
  },
  '.cm-scroller': {
    overflow: 'auto',
    fontFamily: 'inherit',
    lineHeight: '1.55',
  },
  '.cm-content': {
    padding: '10px 12px',
    caretColor: 'var(--cm-accent)',
  },
  '.cm-cursor, .cm-dropCursor': {
    borderLeftColor: 'var(--cm-accent)',
    borderLeftWidth: '2px',
  },
  '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': {
    backgroundColor: 'var(--cm-selection, rgba(68, 71, 90, 0.75)) !important',
  },
  '.cm-activeLine': {
    backgroundColor: 'var(--cm-active-line, rgba(255, 255, 255, 0.04))',
  },
  '.cm-gutters': {
    backgroundColor: 'var(--cm-gutter-bg, var(--cm-bg))',
    color: 'var(--cm-gutter)',
    borderRight: '1px solid var(--border-subtle)',
    userSelect: 'none',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'var(--cm-active-line, rgba(255, 255, 255, 0.06))',
    color: 'var(--cm-fg)',
  },
  '.cm-foldPlaceholder': {
    backgroundColor: 'var(--bg-hover)',
    border: '1px solid var(--border)',
    color: 'var(--cm-gutter)',
    padding: '0 5px',
    borderRadius: '3px',
  },
  '.cm-panels': {
    backgroundColor: 'var(--bg-surface)',
    color: 'var(--fg)',
    borderBottom: '1px solid var(--border-subtle)',
  },
  '.cm-searchMatch': {
    backgroundColor: 'rgba(241, 250, 140, 0.25)',
    outline: '1px solid rgba(241, 250, 140, 0.5)',
  },
  '.cm-searchMatch.cm-searchMatch-selected': {
    backgroundColor: 'rgba(255, 184, 108, 0.45)',
  },
  '&.cm-focused .cm-matchingBracket': {
    backgroundColor: 'var(--cm-selection, rgba(68, 71, 90, 0.65))',
    outline: '1px solid var(--cm-accent)',
    color: 'var(--cm-fg)',
  },
  '&.cm-focused .cm-nonmatchingBracket': {
    backgroundColor: 'rgba(255, 85, 85, 0.25)',
    outline: '1px solid #ff5555',
  },
});

const cssVarHighlightStyle = HighlightStyle.define([
  { tag: [t.propertyName, t.attributeName], color: 'var(--cm-key)' },
  { tag: [t.string, t.special(t.string)], color: 'var(--cm-string)' },
  { tag: [t.number, t.integer, t.float], color: 'var(--cm-number)' },
  { tag: [t.bool, t.keyword], color: 'var(--cm-boolean)', fontWeight: '600' },
  { tag: [t.null, t.atom], color: 'var(--cm-null)', fontStyle: 'italic' },
  { tag: [t.punctuation, t.separator], color: 'var(--cm-punct)' },
  { tag: [t.comment], color: 'var(--cm-gutter)', fontStyle: 'italic' },
  { tag: [t.invalid], color: '#ff5555' },
]);

const BRACKET_MARKS = [0, 1, 2, 3, 4, 5].map((d) =>
  Decoration.mark({ class: `cm-bracket-depth-${d}` })
);
const OPEN_BRACKETS = { '{': '}', '[': ']', '(': ')' };
const CLOSE_BRACKETS = new Set(['}', ']', ')']);

function buildBracketPairDecorations(view) {
  const builder = new RangeSetBuilder();
  const doc = view.state.doc.toString();
  const stack = [];
  let inString = false;
  let escaped = false;

  for (let i = 0; i < doc.length; i++) {
    const ch = doc[i];
    if (inString) {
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
      continue;
    }
    if (OPEN_BRACKETS[ch]) {
      const depth = stack.length % 6;
      stack.push({ expected: OPEN_BRACKETS[ch], depth });
      builder.add(i, i + 1, BRACKET_MARKS[depth]);
    } else if (CLOSE_BRACKETS.has(ch)) {
      let depth = Math.max(0, stack.length - 1) % 6;
      if (stack.length > 0 && stack[stack.length - 1].expected === ch) {
        depth = stack.pop().depth;
      } else if (stack.length > 0) {
        const matchIdx = stack.findLastIndex((item) => item.expected === ch);
        if (matchIdx !== -1) {
          depth = stack[matchIdx].depth;
          stack.length = matchIdx;
        }
      }
      builder.add(i, i + 1, BRACKET_MARKS[depth]);
    }
  }
  return builder.finish();
}

const bracketPairColorizer = ViewPlugin.fromClass(
  class {
    constructor(view) {
      this.decorations = buildBracketPairDecorations(view);
    }
    update(update) {
      if (update.docChanged) {
        this.decorations = buildBracketPairDecorations(update.view);
      }
    }
  },
  { decorations: (v) => v.decorations }
);

function normalizeNewlines(text) {
  return String(text ?? '').replace(/\r\n?/g, '\n');
}

function computeCursorStatus(state) {
  const main = state.selection.main;
  const lineObj = state.doc.lineAt(main.head);
  return {
    line: lineObj.number,
    column: main.head - lineObj.from + 1,
    pos: main.head,
    selectedLength: Math.abs(main.to - main.from),
  };
}

function createEditor(container, options = {}) {
  const {
    doc = '',
    onChange = null,
    onSelectionChange = null,
    onKeyDown = null,
    useJsonLanguage = true,
    readOnly = false,
  } = options;

  let suppressChange = false;
  let currentReadOnly = Boolean(readOnly);
  const languageCompartment = new Compartment();
  const readOnlyCompartment = new Compartment();

  function getLanguageExtension(enableJson) {
    return enableJson ? json() : [];
  }

  function buildExtensions() {
    return [
      ptBrPhrases,
      EditorState.allowMultipleSelections.of(true),
      EditorView.contentAttributes.of({ spellcheck: 'false', autocorrect: 'off' }),
      lineNumbers(),
      highlightActiveLineGutter(),
      codeFolding({ placeholderText: '⋯' }),
      foldGutter(),
      history(),
      drawSelection(),
      highlightActiveLine(),
      highlightSelectionMatches(),
      bracketMatching(),
      closeBrackets(),
      search({ top: true }),
      languageCompartment.of(getLanguageExtension(useJsonLanguage)),
      readOnlyCompartment.of(EditorState.readOnly.of(currentReadOnly)),
      syntaxHighlighting(cssVarHighlightStyle),
      bracketPairColorizer,
      cssVarTheme,
      Prec.highest(
        EditorView.domEventHandlers({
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

  const view = new EditorView({
    state: EditorState.create({
      doc: normalizeNewlines(doc),
      extensions: buildExtensions(),
    }),
    parent: container,
  });

  function clampPos(pos) {
    return Math.max(0, Math.min(view.state.doc.length, Number(pos) || 0));
  }

  return {
    view,
    getValue() {
      return view.state.doc.toString();
    },
    setValue(text, { resetHistory = false, silent = true } = {}) {
      const nextText = normalizeNewlines(text);
      if (resetHistory) {
        const nextState = EditorState.create({
          doc: nextText,
          extensions: buildExtensions(),
        });
        suppressChange = silent;
        try {
          view.setState(nextState);
        } finally {
          suppressChange = false;
        }
        return;
      }
      if (view.state.doc.toString() === nextText) return;
      suppressChange = silent;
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
    getCursorStatus() {
      return computeCursorStatus(view.state);
    },
    scrollToLineCol(line, col = 1) {
      const totalLines = view.state.doc.lines;
      const lineNum = Math.max(1, Math.min(totalLines, Number(line) || 1));
      const lineObj = view.state.doc.line(lineNum);
      const targetPos = Math.max(lineObj.from, Math.min(lineObj.to, lineObj.from + Math.max(0, (Number(col) || 1) - 1)));
      view.dispatch({
        selection: { anchor: targetPos, head: targetPos },
        effects: EditorView.scrollIntoView(targetPos, { y: 'center' }),
      });
      view.focus();
    },
    setLanguageJson(enabled) {
      view.dispatch({
        effects: languageCompartment.reconfigure(getLanguageExtension(Boolean(enabled))),
      });
    },
    setReadOnly(enabled) {
      currentReadOnly = Boolean(enabled);
      view.dispatch({
        effects: readOnlyCompartment.reconfigure(EditorState.readOnly.of(currentReadOnly)),
      });
    },
    isReadOnly() {
      return currentReadOnly;
    },
    getScrollTop() {
      return view.scrollDOM.scrollTop;
    },
    setScrollTop(top) {
      view.scrollDOM.scrollTop = Number(top) || 0;
    },
    saveViewState() {
      return {
        editorState: view.state,
        scrollTop: view.scrollDOM.scrollTop,
        cursorPos: view.state.selection.main.from,
      };
    },
    restoreViewState(saved, fallbackDoc = '', fallbackCursor = 0, fallbackScrollTop = 0) {
      suppressChange = true;
      try {
        if (saved && saved.editorState) {
          view.setState(saved.editorState);
          view.scrollDOM.scrollTop = Number(saved.scrollTop) || 0;
        } else {
          const docText = normalizeNewlines(fallbackDoc);
          const pos = Math.max(0, Math.min(docText.length, Number(fallbackCursor) || 0));
          view.setState(
            EditorState.create({
              doc: docText,
              selection: { anchor: pos, head: pos },
              extensions: buildExtensions(),
            })
          );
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
}

window.StractJsonCodeEditor = {
  createEditor,
  DRACULA_DEFAULTS,
};
