import importlib.util
import json
import subprocess
import sys
from pathlib import Path
import pytest

pytestmark = pytest.mark.plugin("markdown-viewer")

ROOT = Path(__file__).parent.parent
DOMAIN_PATH = ROOT / "plugins" / "markdown-viewer" / "domain.py"
MAIN_PATH = ROOT / "plugins" / "markdown-viewer" / "main.py"

orig_domain = sys.modules.get("domain")
try:
    spec_domain = importlib.util.spec_from_file_location("md_viewer_domain", DOMAIN_PATH)
    md_domain = importlib.util.module_from_spec(spec_domain)
    spec_domain.loader.exec_module(md_domain)

    spec_main = importlib.util.spec_from_file_location("md_viewer_main", MAIN_PATH)
    md_main = importlib.util.module_from_spec(spec_main)
    spec_main.loader.exec_module(md_main)
finally:
    if orig_domain is not None:
        sys.modules["domain"] = orig_domain
    else:
        sys.modules.pop("domain", None)


def test_analyze_markdown():
    sample = """# Título Principal

Texto com várias palavras para análise.

## Subtítulo

- Item 1
- Item 2

```python
print("hello world")
```
"""
    stats = md_domain.analyze_markdown(sample)
    assert stats["heading_count"] == 2
    assert stats["line_count"] > 5
    assert stats["word_count"] > 10
    assert stats["code_block_count"] == 1
    assert stats["read_time_min"] >= 1


def test_read_and_save_markdown_file(tmp_path: Path):
    test_file = tmp_path / "teste.md"
    content = "# Documento de Teste\n\nConteúdo salvo com sucesso."

    res_save = md_domain.save_markdown_file(str(test_file), content)
    assert res_save["success"] is True
    assert res_save["filename"] == "teste.md"

    res_read = md_domain.read_markdown_file(str(test_file))
    assert res_read["success"] is True
    assert res_read["content"] == content
    assert res_read["stats"]["heading_count"] == 1


def test_read_markdown_file_errors():
    res_none = md_domain.read_markdown_file("")
    assert res_none["success"] is False

    res_not_found = md_domain.read_markdown_file("caminho_inexistente_12345.md")
    assert res_not_found["success"] is False


def test_export_html_document():
    doc = md_domain.export_html_document("Meu Relatório", "<h1>Título</h1><p>Parágrafo</p>")
    assert "<!DOCTYPE html>" in doc
    assert "<title>Meu Relatório</title>" in doc
    assert "<h1>Título</h1>" in doc


def test_file_text_icon_and_taskbar_helper():
    icon_path = md_domain.FILE_TEXT_ICON_PATH
    assert icon_path.exists()
    assert icon_path.suffix == ".ico"
    assert icon_path.stat().st_size > 0

    res = md_domain.set_window_taskbar_icon(icon_path=icon_path, hwnd=None)
    assert isinstance(res, bool)


def test_markdown_viewer_api(tmp_path: Path):
    api = md_main.MarkdownViewerApi()
    test_file = tmp_path / "api_test.md"

    res_save = api.save_file(str(test_file), "Conteúdo API")
    assert res_save["success"] is True

    res_read = api.read_file(str(test_file))
    assert res_read["success"] is True
    assert res_read["content"] == "Conteúdo API"

    res_stats = api.analyze_text("# Teste")
    assert res_stats["success"] is True
    assert res_stats["stats"]["heading_count"] == 1

    res_info = api.get_file_info(str(test_file))
    assert res_info["success"] is True
    assert res_info["exists"] is True
    assert "mtime" in res_info

    res_ver = api.get_plugin_version()
    assert res_ver["success"] is True
    assert "version" in res_ver

    res_title = api.set_window_title("Teste — Visualizador de Markdown v1.6.1")
    assert res_title["success"] is True


def test_markdown_viewer_ui_tab_elements():
    ui_html = ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html"
    ui_js = ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js"
    ui_css = ROOT / "plugins" / "markdown-viewer" / "ui" / "style.css"

    assert ui_html.exists()
    assert ui_js.exists()
    assert ui_css.exists()

    html_content = ui_html.read_text(encoding="utf-8")
    assert 'id="tabBarContainer"' in html_content
    assert 'id="tabsList"' in html_content
    assert 'id="btnNewTab"' in html_content
    assert 'id="tabContextMenu"' in html_content
    assert 'id="modalCloseConfirm"' in html_content
    assert 'id="pluginVersionBadge"' in html_content

    js_content = ui_js.read_text(encoding="utf-8")
    assert "createTab" in js_content
    assert "activateTab" in js_content
    assert "handleCloseTab" in js_content
    assert "openOrFocusFile" in js_content
    assert "handleSaveAllFiles" in js_content
    assert "handleTabContextMenu" in js_content
    assert "tabBarContainer.addEventListener('dblclick'" in js_content
    assert "document.title =" in js_content
    assert "set_window_title" in js_content

    css_content = ui_css.read_text(encoding="utf-8")
    assert ".tab-bar-container" in css_content
    assert ".tab-item" in css_content
    assert ".tab-close-btn" in css_content
    assert ".tab-context-menu" in css_content
    assert ".modal-overlay" in css_content


def test_analyze_markdown_indented_code_blocks():
    sample = """# Teste Indentação

Texto explicativo.

  ```java
  CompanyEntity company = companyRepository.findOneOrFail(employee.getEmployer().getId());
  dto.employeeData.consistBudget = remunerationConfigRepository.getConsistBudgetByCompany(company.getHeadquarter());
  ```

Outro trecho com tis:

    ~~~python
    def calculate():
        return 42
    ~~~
"""
    stats = md_domain.analyze_markdown(sample)
    assert stats["heading_count"] == 1
    assert stats["code_block_count"] == 2
    assert stats["word_count"] > 10


def test_markdown_viewer_ui_text_selection_and_indented_code_parser():
    ui_css = ROOT / "plugins" / "markdown-viewer" / "ui" / "style.css"
    ui_parser = ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor" / "marked_parser.js"
    ui_html = ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html"
    shared_parser = ROOT / "packages" / "shared-markdown" / "src" / "parser.js"

    assert ui_css.exists()
    assert ui_parser.exists()
    assert ui_html.exists()
    assert shared_parser.exists()

    css_content = ui_css.read_text(encoding="utf-8")
    assert ".preview-pane" in css_content
    assert "user-select: text;" in css_content
    assert "-webkit-user-select: text;" in css_content
    assert ".preview-content *" in css_content

    # Confirma que marked_parser consome o componente compartilhado sem duplicação de regras
    parser_content = ui_parser.read_text(encoding="utf-8")
    assert "ToolboxMarkdown" in parser_content
    assert "getShared" in parser_content

    # Confirma que o parser compartilhado oficial unifica suporte a cercas com atributos e blocos indentados
    shared_content = shared_parser.read_text(encoding="utf-8")
    assert "openCodeMatch" in shared_content
    assert "codeIndentLen" in shared_content
    assert "codeFenceChar" in shared_content
    assert "closeFencePattern" in shared_content
    assert "isIndentedCodeStart" in shared_content

    html_content = ui_html.read_text(encoding="utf-8")
    assert "?v=" in html_content
    assert "markdown-field.js" in html_content
    assert "markdown-field.css" in html_content


def test_markdown_viewer_consumes_shared_markdown_package():
    """Valida requisitos da Issue #229: dependência no package.json e integração compartilhada."""
    pkg_json = ROOT / "plugins" / "markdown-viewer" / "package.json"
    assert pkg_json.exists(), "plugins/markdown-viewer/package.json deve existir"

    import json
    data = json.loads(pkg_json.read_text(encoding="utf-8"))
    assert data.get("name") == "@toolbox-plugins/markdown-viewer"
    assert "dependencies" in data
    assert "@toolbox-plugins/shared-markdown" in data["dependencies"]



def test_dynamic_tab_title_helpers():
    ui_js = ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js"
    assert ui_js.exists()
    js_content = ui_js.read_text(encoding="utf-8")

    assert "extractFirstMarkdownTitle" in js_content
    assert "sanitizeHeadingText" in js_content
    assert "getTabDisplayName" in js_content
    assert "getSuggestedFilename" in js_content


def test_analyze_markdown_pure_indented_code_blocks():
    sample = """# Documento com Código Indentado

Parágrafo explicativo.

    def process_data(item):
        return item * 2

Outro texto após código.

- Item de Lista 1
  ```sql -- busca avancada
  SELECT id, nome FROM clientes WHERE status = 'ativo';
  ```
- Item de Lista 2
"""
    stats = md_domain.analyze_markdown(sample)
    assert stats["heading_count"] == 1
    assert stats["code_block_count"] == 2
    assert stats["line_count"] > 10


def test_markdown_viewer_local_assets_and_gfm_rendering():
    """
    Valida a resolução da Issue #254:
    1. Presença dos bundles locais (vendor/markdown-field.js e vendor/markdown-field.css) em plugins/markdown-viewer/ui/.
    2. Referência local a eles no index.html sem depender de ../../.
    3. marked_parser.js resolve o bundle compartilhado e parseia Markdown com suporte a TOC e GFM.
    4. Execução de script Node.js demonstrando que parseMarkdown retorna html rico e toc estruturado, sem disparar o fallback <pre class="tb-pre"><code>.
    """
    import subprocess

    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    vendor_dir = ui_dir / "vendor"
    js_file = vendor_dir / "markdown-field.js"
    css_file = vendor_dir / "markdown-field.css"
    parser_file = vendor_dir / "marked_parser.js"

    assert js_file.exists(), "vendor/markdown-field.js deve existir no markdown-viewer"
    assert css_file.exists(), "vendor/markdown-field.css deve existir no markdown-viewer"
    assert js_file.stat().st_size > 10000, "vendor/markdown-field.js deve ser o bundle autossuficiente completo"
    assert css_file.stat().st_size > 2000, "vendor/markdown-field.css deve conter as regras de estilo"

    html_content = (ui_dir / "index.html").read_text(encoding="utf-8")
    assert 'href="vendor/markdown-field.css"' in html_content, "index.html deve importar vendor/markdown-field.css localmente"
    assert 'src="vendor/markdown-field.js"' in html_content, "index.html deve importar vendor/markdown-field.js localmente"

    # Executa teste com Node.js usando o marked_parser.js para garantir que não cai no fallback de texto puro
    node_test_script = f"""
    const path = require('path');
    const parser = require('{parser_file.as_posix()}');
    const sample = '# Capitulo 1\\n\\nTexto explicativo com **negrito** e `código inline`.\\n\\n## Secao 1.1\\n\\n- [x] Item Concluido\\n- [ ] Item Pendente\\n\\n```javascript\\nconst a = 1;\\n```\\n\\n| Col 1 | Col 2 |\\n|---|---|\\n| A | B |';
    const result = parser.parseMarkdown(sample, {{ highlight: true }});

    if (!result || !result.html) {{
      throw new Error('Resultado nulo de parseMarkdown');
    }}
    if (result.html.startsWith('<pre class="tb-pre"><code>')) {{
      throw new Error('parseMarkdown caiu no fallback de texto puro: ' + result.html);
    }}
    if (!result.html.includes('tb-heading') || !result.html.includes('tb-task-checkbox') || !result.html.includes('tb-code-block') || !result.html.includes('tb-table')) {{
      throw new Error('Elementos GFM essenciais ausentes no HTML: ' + result.html);
    }}
    if (!result.toc || result.toc.length !== 2) {{
      throw new Error('TOC incorreto: ' + JSON.stringify(result.toc));
    }}
    console.log('OK');
    """
    res = subprocess.run(["node", "-e", node_test_script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, f"Erro ao executar marked_parser no bundle: {res.stderr}"
    assert "OK" in res.stdout


def test_markdown_viewer_nested_ordered_and_unordered_lists():
    """
    Valida a Issue #264:
    1. Listas ordenadas aninhadas (1. Teste -> 4 espaços -> 1. Teste1).
    2. Listas não-ordenadas aninhadas (* Item -> 4 espaços -> * Subitem).
    3. Checklists aninhados.
    """
    import subprocess
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    vendor_js = ui_dir / "vendor" / "markdown-field.js"
    assert vendor_js.exists()

    script = f"""
    const {{ parseMarkdown }} = require('{vendor_js.as_posix()}');

    // 1. Listas ordenadas aninhadas
    const sampleOrdered = '1. Teste\\n    1. Teste1\\n        1. Teste2\\n2. Volta ao Nivel 1';
    const resOrdered = parseMarkdown(sampleOrdered);
    if (!resOrdered.html.includes('<ol class="tb-list tb-ordered-list">')) {{
      throw new Error('Tag <ol class="tb-list tb-ordered-list"> não encontrada: ' + resOrdered.html);
    }}
    // Contagem de tags <ol> deve indicar aninhamento multinível
    const olOpens = (resOrdered.html.match(/<ol/g) || []).length;
    const olCloses = (resOrdered.html.match(/<\\/ol>/g) || []).length;
    if (olOpens < 3 || olCloses < 3) {{
      throw new Error('Falha no aninhamento de listas ordenadas: opens=' + olOpens + ', closes=' + olCloses);
    }}

    // 2. Listas não-ordenadas aninhadas
    const sampleUnordered = '* Item 1\\n  * Subitem 1\\n    * Subsubitem 1';
    const resUnordered = parseMarkdown(sampleUnordered);
    const ulOpens = (resUnordered.html.match(/<ul/g) || []).length;
    const ulCloses = (resUnordered.html.match(/<\\/ul>/g) || []).length;
    if (ulOpens < 3 || ulCloses < 3) {{
      throw new Error('Falha no aninhamento de listas não-ordenadas: opens=' + ulOpens + ', closes=' + ulCloses);
    }}

    // 3. Checklists aninhados
    const sampleTask = '- [ ] Tarefa Pai\\n    - [x] Subtarefa 1\\n    - [ ] Subtarefa 2';
    const resTask = parseMarkdown(sampleTask);
    if (!resTask.html.includes('tb-task-list') || !resTask.html.includes('tb-task-checkbox')) {{
      throw new Error('Checklist não renderizou tags de tarefa: ' + resTask.html);
    }}

    console.log('SUCCESS_NESTED_LISTS');
    """
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, f"Erro nos testes de parsing de lista aninhada:\n{res.stderr}"
    assert "SUCCESS_NESTED_LISTS" in res.stdout


def test_markdown_viewer_list_css_hierarchy():
    """
    Valida a Issue #264:
    1. style.css possui lower-roman para ol ol e lower-alpha para ol ol ol.
    2. style.css possui circle para ul ul e square para ul ul ul.
    3. markdown-field.css possui regras correspondentes.
    """
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    style_css = (ui_dir / "style.css").read_text(encoding="utf-8")
    vendor_css = (ui_dir / "vendor" / "markdown-field.css").read_text(encoding="utf-8")

    # style.css
    assert "lower-roman" in style_css
    assert "lower-alpha" in style_css
    assert "circle" in style_css
    assert "square" in style_css
    assert ".preview-content ol ol" in style_css
    assert ".preview-content ol ol ol" in style_css

    # vendor/markdown-field.css
    assert "lower-roman" in vendor_css
    assert "lower-alpha" in vendor_css
    assert "circle" in vendor_css
    assert "square" in vendor_css


def test_markdown_viewer_version_sync():
    """
    Valida a sincronização dinâmica de versão do markdown-viewer entre plugin.json, package.json, index.html e catalog.json.
    """
    p_dir = ROOT / "plugins" / "markdown-viewer"
    plugin_data = json.loads((p_dir / "plugin.json").read_text(encoding="utf-8"))
    package_data = json.loads((p_dir / "package.json").read_text(encoding="utf-8"))
    html_content = (p_dir / "ui" / "index.html").read_text(encoding="utf-8")
    catalog_data = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    cat_entry = next(p for p in catalog_data["plugins"] if p["id"] == "markdown-viewer")

    version = plugin_data["version"]
    assert version
    assert package_data["version"] == version
    assert cat_entry["version"] == version
    assert f"v{version}" in html_content


def _run_node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout.strip())


def test_fix_pipe_delimited_table_and_fenced_guard():
    app_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const code = fs.readFileSync({json.dumps(app_js)}, 'utf-8');
    const ctx = {{
      window: {{}},
      document: {{ addEventListener: () => {{}} }},
      console,
    }};
    vm.createContext(ctx);
    vm.runInContext(code, ctx);

    const raw = [
      'id |enum_external_modules|',
      '------------------------------------|---------------------|',
      '66118362-565c-461f-a4fe-21ef21e974ec|ADM_DE_PESSOAL |',
      '786f159b-809c-4b98-a35b-4187e93380a5|HAS_OCR |',
    ].join('\\n');

    const res1 = ctx.fixPipeDelimitedTable(raw);
    const res2 = ctx.fixPipeDelimitedTable(res1.text);
    const mixed = ctx.fixPipeDelimitedTable('|col1|col2|\\n---|---\\n|a|b|');
    const twoLine = ctx.fixPipeDelimitedTable('col1|col2\\n---|---');
    const largeLines = ['a|b|c', '---|---|---'];
    for (let i = 0; i < 120; i++) largeLines.push(`r${{i}}|v${{i}}|x${{i}}`);
    const largeRes = ctx.fixPipeDelimitedTable(largeLines.join('\\n'));
    const shellCmd = ctx.fixPipeDelimitedTable('ls | grep foo\\na || b');

    const insideFence = ctx.isInsideFencedCodeBlock(['```sql', 'id | name', '---|---', '```'], 2);
    const outsideFence = ctx.isInsideFencedCodeBlock(['```sql', 'SELECT 1;', '```', 'id | name'], 3);

    console.log(JSON.stringify({{
      res1, res2, mixed, twoLine,
      largeChanged: largeRes.changed,
      largeLineCount: largeRes.text.split('\\n').length,
      shellChanged: shellCmd.changed,
      insideFence, outsideFence
    }}));
    """
    out = _run_node(script)
    assert out["res1"]["changed"] is True
    expected_lines = [
        "|id |enum_external_modules|",
        "|------------------------------------|---------------------|",
        "|66118362-565c-461f-a4fe-21ef21e974ec|ADM_DE_PESSOAL |",
        "|786f159b-809c-4b98-a35b-4187e93380a5|HAS_OCR |",
    ]
    assert out["res1"]["text"].split("\n") == expected_lines
    assert out["res2"]["changed"] is False
    assert out["mixed"]["changed"] is True
    assert out["mixed"]["text"] == "|col1|col2|\n|---|---\n|a|b|"
    assert out["twoLine"]["changed"] is True
    assert out["twoLine"]["text"] == "|col1|col2\n|---|---"
    assert out["largeChanged"] is True
    assert out["largeLineCount"] == 122
    assert out["shellChanged"] is False
    assert out["insideFence"] is True
    assert out["outsideFence"] is False


def test_editor_toolbar_ui_and_code_block_insertion():
    ui_html = (ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html").read_text(encoding="utf-8")
    ui_css = (ROOT / "plugins" / "markdown-viewer" / "ui" / "style.css").read_text(encoding="utf-8")
    app_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()

    assert 'id="editorToolbar"' in ui_html
    for action in ("h1", "h2", "h3", "ul", "ol", "task", "quote", "callout-note", "link", "image", "hr", "table", "details", "inline-code"):
        assert f'data-insert-action="{action}"' in ui_html
    assert 'id="btnQuickSqlBlock"' in ui_html
    assert 'id="btnCodeBlockDropdown"' in ui_html
    assert ".editor-toolbar" in ui_css
    assert ".layout-reader .editor-toolbar" in ui_css

    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const code = fs.readFileSync({json.dumps(app_js)}, 'utf-8');

    const mockTextarea = {{
      value: '',
      selectionStart: 0,
      selectionEnd: 0,
      focus: () => {{}},
      setSelectionRange: (s, e) => {{
        mockTextarea.selectionStart = s;
        mockTextarea.selectionEnd = e;
      }},
      setRangeText: (text, start, end, mode) => {{
        mockTextarea.value = mockTextarea.value.substring(0, start) + text + mockTextarea.value.substring(end);
        const pos = start + text.length;
        mockTextarea.selectionStart = pos;
        mockTextarea.selectionEnd = pos;
      }},
    }};

    const ctx = {{
      window: {{}},
      document: {{
        addEventListener: () => {{}},
        getElementById: (id) => (id === 'editorTextarea' ? mockTextarea : null),
        querySelectorAll: () => [],
      }},
      getActiveTab: () => null,
      console,
    }};
    vm.createContext(ctx);
    vm.runInContext(code, ctx);

    // 1) insertCodeBlock sem seleção
    ctx.insertCodeBlock('sql');
    const emptySql = mockTextarea.value;
    const emptySqlCursor = mockTextarea.selectionStart;

    // 2) insertCodeBlock envolvendo seleção no meio de um documento
    mockTextarea.value = 'Antes\\nSELECT * FROM users;\\nDepois';
    mockTextarea.selectionStart = 6;
    mockTextarea.selectionEnd = 27;
    ctx.insertCodeBlock('sql');
    const wrappedSql = mockTextarea.value;

    // 3) insertCodeBlock com crases aninhadas usa ~~~~
    mockTextarea.value = '```js\\nconsole.log(1)\\n```';
    mockTextarea.selectionStart = 0;
    mockTextarea.selectionEnd = mockTextarea.value.length;
    ctx.insertCodeBlock('markdown');
    const nestedFence = mockTextarea.value;

    // 4) applyEditorInsert para H1
    mockTextarea.value = '';
    mockTextarea.selectionStart = 0;
    mockTextarea.selectionEnd = 0;
    ctx.applyEditorInsert({{ before: '# ', after: '', placeholder: 'Título Principal', block: true }});
    const h1Text = mockTextarea.value;

    console.log(JSON.stringify({{
      langs: ctx.window.CODE_BLOCK_LANGUAGES.map(l => l.id),
      emptySql,
      emptySqlCursor,
      wrappedSql,
      nestedFence,
      h1Text,
    }}));
    """
    out = _run_node(script)
    assert out["langs"] == ["sql", "json", "xml", "yaml", "javascript", "powershell", "bash", "log", "text", ""]
    assert out["emptySql"] == "```sql\n\n```"
    assert out["emptySqlCursor"] == len("```sql\n")
    assert out["wrappedSql"] == "Antes\n```sql\nSELECT * FROM users;\n```\nDepois"
    assert out["nestedFence"].startswith("~~~~markdown\n")
    assert out["nestedFence"].endswith("\n~~~~")
    assert out["h1Text"] == "# Título Principal"


def test_parser_details_table_and_extended_syntax_highlighting():
    field_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor" / "markdown-field.js").as_posix()
    parser_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor" / "marked_parser.js").as_posix()
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const fieldCode = fs.readFileSync({json.dumps(field_js)}, 'utf-8');
    const parserCode = fs.readFileSync({json.dumps(parser_js)}, 'utf-8');
    const win = {{}};
    const ctx = {{ window: win, globalThis: win, console }};
    vm.createContext(ctx);
    vm.runInContext(fieldCode, ctx);
    vm.runInContext(parserCode, ctx);

    const md = [
      '|id |enum_external_modules|',
      '|------------------------------------|---------------------|',
      '|66118362-565c-461f-a4fe-21ef21e974ec|ADM_DE_PESSOAL |',
      '',
      '<details>',
      '<summary>Clique para expandir</summary>',
      '',
      '**Texto interno**',
      '',
      '</details>',
      '',
      '```xml',
      '<user id="1">Alice</user>',
      '```',
      '',
      '```yaml',
      'enabled: true # comment',
      '```',
      '',
      '```bash',
      'echo $HOME',
      '```',
      '',
      '```powershell',
      'Get-Process $name',
      '```',
      '',
      '```log',
      '2026-12-03T16:00:00Z ERROR Falha critica',
      '```',
    ].join('\\n');

    const res = ctx.window.parseMarkdown(md);
    console.log(JSON.stringify(res));
    """
    out = _run_node(script)
    html = out["html"]
    assert "<th>id</th><th>enum<em>external</em>modules</th>" in html
    assert "<td>66118362-565c-461f-a4fe-21ef21e974ec</td><td>ADM<em>DE</em>PESSOAL</td>" in html
    assert "<details><summary>Clique para expandir</summary>" in html
    assert "<strong>Texto interno</strong>" in html
    assert 'tok-keyword">&lt;user</span>' in html
    assert 'tok-key">enabled</span>:' in html
    assert 'tok-key">$HOME</span>' in html
    assert 'tok-keyword">Get-Process</span>' in html
    assert 'tok-keyword">ERROR</span>' in html


def test_smart_editor_lists_and_ordered_paren_preview():
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    lists_js = (ui_dir / "editor-lists.js").as_posix()
    field_js = (ui_dir / "vendor" / "markdown-field.js").as_posix()
    parser_js = (ui_dir / "vendor" / "marked_parser.js").as_posix()

    index_html = (ui_dir / "index.html").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    assert "editor-lists.js" in index_html
    assert "handleListEnter" in app_js
    assert "handleListTab" in app_js
    assert "handleListPaste" in app_js
    assert "renumberOrderedLists" in app_js

    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const win = {{}};
    const ctx = {{ window: win, globalThis: win, console }};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync({json.dumps(lists_js)}, 'utf-8'), ctx);
    vm.runInContext(fs.readFileSync({json.dumps(field_js)}, 'utf-8'), ctx);
    vm.runInContext(fs.readFileSync({json.dumps(parser_js)}, 'utf-8'), ctx);

    const EL = win.EditorLists;

    // 1) Enter em lista não ordenada, task list e ordenada ('.' e ')')
    const ulEnter = EL.handleListEnter('- Item 1', 8, 8);
    const taskEnter = EL.handleListEnter('- [x] Feito', 11, 11);
    const olMidEnter = EL.handleListEnter('1. Primeiro segundo', 11, 11);
    const olParenEnter = EL.handleListEnter('1) Passo A\\n2) Passo C', 10, 10);

    // 2) Enter em item vazio: subnível faz outdent, raiz encerra lista
    const emptySub = EL.handleListEnter('1. Pai\\n  1. ', 13, 13);
    const emptyRoot = EL.handleListEnter('- Item\\n- ', 9, 9);

    // 3) Tab e Shift+Tab com renumeração e seleção multilinha
    const tabIndent = EL.handleListTab('1. A\\n2. B\\n3. C', 5, 5, false);
    const tabOutdent = EL.handleListTab(tabIndent.text, 7, 7, true);
    const multiTab = EL.handleListTab('- A\\n- B\\n- C', 0, 11, false);

    // 4) Renumeração após remoção de item intermediário
    const renum = EL.renumberOrderedLists('1. A\\n3. C\\n4. D', 1);

    // 5) Paste multilinha dentro de lista existente
    const pasted = EL.handleListPaste('1. Primeiro\\n2. ', 14, 14, '- Sub A\\n  - Sub A1\\n- Sub B');

    // 6) Não interfere dentro de bloco de código cercado
    const fencedEnter = EL.handleListEnter('```md\\n- item\\n```', 12, 12);

    // 7) Preview renderiza listas '1) '
    const previewRes = win.parseMarkdown('1) Um\\n2) Dois\\n\\n```txt\\n1) literal\\n```');

    console.log(JSON.stringify({{
      ulEnter, taskEnter, olMidEnter, olParenEnter,
      emptySub, emptyRoot,
      tabIndent, tabOutdent, multiTab,
      renum, pasted, fencedEnter,
      previewHtml: previewRes.html,
    }}));
    """
    out = _run_node(script)
    assert out["ulEnter"]["handled"] is True
    assert out["ulEnter"]["text"] == "- Item 1\n- "
    assert out["taskEnter"]["text"] == "- [x] Feito\n- [ ] "
    assert out["olMidEnter"]["text"] == "1. Primeiro\n2.  segundo"
    assert out["olParenEnter"]["text"] == "1) Passo A\n2) \n3) Passo C"

    assert out["emptySub"]["handled"] is True
    assert out["emptySub"]["text"] == "1. Pai\n2. "
    assert out["emptyRoot"]["handled"] is True
    assert out["emptyRoot"]["text"] == "- Item\n"

    assert out["tabIndent"]["text"] == "1. A\n  1. B\n2. C"
    assert out["tabOutdent"]["text"] == "1. A\n2. B\n3. C"
    assert out["multiTab"]["text"] == "  - A\n  - B\n  - C"

    assert out["renum"]["changed"] is True
    assert out["renum"]["text"] == "1. A\n2. C\n3. D"

    assert out["pasted"]["handled"] is True
    assert out["pasted"]["text"] == "1. Primeiro\n- Sub A\n  - Sub A1\n- Sub B"

    assert out["fencedEnter"]["handled"] is False
    assert '<ol class="tb-list tb-ordered-list">' in out["previewHtml"]
    assert "<li>Um</li>" in out["previewHtml"]
    assert "<li>Dois</li>" in out["previewHtml"]
    assert "1) literal" in out["previewHtml"]


def test_preview_sanitization_and_copy_button_markup():
    field_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor" / "markdown-field.js").as_posix()
    parser_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor" / "marked_parser.js").as_posix()
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const win = {{}};
    const ctx = {{ window: win, globalThis: win, console }};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync({json.dumps(field_js)}, 'utf-8'), ctx);
    vm.runInContext(fs.readFileSync({json.dumps(parser_js)}, 'utf-8'), ctx);

    const md = [
      '```python',
      'print("fenced")',
      '```',
      '',
      '    indented_call()',
      '',
      '<details>',
      '<summary>Detalhes</summary>',
      '',
      '```sql',
      'SELECT 1;',
      '```',
      '',
      '</details>',
    ].join('\\n');

    const res = win.parseMarkdown(md, {{ highlight: true }});
    const indentedRes = win.parseMarkdown('    indented_call()', {{ highlight: true }});
    console.log(JSON.stringify({{ html: res.html, indentedHtml: indentedRes.html }}));
    """
    out = _run_node(script)
    html = out["html"]
    indented_html = out["indentedHtml"]
    assert html.count("tb-code-block") == 2
    assert html.count("tb-btn-copy-code") == 2
    assert "tb-code-block code-block-wrapper" in indented_html
    assert "tb-btn-copy-code" in indented_html
    assert "onclick=" not in html.lower()
    assert "onclick=" not in indented_html.lower()


def _build_copy_code_vm_harness(body_js: str, copy_success: bool = True) -> dict:
    app_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const code = fs.readFileSync({json.dumps(app_js)}, 'utf-8');

    function makeClassList(initial = []) {{
      const set = new Set(initial);
      return {{
        add: (...cls) => cls.forEach(c => set.add(c)),
        remove: (...cls) => cls.forEach(c => set.delete(c)),
        contains: (c) => set.has(c),
        toArray: () => Array.from(set),
      }};
    }}

    const timers = [];
    const clearedIds = [];
    let nextTimerId = 1;
    const copiedPayloads = [];
    const renderIconTargets = [];
    const previewListeners = {{}};
    const toastEl = {{ textContent: '', classList: makeClassList() }};
    const previewContent = {{
      addEventListener: (ev, cb) => {{ previewListeners[ev] = cb; }},
    }};

    const win = {{
      addEventListener: () => {{}},
      renderIcons: (target) => {{ renderIconTargets.push(target || null); }},
      pywebview: {{
        api: {{
          copy_text: async (txt) => {{
            copiedPayloads.push(txt);
            return {{ success: {str(copy_success).lower()} }};
          }},
        }},
      }},
    }};

    const ctx = {{
      window: win,
      navigator: {{}},
      document: {{
        addEventListener: () => {{}},
        getElementById: (id) => {{
          if (id === 'previewContent') return previewContent;
          if (id === 'toast') return toastEl;
          return null;
        }},
        querySelectorAll: () => [],
        createElement: () => ({{
          style: {{}},
          setAttribute: () => {{}},
          focus: () => {{}},
          select: () => {{}},
        }}),
        body: {{ appendChild: () => {{}}, removeChild: () => {{}}, classList: makeClassList() }},
      }},
      setTimeout: (fn, delay) => {{
        const id = nextTimerId++;
        timers.push({{ id, fn, delay, cleared: false }});
        return id;
      }},
      clearTimeout: (id) => {{
        clearedIds.push(id);
        const t = timers.find(item => item.id === id);
        if (t) t.cleared = true;
      }},
      setInterval: () => 0,
      setImmediate,
      console,
    }};
    vm.createContext(ctx);
    vm.runInContext(code, ctx);

    (async () => {{
      {body_js}
    }})().catch(err => {{
      console.error(err);
      process.exit(1);
    }});
    """
    return _run_node(script)


@pytest.mark.parametrize(
    ("scenario", "wrapper_selector", "code_text", "click_child"),
    [
        ("fenced_button", ".tb-code-block", "const x = 42;", False),
        ("fenced_child_span", ".tb-code-block", "SELECT * FROM users;", True),
        ("indented_button", ".code-block-wrapper", "def ok():\n    return True", False),
    ],
)
def test_preview_copy_code_delegation_and_block_types(scenario, wrapper_selector, code_text, click_child):
    body_js = f"""
    ctx.setupEventListeners();
    const origHtml = '<svg></svg><span class="tb-copy-label">Copiar</span>';
    const codeElem = {{ innerText: {json.dumps(code_text)}, textContent: {json.dumps(code_text)} }};
    const wrapper = {{
      querySelector: (sel) => (sel === 'pre code, code' ? codeElem : null),
    }};
    const btn = {{
      innerHTML: origHtml,
      dataset: {{}},
      classList: makeClassList(),
      closest: (sel) => {{
        if (sel.includes('.tb-btn-copy-code') || sel.includes('.btn-copy-code')) return btn;
        if (sel.includes({json.dumps(wrapper_selector)})) return wrapper;
        return null;
      }},
    }};
    const childTarget = {{
      closest: (sel) => (sel.includes('.tb-btn-copy-code') ? btn : null),
    }};
    let prevented = false;
    await previewListeners.click({{
      target: { 'childTarget' if click_child else 'btn' },
      closest: undefined,
      preventDefault: () => {{ prevented = true; }},
    }});
    await new Promise(r => setImmediate(r));

    const copiedInnerHtml = btn.innerHTML;
    const copiedClasses = btn.classList.toArray();
    const timer = timers.find(t => t.delay === 1500);
    if (timer) timer.fn();

    console.log(JSON.stringify({{
      scenario: {json.dumps(scenario)},
      prevented,
      copiedPayloads,
      copiedInnerHtml,
      copiedClasses,
      renderIconCount: renderIconTargets.length,
      firstRenderWasBtn: renderIconTargets[0] === btn,
      restoredHtml: btn.innerHTML,
      restoredClasses: btn.classList.toArray(),
      hasOrigHtmlDataset: Object.prototype.hasOwnProperty.call(btn.dataset, 'origHtml'),
    }}));
    """
    out = _build_copy_code_vm_harness(body_js, copy_success=True)
    assert out["prevented"] is True
    assert out["copiedPayloads"] == [code_text]
    assert "Copiado!" in out["copiedInnerHtml"]
    assert "copied" in out["copiedClasses"]
    assert "tb-copied" in out["copiedClasses"]
    assert out["renderIconCount"] == 2
    assert out["firstRenderWasBtn"] is True
    assert out["restoredHtml"] == '<svg></svg><span class="tb-copy-label">Copiar</span>'
    assert out["restoredClasses"] == []
    assert out["hasOrigHtmlDataset"] is False


def test_copy_code_rapid_double_click_preserves_original_html():
    body_js = """
    const origHtml = '<svg></svg><span class="tb-copy-label">Copiar</span>';
    const codeElem = { innerText: 'echo 1', textContent: 'echo 1' };
    const wrapper = { querySelector: () => codeElem };
    const btn = {
      innerHTML: origHtml,
      dataset: {},
      classList: makeClassList(),
      closest: () => wrapper,
    };

    await ctx.copyCode(btn);
    const savedOrigAfterFirst = btn.dataset.origHtml;
    await ctx.copyCode(btn);
    const savedOrigAfterSecond = btn.dataset.origHtml;

    const resetTimers = timers.filter(t => t.delay === 1500);
    resetTimers[1].fn();

    console.log(JSON.stringify({
      savedOrigAfterFirst,
      savedOrigAfterSecond,
      origHtml,
      clearedIds,
      firstTimerId: resetTimers[0].id,
      restoredHtml: btn.innerHTML,
      restoredClasses: btn.classList.toArray(),
    }));
    """
    out = _build_copy_code_vm_harness(body_js, copy_success=True)
    assert out["savedOrigAfterFirst"] == out["origHtml"]
    assert out["savedOrigAfterSecond"] == out["origHtml"]
    assert out["firstTimerId"] in out["clearedIds"]
    assert out["restoredHtml"] == out["origHtml"]
    assert out["restoredClasses"] == []


def test_copy_code_failure_shows_error_toast_and_css_alignment():
    body_js = """
    const origHtml = '<svg></svg><span class="tb-copy-label">Copiar</span>';
    const codeElem = { innerText: 'fail', textContent: 'fail' };
    const wrapper = { querySelector: () => codeElem };
    const btn = {
      innerHTML: origHtml,
      dataset: {},
      classList: makeClassList(),
      closest: () => wrapper,
    };

    await ctx.copyCode(btn);

    console.log(JSON.stringify({
      btnHtml: btn.innerHTML,
      btnClasses: btn.classList.toArray(),
      toastText: toastEl.textContent,
      toastClasses: toastEl.classList.toArray(),
    }));
    """
    out = _build_copy_code_vm_harness(body_js, copy_success=False)
    assert out["btnHtml"] == '<svg></svg><span class="tb-copy-label">Copiar</span>'
    assert out["btnClasses"] == []
    assert out["toastText"] == "Não foi possível copiar o código."
    assert "show" in out["toastClasses"]

    style_css = (ROOT / "plugins" / "markdown-viewer" / "ui" / "style.css").read_text(encoding="utf-8")
    assert ".tb-btn-copy-code.copied" in style_css
    assert ".tb-btn-copy-code.tb-copied" in style_css


def _run_app_js_vm(body_js: str) -> dict:
    app_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync({json.dumps(app_js)}, 'utf8');
    const ctx = {{
      window: {{}},
      document: {{
        addEventListener() {{}},
        getElementById() {{ return null; }},
        querySelectorAll() {{ return []; }},
        documentElement: {{ setAttribute() {{}}, style: {{ setProperty() {{}}, removeProperty() {{}} }} }},
      }},
      localStorage: {{ getItem() {{ return null; }}, setItem() {{}} }},
      navigator: {{}},
      console,
      setTimeout,
      clearTimeout,
      setInterval,
    }};
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);
    const window = ctx.window;
    {body_js}
    """
    return _run_node(script)


def test_convert_cbds_to_markdown_table_single_long_varchar_and_escapes():
    """Valida conversão CBDS (#314): SQL, rodapé, coluna longa (>108 chars), (NULO) e escape de pipe."""
    body_js = r"""
    const longVal = 'X'.repeat(180);
    const col1Hdr = 'id'.padEnd(10);
    const col2Hdr = 'descricao'.padEnd(257);
    const col3Hdr = 'obs';
    const ruler = '='.repeat(8) + '  ' + '='.repeat(108) + ' '.repeat(149) + '===';
    const row1 = '1'.padEnd(10) + longVal.padEnd(257) + '(NULO)';
    const row2 = '2'.padEnd(10) + 'valor|com|pipe'.padEnd(257) + 'ok';
    const raw = [
      'select * from teste',
      '',
      col1Hdr + col2Hdr + col3Hdr,
      ruler,
      row1,
      row2,
      '2 linha(s) processada(s)',
    ].join('\n');
    const res = window.convertCbdsToMarkdownTable(raw);
    console.log(JSON.stringify({ res, longValLen: longVal.length }));
    """
    out = _run_app_js_vm(body_js)
    res = out["res"]
    assert res["changed"] is True
    assert res["blockCount"] == 1
    assert "```sql\nselect * from teste\n```" in res["text"]
    assert "X" * 180 in res["text"]
    assert "(NULO)" in res["text"]
    assert r"valor\|com\|pipe" in res["text"]
    assert "*2 linha(s) processada(s)*" in res["text"]


def test_convert_cbds_multiple_blocks_and_setext_guard():
    """Valida múltiplos blocos separados por --- e ausência de falso positivo em títulos Setext."""
    body_js = r"""
    const multi = [
      'select * from t1',
      'a   b',
      '==  ==',
      '1   2',
      '1 linha(s) processada(s)',
      '---',
      'select * from t2',
      'c   d',
      '==  ==',
      '3   4',
      '1 linha(s) processada(s)',
    ].join('\n');
    const setext = 'Meu Título\n==========\n\nParágrafo normal.';
    console.log(JSON.stringify({
      multi: window.convertCbdsToMarkdownTable(multi),
      setext: window.convertCbdsToMarkdownTable(setext),
    }));
    """
    out = _run_app_js_vm(body_js)
    assert out["multi"]["changed"] is True
    assert out["multi"]["blockCount"] == 2
    assert "\n\n---\n\n" in out["multi"]["text"]
    assert out["setext"]["changed"] is False
    assert out["setext"]["blockCount"] == 0


def test_bracket_sections_toc_merging_and_fenced_guard():
    """Valida seções [######### ... #########] (#318), ordem com ATX e guarda de blocos cercados."""
    body_js = r"""
    const doc = [
      '# Introdução',
      '[######### IDENTIFICAÇÃO #########]',
      '## Detalhes',
      '```text',
      '[######### DENTRO DE BLOCO #########]',
      '```',
      '~~~md',
      '[##### DENTRO DE TIL #####]',
      '~~~',
      '[######### IMPACTO NO CLIENTE, SEVERIDADE E JUSTIFICATIVA #########]',
      '[######### DETALHAMENTO EM FORMATO PASSO A PASSO DA SITUAÇÃO NO CLIENTE #########]',
      '### Encerramento',
    ].join('\n');
    const baseToc = [
      { id: 'introducao', text: 'Introdução', level: 1 },
      { id: 'detalhes', text: 'Detalhes', level: 2 },
      { id: 'encerramento', text: 'Encerramento', level: 3 },
    ];
    const sections = window.extractBracketSections(doc);
    const merged = window.mergeTocWithBracketSections(doc, baseToc);
    console.log(JSON.stringify({ sections, merged }));
    """
    out = _run_app_js_vm(body_js)
    assert [s["text"] for s in out["sections"]] == [
        "IDENTIFICAÇÃO",
        "IMPACTO NO CLIENTE, SEVERIDADE E JUSTIFICATIVA",
        "DETALHAMENTO EM FORMATO PASSO A PASSO DA SITUAÇÃO NO CLIENTE",
    ]
    assert [m["text"] for m in out["merged"]] == [
        "Introdução",
        "IDENTIFICAÇÃO",
        "Detalhes",
        "IMPACTO NO CLIENTE, SEVERIDADE E JUSTIFICATIVA",
        "DETALHAMENTO EM FORMATO PASSO A PASSO DA SITUAÇÃO NO CLIENTE",
        "Encerramento",
    ]

    style_css = (ROOT / "plugins" / "markdown-viewer" / "ui" / "style.css").read_text(encoding="utf-8")
    assert ".toc-level-5" in style_css
    assert ".toc-level-6" in style_css
    assert ".toc-item-section" in style_css


def test_list_directory_tree_filtering_sorting_and_ignores(tmp_path: Path):
    """Valida Explorador de Arquivos (#317): filtros md_only, ordenação e diretórios ignorados."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guia.md").write_text("# Guia", encoding="utf-8")
    (tmp_path / "alpha.txt").write_text("texto", encoding="utf-8")
    (tmp_path / "zeta.md").write_text("# Zeta", encoding="utf-8")
    (tmp_path / "Beta.MD").write_text("# Beta", encoding="utf-8")
    (tmp_path / "binario.exe").write_bytes(b"mz")
    for ignored in (".git", "node_modules", "__pycache__", "dist", ".venv", "venv"):
        d = tmp_path / ignored
        d.mkdir()
        (d / "ignorado.md").write_text("# Ignorado", encoding="utf-8")

    res_md = md_domain.list_directory_tree(str(tmp_path), md_only=True)
    assert res_md["success"] is True
    names_md = [n["name"] for n in res_md["tree"]]
    assert names_md == ["docs", "Beta.MD", "zeta.md"]
    assert res_md["tree"][0]["type"] == "dir"
    assert [c["name"] for c in res_md["tree"][0]["children"]] == ["guia.md"]

    res_all = md_domain.list_directory_tree(str(tmp_path), md_only=False)
    assert res_all["success"] is True
    names_all = [n["name"] for n in res_all["tree"]]
    assert names_all == ["docs", "alpha.txt", "Beta.MD", "zeta.md"]

    assert md_domain.list_directory_tree("")["success"] is False
    assert md_domain.list_directory_tree(str(tmp_path / "inexistente"))["success"] is False
    assert md_domain.list_directory_tree(str(tmp_path / "zeta.md"))["success"] is False


def test_codemirror6_bundle_dracula_wrap_modes_and_explorer_ui():
    """Valida bundle offline CM6, tema Dracula customizável, botões Total/Tabelas e Explorador na UI."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    bundle = ui_dir / "vendor" / "codemirror.bundle.js"
    wrapper = ui_dir / "vendor" / "cm-editor.js"
    assert bundle.is_file() and bundle.stat().st_size > 100_000
    assert wrapper.is_file()

    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    assert "vendor/codemirror.bundle.js" in html
    assert "https://cdn." not in html and "https://unpkg.com" not in html
    assert 'id="btnWrapTotal"' in html
    assert 'id="btnWrapTables"' in html
    assert 'id="editorThemeSelect"' in html
    assert 'id="modalEditorTheme"' in html
    assert 'id="btnOpenFolder"' in html
    assert 'id="fileExplorerPane"' in html
    assert 'id="sidebarSplitter"' in html
    assert 'id="tocPane"' in html

    for var_name in (
        "--cm-bg", "--cm-fg", "--cm-selection", "--cm-caret",
        "--cm-heading", "--cm-link", "--cm-code", "--cm-strong",
        "--cm-em", "--cm-table", "--cm-comment", "--cm-keyword",
    ):
        assert var_name in css
    assert ".cm-no-wrap-table-line" in css
    assert '[data-editor-theme="dracula"]' in css


def test_cbds_modal_sample_detection_options_async_and_paste_guard():
    """Valida #320: looksLikeCbdsSample, keepSql/keepFooter, chunks async, cancelamento, guarda de tamanho e UI."""
    body_js = r"""
    const longVal = 'Z'.repeat(160);
    const col1Hdr = 'id'.padEnd(10);
    const col2Hdr = 'descricao'.padEnd(257);
    const col3Hdr = 'obs';
    const ruler = '='.repeat(8) + '  ' + '='.repeat(108) + ' '.repeat(149) + '===';
    const sampleCbds = [
      'select * from teste_modal',
      col1Hdr + col2Hdr + col3Hdr,
      ruler,
      '1'.padEnd(10) + longVal.padEnd(257) + '(NULO)',
      '2'.padEnd(10) + 'ok'.padEnd(257) + 'ok',
      '2 linha(s) processada(s)',
    ].join('\n');

    const bigLines = ['select * from big', 'a   b', '==  =='];
    for (let i = 0; i < 510; i++) bigLines.push(String(i).padEnd(4) + 'val');
    const bigCbds = bigLines.join('\n');

    const setext = 'Meu Título\n==========\n\nTexto comum.';
    const plain = 'apenas texto normal sem tabela';

    const noSqlNoFooter = window.convertCbdsToMarkdownTable(sampleCbds, { keepSql: false, keepFooter: false });

    const runAsync = async () => {
      const progressEvents = [];
      const asyncRes = await window.convertCbdsToMarkdownTableAsync(sampleCbds, {
        keepSql: true,
        keepFooter: true,
        chunkSize: 1,
        onProgress: (ev) => progressEvents.push(ev),
        isCancelled: () => false,
      });

      let calls = 0;
      const cancelledRes = await window.convertCbdsToMarkdownTableAsync(sampleCbds, {
        chunkSize: 1,
        isCancelled: () => (++calls > 1),
      });

      console.log(JSON.stringify({
        isCbdsPos: window.looksLikeCbdsSample(sampleCbds),
        isCbdsSetext: window.looksLikeCbdsSample(setext),
        isCbdsPlain: window.looksLikeCbdsSample(plain),
        maxChars: window.CBDS_AUTO_PASTE_MAX_CHARS,
        maxLines: window.CBDS_AUTO_PASTE_MAX_LINES,
        noSqlNoFooter,
        asyncRes,
        progressCount: progressEvents.length,
        cancelled: cancelledRes.cancelled,
        bigLinesLen: bigLines.length,
      }));
    };
    runAsync();
    """
    out = _run_app_js_vm(body_js)
    assert out["isCbdsPos"] is True
    assert out["isCbdsSetext"] is False
    assert out["isCbdsPlain"] is False
    assert out["maxChars"] == 1_500_000
    assert out["maxLines"] == 500

    assert "```sql" not in out["noSqlNoFooter"]["text"]
    assert "linha(s) processada(s)" not in out["noSqlNoFooter"]["text"]
    assert "Z" * 160 in out["noSqlNoFooter"]["text"]

    assert out["asyncRes"]["changed"] is True
    assert out["asyncRes"]["cancelled"] is False
    assert "Z" * 160 in out["asyncRes"]["text"]
    assert "```sql" in out["asyncRes"]["text"]
    assert "*2 linha(s) processada(s)*" in out["asyncRes"]["text"]
    assert out["progressCount"] >= 3
    assert out["cancelled"] is True

    # Valida guarda de tamanho e bloco cercado no handleEditorPaste
    paste_js = r"""
    let toasts = [];
    const mockEl = {
      value: '',
      selectionStart: 0,
      selectionEnd: 0,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
    };
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const ctx = {
      window: {},
      document: {
        addEventListener() {},
        getElementById(id) { return id === 'editorTextarea' || id === 'toast' ? mockEl : null; },
        createElement() { return { type: '', className: '', textContent: '', addEventListener() {} }; },
        querySelectorAll() { return []; },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {},
      console,
      setTimeout: () => 1,
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);
    const origToast = ctx.window.showToast;
    ctx.window.showToast = (m, a) => toasts.push({ m, hasAction: Boolean(a) });

    // 1. Acima do limite de linhas -> bloqueia e oferece ação
    const lines = ['select * from big', 'a   b', '==  =='];
    for (let i = 0; i < 505; i++) lines.push(i + '   x');
    const bigText = lines.join('\n');
    let preventedBig = false;
    const handledBig = ctx.window.handleEditorPaste({
      clipboardData: { getData: () => bigText },
      preventDefault: () => { preventedBig = true; },
    });

    // 2. Dentro de bloco cercado -> ignora e avisa
    mockEl.value = '```text\n';
    mockEl.selectionStart = mockEl.selectionEnd = mockEl.value.length;
    const smallCbds = 'a   b\n==  ==\n1   2';
    let preventedFence = false;
    const handledFence = ctx.window.handleEditorPaste({
      clipboardData: { getData: () => smallCbds },
      preventDefault: () => { preventedFence = true; },
    });

    console.log(JSON.stringify({ handledBig, preventedBig, handledFence, preventedFence, toasts }));
    """.replace("APP_JS_PATH", json.dumps((ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()))
    # Substituir captura do toast interno de showToast via mockEl.textContent se necessário
    paste_out = _run_node(paste_js)
    assert paste_out["handledBig"] is True
    assert paste_out["preventedBig"] is True
    assert paste_out["handledFence"] is False
    assert paste_out["preventedFence"] is False

    # Valida elementos HTML, CSS e cache-busting ?v=1.9.0
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    for el_id in (
        'id="btnOpenCbdsModal"',
        'id="modalCbdsConverter"',
        'id="cbdsRawInput"',
        'id="btnCbdsPasteClipboard"',
        'id="cbdsKeepSql"',
        'id="cbdsKeepFooter"',
        'id="cbdsProgressWrap"',
        'id="cbdsProgressFill"',
        'id="cbdsProgressLabel"',
        'id="cbdsModalError"',
        'id="btnCbdsProcess"',
        'id="btnCbdsCancel"',
        'id="btnCbdsClose"',
    ):
        assert el_id in html
    plugin_version = json.loads((ui_dir.parent / "plugin.json").read_text(encoding="utf-8"))["version"]
    assert "?v=1.8.1" not in html
    assert f"app.js?v={plugin_version}" in html
    assert f"codemirror.bundle.js?v={plugin_version}" in html
    assert ".cbds-modal-card" in css
    assert ".cbds-progress-fill" in css
    assert ".toast-action-btn" in css

    # Valida cbds.txt real (se presente no workspace) continua dentro do limite de auto-paste
    cbds_sample = ROOT.parent / ".issues" / "toolbox-plugins" / "concluido" / "cbds.txt"
    if cbds_sample.is_file():
        raw_cbds = cbds_sample.read_text(encoding="utf-8")
        assert len(raw_cbds) <= 1_500_000
        assert len(raw_cbds.splitlines()) <= 500


def test_cm6_brackets_languages_folding_scroll_multicursor_and_focus():
    """Valida #322, #323, #325, #326 e #327 no wrapper CM6, bundle offline, HTML e CSS."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    wrapper = (ui_dir / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    bundle = ui_dir / "vendor" / "codemirror.bundle.js"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # #322: bracketMatching, closeBrackets e linguagens extras
    assert "bracketMatching()" in wrapper
    assert "closeBrackets()" in wrapper
    assert "closeBracketsKeymap" in wrapper
    for lang in ("sql", "json", "python", "javascript", "typescript", "xml", "html", "yaml", "css", "shell", "powershell"):
        assert f"name: '{lang}'" in wrapper
    assert bundle.is_file() and bundle.stat().st_size > 200_000

    # #323: Code Folding + seções [#####...
    assert "foldGutter()" in wrapper
    assert "foldKeymap" in wrapper
    assert "bracketSectionFoldService" in wrapper
    assert ".cm-foldGutter" in css
    assert ".cm-foldPlaceholder" in css

    # #325: scroll sync por linha
    assert "getTopVisibleLine()" in wrapper
    assert "scrollToLineTop(" in wrapper
    assert "buildPreviewLineMap" in app_js
    assert "isSyncingScroll" in app_js

    # #326: multi-cursor Ctrl+D e status bar Ln X, Col Y
    assert "allowMultipleSelections" in wrapper
    assert "selectNextOccurrence" in wrapper
    assert "Mod-d" in wrapper
    assert 'id="statCursor"' in html
    assert "updateCursorStatus" in app_js

    # #327: destaque de tabelas GFM e Modo Foco
    assert "cm-table-header-line" in wrapper and ".cm-table-header-line" in css
    assert "cm-table-sep-line" in wrapper and ".cm-table-sep-line" in css
    assert "setFocusMode(" in wrapper
    assert 'id="btnFocusMode"' in html
    assert ".cm-focus-mode" in css


def test_gfm_table_formatter_alignments_escapes_and_limits():
    """Valida #324: splitGfmRow com pipe escapado, alinhamentos e limites de segurança."""
    body_js = r"""
    const row = window.splitGfmRow('| a \\| b | c | d |');
    const aligned = window.formatGfmTableBlock([
      '| Nome | Idade | Nota |',
      '| :--- | :---: | ---: |',
      '| Ana | 28 | 9.5 |',
      '| Alexandre | 7 | 10 |',
    ]);
    const wideCols = Array.from({ length: 31 }, (_, i) => 'c' + i);
    const tooWide = window.formatGfmTableBlock([
      '| ' + wideCols.join(' | ') + ' |',
      '| ' + wideCols.map(() => '---').join(' | ') + ' |',
      '| ' + wideCols.map(() => 'v').join(' | ') + ' |',
    ]);
    const manyRows = ['| a | b |', '| --- | --- |'];
    for (let i = 0; i < 1005; i++) manyRows.push('| 1 | 2 |');
    const tooManyCells = window.formatGfmTableBlock(manyRows);
    console.log(JSON.stringify({ row, aligned, tooWide, tooManyCells }));
    """
    out = _run_app_js_vm(body_js)
    assert out["row"] == [r"a \| b", "c", "d"]
    assert out["aligned"]["formatted"] is True
    lines = out["aligned"]["text"].splitlines()
    assert lines[0] == "| Nome      | Idade | Nota |"
    assert lines[1] == "| :-------- | :---: | ---: |"
    assert lines[2] == "| Ana       | 28    | 9.5  |"
    assert lines[3] == "| Alexandre | 7     | 10   |"

    assert out["tooWide"]["formatted"] is False
    assert out["tooWide"]["reason"] == "too_many_cols"
    assert out["tooManyCells"]["formatted"] is False
    assert out["tooManyCells"]["reason"] == "too_many_cells"

    html = (ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="btnFormatTable"' in html


def test_editor_theme_import_export_and_color_sanitization():
    """Valida #328: isSafeCssColor, stripJsonCommentsAndTrailingCommas, Toolbox JSON e VS Code JSONC."""
    body_js = r"""
    const safeChecks = {
      hex3: window.isSafeCssColor('#fff'),
      hex6: window.isSafeCssColor('#282a36'),
      hex8: window.isSafeCssColor('#282a36cc'),
      rgb: window.isSafeCssColor('rgb(40, 42, 54)'),
      rgba: window.isSafeCssColor('rgba(40, 42, 54, 0.85)'),
      badUrl: window.isSafeCssColor('url(javascript:alert(1))'),
      badInj: window.isSafeCssColor('#fff; background: red'),
      badExpr: window.isSafeCssColor('expression(alert(1))'),
      badEmpty: window.isSafeCssColor(''),
    };

    const nativeJson = JSON.stringify({
      name: 'Meu Dracula',
      base: 'dark',
      colors: {
        bg: '#1e1f29',
        fg: '#f8f8f2',
        heading: '#bd93f9',
        code: 'url(evil)',
      },
    });
    const nativeParsed = window.parseImportedEditorTheme(nativeJson, 'fallback');

    const vscodeJsonc = `{
      // Comentário de linha
      "name": "One Dark Pro",
      "type": "dark",
      "colors": {
        "editor.background": "#282c34",
        "editor.foreground": "#abb2bf",
        "editor.selectionBackground": "#3e4451",
        "editorCursor.foreground": "#528bff",
      },
      /* Comentário de bloco */
      "tokenColors": [
        { "scope": "markup.heading", "settings": { "foreground": "#e06c75" } },
        { "scope": ["markup.bold"], "settings": { "foreground": "#d19a66" } },
        { "scope": "markup.italic", "settings": { "foreground": "#c678dd" } },
        { "scope": "markup.underline.link", "settings": { "foreground": "#61afef" } },
        { "scope": "markup.inline.raw", "settings": { "foreground": "#98c379" } },
        { "scope": "comment", "settings": { "foreground": "#5c6370" } },
        { "scope": "keyword", "settings": { "foreground": "#c678dd" } },
      ],
    }`;
    const vscodeParsed = window.parseImportedEditorTheme(vscodeJsonc, 'fallback');

    // Reimportação (round-trip)
    const reimported = window.parseImportedEditorTheme(JSON.stringify({
      name: nativeParsed.name,
      base: nativeParsed.base,
      colors: nativeParsed.colors,
    }), 'fallback');

    let invalidThrew = false;
    try {
      window.parseImportedEditorTheme('{ "name": "vazio", "colors": { "bg": "not-a-color" } }');
    } catch (e) {
      invalidThrew = true;
    }

    console.log(JSON.stringify({ safeChecks, nativeParsed, vscodeParsed, reimported, invalidThrew }));
    """
    out = _run_app_js_vm(body_js)
    sc = out["safeChecks"]
    assert sc["hex3"] and sc["hex6"] and sc["hex8"] and sc["rgb"] and sc["rgba"]
    assert not sc["badUrl"] and not sc["badInj"] and not sc["badExpr"] and not sc["badEmpty"]

    np = out["nativeParsed"]
    assert np["source"] == "toolbox"
    assert np["colors"]["bg"] == "#1e1f29"
    assert np["colors"]["code"] == "#50fa7b"  # payload malicioso ignorado com fallback Dracula

    vp = out["vscodeParsed"]
    assert vp["source"] == "vscode"
    assert vp["colors"]["bg"] == "#282c34"
    assert vp["colors"]["fg"] == "#abb2bf"
    assert vp["colors"]["heading"] == "#e06c75"
    assert vp["colors"]["strong"] == "#d19a66"
    assert vp["colors"]["em"] == "#c678dd"
    assert vp["colors"]["link"] == "#61afef"
    assert vp["colors"]["code"] == "#98c379"
    assert vp["colors"]["comment"] == "#5c6370"
    assert vp["colors"]["keyword"] == "#c678dd"

    assert out["reimported"]["colors"] == np["colors"]
    assert out["invalidThrew"] is True

    html = (ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="inputImportTheme"' in html
    assert 'id="btnExportTheme"' in html
    assert 'id="importedThemesList"' in html
    assert 'id="importedThemeError"' in html


def test_cbds_paste_async_and_error_handling():
    """Issue #331: Ctrl+V CBDS agenda inserção via setTimeout(0) e captura erros sem silêncio."""
    js = r"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const scheduled = [];
    const errors = [];
    let inserted = null;
    const mockTa = {
      value: 'inicio fim',
      selectionStart: 7,
      selectionEnd: 7,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
      focus() {},
      setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    };
    const mockToast = {
      textContent: '',
      innerHTML: '',
      className: '',
      classList: { add() {}, remove() {}, toggle() {} },
      appendChild() {},
    };
    const ctx = {
      window: {},
      document: {
        addEventListener() {},
        getElementById(id) {
          if (id === 'editorTextarea') return mockTa;
          if (id === 'toast') return mockToast;
          return null;
        },
        createElement() { return { type: '', className: '', textContent: '', onclick: null, addEventListener() {}, appendChild() {} }; },
        querySelectorAll() { return []; },
        execCommand(cmd, ui, val) {
          if (cmd === 'insertText') { inserted = { start: mockTa.selectionStart, end: mockTa.selectionEnd, val }; return true; }
          return false;
        },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {},
      console: { warn() {}, error: (...a) => errors.push(a.join(' ')) },
      setTimeout: (fn, ms) => { scheduled.push({ fn, ms }); return scheduled.length; },
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);

    const cbdsSample = 'COD   NOME\n===   ====\n001   Teste';
    let prevented = false;
    const handled = ctx.window.handleEditorPaste({
      clipboardData: { getData: () => cbdsSample },
      preventDefault: () => { prevented = true; },
    });
    const insertedBeforeAsync = inserted;
    const scheduledCount = scheduled.length;
    const scheduledDelay = scheduled[0] ? scheduled[0].ms : -1;
    // Executa callback agendado
    if (scheduled[0]) scheduled[0].fn();
    const insertedAfterAsync = inserted;

    // Simula exceção no clipboardData -> não deve lançar, deve logar erro e notificar
    const handledErr = ctx.window.handleEditorPaste({
      clipboardData: { getData: () => { throw new Error('boom'); } },
      preventDefault() {},
    });

    console.log(JSON.stringify({
      handled,
      prevented,
      insertedBeforeAsync,
      scheduledCount,
      scheduledDelay,
      insertedAfterAsync,
      handledErr,
      errorCount: errors.length,
    }));
    """.replace("APP_JS_PATH", json.dumps((ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()))

    out = _run_node(js)
    assert out["handled"] is True
    assert out["prevented"] is True
    assert out["insertedBeforeAsync"] is None
    assert out["scheduledCount"] == 1
    assert out["scheduledDelay"] == 0
    assert out["insertedAfterAsync"] is not None
    assert out["insertedAfterAsync"]["start"] == 7
    assert "| COD" in out["insertedAfterAsync"]["val"]
    assert out["handledErr"] is False
    assert out["errorCount"] >= 1


def test_bold_italic_strike_and_context_menus():
    """Issue #333: B/I/S com toggle, Ctrl+B/Ctrl+I, menus de contexto M3 e ícones válidos."""
    import re
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")

    for snippet in (
        'data-insert-action="bold"',
        'data-insert-action="italic"',
        'data-insert-action="strike"',
        'id="tabContextMenu"',
        'id="editorContextMenu"',
        'id="previewContextMenu"',
        'id="ctxFormatTableItem"',
        'id="previewCtxFormatSection"',
    ):
        assert snippet in html, f"Elemento ausente em index.html: {snippet}"

    icons_js = (ROOT / "plugins" / "shared" / "ui" / "icons.js").read_text(encoding="utf-8")
    defined = {a or b for a, b in re.findall(r'^\s*(?:"([a-z0-9-]+)"|([a-z0-9-]+))\s*:', icons_js, flags=re.MULTILINE)}
    # Valida exclusivamente os novos menus e barra flutuante (não altera ícones legados de #tabContextMenu)
    new_sections = html[html.index('id="editorContextMenu"'):html.index('<!-- Modal de Confirmação')]
    used = set(re.findall(r'data-icon="([^"]+)"', new_sections))
    missing = used - defined
    assert not missing, f"Ícones ausentes em icons.js: {sorted(missing)}"

    js = r"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const mockTa = {
      value: 'ola mundo',
      selectionStart: 4,
      selectionEnd: 9,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
      focus() {},
      setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    };
    const ctx = {
      window: { innerWidth: 800, innerHeight: 600 },
      document: {
        addEventListener() {},
        getElementById(id) { return id === 'editorTextarea' ? mockTa : null; },
        createElement() { return { type: '', className: '', textContent: '', addEventListener() {} }; },
        querySelectorAll() { return []; },
        execCommand(cmd, ui, val) {
          if (cmd === 'insertText') {
            mockTa.value = mockTa.value.slice(0, mockTa.selectionStart) + val + mockTa.value.slice(mockTa.selectionEnd);
            mockTa.selectionEnd = mockTa.selectionStart + val.length;
            return true;
          }
          return false;
        },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {},
      console,
      setTimeout: () => 1,
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    ctx.innerWidth = 800;
    ctx.innerHeight = 600;
    vm.runInNewContext(src, ctx);

    // 1. Ctrl+B envolve e depois faz toggle removendo **
    let prevB = false;
    ctx.window.handleEditorKeyDown({ key: 'b', ctrlKey: true, shiftKey: false, altKey: false, preventDefault: () => { prevB = true; } });
    const afterBold = mockTa.value;
    mockTa.selectionStart = 4;
    mockTa.selectionEnd = 13;
    ctx.window.handleEditorKeyDown({ key: 'b', ctrlKey: true, shiftKey: false, altKey: false, preventDefault() {} });
    const afterUnbold = mockTa.value;

    // 2. Ctrl+I envolve com * e Strike com ~~
    mockTa.value = 'texto';
    mockTa.selectionStart = 0; mockTa.selectionEnd = 5;
    ctx.window.handleEditorKeyDown({ key: 'i', ctrlKey: true, shiftKey: false, altKey: false, preventDefault() {} });
    const afterItalic = mockTa.value;

    mockTa.value = 'risco';
    mockTa.selectionStart = 0; mockTa.selectionEnd = 5;
    ctx.window.applyEditorInsert(ctx.window.EDITOR_INSERT_SPECS.strike);
    const afterStrike = mockTa.value;

    // 3. *italic* não remove **bold** indevidamente
    mockTa.value = '**forte**';
    mockTa.selectionStart = 2; mockTa.selectionEnd = 7;
    ctx.window.applyEditorInsert(ctx.window.EDITOR_INSERT_SPECS.italic);
    const afterBoldThenItalic = mockTa.value;

    // 4. positionContextMenu aplica clamp dentro da viewport
    const fakeMenu = {
      style: {},
      getBoundingClientRect: () => ({ width: 220, height: 260 }),
    };
    ctx.window.positionContextMenu(fakeMenu, 790, 590);

    console.log(JSON.stringify({
      prevB,
      afterBold,
      afterUnbold,
      afterItalic,
      afterStrike,
      afterBoldThenItalic,
      clampedLeft: fakeMenu.style.left,
      clampedTop: fakeMenu.style.top,
    }));
    """.replace("APP_JS_PATH", json.dumps((ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()))

    out = _run_node(js)
    assert out["prevB"] is True
    assert out["afterBold"] == "ola **mundo**"
    assert out["afterUnbold"] == "ola mundo"
    assert out["afterItalic"] == "*texto*"
    assert out["afterStrike"] == "~~risco~~"
    assert out["afterBoldThenItalic"] == "***forte***"
    assert out["clampedLeft"] == "572px"
    assert out["clampedTop"] == "332px"


def test_reader_selection_toolbar_and_disambiguation():
    """Issue #334: barra flutuante no modo Leitor e desambiguação segura ignorando code blocks."""
    html = (ROOT / "plugins" / "markdown-viewer" / "ui" / "index.html").read_text(encoding="utf-8")
    for snippet in (
        'id="readerSelectionToolbar"',
        'data-reader-format="bold"',
        'data-reader-format="italic"',
        'data-reader-format="strike"',
        'data-reader-format="inline-code"',
        'data-reader-format="link"',
        'data-reader-format="jump-editor"',
    ):
        assert snippet in html

    js = r"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const mockTa = {
      value: '',
      selectionStart: 0,
      selectionEnd: 0,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
      focus() {},
      setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    };
    const mockToast = { textContent: '', innerHTML: '', className: '', classList: { add() {}, remove() {}, toggle() {} }, appendChild() {} };
    const ctx = {
      window: {},
      document: {
        addEventListener() {},
        getElementById(id) {
          if (id === 'editorTextarea') return mockTa;
          if (id === 'toast') return mockToast;
          return null;
        },
        createElement() { return { type: '', className: '', textContent: '', addEventListener() {} }; },
        querySelectorAll() { return []; },
        execCommand(cmd, ui, val) {
          if (cmd === 'insertText') {
            mockTa.value = mockTa.value.slice(0, mockTa.selectionStart) + val + mockTa.value.slice(mockTa.selectionEnd);
            return true;
          }
          return false;
        },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {},
      console,
      setTimeout: () => 1,
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);

    const md = [
      'A primeira palavra chave aparece aqui.',
      'A segunda palavra chave aparece depois.',
      '```js',
      'const unica = "segredo";',
      '```',
      '~~~text',
      'bloco tilde token',
      '~~~',
      'Fora do bloco temos token uma vez.',
    ].join('\n');

    const find = ctx.window.findUniqueMarkdownSpan;
    const ambig = find(md, 'chave', '', '');
    const disambig = find(md, 'chave', 'segunda palavra ', ' aparece depois.');
    const inBacktickFence = find(md, 'segredo', '', '');
    const inTildeOutside = find(md, 'token', '', '');
    const emptyRes = find(md, '   ', '', '');
    const notFound = find(md, 'inexistente', '', '');

    // Aplicação real via applyFormatFromPreviewSelection
    mockTa.value = md;
    const appliedOk = ctx.window.applyFormatFromPreviewSelection('bold', {
      selectedText: 'chave',
      beforeContext: 'segunda palavra ',
      afterContext: ' aparece depois.',
    });
    const afterApply = mockTa.value;

    const appliedAmbig = ctx.window.applyFormatFromPreviewSelection('bold', {
      selectedText: 'chave',
      beforeContext: '',
      afterContext: '',
    });

    console.log(JSON.stringify({
      ambig, disambig, inBacktickFence, inTildeOutside, emptyRes, notFound,
      appliedOk, afterApply, appliedAmbig, toastMsg: mockToast.textContent,
    }));
    """.replace("APP_JS_PATH", json.dumps((ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").as_posix()))

    out = _run_node(js)
    assert out["ambig"] == {"found": False, "reason": "ambiguous"}
    assert out["disambig"]["found"] is True
    assert out["inBacktickFence"] == {"found": False, "reason": "not_found"}
    assert out["inTildeOutside"]["found"] is True  # ignora ~~~ e acha a única fora
    assert out["emptyRes"] == {"found": False, "reason": "empty"}
    assert out["notFound"] == {"found": False, "reason": "not_found"}
    assert out["appliedOk"]["applied"] is True
    assert "A primeira palavra chave aparece aqui." in out["afterApply"]
    assert "A segunda palavra **chave** aparece depois." in out["afterApply"]
    assert out["appliedAmbig"]["applied"] is False
    assert out["appliedAmbig"]["reason"] == "ambiguous"


def test_vscode_github_dark_theme_mapping_and_fallbacks():
    """Issue #336: list, quote, table (meta.separator) e link (textLink.foreground) no import VS Code."""
    body_js = r"""
    const githubDark = JSON.stringify({
      name: 'GitHub Dark',
      colors: {
        'editor.background': '#24292e',
        'editor.foreground': '#e1e4e8',
        'editor.selectionBackground': '#3392FF44',
        'editorCursor.foreground': '#c8e1ff',
        'textLink.foreground': '#79b8ff',
      },
      tokenColors: [
        { scope: ['comment', 'punctuation.definition.comment'], settings: { foreground: '#6a737d' } },
        { scope: 'entity.name.tag', settings: { foreground: '#85e89d' } },
        { scope: 'keyword', settings: { foreground: '#f97583' } },
        { scope: 'punctuation.definition.list.begin.markdown', settings: { foreground: '#ffab70' } },
        { scope: ['markup.heading', 'markup.heading entity.name'], settings: { foreground: '#79b8ff' } },
        { scope: 'markup.quote', settings: { foreground: '#85e89d' } },
        { scope: 'meta.separator', settings: { foreground: '#79b8ff' } },
        { scope: ['constant.other.reference.link', 'string.other.link'], settings: { foreground: '#dbedff' } },
      ],
    });
    const parsed = window.parseImportedEditorTheme(githubDark, 'fallback');

    // Tema VS Code minimalista sem quote/list -> deve herdar comment/keyword
    const minimalVsCode = JSON.stringify({
      name: 'Minimal Dark',
      type: 'dark',
      colors: { 'editor.background': '#111111' },
      tokenColors: [
        { scope: 'comment', settings: { foreground: '#888888' } },
        { scope: 'keyword', settings: { foreground: '#ff5555' } },
        { scope: 'string.other.link', settings: { foreground: '#dbedff' } },
      ],
    });
    const parsedMin = window.parseImportedEditorTheme(minimalVsCode, 'fallback');

    // Tema nativo antigo sem list/quote -> herda keyword/comment
    const legacyNative = JSON.stringify({
      name: 'Legacy',
      base: 'dark',
      colors: { bg: '#1e1f29', comment: '#777777', keyword: '#ff00aa' },
    });
    const parsedLegacy = window.parseImportedEditorTheme(legacyNative, 'fallback');

    console.log(JSON.stringify({ parsed, parsedMin, parsedLegacy }));
    """
    out = _run_app_js_vm(body_js)
    colors = out["parsed"]["colors"]
    assert colors["list"] == "#ffab70"
    assert colors["quote"] == "#85e89d"
    assert colors["table"] == "#79b8ff"
    assert colors["link"] == "#79b8ff"
    assert colors["comment"] == "#6a737d"
    assert colors["keyword"] == "#f97583"
    assert colors["heading"] == "#79b8ff"

    min_colors = out["parsedMin"]["colors"]
    assert min_colors["quote"] == "#888888"
    assert min_colors["list"] == "#ff5555"
    assert min_colors["link"] == "#dbedff"

    leg_colors = out["parsedLegacy"]["colors"]
    assert leg_colors["quote"] == "#777777"
    assert leg_colors["list"] == "#ff00aa"

    vendor_dir = ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor"
    cm_src = (vendor_dir / "cm-editor.js").read_text(encoding="utf-8")
    cm_bundle = (vendor_dir / "codemirror.bundle.js").read_text(encoding="utf-8")
    assert "var(--cm-list, var(--cm-keyword))" in cm_src
    assert "var(--cm-quote, var(--cm-comment))" in cm_src
    assert "--cm-list" in cm_bundle
    assert "--cm-quote" in cm_bundle


def test_interactive_checkboxes_and_semantic_callouts():
    """Issue #338: checkboxes interativos verdes e cores semânticas nos callouts do modo Leitor."""
    body_js = r"""
    const md = [
      '# Checklist',
      '- [ ] Primeira tarefa',
      '  - [x] Subtarefa concluída',
      '```markdown',
      '- [ ] Fake dentro de code block',
      '```',
      '~~~md',
      '- [ ] Fake em tilde block',
      '~~~',
      '1. [ ] Tarefa numerada',
    ].join('\n');

    const toggle = window.toggleTaskCheckboxInMarkdown;
    const r0 = toggle(md, 0, true);
    const r1 = toggle(r0.text, 1, false);
    const r2 = toggle(r1.text, 2, true);
    const rOob = toggle(md, 9, true);
    const rNoop = toggle(md, 0, false);

    // Simula enableInteractiveCheckboxes e decorateSemanticCallouts
    const fakeBoxes = [
      { attrs: { disabled: '' }, disabled: true, style: {}, removeAttribute(k) { delete this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = v; } },
      { attrs: { disabled: '' }, disabled: true, style: {}, removeAttribute(k) { delete this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = v; } },
    ];
    window.enableInteractiveCheckboxes({ querySelectorAll: () => fakeBoxes });

    const makeBq = (txt) => {
      const classes = new Set();
      return { textContent: txt, classes, classList: { add: (...cs) => cs.forEach(c => classes.add(c)) } };
    };
    const bqs = [
      makeBq('Erro: falha crítica'),
      makeBq('Atenção: revise antes'),
      makeBq('Sucesso: concluído'),
      makeBq('Nota: informação normal'),
    ];
    window.decorateSemanticCallouts({ querySelectorAll: () => bqs });

    console.log(JSON.stringify({
      r0, r1, r2, rOob, rNoop,
      fakeBoxes: fakeBoxes.map(b => ({ disabled: b.disabled, idx: b.attrs['data-task-index'], hasDisabledAttr: 'disabled' in b.attrs, cursor: b.style.cursor })),
      bqClasses: bqs.map(b => Array.from(b.classes)),
    }));
    """
    out = _run_app_js_vm(body_js)

    assert out["r0"]["changed"] is True
    assert "- [x] Primeira tarefa" in out["r0"]["text"]
    assert "- [ ] Fake dentro de code block" in out["r0"]["text"]
    assert "- [ ] Fake em tilde block" in out["r0"]["text"]

    assert out["r1"]["changed"] is True
    assert "  - [ ] Subtarefa concluída" in out["r1"]["text"]

    assert out["r2"]["changed"] is True
    assert "1. [x] Tarefa numerada" in out["r2"]["text"]

    assert out["rOob"]["changed"] is False
    assert out["rNoop"]["changed"] is False

    assert out["fakeBoxes"][0] == {"disabled": False, "idx": "0", "hasDisabledAttr": False, "cursor": "pointer"}
    assert out["fakeBoxes"][1] == {"disabled": False, "idx": "1", "hasDisabledAttr": False, "cursor": "pointer"}

    assert "tb-callout-error" in out["bqClasses"][0]
    assert "tb-callout-warning" in out["bqClasses"][1]
    assert "tb-callout-success" in out["bqClasses"][2]
    assert out["bqClasses"][3] == []

    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    assert "input.tb-checkbox:checked" in css
    assert "input.tb-task-checkbox:checked" in css
    assert "#22c55e" in css
    for cls in ("tb-callout-error", "tb-callout-warning", "tb-callout-success", "tb-alert-caution", "tb-alert-warning", "tb-alert-tip"):
        assert cls in css, f"Regra semântica ausente no CSS: {cls}"
    assert "previewContent.addEventListener('change'" in app_js
    assert "enableInteractiveCheckboxes(preview)" in app_js
    assert "decorateSemanticCallouts(preview)" in app_js


def test_cm6_search_ptbr_m3_and_cbds_paste_precedence():
    """Issue #340: painel Ctrl+F em pt-BR/M3, Prec.highest no paste e fallback readText()."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    cm_src = (ui_dir / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    cm_bundle = (ui_dir / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # Tradução pt-BR em cm-editor.js e bundle recompilado (esbuild escapa acentos em \xNN/\uNNNN)
    assert "EditorState.phrases.of" in cm_src
    for phrase in (
        "Buscar",
        "Substituir",
        "próxima",
        "anterior",
        "maiúsc./minúsc.",
        "palavra inteira",
        "substituir todas",
        "fechar",
    ):
        assert phrase in cm_src, f"Tradução ausente em cm-editor.js: {phrase}"
        esc_x = "".join(f"\\x{ord(c):02x}" if ord(c) > 127 else c for c in phrase)
        esc_u = "".join(f"\\u{ord(c):04x}" if ord(c) > 127 else c for c in phrase)
        assert any(cand.lower() in cm_bundle.lower() for cand in (phrase, esc_x, esc_u)), (
            f"Tradução ausente em codemirror.bundle.js: {phrase}"
        )

    # Precedência máxima no handler de paste do CM6
    assert "Prec" in cm_src
    assert "Prec.highest(" in cm_src

    # Estilos M3 do painel de busca e contraste de matches
    for selector in (
        ".cm-panel.cm-search",
        ".cm-panel.cm-search .cm-textfield",
        ".cm-panel.cm-search .cm-button",
        '.cm-panel.cm-search button[name="close"]',
        '[data-theme="dark"] .cm-searchMatch',
        '[data-theme="light"] .cm-searchMatch',
    ):
        assert selector in css, f"Seletor ausente em style.css: {selector}"

    # Listener capture + flag anti-duplicação
    assert "cmHost.addEventListener('paste', handleEditorPaste, { capture: true })" in app_js
    assert "__tbPasteHandled" in app_js

    # Comportamento real: deduplicação de evento + fallback readText() quando clipboardData vazio
    body_js = r"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const scheduled = [];
    let readTextCalls = 0;
    const mockTa = {
      value: 'antes depois',
      selectionStart: 6,
      selectionEnd: 6,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
      focus() {},
      setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    };
    const mockToast = { textContent: '', innerHTML: '', className: '', classList: { add() {}, remove() {}, toggle() {} }, appendChild() {} };
    const ctx = {
      window: {},
      document: {
        addEventListener() {},
        getElementById(id) {
          if (id === 'editorTextarea') return mockTa;
          if (id === 'toast') return mockToast;
          return null;
        },
        createElement() { return { type: '', className: '', textContent: '', onclick: null, addEventListener() {}, appendChild() {} }; },
        querySelectorAll() { return []; },
        execCommand() { return false; },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {
        clipboard: {
          readText: async () => {
            readTextCalls += 1;
            return 'COD   NOME\n===   ====\n001   Alpha';
          },
        },
      },
      console: { warn() {}, error() {} },
      setTimeout: (fn, ms) => { scheduled.push({ fn, ms }); return scheduled.length; },
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);

    // 1. Mesmo evento disparado 2 vezes -> segunda chamada é ignorada
    const ev = {
      clipboardData: { getData: () => 'COD   NOME\n===   ====\n001   Alpha' },
      preventDefault() {},
    };
    const first = ctx.window.handleEditorPaste(ev);
    const second = ctx.window.handleEditorPaste(ev);

    // 2. clipboardData vazio -> aciona fallback navigator.clipboard.readText()
    const emptyEv = {
      clipboardData: { getData: () => '' },
      preventDefault() {},
    };
    const emptyRet = ctx.window.handleEditorPaste(emptyEv);

    console.log(JSON.stringify({
      first, second, handledFlag: Boolean(ev.__tbPasteHandled),
      emptyRet, readTextCalls,
    }));
    """.replace("APP_JS_PATH", json.dumps((ui_dir / "app.js").as_posix()))

    out = _run_node(body_js)
    assert out["first"] is True
    assert out["second"] is False
    assert out["handledFlag"] is True
    assert out["emptyRet"] is False
    assert out["readTextCalls"] == 1


def test_checkbox_white_check_and_editor_theme_disk_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Issue #341 / #352: checkbox verde (#22c55e) com ✓ branco e persistência de temas em editor_themes."""
    shared_themes = tmp_path / "editor_themes"
    shared_themes.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(md_domain, "get_themes_dir", lambda: shared_themes)
    monkeypatch.setattr(md_domain, "_get_legacy_themes_dir", lambda: tmp_path / "legacy_missing")

    # 1. save_editor_theme / list_editor_themes / delete_editor_theme
    save_res = md_domain.save_editor_theme({
        "id": "github-dark-1",
        "name": "GitHub Dark",
        "base": "dark",
        "source": "vscode",
        "colors": {"bg": "#24292e", "fg": "#e1e4e8", "list": "#ffab70"},
    })
    assert save_res["success"] is True
    theme_file = shared_themes / "github-dark-1.json"
    assert theme_file.is_file()

    # JSON corrompido na pasta editor_themes/ deve ser ignorado sem quebrar list_editor_themes
    (shared_themes / "corrupt.json").write_text("{broken", encoding="utf-8")

    list_res = md_domain.list_editor_themes()
    assert list_res["success"] is True
    assert len(list_res["themes"]) == 1
    assert list_res["themes"][0]["name"] == "GitHub Dark"
    assert list_res["themes"][0]["colors"]["list"] == "#ffab70"

    # Path traversal deve ser bloqueado
    assert md_domain.delete_editor_theme("../secret")["success"] is False
    assert md_domain.delete_editor_theme("a/b")["success"] is False

    del_res = md_domain.delete_editor_theme("github-dark-1")
    assert del_res["success"] is True and del_res["deleted"] is True
    assert not theme_file.exists()

    # 2. Exposição na MarkdownViewerApi
    api = md_main.MarkdownViewerApi()
    for method in ("save_editor_theme", "list_editor_themes", "delete_editor_theme"):
        assert hasattr(api, method) and callable(getattr(api, method))

    # 3. CSS do checkbox verde com ✓ branco
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    assert "appearance: none;" in css
    assert "background: #22c55e;" in css
    assert "border-color: #22c55e;" in css
    assert "border: solid #ffffff;" in css
    assert "input.tb-task-checkbox:checked::after" in css

    # 4. Integração no app.js (disco + sessão + restauração após carregar temas)
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    for snippet in (
        "syncImportedThemesFromDisk",
        "save_editor_theme",
        "list_editor_themes",
        "delete_editor_theme",
        "editorTheme: globalState.editorTheme",
        "deferFallback",
    ):
        assert snippet in app_js, f"Integração ausente em app.js: {snippet}"


def test_explorer_delete_rename_move_and_security(tmp_path: Path):
    """Valida operações de escrita no Explorador (#344): delete, rename, move e proteções de segurança."""
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# Fora", encoding="utf-8")

    sub = root / "docs"
    sub.mkdir()
    nested = sub / "sub2"
    nested.mkdir()
    note = root / "nota.md"
    note.write_text("# Nota", encoding="utf-8")

    # Path traversal bloqueado
    assert md_domain.delete_path(str(outside), str(root))["success"] is False
    assert md_domain.rename_path(str(outside), "x.md", str(root))["success"] is False
    assert md_domain.move_path(str(outside), str(sub), str(root))["success"] is False
    assert md_domain.move_path(str(note), str(tmp_path), str(root))["success"] is False

    # Não pode apagar/renomear/mover a raiz
    assert md_domain.delete_path(str(root), str(root))["success"] is False
    assert md_domain.rename_path(str(root), "outra", str(root))["success"] is False
    assert md_domain.move_path(str(root), str(sub), str(root))["success"] is False

    # Nomes inválidos
    for bad in ("", "a/b.md", "a\\b.md", "../x.md", "bad:name.md", "trailing."):
        assert md_domain.rename_path(str(note), bad, str(root))["success"] is False

    # Renomear arquivo
    r_ren = md_domain.rename_path(str(note), "nota-nova.md", str(root))
    assert r_ren["success"] is True
    assert Path(r_ren["new_path"]).exists()
    assert not note.exists()

    # Colisão de nome
    dup = root / "dup.md"
    dup.write_text("# Dup", encoding="utf-8")
    assert md_domain.rename_path(r_ren["new_path"], "dup.md", str(root))["success"] is False

    # Mover pasta para dentro de si mesma / subdiretório bloqueado
    assert md_domain.move_path(str(sub), str(sub), str(root))["success"] is False
    assert md_domain.move_path(str(sub), str(nested), str(root))["success"] is False

    # Mover arquivo para subpasta
    r_mov = md_domain.move_path(r_ren["new_path"], str(sub), str(root))
    assert r_mov["success"] is True
    assert (sub / "nota-nova.md").exists()

    # Apagar arquivo e diretório
    assert md_domain.delete_path(str(sub / "nota-nova.md"), str(root))["success"] is True
    assert not (sub / "nota-nova.md").exists()
    assert md_domain.delete_path(str(sub), str(root))["success"] is True
    assert not sub.exists()


def test_clipboard_fallback_and_issue_344_ui_contracts():
    """Valida API get_clipboard_text, contraste do checkbox, spellcheck, menu Explorador e paste-cbds (#344)."""
    import importlib.util

    main_path = ROOT / "plugins" / "markdown-viewer" / "main.py"
    spec = importlib.util.spec_from_file_location("md_viewer_main_344", main_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    api = mod.MarkdownViewerApi()
    for method in ("delete_path", "rename_path", "move_path", "get_clipboard_text"):
        assert hasattr(api, method) and callable(getattr(api, method))

    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    assert "border: 1.75px solid var(--fg-muted, #94a3b8);" in css
    assert "background: var(--bg-input);" in css
    assert "#previewContent input.tb-task-checkbox:hover" in css
    assert "#previewContent input.tb-task-checkbox:focus-visible" in css
    assert ".task-list-item input[type=\"checkbox\"]" not in css
    assert ".file-tree-actions" in css

    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    assert 'id="editorTextarea" class="editor-textarea" spellcheck="true"' in html
    for dom_id in ("explorerContextMenu", "modalExplorerRename", "modalExplorerMove", "modalExplorerDelete"):
        assert f'id="{dom_id}"' in html

    cm_src = (ui_dir / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    assert "EditorView.contentAttributes.of({ spellcheck: 'true', autocorrect: 'on' })" in cm_src
    cm_bundle = (ui_dir / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")
    assert 'contentAttributes.of({spellcheck:"true",autocorrect:"on"})' in cm_bundle

    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    for snippet in (
        "readClipboardTextWithFallback",
        "get_clipboard_text",
        "isInsideFencedCodeBlock",
        "openCbdsModal(clipText)",
        "explorerContextMenu",
        "handleExplorerContextAction",
        "confirmExplorerRename",
        "confirmExplorerMove",
        "confirmExplorerDelete",
    ):
        assert snippet in app_js, f"Snippet ausente em app.js: {snippet}"

    assert "catch { /* fallback modal */ }" not in app_js


def test_shared_editor_themes_dir_and_legacy_migration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Issue #352: diretório central editor_themes e migração transparente sem perda de dados."""
    # 1. Resolução Linux/macOS (~/.toolbox/editor_themes)
    monkeypatch.setattr(md_domain.sys, "platform", "linux")
    monkeypatch.setattr(md_domain.Path, "home", classmethod(lambda cls: tmp_path))
    lin_dir = md_domain.get_themes_dir()
    assert lin_dir == tmp_path / ".toolbox" / "editor_themes"
    assert lin_dir.is_dir()

    # 2. Resolução Windows (%APPDATA%\com.toolbox.desktop\editor_themes)
    appdata = tmp_path / "AppData" / "Roaming"
    monkeypatch.setattr(md_domain.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(appdata))
    win_dir = md_domain.get_themes_dir()
    assert win_dir == appdata / "com.toolbox.desktop" / "editor_themes"
    assert win_dir.is_dir()

    # 3. Migração por cópia do diretório legado sem apagar originais nem sobrescrever existentes
    legacy_dir = appdata / "com.toolbox.desktop" / "markdown_viewer_session" / "themes"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy_only = legacy_dir / "tema-legado.json"
    legacy_only.write_text(json.dumps({
        "id": "tema-legado",
        "name": "Tema Legado",
        "base": "dark",
        "source": "toolbox",
        "colors": {"bg": "#101010", "fg": "#f0f0f0"},
    }), encoding="utf-8")

    # Tema já existente em editor_themes NÃO pode ser sobrescrito pelo legado
    legacy_conflict = legacy_dir / "conflito.json"
    legacy_conflict.write_text(json.dumps({
        "id": "conflito",
        "name": "Versao Legada",
        "base": "dark",
        "source": "toolbox",
        "colors": {"bg": "#000000"},
    }), encoding="utf-8")
    shared_conflict = win_dir / "conflito.json"
    shared_conflict.write_text(json.dumps({
        "id": "conflito",
        "name": "Versao Nova",
        "base": "light",
        "source": "vscode",
        "colors": {"bg": "#ffffff"},
    }), encoding="utf-8")

    listed = md_domain.list_editor_themes()
    assert listed["success"] is True
    by_id = {t["id"]: t for t in listed["themes"]}
    assert "tema-legado" in by_id
    assert by_id["tema-legado"]["name"] == "Tema Legado"
    assert by_id["conflito"]["name"] == "Versao Nova"
    assert by_id["conflito"]["colors"]["bg"] == "#ffffff"

    # Original legado preservado intacto
    assert legacy_only.is_file()
    assert (win_dir / "tema-legado.json").is_file()

    # Path traversal segue bloqueado no diretório compartilhado
    assert md_domain.delete_editor_theme("../fora")["success"] is False
    assert md_domain.delete_editor_theme("tema-legado")["deleted"] is True
    assert not (win_dir / "tema-legado.json").exists()


def test_structured_logger_format_rotation_and_retention(tmp_path: Path):
    """Valida #345: nome diário, parse_log_date, retenção de 7 dias sem tocar em toolbox-*.log e formato de linha."""
    from datetime import date, datetime
    import re

    assert md_domain.get_log_filename(date(2026, 12, 28)) == "markdown-viewer-28-12-2026.log"
    assert md_domain.parse_log_date("markdown-viewer-28-12-2026.log") == date(2026, 12, 28)
    assert md_domain.parse_log_date("toolbox-28-12-2026.log") is None
    assert md_domain.parse_log_date("outro-plugin-28-12-2026.log") is None
    assert md_domain.parse_log_date("markdown-viewer-99-99-2026.log") is None

    # Cria arquivos antigos e recentes + logs que não devem ser tocados
    old_exact = tmp_path / "markdown-viewer-21-12-2026.log"  # 7 dias antes de 28/12
    older = tmp_path / "markdown-viewer-15-12-2026.log"
    recent = tmp_path / "markdown-viewer-22-12-2026.log"  # 6 dias antes de 28/12
    host_log = tmp_path / "toolbox-01-01-2025.log"
    other_plugin = tmp_path / "quick-chat-01-01-2025.log"
    for f in (old_exact, older, recent, host_log, other_plugin):
        f.write_text("log\n", encoding="utf-8")

    removed = md_domain.cleanup_old_logs(tmp_path, date(2026, 12, 28), retention_days=7)
    assert removed == 2
    assert not old_exact.exists()
    assert not older.exists()
    assert recent.exists()
    assert host_log.exists()
    assert other_plugin.exists()

    # Escrita com formato oficial + normalização de nível + sanitização de quebra de linha
    ts = datetime(2026, 12, 28, 12, 34, 56, 789000)
    res = md_domain.write_log_line("warning", "md.test", "Linha 1\nLinha 2", logs_dir=tmp_path, now=ts)
    assert res["success"] is True
    log_path = Path(res["path"])
    assert log_path.name == "markdown-viewer-28-12-2026.log"
    content = log_path.read_text(encoding="utf-8").strip()
    assert re.match(
        r"^\[2026-12-28 12:34:56\.789\] \[WARN\] \[md\.test\] Linha 1 \| Linha 2$",
        content,
    )

    # Rotação na virada do dia
    ts_next = datetime(2026, 12, 29, 0, 0, 1, 5000)
    res_next = md_domain.write_log_line("info", "md.test", "Novo dia", logs_dir=tmp_path, now=ts_next)
    assert res_next["success"] is True
    assert Path(res_next["path"]).name == "markdown-viewer-29-12-2026.log"


def test_log_event_api_and_frontend_integration(tmp_path: Path, monkeypatch):
    """Valida #345: ponte MarkdownViewerApi.log_event, excepthook e integração JS."""
    import importlib.util

    main_path = ROOT / "plugins" / "markdown-viewer" / "main.py"
    spec = importlib.util.spec_from_file_location("md_viewer_main_345", main_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    monkeypatch.setattr(mod.domain, "get_logs_dir", lambda: tmp_path)
    api = mod.MarkdownViewerApi()
    res = api.log_event("ERROR", "markdown-viewer.ui", "Falha simulada")
    assert res["success"] is True
    assert Path(res["path"]).exists()
    assert "[ERROR] [markdown-viewer.ui] Falha simulada" in Path(res["path"]).read_text(encoding="utf-8")

    assert hasattr(mod, "_install_global_excepthook")

    app_js = (ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js").read_text(encoding="utf-8")
    for snippet in (
        "function logPluginEvent(",
        "window.pywebview.api.log_event",
        "window.addEventListener('error'",
        "window.addEventListener('unhandledrejection'",
        "window.logPluginEvent = logPluginEvent;",
    ):
        assert snippet in app_js, f"Snippet ausente em app.js: {snippet}"




def test_cm6_crlf_paste_normalization_and_error_isolation():
    """Issue #348: normalização CRLF→LF no CM6, isolamento de erros no paste e log estruturado."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    cm_src = (ui_dir / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    cm_bundle = (ui_dir / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. Helper normalizeNewlines em cm-editor.js e presente nos 3 métodos
    assert "function normalizeNewlines(text)" in cm_src
    assert cm_src.count("normalizeNewlines(") >= 4
    assert r"/\r\n?/g" in cm_src
    assert r"\r\n?" in cm_bundle

    # 2. Execução real com tabela CRLF + isolamento de erros e logging seguro (sem texto do usuário)
    body_js = r"""
    const fs = require('fs');
    const vm = require('vm');
    const src = fs.readFileSync(APP_JS_PATH, 'utf8');
    const toasts = [];
    const logs = [];
    const mockTa = {
      value: '',
      selectionStart: 0,
      selectionEnd: 0,
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      addEventListener() {},
      appendChild() {},
      focus() {},
      setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    };
    const mockToast = { textContent: '', innerHTML: '', className: '', classList: { add() {}, remove() {}, toggle() {} }, appendChild() {} };
    const ctx = {
      window: {},
      pywebview: {
        api: {
          log_event: (lvl, target, msg) => { logs.push({ lvl, target, msg }); },
        },
      },
      document: {
        addEventListener() {},
        getElementById(id) {
          if (id === 'editorTextarea') return mockTa;
          if (id === 'toast') return mockToast;
          return null;
        },
        createElement() { return { type: '', className: '', textContent: '', onclick: null, addEventListener() {}, appendChild() {} }; },
        querySelectorAll() { return []; },
        execCommand() { return false; },
        body: { appendChild() {} },
        documentElement: { setAttribute() {}, style: { setProperty() {}, removeProperty() {} } },
      },
      localStorage: { getItem() { return null; }, setItem() {} },
      navigator: {},
      console: { warn() {}, error() {} },
      setTimeout: (fn) => { fn(); return 1; },
      clearTimeout() {},
      setInterval,
    };
    ctx.window = ctx;
    vm.runInNewContext(src, ctx);

    // Captura showToast real
    const origShowToast = ctx.window.showToast;
    ctx.window.showToast = (msg, action) => {
      toasts.push({ msg: String(msg), actionLabel: action ? action.label : null });
    };
    // Redireciona referência interna showToast via vm
    vm.runInContext("showToast = (m, a) => { window.__toasts.push({ msg: String(m), actionLabel: a ? a.label : null }); };", ctx);
    ctx.window.__toasts = toasts;

    // A) Tabela delimitada por '|' sem pipe inicial com CRLF
    const crlfTable = [
      'person_name                  |employee_id                     |',
      '-----------------------------|--------------------------------|',
      'HELENA DA SILVA PRADO BIANCAO|B50218C66A5041429BE4620CFF27E0B1|',
    ].join('\r\n');
    const fixed = ctx.window.fixPipeDelimitedTable(crlfTable);
    const normFixed = fixed.text.replace(/\r\n?/g, '\n');

    // Simula erro em pipe-table (via fixPipeDelimitedTable lançando exceção)
    const origFix = ctx.window.fixPipeDelimitedTable;
    vm.runInContext("fixPipeDelimitedTable = () => { throw new RangeError('Selection points outside of document'); };", ctx);
    ctx.window.handleEditorPaste({
      clipboardData: { getData: () => 'SEGREDO_PIPE\r\na|b\r\n-|-|' },
      preventDefault() {},
    });

    // Simula erro em list
    vm.runInContext("fixPipeDelimitedTable = () => ({ changed: false, text: '' });", ctx);
    ctx.window.EditorLists = {
      handleListPaste: () => { throw new Error('falha na lista'); },
    };
    ctx.window.handleEditorPaste({
      clipboardData: { getData: () => 'SEGREDO_LISTA\r\n- item' },
      preventDefault() {},
    });

    // Simula erro em cbds
    vm.runInContext("convertCbdsToMarkdownTable = () => { throw new Error('falha cbds'); };", ctx);
    ctx.window.handleEditorPaste({
      clipboardData: { getData: () => 'SEGREDO_CBDS\r\nCOL1   COL2\r\n====   ====\r\nA      B' },
      preventDefault() {},
    });

    console.log(JSON.stringify({ fixed, normLen: normFixed.length, rawLen: fixed.text.length, toasts, logs }));
    """.replace("APP_JS_PATH", json.dumps((ui_dir / "app.js").as_posix()))

    out = _run_node(body_js)
    assert out["fixed"]["changed"] is True
    assert out["fixed"]["text"].startswith("|person_name")
    assert out["normLen"] < out["rawLen"]  # confirma que CRLF realmente encolhe no CM6

    assert len(out["toasts"]) == 3
    pipe_toast, list_toast, cbds_toast = out["toasts"]
    assert "Erro ao converter tabela Markdown" in pipe_toast["msg"]
    assert "CBDS" not in pipe_toast["msg"] and pipe_toast["actionLabel"] is None

    assert "Erro ao colar lista" in list_toast["msg"]
    assert "CBDS" not in list_toast["msg"] and list_toast["actionLabel"] is None

    assert "Erro ao colar CBDS" in cbds_toast["msg"]
    assert cbds_toast["actionLabel"] == "Abrir CBDS"

    assert len(out["logs"]) == 3
    for idx, expected_flow in enumerate(("pipe-table", "list", "cbds")):
        entry = out["logs"][idx]
        assert entry["lvl"] == "ERROR"
        assert entry["target"] == "plugin::markdown-viewer::paste"
        assert "SEGREDO_" not in entry["msg"]
        meta = json.loads(entry["msg"])
        assert meta["flow"] == expected_flow
        assert meta["hasCrlf"] is True
        assert meta["textLength"] > 0
        assert meta["lineCount"] >= 2
        for key in ("errorName", "errorMessage", "cursorFrom", "cursorTo", "docLength"):
            assert key in meta


def test_explorer_scroll_create_nested_and_collapse(tmp_path: Path):
    """Issue #350: scroll nas colunas laterais, create_file/create_directory aninhados e recolhimento."""
    root = tmp_path / "workspace"
    root.mkdir()
    sub = root / "existente"
    sub.mkdir()

    # 1. Validação de caminhos relativos
    for bad in ("", "   ", "/abs/path.md", "\\abs\\path.md", "C:\\temp\\a.md", "../escape.md", "a/../b.md", "a/./b.md", "inv<alid>.md", "fim."):
        parts, err = md_domain._validate_relative_entry_path(bad)
        assert parts is None and err, f"Deveria rejeitar caminho inválido: {bad!r}"

    parts, err = md_domain._validate_relative_entry_path("teste/sub/nota.md")
    assert err is None and parts == ["teste", "sub", "nota.md"]

    parts_win, err_win = md_domain._validate_relative_entry_path("teste\\nota.md")
    assert err_win is None and parts_win == ["teste", "nota.md"]

    # 2. create_file simples e aninhado (criando pasta intermediária)
    f_simple = md_domain.create_file(str(root), "simples.md", str(root), "# Oi")
    assert f_simple["success"] is True
    assert (root / "simples.md").read_text(encoding="utf-8") == "# Oi"
    assert f_simple["created_dirs"] == []

    f_nested = md_domain.create_file(str(root), "teste/teste.md", str(root), "# Aninhado")
    assert f_nested["success"] is True
    assert (root / "teste" / "teste.md").read_text(encoding="utf-8") == "# Aninhado"
    assert str((root / "teste").resolve()) in f_nested["created_dirs"]

    # Rejeita sobrescrita e path traversal
    assert md_domain.create_file(str(root), "simples.md", str(root))["success"] is False
    assert md_domain.create_file(str(root), "../fora.md", str(root))["success"] is False
    assert md_domain.create_file(str(tmp_path), "fora.md", str(root))["success"] is False

    # 3. create_directory simples e aninhado
    d_nested = md_domain.create_directory(str(sub), "a/b/c", str(root))
    assert d_nested["success"] is True
    assert (sub / "a" / "b" / "c").is_dir()
    assert len(d_nested["created_dirs"]) == 3

    assert md_domain.create_directory(str(sub), "a/b/c", str(root))["success"] is False
    assert md_domain.create_directory(str(root), "../fora", str(root))["success"] is False

    # 4. Exposição na MarkdownViewerApi
    api = md_main.MarkdownViewerApi()
    assert hasattr(api, "create_file") and callable(api.create_file)
    assert hasattr(api, "create_directory") and callable(api.create_directory)

    # 5. CSS de scroll vertical/horizontal e recolhimento
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    icons_js = (ui_dir / "icons.js").read_text(encoding="utf-8")

    assert "overflow-x: auto;" in css
    assert "min-width: max-content;" in css
    assert "max-height: calc(100% - 60px);" in css
    assert ".file-explorer-pane.explorer-collapsed" in css
    assert '"file-plus":' in icons_js

    for snippet in (
        'id="btnToggleExplorer"',
        'id="btnNewExplorerFile"',
        'id="btnNewExplorerDir"',
        'id="modalExplorerCreate"',
        'id="explorerCtxManageSection"',
        'data-icon="file-plus"',
        "handleExplorerContextAction('create-file')",
        "handleExplorerContextAction('create-dir')",
    ):
        assert snippet in html, f"Snippet ausente em index.html: {snippet}"

    for snippet in (
        "isExplorerCollapsed",
        "toggleExplorerCollapse",
        "openExplorerCreateModal",
        "confirmExplorerCreate",
        "data-explorer-action=\"create-file\"",
        "data-explorer-action=\"create-dir\"",
        "isEmptyArea",
    ):
        assert snippet in app_js, f"Snippet ausente em app.js: {snippet}"


def test_issue_368_resolve_office_viewer_dir_and_assets(tmp_path: Path, monkeypatch):
    """Issue #368: resolução dinâmica do office-viewer, status e allowlist de assets."""
    fake_home = tmp_path / "home"
    fake_ov = fake_home / ".toolbox" / "plugins" / "office-viewer"
    vendor_dir = fake_ov / "ui" / "vendor"
    vendor_dir.mkdir(parents=True)
    (fake_ov / "domain.py").write_text("def read_document_file(p, encoding='auto', force=False):\n    return {'success': True, 'type': 'csv'}\n", encoding="utf-8")
    (vendor_dir / "xlsx.full.min.js").write_text("window.XLSX = {};", encoding="utf-8")
    (vendor_dir / "mammoth.browser.min.js").write_text("window.mammoth = {};", encoding="utf-8")

    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.delenv("APPDATA", raising=False)

    resolved = md_domain.resolve_office_viewer_dir()
    assert resolved == fake_ov.resolve()

    status = md_domain.get_office_viewer_status()
    assert status["available"] is True
    assert status["path"] == str(fake_ov.resolve())
    assert status["assets"]["xlsx"].endswith("xlsx.full.min.js")
    assert status["assets"]["mammoth"].endswith("mammoth.browser.min.js")

    asset_ok = md_domain.get_office_viewer_asset("xlsx")
    assert asset_ok["success"] is True
    assert "window.XLSX" in asset_ok["content"]

    asset_bad = md_domain.get_office_viewer_asset("../../secret.js")
    assert asset_bad["success"] is False

    # Confirma que os bundles pesados NÃO foram copiados para dentro de markdown-viewer
    md_vendor = ROOT / "plugins" / "markdown-viewer" / "ui" / "vendor"
    assert not (md_vendor / "xlsx.full.min.js").exists()
    assert not (md_vendor / "mammoth.browser.min.js").exists()


def test_issue_368_read_preview_file_and_readonly_guards(tmp_path: Path, monkeypatch):
    """Issue #368: preview nativo (imagem/SVG/PDF), limite 25MB, Office presente/ausente e trava read-only."""
    img_path = tmp_path / "diagrama.svg"
    img_path.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8")
    res_img = md_domain.read_preview_file(str(img_path))
    assert res_img["success"] is True
    assert res_img["fileType"] == "image"
    assert res_img["readOnly"] is True
    assert res_img["mime"] == "image/svg+xml"
    assert res_img["data_url"].startswith("data:image/svg+xml;base64,")
    assert "<script>" not in res_img["data_url"]

    pdf_path = tmp_path / "relatorio.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%fake\n")
    res_pdf = md_domain.read_preview_file(str(pdf_path))
    assert res_pdf["success"] is True
    assert res_pdf["fileType"] == "pdf"
    assert res_pdf["readOnly"] is True
    assert res_pdf["mime"] == "application/pdf"
    assert res_pdf["base64"]

    # Extensão inválida e arquivo ausente
    exe_path = tmp_path / "app.exe"
    exe_path.write_bytes(b"MZ")
    assert md_domain.read_preview_file(str(exe_path))["success"] is False
    assert md_domain.read_preview_file(str(tmp_path / "nao-existe.png"))["success"] is False

    # Limite de 25 MB
    big_pdf = tmp_path / "grande.pdf"
    big_pdf.write_bytes(b"0")
    monkeypatch.setattr(md_domain, "MAX_FILE_SIZE_BYTES", 0)
    res_big = md_domain.read_preview_file(str(big_pdf))
    assert res_big["success"] is False
    assert "limite" in res_big["error"].lower()
    monkeypatch.setattr(md_domain, "MAX_FILE_SIZE_BYTES", 25 * 1024 * 1024)

    # Trava de escrita read-only no backend e IPC
    assert md_domain.save_markdown_file(str(img_path), "x")["success"] is False
    assert md_domain.save_markdown_file(str(pdf_path), "x")["success"] is False
    api = md_main.MarkdownViewerApi()
    res_api_save = api.save_file(str(pdf_path), "x")
    assert res_api_save["success"] is False
    assert res_api_save.get("readOnly") is True
    assert api.save_file_dialog("x", str(pdf_path), "relatorio.pdf")["success"] is False

    # Office com office-viewer presente (pasta irmã real no repo)
    csv_path = tmp_path / "dados.csv"
    csv_path.write_text("nome,valor\nAlpha,10\n", encoding="utf-8")
    res_csv = md_domain.read_preview_file(str(csv_path))
    assert res_csv["success"] is True
    assert res_csv["fileType"] == "spreadsheet"
    assert res_csv["readOnly"] is True
    assert res_csv["officeViewerAvailable"] is True
    assert res_csv["type"] == "csv"
    assert "Alpha" in res_csv["text"]

    # Office com office-viewer ausente -> card amigável sem erro crítico
    monkeypatch.setattr(md_domain, "resolve_office_viewer_dir", lambda: None)
    res_missing = md_domain.read_preview_file(str(csv_path))
    assert res_missing["success"] is True
    assert res_missing["officeViewerMissing"] is True
    assert res_missing["readOnly"] is True
    assert "office-viewer" in res_missing["message"]
    assert "Marketplace" in res_missing["message"]


def test_issue_368_explorer_types_and_hot_exit_no_binary(tmp_path: Path, monkeypatch):
    """Issue #368: Explorador expõe tipos diferenciados e Hot Exit não persiste base64/binário."""
    (tmp_path / "nota.md").write_text("# Nota", encoding="utf-8")
    (tmp_path / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "plan.xlsx").write_bytes(b"PK\x03\x04")
    (tmp_path / "texto.docx").write_bytes(b"PK\x03\x04")

    res_all = md_domain.list_directory_tree(str(tmp_path), md_only=False)
    assert res_all["success"] is True
    by_name = {n["name"]: n["file_type"] for n in res_all["tree"] if n["type"] == "file"}
    assert by_name == {
        "doc.pdf": "pdf",
        "foto.png": "image",
        "nota.md": "markdown",
        "plan.xlsx": "spreadsheet",
        "texto.docx": "document",
    }

    # Hot Exit isolado
    session_dir = tmp_path / "session"
    session_dir.mkdir()
    monkeypatch.setattr(md_domain, "get_session_dir", lambda: session_dir)

    md_file = tmp_path / "nota.md"
    session_payload = {
        "activeTabId": "tab-2",
        "tabs": [
            {"id": "tab-1", "title": "nota.md", "filePath": str(md_file), "savedContent": "# Nota", "isDirty": False},
            {
                "id": "tab-2",
                "title": "foto.png",
                "filePath": str(tmp_path / "foto.png"),
                "fileType": "image",
                "readOnly": True,
                "base64": "SUPER_SECRET_BASE64",
                "data_url": "data:image/png;base64,SUPER_SECRET_BASE64",
                "content": "BINARY_LEAK",
            },
        ],
    }
    snapshots = {
        "tab-1": "# Nota",
        "tab-2": "SHOULD_NOT_BE_WRITTEN",
    }
    assert md_domain.save_session(session_payload, snapshots)["success"] is True

    raw_session_text = (session_dir / "session.json").read_text(encoding="utf-8")
    assert "SUPER_SECRET_BASE64" not in raw_session_text
    assert "BINARY_LEAK" not in raw_session_text
    assert (session_dir / "tab-1.tmp").exists()
    assert not (session_dir / "tab-2.tmp").exists()

    loaded = md_domain.load_session()
    assert loaded["success"] is True
    assert loaded["hasSession"] is True
    loaded_tabs = {t["id"]: t for t in loaded["data"]["tabs"]}
    assert loaded_tabs["tab-1"]["content"] == "# Nota"
    assert loaded_tabs["tab-2"]["readOnly"] is True
    assert loaded_tabs["tab-2"]["fileType"] == "image"
    assert "content" not in loaded_tabs["tab-2"]
    assert "base64" not in loaded_tabs["tab-2"]


def test_issue_368_ui_readonly_and_xss_sanitizer():
    """Issue #368: valida elementos Somente leitura, SVG via <img> e sanitizador anti-XSS via Node."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    for snippet in (
        'id="readOnlyHeaderBadge"',
        'id="mediaPreviewPane"',
        'id="mediaPreviewImg"',
        'id="mediaPdfFrame"',
        'id="btnOpenPdfExternal"',
        'id="mediaSheetWrap"',
        'id="mediaDocWrap"',
        'id="mediaMissingOfficeCard"',
        "Somente leitura",
    ):
        assert snippet in html, f"Snippet ausente em index.html: {snippet}"

    assert ".layout-media-preview" in css
    assert ".badge-readonly" in css
    assert "applyReadOnlyUiState" in app_js
    assert "get_office_viewer_asset" in app_js
    assert "open_preview_external" in app_js

    # Testa o sanitizador anti-XSS diretamente no Node.js
    node_code = (
        f"const fs = require('fs');\n"
        f"const src = fs.readFileSync({json.dumps(str(ui_dir / 'app.js'))}, 'utf8');\n"
        f"const start = src.indexOf('const PREVIEW_ALLOWED_TAGS');\n"
        f"const end = src.indexOf('function sanitizePreviewDom');\n"
        f"if (start < 0 || end < 0) throw new Error('Bloco sanitizador nao encontrado');\n"
        f"eval(src.slice(start, end));\n"
        f"const dirty = '<p onclick=\"evil()\" style=\"color:red\">ok</p>' +\n"
        f"  '<script>alert(1)</script><svg onload=alert(2)><circle/></svg>' +\n"
        f"  '<a href=\"javascript:alert(3)\">bad</a><a href=\"https://example.com\">good</a>' +\n"
        f"  '<img src=\"https://evil.com/x.png\"><img src=\"data:image/png;base64,AAAA\">';\n"
        f"const clean = sanitizePreviewHtml(dirty);\n"
        f"if (clean.includes('script') || clean.includes('svg') || clean.includes('onclick') || clean.includes('javascript:') || clean.includes('evil.com') || clean.includes('style=')) {{\n"
        f"  throw new Error('Falha anti-XSS: ' + clean);\n"
        f"}}\n"
        f"if (!clean.includes('https://example.com') || !clean.includes('data:image/png;base64,AAAA')) {{\n"
        f"  throw new Error('Conteudo valido removido: ' + clean);\n"
        f"}}\n"
        f"console.log('XSS_OK');\n"
    )
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"Erro Node anti-XSS: {proc.stderr}\n{proc.stdout}"
    assert "XSS_OK" in proc.stdout


def test_issue_376_readonly_tab_close_skips_save_prompt():
    """Issue #376: abas somente leitura nunca devem perguntar se deseja salvar ao fechar."""
    app_js_path = ROOT / "plugins" / "markdown-viewer" / "ui" / "app.js"
    app_js = app_js_path.read_text(encoding="utf-8")

    # Guards defensivos esperados no código-fonte
    assert "if (isReadOnlyTab(tab)) {" in app_js
    assert "if (!activeTab || isReadOnlyTab(activeTab)) return;" in app_js
    assert "const mod = (activeTab && !isReadOnlyTab(activeTab) && activeTab.isDirty) ? ' •' : '';" in app_js

    node_code = f"""
const fs = require('fs');
const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');

function extractBlock(startMarker, endMarker) {{
  const s = src.indexOf(startMarker);
  if (s < 0) throw new Error('Start marker not found: ' + startMarker);
  const e = src.indexOf(endMarker, s);
  if (e < 0) throw new Error('End marker not found: ' + endMarker);
  return src.slice(s, e);
}}

const snippet = [
  "const READ_ONLY_FILE_TYPES = new Set(['image', 'pdf', 'spreadsheet', 'document']);",
  extractBlock('function isReadOnlyTab(tab)', 'function getIconForFileType'),
  extractBlock('function handleCloseTab(tabId)', 'function closeTabImmediately'),
  extractBlock('function closeOtherTabs(targetTabId)', 'function handleCycleTab'),
].join('\\n');

let tabs = [];
let activeTabId = null;
let closedIds = [];
let modalIds = [];
let confirmMessages = [];
let editorReadCount = 0;

function getEditorValue() {{
  editorReadCount += 1;
  return 'CONTEUDO_DE_OUTRA_ABA_MD';
}}
function closeTabImmediately(id) {{ closedIds.push(id); }}
function openCloseConfirmModal(id) {{ modalIds.push(id); }}
function confirm(msg) {{ confirmMessages.push(msg); return false; }}
function activateTab() {{}}
function renderTabs() {{}}
function createTab() {{}}

eval(snippet);

// 1. Fechar abas somente leitura (image, pdf, spreadsheet, document, readOnly: true)
const roCases = [
  {{ id: 'img', fileType: 'image', readOnly: true, content: '', savedContent: 'x', isDirty: false }},
  {{ id: 'pdf', fileType: 'pdf', readOnly: false, content: '', savedContent: 'x', isDirty: true }},
  {{ id: 'xls', fileType: 'spreadsheet', readOnly: false, content: '', savedContent: '', isDirty: false }},
  {{ id: 'doc', fileType: 'document', readOnly: true, content: '', savedContent: 'y', isDirty: true }},
  {{ id: 'ro', fileType: 'text', readOnly: true, content: '', savedContent: 'z', isDirty: false }},
];

for (const ro of roCases) {{
  tabs = [ro];
  activeTabId = ro.id;
  closedIds = [];
  modalIds = [];
  editorReadCount = 0;
  handleCloseTab(ro.id);
  if (closedIds.join(',') !== ro.id) throw new Error('Aba RO nao fechou imediatamente: ' + ro.id);
  if (modalIds.length !== 0) throw new Error('Modal disparado para aba RO: ' + ro.id);
  if (editorReadCount !== 0) throw new Error('getEditorValue lido para aba RO: ' + ro.id);
}}

// 2. Fechar aba .md modificada continua abrindo modal de confirmação
tabs = [{{ id: 'md1', fileType: 'markdown', readOnly: false, content: 'orig', savedContent: 'orig', isDirty: false }}];
activeTabId = 'md1';
closedIds = [];
modalIds = [];
handleCloseTab('md1');
if (modalIds.join(',') !== 'md1' || closedIds.length !== 0) {{
  throw new Error('Aba .md modificada deveria abrir modal');
}}

// 3. Fechamentos em lote ignoram abas somente leitura (mesmo com isDirty: true residual)
tabs = [
  {{ id: 't1', fileType: 'markdown', readOnly: false, isDirty: false }},
  {{ id: 'ro1', fileType: 'image', readOnly: true, isDirty: true }},
  {{ id: 'ro2', fileType: 'pdf', readOnly: false, isDirty: true }},
];
activeTabId = 't1';
confirmMessages = [];
closeOtherTabs('t1');
if (confirmMessages.length !== 0) throw new Error('closeOtherTabs contou RO como suja: ' + JSON.stringify(confirmMessages));

tabs = [
  {{ id: 't1', fileType: 'markdown', readOnly: false, isDirty: false }},
  {{ id: 'ro1', fileType: 'spreadsheet', readOnly: true, isDirty: true }},
  {{ id: 'md_dirty', fileType: 'markdown', readOnly: false, isDirty: true }},
];
confirmMessages = [];
closeTabsToRight('t1');
if (confirmMessages.length !== 1 || !confirmMessages[0].includes('1 aba(s)')) {{
  throw new Error('closeTabsToRight contagem incorreta: ' + JSON.stringify(confirmMessages));
}}

tabs = [
  {{ id: 'ro1', fileType: 'document', readOnly: true, isDirty: true }},
  {{ id: 'md_dirty', fileType: 'markdown', readOnly: false, isDirty: true }},
];
confirmMessages = [];
closeAllTabs();
if (confirmMessages.length !== 1 || !confirmMessages[0].includes('1 aba(s)')) {{
  throw new Error('closeAllTabs contagem incorreta: ' + JSON.stringify(confirmMessages));
}}

console.log('ISSUE_376_OK');
"""
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"Erro Node issue #376: {proc.stderr}\n{proc.stdout}"
    assert "ISSUE_376_OK" in proc.stdout


def test_issue_385_zoom_control_and_ctrl_scroll():
    """Issue #385: valida widget de Zoom na status bar, Ctrl+Scroll, faixas/clamps e persistência."""
    ui_dir = ROOT / "plugins" / "markdown-viewer" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. Marcação e CSS (font-size via --editor-zoom-factor, sem transform: scale)
    for snippet in (
        'id="zoomControlWidget"',
        'id="btnZoomOut"',
        'id="btnZoomReset"',
        'id="btnZoomIn"',
        'onclick="adjustZoom(-1)"',
        'onclick="resetZoom()"',
        'onclick="adjustZoom(1)"',
    ):
        assert snippet in html, f"Snippet de zoom ausente em index.html: {snippet}"

    assert "--editor-zoom-factor: 1;" in css
    assert "#codeMirrorHost .cm-editor .cm-scroller" in css
    assert "calc(13.5px * var(--editor-zoom-factor, 1))" in css
    assert ".preview-content" in css
    assert "calc(14px * var(--editor-zoom-factor, 1))" in css
    assert ".media-sheet-table" in css
    assert "calc(12px * var(--editor-zoom-factor, 1))" in css
    assert "transform: scale(" not in css

    # 2. Persistência e listener wheel non-passive
    assert "zoomPercent: 100," in app_js
    assert "zoomPercent: clampZoomValue(globalState.zoomPercent, TEXT_ZOOM_RANGE)" in app_js
    assert "{ passive: false }" in app_js
    assert "e.preventDefault()" in app_js

    # 3. Testa roteamento, clamp, reset e ocultação em PDF via Node.js
    app_js_path = (ui_dir / "app.js").resolve()
    node_code = f"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');
const s = src.indexOf('const TEXT_ZOOM_RANGE =');
const e = src.indexOf("if (typeof window !== 'undefined' && typeof window.addEventListener === 'function')", s);
if (s < 0 || e < 0) throw new Error('Bloco de zoom nao encontrado');

let activeTab = {{ fileType: 'markdown', imageZoom: 100, imageFit: true }};
const globalState = {{ zoomPercent: 100 }};
const cssVars = {{}};
let measured = 0;
let saveScheduled = 0;
let imageUiCalls = 0;
const makeEl = () => ({{
  textContent: '',
  disabled: false,
  classList: {{
    _s: new Set(),
    add(c) {{ this._s.add(c); }},
    remove(c) {{ this._s.delete(c); }},
    contains(c) {{ return this._s.has(c); }},
  }},
}});
const els = {{
  zoomControlWidget: makeEl(),
  zoomControlSep: makeEl(),
  btnZoomOut: makeEl(),
  btnZoomReset: makeEl(),
  btnZoomIn: makeEl(),
}};
const document = {{
  documentElement: {{ style: {{ setProperty(k, v) {{ cssVars[k] = v; }} }} }},
  getElementById(id) {{ return els[id] || null; }},
}};
const cmEditor = {{ view: {{ requestMeasure() {{ measured += 1; }} }} }};
function getActiveTab() {{ return activeTab; }}
function scheduleSessionSave() {{ saveScheduled += 1; }}
function applyMediaImageZoomUi(tab) {{ imageUiCalls += 1; syncZoomControlUi(tab); }}

eval(src.slice(s, e));

// Markdown/Texto: faixa 60-200, passo 10
assert.deepStrictEqual(getActiveZoomRange(), {{ mode: 'text', min: 60, max: 200, step: 10 }});
assert.strictEqual(adjustZoom(1), 110);
assert.strictEqual(globalState.zoomPercent, 110);
assert.strictEqual(cssVars['--editor-zoom-factor'], '1.1');
assert.strictEqual(els.btnZoomReset.textContent, '110%');
assert.ok(measured >= 1 && saveScheduled >= 1);

assert.strictEqual(applyZoom(999), 200);
assert.strictEqual(els.btnZoomIn.disabled, true);
assert.strictEqual(applyZoom(10), 60);
assert.strictEqual(els.btnZoomOut.disabled, true);
assert.strictEqual(resetZoom(), 100);
assert.strictEqual(cssVars['--editor-zoom-factor'], '1');

// Office reutiliza faixa de texto
activeTab = {{ fileType: 'spreadsheet' }};
assert.strictEqual(getActiveZoomRange().mode, 'text');
assert.strictEqual(adjustZoom(1), 110);

// Imagem: faixa 20-400, passo 20, sai de imageFit
activeTab = {{ fileType: 'image', imageZoom: 100, imageFit: true }};
assert.strictEqual(getActiveZoomRange().mode, 'image');
assert.strictEqual(adjustZoom(1), 120);
assert.strictEqual(activeTab.imageFit, false);
assert.strictEqual(activeTab.imageZoom, 120);
assert.strictEqual(els.btnZoomReset.textContent, '120%');
assert.ok(imageUiCalls >= 1);
assert.strictEqual(applyZoom(500), 400);
assert.strictEqual(applyZoom(5), 20);
assert.strictEqual(resetZoom(), 100);

// PDF: oculta e desabilita controle
activeTab = {{ fileType: 'pdf' }};
assert.strictEqual(getActiveZoomRange().disabled, true);
assert.strictEqual(adjustZoom(1), null);
syncZoomControlUi();
assert.strictEqual(els.zoomControlWidget.classList.contains('hidden'), true);
assert.strictEqual(els.btnZoomIn.disabled, true);

console.log('ISSUE_385_OK');
"""
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"Erro Node issue #385: {proc.stderr}\n{proc.stdout}"
    assert "ISSUE_385_OK" in proc.stdout


def test_issue_393_task_link_modal_cm6_redo_block_and_shortcuts():
    """Valida as 5 melhorias da issue #393 no markdown-viewer."""
    import subprocess

    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    app_js = (mv_dir / "ui" / "app.js").read_text(encoding="utf-8")
    index_html = (mv_dir / "ui" / "index.html").read_text(encoding="utf-8")
    cm_editor = (mv_dir / "ui" / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    readme = (mv_dir / "README.md").read_text(encoding="utf-8")

    # 1. Lista de tarefas simplificada sem exemplos + cursorAtEnd
    assert "placeholder: '- [ ] '" in app_js
    assert "Item pendente" not in app_js
    assert "cursorAtEnd: true" in app_js

    # 2. Modal Inserir Link (Ctrl+Click / Ctrl+K) + validação de esquema
    assert 'id="modalInsertLink"' in index_html
    assert "e.ctrlKey || e.metaKey" in app_js
    assert "key === 'k' && !e.shiftKey" in app_js
    assert "openInsertLinkModal();" in app_js

    # Testa validateSafeLinkUrl via Node
    start = app_js.index("function validateSafeLinkUrl(")
    end = app_js.index("function getEditorSelectionText(")
    fn_code = app_js[start:end]
    node_code = f"""
const assert = require('assert');
{fn_code}
assert.strictEqual(validateSafeLinkUrl('https://example.com').valid, true);
assert.strictEqual(validateSafeLinkUrl('http://localhost:8080/a').valid, true);
assert.strictEqual(validateSafeLinkUrl('mailto:a@b.com').valid, true);
assert.strictEqual(validateSafeLinkUrl('#secao').valid, true);
assert.strictEqual(validateSafeLinkUrl('./docs/guia.md').valid, true);
assert.strictEqual(validateSafeLinkUrl('').valid, false);
assert.strictEqual(validateSafeLinkUrl('javascript:alert(1)').valid, false);
assert.strictEqual(validateSafeLinkUrl('DATA:text/html,<script>').valid, false);
assert.strictEqual(validateSafeLinkUrl('vbscript:msgbox(1)').valid, false);
assert.strictEqual(validateSafeLinkUrl('ftp://host/file').valid, false);
console.log('LINK_VAL_OK');
"""
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, f"Erro Node validateSafeLinkUrl: {proc.stderr}"
    assert "LINK_VAL_OK" in proc.stdout

    # 3. Ctrl+Shift+Z (redo) no CodeMirror 6
    assert "Ctrl-Shift-z" in cm_editor
    assert "Ctrl-Shift-Z" in cm_editor
    assert "redo" in cm_editor

    # 4. Seleção em blocos (rectangularSelection + crosshairCursor)
    assert "rectangularSelection()" in cm_editor
    assert "crosshairCursor()" in cm_editor

    # 5. Modal de Atalhos (botão + Ctrl+/ + F1) e README
    assert 'id="modalShortcuts"' in index_html
    assert 'id="btnOpenShortcuts"' in index_html
    assert "e.key === '/' && !e.shiftKey" in app_js
    assert "e.key === 'F1'" in app_js
    assert "Ctrl + K" in readme
    assert "Ctrl + Shift + Z" in readme
    assert "Alt + Arrastar" in readme
    assert "Ctrl + /" in readme


def test_issue_402_image_insert_and_preview_resolution(tmp_path: Path):
    """Valida cópia para ./assets/, colisão, relativo direto, bloqueio de extensão e resolve_preview_image."""
    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    import importlib.util

    spec = importlib.util.spec_from_file_location("mv_domain_402", mv_dir / "domain.py")
    assert spec and spec.loader
    mv_domain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv_domain)

    # Pasta do documento .md
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    md_file = docs_dir / "guia.md"
    md_file.write_text("# Guia\n", encoding="utf-8")

    # 1. Imagem já dentro da pasta do .md -> caminho relativo POSIX direto (sem copiar)
    inner_dir = docs_dir / "prints"
    inner_dir.mkdir()
    inner_img = inner_dir / "tela.png"
    inner_img.write_bytes(b"\x89PNG\r\n\x1a\nINNER")
    res_inner = mv_domain.prepare_image_for_markdown(str(inner_img), str(md_file))
    assert res_inner["success"] is True
    assert res_inner["copied"] is False
    assert res_inner["markdown_path"] == "prints/tela.png"

    # 2. Imagem externa -> cópia para ./assets/ e tratamento de colisão
    ext_dir = tmp_path / "downloads"
    ext_dir.mkdir()
    ext_img = ext_dir / "foto print.png"
    ext_img.write_bytes(b"\x89PNG\r\n\x1a\nEXT1")
    res_copy1 = mv_domain.prepare_image_for_markdown(str(ext_img), str(md_file))
    assert res_copy1["success"] is True
    assert res_copy1["copied"] is True
    assert res_copy1["markdown_path"] == "assets/foto-print.png"
    assert (docs_dir / "assets" / "foto-print.png").is_file()

    # Segunda imagem com mesmo nome e conteúdo diferente -> sufixo -2
    ext_dir2 = tmp_path / "downloads2"
    ext_dir2.mkdir()
    ext_img2 = ext_dir2 / "foto print.png"
    ext_img2.write_bytes(b"\x89PNG\r\n\x1a\nEXT_DIFFERENT_BYTES")
    res_copy2 = mv_domain.prepare_image_for_markdown(str(ext_img2), str(md_file))
    assert res_copy2["success"] is True
    assert res_copy2["markdown_path"] == "assets/foto-print-2.png"

    # 3. Aba não salva -> requires_save=True
    res_unsaved = mv_domain.prepare_image_for_markdown(str(ext_img), "")
    assert res_unsaved["success"] is False
    assert res_unsaved.get("requires_save") is True

    # 4. Extensão não permitida é bloqueada
    bad_file = ext_dir / "malware.exe"
    bad_file.write_bytes(b"MZ")
    res_bad = mv_domain.prepare_image_for_markdown(str(bad_file), str(md_file))
    assert res_bad["success"] is False

    # 5. resolve_preview_image resolve caminho relativo para data:image/png;base64,...
    res_prev = mv_domain.resolve_preview_image(str(md_file), "assets/foto-print.png")
    assert res_prev["success"] is True
    assert res_prev["data_url"].startswith("data:image/png;base64,")

    # 6. Arquivo inexistente e limite de 10 MB
    assert mv_domain.resolve_preview_image(str(md_file), "assets/nao-existe.png")["success"] is False
    big_img = docs_dir / "assets" / "gigante.png"
    big_img.write_bytes(b"0" * (mv_domain.MAX_PREVIEW_IMAGE_BYTES + 1))
    assert mv_domain.resolve_preview_image(str(md_file), "assets/gigante.png")["success"] is False

    # 7. UI hooks e README
    app_js = (mv_dir / "ui" / "app.js").read_text(encoding="utf-8")
    readme = (mv_dir / "README.md").read_text(encoding="utf-8")
    assert "handleInsertImageFromDisk();" in app_js
    assert "resolvePreviewImages(preview," in app_js
    assert "svg\\+xml" in app_js
    assert "Ctrl + Click" in readme and "Inserir Imagem" in readme


def test_issue_414_encode_local_image_path(tmp_path: Path):
    """Valida percent-encoding de espaços, parênteses e acentos ao inserir imagem local (#414)."""
    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    import importlib.util

    spec = importlib.util.spec_from_file_location("mv_domain_414", mv_dir / "domain.py")
    assert spec and spec.loader
    mv_domain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv_domain)

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    md_file = docs_dir / "guia.md"
    md_file.write_text("# Guia\n", encoding="utf-8")

    # 1. Mesma pasta com espaço e parênteses: imagem (31).png
    same_img = docs_dir / "imagem (31).png"
    same_img.write_bytes(b"\x89PNG\r\n\x1a\nSAME")
    res_same = mv_domain.prepare_image_for_markdown(str(same_img), str(md_file))
    assert res_same["success"] is True
    assert res_same["copied"] is False
    assert res_same["markdown_path"] == "imagem%20%2831%29.png"
    assert res_same["alt_text"] == "imagem (31)"
    prev_same = mv_domain.resolve_preview_image(str(md_file), res_same["markdown_path"])
    assert prev_same["success"] is True
    assert prev_same["data_url"].startswith("data:image/png;base64,")

    # 2. Subpasta com espaço, acento e parênteses
    sub_dir = docs_dir / "minha pasta"
    sub_dir.mkdir()
    sub_img = sub_dir / "relatório (1).png"
    sub_img.write_bytes(b"\x89PNG\r\n\x1a\nSUB")
    res_sub = mv_domain.prepare_image_for_markdown(str(sub_img), str(md_file))
    assert res_sub["success"] is True
    assert res_sub["copied"] is False
    assert res_sub["markdown_path"] == "minha%20pasta/relat%C3%B3rio%20%281%29.png"
    prev_sub = mv_domain.resolve_preview_image(str(md_file), res_sub["markdown_path"])
    assert prev_sub["success"] is True
    assert prev_sub["data_url"].startswith("data:image/png;base64,")

    # 3. Imagem externa com espaço e parênteses copiada para ./assets/
    ext_dir = tmp_path / "externas"
    ext_dir.mkdir()
    ext_img = ext_dir / "foto externa (2).png"
    ext_img.write_bytes(b"\x89PNG\r\n\x1a\nEXT")
    res_ext = mv_domain.prepare_image_for_markdown(str(ext_img), str(md_file))
    assert res_ext["success"] is True
    assert res_ext["copied"] is True
    assert res_ext["markdown_path"] == "assets/foto-externa-%282%29.png"
    prev_ext = mv_domain.resolve_preview_image(str(md_file), res_ext["markdown_path"])
    assert prev_ext["success"] is True
    assert prev_ext["data_url"].startswith("data:image/png;base64,")

    # 4. ui/app.js escapa colchetes no alt e faz encoding defensivo de espaços/parênteses
    app_js = (mv_dir / "ui" / "app.js").read_text(encoding="utf-8")
    assert r"rawAlt.replace(/([\[\]])/g, '\\$1')" in app_js
    assert "/[\\s()]/.test(rawPath)" in app_js


def test_issue_417_explorer_f2_and_dnd(tmp_path: Path):
    """Valida atalho F2, drag-and-drop isolado no Explorador e regras de move_path (#417)."""
    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    import importlib.util

    spec = importlib.util.spec_from_file_location("mv_domain_417", mv_dir / "domain.py")
    assert spec and spec.loader
    mv_domain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv_domain)

    app_js = (mv_dir / "ui" / "app.js").read_text(encoding="utf-8")
    index_html = (mv_dir / "ui" / "index.html").read_text(encoding="utf-8")
    style_css = (mv_dir / "ui" / "style.css").read_text(encoding="utf-8")

    # 1. Atalho F2 e seleção no Explorador
    assert "explorerSelectedTarget" in app_js
    assert "handleExplorerF2Rename()" in app_js
    assert "e.key === 'F2'" in app_js
    assert 'tabindex="0"' in app_js
    assert "<kbd>F2</kbd>" in index_html

    # 2. Drag-and-drop interno isolado do overlay global de window
    assert "EXPLORER_DRAG_MIME = 'application/x-toolbox-explorer-path'" in app_js
    assert 'draggable="true"' in app_js
    assert "isExplorerInternalDragEvent(e)" in app_js
    assert "container.ondragstart" in app_js
    assert "container.ondrop" in app_js

    # 3. Regras CSS de seleção e arraste
    assert ".file-tree-row.is-selected" in style_css
    assert ".file-tree-row.is-dragging" in style_css
    assert ".file-tree-row.is-drop-target" in style_css
    assert "#fileTreeList.is-root-drop-target" in style_css

    # 4. Regras de segurança de domain.move_path
    root = tmp_path / "vault"
    root.mkdir()
    sub_a = root / "pasta_a"
    sub_a.mkdir()
    sub_b = root / "pasta_b"
    sub_b.mkdir()
    nested = sub_a / "interna"
    nested.mkdir()
    doc = sub_a / "nota.md"
    doc.write_text("# Nota", encoding="utf-8")

    # Bloqueia mover a raiz
    assert mv_domain.move_path(str(root), str(sub_a), str(root))["success"] is False
    # Bloqueia mover pasta para dentro de si mesma / subpasta
    assert mv_domain.move_path(str(sub_a), str(sub_a), str(root))["success"] is False
    assert mv_domain.move_path(str(sub_a), str(nested), str(root))["success"] is False
    # Bloqueia escape de root_path
    outside = tmp_path / "fora"
    outside.mkdir()
    assert mv_domain.move_path(str(doc), str(outside), str(root))["success"] is False

    # Move para subpasta e volta para raiz
    res_move = mv_domain.move_path(str(doc), str(sub_b), str(root))
    assert res_move["success"] is True
    assert (sub_b / "nota.md").is_file()
    res_root = mv_domain.move_path(str(sub_b / "nota.md"), str(root), str(root))
    assert res_root["success"] is True
    assert (root / "nota.md").is_file()


def test_issue_416_tables_wrap_and_end_key():
    """Valida modo Tabelas independente de Total e teclas End/Shift+End no CodeMirror 6 (#416)."""
    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    cm_editor = (mv_dir / "ui" / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    bundle = (mv_dir / "ui" / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")
    style_css = (mv_dir / "ui" / "style.css").read_text(encoding="utf-8")

    # 1. cursorLineEnd e selectLineEnd importados e registrados antes de defaultKeymap
    assert "cursorLineEnd" in cm_editor
    assert "selectLineEnd" in cm_editor
    end_idx = cm_editor.index("{ key: 'End', run: cursorLineEnd, preventDefault: true }")
    shift_end_idx = cm_editor.index("{ key: 'Shift-End', run: selectLineEnd, preventDefault: true }")
    default_idx = cm_editor.index("...defaultKeymap")
    assert end_idx < default_idx
    assert shift_end_idx < default_idx

    # 2. requestMeasure() chamado em setWrapMode() e classe cm-wrap-tables aplicada no modo 'tables'
    assert "view.requestMeasure();" in cm_editor
    assert "cm-wrap-tables" in cm_editor

    # 3. Regras CSS isolam largura de .cm-content no modo Tabelas e habilitam scroll na linha de tabela
    assert ".cm-editor.cm-wrap-tables .cm-content" in style_css
    assert "max-width: 100%;" in style_css
    assert "overflow-x: auto;" in style_css

    # 4. Bundle offline sincronizado com cm-editor.js
    assert "cm-wrap-tables" in bundle
    assert "requestMeasure" in bundle
    assert "Shift-End" in bundle


def test_issue_422_image_regex_order_and_local_src_preservation():
    """Valida ordem imagem-antes-de-link em markdown-field.js e preservação de data-local-src (#422)."""
    mv_dir = Path(__file__).resolve().parent.parent / "plugins" / "markdown-viewer"
    mf_path = mv_dir / "ui" / "vendor" / "markdown-field.js"
    mf_js = mf_path.read_text(encoding="utf-8")
    app_js = (mv_dir / "ui" / "app.js").read_text(encoding="utf-8")

    # 1. Regex de imagem (!\[) vem antes da regex de link (\[)
    img_idx = mf_js.index(r"s.replace(/!\[([^\]]*)\]\(([^)]+)\)/g")
    link_idx = mf_js.index(r"s.replace(/\[([^\]]+)\]\(([^)]+)\)/g")
    assert img_idx < link_idx

    # 2. Execução real via Node garante <img> para imagem e <a> para link comum
    script = f"""
    const fs = require('fs');
    const code = fs.readFileSync({str(mf_path)!r}, 'utf8');
    const vm = require('vm');
    const ctx = vm.createContext({{ window: {{}}, console }});
    vm.runInContext(code, ctx);
    const htmlImg = ctx.inlineMarkdown('![imagem (31)](imagem%20%2831%29.png)');
    const htmlLink = ctx.inlineMarkdown('[doc](https://example.com)');
    console.log(JSON.stringify({{ htmlImg, htmlLink }}));
    """
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout.strip())
    assert '<img src="imagem%20%2831%29.png" alt="imagem (31)"' in data["htmlImg"]
    assert "!<a" not in data["htmlImg"]
    assert '<a href="https://example.com"' in data["htmlLink"]

    # 3. Sanitizador preserva data-local-src com bloqueio de esquemas inseguros e resolvePreviewImages o consome
    assert "img: new Set(['src', 'data-local-src', 'alt', 'title', 'width', 'height'])" in app_js
    assert "function isSafeLocalImgSrc(" in app_js
    assert 'data-local-src="${escapePreviewAttr(trimmedSrc)}"' in app_js
    assert "el.setAttribute('data-local-src', trimmedSrc);" in app_js
    assert "img.getAttribute('data-local-src') || img.getAttribute('src')" in app_js
    assert "img.removeAttribute('data-local-src');" in app_js





