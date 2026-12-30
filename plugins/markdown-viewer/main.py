import os
import sys
import traceback
from pathlib import Path
from typing import Optional, Dict, Any

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

import importlib.util
from shared.web_utils import BasePluginApi, create_plugin_window, copy_to_clipboard
import webview

domain_path = PLUGIN_DIR / "domain.py"
spec = importlib.util.spec_from_file_location("markdown_viewer_domain", domain_path)
domain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(domain)


class MarkdownViewerApi(BasePluginApi):
    """API exposta para a interface WebView do visualizador de Markdown."""

    def __init__(self, initial_file: Optional[str] = None):
        super().__init__()
        self.initial_file = initial_file

    def get_initial_file(self) -> dict:
        """Retorna o arquivo passado como argumento inicial na inicialização, se houver."""
        if self.initial_file and Path(self.initial_file).exists():
            if domain.is_preview_extension(self.initial_file):
                return domain.read_preview_file(self.initial_file)
            return domain.read_markdown_file(self.initial_file)
        return {"success": False}

    def open_file_dialog(self) -> dict:
        """Abre caixa de diálogo para seleção de arquivos Markdown ou pré-visualizações."""
        try:
            if not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=True,
                file_types=(
                    "Markdown (*.md;*.markdown;*.mdown;*.mkd)",
                    "Pré-visualizações (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.ico;*.svg;*.pdf;*.csv;*.xls;*.xlsx;*.docx;*.doc)",
                    "Todos os arquivos (*.*)",
                )
            )
            if not result:
                return {"success": False, "cancelled": True}

            file_paths = result if isinstance(result, (list, tuple)) else [result]
            docs = []
            for p in file_paths:
                if domain.is_preview_extension(p):
                    res = domain.read_preview_file(p)
                else:
                    res = domain.read_markdown_file(p)
                if res.get("success"):
                    docs.append(res)

            if not docs:
                return {"success": False, "error": "Nenhum arquivo válido pôde ser lido."}

            return {
                "success": True,
                "files": docs,
                "data": docs[0],
                "path": docs[0].get("path", ""),
                "filename": docs[0].get("filename", ""),
                "content": docs[0].get("content", ""),
                "mtime": docs[0].get("mtime", 0),
                "readOnly": bool(docs[0].get("readOnly", False)),
                "fileType": docs[0].get("fileType", "markdown"),
            }
        except Exception as exc:
            return {"success": False, "error": f"Erro ao abrir arquivo: {str(exc)}"}

    def get_office_viewer_status(self) -> dict:
        """Retorna disponibilidade e caminhos dos assets offline do office-viewer."""
        return domain.get_office_viewer_status()

    def get_office_viewer_asset(self, asset_name: str) -> dict:
        """Carrega asset JS permitido (xlsx ou mammoth) em runtime do office-viewer."""
        return domain.get_office_viewer_asset(asset_name)

    def read_preview_file(self, path: str, encoding: str = "auto") -> dict:
        """Lê imagem, PDF ou arquivo Office em modo somente leitura."""
        return domain.read_preview_file(path, encoding=encoding)

    def open_preview_external(self, path: str) -> dict:
        """Abre arquivo de pré-visualização no visualizador padrão do sistema."""
        return domain.open_preview_external(path)

    def open_folder_dialog(self, md_only: bool = True) -> dict:
        """Abre diálogo nativo para seleção de pasta e retorna sua árvore de arquivos."""
        try:
            if not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(webview.FOLDER_DIALOG)
            if not result:
                return {"success": False, "cancelled": True}

            folder_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.list_directory_tree(folder_path, md_only=bool(md_only))
        except Exception as exc:
            return {"success": False, "error": f"Erro ao abrir pasta: {str(exc)}"}

    def list_folder(self, path: str, md_only: bool = True) -> dict:
        """Retorna a árvore de arquivos de uma pasta local."""
        res = domain.list_directory_tree(path, md_only=bool(md_only))
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"list_folder falhou ({path}): {res.get('error', '')}")
        return res

    def delete_path(self, target_path: str, root_path: str) -> dict:
        """Apaga arquivo ou pasta dentro de root_path."""
        res = domain.delete_path(target_path, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"delete_path falhou ({target_path}): {res.get('error', '')}")
        else:
            domain.write_log_line("INFO", "markdown-viewer.explorer", f"Item removido: {res.get('path', target_path)}")
        return res

    def rename_path(self, target_path: str, new_name: str, root_path: str) -> dict:
        """Renomeia arquivo ou pasta dentro de root_path."""
        res = domain.rename_path(target_path, new_name, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"rename_path falhou ({target_path} -> {new_name}): {res.get('error', '')}")
        elif not res.get("unchanged"):
            domain.write_log_line("INFO", "markdown-viewer.explorer", f"Item renomeado: {res.get('old_path')} -> {res.get('new_path')}")
        return res

    def move_path(self, source_path: str, dest_dir: str, root_path: str) -> dict:
        """Move arquivo ou pasta para dest_dir dentro de root_path."""
        res = domain.move_path(source_path, dest_dir, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"move_path falhou ({source_path} -> {dest_dir}): {res.get('error', '')}")
        elif not res.get("unchanged"):
            domain.write_log_line("INFO", "markdown-viewer.explorer", f"Item movido: {res.get('old_path')} -> {res.get('new_path')}")
        return res

    def create_file(self, parent_dir: str, relative_path: str, root_path: str, initial_content: str = "") -> dict:
        """Cria arquivo (e subpastas intermediárias) dentro de root_path."""
        res = domain.create_file(parent_dir, relative_path, root_path, initial_content=initial_content)
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"create_file falhou ({parent_dir} / {relative_path}): {res.get('error', '')}")
        else:
            domain.write_log_line("INFO", "markdown-viewer.explorer", f"Arquivo criado: {res.get('path')}")
        return res

    def create_directory(self, parent_dir: str, relative_path: str, root_path: str) -> dict:
        """Cria pasta (ou hierarquia aninhada) dentro de root_path."""
        res = domain.create_directory(parent_dir, relative_path, root_path)
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.explorer", f"create_directory falhou ({parent_dir} / {relative_path}): {res.get('error', '')}")
        else:
            domain.write_log_line("INFO", "markdown-viewer.explorer", f"Pasta criada: {res.get('path')}")
        return res

    def get_clipboard_text(self) -> dict:
        """Lê texto da área de transferência do sistema como fallback nativo."""
        res = domain.read_clipboard_text()
        if not res.get("success"):
            domain.write_log_line("WARN", "markdown-viewer.clipboard", f"get_clipboard_text falhou: {res.get('error', '')}")
        return res

    def log_event(self, level: str, target: str, message: str) -> dict:
        """Ponte Frontend -> Backend para persistir logs estruturados no arquivo diário do plugin."""
        return domain.write_log_line(level, target, message)

    def save_file_dialog(self, content: str, current_path: str = "", default_filename: str = "documento.md") -> dict:
        """Salva o arquivo atual ou solicita local para salvar novo arquivo."""
        try:
            if current_path and Path(current_path).suffix.lower() in domain.PREVIEW_ONLY_EXTENSIONS:
                return {
                    "success": False,
                    "readOnly": True,
                    "error": "Este arquivo está em modo somente leitura e não pode ser salvo.",
                }
            if current_path and Path(current_path).exists():
                return domain.save_markdown_file(current_path, content)

            if not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}

            win = webview.windows[0]
            clean_filename = default_filename or "documento.md"
            if not clean_filename.lower().endswith(".md"):
                clean_filename += ".md"

            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=clean_filename,
                file_types=("Markdown (*.md)", "Todos os arquivos (*.*)")
            )
            if not result:
                return {"success": False, "cancelled": True}

            save_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.save_markdown_file(save_path, content)
        except Exception as exc:
            return {"success": False, "error": f"Erro ao salvar arquivo: {str(exc)}"}

    def read_file(self, path: str) -> dict:
        """Lê um arquivo do disco a partir do caminho recebido."""
        return domain.read_markdown_file(path)

    def save_file(self, path: str, content: str) -> dict:
        """Salva o conteúdo em um caminho explícito."""
        return domain.save_markdown_file(path, content)

    def analyze_text(self, content: str) -> dict:
        """Retorna estatísticas do texto Markdown."""
        return {"success": True, "stats": domain.analyze_markdown(content)}

    def export_html_dialog(self, title: str, html_body: str) -> dict:
        """Exporta o HTML gerado para um arquivo .html standalone."""
        try:
            if not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename="documento.html",
                file_types=("HTML Document (*.html)", "Todos os arquivos (*.*)")
            )
            if not result:
                return {"success": False, "cancelled": True}

            save_path = result[0] if isinstance(result, (list, tuple)) else result
            doc = domain.export_html_document(title, html_body)
            Path(save_path).write_text(doc, encoding="utf-8")
            return {"success": True, "path": save_path}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao exportar HTML: {str(exc)}"}

    def get_file_info(self, path: str) -> dict:
        """Retorna informações de modificação do arquivo para Hot-Reload."""
        return domain.get_file_info(path)

    def get_plugin_version(self) -> dict:
        """Retorna a versão do plugin declarada no plugin.json."""
        try:
            pj = PLUGIN_DIR / "plugin.json"
            if pj.exists():
                import json
                data = json.loads(pj.read_text(encoding="utf-8"))
                return {"success": True, "version": data.get("version", "1.0.0")}
        except Exception:
            pass
        return {"success": True, "version": "1.0.0"}

    def save_session(self, session_data: dict, snapshots: Optional[dict] = None) -> dict:
        """Persiste o estado da sessão e os snapshots temporários das abas."""
        return domain.save_session(session_data, snapshots)

    def load_session(self) -> dict:
        """Carrega a sessão prévia e os conteúdos salvos nos snapshots."""
        return domain.load_session()

    def delete_tab_snapshot(self, tab_id: str) -> dict:
        """Remove o snapshot de uma aba fechada ou descartada."""
        return domain.delete_tab_snapshot(tab_id)

    def clear_session(self) -> dict:
        """Limpa todos os snapshots e histórico da sessão."""
        return domain.clear_all_session()

    def save_editor_theme(self, theme_data: dict) -> dict:
        """Salva um tema importado/customizado do editor em disco (get_session_dir()/themes)."""
        return domain.save_editor_theme(theme_data)

    def list_editor_themes(self) -> dict:
        """Lista todos os temas do editor salvos em disco."""
        return domain.list_editor_themes()

    def delete_editor_theme(self, theme_id: str) -> dict:
        """Remove um tema do editor salvo em disco."""
        return domain.delete_editor_theme(theme_id)

    def set_window_title(self, title: str) -> dict:
        """Atualiza o título da janela nativa do pywebview se disponível."""
        try:
            if webview.windows:
                webview.windows[0].set_title(title)
                return {"success": True}
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def select_and_prepare_image(self, md_path: str = "") -> Dict[str, Any]:
        """Abre seletor nativo de imagem e prepara caminho relativo (ou copia para ./assets/)."""
        if not str(md_path or "").strip():
            return {
                "success": False,
                "requires_save": True,
                "error": "Salve o arquivo Markdown antes de inserir uma imagem local com caminho relativo.",
            }
        if not webview or not webview.windows:
            return {"success": False, "error": "Janela principal não encontrada."}
        try:
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=(
                    "Imagens (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.ico;*.svg)",
                    "Todos os arquivos (*.*)",
                ),
            )
            if not result:
                return {"success": False, "cancelled": True}
            img_path = result[0] if isinstance(result, (list, tuple)) else result
            return domain.prepare_image_for_markdown(str(img_path), str(md_path))
        except Exception as exc:
            return {"success": False, "error": f"Erro ao selecionar imagem: {exc}"}

    def resolve_preview_image(self, md_path: str, src: str) -> Dict[str, Any]:
        """Resolve imagem relativa/local no preview Markdown para data: URI segura."""
        return domain.resolve_preview_image(str(md_path or ""), str(src or ""))




def _install_global_excepthook() -> None:
    """Registra exceções Python não tratadas no log estruturado antes de delegar ao hook original."""
    prev_hook = sys.excepthook

    def _hook(exc_type, exc_value, exc_tb):
        try:
            tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            domain.write_log_line("ERROR", "markdown-viewer.python", f"Exceção não tratada: {tb_text}")
        except Exception:
            pass
        prev_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def main():
    _install_global_excepthook()
    version = ""
    try:
        import json
        manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
        version = str(manifest.get("version") or "")
    except Exception:
        pass
    domain.init_plugin_logger(version=version)

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("toolbox.plugin.markdownviewer")
        except Exception:
            pass

    initial_file = sys.argv[1] if len(sys.argv) > 1 and Path(sys.argv[1]).exists() else None
    api = MarkdownViewerApi(initial_file=initial_file)
    ui_index = Path(__file__).parent / "ui" / "index.html"
    window = create_plugin_window(
        title="Visualizador de Markdown",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=1000,
        height=720,
        min_size=(720, 520),
    )
    if webview and window:
        def on_shown():
            domain.set_window_taskbar_icon()
            import threading
            threading.Timer(0.6, domain.set_window_taskbar_icon).start()

        window.events.shown += on_shown

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
