import base64
import html
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, Any, Dict
from urllib.parse import quote


def read_markdown_file(file_path: str) -> dict:
    """Lê um arquivo Markdown local e extrai estatísticas básicas."""
    if not file_path:
        return {"success": False, "error": "Caminho de arquivo não fornecido."}

    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"Arquivo '{file_path}' não encontrado."}

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        mtime = path.stat().st_mtime
        stats = analyze_markdown(content)
        return {
            "success": True,
            "path": str(path.resolve()),
            "filename": path.name,
            "content": content,
            "mtime": mtime,
            "stats": stats
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler arquivo: {str(exc)}"}


def get_file_info(file_path: str) -> dict:
    """Retorna metadados de modificação do arquivo para Live Watcher/Hot-Reload."""
    if not file_path:
        return {"success": False, "error": "Caminho não fornecido."}
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "exists": False}
    try:
        stat = path.stat()
        return {
            "success": True,
            "exists": True,
            "mtime": stat.st_mtime,
            "size": stat.st_size
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def save_markdown_file(file_path: str, content: str) -> dict:
    """Salva o conteúdo em um arquivo Markdown local."""
    if not file_path:
        return {"success": False, "error": "Caminho de arquivo não fornecido."}

    path = Path(file_path)
    if path.suffix.lower() in PREVIEW_ONLY_EXTENSIONS:
        return {
            "success": False,
            "readOnly": True,
            "error": f"Arquivo '{path.name}' está em modo somente leitura. Apenas arquivos Markdown (.md) podem ser salvos.",
        }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content or "", encoding="utf-8")
        stats = analyze_markdown(content or "")
        return {
            "success": True,
            "path": str(path.resolve()),
            "filename": path.name,
            "stats": stats
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar arquivo: {str(exc)}"}


def analyze_markdown(content: str) -> dict:
    """Calcula estatísticas de um documento Markdown."""
    text = content or ""
    lines = text.splitlines()
    words = re.findall(r"\b\w+\b", text)
    headings = re.findall(r"^(#{1,6})\s+(.+)$", text, flags=re.MULTILINE)
    # 1. Contar e isolar blocos cercados (fenced)
    fenced_blocks = len(re.findall(r"^\s*(?:`{3,}|~{3,})", text, flags=re.MULTILINE)) // 2
    clean_text_no_fences = re.sub(r"(?ms)^\s*(?:`{3,}|~{3,}).*?^\s*(?:`{3,}|~{3,})", "", text)

    # 2. Contar blocos puramente indentados (4 espaços ou 1 tab após linha em branco)
    indented_blocks = len(re.findall(r"(?:(?<=\n\n)|^\n*)((?:(?: {4}|\t)[^\n]*\n?)+)", clean_text_no_fences))
    code_blocks = fenced_blocks + indented_blocks

    # Tempo estimado de leitura (base média: 200 palavras/minuto)
    w_count = len(words)
    read_time_min = max(1, round(w_count / 200)) if w_count > 0 else 0

    return {
        "line_count": len(lines),
        "word_count": w_count,
        "char_count": len(text),
        "heading_count": len(headings),
        "code_block_count": code_blocks,
        "read_time_min": read_time_min
    }


def export_html_document(title: str, body_html: str) -> str:
    """Gera um documento HTML autônomo e estilizado pronto para visualização/impressão."""
    safe_title = html.escape(title or "Documento Markdown")
    return f"""<!DOCTYPE html>
<html lang="pt-BR" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <title>{safe_title}</title>
  <style>
    :root {{
      --bg: #0f172a;
      --bg-surface: #1e293b;
      --bg-card: #1e293b;
      --bg-input: #0f172a;
      --fg: #f8fafc;
      --fg-muted: #94a3b8;
      --border: #334155;
      --accent: #3b82f6;
      --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      --font-mono: 'Consolas', 'Courier New', monospace;
    }}
    body {{
      background: var(--bg);
      color: var(--fg);
      font-family: var(--font-sans);
      line-height: 1.6;
      padding: 40px 20px;
      margin: 0 auto;
      max-width: 900px;
    }}
    h1, h2, h3, h4, h5, h6 {{
      color: var(--fg);
      border-bottom: 1px solid var(--border);
      padding-bottom: 6px;
      margin-top: 24px;
    }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    pre {{
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 14px;
      overflow-x: auto;
      font-family: var(--font-mono);
      font-size: 13px;
    }}
    code {{
      background: var(--bg-surface);
      padding: 2px 6px;
      border-radius: 4px;
      font-family: var(--font-mono);
      font-size: 13px;
    }}
    blockquote {{
      border-left: 4px solid var(--accent);
      margin: 16px 0;
      padding: 8px 16px;
      background: var(--bg-surface);
      border-radius: 0 6px 6px 0;
      color: var(--fg-muted);
    }}
    table {{
      border-collapse: collapse;
      width: 100%;
      margin: 16px 0;
    }}
    th, td {{
      border: 1px solid var(--border);
      padding: 8px 12px;
      text-align: left;
    }}
    th {{ background: var(--bg-surface); }}
  </style>
</head>
<body>
  {body_html}
</body>
</html>"""


FILE_TEXT_ICON_PATH = Path(__file__).resolve().parent / "ui" / "assets" / "file-text.ico"


def set_window_taskbar_icon(icon_path: Optional[Path] = None, hwnd: Optional[int] = None) -> bool:
    """Atualiza o ícone da janela e da barra de tarefas no Windows (delega para shared.web_utils)."""
    try:
        from shared.web_utils import set_window_taskbar_icon as _set_icon
    except ImportError:
        from plugins.shared.web_utils import set_window_taskbar_icon as _set_icon
    return _set_icon(icon_path=icon_path or FILE_TEXT_ICON_PATH, hwnd=hwnd)

def get_session_dir() -> Path:
    """Retorna o diretório de snapshots e estado de sessão do Visualizador de Markdown."""
    if sys.platform == "win32" and "APPDATA" in os.environ:
        base_dir = Path(os.environ["APPDATA"]) / "com.toolbox.desktop" / "markdown_viewer_session"
    else:
        base_dir = Path.home() / ".toolbox" / "markdown_viewer_session"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def _is_readonly_session_tab(tab: dict) -> bool:
    if not isinstance(tab, dict):
        return False
    if tab.get("readOnly"):
        return True
    file_type = str(tab.get("fileType") or "").strip().lower()
    if file_type in READ_ONLY_FILE_TYPES:
        return True
    raw_path = tab.get("filePath") or tab.get("path") or ""
    if raw_path and Path(str(raw_path)).suffix.lower() in PREVIEW_ONLY_EXTENSIONS:
        return True
    return False


def _sanitize_session_tabs(tabs: Any) -> tuple[list[dict], set[str]]:
    clean_tabs: list[dict] = []
    editable_ids: set[str] = set()
    if not isinstance(tabs, list):
        return clean_tabs, editable_ids

    for tab in tabs:
        if not isinstance(tab, dict):
            continue
        tab_id = str(tab.get("id") or "")
        clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", tab_id)
        if _is_readonly_session_tab(tab):
            file_path = str(tab.get("filePath") or tab.get("path") or "")
            if not file_path:
                continue
            filename = str(tab.get("filename") or tab.get("title") or Path(file_path).name)
            file_type = str(tab.get("fileType") or get_file_type(file_path))
            entry: dict[str, Any] = {
                "id": tab_id,
                "title": filename,
                "filename": filename,
                "filePath": file_path,
                "path": file_path,
                "fileType": file_type,
                "readOnly": True,
                "lastMtime": tab.get("lastMtime") or 0,
            }
            for optional_key in ("csvEncoding", "zoom", "activeSheet"):
                if optional_key in tab and isinstance(tab[optional_key], (str, int, float)):
                    entry[optional_key] = tab[optional_key]
            for forbidden in _FORBIDDEN_SESSION_TAB_KEYS:
                entry.pop(forbidden, None)
            clean_tabs.append(entry)
        else:
            entry = {k: v for k, v in tab.items() if k not in _FORBIDDEN_SESSION_TAB_KEYS or k == "savedContent"}
            clean_tabs.append(entry)
            if clean_id:
                editable_ids.add(clean_id)
    return clean_tabs, editable_ids


def save_session(session_data: dict, snapshots: Optional[dict] = None) -> dict:
    """Salva os metadados de sessão em session.json e snapshots .tmp apenas para abas editáveis."""
    import json
    try:
        s_dir = get_session_dir()
        session_file = s_dir / "session.json"

        safe_session = dict(session_data or {})
        clean_tabs, editable_ids = _sanitize_session_tabs(safe_session.get("tabs", []))
        safe_session["tabs"] = clean_tabs

        # Salva o arquivo de índice de sessão (sem base64 ou dados binários)
        session_file.write_text(json.dumps(safe_session, indent=2, ensure_ascii=False), encoding="utf-8")

        # Salva os snapshots individuais apenas para abas editáveis
        if snapshots and isinstance(snapshots, dict):
            for tab_id, content in snapshots.items():
                clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
                if clean_id not in editable_ids:
                    continue
                tmp_file = s_dir / f"{clean_id}.tmp"
                tmp_file.write_text(content or "", encoding="utf-8")

        # Remove arquivos temporários órfãos ou pertencentes a abas somente leitura
        for f in s_dir.glob("*.tmp"):
            tab_name_prefix = f.stem
            if tab_name_prefix not in editable_ids:
                try:
                    f.unlink()
                except Exception:
                    pass

        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar sessão: {str(exc)}"}


def load_session() -> dict:
    """Carrega o estado prévio da sessão e o conteúdo restaurado de cada snapshot .tmp."""
    import json
    try:
        s_dir = get_session_dir()
        session_file = s_dir / "session.json"
        if not session_file.exists():
            return {"success": True, "hasSession": False, "data": None}

        raw_data = json.loads(session_file.read_text(encoding="utf-8"))
        tabs = raw_data.get("tabs", [])

        restored_tabs = []
        for tab in tabs:
            if not isinstance(tab, dict):
                continue
            if _is_readonly_session_tab(tab):
                file_path = str(tab.get("filePath") or tab.get("path") or "")
                if not file_path:
                    continue
                filename = str(tab.get("filename") or tab.get("title") or Path(file_path).name)
                tab_copy: dict[str, Any] = {
                    "id": tab.get("id", ""),
                    "title": filename,
                    "filename": filename,
                    "filePath": file_path,
                    "path": file_path,
                    "fileType": str(tab.get("fileType") or get_file_type(file_path)),
                    "readOnly": True,
                    "lastMtime": tab.get("lastMtime") or 0,
                }
                for optional_key in ("csvEncoding", "zoom", "activeSheet"):
                    if optional_key in tab and isinstance(tab[optional_key], (str, int, float)):
                        tab_copy[optional_key] = tab[optional_key]
                restored_tabs.append(tab_copy)
                continue

            tab_id = tab.get("id", "")
            clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
            tmp_file = s_dir / f"{clean_id}.tmp"

            content = None
            if tmp_file.exists():
                content = tmp_file.read_text(encoding="utf-8", errors="replace")
            elif tab.get("path") and Path(tab.get("path")).exists():
                content = Path(tab.get("path")).read_text(encoding="utf-8", errors="replace")

            if content is not None:
                tab_copy = dict(tab)
                tab_copy["content"] = content
                restored_tabs.append(tab_copy)

        raw_data["tabs"] = restored_tabs
        has_session = len(restored_tabs) > 0

        return {"success": True, "hasSession": has_session, "data": raw_data}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao carregar sessão: {str(exc)}", "hasSession": False}


def delete_tab_snapshot(tab_id: str) -> dict:
    """Remove o snapshot temporário de uma aba específica."""
    try:
        if not tab_id:
            return {"success": True}
        clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
        s_dir = get_session_dir()
        tmp_file = s_dir / f"{clean_id}.tmp"
        if tmp_file.exists():
            tmp_file.unlink()
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def clear_all_session() -> dict:
    """Limpa todo o histórico de sessão e snapshots temporários."""
    try:
        s_dir = get_session_dir()
        for f in s_dir.glob("*.*"):
            try:
                f.unlink()
            except Exception:
                pass
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


IGNORED_DIRS = {".git", "node_modules", "__pycache__", "dist", ".venv", "venv"}
MARKDOWN_EXTENSIONS = {".md", ".markdown", ".mdown", ".mkd"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".svg"}
PDF_EXTENSIONS = {".pdf"}
SPREADSHEET_EXTENSIONS = {".csv", ".xls", ".xlsx"}
DOCUMENT_EXTENSIONS = {".docx", ".doc"}
OFFICE_EXTENSIONS = SPREADSHEET_EXTENSIONS | DOCUMENT_EXTENSIONS
PREVIEW_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS | OFFICE_EXTENSIONS
PREVIEW_ONLY_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS | {".xls", ".xlsx", ".docx", ".doc"}
READ_ONLY_FILE_TYPES = {"image", "pdf", "spreadsheet", "document"}
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024

IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
}
OFFICE_VENDOR_ASSETS = {
    "xlsx": "xlsx.full.min.js",
    "mammoth": "mammoth.browser.min.js",
}
OFFICE_VIEWER_MISSING_MSG = (
    "Instale o plugin Visualizador de Documentos (office-viewer) pelo Marketplace "
    "do Toolbox para visualizar este arquivo."
)
_FORBIDDEN_SESSION_TAB_KEYS = {
    "base64",
    "data_url",
    "blobUrl",
    "bytes",
    "raw",
    "sheets",
    "safeHtml",
    "content",
    "savedContent",
    "text",
    "rows",
    "workbook",
    "data",
}
_OFFICE_DOMAIN_CACHE: dict[str, Any] = {"key": None, "module": None}

TEXT_EXTENSIONS = MARKDOWN_EXTENSIONS | {
    ".txt", ".sql", ".json", ".yaml", ".yml", ".xml", ".csv",
    ".log", ".ini", ".cfg", ".toml", ".py", ".js", ".ts",
    ".css", ".html", ".sh", ".ps1",
}


def get_file_type(file_path: str) -> str:
    """Classifica o tipo lógico do arquivo para abertura e ícones do Explorador."""
    ext = Path(str(file_path or "")).suffix.lower()
    if ext in MARKDOWN_EXTENSIONS:
        return "markdown"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in PDF_EXTENSIONS:
        return "pdf"
    if ext in SPREADSHEET_EXTENSIONS:
        return "spreadsheet"
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    return "text"


def is_preview_extension(file_path: str) -> bool:
    """Indica se a extensão pertence aos formatos de pré-visualização somente leitura."""
    return Path(str(file_path or "")).suffix.lower() in PREVIEW_EXTENSIONS


def resolve_office_viewer_dir() -> Optional[Path]:
    """Localiza o plugin office-viewer instalado ou na pasta irmã de desenvolvimento."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "com.toolbox.desktop" / "plugins" / "office-viewer")
    candidates.append(Path.home() / ".toolbox" / "plugins" / "office-viewer")
    candidates.append(Path(__file__).resolve().parent.parent / "office-viewer")

    for cand in candidates:
        try:
            if cand.is_dir() and (cand / "domain.py").is_file():
                return cand.resolve()
        except OSError:
            continue
    return None


def _load_office_viewer_domain(office_dir: Path) -> Any:
    domain_file = (office_dir / "domain.py").resolve()
    mtime = domain_file.stat().st_mtime
    cache_key = (str(domain_file), mtime)
    if _OFFICE_DOMAIN_CACHE.get("key") == cache_key and _OFFICE_DOMAIN_CACHE.get("module") is not None:
        return _OFFICE_DOMAIN_CACHE["module"]

    spec = importlib.util.spec_from_file_location("office_viewer_runtime_domain", domain_file)
    if spec is None or spec.loader is None:
        raise RuntimeError("Não foi possível carregar o módulo domain.py do office-viewer.")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _OFFICE_DOMAIN_CACHE["key"] = cache_key
    _OFFICE_DOMAIN_CACHE["module"] = mod
    return mod


def get_office_viewer_status() -> dict:
    """Retorna disponibilidade e caminhos dos assets offline do office-viewer."""
    office_dir = resolve_office_viewer_dir()
    if office_dir is None:
        return {
            "available": False,
            "path": "",
            "assets": {"xlsx": "", "mammoth": ""},
        }

    vendor_dir = office_dir / "ui" / "vendor"
    assets: dict[str, str] = {}
    for key, filename in OFFICE_VENDOR_ASSETS.items():
        asset_path = vendor_dir / filename
        assets[key] = str(asset_path.resolve()) if asset_path.is_file() else ""

    return {
        "available": True,
        "path": str(office_dir),
        "assets": assets,
    }


def get_office_viewer_asset(asset_name: str) -> dict:
    """Carrega o conteúdo JS de um asset permitido do office-viewer em runtime (sem cópia no .zip)."""
    key = str(asset_name or "").strip().lower()
    if key not in OFFICE_VENDOR_ASSETS:
        return {"success": False, "error": f"Asset não permitido: '{asset_name}'."}

    office_dir = resolve_office_viewer_dir()
    if office_dir is None:
        return {"success": False, "officeViewerMissing": True, "error": OFFICE_VIEWER_MISSING_MSG}

    vendor_dir = (office_dir / "ui" / "vendor").resolve()
    filename = OFFICE_VENDOR_ASSETS[key]
    target = (vendor_dir / filename).resolve()
    if target.parent != vendor_dir or not target.is_file():
        return {"success": False, "error": f"Asset '{filename}' não encontrado no office-viewer."}

    try:
        content = target.read_text(encoding="utf-8")
        return {
            "success": True,
            "asset": key,
            "filename": filename,
            "path": str(target),
            "content": content,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler asset '{filename}': {exc}"}


def read_preview_file(file_path: str, encoding: str = "auto") -> dict:
    """Lê arquivos de pré-visualização somente leitura (imagem, PDF ou Office)."""
    if not file_path or not str(file_path).strip():
        return {"success": False, "error": "Caminho de arquivo não fornecido."}

    path = Path(str(file_path).strip())
    if not path.exists():
        return {"success": False, "error": f"Arquivo '{file_path}' não encontrado."}
    if not path.is_file():
        return {"success": False, "error": f"O caminho '{file_path}' não é um arquivo válido."}

    ext = path.suffix.lower()
    if ext not in PREVIEW_EXTENSIONS:
        return {"success": False, "error": f"Extensão '{ext or '(sem extensão)'}' não suportada para pré-visualização."}

    try:
        resolved = path.resolve()
        stat = resolved.stat()
        size = stat.st_size
        mtime = stat.st_mtime

        if size > MAX_FILE_SIZE_BYTES:
            mb = size / (1024 * 1024)
            limit_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
            return {
                "success": False,
                "error": f"O arquivo '{resolved.name}' possui {mb:.1f} MB, acima do limite de {limit_mb} MB para pré-visualização.",
                "path": str(resolved),
                "filename": resolved.name,
                "size": size,
                "maxSize": MAX_FILE_SIZE_BYTES,
            }

        file_type = get_file_type(str(resolved))
        file_url = resolved.as_uri()

        if ext in IMAGE_EXTENSIONS:
            mime = IMAGE_MIME_TYPES.get(ext, "application/octet-stream")
            raw = resolved.read_bytes()
            b64 = base64.b64encode(raw).decode("ascii")
            return {
                "success": True,
                "fileType": "image",
                "type": ext.lstrip("."),
                "extension": ext,
                "readOnly": True,
                "path": str(resolved),
                "filename": resolved.name,
                "mime": mime,
                "file_url": file_url,
                "data_url": f"data:{mime};base64,{b64}",
                "size": size,
                "mtime": mtime,
            }

        if ext in PDF_EXTENSIONS:
            raw = resolved.read_bytes()
            b64 = base64.b64encode(raw).decode("ascii")
            return {
                "success": True,
                "fileType": "pdf",
                "type": "pdf",
                "extension": ext,
                "readOnly": True,
                "path": str(resolved),
                "filename": resolved.name,
                "mime": "application/pdf",
                "file_url": file_url,
                "base64": b64,
                "size": size,
                "mtime": mtime,
            }

        # Office (.csv, .xls, .xlsx, .docx, .doc) — reuso em runtime do office-viewer
        office_dir = resolve_office_viewer_dir()
        if office_dir is None:
            return {
                "success": True,
                "officeViewerMissing": True,
                "officeViewerAvailable": False,
                "fileType": file_type,
                "type": ext.lstrip("."),
                "extension": ext,
                "readOnly": True,
                "path": str(resolved),
                "filename": resolved.name,
                "file_url": file_url,
                "size": size,
                "mtime": mtime,
                "message": OFFICE_VIEWER_MISSING_MSG,
            }

        office_domain = _load_office_viewer_domain(office_dir)
        res = office_domain.read_document_file(str(resolved), encoding=encoding, force=False)
        if not isinstance(res, dict):
            return {"success": False, "error": "Resposta inválida do módulo office-viewer."}
        res = dict(res)
        res["fileType"] = file_type
        res["extension"] = ext
        res["readOnly"] = True
        res["officeViewerAvailable"] = True
        res["officeViewerMissing"] = False
        res.setdefault("file_url", file_url)
        return res
    except PermissionError:
        return {"success": False, "error": f"Permissão negada ao ler '{path.name}'."}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler arquivo de pré-visualização: {exc}"}


def open_preview_external(file_path: str) -> dict:
    """Abre um arquivo local de pré-visualização no visualizador padrão do sistema."""
    if not file_path or not str(file_path).strip():
        return {"success": False, "error": "Caminho de arquivo não fornecido."}
    path = Path(str(file_path).strip())
    if not path.exists() or not path.is_file():
        return {"success": False, "error": f"Arquivo '{file_path}' não encontrado."}
    if path.suffix.lower() not in PREVIEW_EXTENSIONS:
        return {"success": False, "error": "Extensão não permitida para abertura externa."}

    resolved = path.resolve()
    try:
        if sys.platform == "win32" and hasattr(os, "startfile"):
            os.startfile(str(resolved))  # type: ignore[attr-defined]
            return {"success": True, "path": str(resolved)}
        if sys.platform == "darwin" and shutil.which("open"):
            subprocess.Popen(["open", str(resolved)])
            return {"success": True, "path": str(resolved)}
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(resolved)])
            return {"success": True, "path": str(resolved)}
        opened = webbrowser.open(resolved.as_uri())
        return {"success": bool(opened), "path": str(resolved)}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao abrir no visualizador do sistema: {exc}"}


def list_directory_tree(root_path: str, md_only: bool = True, max_depth: int = 8) -> dict:
    """Lista recursivamente diretórios e arquivos suportados para o Explorador lateral."""
    if not root_path or not str(root_path).strip():
        return {"success": False, "error": "Caminho da pasta não fornecido."}

    root = Path(str(root_path).strip())
    if not root.exists():
        return {"success": False, "error": f"Pasta '{root_path}' não encontrada."}
    if not root.is_dir():
        return {"success": False, "error": f"O caminho '{root_path}' não é uma pasta."}

    allowed_exts = MARKDOWN_EXTENSIONS if md_only else (TEXT_EXTENSIONS | PREVIEW_EXTENSIONS)

    def _scan_dir(current: Path, depth: int) -> list[dict]:
        if depth > max_depth:
            return []
        try:
            entries = list(current.iterdir())
        except (PermissionError, OSError):
            return []

        dirs = []
        files = []
        for entry in entries:
            name = entry.name
            try:
                if entry.is_dir():
                    if name in IGNORED_DIRS:
                        continue
                    dirs.append(entry)
                elif entry.is_file():
                    if entry.suffix.lower() in allowed_exts:
                        files.append(entry)
            except (PermissionError, OSError):
                continue

        dirs.sort(key=lambda p: p.name.lower())
        files.sort(key=lambda p: p.name.lower())

        nodes: list[dict] = []
        for d in dirs:
            nodes.append({
                "name": d.name,
                "path": str(d.resolve()),
                "type": "dir",
                "children": _scan_dir(d, depth + 1),
            })
        for f in files:
            nodes.append({
                "name": f.name,
                "path": str(f.resolve()),
                "type": "file",
                "file_type": get_file_type(f.name),
            })
        return nodes

    resolved_root = root.resolve()
    return {
        "success": True,
        "path": str(resolved_root),
        "name": resolved_root.name or str(resolved_root),
        "md_only": bool(md_only),
        "tree": _scan_dir(resolved_root, 0),
    }


# ─────────────────────── Persistência de Temas do Editor (#341 / #352) ───────────────────────

def _get_legacy_themes_dir() -> Path:
    """Retorna o diretório legado de temas (sem criar) para migração transparente."""
    if sys.platform == "win32" and "APPDATA" in os.environ:
        return Path(os.environ["APPDATA"]) / "com.toolbox.desktop" / "markdown_viewer_session" / "themes"
    return Path.home() / ".toolbox" / "markdown_viewer_session" / "themes"


def get_themes_dir() -> Path:
    """Retorna o diretório central compartilhado de temas do editor (editor_themes)."""
    if sys.platform == "win32" and "APPDATA" in os.environ:
        themes_dir = Path(os.environ["APPDATA"]) / "com.toolbox.desktop" / "editor_themes"
    else:
        themes_dir = Path.home() / ".toolbox" / "editor_themes"
    themes_dir.mkdir(parents=True, exist_ok=True)
    return themes_dir


def _migrate_legacy_themes(themes_dir: Path) -> None:
    """Copia temas *.json legados para editor_themes sem apagar originais nem sobrescrever existentes."""
    try:
        legacy_dir = _get_legacy_themes_dir()
        if not legacy_dir.exists() or not legacy_dir.is_dir():
            return
        if legacy_dir.resolve() == themes_dir.resolve():
            return
        for src in sorted(legacy_dir.glob("*.json"), key=lambda p: p.name.lower()):
            try:
                dest = themes_dir / src.name
                if dest.exists():
                    continue
                shutil.copy2(src, dest)
            except Exception:
                continue
    except Exception:
        return


def _sanitize_theme_id(raw_id: Any, fallback_name: str = "tema") -> str:
    """Sanitiza o identificador do tema impedindo path traversal."""
    candidate = str(raw_id or "").strip() or str(fallback_name or "tema").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", candidate).strip("_-")
    if not cleaned:
        cleaned = "tema"
    return cleaned[:80]


def save_editor_theme(theme_data: dict) -> dict:
    """Salva uma cópia persistente de um tema do editor em get_session_dir()/themes/<id>.json."""
    import json

    if not isinstance(theme_data, dict):
        return {"success": False, "error": "Dados do tema inválidos."}

    colors = theme_data.get("colors")
    if not isinstance(colors, dict) or not colors:
        return {"success": False, "error": "Tema sem mapa de cores válido."}

    name = str(theme_data.get("name") or "Tema Importado").strip()[:60] or "Tema Importado"
    base = "light" if theme_data.get("base") == "light" else "dark"
    source = "vscode" if theme_data.get("source") == "vscode" else "toolbox"
    theme_id = _sanitize_theme_id(theme_data.get("id"), name.lower())

    clean_colors = {
        str(k): str(v).strip()
        for k, v in colors.items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }
    if not clean_colors:
        return {"success": False, "error": "Nenhuma cor válida encontrada no tema."}

    entry = {
        "id": theme_id,
        "name": name,
        "base": base,
        "source": source,
        "colors": clean_colors,
        "recognizedCount": int(theme_data.get("recognizedCount") or len(clean_colors)),
    }

    try:
        themes_dir = get_themes_dir().resolve()
        target = (themes_dir / f"{theme_id}.json").resolve()
        if target.parent != themes_dir:
            return {"success": False, "error": "Identificador de tema inválido."}

        tmp_target = (themes_dir / f"{theme_id}.json.tmp").resolve()
        tmp_target.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_target.replace(target)
        return {"success": True, "theme": entry, "path": str(target)}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar tema: {str(exc)}"}


def list_editor_themes() -> dict:
    """Lista todos os temas JSON válidos salvos no diretório compartilhado editor_themes."""
    import json

    try:
        themes_dir = get_themes_dir()
        _migrate_legacy_themes(themes_dir)
        themes: list[dict] = []
        for f in sorted(themes_dir.glob("*.json"), key=lambda p: p.name.lower()):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("colors"), dict):
                    continue
                theme_id = _sanitize_theme_id(data.get("id") or f.stem)
                themes.append({
                    "id": theme_id,
                    "name": str(data.get("name") or f.stem).strip()[:60] or f.stem,
                    "base": "light" if data.get("base") == "light" else "dark",
                    "source": "vscode" if data.get("source") == "vscode" else "toolbox",
                    "colors": data["colors"],
                    "recognizedCount": int(data.get("recognizedCount") or len(data["colors"])),
                })
            except Exception:
                continue
        themes.sort(key=lambda t: t["name"].lower())
        return {"success": True, "themes": themes}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao listar temas: {str(exc)}", "themes": []}


def delete_editor_theme(theme_id: str) -> dict:
    """Remove um tema salvo em get_session_dir()/themes/ de forma segura."""
    if not theme_id or not str(theme_id).strip():
        return {"success": False, "error": "Identificador de tema vazio."}

    raw = str(theme_id).strip()
    if "/" in raw or "\\" in raw or ".." in raw:
        return {"success": False, "error": "Identificador de tema inválido."}

    safe_id = _sanitize_theme_id(raw)
    try:
        themes_dir = get_themes_dir().resolve()
        target = (themes_dir / f"{safe_id}.json").resolve()
        if target.parent != themes_dir:
            return {"success": False, "error": "Identificador de tema inválido."}
        if target.exists():
            target.unlink()
            return {"success": True, "deleted": True, "id": safe_id}
        return {"success": True, "deleted": False, "id": safe_id}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao remover tema: {str(exc)}"}


_INVALID_WINDOWS_NAME_RE = re.compile(r'[<>:"|?*\x00-\x1f]')


def _resolve_within_root(target_path: str, root_path: str) -> tuple[Optional[Path], Optional[Path], Optional[str]]:
    """Valida que target_path reside dentro de root_path (prevenindo path traversal)."""
    if not root_path or not str(root_path).strip():
        return None, None, "Pasta raiz não informada."
    if not target_path or not str(target_path).strip():
        return None, None, "Caminho alvo não informado."
    try:
        root = Path(root_path).resolve()
        target = Path(target_path).resolve()
    except Exception as exc:
        return None, None, f"Caminho inválido: {exc}"
    if not root.exists() or not root.is_dir():
        return None, None, "Pasta raiz inválida ou inexistente."
    try:
        target.relative_to(root)
    except ValueError:
        return None, None, "Operação bloqueada: o caminho está fora da pasta aberta no Explorador."
    return root, target, None


def _validate_entry_name(new_name: str) -> Optional[str]:
    """Valida nome de arquivo/pasta para renomeação segura."""
    raw = str(new_name or "").strip()
    if not raw:
        return "O novo nome não pode estar vazio."
    if raw in (".", "..") or "/" in raw or "\\" in raw or ".." in raw:
        return "Nome inválido: não use '/', '\\' ou '..'."
    if _INVALID_WINDOWS_NAME_RE.search(raw):
        return 'Nome inválido: não use os caracteres < > : " | ? *.'
    if raw.endswith(".") or raw.endswith(" "):
        return "Nome inválido: não termine com ponto ou espaço."
    return None


def delete_path(target_path: str, root_path: str) -> dict:
    """Remove um arquivo ou diretório confinado dentro de root_path."""
    root, target, err = _resolve_within_root(target_path, root_path)
    if err or root is None or target is None:
        return {"success": False, "error": err or "Caminho inválido."}
    if target == root:
        return {"success": False, "error": "Não é permitido apagar a própria pasta raiz aberta no Explorador."}
    if not target.exists():
        return {"success": False, "error": f"Item não encontrado: {target.name}"}

    is_dir = target.is_dir()
    try:
        if is_dir:
            shutil.rmtree(target)
        else:
            target.unlink()
        return {
            "success": True,
            "path": str(target),
            "name": target.name,
            "is_dir": is_dir,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao apagar '{target.name}': {exc}"}


def rename_path(target_path: str, new_name: str, root_path: str) -> dict:
    """Renomeia um arquivo ou diretório dentro de root_path."""
    root, target, err = _resolve_within_root(target_path, root_path)
    if err or root is None or target is None:
        return {"success": False, "error": err or "Caminho inválido."}
    if target == root:
        return {"success": False, "error": "Não é permitido renomear a própria pasta raiz aberta no Explorador."}
    if not target.exists():
        return {"success": False, "error": f"Item não encontrado: {target.name}"}

    clean_name = str(new_name or "").strip()
    name_err = _validate_entry_name(clean_name)
    if name_err:
        return {"success": False, "error": name_err}

    dest = (target.parent / clean_name).resolve()
    try:
        dest.relative_to(root)
    except ValueError:
        return {"success": False, "error": "Operação bloqueada: destino fora da pasta raiz."}

    if dest == target:
        return {"success": True, "old_path": str(target), "new_path": str(dest), "name": dest.name, "is_dir": target.is_dir(), "unchanged": True}

    if dest.exists() and str(dest).lower() != str(target).lower():
        return {"success": False, "error": f"Já existe um item chamado '{clean_name}' nesta pasta."}

    is_dir = target.is_dir()
    try:
        target.rename(dest)
        return {
            "success": True,
            "old_path": str(target),
            "new_path": str(dest),
            "name": dest.name,
            "is_dir": is_dir,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao renomear '{target.name}': {exc}"}


def move_path(source_path: str, dest_dir: str, root_path: str) -> dict:
    """Move um arquivo ou diretório para outra pasta dentro de root_path."""
    root, source, err = _resolve_within_root(source_path, root_path)
    if err or root is None or source is None:
        return {"success": False, "error": err or "Caminho de origem inválido."}
    if source == root:
        return {"success": False, "error": "Não é permitido mover a própria pasta raiz."}
    if not source.exists():
        return {"success": False, "error": f"Item não encontrado: {source.name}"}

    _, target_dir, d_err = _resolve_within_root(dest_dir, root_path)
    if d_err or target_dir is None:
        return {"success": False, "error": d_err or "Pasta de destino inválida."}
    if not target_dir.exists() or not target_dir.is_dir():
        return {"success": False, "error": "A pasta de destino não existe ou não é um diretório."}

    is_dir = source.is_dir()
    if is_dir:
        if target_dir == source:
            return {"success": False, "error": "Não é possível mover uma pasta para dentro de si mesma."}
        try:
            target_dir.relative_to(source)
            return {"success": False, "error": "Não é possível mover uma pasta para um de seus subdiretórios."}
        except ValueError:
            pass

    dest = (target_dir / source.name).resolve()
    if dest == source:
        return {"success": True, "old_path": str(source), "new_path": str(dest), "name": source.name, "is_dir": is_dir, "unchanged": True}
    if dest.exists():
        return {"success": False, "error": f"Já existe '{source.name}' na pasta de destino."}

    try:
        shutil.move(str(source), str(dest))
        return {
            "success": True,
            "old_path": str(source),
            "new_path": str(dest),
            "name": dest.name,
            "is_dir": is_dir,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao mover '{source.name}': {exc}"}


def _validate_relative_entry_path(raw_path: str) -> tuple[Optional[list[str]], Optional[str]]:
    """Valida caminho relativo (simples ou aninhado, ex.: 'teste/teste.md') segmento a segmento."""
    raw = str(raw_path or "").strip()
    if not raw:
        return None, "O caminho não pode estar vazio."
    if raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        return None, "Caminho inválido: informe um caminho relativo (não absoluto)."

    parts = [p for p in re.split(r"[/\\]+", raw) if p != ""]
    if not parts:
        return None, "O caminho não pode estar vazio."
    if raw.endswith(("/", "\\")):
        # Aceita trailing slash removida, mas valida cada segmento restante normalmente
        pass

    validated: list[str] = []
    for seg in parts:
        err = _validate_entry_name(seg)
        if err:
            return None, err
        validated.append(seg.strip())

    return validated, None


def create_file(parent_dir: str, relative_path: str, root_path: str, initial_content: str = "") -> dict:
    """Cria um arquivo (incluindo pastas intermediárias) confinado dentro de root_path."""
    root, parent, err = _resolve_within_root(parent_dir, root_path)
    if err or root is None or parent is None:
        return {"success": False, "error": err or "Pasta pai inválida."}
    if not parent.exists() or not parent.is_dir():
        return {"success": False, "error": "A pasta selecionada não existe ou não é um diretório."}

    segments, seg_err = _validate_relative_entry_path(relative_path)
    if seg_err or not segments:
        return {"success": False, "error": seg_err or "Caminho inválido."}

    candidate = parent.joinpath(*segments)
    try:
        dest = candidate.resolve()
        dest.relative_to(root)
    except ValueError:
        return {"success": False, "error": "Operação bloqueada: o caminho está fora da pasta aberta no Explorador."}
    except Exception as exc:
        return {"success": False, "error": f"Caminho inválido: {exc}"}

    if dest.exists():
        return {"success": False, "error": f"Já existe um item em '{'/'.join(segments)}'."}

    created_dirs: list[str] = []
    cur = parent
    for seg in segments[:-1]:
        cur = cur / seg
        if not cur.exists():
            created_dirs.append(str(cur.resolve()))

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(initial_content or "", encoding="utf-8")
        return {
            "success": True,
            "path": str(dest),
            "name": dest.name,
            "parent_dir": str(dest.parent),
            "created_dirs": created_dirs,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao criar arquivo '{dest.name}': {exc}"}


def create_directory(parent_dir: str, relative_path: str, root_path: str) -> dict:
    """Cria uma pasta (ou hierarquia aninhada, ex.: 'a/b/c') confinada dentro de root_path."""
    root, parent, err = _resolve_within_root(parent_dir, root_path)
    if err or root is None or parent is None:
        return {"success": False, "error": err or "Pasta pai inválida."}
    if not parent.exists() or not parent.is_dir():
        return {"success": False, "error": "A pasta selecionada não existe ou não é um diretório."}

    segments, seg_err = _validate_relative_entry_path(relative_path)
    if seg_err or not segments:
        return {"success": False, "error": seg_err or "Caminho inválido."}

    candidate = parent.joinpath(*segments)
    try:
        dest = candidate.resolve()
        dest.relative_to(root)
    except ValueError:
        return {"success": False, "error": "Operação bloqueada: o caminho está fora da pasta aberta no Explorador."}
    except Exception as exc:
        return {"success": False, "error": f"Caminho inválido: {exc}"}

    if dest.exists():
        return {"success": False, "error": f"Já existe um item em '{'/'.join(segments)}'."}

    created_dirs: list[str] = []
    cur = parent
    for seg in segments:
        cur = cur / seg
        if not cur.exists():
            created_dirs.append(str(cur.resolve()))

    try:
        dest.mkdir(parents=True, exist_ok=True)
        return {
            "success": True,
            "path": str(dest),
            "name": dest.name,
            "parent_dir": str(dest.parent),
            "created_dirs": created_dirs,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao criar pasta '{dest.name}': {exc}"}


def read_clipboard_text() -> dict:
    """Lê texto da área de transferência do sistema como fallback nativo confiável."""
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=creationflags,
            )
            if proc.returncode == 0:
                return {"success": True, "text": proc.stdout or ""}
        except Exception as exc:
            return {"success": False, "error": f"Falha ao ler clipboard (Windows): {exc}", "text": ""}
    else:
        for cmd in (["wl-paste", "-n"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]):
            if shutil.which(cmd[0]):
                try:
                    proc = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=5,
                    )
                    if proc.returncode == 0:
                        return {"success": True, "text": proc.stdout or ""}
                except Exception:
                    continue
    return {"success": False, "error": "Nenhum leitor nativo de área de transferência disponível.", "text": ""}


LOG_RETENTION_DAYS = 7
LOG_PREFIX = "markdown-viewer"
_VALID_LOG_LEVELS = {"TRACE", "DEBUG", "INFO", "WARN", "ERROR"}
_LOG_FILENAME_RE = re.compile(rf"^{re.escape(LOG_PREFIX)}-(\d{{2}})-(\d{{2}})-(\d{{4}})\.log$")
_LOG_LOCK = threading.Lock()
_LAST_LOG_CLEANUP_DATE: Optional[date] = None


def get_logs_dir() -> Path:
    """Resolve o diretório central de logs do Toolbox usando shared.db_utils.get_central_logs_dir()."""
    try:
        from shared.db_utils import get_central_logs_dir  # type: ignore
        return Path(get_central_logs_dir())
    except Exception:
        pass
    try:
        from plugins.shared.db_utils import get_central_logs_dir  # type: ignore
        return Path(get_central_logs_dir())
    except Exception:
        pass
    if sys.platform == "win32" and "APPDATA" in os.environ:
        base_dir = Path(os.environ["APPDATA"]) / "com.toolbox.desktop" / "logs"
    else:
        base_dir = Path.home() / ".toolbox" / "logs"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def get_log_filename(target_date: date) -> str:
    """Retorna o nome do arquivo diário no padrão markdown-viewer-DD-MM-YYYY.log."""
    return f"{LOG_PREFIX}-{target_date.strftime('%d-%m-%Y')}.log"


def parse_log_date(filename: str) -> Optional[date]:
    """Extrai a data de arquivos markdown-viewer-DD-MM-YYYY.log (retorna None para qualquer outro nome)."""
    match = _LOG_FILENAME_RE.match(str(filename or ""))
    if not match:
        return None
    day, month, year = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def cleanup_old_logs(logs_dir: Path, reference_date: date, retention_days: int = LOG_RETENTION_DAYS) -> int:
    """Remove apenas arquivos markdown-viewer-DD-MM-YYYY.log com idade >= retention_days."""
    if not logs_dir or not logs_dir.exists():
        return 0
    cutoff = reference_date - timedelta(days=max(1, int(retention_days)))
    removed = 0
    try:
        for entry in logs_dir.iterdir():
            if not entry.is_file():
                continue
            file_date = parse_log_date(entry.name)
            if file_date is None:
                continue
            if file_date <= cutoff:
                try:
                    entry.unlink()
                    removed += 1
                except Exception:
                    continue
    except Exception:
        return removed
    return removed


def _normalize_log_level(level: str) -> str:
    upper = str(level or "INFO").strip().upper()
    if upper == "WARNING":
        return "WARN"
    if upper in _VALID_LOG_LEVELS:
        return upper
    return "INFO"


def _sanitize_log_field(value: str, fallback: str = "") -> str:
    text = str(value if value is not None else fallback).replace("\r\n", " ").replace("\r", " ").replace("\n", " | ").strip()
    return text or fallback


def write_log_line(
    level: str,
    target: str,
    message: str,
    logs_dir: Optional[Path] = None,
    now: Optional[datetime] = None,
) -> dict:
    """Grava linha estruturada no arquivo diário com lock, flush imediato e rotação/expurgo por data."""
    global _LAST_LOG_CLEANUP_DATE

    ts = now or datetime.now()
    current_date = ts.date()
    norm_level = _normalize_log_level(level)
    norm_target = _sanitize_log_field(target, fallback=LOG_PREFIX)[:80]
    norm_msg = _sanitize_log_field(message, fallback="")
    timestamp_str = ts.strftime("%Y-%m-%d %H:%M:%S.") + f"{ts.microsecond // 1000:03d}"
    line = f"[{timestamp_str}] [{norm_level}] [{norm_target}] {norm_msg}\n"

    try:
        target_dir = Path(logs_dir) if logs_dir is not None else get_logs_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        log_file = target_dir / get_log_filename(current_date)

        with _LOG_LOCK:
            if _LAST_LOG_CLEANUP_DATE != current_date or logs_dir is not None:
                cleanup_old_logs(target_dir, current_date, LOG_RETENTION_DAYS)
                if logs_dir is None:
                    _LAST_LOG_CLEANUP_DATE = current_date
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()

        return {"success": True, "path": str(log_file), "line": line.rstrip("\n")}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao gravar log: {exc}"}


def init_plugin_logger(version: str = "", logs_dir: Optional[Path] = None) -> dict:
    """Inicializa o logger do plugin executando limpeza de logs antigos e gravando startup."""
    label = f"v{version}" if version else "versão não informada"
    return write_log_line("INFO", f"{LOG_PREFIX}.startup", f"Plugin inicializado ({label}).", logs_dir=logs_dir)


# ─────────────────── Imagens no Editor & Preview (#402) ───────────────────

MAX_PREVIEW_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


def _sanitize_image_filename(filename: str) -> str:
    """Sanitiza nome de arquivo de imagem para cópia segura em ./assets/."""
    raw_name = Path(str(filename or "")).name
    stem = Path(raw_name).stem
    ext = Path(raw_name).suffix.lower()
    safe_stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .")
    safe_stem = re.sub(r"\s+", "-", safe_stem)
    if not safe_stem:
        safe_stem = "imagem"
    return f"{safe_stem}{ext}"


def _encode_markdown_path(posix_path: str) -> str:
    """Percent-codifica cada segmento de caminho relativo POSIX para uso seguro em `![alt](path)`."""
    return "/".join(quote(seg, safe="-_.~") for seg in posix_path.split("/"))


def prepare_image_for_markdown(image_path: str, md_path: str = "") -> dict:
    """Prepara imagem selecionada para inserção Markdown.

    - Se a imagem já estiver dentro da pasta do `.md`, retorna caminho relativo POSIX.
    - Se estiver fora, copia para `./assets/` ao lado do `.md` resolvendo colisões.
    """
    raw_img = str(image_path or "").strip()
    if not raw_img:
        return {"success": False, "error": "Caminho de imagem não informado."}

    src = Path(raw_img).expanduser()
    if not src.is_file():
        return {"success": False, "error": f"Imagem não encontrada: {raw_img}"}

    ext = src.suffix.lower()
    if ext not in IMAGE_EXTENSIONS:
        return {
            "success": False,
            "error": f"Extensão de imagem não permitida: {ext or '(sem extensão)'}.",
        }

    alt_text = src.stem.replace("-", " ").replace("_", " ").strip() or "imagem"
    raw_md = str(md_path or "").strip()
    if not raw_md:
        return {
            "success": False,
            "requires_save": True,
            "error": "Salve o arquivo Markdown antes de inserir uma imagem local com caminho relativo.",
        }

    md_file = Path(raw_md).expanduser().resolve()
    md_dir = md_file.parent
    src_resolved = src.resolve()

    # Caso 1: imagem já dentro da pasta (ou subpasta) do .md -> relativo direto POSIX codificado
    try:
        rel = src_resolved.relative_to(md_dir)
        return {
            "success": True,
            "markdown_path": _encode_markdown_path(rel.as_posix()),
            "alt_text": alt_text,
            "copied": False,
            "file_path": str(src_resolved),
        }
    except ValueError:
        pass

    # Caso 2: imagem externa -> copia segura para ./assets/ com tratamento de colisão
    assets_dir = md_dir / "assets"
    try:
        assets_dir.mkdir(parents=True, exist_ok=True)
        safe_name = _sanitize_image_filename(src_resolved.name)
        safe_stem = Path(safe_name).stem
        safe_ext = Path(safe_name).suffix.lower()
        dest = assets_dir / safe_name
        counter = 2
        while dest.exists():
            # Evita duplicar se for exatamente o mesmo arquivo
            try:
                if dest.stat().st_size == src_resolved.stat().st_size and dest.read_bytes() == src_resolved.read_bytes():
                    break
            except OSError:
                pass
            dest = assets_dir / f"{safe_stem}-{counter}{safe_ext}"
            counter += 1

        if not dest.exists():
            shutil.copy2(str(src_resolved), str(dest))

        rel_dest = dest.relative_to(md_dir)
        return {
            "success": True,
            "markdown_path": _encode_markdown_path(rel_dest.as_posix()),
            "alt_text": alt_text,
            "copied": True,
            "file_path": str(dest),
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao copiar imagem para ./assets/: {exc}"}


def resolve_preview_image(md_path: str, src: str) -> dict:
    """Resolve `<img src>` relativo/local do preview Markdown para data: URI segura (<= 10 MB)."""
    raw_src = str(src or "").strip()
    if not raw_src:
        return {"success": False, "error": "URL de imagem vazia."}

    lower = raw_src.lower()
    if lower.startswith(("http://", "https://", "data:image/")):
        return {"success": True, "passthrough": True, "data_url": raw_src}

    # Decodifica URL-encoding e ignora query/fragment em caminhos locais
    from urllib.parse import unquote, urlparse

    if lower.startswith("file://"):
        parsed = urlparse(raw_src)
        local_part = unquote(parsed.path or "")
        # Windows: /C:/pasta/img.png -> C:/pasta/img.png
        if len(local_part) >= 3 and local_part[0] == "/" and local_part[2] == ":":
            local_part = local_part[1:]
        candidate = Path(local_part)
    else:
        clean_src = unquote(raw_src.split("#", 1)[0].split("?", 1)[0])
        cand = Path(clean_src)
        if cand.is_absolute():
            candidate = cand
        elif md_path:
            candidate = Path(md_path).expanduser().resolve().parent / clean_src
        else:
            return {"success": False, "error": "Salve o arquivo Markdown para resolver imagens relativas."}

    try:
        resolved = candidate.expanduser().resolve()
    except Exception as exc:
        return {"success": False, "error": f"Caminho de imagem inválido: {exc}"}

    if not resolved.is_file():
        return {"success": False, "error": f"Imagem não encontrada: {raw_src}"}

    ext = resolved.suffix.lower()
    if ext not in IMAGE_EXTENSIONS:
        return {"success": False, "error": f"Extensão não permitida: {ext or '(sem extensão)'}"}

    try:
        st = resolved.stat()
        if st.st_size > MAX_PREVIEW_IMAGE_BYTES:
            mb = st.st_size / (1024 * 1024)
            return {
                "success": False,
                "error": f"Imagem excede o limite de 10 MB para pré-visualização ({mb:.1f} MB).",
            }
        mime = IMAGE_MIME_TYPES.get(ext, "application/octet-stream")
        b64 = base64.b64encode(resolved.read_bytes()).decode("ascii")
        return {
            "success": True,
            "passthrough": False,
            "data_url": f"data:{mime};base64,{b64}",
            "mime_type": mime,
            "size_bytes": int(st.st_size),
            "mtime": float(st.st_mtime),
            "path": str(resolved),
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler imagem: {exc}"}



