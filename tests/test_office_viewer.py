"""Testes unitários e de integridade do plugin office-viewer."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "office-viewer"
UI_DIR = PLUGIN_DIR / "ui"
VENDOR_DIR = UI_DIR / "vendor"
CATALOG_FILE = ROOT / "catalog.json"

_domain_spec = importlib.util.spec_from_file_location(
    "office_viewer_domain_test", PLUGIN_DIR / "domain.py"
)
domain = importlib.util.module_from_spec(_domain_spec)
_domain_spec.loader.exec_module(domain)

_main_spec = importlib.util.spec_from_file_location(
    "office_viewer_main_test", PLUGIN_DIR / "main.py"
)
plugin_main = importlib.util.module_from_spec(_main_spec)
_main_spec.loader.exec_module(plugin_main)


def _run_node_json(script: str):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    res = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert res.returncode == 0, f"Node falhou:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    return json.loads(res.stdout)


# ---------------------------------------------------------------------------
# Manifesto, catálogo e assets offline
# ---------------------------------------------------------------------------

def test_manifest_catalog_and_zero_extra_python_deps():
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "Visualizador de Documentos"
    expected_version = manifest["version"]
    assert len(expected_version.split(".")) == 3 and all(p.isdigit() for p in expected_version.split("."))
    assert manifest["entry"] == "main.py"
    assert manifest["icon"] == "file-spreadsheet"
    assert manifest["theme_version"] == "material-3"

    catalog = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    entries = [p for p in catalog["plugins"] if p["id"] == "office-viewer"]
    assert len(entries) == 1
    assert entries[0]["version"] == expected_version
    assert entries[0]["icon"] == "file-spreadsheet"
    assert entries[0]["download_url"].endswith(f"/office-viewer-{expected_version}/office-viewer.zip")

    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for forbidden in ("openpyxl", "xlrd", "pandas", "python-docx", "olefile"):
        assert forbidden not in reqs, f"Dependência Python não esperada: {forbidden}"


def test_offline_vendor_bundles_and_ico_asset():
    xlsx_js = VENDOR_DIR / "xlsx.full.min.js"
    mammoth_js = VENDOR_DIR / "mammoth.browser.min.js"
    ico_path = UI_DIR / "assets" / "file-spreadsheet.ico"

    assert xlsx_js.is_file() and xlsx_js.stat().st_size > 200_000
    assert mammoth_js.is_file() and mammoth_js.stat().st_size > 100_000
    assert "SheetJS" in xlsx_js.read_text(encoding="utf-8", errors="ignore")[:500]
    assert "mammoth" in mammoth_js.read_text(encoding="utf-8", errors="ignore")[:5000].lower()

    assert ico_path.is_file() and ico_path.stat().st_size > 1000
    reserved, ico_type, count = struct.unpack("<HHH", ico_path.read_bytes()[:6])
    assert reserved == 0
    assert ico_type == 1
    assert count >= 4


# ---------------------------------------------------------------------------
# Backend domain.py — leitura somente leitura
# ---------------------------------------------------------------------------

def test_read_csv_utf8_bom_and_cp1252_fallback(tmp_path: Path):
    csv_utf8 = tmp_path / "dados_utf8.csv"
    content = "Nome;Cidade;Valor\nJoão;São Paulo;1.250,50\n"
    csv_utf8.write_bytes(content.encode("utf-8-sig"))

    res_utf8 = domain.read_document_file(str(csv_utf8))
    assert res_utf8["success"] is True
    assert res_utf8["type"] == "csv"
    assert res_utf8["encoding"] == "utf-8-sig"
    assert "João;São Paulo" in res_utf8["text"]

    csv_cp = tmp_path / "dados_cp1252.csv"
    csv_cp.write_bytes("Ação;Descrição\n1;Relatório de avaliação\n".encode("cp1252"))

    res_cp = domain.read_document_file(str(csv_cp))
    assert res_cp["success"] is True
    assert res_cp["type"] == "csv"
    assert res_cp["encoding"] == "cp1252"
    assert "Relatório de avaliação" in res_cp["text"]

    res_manual = domain.read_document_file(str(csv_cp), encoding="latin-1")
    assert res_manual["success"] is True
    assert res_manual["encoding"] == "latin-1"
    assert "Relatório de avaliação" in res_manual["text"]


@pytest.mark.parametrize("ext,payload", [
    (".xlsx", b"PK\x03\x04fake-xlsx-content-\x00\xff"),
    (".xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1fake-xls-content"),
    (".docx", b"PK\x03\x04fake-docx-content-\x01\x02"),
])
def test_read_binary_office_preserves_original_file(tmp_path: Path, ext: str, payload: bytes):
    f = tmp_path / f"sample{ext}"
    f.write_bytes(payload)
    before_stat = f.stat()

    res = domain.read_document_file(str(f))
    after_stat = f.stat()

    assert res["success"] is True
    assert res["type"] == ext.lstrip(".")
    assert base64.b64decode(res["base64"]) == payload
    assert res["size"] == len(payload)
    assert f.read_bytes() == payload
    assert after_stat.st_mtime == before_stat.st_mtime


def test_read_legacy_doc_utf16_cp1252_and_rtf(tmp_path: Path):
    ole_header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    doc_u16 = tmp_path / "legado_u16.doc"
    doc_u16.write_bytes(
        ole_header
        + b"\x00" * 16
        + "Root Entry".encode("utf-16le")
        + b"\x00" * 8
        + "Relatório Mensal de Avaliação — Versão Legada".encode("utf-16le")
        + b"\x00" * 16
    )
    res_u16 = domain.read_document_file(str(doc_u16))
    assert res_u16["success"] is True
    assert res_u16["type"] == "doc"
    assert res_u16["legacyWarning"] is True
    assert "Relatório Mensal de Avaliação" in res_u16["text"]
    assert "Root Entry" not in res_u16["text"]

    doc_ansi = tmp_path / "legado_ansi.doc"
    doc_ansi.write_bytes(
        ole_header + b"\x00\x01" + "Contrato de prestação de serviços técnicos".encode("cp1252") + b"\x00\x02"
    )
    res_ansi = domain.read_document_file(str(doc_ansi))
    assert res_ansi["success"] is True
    assert res_ansi["legacyWarning"] is True
    assert "Contrato de prestação de serviços técnicos" in res_ansi["text"]

    doc_rtf = tmp_path / "legado_rtf.doc"
    doc_rtf.write_bytes(b"{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}Primeiro par\\'e1grafo\\par Segunda linha}")
    res_rtf = domain.read_document_file(str(doc_rtf))
    assert res_rtf["success"] is True
    assert res_rtf["legacyWarning"] is True
    assert "Primeiro parágrafo" in res_rtf["text"]
    assert "Segunda linha" in res_rtf["text"]


def test_read_errors_and_size_limit(tmp_path: Path):
    missing = domain.read_document_file(str(tmp_path / "nao_existe.xlsx"))
    assert missing["success"] is False

    dir_res = domain.read_document_file(str(tmp_path))
    assert dir_res["success"] is False

    bad_ext = tmp_path / "malware.exe"
    bad_ext.write_bytes(b"MZ")
    res_ext = domain.read_document_file(str(bad_ext))
    assert res_ext["success"] is False
    assert "não suportada" in res_ext["error"].lower()

    big_file = tmp_path / "enorme.csv"
    big_file.write_bytes(b"a,b\n1,2\n")
    with patch.object(domain, "MAX_FILE_SIZE_BYTES", 4):
        res_blocked = domain.read_document_file(str(big_file))
        assert res_blocked["success"] is False
        assert res_blocked["requiresConfirmation"] is True

        res_forced = domain.read_document_file(str(big_file), force=True)
        assert res_forced["success"] is True
        assert res_forced["type"] == "csv"


def test_file_info_export_csv_and_external_url(tmp_path: Path):
    src = tmp_path / "origem.csv"
    src.write_text("a,b\n1,2\n", encoding="utf-8")
    info = domain.get_file_info(str(src))
    assert info["success"] is True and info["exists"] is True
    assert info["size"] == src.stat().st_size

    out = tmp_path / "sub" / "exportado.csv"
    exp = domain.export_csv_file(str(out), "Nome,Obs\nCafé,OK\n")
    assert exp["success"] is True
    assert out.read_text(encoding="utf-8") == "Nome,Obs\nCafé,OK\n"

    with patch.object(domain.webbrowser, "open", return_value=True) as mock_open:
        ok = domain.open_external_url("https://example.com/docs")
        assert ok["success"] is True
        mock_open.assert_called_once_with("https://example.com/docs")

        for bad in ("javascript:alert(1)", "file:///etc/passwd", "vbscript:msgbox(1)", "data:text/html,<script>"):
            denied = domain.open_external_url(bad)
            assert denied["success"] is False
        assert mock_open.call_count == 1


def test_session_persists_only_light_metadata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(domain, "get_session_dir", lambda: tmp_path)

    payload = {
        "activeTabId": "tab_1",
        "theme": "light",
        "tabs": [
            {
                "id": "tab_1",
                "path": str(tmp_path / "relatorio.xlsx"),
                "filename": "relatorio.xlsx",
                "fileType": "xlsx",
                "csvEncoding": "auto",
                "activeSheet": "Resumo",
                "zoom": 110,
                "mtime": 12345.0,
                # Campos proibidos que DEVEM ser descartados
                "base64": "SUPER_SECRET_BINARY_PAYLOAD",
                "content": "CONTENT_MUST_NOT_BE_SAVED",
                "text": "TEXT_MUST_NOT_BE_SAVED",
                "html": "<p>HTML</p>",
                "rows": [["a", "b"]],
            },
            {
                "id": "tab_no_path",
                "path": "",
                "filename": "memoria.csv",
                "text": "should_drop",
            },
        ],
    }

    save_res = domain.save_session(payload)
    assert save_res["success"] is True

    raw_text = (tmp_path / "session.json").read_text(encoding="utf-8")
    assert "SUPER_SECRET_BINARY_PAYLOAD" not in raw_text
    assert "CONTENT_MUST_NOT_BE_SAVED" not in raw_text
    assert "TEXT_MUST_NOT_BE_SAVED" not in raw_text
    assert "should_drop" not in raw_text

    loaded = domain.load_session()
    assert loaded["success"] is True
    assert loaded["hasSession"] is True
    assert loaded["data"]["theme"] == "light"
    assert len(loaded["data"]["tabs"]) == 1
    assert loaded["data"]["tabs"][0]["activeSheet"] == "Resumo"


def test_main_api_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sample = tmp_path / "api.csv"
    sample.write_text("col1,col2\n10,20\n", encoding="utf-8")
    monkeypatch.setattr(domain, "get_session_dir", lambda: tmp_path / "sess")

    api = plugin_main.OfficeViewerApi(initial_file=str(sample))
    manifest_ver = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))["version"]
    ver = api.get_plugin_version()
    assert ver == {"success": True, "version": manifest_ver}

    init = api.get_initial_file()
    assert init["success"] is True and init["type"] == "csv"

    assert api.save_session({"activeTabId": "t1", "theme": "dark", "tabs": [{"id": "t1", "path": str(sample)}]})["success"] is True
    assert api.load_session()["hasSession"] is True


# ---------------------------------------------------------------------------
# Integridade de UI (offline, ícones, cache-busting) e helpers JS via Node
# ---------------------------------------------------------------------------

def test_index_html_offline_cache_busting_and_icons():
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    manifest_ver = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))["version"]
    assert f'href="toolbox-theme.css?v={manifest_ver}"' in html
    assert f'href="style.css?v={manifest_ver}"' in html
    assert f'src="icons.js?v={manifest_ver}"' in html
    assert f'src="app.js?v={manifest_ver}"' in html
    assert 'src="vendor/xlsx.full.min.js"' in html
    assert 'src="vendor/mammoth.browser.min.js"' in html

    # Sem CDN externo
    assert not re.search(r'(?:src|href)=["\']https?://', html, flags=re.IGNORECASE)

    # Todos os data-icon usados em index.html existem em icons.js mestre
    icons_js = (ROOT / "plugins" / "shared" / "ui" / "icons.js").read_text(encoding="utf-8")
    defined_icons = set(re.findall(r'^\s*(?:"([a-z0-9-]+)"|([a-z0-9-]+))\s*:', icons_js, flags=re.MULTILINE))
    icon_names = {a or b for a, b in defined_icons}
    used_icons = set(re.findall(r'data-icon="([^"]+)"', html))
    missing = used_icons - icon_names
    assert not missing, f"Ícones usados em index.html ausentes em icons.js: {sorted(missing)}"


def test_app_js_sanitizer_and_spreadsheet_helpers():
    app_js_posix = (UI_DIR / "app.js").resolve().as_posix()
    script = f"""
const h = require({json.dumps(app_js_posix)});

const dirty = [
  '<h1>Título</h1>',
  '<script>alert("xss")</script>',
  '<SCRIPT src="evil.js"></SCRIPT>',
  '<iframe src="https://evil.com"></iframe>',
  '<svg onload="alert(1)"><circle/></svg>',
  '<p onclick="alert(2)" style="color:red">Texto <strong>limpo</strong></p>',
  '<a href="javascript:alert(3)">Ruim</a>',
  '<a href="https://example.com" onmouseover="x()">Bom</a>',
  '<img src="data:image/svg+xml;base64,PHN2Zz4=" alt="badsvg">',
  '<img src="data:image/png;base64,iVBORw0KGgo=" alt="okpng" onerror="evil()">',
].join('');

const clean = h.sanitizeDocHtml(dirty);

const out = {{
  clean,
  delimSemi: h.detectCsvDelimiter('Nome;Cidade;Nota\\n"Ana; Silva";SP;10\\nJoão;RJ;9'),
  delimComma: h.detectCsvDelimiter('Name,City,Score\\n"Ana, S",SP,10\\nBob,RJ,9'),
  delimTab: h.detectCsvDelimiter('ColA\\tColB\\tColC\\n1\\t2\\t3'),
  md: h.rowsToMarkdownTable(['Nome', 'Obs'], [['Ana | SP', 'Linha 1\\nLinha 2']]),
  csv: h.rowsToCsv([['A', 'B'], ['1,2', 'He said "hi"']], ','),
  cmpNum: h.compareCellValues('10', '2'),
  cmpPtNum: h.compareCellValues('1.200,50', '950,00'),
  session: h.buildSessionPayload([{{
    id: '1', path: '/tmp/a.xlsx', filename: 'a.xlsx', type: 'xlsx',
    base64: 'SHOULD_DROP', text: 'DROP', rows: [[1]], html: '<b>x</b>',
    activeSheet: 'Plan1', zoom: 120
  }}], '1', 'light'),
  bytes: h.formatBytes(2048),
}};
console.log(JSON.stringify(out));
"""
    res = _run_node_json(script)
    clean = res["clean"]
    assert "<h1>Título</h1>" in clean
    assert "<strong>limpo</strong>" in clean
    assert 'href="https://example.com"' in clean
    assert 'rel="noopener noreferrer"' in clean
    assert 'src="data:image/png;base64,iVBORw0KGgo="' in clean
    for forbidden in ("<script", "alert(", "<iframe", "<svg", "onclick", "onmouseover", "onerror", "javascript:", "svg+xml", "style="):
        assert forbidden.lower() not in clean.lower(), f"HTML sanitizado ainda contém {forbidden}: {clean}"

    assert res["delimSemi"] == ";"
    assert res["delimComma"] == ","
    assert res["delimTab"] == "\t"
    assert res["md"] == "| Nome | Obs |\n| --- | --- |\n| Ana \\| SP | Linha 1 Linha 2 |"
    assert res["csv"] == 'A,B\n"1,2","He said ""hi"""'
    assert res["cmpNum"] > 0
    assert res["cmpPtNum"] > 0
    assert res["bytes"] == "2.0 KB"
    tab = res["session"]["tabs"][0]
    for k in ("base64", "text", "rows", "html", "content"):
        assert k not in tab


def test_issue_387_unified_zoom_and_ctrl_scroll():
    """Issue #387: valida Zoom unificado na barra de status (docs + planilhas), Ctrl+Scroll e sessão."""
    ui_dir = ROOT / "plugins" / "office-viewer" / "ui"
    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")

    # 1. Controle movido de #docToolbar para <footer id="statusBar">
    doc_toolbar_start = html.index('id="docToolbar"')
    doc_toolbar_end = html.index("<!-- Main Workspace -->")
    doc_toolbar_html = html[doc_toolbar_start:doc_toolbar_end]
    assert 'id="btnZoomOut"' not in doc_toolbar_html
    assert 'id="btnZoomReset"' not in doc_toolbar_html
    assert 'id="btnZoomIn"' not in doc_toolbar_html

    status_start = html.index('id="statusBar"')
    status_html = html[status_start:]
    for snippet in (
        'id="zoomControlWidget"',
        'id="btnZoomOut"',
        'id="btnZoomReset"',
        'id="btnZoomIn"',
    ):
        assert snippet in status_html, f"Snippet ausente na barra de status: {snippet}"

    # 2. CSS de planilha e listener wheel non-passive
    assert "--sheet-zoom-factor: 1;" in css
    assert "calc(12.5px * var(--sheet-zoom-factor, 1))" in css
    assert 'els.docPaper.style.zoom = `${z}%`;' in app_js
    assert "{ passive: false }" in app_js
    assert "ev.preventDefault()" in app_js

    # 3. Helpers puros + applyZoom (docs, planilhas e sem aba) via Node.js
    app_js_path = (ui_dir / "app.js").resolve()
    script = f"""
const assert = require('assert');
const fs = require('fs');
const h = require({json.dumps(str(app_js_path))});

assert.strictEqual(h.clampZoom(10), 60);
assert.strictEqual(h.clampZoom(999), 200);
assert.strictEqual(h.clampZoom('abc'), 100);
assert.strictEqual(h.clampZoom(130), 130);

const sess = h.buildSessionPayload([
  {{ id: 's1', path: '/tmp/p.xlsx', filename: 'p.xlsx', type: 'xlsx', zoom: 140 }},
  {{ id: 'd1', path: '/tmp/a.docx', filename: 'a.docx', type: 'docx', zoom: 80 }},
], 's1', 'dark');
assert.strictEqual(sess.tabs[0].zoom, 140);
assert.strictEqual(sess.tabs[1].zoom, 80);

const src = fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8');
const s = src.indexOf('function isSpreadsheetType(type)');
const e = src.indexOf('function clearDocHighlights()', s);
if (s < 0 || e < 0) throw new Error('Bloco applyZoom nao encontrado');

const ZOOM_MIN = 60, ZOOM_MAX = 200, ZOOM_STEP = 10;
const clampZoom = h.clampZoom;
let activeTab = null;
let savedCount = 0;
const cssVars = {{}};
const makeEl = () => ({{
  textContent: '',
  disabled: false,
  style: {{ zoom: '' }},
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
  docPaper: makeEl(),
}};
const mockDocument = {{
  documentElement: {{ style: {{ setProperty(k, v) {{ cssVars[k] = v; }} }} }},
}};
function getActiveTab() {{ return activeTab; }}
function schedulePersistSession() {{ savedCount += 1; }}

(function(document) {{
  eval(src.slice(s, e));
  // Sem aba -> oculta e desabilita controle
  assert.strictEqual(applyZoom(null), null);
  assert.strictEqual(els.zoomControlWidget.classList.contains('hidden'), true);
  assert.strictEqual(els.btnZoomIn.disabled, true);

  // Planilha -> usa --sheet-zoom-factor
  activeTab = {{ type: 'xlsx', zoom: 100 }};
  assert.strictEqual(adjustZoom(10), 110);
  assert.strictEqual(cssVars['--sheet-zoom-factor'], '1.1');
  assert.strictEqual(els.btnZoomReset.textContent, '110%');
  assert.strictEqual(els.zoomControlWidget.classList.contains('hidden'), false);
  assert.ok(savedCount >= 1);
  assert.strictEqual(adjustZoom(500), 200);
  assert.strictEqual(els.btnZoomIn.disabled, true);
  assert.strictEqual(adjustZoom(-500), 60);
  assert.strictEqual(els.btnZoomOut.disabled, true);
  assert.strictEqual(resetZoom(), 100);
  assert.strictEqual(cssVars['--sheet-zoom-factor'], '1');

  // Documento -> mantém els.docPaper.style.zoom
  activeTab = {{ type: 'docx', zoom: 100 }};
  assert.strictEqual(adjustZoom(20), 120);
  assert.strictEqual(els.docPaper.style.zoom, '120%');
  assert.strictEqual(els.btnZoomReset.textContent, '120%');
}})(mockDocument);

console.log(JSON.stringify({{ ok: true }}));
"""
    res = _run_node_json(script)
    assert res["ok"] is True

