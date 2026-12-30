import importlib.util
import json
from pathlib import Path
import re
import pytest

pytestmark = pytest.mark.plugin("stract-json")

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "stract-json"
DOMAIN_PATH = PLUGIN_DIR / "domain.py"
MAIN_PATH = PLUGIN_DIR / "main.py"
PLUGIN_JSON_PATH = PLUGIN_DIR / "plugin.json"

spec_dom = importlib.util.spec_from_file_location("test_stract_json_domain", DOMAIN_PATH)
stract_domain = importlib.util.module_from_spec(spec_dom)
spec_dom.loader.exec_module(stract_domain)

spec_main = importlib.util.spec_from_file_location("test_stract_json_main", MAIN_PATH)
stract_main = importlib.util.module_from_spec(spec_main)
spec_main.loader.exec_module(stract_main)


def test_manifest_m3():
    assert PLUGIN_JSON_PATH.exists()
    data = json.loads(PLUGIN_JSON_PATH.read_text(encoding="utf-8"))
    assert data.get("theme_version") == "material-3"
    assert data.get("icon") == "scan-search"
    assert re.fullmatch(r"\d+\.\d+\.\d+", str(data.get("version", "")))


def test_scan_search_icon_and_taskbar_helper():
    icon_path = stract_domain.SCAN_SEARCH_ICON_PATH
    assert icon_path.exists()
    assert icon_path.suffix == ".ico"
    assert icon_path.stat().st_size > 0

    res = stract_domain.set_window_taskbar_icon(icon_path=icon_path, hwnd=None)
    assert isinstance(res, bool)


def test_extract_json_from_raw_text():
    log_line = '2026-08-26 10:00:00 INFO [Service] Response: {"user_id": 12345, "status": "active", "roles": ["admin", "editor"]}'
    res = stract_domain.extract_json_from_text(log_line)
    assert res["success"] is True
    assert res["count"] == 1
    assert len(res["items"]) == 1
    parsed = json.loads(res["items"][0])
    assert parsed["user_id"] == 12345


def test_extract_specific_field():
    log_lines = """
    Log 1: {"order": {"id": "ORD-1", "total": 100}}
    Log 2: {"order": {"id": "ORD-2", "total": 250}}
    """
    res = stract_domain.extract_json_from_text(log_lines, target_field="id")
    assert res["success"] is True
    assert res["count"] == 2
    assert "ORD-1" in res["items"]
    assert "ORD-2" in res["items"]


def test_extract_empty_or_invalid():
    res_empty = stract_domain.extract_json_from_text("")
    assert res_empty["success"] is False
    assert res_empty["count"] == 0

    res_invalid = stract_domain.extract_json_from_text("isto é apenas texto puro sem chaves")
    assert res_invalid["success"] is False
    assert res_invalid["count"] == 0


def test_stract_json_api():
    api = stract_main.StractJsonApi()
    res = api.extract_json('{"key": "value"}')
    assert res["success"] is True

    expected_version = json.loads(PLUGIN_JSON_PATH.read_text(encoding="utf-8"))["version"]
    res_ver = api.get_plugin_version()
    assert res_ver["success"] is True
    assert res_ver["version"] == expected_version

    res_copy = api.copy_text("teste de copia")
    assert res_copy["success"] is True


def test_handle_ipc():
    payload = {
        "protocol_version": "1.0",
        "request_id": "req_123",
        "content": '{"service": "auth", "healthy": true}'
    }
    ipc_res = stract_main.handle_ipc(payload)
    assert ipc_res["status"] == "success"
    assert ipc_res["request_id"] == "req_123"
    assert ipc_res["result"]["count"] == 1


# ─────────────────────── Novos testes — Issue #353 ───────────────────────

def test_validate_format_minify_json():
    res_empty = stract_domain.validate_json("   ")
    assert res_empty["valid"] is False
    assert res_empty["empty"] is True

    res_ok = stract_domain.validate_json('{"ação": "ok", "n": 42}')
    assert res_ok["valid"] is True
    assert res_ok["empty"] is False

    bad = '{\n  "a": 1,\n  "b": [1, 2, ]\n}'
    res_err = stract_domain.validate_json(bad)
    assert res_err["valid"] is False
    assert res_err["line"] >= 1
    assert res_err["column"] >= 1
    assert "^" in res_err["snippet"]

    fmt2 = stract_domain.format_json('{"ação":"teste","lista":[1,2]}', indent=2)
    assert fmt2["success"] is True
    assert '"ação": "teste"' in fmt2["text"]
    assert "\n  \"ação\"" in fmt2["text"]

    fmt4 = stract_domain.format_json('{"a":1}', indent=4)
    assert fmt4["success"] is True
    assert '\n    "a": 1' in fmt4["text"]

    mini = stract_domain.minify_json('{\n  "ação": "ok",\n  "v": [1, 2]\n}')
    assert mini["success"] is True
    assert mini["text"] == '{"ação":"ok","v":[1,2]}'

    fmt_bad = stract_domain.format_json("{invalido}")
    assert fmt_bad["success"] is False
    assert "linha" in fmt_bad["error"].lower()

    mini_bad = stract_domain.minify_json("{invalido}")
    assert mini_bad["success"] is False


def test_explorer_tree_and_crud_security(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "a.json").write_text('{"ok": true}', encoding="utf-8")
    (root / "nota.log").write_text("INFO linha", encoding="utf-8")
    (root / "binario.exe").write_text("x", encoding="utf-8")

    tree_json = stract_domain.list_directory_tree(str(root), json_only=True)
    assert tree_json["success"] is True
    names_json = [n["name"] for n in tree_json["tree"]]
    assert "a.json" in names_json
    assert "nota.log" not in names_json
    assert "binario.exe" not in names_json

    tree_all = stract_domain.list_directory_tree(str(root), json_only=False)
    names_all = [n["name"] for n in tree_all["tree"]]
    assert "a.json" in names_all
    assert "nota.log" in names_all
    assert "binario.exe" not in names_all

    # Criação aninhada de pasta e arquivo
    mk = stract_domain.create_directory(str(root), "logs/2026/kibana", str(root))
    assert mk["success"] is True
    assert Path(mk["path"]).is_dir()

    cf = stract_domain.create_file(str(root), "sub/evento.json", str(root), '{"ev": 1}')
    assert cf["success"] is True
    assert Path(cf["path"]).read_text(encoding="utf-8") == '{"ev": 1}'

    # Path traversal bloqueado
    bad_rel = stract_domain.create_file(str(root), "../fora.json", str(root), "{}")
    assert bad_rel["success"] is False

    outside = tmp_path / "fora.txt"
    outside.write_text("x", encoding="utf-8")
    bad_del = stract_domain.delete_path(str(outside), str(root))
    assert bad_del["success"] is False
    assert outside.exists()

    # Renomear
    rn = stract_domain.rename_path(cf["path"], "evento-novo.json", str(root))
    assert rn["success"] is True
    assert Path(rn["new_path"]).exists()
    assert not Path(cf["path"]).exists()

    # Mover
    mv = stract_domain.move_path(rn["new_path"], mk["path"], str(root))
    assert mv["success"] is True
    assert Path(mv["new_path"]).exists()
    assert not Path(rn["new_path"]).exists()

    # Excluir
    dl = stract_domain.delete_path(mv["new_path"], str(root))
    assert dl["success"] is True
    assert not Path(mv["new_path"]).exists()


def test_session_persistence_and_orphan_cleanup(tmp_path: Path, monkeypatch):
    session_dir = tmp_path / "stract_json_session"
    session_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(stract_domain, "get_session_dir", lambda: session_dir)

    # Cria snapshot órfão
    (session_dir / "orfao_123.tmp").write_text("lixo", encoding="utf-8")

    session_data = {
        "activeTabId": "tab_1",
        "viewMode": "reader",
        "theme": "light",
        "editorTheme": "dracula",
        "isExplorerCollapsed": True,
        "tabs": [
            {"id": "tab_1", "title": "log.json", "filePath": "", "dirty": True},
        ],
    }
    res_save = stract_domain.save_session(session_data, {"tab_1": '{"a": 1}'})
    assert res_save["success"] is True
    assert not (session_dir / "orfao_123.tmp").exists()
    assert (session_dir / "tab_1.tmp").exists()

    res_load = stract_domain.load_session()
    assert res_load["success"] is True
    assert res_load["hasSession"] is True
    assert res_load["data"]["viewMode"] == "reader"
    assert res_load["data"]["isExplorerCollapsed"] is True
    assert res_load["data"]["tabs"][0]["content"] == '{"a": 1}'

    stract_domain.delete_tab_snapshot("tab_1")
    assert not (session_dir / "tab_1.tmp").exists()

    stract_domain.clear_all_session()
    assert list(session_dir.glob("*.*")) == []


def test_shared_editor_themes_and_readonly_fallback(tmp_path: Path, monkeypatch):
    shared_dir = tmp_path / "editor_themes"
    legacy_dir = tmp_path / "markdown_viewer_session" / "themes"
    shared_dir.mkdir(parents=True)
    legacy_dir.mkdir(parents=True)

    monkeypatch.setattr(stract_domain, "get_themes_dir", lambda: shared_dir)
    monkeypatch.setattr(stract_domain, "_get_markdown_viewer_themes_dir", lambda: legacy_dir)

    legacy_file = legacy_dir / "md_tema.json"
    legacy_file.write_text(
        json.dumps({"id": "md_tema", "name": "MD Tema", "base": "dark", "colors": {"bg": "#111111"}}),
        encoding="utf-8",
    )

    saved = stract_domain.save_editor_theme({
        "id": "meu_tema",
        "name": "Meu Tema",
        "base": "dark",
        "source": "vscode",
        "colors": {"bg": "#101218", "fg": "#f0f2f5", "key": "#79c0ff"},
    })
    assert saved["success"] is True
    assert (shared_dir / "meu_tema.json").exists()

    listed = stract_domain.list_editor_themes()
    assert listed["success"] is True
    by_id = {t["id"]: t for t in listed["themes"]}
    assert "meu_tema" in by_id
    assert by_id["meu_tema"].get("readonlyFallback") is None
    assert "md_tema" in by_id
    assert by_id["md_tema"]["readonlyFallback"] is True

    # delete_editor_theme NUNCA remove arquivo do diretório legado do markdown-viewer
    del_legacy = stract_domain.delete_editor_theme("md_tema")
    assert del_legacy["success"] is True
    assert del_legacy["deleted"] is False
    assert legacy_file.exists()

    # Path traversal bloqueado
    assert stract_domain.delete_editor_theme("../md_tema")["success"] is False

    # Remoção no diretório compartilhado funciona
    del_ok = stract_domain.delete_editor_theme("meu_tema")
    assert del_ok["success"] is True
    assert del_ok["deleted"] is True
    assert not (shared_dir / "meu_tema.json").exists()


def test_structured_daily_logger_and_retention(tmp_path: Path):
    from datetime import date, datetime

    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    other_log = logs_dir / "toolbox-01-01-2020.log"
    old_log = logs_dir / "stract-json-10-12-2026.log"
    recent_log = logs_dir / "stract-json-25-12-2026.log"
    other_log.write_text("preservar\n", encoding="utf-8")
    old_log.write_text("antigo\n", encoding="utf-8")
    recent_log.write_text("recente\n", encoding="utf-8")

    # Reset cleanup cache to test retention deterministically
    stract_domain._LAST_LOG_CLEANUP_DATE = None
    now = datetime(2026, 12, 29, 12, 0, 0, 123000)
    res = stract_domain.write_log_line("warn", "stract-json.ui", "linha 1\nlinha 2", logs_dir=logs_dir, now=now)
    assert res["success"] is True
    expected_file = logs_dir / "stract-json-29-12-2026.log"
    assert expected_file.exists()
    content = expected_file.read_text(encoding="utf-8")
    assert "[2026-12-29 12:00:00.123] [WARN] [stract-json.ui] linha 1 | linha 2" in content

    assert not old_log.exists()
    assert recent_log.exists()
    assert other_log.exists()
    assert stract_domain.parse_log_date("toolbox-29-12-2026.log") is None
    assert stract_domain.parse_log_date("stract-json-29-12-2026.log") == date(2026, 12, 29)


def test_ui_offline_and_icons_integrity():
    import re

    index_html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    assert "http://" not in index_html
    assert "https://" not in index_html

    for icons_path in [PLUGIN_DIR / "ui" / "icons.js", ROOT / "plugins" / "shared" / "ui" / "icons.js"]:
        icons_js = icons_path.read_text(encoding="utf-8")
        defined_icons = set(re.findall(r'^\s*"?([a-z0-9\-]+)"?\s*:\s*`<svg', icons_js, flags=re.MULTILINE))
        used_icons = set(re.findall(r'data-icon="([a-z0-9\-]+)"', index_html))
        missing = used_icons - defined_icons
        assert not missing, f"Ícones ausentes em {icons_path.name}: {sorted(missing)}"

    required_ids = [
        "btnToggleExplorer", "btnNewExplorerFile", "btnNewExplorerDir", "btnToggleJsonOnly",
        "fileTreeList", "editorCmHost", "editorThemeSelect", "jsonErrorBanner",
        "outlineSection", "btnToggleOutline", "outlineFilterInput", "outlineList",
        "readerFieldFilter", "kibanaMetaBar", "readerContent", "statJsonStatus",
        "tabContextMenu", "explorerContextMenu", "modalEditorTheme", "modalCloseConfirm",
    ]
    for el_id in required_ids:
        assert f'id="{el_id}"' in index_html, f"ID ausente em index.html: {el_id}"


def test_kibana_frontend_helpers_via_node():
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (PLUGIN_DIR / "ui" / "app.js").resolve()
    script = f"""
const assert = require('assert');
const H = require({json.dumps(str(app_js_path))});

// 1. Metadados Kibana
const meta = H.detectKibanaMetadata({{
  _source: {{
    '@timestamp': '2026-12-29T10:00:00Z',
    level: 'ERROR',
    tenant: 'acme',
    contextId: 'ctx-99',
    requestId: 'req-42',
    kubernetes: {{ pod_name: 'api-pod-1' }},
    log: 'falha\\\\nlinha2'
  }}
}});
const map = Object.fromEntries(meta.map(b => [b.label, b]));
assert.strictEqual(map.level.kind, 'error');
assert.strictEqual(map.tenant.value, 'acme');
assert.strictEqual(map.contextId.value, 'ctx-99');
assert.strictEqual(map.requestId.value, 'req-42');
assert.strictEqual(map.pod.value, 'api-pod-1');
assert.ok(map['@timestamp']);

// 2. Strings escapadas
assert.strictEqual(H.hasEscapedContent('a\\\\nb\\\\tc'), true);
assert.strictEqual(H.hasEscapedContent('texto simples'), false);
assert.strictEqual(H.unescapeDisplayString('a\\\\nb\\\\t\\"ok\\"'), 'a\\nb\\t"ok"');

// 3. JSON stringificado aninhado
const nested = H.tryParseNestedJson('{{"inner": 123, "msg": "oi"}}');
assert.deepStrictEqual(nested, {{ inner: 123, msg: 'oi' }});
assert.strictEqual(H.tryParseNestedJson('nao json'), null);

// 4. Extração mista & filtro por campo inclusive dentro de JSON aninhado
const mixed = H.extractJsonClient('2026-12-29 INFO payload={{"payload": "{{\\"target\\": \\"ACHADO\\"}}"}} fim', 'target');
assert.strictEqual(mixed.success, true);
assert.strictEqual(mixed.mode, 'mixed');
assert.deepStrictEqual(mixed.items, ['ACHADO']);

// 5. Fallback string escapada isolada
const esc = H.extractJsonClient('linha1\\\\nlinha2\\\\tdetalhe', '');
assert.strictEqual(esc.success, true);
assert.strictEqual(esc.mode, 'escaped');
assert.strictEqual(esc.items[0], 'linha1\\nlinha2\\tdetalhe');

// 6. Importação de tema VS Code JSONC (comentário + vírgula final)
const vsTheme = `{{
  // comentario
  "name": "Meu VSCode",
  "type": "dark",
  "colors": {{
    "editor.background": "#1e1e1e",
    "editor.foreground": "#d4d4d4",
    "editorLineNumber.foreground": "#858585",
  }},
  "tokenColors": [
    {{ "scope": "string.quoted.double.json", "settings": {{ "foreground": "#ce9178" }} }},
    {{ "scope": "constant.numeric", "settings": {{ "foreground": "#b5cea8" }} }},
  ],
}}`;
const parsedTheme = H.parseImportedEditorTheme(vsTheme, 'fallback');
assert.strictEqual(parsedTheme.source, 'vscode');
assert.strictEqual(parsedTheme.colors.bg, '#1e1e1e');
assert.strictEqual(parsedTheme.colors.string, '#ce9178');
assert.strictEqual(parsedTheme.colors.number, '#b5cea8');

// 7. Validação segura de cores CSS
assert.strictEqual(H.isSafeCssColor('#3b82f6'), true);
assert.strictEqual(H.isSafeCssColor('rgba(10, 20, 30, 0.5)'), true);
assert.strictEqual(H.isSafeCssColor('red; background:url(x)'), false);
console.log('OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node helper tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


# ─────────────────────── Novos testes — Issues #357 & #359 ───────────────────────

def test_cm6_bundle_offline_and_default_dracula_theme():
    vendor_dir = PLUGIN_DIR / "ui" / "vendor"
    cm_editor = vendor_dir / "cm-editor.js"
    cm_bundle = vendor_dir / "codemirror.bundle.js"
    assert cm_editor.is_file()
    assert cm_bundle.is_file()
    assert cm_bundle.stat().st_size > 100_000

    index_html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'src="vendor/codemirror.bundle.js"' in index_html
    assert 'id="editorCmHost"' in index_html
    assert 'id="editorTextarea"' not in index_html

    app_js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert "editorTheme: 'dracula'" in app_js
    assert "code: 'string'" in app_js
    assert "strong: 'null'" in app_js
    assert "quote: 'gutter'" in app_js
    assert "list: 'boolean'" in app_js
    assert "table: 'key'" in app_js
    assert "caret: 'accent'" in app_js


def test_single_pass_escapes_and_outline_entries_via_node():
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (PLUGIN_DIR / "ui" / "app.js").resolve()
    script = f"""
const assert = require('assert');
const H = require({json.dumps(str(app_js_path))});

// 1. Parser single-pass de escapes (incl. duplo escape, unicode, barra escapada)
assert.strictEqual(H.unescapeDisplayString('a\\\\r\\\\nb\\\\tc'), 'a\\nb\\tc');
assert.strictEqual(H.unescapeDisplayString('\\\\"ok\\\\" \\\\/ \\\\u0041'), '"ok" / A');
assert.strictEqual(H.unescapeDisplayString('\\\\\\\\n'), '\\\\n');
assert.strictEqual(H.unescapeDisplayString('\\\\\\\\\\\\\\\\'), '\\\\\\\\');

// 2. shouldExpandStringValue cobre escapes literais e quebras/tabs reais pós-JSON.parse
assert.strictEqual(H.shouldExpandStringValue('linha1\\nlinha2'), true);
assert.strictEqual(H.shouldExpandStringValue('col1\\tcol2'), true);
assert.strictEqual(H.shouldExpandStringValue('a\\\\nb'), true);
assert.strictEqual(H.shouldExpandStringValue('\\\\u00e7'), true);
assert.strictEqual(H.shouldExpandStringValue('simples sem escape'), false);

// 3. Mapeamento completo aliasMap de tema do markdown-viewer
const mdTheme = JSON.stringify({{
  name: 'MD Dracula Custom',
  base: 'dark',
  colors: {{
    bg: '#1b1d26',
    fg: '#f8f8f2',
    heading: '#bd93f9',
    code: '#50fa7b',
    comment: '#6272a4',
    keyword: '#ff79c6',
    strong: '#ffb86c',
    link: '#8be9fd',
    selection: '#44475a'
  }}
}});
const imported = H.parseImportedEditorTheme(mdTheme, 'md');
assert.strictEqual(imported.colors.key, '#bd93f9');
assert.strictEqual(imported.colors.string, '#50fa7b');
assert.strictEqual(imported.colors.gutter, '#6272a4');
assert.strictEqual(imported.colors.boolean, '#ff79c6');
assert.strictEqual(imported.colors.null, '#ffb86c');
assert.strictEqual(imported.colors.accent, '#8be9fd');
assert.strictEqual(imported.colors.selection, '#44475a');

// 4. buildOutlineEntries — JSON válido (objeto, array e JSON aninhado)
const rawJson = JSON.stringify({{
  service: 'auth',
  items: [{{ id: 1 }}, {{ id: 2 }}],
  payload: JSON.stringify({{ nestedKey: 'val' }})
}}, null, 2);
const olValid = H.buildOutlineEntries(rawJson);
assert.ok(olValid.length >= 4);
const serviceEntry = olValid.find(e => e.path === '$.service');
assert.ok(serviceEntry && serviceEntry.line === 2);
const payloadEntry = olValid.find(e => e.path === '$.payload');
assert.ok(payloadEntry && payloadEntry.hasNestedJson === true);
assert.ok(olValid.some(e => e.path === '$.items[0]'));
assert.ok(olValid.some(e => e.path === '$.payload__nested.nestedKey'));

// 5. buildOutlineEntries — Log misto Kibana
const mixedRaw = '2026-12-29 INFO {{"level":"ERROR","contextId":"ctx-1","msg":"falhou"}}';
const olMixed = H.buildOutlineEntries(mixedRaw);
assert.ok(olMixed.length >= 1);
assert.strictEqual(olMixed[0].label, 'JSON #1');
assert.strictEqual(olMixed[0].kind, 'kibana-log');
assert.strictEqual(olMixed[0].kibanaLevel.kind, 'error');
assert.ok(olMixed[0].summary.includes('ctx-1'));

// 6. buildOutlineEntries — vazio / inválido
assert.deepStrictEqual(H.buildOutlineEntries(''), []);
assert.deepStrictEqual(H.buildOutlineEntries('{{invalido'), []);
console.log('OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #357/#359 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


# ─────────────────────── Novos testes — Issue #362 ───────────────────────

def test_issue_362_ui_contracts_and_bracket_colorizer():
    index_html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    assert "Copiar Formatado" in index_html
    assert "Copiar Todos" not in index_html
    assert 'id="readerContent" class="reader-content" tabindex="-1"' in index_html

    style_css = (PLUGIN_DIR / "ui" / "style.css").read_text(encoding="utf-8")
    for i in range(6):
        assert f"--cm-bracket-{i}:" in style_css
        assert f".cm-bracket-depth-{i}" in style_css
        assert f".bracket-depth-{i}" in style_css
    assert "user-select: none" in style_css

    cm_src = (PLUGIN_DIR / "ui" / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    assert "bracketPairColorizer" in cm_src
    assert "buildBracketPairDecorations" in cm_src
    assert "OPEN_BRACKETS" in cm_src

    cm_bundle = (PLUGIN_DIR / "ui" / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")
    assert "cm-bracket-depth-" in cm_bundle


def test_format_visual_reader_text_via_node():
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (PLUGIN_DIR / "ui" / "app.js").resolve()
    script = f"""
const assert = require('assert');
const H = require({json.dumps(str(app_js_path))});

// 1. JSON válido com string escapada e JSON stringificado aninhado
const raw = JSON.stringify({{
  msg: 'linha1\\\\nlinha2\\\\tdetalhe',
  inner: JSON.stringify({{ a: 1, b: [true, null] }})
}});
const res = H.extractJsonClient(raw, '');
const formatted = H.formatVisualReaderText(res, '');
assert.ok(formatted.includes('linha1\\n    linha2\\tdetalhe'), 'Escapes expandidos e indentados: ' + formatted);
assert.ok(formatted.includes('"a": 1'), 'JSON stringificado aninhado expandido: ' + formatted);
assert.ok(formatted.includes('true'), formatted);
assert.ok(!formatted.includes('{{\\\\"a\\\\":1}}'), 'Não deve manter JSON aninhado como string bruta');

// 2. Com filtro de campo
const resField = H.extractJsonClient(raw, 'inner');
const fmtField = H.formatVisualReaderText(resField, 'inner');
assert.ok(fmtField.startsWith('{{'));
assert.ok(fmtField.includes('"a": 1'));

// 3. String escapada isolada
const resEsc = H.extractJsonClient('oi\\\\nmundo', '');
assert.strictEqual(H.formatVisualReaderText(resEsc, ''), 'oi\\nmundo');

// 4. Vazio / inválido
assert.strictEqual(H.formatVisualReaderText(H.extractJsonClient('', ''), ''), '');
assert.strictEqual(H.formatVisualReaderText(H.extractJsonClient('texto puro', ''), ''), '');
console.log('OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #362 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


# ─────────────────────── Novos testes — Issue #365 ───────────────────────

def test_issue_365_reader_copy_and_bracket_specificity():
    style_css = (PLUGIN_DIR / "ui" / "style.css").read_text(encoding="utf-8")

    # 1. .json-toggle e .json-toggle-spacer com user-select: none (evita copiar ▾/▸)
    toggle_start = style_css.index(".json-toggle {")
    toggle_block = style_css[toggle_start:style_css.index("}", toggle_start)]
    assert "user-select: none" in toggle_block

    spacer_start = style_css.index(".json-toggle-spacer {")
    spacer_block = style_css[spacer_start:style_css.index("}", spacer_start)]
    assert "user-select: none" in spacer_block

    # 2. .json-line sem display: flex (evita \n entre tokens na seleção nativa)
    line_start = style_css.index(".json-line {")
    line_block = style_css[line_start:style_css.index("}", line_start)]
    assert "display: flex" not in line_block
    assert "display: block" in line_block

    # 3. Regras .json-punct.bracket-depth-N e .cm-bracket-depth-N span após .json-punct
    punct_idx = style_css.index(".json-punct { color: var(--cm-punct); }")
    for i in range(6):
        rule = f".json-punct.bracket-depth-{i}, .cm-bracket-depth-{i}, .cm-bracket-depth-{i} span"
        pos = style_css.index(rule)
        assert pos > punct_idx, f"Regra {rule} deve vir após .json-punct"

    # 4. cm-editor.js não força --cm-punct em brace/squareBracket/bracket
    cm_src = (PLUGIN_DIR / "ui" / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    assert "t.brace" not in cm_src
    assert "t.squareBracket" not in cm_src
    assert "t.bracket" not in cm_src

    # 5. copyTextSafe prioriza navigator.clipboard.writeText e Ctrl+A/C usa formatVisualReaderText
    app_js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    copy_fn_start = app_js.index("async function copyTextSafe(")
    copy_fn_body = app_js[copy_fn_start:app_js.index("function getBasename(")]
    assert copy_fn_body.index("navigator.clipboard.writeText") < copy_fn_body.index("state.api.copy_text")
    assert "state.readerSelectAllActive = true" in app_js
    assert "formatVisualReaderText(state.lastReaderResult, field)" in app_js


# ─────────────────────── Novos testes — Issue #369 ───────────────────────

def test_issue_369_resolve_office_viewer_dir_and_assets(tmp_path: Path, monkeypatch):
    """Issue #369: resolução dinâmica do office-viewer, status e allowlist de assets."""
    fake_home = tmp_path / "home"
    fake_ov = fake_home / ".toolbox" / "plugins" / "office-viewer"
    vendor_dir = fake_ov / "ui" / "vendor"
    vendor_dir.mkdir(parents=True)
    (fake_ov / "domain.py").write_text("def read_document_file(p, encoding='auto', force=False):\n    return {'success': True, 'type': 'csv'}\n", encoding="utf-8")
    (vendor_dir / "xlsx.full.min.js").write_text("window.XLSX = {};", encoding="utf-8")
    (vendor_dir / "mammoth.browser.min.js").write_text("window.mammoth = {};", encoding="utf-8")

    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.delenv("APPDATA", raising=False)

    assert stract_domain.resolve_office_viewer_dir() == fake_ov.resolve()

    status = stract_domain.get_office_viewer_status()
    assert status["available"] is True
    assert status["path"] == str(fake_ov.resolve())
    assert status["assets"]["xlsx"].endswith("xlsx.full.min.js")
    assert status["assets"]["mammoth"].endswith("mammoth.browser.min.js")

    ok_asset = stract_domain.get_office_viewer_asset("mammoth")
    assert ok_asset["success"] is True
    assert "window.mammoth" in ok_asset["content"]

    assert stract_domain.get_office_viewer_asset("../domain.py")["success"] is False

    # Confirma que os bundles pesados NÃO foram copiados para dentro de stract-json
    sj_vendor = PLUGIN_DIR / "ui" / "vendor"
    assert not (sj_vendor / "xlsx.full.min.js").exists()
    assert not (sj_vendor / "mammoth.browser.min.js").exists()


def test_issue_369_read_preview_file_and_readonly_rules(tmp_path: Path, monkeypatch):
    """Issue #369: preview imagem/SVG/PDF, limite 25MB, Office presente/ausente e trava não-.json."""
    img_path = tmp_path / "captura.svg"
    img_path.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8")
    res_img = stract_domain.read_preview_file(str(img_path))
    assert res_img["success"] is True
    assert res_img["fileType"] == "image"
    assert res_img["readOnly"] is True
    assert res_img["data_url"].startswith("data:image/svg+xml;base64,")
    assert "<script>" not in res_img["data_url"]

    pdf_path = tmp_path / "evidencia.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%evidencia\n")
    res_pdf = stract_domain.read_preview_file(str(pdf_path))
    assert res_pdf["success"] is True
    assert res_pdf["fileType"] == "pdf"
    assert res_pdf["readOnly"] is True
    assert res_pdf["mime"] == "application/pdf"
    assert res_pdf["base64"]

    # Extensão inválida e arquivo ausente
    exe_path = tmp_path / "bin.exe"
    exe_path.write_bytes(b"MZ")
    assert stract_domain.read_preview_file(str(exe_path))["success"] is False
    assert stract_domain.read_preview_file(str(tmp_path / "sumiu.png"))["success"] is False

    # Limite 25 MB
    big_pdf = tmp_path / "enorme.pdf"
    big_pdf.write_bytes(b"0")
    monkeypatch.setattr(stract_domain, "MAX_FILE_SIZE_BYTES", 0)
    res_big = stract_domain.read_preview_file(str(big_pdf))
    assert res_big["success"] is False
    assert "limite" in res_big["error"].lower()
    monkeypatch.setattr(stract_domain, "MAX_FILE_SIZE_BYTES", 25 * 1024 * 1024)

    # Regra estrita: apenas .json permite edição e salvamento
    json_file = tmp_path / "payload.json"
    log_file = tmp_path / "app.log"
    json_file.write_text('{"ok": true}', encoding="utf-8")
    log_file.write_text("INFO log", encoding="utf-8")

    assert stract_domain.read_text_file(str(json_file))["readOnly"] is False
    assert stract_domain.read_text_file(str(log_file))["readOnly"] is True
    assert stract_domain.save_text_file(str(json_file), '{"ok": false}')["success"] is True
    assert stract_domain.save_text_file(str(log_file), "mutado")["success"] is False
    assert stract_domain.save_text_file(str(pdf_path), "x")["success"] is False

    api = stract_main.StractJsonApi()
    res_api_save = api.save_file(str(log_file), "mutado")
    assert res_api_save["success"] is False
    assert res_api_save.get("readOnly") is True
    assert api.save_file_dialog("x", str(pdf_path), "evidencia.pdf")["success"] is False

    # Office com office-viewer presente (pasta irmã real)
    csv_path = tmp_path / "incidentes.csv"
    csv_path.write_text("id,sev\n1,HIGH\n", encoding="utf-8")
    res_csv = stract_domain.read_preview_file(str(csv_path))
    assert res_csv["success"] is True
    assert res_csv["fileType"] == "spreadsheet"
    assert res_csv["readOnly"] is True
    assert res_csv["officeViewerAvailable"] is True
    assert "HIGH" in res_csv["text"]

    # Office com office-viewer ausente -> card amigável
    monkeypatch.setattr(stract_domain, "resolve_office_viewer_dir", lambda: None)
    res_missing = stract_domain.read_preview_file(str(csv_path))
    assert res_missing["success"] is True
    assert res_missing["officeViewerMissing"] is True
    assert res_missing["readOnly"] is True
    assert "office-viewer" in res_missing["message"]
    assert "Marketplace" in res_missing["message"]


def test_issue_369_explorer_types_and_hot_exit_no_binary(tmp_path: Path, monkeypatch):
    """Issue #369: Explorador com tipos diferenciados e Hot Exit sem base64/binário."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "ev.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "rel.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "tab.xlsx").write_bytes(b"PK\x03\x04")
    (tmp_path / "doc.docx").write_bytes(b"PK\x03\x04")

    res_all = stract_domain.list_directory_tree(str(tmp_path), json_only=False)
    assert res_all["success"] is True
    by_name = {n["name"]: n["file_type"] for n in res_all["tree"] if n["type"] == "file"}
    assert by_name == {
        "a.json": "json",
        "doc.docx": "document",
        "ev.png": "image",
        "rel.pdf": "pdf",
        "tab.xlsx": "spreadsheet",
    }

    session_dir = tmp_path / "session"
    session_dir.mkdir()
    monkeypatch.setattr(stract_domain, "get_session_dir", lambda: session_dir)

    session_data = {
        "activeTabId": "tab-2",
        "tabs": [
            {"id": "tab-1", "title": "a.json", "filePath": str(tmp_path / "a.json"), "dirty": False},
            {
                "id": "tab-2",
                "title": "ev.png",
                "filePath": str(tmp_path / "ev.png"),
                "fileType": "image",
                "readOnly": True,
                "base64": "SECRET_B64",
                "data_url": "data:image/png;base64,SECRET_B64",
                "content": "BINARY_LEAK",
            },
        ],
    }
    assert stract_domain.save_session(session_data, {"tab-1": "{}", "tab-2": "NO_TMP"})["success"] is True

    raw_session = (session_dir / "session.json").read_text(encoding="utf-8")
    assert "SECRET_B64" not in raw_session
    assert "BINARY_LEAK" not in raw_session
    assert (session_dir / "tab-1.tmp").exists()
    assert not (session_dir / "tab-2.tmp").exists()

    loaded = stract_domain.load_session()
    assert loaded["success"] is True
    by_id = {t["id"]: t for t in loaded["data"]["tabs"]}
    assert by_id["tab-1"]["content"] == "{}"
    assert by_id["tab-2"]["readOnly"] is True
    assert by_id["tab-2"]["fileType"] == "image"
    assert "base64" not in by_id["tab-2"]
    assert "content" not in by_id["tab-2"]


def test_issue_369_ui_readonly_cm6_and_xss_sanitizer():
    """Issue #369: contratos UI, CM6 setReadOnly, Sumário informativo e sanitizador anti-XSS via Node."""
    import shutil
    import subprocess

    ui_dir = PLUGIN_DIR / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    cm_src = (ui_dir / "vendor" / "cm-editor.js").read_text(encoding="utf-8")
    cm_bundle = (ui_dir / "vendor" / "codemirror.bundle.js").read_text(encoding="utf-8")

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

    assert "body.layout-media-preview" in css
    assert ".badge-readonly" in css
    assert "readOnlyCompartment" in cm_src
    assert "setReadOnly" in cm_src
    assert "setReadOnly" in cm_bundle
    assert "Pré-visualização somente leitura (sem estrutura JSON)." in app_js
    assert "get_office_viewer_asset" in app_js
    assert "open_preview_external" in app_js

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (ui_dir / "app.js").resolve()
    script = f"""
const assert = require('assert');
const H = require({json.dumps(str(app_js_path))});
assert.strictEqual(H.getClientFileType('a.json'), 'json');
assert.strictEqual(H.getClientFileType('a.log'), 'text');
assert.strictEqual(H.getClientFileType('a.svg'), 'image');
assert.strictEqual(H.getClientFileType('a.pdf'), 'pdf');
assert.strictEqual(H.getClientFileType('a.xlsx'), 'spreadsheet');
assert.strictEqual(H.getClientFileType('a.docx'), 'document');
assert.strictEqual(H.isPreviewFilename('a.pdf'), true);
assert.strictEqual(H.isPreviewFilename('a.json'), false);

const dirty = '<p onclick="evil()" style="color:red">ok</p><script>alert(1)</script><svg onload=alert(2)></svg><a href="javascript:alert(3)">x</a><a href="https://example.com">ok</a><img src="https://evil.com/a.png"><img src="data:image/png;base64,AAAA">';
const clean = H.sanitizePreviewHtml(dirty);
assert.ok(!clean.includes('script') && !clean.includes('svg') && !clean.includes('onclick') && !clean.includes('javascript:') && !clean.includes('evil.com') && !clean.includes('style='));
assert.ok(clean.includes('https://example.com') && clean.includes('data:image/png;base64,AAAA'));
console.log('OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #369 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


def test_issue_377_readonly_close_and_explorer_default_all(tmp_path: Path):
    """Issue #377: fecha abas somente leitura sem confirmação e exibe todos os arquivos por padrão."""
    import json
    import shutil
    import subprocess

    ui_dir = ROOT / "plugins" / "stract-json" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. HTML e estado inicial do Explorador (Tudo / jsonOnly: false)
    assert 'id="btnToggleJsonOnly" class="chip-toggle"' in html
    assert 'id="btnToggleJsonOnly" class="chip-toggle active"' not in html
    assert "jsonOnly: false," in app_js
    assert "jsonOnly: true," not in app_js
    assert "(!isReadOnlyTab(tab) && tab.dirty)" in app_js
    assert "if (!isReadOnlyTab(tab) && tab.dirty)" in app_js

    # 2. Backend defaults json_only=False
    (tmp_path / "payload.json").write_text('{"ok": true}', encoding="utf-8")
    (tmp_path / "app.log").write_text("INFO test", encoding="utf-8")
    (tmp_path / "notas.txt").write_text("oi", encoding="utf-8")
    (tmp_path / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "planilha.xlsx").write_bytes(b"PK")
    tree = stract_domain.list_directory_tree(str(tmp_path))
    assert tree["success"] is True
    assert tree["json_only"] is False
    names = {n["name"] for n in tree["tree"]}
    for expected in ("payload.json", "app.log", "notas.txt", "foto.png", "doc.pdf", "planilha.xlsx"):
        assert expected in names, f"Arquivo esperado ausente no Explorador padrão: {expected}"

    # 3. requestCloseTabs ignora abas somente leitura e preserva modal em .json dirty
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (ui_dir / "app.js").resolve()
    script = f"""
const assert = require('assert');
const fs = require('fs');
const H = require({json.dumps(str(app_js_path))});
const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');

function extract(startMarker, endMarker) {{
  const s = src.indexOf(startMarker);
  if (s < 0) throw new Error('Start marker not found: ' + startMarker);
  const e = src.indexOf(endMarker, s);
  if (e < 0) throw new Error('End marker not found: ' + endMarker);
  return src.slice(s, e);
}}

const getClientFileType = H.getClientFileType;
const isMediaPreviewType = (t) => ['image', 'pdf', 'spreadsheet', 'document'].includes(String(t || '').toLowerCase());
const snippet = [
  extract('function isMediaPreviewTab(tab)', 'function getIconForFileType'),
  extract('function requestCloseTabs(tabIds)', 'function scheduleSessionSave'),
].join('\\n');

let closed = [];
let modalShown = false;
let modalText = '';
const state = {{ tabs: [], pendingCloseTabIds: [] }};
const els = {{
  modalCloseText: {{ set textContent(v) {{ modalText = v; }} }},
  modalCloseConfirm: {{ classList: {{ remove(cls) {{ if (cls === 'hidden') modalShown = true; }} }} }},
}};
function closeTabImmediate(id) {{ closed.push(id); }}

eval(snippet);

// Somente leitura (inclusive com dirty: true residual) fecha direto sem modal
state.tabs = [
  {{ id: 'img', title: 'foto.png', filePath: '/tmp/foto.png', fileType: 'image', readOnly: true, dirty: true }},
  {{ id: 'pdf', title: 'doc.pdf', filePath: '/tmp/doc.pdf', fileType: 'pdf', readOnly: false, dirty: true }},
  {{ id: 'log', title: 'app.log', filePath: '/tmp/app.log', fileType: 'text', readOnly: false, dirty: true }},
  {{ id: 'xls', title: 'p.xlsx', filePath: '/tmp/p.xlsx', fileType: 'spreadsheet', readOnly: false, dirty: true }},
];
requestCloseTabs(['img', 'pdf', 'log', 'xls']);
assert.strictEqual(modalShown, false);
assert.deepStrictEqual(closed, ['img', 'pdf', 'log', 'xls']);

// Aba .json editável modificada continua abrindo modal de confirmação
closed = [];
modalShown = false;
state.tabs = [
  {{ id: 'j1', title: 'a.json', filePath: '/tmp/a.json', fileType: 'json', readOnly: false, dirty: true }},
  {{ id: 'img', title: 'foto.png', filePath: '/tmp/foto.png', fileType: 'image', readOnly: true, dirty: true }},
];
requestCloseTabs(['j1', 'img']);
assert.strictEqual(modalShown, true);
assert.ok(modalText.includes('"a.json"') && !modalText.includes('"foto.png"'));
assert.strictEqual(closed.length, 0);

console.log('ISSUE_377_OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #377 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "ISSUE_377_OK" in proc.stdout


def test_issue_382_legacy_jsononly_migration_and_text_extensions(tmp_path: Path):
    """Issue #382: migra jsonOnly legado para Tudo, preserva escolha explícita e amplia TEXT_EXTENSIONS."""
    import json
    import shutil
    import subprocess

    ui_dir = ROOT / "plugins" / "stract-json" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. Estado, persistência e tooltip
    assert "jsonOnlyUserSet: false," in app_js
    assert "jsonOnlyUserSet: state.jsonOnlyUserSet," in app_js
    assert "state.jsonOnlyUserSet = true;" in app_js
    assert "Exibindo todos os arquivos suportados" in html
    assert "Exibindo todos os arquivos suportados" in app_js

    # 2. TEXT_EXTENSIONS ampliado (mantendo .env e executáveis fora por segurança)
    for name in (
        "a.json", "b.log", "c.txt", "d.sql", "e.py", "f.js", "g.ts",
        "h.java", "i.css", "j.html", "k.sh", "l.ps1", "m.png", "n.pdf", "o.xlsx",
    ):
        (tmp_path / name).write_bytes(b"ok")
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / "run.exe").write_bytes(b"MZ")

    tree = stract_domain.list_directory_tree(str(tmp_path))
    assert tree["success"] is True
    assert tree["json_only"] is False
    names = {n["name"] for n in tree["tree"]}
    for expected in (
        "a.json", "b.log", "c.txt", "d.sql", "e.py", "f.js", "g.ts",
        "h.java", "i.css", "j.html", "k.sh", "l.ps1", "m.png", "n.pdf", "o.xlsx",
    ):
        assert expected in names, f"Extensão esperada ausente no modo Tudo: {expected}"
    assert ".env" not in names
    assert "run.exe" not in names

    # 3. Migração de sessão legada vs escolha explícita via Node.js
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (ui_dir / "app.js").resolve()
    script = f"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');
const s = src.indexOf('function syncJsonOnlyButtonUi()');
const e = src.indexOf('async function restoreSessionAndInitialFile()');
if (s < 0 || e < 0) throw new Error('Bloco jsonOnly migration nao encontrado');

const state = {{ jsonOnly: true, jsonOnlyUserSet: true }};
const classes = new Set();
const els = {{
  btnToggleJsonOnly: {{
    textContent: '',
    title: '',
    classList: {{
      toggle(cls, force) {{ if (force) classes.add(cls); else classes.delete(cls); }},
    }},
  }},
}};

eval(src.slice(s, e));

// Sessão legada (sem jsonOnlyUserSet) deve abrir em modo Tudo
applyRestoredJsonOnlyPref({{ jsonOnly: true }});
assert.strictEqual(state.jsonOnly, false);
assert.strictEqual(state.jsonOnlyUserSet, false);
assert.strictEqual(els.btnToggleJsonOnly.textContent, 'Tudo');
assert.strictEqual(classes.has('active'), false);
assert.ok(els.btnToggleJsonOnly.title.includes('Exibindo todos os arquivos suportados'));

// Sessão com escolha explícita jsonOnly: true deve preservar .json
applyRestoredJsonOnlyPref({{ jsonOnly: true, jsonOnlyUserSet: true }});
assert.strictEqual(state.jsonOnly, true);
assert.strictEqual(state.jsonOnlyUserSet, true);
assert.strictEqual(els.btnToggleJsonOnly.textContent, '.json');
assert.strictEqual(classes.has('active'), true);
assert.ok(els.btnToggleJsonOnly.title.includes('Filtrando apenas .json/.ndjson/.jsonl'));

// Sessão com escolha explícita jsonOnly: false deve preservar Tudo
applyRestoredJsonOnlyPref({{ jsonOnly: false, jsonOnlyUserSet: true }});
assert.strictEqual(state.jsonOnly, false);
assert.strictEqual(state.jsonOnlyUserSet, true);
assert.strictEqual(els.btnToggleJsonOnly.textContent, 'Tudo');
assert.strictEqual(classes.has('active'), false);

console.log('ISSUE_382_OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #382 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "ISSUE_382_OK" in proc.stdout


def test_issue_386_zoom_control_and_ctrl_scroll():
    """Issue #386: valida widget de Zoom em .status-right, Ctrl+Scroll, faixas/clamps e persistência."""
    import json
    import shutil
    import subprocess

    ui_dir = ROOT / "plugins" / "stract-json" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. Marcação em .status-right e CSS sem transform: scale
    for snippet in (
        'id="zoomControlWidget"',
        'id="btnZoomOut"',
        'id="btnZoomReset"',
        'id="btnZoomIn"',
    ):
        assert snippet in html, f"Snippet de zoom ausente em index.html: {snippet}"

    assert "--zoom-factor: 1;" in css
    assert "#editorCmHost .cm-editor .cm-scroller" in css
    assert "calc(13px * var(--zoom-factor, 1))" in css
    assert ".reader-content" in css
    assert ".json-tree" in css
    assert "calc(12.5px * var(--zoom-factor, 1))" in css
    assert ".media-sheet-table" in css
    assert "transform: scale(" not in css

    # 2. Persistência e listener wheel non-passive
    assert "zoomPercent: 100," in app_js
    assert "zoomPercent: clampZoomValue(state.zoomPercent, TEXT_ZOOM_RANGE)," in app_js
    assert "{ passive: false }" in app_js
    assert "e.preventDefault()" in app_js

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js não disponível")

    app_js_path = (ui_dir / "app.js").resolve()
    script = f"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');
const s = src.indexOf('const TEXT_ZOOM_RANGE =');
const e = src.indexOf('function renderMediaSpreadsheet(tab)', s);
if (s < 0 || e < 0) throw new Error('Bloco de zoom nao encontrado em stract-json/ui/app.js');

let activeTab = {{ fileType: 'json', imageZoom: 100, imageFit: true }};
let measured = 0;
let saveScheduled = 0;
let imageUiCalls = 0;
const cssVars = {{}};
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
  btnZoomOut: makeEl(),
  btnZoomReset: makeEl(),
  btnZoomIn: makeEl(),
}};
const state = {{
  zoomPercent: 100,
  cmEditor: {{ view: {{ requestMeasure() {{ measured += 1; }} }} }},
}};
const document = {{
  documentElement: {{ style: {{ setProperty(k, v) {{ cssVars[k] = v; }} }} }},
}};
function getActiveTab() {{ return activeTab; }}
function scheduleSessionSave() {{ saveScheduled += 1; }}
function applyMediaImageZoomUi(tab) {{ imageUiCalls += 1; syncZoomControlUi(tab); }}

eval(src.slice(s, e));

// JSON/Editor/Leitor: faixa 60-200, passo 10
assert.deepStrictEqual(getActiveZoomRange(), {{ mode: 'text', min: 60, max: 200, step: 10 }});
assert.strictEqual(adjustZoom(1), 110);
assert.strictEqual(state.zoomPercent, 110);
assert.strictEqual(cssVars['--zoom-factor'], '1.1');
assert.strictEqual(els.btnZoomReset.textContent, '110%');
assert.ok(measured >= 1 && saveScheduled >= 1);

assert.strictEqual(applyZoom(999), 200);
assert.strictEqual(els.btnZoomIn.disabled, true);
assert.strictEqual(applyZoom(10), 60);
assert.strictEqual(els.btnZoomOut.disabled, true);
assert.strictEqual(resetZoom(), 100);
assert.strictEqual(cssVars['--zoom-factor'], '1');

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

console.log('ISSUE_386_OK');
"""
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node #386 tests falharam:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "ISSUE_386_OK" in proc.stdout



