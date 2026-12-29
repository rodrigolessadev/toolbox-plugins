import sys
from pathlib import Path
import pytest

PLUGINS_DIR = Path(__file__).parent.parent / "plugins"
if str(PLUGINS_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGINS_DIR))

try:
    from shared.web_utils import (
        TOOLBOX_THEME,
        BasePluginApi,
        create_plugin_window,
        open_in_explorer,
        copy_to_clipboard,
        sanitize_file_types,
    )
except ImportError:
    from plugins.shared.web_utils import (
        TOOLBOX_THEME,
        BasePluginApi,
        create_plugin_window,
        open_in_explorer,
        copy_to_clipboard,
        sanitize_file_types,
    )


def test_toolbox_theme_tokens():
    assert TOOLBOX_THEME["bg"] == "#0e1014"
    assert TOOLBOX_THEME["bg_card"] == "#161a21"
    assert TOOLBOX_THEME["accent"] == "#3b82f6"
    assert TOOLBOX_THEME["fg"] == "#e8eaed"


from unittest.mock import MagicMock, patch


def test_base_plugin_api():
    api = BasePluginApi()
    theme = api.get_theme()
    assert theme == TOOLBOX_THEME

    with patch("shared.web_utils.copy_to_clipboard", return_value=True):
        res_copy = api.copy_text("teste de copia")
        assert isinstance(res_copy, dict)
        assert "success" in res_copy
        assert res_copy["success"] is True

    res_none = api.copy_text(None)
    assert res_none["success"] is False

    assert hasattr(api, "select_file")
    assert callable(api.select_file)
    assert hasattr(api, "select_folder")
    assert callable(api.select_folder)
    assert hasattr(api, "open_path")
    assert callable(api.open_path)


def test_copy_to_clipboard_functionality():
    assert copy_to_clipboard(None) is False
    with patch("subprocess.run") as mock_run:
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_run.return_value = mock_proc
        assert copy_to_clipboard("") is True
        assert copy_to_clipboard("console.log('Hello World!');\nconst x = 42;") is True
        assert copy_to_clipboard("Caractéres acentuados e emojis 🚀✨") is True


def test_create_plugin_window_validations(tmp_path: Path):
    dummy_html = tmp_path / "index.html"
    dummy_html.write_text("<!DOCTYPE html><html><body>Test</body></html>", encoding="utf-8")

    # Testa criação de janela com caminho HTML existente
    win = create_plugin_window(
        title="Plugin Teste",
        entry_html=dummy_html,
        width=700,
        height=600,
    )
    assert win is not None
    assert win.title == "Plugin Teste — Toolbox"

    # Testa erro quando o arquivo HTML não existe
    with pytest.raises(FileNotFoundError):
        create_plugin_window(
            title="Plugin Inexistente",
            entry_html=tmp_path / "nao_existe.html",
        )


def test_theme_css_exists():
    css_path = Path(__file__).parent.parent / "plugins" / "shared" / "ui" / "toolbox-theme.css"
    assert css_path.exists()
    content = css_path.read_text(encoding="utf-8")
    assert "--bg: #0e1014;" in content
    assert "--accent: #3b82f6;" in content


def test_create_plugin_window_with_plugin_dir_and_version(tmp_path: Path):
    """Valida formatação automática do título oficial com versão '{Nome} v{X.Y.Z} — Toolbox'."""
    pdir = tmp_path / "meu-plugin"
    pdir.mkdir(parents=True)
    ui_dir = pdir / "ui"
    ui_dir.mkdir(parents=True)
    assets_dir = ui_dir / "assets"
    assets_dir.mkdir(parents=True)

    dummy_html = ui_dir / "index.html"
    dummy_html.write_text("<!DOCTYPE html><html><body>Test</body></html>", encoding="utf-8")

    manifest = pdir / "plugin.json"
    manifest.write_text('{"id": "meu-plugin", "name": "Meu Plugin", "version": "2.4.1", "icon": "my-icon"}', encoding="utf-8")

    ico_file = assets_dir / "my-icon.ico"
    ico_file.write_bytes(b"\x00\x00\x01\x00\x01\x00")

    # 1. Título gerado com versão extraída automaticamente do plugin.json
    win = create_plugin_window(
        title="Meu Plugin",
        entry_html=dummy_html,
        plugin_dir=pdir,
    )
    assert win is not None
    assert win.title == "Meu Plugin v2.4.1 — Toolbox"

    # 2. Título sem duplicar versão se já estiver no título original
    win2 = create_plugin_window(
        title="Meu Plugin v2.4.1",
        entry_html=dummy_html,
        plugin_dir=pdir,
    )
    assert win2.title == "Meu Plugin v2.4.1 — Toolbox"

    # 3. Versão passada explicitamente sobrescreve ou define versão
    win3 = create_plugin_window(
        title="Meu Plugin Custom",
        entry_html=dummy_html,
        version="3.0.0-beta",
    )
    assert win3.title == "Meu Plugin Custom v3.0.0-beta — Toolbox"


def test_set_window_taskbar_icon_defensive_execution(tmp_path: Path):
    """Valida execução defensiva de set_window_taskbar_icon para arquivos ausentes e plataformas."""
    from shared.web_utils import set_window_taskbar_icon

    # Arquivo None ou inexistente deve retornar False
    assert set_window_taskbar_icon(None) is False
    assert set_window_taskbar_icon(tmp_path / "nao_existe.ico") is False

    # Em ambiente não-Windows deve retornar False seguramente sem exceção
    real_ico = tmp_path / "test.ico"
    real_ico.write_bytes(b"dummy ico")
    if sys.platform != "win32":
        assert set_window_taskbar_icon(real_ico) is False


def test_set_window_taskbar_icon_cache_and_x64_types(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Valida cache _ICON_CACHE (reuso de HICON) e tipagem ctypes x64 em todas as 6 funções Win32."""
    import ctypes
    from types import SimpleNamespace
    import shared.web_utils as web_utils

    real_ico = tmp_path / "cached_icon.ico"
    real_ico.write_bytes(b"\x00\x00\x01\x00\x01\x00")
    web_utils._ICON_CACHE.clear()

    # Simula handles 64-bit (> 0xFFFFFFFF) para garantir ausência de truncamento
    big_handle = 0x1_0000_0032
    small_handle = 0x1_0000_0016
    hwnd_64 = 0x2_0000_1234

    mock_user32 = MagicMock()
    mock_user32.LoadImageW.side_effect = [big_handle, small_handle]
    mock_windll = SimpleNamespace(user32=mock_user32)
    fake_winfunctype = MagicMock(return_value=lambda cb: cb)

    monkeypatch.setattr(web_utils.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", mock_windll, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", fake_winfunctype, raising=False)

    assert web_utils.set_window_taskbar_icon(real_ico, hwnd=hwnd_64) is True
    assert web_utils.set_window_taskbar_icon(real_ico, hwnd=hwnd_64) is True

    # LoadImageW chamado apenas 1x por dimensão (32x32 e 16x16) graças ao _ICON_CACHE
    assert mock_user32.LoadImageW.call_count == 2
    assert len(web_utils._ICON_CACHE) == 2

    # Handles 64-bit preservados integralmente no SendMessageW
    send_calls = [c.args for c in mock_user32.SendMessageW.call_args_list]
    assert (hwnd_64, 0x0080, 1, big_handle) in send_calls
    assert (hwnd_64, 0x0080, 0, small_handle) in send_calls

    # Confirma configuração explícita de argtypes/restype nas 6 funções Win32
    for fn_name in (
        "LoadImageW",
        "SendMessageW",
        "SetWindowPos",
        "GetWindowThreadProcessId",
        "IsWindowVisible",
        "EnumWindows",
    ):
        fn = getattr(mock_user32, fn_name)
        assert isinstance(fn.argtypes, list) and len(fn.argtypes) >= 1
        assert fn.restype is not None

    web_utils._ICON_CACHE.clear()


def test_copy_to_clipboard_win32_unicode_ctypes_and_x64(monkeypatch: pytest.MonkeyPatch):
    """Valida cópia Unicode via Win32 CF_UNICODETEXT com tipagem x64 sem spawnar PowerShell."""
    import ctypes
    from types import SimpleNamespace
    import shared.web_utils as web_utils

    sample = "ação ▾ ▸ ✓ 🚀"
    expected_bytes = (sample + "\x00").encode("utf-16-le")
    hmem_64 = 0x1_0000_0088
    ptr_64 = 0x2_0000_0099
    copied_payload = {}

    mock_user32 = MagicMock()
    mock_user32.OpenClipboard.return_value = 1
    mock_user32.EmptyClipboard.return_value = 1
    mock_user32.SetClipboardData.return_value = hmem_64
    mock_user32.CloseClipboard.return_value = 1

    mock_kernel32 = MagicMock()
    mock_kernel32.GlobalAlloc.return_value = hmem_64
    mock_kernel32.GlobalLock.return_value = ptr_64
    mock_kernel32.GlobalUnlock.return_value = 1

    def _fake_memmove(dst, src, size):
        copied_payload["dst"] = dst
        copied_payload["bytes"] = bytes(src)
        copied_payload["size"] = size

    monkeypatch.setattr(web_utils.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=mock_user32, kernel32=mock_kernel32), raising=False)
    monkeypatch.setattr(ctypes, "memmove", _fake_memmove)

    with patch("subprocess.run") as mock_run:
        assert web_utils.copy_to_clipboard(sample) is True
        mock_run.assert_not_called()

    assert copied_payload["dst"] == ptr_64
    assert copied_payload["bytes"] == expected_bytes
    assert copied_payload["size"] == len(expected_bytes)
    assert copied_payload["bytes"].decode("utf-16-le") == sample + "\x00"
    mock_user32.SetClipboardData.assert_called_once_with(13, hmem_64)
    mock_kernel32.GlobalFree.assert_not_called()
    mock_user32.CloseClipboard.assert_called_once()


def test_copy_to_clipboard_win32_powershell_utf8_fallback(monkeypatch: pytest.MonkeyPatch):
    """Valida fallback PowerShell com [Console]::InputEncoding UTF-8 caso API Win32 falhe."""
    import shared.web_utils as web_utils

    sample = "ação ▾ ▸ ✓"
    monkeypatch.setattr(web_utils.sys, "platform", "win32")
    monkeypatch.setattr(web_utils, "_copy_win32_clipboard", lambda _text: False)

    mock_proc = MagicMock()
    mock_proc.returncode = 0
    with patch("subprocess.run", return_value=mock_proc) as mock_run:
        assert web_utils.copy_to_clipboard(sample) is True

    args, kwargs = mock_run.call_args
    cmd = args[0]
    assert cmd[0] == "powershell"
    assert "[Console]::InputEncoding = [System.Text.Encoding]::UTF8" in cmd[3]
    assert "[Console]::In.ReadToEnd() | Set-Clipboard" in cmd[3]
    assert kwargs["input"] == sample
    assert kwargs["encoding"] == "utf-8"


@pytest.mark.windows_only
def test_copy_to_clipboard_win32_roundtrip_unicode():
    """Valida round-trip real Unicode (acentos e símbolos ▾ ▸ ✓) no clipboard do Windows."""
    import ctypes

    sample = "ação ▾ ▸ ✓"
    assert copy_to_clipboard(sample) is True

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int

    assert user32.OpenClipboard(None)
    try:
        handle = user32.GetClipboardData(13)
        assert handle
        ptr = kernel32.GlobalLock(handle)
        assert ptr
        try:
            actual = ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()

    assert actual == sample

