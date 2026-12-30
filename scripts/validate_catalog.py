#!/usr/bin/env python3
"""Valida integridade e paridade estrita entre catalog.json e plugins/<id>/plugin.json.

100% Python stdlib — executado pelo workflow `.github/workflows/ci.yml`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PARITY_FIELDS = ("version", "name", "icon", "min_toolbox_version")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
REPO_ROOT = Path(__file__).resolve().parent.parent


def _norm_str(value: Any) -> str:
    return "" if value is None else str(value).strip()


def validate_catalog(
    catalog_path: Path,
    plugins_dir: Path,
    require_sha256: bool = False,
) -> list[str]:
    """Retorna lista de erros encontrados (lista vazia indica catálogo 100% válido)."""
    errors: list[str] = []

    if not catalog_path.is_file():
        return [f"catalog.json não encontrado em: {catalog_path}"]

    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Falha ao parsear {catalog_path}: {exc}"]

    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list) or not plugins:
        return ["catalog.json sem lista 'plugins' válida ou vazia."]

    seen_ids: set[str] = set()
    for idx, entry in enumerate(plugins):
        if not isinstance(entry, dict):
            errors.append(f"Entrada #{idx} em catalog.json não é um objeto JSON.")
            continue

        pid = _norm_str(entry.get("id"))
        if not pid:
            errors.append(f"Entrada #{idx} em catalog.json está sem campo 'id'.")
            continue

        if pid in seen_ids:
            errors.append(f"ID duplicado em catalog.json: '{pid}'.")
        seen_ids.add(pid)

        download_url = _norm_str(entry.get("download_url"))
        if not download_url.startswith("https://"):
            errors.append(f"[{pid}] download_url inválida (deve iniciar com 'https://'): {download_url!r}")

        sha_val = entry.get("sha256")
        if sha_val is None or sha_val == "":
            if require_sha256:
                errors.append(
                    f"[{pid}] Campo obrigatório 'sha256' ausente ou vazio em catalog.json (--require-sha256)."
                )
        elif not isinstance(sha_val, str) or not SHA256_HEX_RE.fullmatch(sha_val):
            errors.append(
                f"[{pid}] Campo 'sha256' inválido (esperado hexadecimal lowercase de 64 caracteres): {sha_val!r}"
            )

        manifest_path = plugins_dir / pid / "plugin.json"
        if not manifest_path.is_file():
            errors.append(f"[{pid}] plugin.json ausente em {manifest_path}.")
            continue

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[{pid}] Falha ao parsear {manifest_path}: {exc}")
            continue

        if not _norm_str(entry.get("description")):
            errors.append(f"[{pid}] Campo 'description' ausente ou vazio em catalog.json.")
        if not _norm_str(manifest.get("description")):
            errors.append(f"[{pid}] Campo 'description' ausente ou vazio em plugin.json.")

        for field in PARITY_FIELDS:
            cat_val = _norm_str(entry.get(field))
            man_val = _norm_str(manifest.get(field))
            if cat_val != man_val:
                errors.append(
                    f"[{pid}] Divergência em '{field}': "
                    f"catalog.json={cat_val!r} != plugin.json={man_val!r}"
                )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valida paridade catalog.json x plugins/*/plugin.json.")
    parser.add_argument("--catalog", default=str(REPO_ROOT / "catalog.json"), help="Caminho para catalog.json.")
    parser.add_argument("--plugins-dir", default=str(REPO_ROOT / "plugins"), help="Pasta raiz dos plugins.")
    parser.add_argument(
        "--require-sha256",
        action="store_true",
        help="Exige que todas as entradas possuam 'sha256' preenchido (64 hex lowercase).",
    )
    args = parser.parse_args(argv)

    catalog_path = Path(args.catalog)
    plugins_dir = Path(args.plugins_dir)
    errors = validate_catalog(catalog_path, plugins_dir, require_sha256=bool(args.require_sha256))

    if errors:
        print(f"ERRO: {len(errors)} divergência(s) encontrada(s) em {catalog_path}:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    print(f"catalog.json validado OK com paridade estrita ({len(data['plugins'])} plugins)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
