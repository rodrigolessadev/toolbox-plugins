"""Lógica de domínio do plugin office-viewer (somente leitura, offline, stdlib)."""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import webbrowser
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

SUPPORTED_EXTENSIONS = {".csv", ".xls", ".xlsx", ".docx", ".doc"}
SPREADSHEET_EXTENSIONS = {".csv", ".xls", ".xlsx"}
DOCUMENT_EXTENSIONS = {".docx", ".doc"}
ALLOWED_CSV_ENCODINGS = {"auto", "utf-8", "utf-8-sig", "cp1252", "latin-1"}
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024
ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_NOISE_PATTERNS = (
    "root entry",
    "worddocument",
    "1table",
    "0table",
    "compobj",
    "summaryinformation",
    "documentsummaryinformation",
    "msworddoc",
    "objinfo",
    "word.document.",
    "microsoft office word",
    "normal.dot",
    "default paragraph font",
    "table normal",
    "no list",
    "times new roman",
    "calibri",
    "cambria",
    "symbol",
    "wingdings",
    "http://schemas.",
    "urn:schemas-microsoft-com:",
    "content_types",
    "theme/theme",
)

_ALLOWED_SESSION_TAB_KEYS = {
    "id",
    "path",
    "filename",
    "fileType",
    "csvEncoding",
    "activeSheet",
    "zoom",
    "mtime",
}
_FORBIDDEN_SESSION_KEYS = {
    "base64",
    "content",
    "text",
    "html",
    "bytes",
    "raw",
    "rows",
    "workbook",
    "data",
}


def get_session_dir() -> Path:
    """Retorna o diretório de sessão leve do plugin (apenas metadados/caminhos)."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            base = Path(appdata) / "com.toolbox.desktop" / "office_viewer_session"
        else:
            base = Path.home() / ".toolbox" / "office_viewer_session"
    else:
        base = Path.home() / ".toolbox" / "office_viewer_session"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _score_readable_text(text: str) -> int:
    """Pontua texto extraído favorecendo palavras naturais e letras acentuadas pt-BR."""
    if not text:
        return 0
    words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]{2,}", text)
    natural = [w for w in words if re.search(r"[aeiouáéíóúâêôãõàAEIOUÁÉÍÓÚÂÊÔÃÕÀ]", w)]
    return len(natural) * 3 + len(words)


def _clean_doc_line(line: str) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+", " ", line)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned


def _is_noise_line(line: str) -> bool:
    if len(line) < 2:
        return True
    low = line.lower()
    if any(pat in low for pat in _NOISE_PATTERNS):
        return True
    # Ignora linhas sem nenhuma letra/número significativo
    alnum_count = sum(1 for ch in line if ch.isalnum())
    if alnum_count < max(2, len(line) // 4):
        return True
    return False


def _extract_utf16le_runs(raw: bytes) -> List[str]:
    """Extrai sequências legíveis em UTF-16LE (comum em arquivos .doc OLE2)."""
    pattern = re.compile(
        rb"(?:[\x20-\x7e\x09\x0a\x0d\xa0-\xff]\x00){4,}"
    )
    lines: List[str] = []
    for match in pattern.finditer(raw):
        chunk = match.group(0).decode("utf-16le", errors="ignore")
        for part in re.split(r"[\r\n]+", chunk):
            cleaned = _clean_doc_line(part)
            if not _is_noise_line(cleaned):
                lines.append(cleaned)
    return lines


def _extract_cp1252_runs(raw: bytes) -> List[str]:
    """Extrai sequências legíveis em cp1252/Latin-1 como fallback para .doc ANSI."""
    pattern = re.compile(rb"[\x20-\x7e\x09\x0a\x0d\xa0-\xff]{6,}")
    lines: List[str] = []
    for match in pattern.finditer(raw):
        chunk = match.group(0).decode("cp1252", errors="ignore")
        for part in re.split(r"[\r\n]+", chunk):
            cleaned = _clean_doc_line(part)
            if not _is_noise_line(cleaned):
                lines.append(cleaned)
    return lines


def _extract_rtf_text(raw: bytes) -> str:
    """Extrai texto simples caso um arquivo .doc contenha conteúdo RTF."""
    text = raw.decode("cp1252", errors="ignore")
    # Remove grupos de cabeçalho RTF comuns
    text = re.sub(r"\{\\(?:fonttbl|colortbl|stylesheet|info|pict|object)[^{}]*\}", "", text)
    # Converte quebras de parágrafo RTF
    text = re.sub(r"\\par[d]?\b ?", "\n", text)
    text = re.sub(r"\\tab\b ?", "\t", text)
    # Converte escapes hexadecimais \'xx em cp1252
    def _hex_repl(m: re.Match[str]) -> str:
        try:
            return bytes([int(m.group(1), 16)]).decode("cp1252", errors="ignore")
        except Exception:
            return ""
    text = re.sub(r"\\'([0-9a-fA-F]{2})", _hex_repl, text)
    # Remove comandos de controle e chaves
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("{", "").replace("}", "")
    lines = [_clean_doc_line(ln) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def extract_doc_text_best_effort(raw: bytes) -> str:
    """Recupera texto legível de um arquivo .doc legado em modo compatibilidade."""
    if not raw:
        return ""

    if raw.lstrip().startswith(b"{\\rtf"):
        return _extract_rtf_text(raw)

    utf16_lines = _extract_utf16le_runs(raw)
    cp1252_lines = _extract_cp1252_runs(raw)

    # Deduplica linhas adjacentes preservando ordem
    def _dedup(items: List[str]) -> List[str]:
        out: List[str] = []
        seen_tail = set()
        for item in items:
            if item in seen_tail:
                continue
            out.append(item)
            seen_tail.add(item)
            if len(seen_tail) > 12:
                seen_tail.pop()
        return out

    u_text = "\n".join(_dedup(utf16_lines))
    c_text = "\n".join(_dedup(cp1252_lines))

    # Arquivos OLE2 costumam guardar o corpo principal em UTF-16LE ou ANSI cp1252
    if raw.startswith(_OLE2_MAGIC):
        u_score = _score_readable_text(u_text)
        c_score = _score_readable_text(c_text)
        if u_score >= c_score and u_text:
            return u_text
        return c_text or u_text

    return u_text if _score_readable_text(u_text) >= _score_readable_text(c_text) else c_text


def read_document_file(
    file_path: str,
    encoding: str = "auto",
    force: bool = False,
) -> Dict[str, Any]:
    """Lê um arquivo suportado estritamente em modo somente leitura ('rb')."""
    if not file_path or not str(file_path).strip():
        return {"success": False, "error": "Caminho de arquivo não fornecido."}

    path = Path(str(file_path).strip())
    if not path.exists():
        return {"success": False, "error": f"Arquivo '{file_path}' não encontrado."}
    if not path.is_file():
        return {"success": False, "error": f"O caminho '{file_path}' não é um arquivo válido."}

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        return {
            "success": False,
            "error": f"Extensão '{ext or '(sem extensão)'}' não suportada. Use: {allowed}.",
        }

    try:
        resolved = path.resolve()
        stat = resolved.stat()
        size = stat.st_size
        mtime = stat.st_mtime

        if size > MAX_FILE_SIZE_BYTES and not force:
            mb = size / (1024 * 1024)
            return {
                "success": False,
                "requiresConfirmation": True,
                "path": str(resolved),
                "filename": resolved.name,
                "size": size,
                "maxSize": MAX_FILE_SIZE_BYTES,
                "error": (
                    f"O arquivo '{resolved.name}' possui {mb:.1f} MB, acima do limite "
                    f"recomendado de {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB."
                ),
            }

        with open(resolved, "rb") as fh:
            raw = fh.read()

        if ext == ".csv":
            req_enc = (encoding or "auto").strip().lower()
            if req_enc not in ALLOWED_CSV_ENCODINGS:
                req_enc = "auto"

            if req_enc == "auto":
                try:
                    text = raw.decode("utf-8-sig")
                    used_encoding = "utf-8-sig"
                except UnicodeDecodeError:
                    text = raw.decode("cp1252", errors="replace")
                    used_encoding = "cp1252"
            else:
                text = raw.decode(req_enc, errors="replace")
                used_encoding = req_enc

            return {
                "success": True,
                "type": "csv",
                "path": str(resolved),
                "filename": resolved.name,
                "text": text,
                "encoding": used_encoding,
                "size": size,
                "mtime": mtime,
            }

        if ext in {".xls", ".xlsx", ".docx"}:
            return {
                "success": True,
                "type": ext.lstrip("."),
                "path": str(resolved),
                "filename": resolved.name,
                "base64": base64.b64encode(raw).decode("ascii"),
                "size": size,
                "mtime": mtime,
            }

        # .doc legado (modo compatibilidade best-effort)
        recovered = extract_doc_text_best_effort(raw)
        return {
            "success": True,
            "type": "doc",
            "path": str(resolved),
            "filename": resolved.name,
            "text": recovered,
            "legacyWarning": True,
            "size": size,
            "mtime": mtime,
        }
    except PermissionError:
        return {"success": False, "error": f"Permissão negada ao ler '{path.name}'."}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao ler arquivo: {str(exc)}"}


def get_file_info(file_path: str) -> Dict[str, Any]:
    """Retorna metadados de modificação do arquivo para Live Watch."""
    if not file_path or not str(file_path).strip():
        return {"success": False, "error": "Caminho não fornecido."}
    path = Path(str(file_path).strip())
    if not path.exists() or not path.is_file():
        return {"success": False, "exists": False}
    try:
        stat = path.stat()
        return {
            "success": True,
            "exists": True,
            "path": str(path.resolve()),
            "mtime": stat.st_mtime,
            "size": stat.st_size,
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def export_csv_file(save_path: str, content: str) -> Dict[str, Any]:
    """Salva uma cópia CSV em UTF-8 sem alterar o arquivo original."""
    if not save_path or not str(save_path).strip():
        return {"success": False, "error": "Caminho de destino não fornecido."}
    try:
        target = Path(str(save_path).strip())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content or "", encoding="utf-8", newline="\n")
        return {
            "success": True,
            "path": str(target.resolve()),
            "filename": target.name,
        }
    except Exception as exc:
        return {"success": False, "error": f"Falha ao exportar CSV: {str(exc)}"}


def open_external_url(url: str) -> Dict[str, Any]:
    """Valida esquema e abre link externo no navegador padrão do sistema."""
    if not url or not str(url).strip():
        return {"success": False, "error": "URL vazia."}
    clean_url = str(url).strip()
    try:
        parsed = urlparse(clean_url)
        if parsed.scheme.lower() not in ALLOWED_URL_SCHEMES:
            return {
                "success": False,
                "error": f"Esquema de URL não permitido: '{parsed.scheme or 'nenhum'}'.",
            }
        opened = webbrowser.open(clean_url)
        return {"success": bool(opened), "url": clean_url}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao abrir link externo: {str(exc)}"}


def _sanitize_session_payload(session_data: Any) -> Dict[str, Any]:
    """Garante que apenas metadados leves e caminhos sejam persistidos em disco."""
    if not isinstance(session_data, dict):
        return {"activeTabId": "", "theme": "dark", "tabs": []}

    theme = session_data.get("theme", "dark")
    if theme not in ("dark", "light"):
        theme = "dark"

    raw_tabs = session_data.get("tabs", [])
    clean_tabs: List[Dict[str, Any]] = []
    if isinstance(raw_tabs, list):
        for tab in raw_tabs[:50]:
            if not isinstance(tab, dict):
                continue
            cleaned: Dict[str, Any] = {}
            for key, val in tab.items():
                if key in _FORBIDDEN_SESSION_KEYS or key not in _ALLOWED_SESSION_TAB_KEYS:
                    continue
                if isinstance(val, (str, int, float, bool)) or val is None:
                    cleaned[key] = val
            # Ignora abas sem caminho de arquivo real (nunca salva conteúdo em memória)
            if cleaned.get("path"):
                clean_tabs.append(cleaned)

    active_id = session_data.get("activeTabId", "")
    if not isinstance(active_id, str):
        active_id = ""

    return {
        "activeTabId": active_id,
        "theme": theme,
        "tabs": clean_tabs,
    }


def save_session(session_data: Dict[str, Any]) -> Dict[str, Any]:
    """Persiste sessão leve (caminhos e preferências de UI) em session.json."""
    try:
        payload = _sanitize_session_payload(session_data)
        session_file = get_session_dir() / "session.json"
        session_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"success": True, "path": str(session_file)}
    except Exception as exc:
        return {"success": False, "error": f"Falha ao salvar sessão: {str(exc)}"}


def load_session() -> Dict[str, Any]:
    """Carrega a sessão leve salva em session.json."""
    try:
        session_file = get_session_dir() / "session.json"
        if not session_file.exists():
            return {"success": True, "hasSession": False, "data": None}
        raw = json.loads(session_file.read_text(encoding="utf-8"))
        sanitized = _sanitize_session_payload(raw)
        return {
            "success": True,
            "hasSession": len(sanitized["tabs"]) > 0,
            "data": sanitized,
        }
    except Exception as exc:
        return {
            "success": False,
            "hasSession": False,
            "error": f"Falha ao carregar sessão: {str(exc)}",
        }
