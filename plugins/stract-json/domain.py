"""Domínio do plugin stract-json — Editor/Visualizador de JSON & Logs Kibana (100% stdlib)."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, List, Optional

SCAN_SEARCH_ICON_PATH = Path(__file__).resolve().parent / "ui" / "assets" / "scan-search.ico"

IGNORED_DIRS = {".git", "node_modules", "__pycache__", "dist", ".venv", "venv"}
JSON_EXTENSIONS = {".json", ".ndjson", ".jsonl"}
EDITABLE_JSON_EXTENSIONS = {".json"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".svg"}
PDF_EXTENSIONS = {".pdf"}
SPREADSHEET_EXTENSIONS = {".csv", ".xls", ".xlsx"}
DOCUMENT_EXTENSIONS = {".docx", ".doc"}
OFFICE_EXTENSIONS = SPREADSHEET_EXTENSIONS | DOCUMENT_EXTENSIONS
PREVIEW_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS | OFFICE_EXTENSIONS
READ_ONLY_MEDIA_TYPES = {"image", "pdf", "spreadsheet", "document"}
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
    "docHtml",
    "safeHtml",
    "content",
    "savedContent",
    "text",
    "rows",
    "workbook",
    "data",
}
_OFFICE_DOMAIN_CACHE: dict[str, Any] = {"key": None, "module": None}

TEXT_EXTENSIONS = JSON_EXTENSIONS | {
    ".log", ".txt", ".yaml", ".yml", ".xml", ".md", ".csv", ".ini", ".cfg", ".toml",
    ".sql", ".py", ".js", ".ts", ".java", ".css", ".html", ".sh", ".ps1",
}
_INVALID_WINDOWS_NAME_RE = re.compile(r'[<>:"|?*\x00-\x1f]')

LOG_RETENTION_DAYS = 7
LOG_PREFIX = "stract-json"
_VALID_LOG_LEVELS = {"TRACE", "DEBUG", "INFO", "WARN", "ERROR"}
_LOG_FILENAME_RE = re.compile(rf"^{re.escape(LOG_PREFIX)}-(\d{{2}})-(\d{{2}})-(\d{{4}})\.log$")
_LOG_LOCK = threading.Lock()
_LAST_LOG_CLEANUP_DATE: Optional[date] = None


# ─────────────────────── Extração JSON (Retrocompatível) ───────────────────────

def extract_field(data: Any, field: str) -> List[str]:
    results = []
    if isinstance(data, dict):
        for k, v in data.items():
            if k == field:
                results.append(json.dumps(v, ensure_ascii=False, indent=2) if isinstance(v, (dict, list)) else str(v))
            if isinstance(v, (dict, list)):
                results.extend(extract_field(v, field))
    elif isinstance(data, list):
        for item in data:
            results.extend(extract_field(item, field))
    return results


def extract_json_from_text(raw_text: str, target_field: str = "") -> dict:
    raw = (raw_text or "").strip()
    if not raw:
        return {"success": False, "message": "Texto vazio.", "items": [], "count": 0}

    extracted_jsons = []
    # 1. Tenta parse completo direto
    try:
        parsed = json.loads(raw)
        extracted_jsons.append(parsed)
    except Exception:
        # 2. Busca e decodifica blocos JSON {...} e [...] com suporte a aninhamento
        decoder = json.JSONDecoder()
        pos = 0
        while pos < len(raw):
            m = re.search(r"[\{\[]", raw[pos:])
            if not m:
                break
            start = pos + m.start()
            try:
                obj, end_idx = decoder.raw_decode(raw[start:])
                extracted_jsons.append(obj)
                pos = start + end_idx
            except Exception:
                pos = start + 1

    if not extracted_jsons:
        return {"success": False, "message": "Nenhum JSON válido detectado no texto.", "items": [], "count": 0}

    results = []
    target = (target_field or "").strip()
    if target:
        for item in extracted_jsons:
            fields = extract_field(item, target)
            results.extend(fields)
    else:
        for item in extracted_jsons:
            results.append(json.dumps(item, indent=2, ensure_ascii=False))

    return {
        "success": True,
        "count": len(results),
        "items": results,
    }


# ─────────────────────── Validação & Formatação JSON ───────────────────────

def _build_error_snippet(raw_text: str, lineno: int, colno: int) -> str:
    lines = raw_text.splitlines()
    if not lines or lineno < 1 or lineno > len(lines):
        return ""
    line_text = lines[lineno - 1]
    start_col = max(0, colno - 41)
    end_col = min(len(line_text), start_col + 100)
    excerpt = line_text[start_col:end_col]
    caret_pos = max(0, (colno - 1) - start_col)
    prefix = f"{lineno} | "
    return f"{prefix}{excerpt}\n{' ' * (len(prefix) + caret_pos)}^"


def validate_json(raw_text: str) -> dict:
    """Valida JSON retornando diagnóstico preciso (linha, coluna, pos e trecho)."""
    raw = raw_text if raw_text is not None else ""
    if not raw.strip():
        return {"valid": False, "empty": True, "error": "Conteúdo vazio.", "line": 1, "column": 1, "pos": 0, "snippet": ""}
    try:
        json.loads(raw)
        return {"valid": True, "empty": False, "error": "", "line": 0, "column": 0, "pos": -1, "snippet": ""}
    except json.JSONDecodeError as exc:
        snippet = _build_error_snippet(raw, exc.lineno, exc.colno)
        return {
            "valid": False,
            "empty": False,
            "error": exc.msg,
            "line": exc.lineno,
            "column": exc.colno,
            "pos": exc.pos,
            "snippet": snippet,
        }


def format_json(raw_text: str, indent: int = 2) -> dict:
    """Formata/indenta JSON preservando acentos (ensure_ascii=False)."""
    safe_indent = 4 if int(indent or 2) == 4 else 2
    try:
        parsed = json.loads(raw_text or "")
        formatted = json.dumps(parsed, indent=safe_indent, ensure_ascii=False)
        return {"success": True, "text": formatted, "indent": safe_indent}
    except json.JSONDecodeError as exc:
        return {
            "success": False,
            "error": f"JSON inválido na linha {exc.lineno}, coluna {exc.colno}: {exc.msg}",
            "line": exc.lineno,
            "column": exc.colno,
            "pos": exc.pos,
            "snippet": _build_error_snippet(raw_text or "", exc.lineno, exc.colno),
        }


def minify_json(raw_text: str) -> dict:
    """Minifica JSON preservando acentos (ensure_ascii=False)."""
    try:
        parsed = json.loads(raw_text or "")
        minified = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
        return {"success": True, "text": minified}
    except json.JSONDecodeError as exc:
        return {
            "success": False,
            "error": f"JSON inválido na linha {exc.lineno}, coluna {exc.colno}: {exc.msg}",
            "line": exc.lineno,
            "column": exc.colno,
            "pos": exc.pos,
            "snippet": _build_error_snippet(raw_text or "", exc.lineno, exc.colno),
        }


# ─────────────────────── Ícone Taskbar Windows ───────────────────────

def set_window_taskbar_icon(icon_path: Optional[Path] = None, hwnd: Optional[int] = None) -> bool:
    """Atualiza o ícone da janela e da barra de tarefas no Windows (delega para shared.web_utils)."""
    try:
        from shared.web_utils import set_window_taskbar_icon as _set_icon
    except ImportError:
        from plugins.shared.web_utils import set_window_taskbar_icon as _set_icon
    return _set_icon(icon_path=icon_path or SCAN_SEARCH_ICON_PATH, hwnd=hwnd)


# ─────────────────────── Arquivos & Explorador Seguro ───────────────────────

def get_file_type(file_path: str) -> str:
    """Classifica o tipo lógico do arquivo para abertura, bloqueio read-only e ícones."""
    ext = Path(str(file_path or "")).suffix.lower()
    if ext in EDITABLE_JSON_EXTENSIONS:
        return "json"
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
    """Indica se o arquivo pertence aos formatos de pré-visualização (imagem, PDF ou Office)."""
    return Path(str(file_path or "")).suffix.lower() in PREVIEW_EXTENSIONS


def is_editable_json_path(file_path: str) -> bool:
    """Apenas arquivos .json (ou sem caminho ainda) permitem edição e salvamento."""
    raw = str(file_path or "").strip()
    if not raw:
        return True
    return Path(raw).suffix.lower() in EDITABLE_JSON_EXTENSIONS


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

    spec = importlib.util.spec_from_file_location("stract_office_viewer_runtime_domain", domain_file)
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
        return {"available": False, "path": "", "assets": {"xlsx": "", "mammoth": ""}}

    vendor_dir = office_dir / "ui" / "vendor"
    assets: dict[str, str] = {}
    for key, filename in OFFICE_VENDOR_ASSETS.items():
        asset_path = vendor_dir / filename
        assets[key] = str(asset_path.resolve()) if asset_path.is_file() else ""

    return {"available": True, "path": str(office_dir), "assets": assets}


def get_office_viewer_asset(asset_name: str) -> dict:
    """Carrega asset JS permitido (xlsx ou mammoth) do office-viewer em runtime (sem cópia no .zip)."""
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
        return {
            "success": True,
            "asset": key,
            "filename": filename,
            "path": str(target),
            "content": target.read_text(encoding="utf-8"),
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler asset '{filename}': {exc}"}


def read_preview_file(file_path: str, encoding: str = "auto") -> dict:
    """Lê imagem, PDF ou arquivo Office em modo somente leitura."""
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
            b64 = base64.b64encode(resolved.read_bytes()).decode("ascii")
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
            b64 = base64.b64encode(resolved.read_bytes()).decode("ascii")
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
    """Abre arquivo local de pré-visualização no visualizador padrão do sistema."""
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


def read_text_file(file_path: str) -> dict:
    """Lê um arquivo de texto/JSON/log local em UTF-8."""
    if not file_path:
        return {"success": False, "error": "Caminho de arquivo não fornecido."}
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return {"success": False, "error": f"Arquivo '{file_path}' não encontrado."}
    try:
        resolved = path.resolve()
        content = resolved.read_text(encoding="utf-8", errors="replace")
        stat = resolved.stat()
        return {
            "success": True,
            "path": str(resolved),
            "filename": resolved.name,
            "content": content,
            "mtime": stat.st_mtime,
            "size": stat.st_size,
            "fileType": get_file_type(str(resolved)),
            "readOnly": not is_editable_json_path(str(resolved)),
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler arquivo: {exc}"}


def save_text_file(file_path: str, content: str, read_only: bool = False) -> dict:
    """Salva texto/JSON em arquivo local em UTF-8 (bloqueando arquivos somente leitura/não-.json)."""
    if not file_path:
        return {"success": False, "error": "Caminho de arquivo não fornecido."}
    path = Path(file_path)
    ext = path.suffix.lower()
    if read_only or ext in PREVIEW_EXTENSIONS or (path.exists() and ext not in EDITABLE_JSON_EXTENSIONS):
        return {
            "success": False,
            "readOnly": True,
            "error": f"Arquivo '{path.name}' está em modo somente leitura. Apenas arquivos .json podem ser salvos.",
        }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if content is not None else "", encoding="utf-8")
        stat = path.stat()
        return {
            "success": True,
            "path": str(path.resolve()),
            "filename": path.name,
            "mtime": stat.st_mtime,
            "size": stat.st_size,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar arquivo: {exc}"}


def get_file_info(file_path: str) -> dict:
    """Retorna metadados de modificação para detecção de alteração externa."""
    if not file_path:
        return {"success": False, "error": "Caminho não fornecido."}
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return {"success": False, "exists": False}
    try:
        stat = path.stat()
        return {"success": True, "exists": True, "mtime": stat.st_mtime, "size": stat.st_size}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def list_directory_tree(root_path: str, json_only: bool = False, max_depth: int = 8) -> dict:
    """Lista recursivamente pastas e arquivos suportados para o Explorador lateral."""
    if not root_path or not str(root_path).strip():
        return {"success": False, "error": "Caminho da pasta não fornecido."}
    root = Path(str(root_path).strip())
    if not root.exists():
        return {"success": False, "error": f"Pasta '{root_path}' não encontrada."}
    if not root.is_dir():
        return {"success": False, "error": f"O caminho '{root_path}' não é uma pasta."}

    allowed_exts = JSON_EXTENSIONS if json_only else (TEXT_EXTENSIONS | PREVIEW_EXTENSIONS)

    def _scan(current: Path, depth: int) -> list[dict]:
        if depth > max_depth:
            return []
        try:
            entries = list(current.iterdir())
        except (PermissionError, OSError):
            return []
        dirs, files = [], []
        for entry in entries:
            try:
                if entry.is_dir():
                    if entry.name in IGNORED_DIRS:
                        continue
                    dirs.append(entry)
                elif entry.is_file() and entry.suffix.lower() in allowed_exts:
                    files.append(entry)
            except (PermissionError, OSError):
                continue
        dirs.sort(key=lambda p: p.name.lower())
        files.sort(key=lambda p: p.name.lower())
        nodes: list[dict] = []
        for d in dirs:
            nodes.append({"name": d.name, "path": str(d.resolve()), "type": "dir", "children": _scan(d, depth + 1)})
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
        "json_only": bool(json_only),
        "tree": _scan(resolved_root, 0),
    }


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
    """Valida um único segmento de nome de arquivo/pasta."""
    raw = str(new_name or "").strip()
    if not raw:
        return "O nome não pode estar vazio."
    if raw in (".", "..") or "/" in raw or "\\" in raw or ".." in raw:
        return "Nome inválido: não use '/', '\\' ou '..'."
    if _INVALID_WINDOWS_NAME_RE.search(raw):
        return 'Nome inválido: não use os caracteres < > : " | ? *.'
    if raw.endswith(".") or raw.endswith(" "):
        return "Nome inválido: não termine com ponto ou espaço."
    return None


def _validate_relative_entry_path(raw_path: str) -> tuple[Optional[list[str]], Optional[str]]:
    """Valida caminho relativo (simples ou aninhado, ex.: 'logs/erro.json')."""
    raw = str(raw_path or "").strip()
    if not raw:
        return None, "O caminho não pode estar vazio."
    if raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        return None, "Caminho inválido: informe um caminho relativo (não absoluto)."
    parts = [p for p in re.split(r"[/\\]+", raw) if p != ""]
    if not parts:
        return None, "O caminho não pode estar vazio."
    validated: list[str] = []
    for seg in parts:
        err = _validate_entry_name(seg)
        if err:
            return None, err
        validated.append(seg.strip())
    return validated, None


def create_file(parent_dir: str, relative_path: str, root_path: str, initial_content: str = "") -> dict:
    """Cria um arquivo (e pastas intermediárias) confinado dentro de root_path."""
    root, parent, err = _resolve_within_root(parent_dir, root_path)
    if err or root is None or parent is None:
        return {"success": False, "error": err or "Pasta pai inválida."}
    if not parent.exists() or not parent.is_dir():
        return {"success": False, "error": "A pasta selecionada não existe ou não é um diretório."}

    segments, seg_err = _validate_relative_entry_path(relative_path)
    if seg_err or not segments:
        return {"success": False, "error": seg_err or "Caminho inválido."}

    try:
        dest = parent.joinpath(*segments).resolve()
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
    """Cria uma pasta (ou hierarquia aninhada) confinada dentro de root_path."""
    root, parent, err = _resolve_within_root(parent_dir, root_path)
    if err or root is None or parent is None:
        return {"success": False, "error": err or "Pasta pai inválida."}
    if not parent.exists() or not parent.is_dir():
        return {"success": False, "error": "A pasta selecionada não existe ou não é um diretório."}

    segments, seg_err = _validate_relative_entry_path(relative_path)
    if seg_err or not segments:
        return {"success": False, "error": seg_err or "Caminho inválido."}

    try:
        dest = parent.joinpath(*segments).resolve()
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


def delete_path(target_path: str, root_path: str) -> dict:
    """Remove um arquivo ou pasta confinado dentro de root_path."""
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
        return {"success": True, "path": str(target), "is_dir": is_dir}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao apagar '{target.name}': {exc}"}


def rename_path(target_path: str, new_name: str, root_path: str) -> dict:
    """Renomeia arquivo ou pasta dentro de root_path."""
    root, target, err = _resolve_within_root(target_path, root_path)
    if err or root is None or target is None:
        return {"success": False, "error": err or "Caminho inválido."}
    if target == root:
        return {"success": False, "error": "Não é permitido renomear a própria pasta raiz."}
    if not target.exists():
        return {"success": False, "error": f"Item não encontrado: {target.name}"}

    clean_name = str(new_name or "").strip()
    name_err = _validate_entry_name(clean_name)
    if name_err:
        return {"success": False, "error": name_err}

    dest = (target.parent / clean_name).resolve()
    if dest == target:
        return {"success": True, "old_path": str(target), "new_path": str(dest), "name": clean_name, "is_dir": target.is_dir(), "unchanged": True}
    if dest.exists():
        return {"success": False, "error": f"Já existe um item chamado '{clean_name}'."}

    try:
        is_dir = target.is_dir()
        target.rename(dest)
        return {"success": True, "old_path": str(target), "new_path": str(dest), "name": dest.name, "is_dir": is_dir}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao renomear '{target.name}': {exc}"}


def move_path(source_path: str, dest_dir: str, root_path: str) -> dict:
    """Move arquivo ou pasta para dest_dir dentro de root_path."""
    root, source, err = _resolve_within_root(source_path, root_path)
    if err or root is None or source is None:
        return {"success": False, "error": err or "Origem inválida."}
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
        return {"success": True, "old_path": str(source), "new_path": str(dest), "name": dest.name, "is_dir": is_dir}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao mover '{source.name}': {exc}"}


# ─────────────────────── Sessão & Hot Exit ───────────────────────

def get_session_dir() -> Path:
    """Retorna o diretório de sessão e snapshots do Stract JSON."""
    if sys.platform == "win32" and "APPDATA" in os.environ:
        base_dir = Path(os.environ["APPDATA"]) / "com.toolbox.desktop" / "stract_json_session"
    else:
        base_dir = Path.home() / ".toolbox" / "stract_json_session"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def _is_media_preview_session_tab(tab: dict) -> bool:
    if not isinstance(tab, dict):
        return False
    file_type = str(tab.get("fileType") or "").strip().lower()
    if file_type in READ_ONLY_MEDIA_TYPES:
        return True
    raw_path = tab.get("filePath") or tab.get("path") or ""
    if raw_path and Path(str(raw_path)).suffix.lower() in PREVIEW_EXTENSIONS:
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
        if _is_media_preview_session_tab(tab):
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
                "mtime": tab.get("mtime") or 0,
            }
            for opt_key in ("csvEncoding", "zoom", "activeSheet"):
                if opt_key in tab and isinstance(tab[opt_key], (str, int, float)):
                    entry[opt_key] = tab[opt_key]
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
    """Salva índice de sessão em session.json e snapshots .tmp apenas para abas de texto/JSON."""
    try:
        s_dir = get_session_dir()
        safe_session = dict(session_data or {})
        clean_tabs, text_ids = _sanitize_session_tabs(safe_session.get("tabs", []))
        safe_session["tabs"] = clean_tabs

        session_file = s_dir / "session.json"
        session_file.write_text(json.dumps(safe_session, indent=2, ensure_ascii=False), encoding="utf-8")

        if snapshots and isinstance(snapshots, dict):
            for tab_id, content in snapshots.items():
                clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
                if clean_id not in text_ids:
                    continue
                (s_dir / f"{clean_id}.tmp").write_text(content or "", encoding="utf-8")

        for f in s_dir.glob("*.tmp"):
            if f.stem not in text_ids:
                try:
                    f.unlink()
                except Exception:
                    pass

        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar sessão: {exc}"}


def load_session() -> dict:
    """Carrega sessão salva e snapshots .tmp (sem ler bytes binários de abas de preview)."""
    try:
        s_dir = get_session_dir()
        session_file = s_dir / "session.json"
        if not session_file.exists():
            return {"success": True, "hasSession": False, "data": None}

        raw_data = json.loads(session_file.read_text(encoding="utf-8"))
        restored_tabs = []
        for tab in raw_data.get("tabs", []):
            if not isinstance(tab, dict):
                continue
            if _is_media_preview_session_tab(tab):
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
                    "mtime": tab.get("mtime") or 0,
                }
                for opt_key in ("csvEncoding", "zoom", "activeSheet"):
                    if opt_key in tab and isinstance(tab[opt_key], (str, int, float)):
                        tab_copy[opt_key] = tab[opt_key]
                restored_tabs.append(tab_copy)
                continue

            tab_id = tab.get("id", "")
            clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
            tmp_file = s_dir / f"{clean_id}.tmp"

            content = None
            if tmp_file.exists():
                content = tmp_file.read_text(encoding="utf-8", errors="replace")
            elif tab.get("filePath") and Path(tab.get("filePath")).exists():
                content = Path(tab.get("filePath")).read_text(encoding="utf-8", errors="replace")

            if content is not None:
                tab_copy = dict(tab)
                tab_copy["content"] = content
                if tab_copy.get("filePath"):
                    tab_copy["readOnly"] = not is_editable_json_path(str(tab_copy["filePath"]))
                    tab_copy["fileType"] = get_file_type(str(tab_copy["filePath"]))
                restored_tabs.append(tab_copy)

        raw_data["tabs"] = restored_tabs
        return {"success": True, "hasSession": len(restored_tabs) > 0, "data": raw_data}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao carregar sessão: {exc}", "hasSession": False}


def delete_tab_snapshot(tab_id: str) -> dict:
    """Remove o snapshot .tmp de uma aba."""
    try:
        if not tab_id:
            return {"success": True}
        clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(tab_id))
        tmp_file = get_session_dir() / f"{clean_id}.tmp"
        if tmp_file.exists():
            tmp_file.unlink()
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def clear_all_session() -> dict:
    """Limpa snapshots e session.json do Stract JSON."""
    try:
        for f in get_session_dir().glob("*.*"):
            try:
                f.unlink()
            except Exception:
                pass
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


# ─────────────────────── Temas Compartilhados (editor_themes) ───────────────────────

def _get_markdown_viewer_themes_dir() -> Path:
    """Retorna o diretório legado do markdown-viewer apenas para descoberta somente-leitura."""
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


def _sanitize_theme_id(raw_id: Any, fallback_name: str = "tema") -> str:
    candidate = str(raw_id or "").strip() or str(fallback_name or "tema").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", candidate).strip("_-")
    return (cleaned or "tema")[:80]


def save_editor_theme(theme_data: dict) -> dict:
    """Salva uma cópia persistente do tema no diretório compartilhado editor_themes."""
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
        return {"success": False, "error": f"Falha ao salvar tema: {exc}"}


def _read_themes_from_dir(directory: Path, readonly_fallback: bool = False) -> list[dict]:
    items: list[dict] = []
    if not directory.exists() or not directory.is_dir():
        return items
    for f in sorted(directory.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("colors"), dict):
                continue
            theme_id = _sanitize_theme_id(data.get("id") or f.stem)
            entry = {
                "id": theme_id,
                "name": str(data.get("name") or f.stem).strip()[:60] or f.stem,
                "base": "light" if data.get("base") == "light" else "dark",
                "source": "vscode" if data.get("source") == "vscode" else "toolbox",
                "colors": data["colors"],
                "recognizedCount": int(data.get("recognizedCount") or len(data["colors"])),
            }
            if readonly_fallback:
                entry["readonlyFallback"] = True
            items.append(entry)
        except Exception:
            continue
    return items


def list_editor_themes() -> dict:
    """Lista temas de editor_themes/ com descoberta somente-leitura de markdown_viewer_session/themes/."""
    try:
        themes_dir = get_themes_dir()
        by_id: dict[str, dict] = {}
        for entry in _read_themes_from_dir(themes_dir, readonly_fallback=False):
            by_id[entry["id"]] = entry

        legacy_dir = _get_markdown_viewer_themes_dir()
        if legacy_dir.resolve() != themes_dir.resolve():
            for entry in _read_themes_from_dir(legacy_dir, readonly_fallback=True):
                if entry["id"] not in by_id:
                    by_id[entry["id"]] = entry

        themes = sorted(by_id.values(), key=lambda t: t["name"].lower())
        return {"success": True, "themes": themes}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao listar temas: {exc}", "themes": []}


def delete_editor_theme(theme_id: str) -> dict:
    """Remove tema salvo exclusivamente dentro de editor_themes/."""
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
        return {"success": False, "error": f"Falha ao remover tema: {exc}"}


# ─────────────────────── Logs Estruturados Diários (7 dias) ───────────────────────

def get_logs_dir() -> Path:
    """Resolve o diretório central de logs via shared.db_utils.get_central_logs_dir()."""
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
    return f"{LOG_PREFIX}-{target_date.strftime('%d-%m-%Y')}.log"


def parse_log_date(filename: str) -> Optional[date]:
    match = _LOG_FILENAME_RE.match(str(filename or ""))
    if not match:
        return None
    day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def cleanup_old_logs(logs_dir: Path, reference_date: date, retention_days: int = LOG_RETENTION_DAYS) -> int:
    """Remove apenas arquivos stract-json-DD-MM-YYYY.log com idade >= retention_days."""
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
    return upper if upper in _VALID_LOG_LEVELS else "INFO"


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
    """Grava linha estruturada no arquivo diário stract-json-DD-MM-YYYY.log."""
    global _LAST_LOG_CLEANUP_DATE
    ts = now or datetime.now()
    current_date = ts.date()
    norm_level = _normalize_log_level(level)
    norm_target = _sanitize_log_field(target, LOG_PREFIX)
    norm_message = _sanitize_log_field(message, "")
    stamp = ts.strftime("%Y-%m-%d %H:%M:%S.") + f"{ts.microsecond // 1000:03d}"
    line = f"[{stamp}] [{norm_level}] [{norm_target}] {norm_message}\n"

    try:
        target_dir = Path(logs_dir) if logs_dir is not None else get_logs_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        log_file = target_dir / get_log_filename(current_date)
        with _LOG_LOCK:
            if _LAST_LOG_CLEANUP_DATE != current_date:
                cleanup_old_logs(target_dir, current_date, LOG_RETENTION_DAYS)
                _LAST_LOG_CLEANUP_DATE = current_date
            with open(log_file, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
        return {"success": True, "path": str(log_file), "line": line}
    except Exception as exc:
        return {"success": False, "error": str(exc)}
