"""Testes unitários do plugin quick-chat (Issue #302)."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "quick-chat"

_domain_spec = importlib.util.spec_from_file_location("quick_chat_domain", PLUGIN_DIR / "domain.py")
qc_domain = importlib.util.module_from_spec(_domain_spec)
sys.modules["quick_chat_domain"] = qc_domain
_domain_spec.loader.exec_module(qc_domain)


# ---------------------------------------------------------------------------
# Datas
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2024, 3, 15), date(2026, 6, 20), (2, 3, 5)),
        (date(2024, 2, 29), date(2024, 3, 1), (0, 0, 1)),
        (date(2024, 1, 31), date(2024, 3, 1), (0, 1, 1)),  # bissexto: 29/02 + 1d
        (date(2023, 1, 31), date(2023, 3, 1), (0, 1, 1)),  # não-bissexto: 28/02 + 1d
        (date(2024, 2, 29), date(2025, 2, 28), (1, 0, 0)),
        (date(2026, 5, 10), date(2026, 5, 10), (0, 0, 0)),
        (date(2026, 6, 20), date(2024, 3, 15), (2, 3, 5)),  # invertido
    ],
)
def test_calculate_date_diff_edge_cases(start: date, end: date, expected: tuple[int, int, int]) -> None:
    assert qc_domain.calculate_date_diff(start, end) == expected


def test_format_date_diff_supports_hyphen_and_ate_and_inversion() -> None:
    r1 = qc_domain.execute_command("15/03/2024 - 20/06/2026")
    assert r1["success"] is True
    assert r1["result"] == "2 anos, 3 meses e 5 dias"
    assert r1["inverted"] is False

    r2 = qc_domain.execute_command("20/06/2026 até 15/03/2024")
    assert r2["success"] is True
    assert r2["result"] == "2 anos, 3 meses e 5 dias"
    assert r2["inverted"] is True
    assert "invertidas" in r2["note"].lower()


def test_format_date_diff_rejects_invalid_date() -> None:
    res = qc_domain.execute_command("31/02/2026 - 10/03/2026")
    assert res["success"] is False
    assert "inexistente" in res["error"].lower()


# ---------------------------------------------------------------------------
# CPF
# ---------------------------------------------------------------------------

def test_generate_valid_cpf_is_valid_and_distinct() -> None:
    samples = [qc_domain.generate_valid_cpf(formatted=True) for _ in range(25)]
    for cpf in samples:
        assert qc_domain.is_valid_cpf(cpf) is True
        assert "." in cpf and "-" in cpf
    assert len(set(samples)) > 1

    raw = qc_domain.generate_valid_cpf(formatted=False)
    assert len(raw) == 11 and raw.isdigit()
    assert qc_domain.is_valid_cpf(raw) is True
    assert qc_domain.is_valid_cpf("111.111.111-11") is False

    cmd_res = qc_domain.execute_command("cpf")
    assert cmd_res["success"] is True
    assert qc_domain.is_valid_cpf(cmd_res["result"]) is True
    assert qc_domain.is_valid_cpf(cmd_res["secondary_copy_value"]) is True


# ---------------------------------------------------------------------------
# Transformações de texto
# ---------------------------------------------------------------------------

def test_text_transforms_upper_lower_and_title_pt() -> None:
    assert qc_domain.execute_command("ma > olá mundo")["result"] == "OLÁ MUNDO"
    assert qc_domain.execute_command("MI > OLÁ MUNDO")["result"] == "olá mundo"
    assert qc_domain.execute_command("pri > joão da silva e souza")["result"] == "João da Silva e Souza"
    assert qc_domain.transform_title_pt("e o joão dos santos para as entregas") == "E o João dos Santos para as Entregas"
    assert qc_domain.transform_title_pt("DESENVOLVIMENTO DE SISTEMAS") == "Desenvolvimento de Sistemas"


def test_prefix_without_text_returns_friendly_error() -> None:
    res = qc_domain.execute_command("MA >   ")
    assert res["success"] is False
    assert "MA >" in res["error"]


# ---------------------------------------------------------------------------
# Registry e entradas desconhecidas / vazias
# ---------------------------------------------------------------------------

def test_command_catalog_exposes_expected_action_types() -> None:
    catalog = qc_domain.get_command_catalog()
    by_id = {c["id"]: c for c in catalog}
    assert by_id["cpf"]["action_type"] == "instant"
    assert by_id["date_diff"]["action_type"] == "mask"
    assert by_id["upper"]["action_type"] == "prefill"
    assert by_id["lower"]["action_type"] == "prefill"
    assert by_id["title_pt"]["action_type"] == "prefill"


def test_execute_command_empty_and_unknown() -> None:
    empty = qc_domain.execute_command("   ")
    assert empty["success"] is False
    assert empty["command_id"] == "empty"

    unknown = qc_domain.execute_command("comando inexistente")
    assert unknown["success"] is False
    assert unknown["command_id"] == "unknown"
    assert "CPF" in unknown["error"]


def test_taskbar_icon_asset_and_main_delegates_to_web_utils() -> None:
    """Garante message-square-code.ico multi-resolução válido e ausência de setup duplicado em main.py."""
    import struct

    plugins_root = str(ROOT / "plugins")
    if plugins_root not in sys.path:
        sys.path.insert(0, plugins_root)
    from shared.web_utils import resolve_plugin_icon

    icon_path = PLUGIN_DIR / "ui" / "assets" / "message-square-code.ico"
    assert icon_path.is_file(), "message-square-code.ico deve existir em plugins/quick-chat/ui/assets/"
    data = icon_path.read_bytes()
    assert len(data) > 0

    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0
    assert ico_type == 1
    assert count >= 4

    sizes: set[int] = set()
    for i in range(count):
        w, h, _cc, _res, _planes, _bpp, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
        width = w or 256
        height = h or 256
        assert width == height
        assert size > 0
        assert offset + size <= len(data)
        payload = data[offset:offset + 4]
        is_png = payload == b"\x89PNG"
        is_bmp = struct.unpack_from("<I", data, offset)[0] == 40
        assert is_png or is_bmp, f"Formato inesperado para entrada {width}x{height}"
        sizes.add(width)

    assert {16, 32, 48, 256}.issubset(sizes)
    assert resolve_plugin_icon(PLUGIN_DIR, "message-square-code") == icon_path

    main_src = (PLUGIN_DIR / "main.py").read_text(encoding="utf-8")
    assert "SetCurrentProcessExplicitAppUserModelID" not in main_src
    assert "set_window_taskbar_icon" not in main_src


# ---------------------------------------------------------------------------
# Formatação de listas: AS > (SQL) e AD > (JSON) (#419)
# ---------------------------------------------------------------------------

def test_issue_419_quoted_lists_sql_and_json() -> None:
    """Valida AS > (aspas simples SQL) e AD > (aspas duplas JSON), escapes e composer multilinha."""
    sample = (
        "AS >\n"
        "5DA5B41BECDB4D6F965134E82118996B\n"
        "  14729B02D06C45288A614E8FC37F7AA1  \n"
        "\n"
        "BDC102E51E78404DA5A2CC19F9D2D80F\n"
        "4E1215C0785F4FB19F3E3D37772371E0\n"
    )
    res_sql = qc_domain.execute_command(sample)
    assert res_sql["success"] is True
    assert res_sql["command_id"] == "quote_single"
    assert res_sql["result"] == (
        "'5DA5B41BECDB4D6F965134E82118996B',\n"
        "'14729B02D06C45288A614E8FC37F7AA1',\n"
        "'BDC102E51E78404DA5A2CC19F9D2D80F',\n"
        "'4E1215C0785F4FB19F3E3D37772371E0'"
    )
    assert res_sql["secondary_copy_label"] == "Copiar aspas duplas"
    assert res_sql["secondary_copy_value"] == (
        '"5DA5B41BECDB4D6F965134E82118996B",\n'
        '"14729B02D06C45288A614E8FC37F7AA1",\n'
        '"BDC102E51E78404DA5A2CC19F9D2D80F",\n'
        '"4E1215C0785F4FB19F3E3D37772371E0"'
    )
    assert "4 itens formatados" in res_sql["note"]

    # Item único sem vírgula no final e texto imediatamente após '>'
    res_one = qc_domain.execute_command("ad > apenas_um")
    assert res_one["success"] is True
    assert res_one["command_id"] == "quote_double"
    assert res_one["result"] == '"apenas_um"'
    assert res_one["secondary_copy_value"] == "'apenas_um'"
    assert "1 item formatado" in res_one["note"]

    # Escape SQL (' -> '') e JSON (" e \)
    res_esc_sql = qc_domain.execute_command("AS > O'Brien\nD'Angelo")
    assert res_esc_sql["result"] == "'O''Brien',\n'D''Angelo'"
    res_esc_json = qc_domain.execute_command('AD > a"b\nc\\d')
    assert res_esc_json["result"] == '"a\\"b",\n"c\\\\d"'

    # Entrada vazia após prefixo -> erro amigável
    res_empty_as = qc_domain.execute_command("AS >   \n  \n")
    assert res_empty_as["success"] is False
    assert "AS >" in res_empty_as["error"]

    # Catálogo expõe os novos comandos
    by_id = {c["id"]: c for c in qc_domain.get_command_catalog()}
    assert by_id["quote_single"]["action_type"] == "prefill"
    assert by_id["quote_double"]["action_type"] == "prefill"

    # UI: <textarea id="chatInput"> e suporte Shift+Enter
    index_html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    app_js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert "<textarea" in index_html and 'id="chatInput"' in index_html
    assert "!e.shiftKey" in app_js
    assert "autoResizeChatInput" in app_js
