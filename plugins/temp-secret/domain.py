"""Lógica de domínio do plugin temp-secret (AES-256-GCM + Windows DPAPI).

- Os arquivos `secret.enc` residem intencionalmente nas pastas de evidências
  para acompanhar a automação externa de limpeza por `mtime`.
- Abrir ou inspecionar um arquivo nunca grava nem altera o `mtime`.
- Preferências globais opcionais (sem segredos) usam exclusivamente o SQLite
  Central do Toolbox (`shared.db_utils.get_central_db_path()`).
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

try:
    from shared.db_utils import get_central_db_path
except ImportError:
    from plugins.shared.db_utils import get_central_db_path

SCHEMA_VERSION = 1
ALGORITHM = "AES-256-GCM"
KEY_PROTECTION = "WIN-DPAPI-USER"
AAD = b"temp-secret:v1"
DEFAULT_SECRET_FILENAME = "secret.enc"
DEFAULT_CLIPBOARD_TTL_SECONDS = 20
MIN_CLIPBOARD_TTL_SECONDS = 5
MAX_CLIPBOARD_TTL_SECONDS = 300

CONFIG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS plugin_temp_secret_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT DEFAULT (datetime('now'))
);
"""

STRUCTURED_FIELDS = ("cliente", "ambiente", "url", "usuario", "senha", "notas")

KeyTransform = Callable[[bytes], bytes]


class TempSecretError(Exception):
    """Erro base do plugin temp-secret."""


class DpapiUnavailableError(TempSecretError):
    """Lançado quando Windows DPAPI não está disponível na plataforma atual."""


class InvalidSecretEnvelopeError(TempSecretError):
    """Lançado quando o envelope `secret.enc` está ausente, inválido ou corrompido."""


# ---------------------------------------------------------------------------
# Windows DPAPI (crypt32.dll via ctypes)
# ---------------------------------------------------------------------------

def is_dpapi_supported() -> bool:
    """Retorna True apenas em Windows (onde crypt32.dll / DPAPI está disponível)."""
    return sys.platform == "win32"


def _make_data_blob(data: bytes):
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", ctypes.c_uint32),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    buf = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(
        cbData=len(data),
        pbData=ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)),
    )
    return DATA_BLOB, blob, buf


def dpapi_protect(data: bytes, description: str = "toolbox-temp-secret") -> bytes:
    """Protege bytes via Windows DPAPI (escopo do usuário atual)."""
    if not is_dpapi_supported():
        raise DpapiUnavailableError(
            "Windows DPAPI indisponível nesta plataforma. O plugin 'temp-secret' é exclusivo para Windows."
        )
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("dpapi_protect espera bytes.")

    from ctypes import wintypes

    DATA_BLOB, in_blob, _in_buf = _make_data_blob(bytes(data))
    out_blob = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    # CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        description,
        None,
        None,
        None,
        0x1,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise TempSecretError(f"Falha ao proteger chave via Windows DPAPI (erro={ctypes.GetLastError()}).")

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(protected_data: bytes) -> bytes:
    """Desprotege bytes via Windows DPAPI (escopo do usuário atual)."""
    if not is_dpapi_supported():
        raise DpapiUnavailableError(
            "Windows DPAPI indisponível nesta plataforma. O plugin 'temp-secret' é exclusivo para Windows."
        )
    if not isinstance(protected_data, (bytes, bytearray)):
        raise TypeError("dpapi_unprotect espera bytes.")

    from ctypes import wintypes

    DATA_BLOB, in_blob, _in_buf = _make_data_blob(bytes(protected_data))
    out_blob = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x1,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise TempSecretError(
            "Falha ao descriptografar chave via Windows DPAPI. "
            "Verifique se o arquivo foi criado pelo mesmo usuário do Windows."
        )

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


# ---------------------------------------------------------------------------
# Envelope AES-256-GCM
# ---------------------------------------------------------------------------

def normalize_secret_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Valida e normaliza o payload estruturado ou em texto livre."""
    if not isinstance(payload, dict):
        raise ValueError("Payload de credenciais deve ser um dicionário.")

    mode = str(payload.get("mode") or "structured").strip().lower()
    if mode not in ("structured", "free_text"):
        mode = "structured"

    normalized: Dict[str, Any] = {"mode": mode}
    if mode == "free_text":
        normalized["raw_text"] = str(payload.get("raw_text") or "")
        for field in STRUCTURED_FIELDS:
            normalized[field] = ""
    else:
        for field in STRUCTURED_FIELDS:
            normalized[field] = str(payload.get(field) or "")
        normalized["raw_text"] = ""

    normalized["updated_at"] = datetime.now(timezone.utc).isoformat()
    return normalized


def encrypt_secret_payload(
    payload: Dict[str, Any],
    key_protector: Optional[KeyTransform] = None,
) -> Dict[str, Any]:
    """Criptografa o payload em envelope JSON versionado (AES-256-GCM + DEK protegida)."""
    protector = key_protector or dpapi_protect
    normalized = normalize_secret_payload(payload)
    plaintext = json.dumps(normalized, ensure_ascii=False).encode("utf-8")

    dek = os.urandom(32)
    nonce = os.urandom(12)
    ciphertext = AESGCM(dek).encrypt(nonce, plaintext, AAD)
    wrapped_key = protector(dek)

    return {
        "schema_version": SCHEMA_VERSION,
        "algorithm": ALGORITHM,
        "key_protection": KEY_PROTECTION,
        "wrapped_key": base64.b64encode(wrapped_key).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


def decrypt_secret_payload(
    envelope: Dict[str, Any],
    key_unprotector: Optional[KeyTransform] = None,
) -> Dict[str, Any]:
    """Valida e descriptografa o envelope exclusivamente em memória."""
    if not isinstance(envelope, dict):
        raise InvalidSecretEnvelopeError("Envelope inválido: esperado objeto JSON.")
    if envelope.get("schema_version") != SCHEMA_VERSION:
        raise InvalidSecretEnvelopeError(
            f"Versão de schema não suportada: {envelope.get('schema_version')!r}."
        )
    if envelope.get("algorithm") != ALGORITHM:
        raise InvalidSecretEnvelopeError(
            f"Algoritmo não suportado: {envelope.get('algorithm')!r}."
        )
    if envelope.get("key_protection") != KEY_PROTECTION:
        raise InvalidSecretEnvelopeError(
            f"Proteção de chave não suportada: {envelope.get('key_protection')!r}."
        )

    try:
        wrapped_key = base64.b64decode(envelope["wrapped_key"], validate=True)
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        ciphertext = base64.b64decode(envelope["ciphertext"], validate=True)
    except Exception as exc:
        raise InvalidSecretEnvelopeError("Campos base64 ausentes ou corrompidos no envelope.") from exc

    if len(nonce) != 12:
        raise InvalidSecretEnvelopeError("Tamanho de nonce inválido (esperado 12 bytes).")

    unprotector = key_unprotector or dpapi_unprotect
    dek = unprotector(wrapped_key)
    if len(dek) != 32:
        raise InvalidSecretEnvelopeError("Chave DEK inválida após desproteção.")

    try:
        plaintext = AESGCM(dek).decrypt(nonce, ciphertext, AAD)
    except InvalidTag as exc:
        raise InvalidSecretEnvelopeError(
            "Falha de integridade (AES-GCM tag inválida): arquivo adulterado ou corrompido."
        ) from exc

    try:
        data = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise InvalidSecretEnvelopeError("Conteúdo descriptografado não é um JSON válido.") from exc

    if not isinstance(data, dict):
        raise InvalidSecretEnvelopeError("Payload descriptografado inválido.")
    return data


# ---------------------------------------------------------------------------
# Operações em pastas de evidências (seguras quanto a path traversal e mtime)
# ---------------------------------------------------------------------------

def _resolve_secret_path(folder: Path, filename: str = DEFAULT_SECRET_FILENAME) -> Path:
    if not filename or "/" in filename or "\\" in filename or ".." in filename or Path(filename).name != filename:
        raise ValueError(f"Nome de arquivo inválido: {filename!r}")
    base = Path(folder).resolve()
    target = (base / filename).resolve()
    if target.parent != base:
        raise ValueError("Caminho fora da pasta de evidências.")
    return target


def inspect_evidence_folder(folder: Path, filename: str = DEFAULT_SECRET_FILENAME) -> Dict[str, Any]:
    """Inspeciona uma pasta em modo somente leitura (não altera mtime)."""
    folder_path = Path(folder)
    if not folder_path.exists() or not folder_path.is_dir():
        return {
            "exists": False,
            "has_secret": False,
            "folder": str(folder_path),
            "filename": filename,
            "status": "missing_folder",
            "size_bytes": 0,
            "mtime_iso": None,
        }

    secret_path = _resolve_secret_path(folder_path, filename)
    if secret_path.is_file():
        st = secret_path.stat()
        return {
            "exists": True,
            "has_secret": True,
            "folder": str(folder_path.resolve()),
            "filename": filename,
            "path": str(secret_path),
            "status": "protected",
            "size_bytes": st.st_size,
            "mtime_iso": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        }

    return {
        "exists": True,
        "has_secret": False,
        "folder": str(folder_path.resolve()),
        "filename": filename,
        "path": str(secret_path),
        "status": "empty",
        "size_bytes": 0,
        "mtime_iso": None,
    }


def save_secret_file(
    folder: Path,
    payload: Dict[str, Any],
    filename: str = DEFAULT_SECRET_FILENAME,
    key_protector: Optional[KeyTransform] = None,
) -> Path:
    """Grava `secret.enc` atomicamente (arquivo temporário cifrado + os.replace)."""
    folder_path = Path(folder)
    if not folder_path.exists() or not folder_path.is_dir():
        raise FileNotFoundError(f"Pasta de evidências não encontrada: {folder_path}")

    target_path = _resolve_secret_path(folder_path, filename)
    envelope = encrypt_secret_payload(payload, key_protector=key_protector)
    serialized = json.dumps(envelope, indent=2, ensure_ascii=False).encode("utf-8")

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target_path.parent),
            prefix=".secret.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(serialized)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target_path)
        tmp_path = None
        return target_path
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def load_secret_file(
    folder: Path,
    filename: str = DEFAULT_SECRET_FILENAME,
    key_unprotector: Optional[KeyTransform] = None,
) -> Dict[str, Any]:
    """Lê e descriptografa `secret.enc` exclusivamente em memória sem alterar mtime."""
    secret_path = _resolve_secret_path(Path(folder), filename)
    if not secret_path.is_file():
        raise FileNotFoundError(f"Arquivo '{filename}' não encontrado em {folder}.")

    try:
        envelope = json.loads(secret_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InvalidSecretEnvelopeError(f"Arquivo '{filename}' corrompido (JSON inválido).") from exc

    return decrypt_secret_payload(envelope, key_unprotector=key_unprotector)


def delete_secret_file(folder: Path, filename: str = DEFAULT_SECRET_FILENAME) -> bool:
    """Remove explicitamente o arquivo `secret.enc` da pasta de evidências."""
    secret_path = _resolve_secret_path(Path(folder), filename)
    if not secret_path.is_file():
        return False
    secret_path.unlink()
    return True


def list_recent_evidence_folders(
    root_dir: Path,
    limit: int = 30,
    filename: str = DEFAULT_SECRET_FILENAME,
) -> List[Dict[str, Any]]:
    """Lista subpastas imediatas ordenadas por mtime decrescente indicando presença de secret.enc."""
    root = Path(root_dir)
    if not root.exists() or not root.is_dir():
        return []

    items: List[Tuple[float, Dict[str, Any]]] = []
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        try:
            st = entry.stat()
            has_secret = (entry / filename).is_file()
        except OSError:
            continue
        items.append((
            st.st_mtime,
            {
                "name": entry.name,
                "path": str(entry.resolve()),
                "has_secret": has_secret,
                "mtime_iso": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
            },
        ))

    items.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in items[: max(1, limit)]]


# ---------------------------------------------------------------------------
# Preferências globais no SQLite Central (Abordagem B — zero segredos no DB)
# ---------------------------------------------------------------------------

def _resolve_db_path(db_path: Optional[Path] = None) -> Path:
    return Path(db_path) if db_path is not None else get_central_db_path()


def _clamp_ttl(ttl: Any) -> int:
    try:
        value = int(ttl)
    except (TypeError, ValueError):
        return DEFAULT_CLIPBOARD_TTL_SECONDS
    return max(MIN_CLIPBOARD_TTL_SECONDS, min(MAX_CLIPBOARD_TTL_SECONDS, value))


def load_preferences(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Lê preferências globais da tabela plugin_temp_secret_config no SQLite central."""
    target_db = _resolve_db_path(db_path)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    prefs = {
        "root_evidences_dir": "",
        "clipboard_ttl_seconds": DEFAULT_CLIPBOARD_TTL_SECONDS,
    }
    with sqlite3.connect(str(target_db)) as conn:
        conn.execute(CONFIG_TABLE_SQL)
        rows = conn.execute("SELECT key, value FROM plugin_temp_secret_config").fetchall()
    mapping = {str(k): str(v) for k, v in rows}
    if "root_evidences_dir" in mapping:
        prefs["root_evidences_dir"] = mapping["root_evidences_dir"]
    if "clipboard_ttl_seconds" in mapping:
        prefs["clipboard_ttl_seconds"] = _clamp_ttl(mapping["clipboard_ttl_seconds"])
    return prefs


def save_preferences(
    root_evidences_dir: str = "",
    clipboard_ttl_seconds: int = DEFAULT_CLIPBOARD_TTL_SECONDS,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persiste preferências globais (sem segredos) no SQLite central."""
    target_db = _resolve_db_path(db_path)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    clean_dir = str(root_evidences_dir or "").strip()
    clean_ttl = _clamp_ttl(clipboard_ttl_seconds)

    with sqlite3.connect(str(target_db)) as conn:
        conn.execute(CONFIG_TABLE_SQL)
        for key, value in (
            ("root_evidences_dir", clean_dir),
            ("clipboard_ttl_seconds", str(clean_ttl)),
        ):
            conn.execute(
                """
                INSERT INTO plugin_temp_secret_config (key, value, updated_at)
                VALUES (?, ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = datetime('now')
                """,
                (key, value),
            )
        conn.commit()
    return {
        "root_evidences_dir": clean_dir,
        "clipboard_ttl_seconds": clean_ttl,
    }


# ---------------------------------------------------------------------------
# Limpeza condicional do clipboard com TTL
# ---------------------------------------------------------------------------

def read_windows_clipboard() -> Optional[str]:
    """Lê o texto atual do clipboard no Windows (usado antes da limpeza condicional)."""
    if sys.platform != "win32":
        return None
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        if res.returncode == 0:
            return res.stdout.rstrip("\r\n")
    except Exception:
        return None
    return None


class ClipboardClearController:
    """Agenda limpeza do clipboard apenas se o conteúdo atual ainda for o segredo copiado."""

    def __init__(
        self,
        clipboard_reader: Optional[Callable[[], Optional[str]]] = None,
        clipboard_writer: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self._reader = clipboard_reader or read_windows_clipboard
        self._writer = clipboard_writer
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._expected_value: Optional[str] = None

    def clear_if_matching(self, expected_value: str) -> bool:
        current = self._reader()
        if current is None:
            return False
        if current.rstrip("\r\n") != expected_value.rstrip("\r\n"):
            return False
        if self._writer is not None:
            return bool(self._writer(""))
        return False

    def schedule_clear(self, expected_value: str, ttl_seconds: int) -> None:
        clean_ttl = _clamp_ttl(ttl_seconds)
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._expected_value = expected_value

            def _job() -> None:
                with self._lock:
                    val = self._expected_value
                    self._timer = None
                if val is not None:
                    self.clear_if_matching(val)

            timer = threading.Timer(clean_ttl, _job)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def cancel(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._expected_value = None
