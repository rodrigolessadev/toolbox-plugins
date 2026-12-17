"""Módulo de auto-atualização exclusiva para a distribuição standalone Windows do Logon AWS.

Quando o plugin executa integrado ao aplicativo Toolbox, todas as funções de atualização
operam em modo no-op, delegando o ciclo de atualização ao Marketplace do Toolbox.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

PLUGIN_ID = "logon-aws"
CATALOG_URL = "https://raw.githubusercontent.com/rodrigolessadev/toolbox-plugins/main/catalog.json"
ALLOWED_DOWNLOAD_PREFIX = "https://github.com/rodrigolessadev/toolbox-plugins/releases/download/"
INSTALLER_URL_TEMPLATE = (
    "https://github.com/rodrigolessadev/toolbox-plugins/releases/download/"
    "logon-aws-{version}/LogonAWS-Setup-{version}.exe"
)
INNO_SILENT_FLAGS = ["/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
STANDALONE_MUTEX_NAME = "LogonAWSStandaloneMutex"

_SEMVER_STRICT_RE = re.compile(r"^\d+\.\d+\.\d+$")


def is_standalone_mode() -> bool:
    """Retorna True somente quando em execução empacotada (PyInstaller frozen)."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Resolve o diretório raiz do bundle em execução standalone ou desenvolvimento."""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_standalone_mode() and meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent


def get_local_version(plugin_dir: Optional[Path] = None) -> str:
    """Lê a versão local declarada no plugin.json."""
    root = Path(plugin_dir) if plugin_dir else get_bundle_dir()
    manifest_path = root / "plugin.json"
    if not manifest_path.is_file():
        return "0.0.0"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = str(data.get("version") or "").strip()
        return version or "0.0.0"
    except Exception:
        return "0.0.0"


def parse_semver(version_str: str) -> Tuple[int, ...]:
    """Converte string SemVer em tupla numérica comparável; retorna (0, 0, 0) se inválida."""
    cleaned = str(version_str or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:]
    core = cleaned.split("-", 1)[0].split("+", 1)[0].strip()
    if not core:
        return (0, 0, 0)
    parts = core.split(".")
    try:
        nums = tuple(int(p) for p in parts)
        return nums if nums else (0, 0, 0)
    except ValueError:
        return (0, 0, 0)


def is_newer_version(remote_version: str, local_version: str) -> bool:
    """Retorna True quando remote_version é estritamente superior a local_version."""
    remote_tuple = parse_semver(remote_version)
    local_tuple = parse_semver(local_version)
    max_len = max(len(remote_tuple), len(local_tuple))
    remote_padded = remote_tuple + (0,) * (max_len - len(remote_tuple))
    local_padded = local_tuple + (0,) * (max_len - len(local_tuple))
    return remote_padded > local_padded


def build_installer_url(version: str) -> str:
    """Constrói a URL oficial do instalador Windows para uma versão SemVer válida."""
    normalized = str(version or "").strip().lstrip("vV")
    if not _SEMVER_STRICT_RE.match(normalized):
        raise ValueError(f"Versão SemVer inválida para URL do instalador: {version!r}")
    return INSTALLER_URL_TEMPLATE.format(version=normalized)


def is_allowed_download_url(url: str) -> bool:
    """Valida se a URL de download pertence estritamente ao release oficial e termina em .exe."""
    candidate = str(url or "").strip()
    if not candidate.startswith(ALLOWED_DOWNLOAD_PREFIX):
        return False
    if ".." in candidate or any(ch in candidate for ch in ("\r", "\n", " ")):
        return False
    return candidate.lower().endswith(".exe")


def _extract_plugin_entry(catalog_payload: Any, plugin_id: str = PLUGIN_ID) -> Optional[Dict[str, Any]]:
    """Extrai o registro do plugin alvo a partir da estrutura do catalog.json."""
    items: Any = []
    if isinstance(catalog_payload, dict):
        items = catalog_payload.get("plugins", [])
    elif isinstance(catalog_payload, list):
        items = catalog_payload
    if not isinstance(items, list):
        return None
    for entry in items:
        if isinstance(entry, dict) and str(entry.get("id", "")).strip() == plugin_id:
            return entry
    return None


def check_for_updates(
    timeout: int = 8,
    catalog_url: str = CATALOG_URL,
    plugin_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Consulta o catalog.json raw e informa se há nova versão para o modo standalone."""
    local_version = get_local_version(plugin_dir)
    if not is_standalone_mode():
        return {
            "standalone": False,
            "update_available": False,
            "current_version": local_version,
            "latest_version": "",
            "download_url": "",
            "error": None,
        }

    try:
        req = urllib.request.Request(
            catalog_url,
            headers={
                "Cache-Control": "no-cache",
                "User-Agent": "LogonAWS-Standalone-Updater",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8")
        catalog_data = json.loads(raw_body)
        entry = _extract_plugin_entry(catalog_data, PLUGIN_ID)
        if not entry:
            return {
                "standalone": True,
                "update_available": False,
                "current_version": local_version,
                "latest_version": "",
                "download_url": "",
                "error": f"Plugin '{PLUGIN_ID}' não encontrado no catálogo.",
            }

        remote_version = str(entry.get("version") or "").strip()
        if not _SEMVER_STRICT_RE.match(remote_version.lstrip("vV")):
            return {
                "standalone": True,
                "update_available": False,
                "current_version": local_version,
                "latest_version": remote_version,
                "download_url": "",
                "error": f"Versão remota inválida no catálogo: {remote_version!r}",
            }

        clean_remote = remote_version.lstrip("vV")
        has_update = is_newer_version(clean_remote, local_version)
        download_url = build_installer_url(clean_remote) if has_update else ""
        return {
            "standalone": True,
            "update_available": has_update,
            "current_version": local_version,
            "latest_version": clean_remote,
            "download_url": download_url,
            "error": None,
        }
    except Exception as exc:
        return {
            "standalone": True,
            "update_available": False,
            "current_version": local_version,
            "latest_version": "",
            "download_url": "",
            "error": str(exc),
        }


def download_and_apply_update(
    download_url: str,
    version: str,
    timeout: int = 120,
    temp_dir: Optional[Path] = None,
    on_before_exit: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """Baixa o instalador oficial em diretório temporário, executa upgrade silencioso e encerra o app."""
    clean_version = str(version or "").strip().lstrip("vV")
    if not _SEMVER_STRICT_RE.match(clean_version):
        return {"success": False, "error": f"Versão inválida para atualização: {version!r}"}

    target_url = str(download_url or "").strip()
    if not is_allowed_download_url(target_url):
        return {"success": False, "error": "URL de atualização não permitida."}

    target_dir = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir())
    target_dir.mkdir(parents=True, exist_ok=True)
    installer_path = target_dir / f"LogonAWS-Setup-{clean_version}.exe"

    try:
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": "LogonAWS-Standalone-Updater"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code not in (200, None):
                return {"success": False, "error": f"Falha HTTP ao baixar instalador: status {status_code}"}
            with installer_path.open("wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)

        if not installer_path.is_file() or installer_path.stat().st_size <= 0:
            return {"success": False, "error": "Arquivo de atualização baixado está vazio."}

        creationflags = 0
        if sys.platform == "win32":
            detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            creationflags = detached | new_group

        subprocess.Popen(
            [str(installer_path), *INNO_SILENT_FLAGS],
            close_fds=True,
            creationflags=creationflags,
        )

        if on_before_exit is not None:
            try:
                on_before_exit()
            except Exception:
                pass

        return {
            "success": True,
            "installer_path": str(installer_path),
            "version": clean_version,
        }
    except Exception as exc:
        return {"success": False, "error": f"Erro ao aplicar atualização: {exc}"}
