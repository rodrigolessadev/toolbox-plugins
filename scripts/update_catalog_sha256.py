#!/usr/bin/env python3
"""Atualiza de forma segura e idempotente o campo 'sha256' de um plugin em catalog.json.

100% Python stdlib — executado pelo job `update-catalog-sha256` em `.github/workflows/release.yml`.

Garantias:
- Valida `sha256` contra `^[0-9a-f]{64}$` (hexadecimal lowercase).
- Atualiza somente se `entry["version"] == expected_version` (evita sobrescrever release mais nova).
- Idempotente: retorna `updated=False, reason="unchanged"` se o hash já estiver igual.
- Preserva todas as demais chaves de `catalog.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
REPO_ROOT = Path(__file__).resolve().parent.parent


def read_sha256_from_sums_file(sums_path: Path, filename: str) -> str:
    """Extrai o hash SHA-256 de um arquivo SHA256SUMS.txt para o nome de arquivo informado."""
    if not sums_path.is_file():
        raise FileNotFoundError(f"Arquivo de checksums não encontrado: {sums_path}")
    for raw_line in sums_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw_line.strip().split(None, 1)
        if len(parts) == 2 and parts[1].strip() == filename:
            candidate = parts[0].strip().lower()
            if SHA256_HEX_RE.fullmatch(candidate):
                return candidate
    raise ValueError(f"Hash SHA-256 não encontrado para {filename!r} em {sums_path}")


def update_catalog_sha256(
    catalog_path: Path,
    plugin_id: str,
    expected_version: str,
    sha256: str,
) -> dict[str, Any]:
    """Atualiza exclusivamente entry['sha256'] quando id e version coincidem."""
    clean_id = str(plugin_id or "").strip()
    clean_version = str(expected_version or "").strip()
    clean_sha = str(sha256 or "").strip()

    if not clean_id:
        raise ValueError("plugin_id obrigatório.")
    if not clean_version:
        raise ValueError("expected_version obrigatória.")
    if not SHA256_HEX_RE.fullmatch(clean_sha):
        raise ValueError(f"sha256 inválido (esperado 64 hex lowercase): {sha256!r}")
    if not catalog_path.is_file():
        raise FileNotFoundError(f"catalog.json não encontrado: {catalog_path}")

    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        raise ValueError("catalog.json inválido: campo 'plugins' ausente ou não é lista.")

    for entry in plugins:
        if not isinstance(entry, dict) or str(entry.get("id") or "").strip() != clean_id:
            continue

        catalog_version = str(entry.get("version") or "").strip()
        if catalog_version != clean_version:
            return {
                "updated": False,
                "reason": "version_mismatch",
                "plugin_id": clean_id,
                "expected_version": clean_version,
                "catalog_version": catalog_version,
            }

        previous_sha = str(entry.get("sha256") or "")
        if previous_sha == clean_sha:
            return {
                "updated": False,
                "reason": "unchanged",
                "plugin_id": clean_id,
                "version": clean_version,
                "sha256": clean_sha,
            }

        entry["sha256"] = clean_sha
        catalog_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return {
            "updated": True,
            "reason": "updated",
            "plugin_id": clean_id,
            "version": clean_version,
            "previous_sha256": previous_sha,
            "sha256": clean_sha,
        }

    return {
        "updated": False,
        "reason": "plugin_not_found",
        "plugin_id": clean_id,
        "expected_version": clean_version,
    }


def _write_github_output(output_path: str, result: dict[str, Any]) -> None:
    if not output_path:
        return
    path = Path(output_path)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"updated={'true' if result.get('updated') else 'false'}\n")
        fh.write(f"reason={result.get('reason', '')}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Atualiza sha256 de um plugin em catalog.json.")
    parser.add_argument("--catalog", default=str(REPO_ROOT / "catalog.json"))
    parser.add_argument("--plugin-id", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--sha256", default="")
    parser.add_argument("--sums-file", default="")
    parser.add_argument("--github-output", default="")
    args = parser.parse_args(argv)

    sha = args.sha256.strip()
    if not sha and args.sums_file:
        sha = read_sha256_from_sums_file(Path(args.sums_file), f"{args.plugin_id}.zip")

    result = update_catalog_sha256(
        catalog_path=Path(args.catalog),
        plugin_id=args.plugin_id,
        expected_version=args.version,
        sha256=sha,
    )
    print(json.dumps(result, ensure_ascii=False))
    _write_github_output(args.github_output, result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
