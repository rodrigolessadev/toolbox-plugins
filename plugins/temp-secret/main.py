"""Entrypoint pywebview do plugin temp-secret (Credenciais Temporárias)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

import domain
from shared.web_utils import BasePluginApi, copy_to_clipboard, create_plugin_window, set_window_taskbar_icon

try:
    import webview
except ImportError:
    webview = None


class TempSecretApi(BasePluginApi):
    """Bridge IPC exposta exclusivamente à interface gráfica pywebview (sem CLI/HTTP/MCP)."""

    def __init__(self) -> None:
        super().__init__()
        self._clipboard_controller = domain.ClipboardClearController(
            clipboard_writer=copy_to_clipboard,
        )

    def get_platform_status(self) -> Dict[str, Any]:
        prefs = domain.load_preferences()
        supported = domain.is_dpapi_supported()
        return {
            "dpapi_supported": supported,
            "platform": sys.platform,
            "warning": "" if supported else (
                "Este plugin é exclusivo para Windows (Windows DPAPI / crypt32.dll). "
                "A leitura e gravação criptografada estão desabilitadas neste sistema."
            ),
            "preferences": prefs,
        }

    def select_evidence_folder(self, initial_dir: Optional[str] = None) -> Dict[str, Any]:
        default_dir = initial_dir or domain.load_preferences().get("root_evidences_dir") or None
        folder = self.select_folder(initial_dir=default_dir)
        return {"success": bool(folder), "folder": folder}

    def inspect_folder(self, folder_path: str) -> Dict[str, Any]:
        if not folder_path or not str(folder_path).strip():
            return {"success": False, "error": "Informe o caminho da pasta de evidências."}
        try:
            info = domain.inspect_evidence_folder(Path(str(folder_path).strip()))
            return {"success": True, **info}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def save_secret(self, folder_path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not folder_path or not str(folder_path).strip():
            return {"success": False, "error": "Selecione uma pasta de evidências."}
        try:
            saved_path = domain.save_secret_file(Path(str(folder_path).strip()), payload)
            return {
                "success": True,
                "path": str(saved_path),
                "message": "Credenciais salvas em secret.enc (AES-256-GCM + Windows DPAPI).",
            }
        except domain.TempSecretError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao salvar secret.enc: {exc}"}

    def load_secret(self, folder_path: str) -> Dict[str, Any]:
        if not folder_path or not str(folder_path).strip():
            return {"success": False, "error": "Selecione uma pasta de evidências."}
        try:
            data = domain.load_secret_file(Path(str(folder_path).strip()))
            return {"success": True, "payload": data}
        except FileNotFoundError:
            return {"success": False, "error": "Nenhum arquivo secret.enc encontrado nesta pasta."}
        except domain.TempSecretError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao abrir secret.enc: {exc}"}

    def delete_secret(self, folder_path: str) -> Dict[str, Any]:
        if not folder_path or not str(folder_path).strip():
            return {"success": False, "error": "Selecione uma pasta de evidências."}
        try:
            removed = domain.delete_secret_file(Path(str(folder_path).strip()))
            if removed:
                return {"success": True, "removed": True, "message": "secret.enc removido da pasta."}
            return {"success": True, "removed": False, "message": "Nenhum secret.enc encontrado."}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao remover secret.enc: {exc}"}

    def copy_secret_field(self, value: str, ttl_seconds: Optional[int] = None) -> Dict[str, Any]:
        if value is None or str(value) == "":
            return {"success": False, "error": "Campo vazio."}
        text = str(value)
        prefs = domain.load_preferences()
        ttl = int(ttl_seconds) if ttl_seconds is not None else int(prefs["clipboard_ttl_seconds"])
        ttl = max(domain.MIN_CLIPBOARD_TTL_SECONDS, min(domain.MAX_CLIPBOARD_TTL_SECONDS, ttl))

        copied = copy_to_clipboard(text)
        if not copied:
            return {"success": False, "error": "Falha ao copiar para a área de transferência."}

        self._clipboard_controller.schedule_clear(text, ttl)
        return {"success": True, "ttl_seconds": ttl}

    def list_recent_folders(self, root_dir: str = "") -> Dict[str, Any]:
        target_root = str(root_dir or "").strip() or domain.load_preferences().get("root_evidences_dir", "")
        if not target_root:
            return {"success": True, "folders": []}
        try:
            folders = domain.list_recent_evidence_folders(Path(target_root))
            return {"success": True, "root_dir": target_root, "folders": folders}
        except Exception as exc:
            return {"success": False, "error": str(exc), "folders": []}

    def save_config(self, root_evidences_dir: str = "", clipboard_ttl_seconds: int = 20) -> Dict[str, Any]:
        try:
            prefs = domain.save_preferences(
                root_evidences_dir=root_evidences_dir,
                clipboard_ttl_seconds=clipboard_ttl_seconds,
            )
            return {"success": True, "preferences": prefs}
        except Exception as exc:
            return {"success": False, "error": str(exc)}


def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("toolbox.plugin.tempsecret")
        except Exception:
            pass

    api = TempSecretApi()
    ui_index = PLUGIN_DIR / "ui" / "index.html"
    window = create_plugin_window(
        title="Credenciais Temporárias",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=920,
        height=740,
        min_size=(760, 620),
    )

    if webview and window:
        def on_shown() -> None:
            icon_path = PLUGIN_DIR / "ui" / "assets" / "shield-check.ico"
            if icon_path.is_file():
                set_window_taskbar_icon(icon_path)

        window.events.shown += on_shown

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
