#!/usr/bin/env python3
"""Gera artefatos de integridade (SHA256SUMS.txt e sbom.cdx.json) para releases de plugins.

100% Python stdlib — compatível com Ubuntu e Windows no GitHub Actions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REQ_LINE_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:([=<>!~]=?[^\s;#]+))?")


def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcula SHA-256 em streaming e retorna hexadecimal lowercase (64 chars)."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def parse_existing_sha256sums(sums_path: Path) -> dict[str, str]:
    """Lê entradas existentes no formato `<sha256>  <filename>`."""
    entries: dict[str, str] = {}
    if not sums_path.is_file():
        return entries
    for line in sums_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            entries[parts[1].strip()] = parts[0].lower()
    return entries


def write_sha256sums(artifacts: list[Path], sums_path: Path, merge_existing: bool = True) -> dict[str, str]:
    """Grava SHA256SUMS.txt mesclando entradas existentes ordenadas por nome."""
    sums_path.parent.mkdir(parents=True, exist_ok=True)
    entries = parse_existing_sha256sums(sums_path) if merge_existing else {}
    for artifact in artifacts:
        if artifact.is_file():
            entries[artifact.name] = compute_sha256(artifact)

    lines = [f"{entries[name]}  {name}" for name in sorted(entries.keys())]
    sums_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return entries


def parse_requirements_files(req_paths: list[Path]) -> list[dict[str, str]]:
    """Extrai dependências Python declaradas em arquivos requirements*.txt."""
    deps: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for req_file in req_paths:
        if not req_file.is_file():
            continue
        for raw_line in req_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            match = _REQ_LINE_RE.match(line)
            if not match:
                continue
            name = match.group(1)
            version_spec = (match.group(2) or "").strip()
            key = (name.lower(), version_spec)
            if key in seen:
                continue
            seen.add(key)
            deps.append({"name": name, "version": version_spec or "unspecified", "source": req_file.name})
    return deps


def discover_plugin_requirements(plugin_dir: Path | None) -> list[Path]:
    """Localiza arquivos requirements*.txt dentro do diretório do plugin."""
    if not plugin_dir or not plugin_dir.is_dir():
        return []
    found = sorted(plugin_dir.rglob("requirements*.txt"))
    return [p for p in found if p.is_file()]


def build_cyclonedx_sbom(
    plugin_id: str,
    version: str,
    zip_path: Path,
    requirements_files: list[Path] | None = None,
) -> dict[str, Any]:
    """Constrói SBOM CycloneDX 1.5 JSON com inventário do zip e dependências Python."""
    zip_sha256 = compute_sha256(zip_path)
    zip_files: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if info.is_dir():
                continue
            raw = zf.read(info.filename)
            file_hash = hashlib.sha256(raw).hexdigest()
            zip_files.append(
                {
                    "type": "file",
                    "name": info.filename,
                    "hashes": [{"alg": "SHA-256", "content": file_hash}],
                    "properties": [{"name": "toolbox:size_bytes", "value": str(info.file_size)}],
                }
            )

    dep_components: list[dict[str, Any]] = []
    for dep in parse_requirements_files(requirements_files or []):
        dep_components.append(
            {
                "type": "library",
                "name": dep["name"],
                "version": dep["version"],
                "purl": f"pkg:pypi/{dep['name'].lower()}@{dep['version']}" if dep["version"] != "unspecified" else f"pkg:pypi/{dep['name'].lower()}",
                "properties": [{"name": "toolbox:source", "value": dep["source"]}],
            }
        )

    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "toolbox-plugins/generate_integrity_artifacts.py",
                        "version": "1.0.0",
                    }
                ]
            },
            "component": {
                "type": "application",
                "name": plugin_id,
                "version": version,
                "hashes": [{"alg": "SHA-256", "content": zip_sha256}],
                "properties": [{"name": "toolbox:artifact", "value": zip_path.name}],
            },
        },
        "components": dep_components + zip_files,
    }


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def format_step_summary(plugin_id: str, version: str, artifacts: list[tuple[str, int, str]]) -> str:
    """Formata resumo Markdown com versão, artefato, tamanho e SHA-256 para GITHUB_STEP_SUMMARY."""
    lines = [
        f"### Integridade da Release — `{plugin_id}` v{version}",
        "",
        "| Artefato | Tamanho | SHA-256 |",
        "|---|---|---|",
    ]
    for name, size, sha in artifacts:
        lines.append(f"| `{name}` | {_format_size(size)} | `{sha}` |")
    lines.append("")
    return "\n".join(lines)


def _append_summary(summary_file: str | None, markdown: str) -> None:
    if not summary_file:
        return
    path = Path(summary_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(markdown + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera SHA256SUMS.txt e sbom.cdx.json para release de plugin.")
    parser.add_argument("--plugin-id", required=True, help="ID do plugin.")
    parser.add_argument("--version", required=True, help="Versão semver do plugin.")
    parser.add_argument("--zip", dest="zip_path", help="Caminho do zip do plugin.")
    parser.add_argument("--out-dir", default="dist", help="Diretório de saída para SHA256SUMS.txt e sbom.cdx.json.")
    parser.add_argument("--plugin-dir", default="", help="Diretório fonte do plugin (para descobrir requirements*.txt).")
    parser.add_argument("--append-artifact", help="Artefato adicional (ex.: .exe) para anexar ao SHA256SUMS.txt.")
    parser.add_argument("--sums-file", help="Caminho explícito do SHA256SUMS.txt (padrão: <out-dir>/SHA256SUMS.txt).")
    parser.add_argument("--summary-file", default="", help="Arquivo opcional (ex.: $GITHUB_STEP_SUMMARY).")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sums_path = Path(args.sums_file) if args.sums_file else out_dir / "SHA256SUMS.txt"

    if args.append_artifact:
        artifact = Path(args.append_artifact)
        if not artifact.is_file():
            print(f"ERRO: artefato não encontrado: {artifact}", file=sys.stderr)
            return 1
        entries = write_sha256sums([artifact], sums_path, merge_existing=True)
        sha = entries[artifact.name]
        summary_md = format_step_summary(args.plugin_id, args.version, [(artifact.name, artifact.stat().st_size, sha)])
        print(summary_md)
        _append_summary(args.summary_file, summary_md)
        return 0

    if not args.zip_path:
        print("ERRO: informe --zip ou --append-artifact.", file=sys.stderr)
        return 1

    zip_path = Path(args.zip_path)
    if not zip_path.is_file():
        print(f"ERRO: zip não encontrado: {zip_path}", file=sys.stderr)
        return 1

    plugin_dir = Path(args.plugin_dir) if args.plugin_dir else Path("plugins") / args.plugin_id
    req_files = discover_plugin_requirements(plugin_dir)
    sbom = build_cyclonedx_sbom(args.plugin_id, args.version, zip_path, req_files)
    sbom_path = out_dir / "sbom.cdx.json"
    sbom_path.write_text(json.dumps(sbom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    entries = write_sha256sums([zip_path], sums_path, merge_existing=False)
    zip_sha = entries[zip_path.name]
    summary_md = format_step_summary(
        args.plugin_id,
        args.version,
        [
            (zip_path.name, zip_path.stat().st_size, zip_sha),
            (sbom_path.name, sbom_path.stat().st_size, compute_sha256(sbom_path)),
        ],
    )
    print(summary_md)
    _append_summary(args.summary_file, summary_md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
