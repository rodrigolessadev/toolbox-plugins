"""Entrypoint pywebview do plugin office-viewer (Visualizador de Documentos)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

import importlib.util
from shared.web_utils import BasePluginApi, create_plugin_window

try:
    import webview
except ImportError:
    webview = None

_domain_spec = importlib.util.spec_from_file_location(
    "office_viewer_domain", PLUGIN_DIR / "domain.py"
)
domain = importlib.util.module_from_spec(_domain_spec)
_domain_spec.loader.exec_module(domain)


class OfficeViewerApi(BasePluginApi):
    """Bridge IPC exposta ao frontend JS do visualizador de documentos."""

    def __init__(self, initial_file: Optional[str] = None):
        super().__init__()
        self.initial_file = initial_file

    def get_initial_file(self) -> Dict[str, Any]:
        """Retorna o arquivo recebido via CLI na inicialização, se existir."""
        if self.initial_file and Path(self.initial_file).is_file():
            return domain.read_document_file(self.initial_file)
        return {"success": False}

    def open_file_dialog(self) -> Dict[str, Any]:
        """Abre diálogo nativo para seleção de um ou mais arquivos suportados."""
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=True,
                file_types=(
                    "Documentos e Planilhas (*.csv;*.xls;*.xlsx;*.docx;*.doc)",
                    "Planilhas (*.csv;*.xls;*.xlsx)",
                    "Documentos Word (*.docx;*.doc)",
                    "Todos os arquivos (*.*)",
                ),
            )
            if not result:
                return {"success": False, "cancelled": True}

            file_paths = result if isinstance(result, (list, tuple)) else [result]
            files = []
            errors = []
            for p in file_paths:
                res = domain.read_document_file(p)
                if res.get("success") or res.get("requiresConfirmation"):
                    files.append(res)
                else:
                    errors.append(res.get("error", f"Falha ao abrir {p}"))

            if not files:
                return {
                    "success": False,
                    "error": "; ".join(errors) or "Nenhum arquivo válido pôde ser lido.",
                }
            return {"success": True, "files": files, "errors": errors}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao abrir arquivo: {str(exc)}"}

    def read_file(
        self, path: str, encoding: str = "auto", force: bool = False
    ) -> Dict[str, Any]:
        """Lê um arquivo do disco em modo somente leitura."""
        return domain.read_document_file(path, encoding=encoding, force=bool(force))

    def get_file_info(self, path: str) -> Dict[str, Any]:
        """Retorna mtime e size para monitoramento Live Watch."""
        return domain.get_file_info(path)

    def export_csv_dialog(
        self, content: str, default_filename: str = "planilha.csv"
    ) -> Dict[str, Any]:
        """Abre SAVE_DIALOG e exporta uma cópia CSV em UTF-8."""
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            clean_name = (default_filename or "planilha.csv").strip()
            if not clean_name.lower().endswith(".csv"):
                clean_name += ".csv"
            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=clean_name,
                file_types=("CSV UTF-8 (*.csv)", "Todos os arquivos (*.*)"),
            )
            if not result:
                return {"success": False, "cancelled": True}
            save_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.export_csv_file(save_path, content)
        except Exception as exc:
            return {"success": False, "error": f"Erro ao exportar CSV: {str(exc)}"}

    def open_external_url(self, url: str) -> Dict[str, Any]:
        """Abre link externo validado no navegador padrão do sistema."""
        return domain.open_external_url(url)

    def get_plugin_version(self) -> Dict[str, Any]:
        """Retorna a versão declarada no plugin.json."""
        try:
            pj = PLUGIN_DIR / "plugin.json"
            if pj.is_file():
                data = json.loads(pj.read_text(encoding="utf-8"))
                return {"success": True, "version": data.get("version", "1.0.0")}
        except Exception:
            pass
        return {"success": True, "version": "1.0.0"}

    def save_session(self, session_data: Dict[str, Any]) -> Dict[str, Any]:
        """Salva apenas metadados e caminhos das abas abertas."""
        return domain.save_session(session_data)

    def load_session(self) -> Dict[str, Any]:
        """Carrega sessão leve salva anteriormente."""
        return domain.load_session()


def main() -> None:
    initial_file = (
        sys.argv[1] if len(sys.argv) > 1 and Path(sys.argv[1]).is_file() else None
    )
    api = OfficeViewerApi(initial_file=initial_file)
    ui_index = PLUGIN_DIR / "ui" / "index.html"
    create_plugin_window(
        title="Visualizador de Documentos",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=1120,
        height=760,
        min_size=(760, 540),
    )

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
