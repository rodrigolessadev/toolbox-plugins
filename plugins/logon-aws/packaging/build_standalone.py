"""Script de empacotamento standalone Windows (--onedir) via PyInstaller para o plugin Logon AWS."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PACKAGING_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = PACKAGING_DIR.parent
PLUGINS_ROOT = PLUGIN_DIR.parent
SHARED_DIR = PLUGINS_ROOT / "shared"
UI_DIR = PLUGIN_DIR / "ui"
ICON_PATH = UI_DIR / "assets" / "cloud-cog.ico"
STAGED_DIR = PACKAGING_DIR / "build" / "staged"


def _resolve_target_version(cli_version: str | None) -> str:
    """Resolve a versão alvo a partir do CLI ou do plugin.json atual."""
    if cli_version and cli_version.strip():
        return cli_version.strip().lstrip("vV")
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    return str(manifest.get("version") or "0.0.0").strip()


def _prepare_staged_manifest(target_version: str) -> Path:
    """Gera cópia temporária de plugin.json com a versão de release sincronizada."""
    STAGED_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    manifest["version"] = target_version
    staged_manifest = STAGED_DIR / "plugin.json"
    staged_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return staged_manifest


def build_standalone(version: str | None = None) -> Path:
    """Executa o PyInstaller em modo --onedir e valida os arquivos essenciais gerados."""
    target_version = _resolve_target_version(version)
    staged_manifest = _prepare_staged_manifest(target_version)

    required = [
        PLUGIN_DIR / "main.py",
        PLUGIN_DIR / "domain.py",
        PLUGIN_DIR / "db.py",
        PLUGIN_DIR / "updater.py",
        UI_DIR / "index.html",
        SHARED_DIR / "web_utils.py",
        SHARED_DIR / "db_utils.py",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Arquivos obrigatórios ausentes para o build standalone: {missing}")

    sep = os.pathsep
    dist_dir = PACKAGING_DIR / "dist"
    work_dir = PACKAGING_DIR / "build" / "pyinstaller"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "LogonAWS",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(PACKAGING_DIR),
        "--paths",
        str(PLUGIN_DIR),
        "--paths",
        str(PLUGINS_ROOT),
        "--collect-all",
        "webview",
        "--collect-all",
        "pythonnet",
        "--hidden-import",
        "clr",
        "--hidden-import",
        "webview.platforms.edgechromium",
        "--add-data",
        f"{UI_DIR}{sep}ui",
        "--add-data",
        f"{staged_manifest}{sep}.",
        "--add-data",
        f"{PLUGIN_DIR / 'domain.py'}{sep}.",
        "--add-data",
        f"{PLUGIN_DIR / 'db.py'}{sep}.",
        "--add-data",
        f"{PLUGIN_DIR / 'updater.py'}{sep}.",
        "--add-data",
        f"{SHARED_DIR}{sep}shared",
    ]
    if ICON_PATH.is_file():
        cmd.extend(["--icon", str(ICON_PATH)])
    cmd.append(str(PLUGIN_DIR / "main.py"))

    subprocess.run(cmd, check=True)

    bundle_dir = dist_dir / "LogonAWS"
    exe_path = bundle_dir / "LogonAWS.exe"
    if sys.platform == "win32" and not exe_path.is_file():
        raise RuntimeError(f"Executável esperado não foi gerado em: {exe_path}")
    return bundle_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Empacotador standalone Windows do plugin Logon AWS.")
    parser.add_argument("--version", default="", help="Versão SemVer para embutir no plugin.json do bundle.")
    args = parser.parse_args()
    bundle_dir = build_standalone(version=args.version or None)
    print(f"Bundle standalone gerado em: {bundle_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
