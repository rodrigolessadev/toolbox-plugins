"""Entrypoint pywebview do plugin stract-json (Editor/Visualizador JSON & Logs Kibana)."""

from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path
from typing import Optional

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from shared.web_utils import BasePluginApi, create_plugin_window, copy_to_clipboard

try:
    import webview
except ImportError:
    webview = None

domain_path = PLUGIN_DIR / "domain.py"
spec = importlib.util.spec_from_file_location("stract_json_domain", domain_path)
domain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(domain)


def _install_global_excepthook() -> None:
    orig_hook = sys.excepthook

    def _hook(exc_type, exc_value, exc_tb):
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        domain.write_log_line("ERROR", "stract-json.backend", tb_text)
        orig_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def handle_ipc(input_data: dict) -> dict:
    req_id = input_data.get("request_id") or "req_stract_json"
    raw_content = input_data.get("content") or input_data.get("raw_content") or ""
    target_field = input_data.get("field") or input_data.get("target_field") or ""
    try:
        result = domain.extract_json_from_text(raw_content, target_field)
        return {
            "protocol_version": "1.0",
            "request_id": req_id,
            "status": "success",
            "result": result,
        }
    except Exception as e:
        domain.write_log_line("ERROR", "stract-json.ipc", f"handle_ipc falhou: {e}")
        return {
            "protocol_version": "1.0",
            "request_id": req_id,
            "status": "error",
            "error": str(e),
        }


class StractJsonApi(BasePluginApi):
    """Bridge IPC exposta ao frontend JS do Stract JSON."""

    def __init__(self, initial_file: Optional[str] = None):
        super().__init__()
        self.initial_file = initial_file

    # ── Extração, validação e formatação JSON ──
    def extract_json(self, raw_text: str, target_field: str = "") -> dict:
        return domain.extract_json_from_text(raw_text, target_field)

    def validate_json(self, raw_text: str) -> dict:
        return domain.validate_json(raw_text)

    def format_json(self, raw_text: str, indent: int = 2) -> dict:
        return domain.format_json(raw_text, indent=indent)

    def minify_json(self, raw_text: str) -> dict:
        return domain.minify_json(raw_text)

    # ── Clipboard & Metadados ──
    def copy_text(self, text: str) -> dict:
        try:
            copy_to_clipboard(text or "")
            return {"success": True}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_plugin_version(self) -> dict:
        try:
            pj = PLUGIN_DIR / "plugin.json"
            if pj.exists():
                data = json.loads(pj.read_text(encoding="utf-8"))
                return {"success": True, "version": data.get("version", "1.2.0")}
        except Exception:
            pass
        return {"success": True, "version": "1.2.0"}

    def set_window_title(self, title: str) -> dict:
        try:
            if webview and webview.windows:
                webview.windows[0].set_title(title)
            return {"success": True}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def log_event(self, level: str, target: str, message: str) -> dict:
        return domain.write_log_line(level, target, message)

    # ── Pré-visualização Somente Leitura (Imagem, PDF, Office) ──
    def get_office_viewer_status(self) -> dict:
        return domain.get_office_viewer_status()

    def get_office_viewer_asset(self, asset_name: str) -> dict:
        return domain.get_office_viewer_asset(asset_name)

    def read_preview_file(self, path: str, encoding: str = "auto") -> dict:
        return domain.read_preview_file(path, encoding=encoding)

    def open_preview_external(self, path: str) -> dict:
        return domain.open_preview_external(path)

    # ── Arquivos & Diálogos ──
    def get_initial_file(self) -> dict:
        if self.initial_file and Path(self.initial_file).is_file():
            if domain.is_preview_extension(self.initial_file):
                return domain.read_preview_file(self.initial_file)
            return domain.read_text_file(self.initial_file)
        return {"success": False}

    def open_file_dialog(self) -> dict:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=True,
                file_types=(
                    "JSON e Logs (*.json;*.log;*.txt;*.ndjson;*.jsonl)",
                    "Pré-visualizações (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.ico;*.svg;*.pdf;*.csv;*.xls;*.xlsx;*.docx;*.doc)",
                    "Arquivos JSON (*.json)",
                    "Logs e Texto (*.log;*.txt)",
                    "Todos os arquivos (*.*)",
                ),
            )
            if not result:
                return {"success": False, "cancelled": True}
            paths = result if isinstance(result, (list, tuple)) else [result]
            files = []
            for p in paths:
                res = domain.read_preview_file(p) if domain.is_preview_extension(p) else domain.read_text_file(p)
                if res.get("success"):
                    files.append(res)
            if not files:
                return {"success": False, "error": "Nenhum arquivo válido pôde ser lido."}
            return {"success": True, "files": files}
        except Exception as exc:
            domain.write_log_line("ERROR", "stract-json.dialog", f"open_file_dialog falhou: {exc}")
            return {"success": False, "error": f"Erro ao abrir arquivo: {exc}"}

    def save_file_dialog(self, content: str, current_path: str = "", default_filename: str = "dados.json") -> dict:
        try:
            if current_path and (domain.is_preview_extension(current_path) or (Path(current_path).exists() and not domain.is_editable_json_path(current_path))):
                return {
                    "success": False,
                    "readOnly": True,
                    "error": "Este arquivo está em modo somente leitura. Apenas arquivos .json podem ser salvos.",
                }
            if current_path and Path(current_path).exists():
                return domain.save_text_file(current_path, content)
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            clean_name = (default_filename or "dados.json").strip()
            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=clean_name,
                file_types=("JSON (*.json)", "Logs (*.log)", "Texto (*.txt)", "Todos os arquivos (*.*)"),
            )
            if not result:
                return {"success": False, "cancelled": True}
            save_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.save_text_file(save_path, content)
        except Exception as exc:
            domain.write_log_line("ERROR", "stract-json.dialog", f"save_file_dialog falhou: {exc}")
            return {"success": False, "error": f"Erro ao salvar arquivo: {exc}"}

    def read_file(self, path: str) -> dict:
        return domain.read_text_file(path)

    def save_file(self, path: str, content: str) -> dict:
        return domain.save_text_file(path, content)

    def get_file_info(self, path: str) -> dict:
        return domain.get_file_info(path)

    # ── Explorador de Diretórios ──
    def open_folder_dialog(self, json_only: bool = False) -> dict:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(webview.FOLDER_DIALOG)
            if not result:
                return {"success": False, "cancelled": True}
            folder_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.list_directory_tree(folder_path, json_only=bool(json_only))
        except Exception as exc:
            return {"success": False, "error": f"Erro ao abrir pasta: {exc}"}

    def list_folder(self, path: str, json_only: bool = False) -> dict:
        return domain.list_directory_tree(path, json_only=bool(json_only))

    def create_file(self, parent_dir: str, relative_path: str, root_path: str, initial_content: str = "") -> dict:
        res = domain.create_file(parent_dir, relative_path, root_path, initial_content=initial_content)
        domain.write_log_line(
            "INFO" if res.get("success") else "WARN",
            "stract-json.explorer",
            f"create_file: {res.get('path') if res.get('success') else res.get('error', '')}",
        )
        return res

    def create_directory(self, parent_dir: str, relative_path: str, root_path: str) -> dict:
        res = domain.create_directory(parent_dir, relative_path, root_path)
        domain.write_log_line(
            "INFO" if res.get("success") else "WARN",
            "stract-json.explorer",
            f"create_directory: {res.get('path') if res.get('success') else res.get('error', '')}",
        )
        return res

    def rename_path(self, target_path: str, new_name: str, root_path: str) -> dict:
        res = domain.rename_path(target_path, new_name, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "stract-json.explorer", f"rename_path falhou: {res.get('error', '')}")
        elif not res.get("unchanged"):
            domain.write_log_line("INFO", "stract-json.explorer", f"Item renomeado: {res.get('old_path')} -> {res.get('new_path')}")
        return res

    def move_path(self, source_path: str, dest_dir: str, root_path: str) -> dict:
        res = domain.move_path(source_path, dest_dir, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "stract-json.explorer", f"move_path falhou: {res.get('error', '')}")
        elif not res.get("unchanged"):
            domain.write_log_line("INFO", "stract-json.explorer", f"Item movido: {res.get('old_path')} -> {res.get('new_path')}")
        return res

    def delete_path(self, target_path: str, root_path: str) -> dict:
        res = domain.delete_path(target_path, root_path)
        domain.write_log_line(
            "INFO" if res.get("success") else "WARN",
            "stract-json.explorer",
            f"delete_path: {res.get('path') if res.get('success') else res.get('error', '')}",
        )
        return res

    # ── Sessão & Hot Exit ──
    def save_session(self, session_data: dict, snapshots: Optional[dict] = None) -> dict:
        return domain.save_session(session_data, snapshots)

    def load_session(self) -> dict:
        return domain.load_session()

    def delete_tab_snapshot(self, tab_id: str) -> dict:
        return domain.delete_tab_snapshot(tab_id)

    def clear_session(self) -> dict:
        return domain.clear_all_session()

    # ── Temas Compartilhados ──
    def save_editor_theme(self, theme_data: dict) -> dict:
        return domain.save_editor_theme(theme_data)

    def list_editor_themes(self) -> dict:
        return domain.list_editor_themes()

    def delete_editor_theme(self, theme_id: str) -> dict:
        return domain.delete_editor_theme(theme_id)


def main():
    _install_global_excepthook()
    initial_file = sys.argv[1] if len(sys.argv) > 1 and Path(sys.argv[1]).is_file() else None
    domain.write_log_line("INFO", "stract-json.app", f"Iniciando Stract JSON (initial_file={bool(initial_file)})")

    api = StractJsonApi(initial_file=initial_file)
    ui_index = Path(__file__).parent / "ui" / "index.html"
    create_plugin_window(
        title="Stract JSON",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=1180,
        height=760,
        min_size=(760, 540),
    )

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
