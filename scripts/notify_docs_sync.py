#!/usr/bin/env python3
"""Classifica bump SemVer ou alterações de README e dispara 'plugin-docs-sync' no repo toolbox.

100% Python stdlib — executado por:
- job `notify-docs-sync` em `.github/workflows/release.yml` (modo `release`)
- `.github/workflows/docs-sync-on-readme.yml` (modo `readme-source`)

Secret esperado (opcional, sem falhar o workflow caso ausente):
- TOOLBOX_DOCS_SYNC_TOKEN: PAT fine-grained ou GitHub App token com permissão
  `contents: write` no repositório `rodrigolessadev/toolbox`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

TARGET_REPO = "rodrigolessadev/toolbox"
EVENT_TYPE = "plugin-docs-sync"
ELIGIBLE_BUMPS = {"new", "minor", "major"}
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PLUGIN_README_RE = re.compile(r"^plugins/([a-z0-9][a-z0-9_-]*)/README\.md$")
ZERO_SHA_RE = re.compile(r"^0+$")
REPO_ROOT = Path(__file__).resolve().parent.parent


def parse_semver(version: str) -> tuple[int, int, int]:
    clean = str(version or "").strip()
    if clean.startswith("v") and len(clean) > 1 and clean[1].isdigit():
        clean = clean[1:]
    match = SEMVER_RE.match(clean)
    if not match:
        raise ValueError(f"Versão SemVer inválida: {version!r} (esperado X.Y.Z)")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def classify_bump(previous_version: str | None, current_version: str) -> str:
    """Classifica o bump entre previous_version e current_version."""
    cur = parse_semver(current_version)
    if not previous_version:
        return "new"
    prev = parse_semver(previous_version)
    if cur == prev:
        return "same"
    if cur < prev:
        return "downgrade"
    if cur[0] > prev[0]:
        return "major"
    if cur[1] > prev[1]:
        return "minor"
    return "patch"


def find_previous_tag(tags: list[str], plugin_id: str, current_version: str) -> tuple[str | None, str | None]:
    """Encontra a tag anterior do mesmo plugin ignorando a tag atual e outros plugins."""
    cur_tuple = parse_semver(current_version)
    tag_re = re.compile(rf"^v?{re.escape(plugin_id)}-(\d+\.\d+\.\d+)$")

    candidates: list[tuple[tuple[int, int, int], str, str]] = []
    for raw_tag in tags:
        tag = raw_tag.strip()
        match = tag_re.match(tag)
        if not match:
            continue
        ver_str = match.group(1)
        ver_tuple = parse_semver(ver_str)
        if ver_tuple == cur_tuple:
            continue
        candidates.append((ver_tuple, ver_str, tag))

    if not candidates:
        return None, None

    lower = [c for c in candidates if c[0] < cur_tuple]
    chosen = max(lower, key=lambda item: item[0]) if lower else max(candidates, key=lambda item: item[0])
    return chosen[2], chosen[1]


def list_plugin_tags(plugin_id: str, repo_root: Path = REPO_ROOT) -> list[str]:
    try:
        proc = subprocess.run(
            ["git", "tag", "--list", f"{plugin_id}-*", f"v{plugin_id}-*"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return []
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    except Exception:
        return []


def fetch_github_release_notes(repo: str, tag_name: str, github_token: str = "", timeout: int = 10) -> str:
    """Busca o corpo da release publicada no GitHub (retorna '' se indisponível)."""
    if not repo or not tag_name:
        return ""
    encoded_tag = urllib.parse.quote(tag_name, safe="")
    url = f"https://api.github.com/repos/{repo}/releases/tags/{encoded_tag}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "toolbox-plugins-docs-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data.get("body") or "").strip()
    except Exception:
        return ""


def get_git_commit_notes(
    plugin_id: str,
    current_tag: str,
    previous_tag: str | None,
    repo_root: Path = REPO_ROOT,
) -> str:
    """Fallback de release_notes via git log escopado ao plugin."""
    plugin_rel = f"plugins/{plugin_id}"
    rev_range = f"{previous_tag}..{current_tag}" if previous_tag else current_tag
    cmd = ["git", "log", rev_range, "--no-merges", "--pretty=format:- %s"]
    if not previous_tag:
        cmd.extend(["-n", "15"])
    cmd.extend(["--", plugin_rel])
    try:
        proc = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            return ""
        return proc.stdout.strip()
    except Exception:
        return ""


def build_payload(
    plugin_id: str,
    version: str,
    previous_version: str | None,
    bump_type: str,
    tag_name: str,
    repo: str,
    release_notes: str,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    plugin_dir = (repo_root / "plugins" / plugin_id).resolve()
    plugins_root = (repo_root / "plugins").resolve()
    if plugins_root not in plugin_dir.parents:
        raise ValueError(f"plugin_id inválido (fora de plugins/): {plugin_id!r}")

    manifest_path = plugin_dir / "plugin.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifesto não encontrado: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    readme_path = plugin_dir / "README.md"
    readme_markdown = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""

    return {
        "plugin_id": plugin_id,
        "version": version,
        "previous_version": previous_version or "",
        "bump_type": bump_type,
        "tag_name": tag_name,
        "release_url": f"https://github.com/{repo}/releases/tag/{tag_name}",
        "download_url": f"https://github.com/{repo}/releases/download/{tag_name}/{plugin_id}.zip",
        "manifest": manifest,
        "release_notes": release_notes or "",
        "readme_markdown": readme_markdown,
    }


def load_catalog_map(repo_root: Path = REPO_ROOT) -> dict[str, dict[str, Any]]:
    """Lê catalog.json e indexa entradas por id (retorna {} se ausente)."""
    catalog_path = repo_root / "catalog.json"
    if not catalog_path.is_file():
        return {}
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    entries = data.get("plugins") if isinstance(data, dict) else []
    if not isinstance(entries, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if isinstance(entry, dict):
            pid = str(entry.get("id") or "").strip()
            if pid:
                result[pid] = entry
    return result


def extract_changed_plugin_ids(paths: list[str], repo_root: Path = REPO_ROOT) -> list[str]:
    """Filtra caminhos alterados mantendo apenas plugins/<id>/README.md válidos e existentes."""
    catalog_map = load_catalog_map(repo_root)
    plugins_root = (repo_root / "plugins").resolve()
    seen: set[str] = set()
    selected: list[str] = []
    for raw in paths:
        norm = str(raw or "").replace("\\", "/").strip()
        match = PLUGIN_README_RE.match(norm)
        if not match:
            continue
        plugin_id = match.group(1)
        if plugin_id == "shared" or plugin_id in seen:
            continue
        if catalog_map and plugin_id not in catalog_map:
            continue
        plugin_dir = (repo_root / "plugins" / plugin_id).resolve()
        if plugins_root not in plugin_dir.parents:
            continue
        if not (plugin_dir / "plugin.json").is_file() or not (plugin_dir / "README.md").is_file():
            continue
        seen.add(plugin_id)
        selected.append(plugin_id)
    return selected


def list_changed_readme_files(before: str, after: str, repo_root: Path = REPO_ROOT) -> list[str]:
    """Lista arquivos plugins/*/README.md alterados entre dois commits git."""
    clean_after = (after or "HEAD").strip() or "HEAD"
    clean_before = (before or "").strip()
    if not clean_before or ZERO_SHA_RE.match(clean_before):
        rev_args = [f"{clean_after}~1", clean_after]
    else:
        rev_args = [clean_before, clean_after]
    cmd = ["git", "diff", "--name-only", "--diff-filter=AM", *rev_args, "--", "plugins/*/README.md"]
    try:
        proc = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            return []
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    except Exception:
        return []


def build_readme_sync_payload(
    plugin_id: str,
    repo: str,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Monta client_payload no modo readme_source combinando catalog.json, plugin.json e README.md."""
    plugin_dir = (repo_root / "plugins" / plugin_id).resolve()
    plugins_root = (repo_root / "plugins").resolve()
    if plugins_root not in plugin_dir.parents:
        raise ValueError(f"plugin_id inválido (fora de plugins/): {plugin_id!r}")

    manifest_path = plugin_dir / "plugin.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifesto não encontrado: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    readme_path = plugin_dir / "README.md"
    if not readme_path.is_file():
        raise FileNotFoundError(f"README.md não encontrado: {readme_path}")
    readme_markdown = readme_path.read_text(encoding="utf-8").strip()
    if not readme_markdown:
        raise ValueError(f"README.md vazio: {readme_path}")

    catalog_entry = load_catalog_map(repo_root).get(plugin_id, {})
    merged_manifest = {**manifest, **catalog_entry}
    version = str(merged_manifest.get("version") or "").strip()
    parse_semver(version)

    tag_name = f"{plugin_id}-{version}"
    download_url = str(
        catalog_entry.get("download_url")
        or f"https://github.com/{repo}/releases/download/{tag_name}/{plugin_id}.zip"
    )
    release_url = f"https://github.com/{repo}/releases/tag/{tag_name}"

    return {
        "sync_mode": "readme_source",
        "plugin_id": plugin_id,
        "version": version,
        "previous_version": "",
        "bump_type": "docs",
        "tag_name": tag_name,
        "release_url": release_url,
        "download_url": download_url,
        "manifest": merged_manifest,
        "release_notes": "",
        "readme_markdown": readme_markdown,
    }


def run_readme_sync(
    plugin_ids: list[str],
    repo: str,
    docs_sync_token: str = "",
    repo_root: Path = REPO_ROOT,
    target_repo: str = TARGET_REPO,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Dispara repository_dispatch com sync_mode='readme_source' para cada plugin alterado."""
    results: list[dict[str, Any]] = []
    dispatched_count = 0

    if not plugin_ids:
        print("Nenhum plugins/<id>/README.md elegível para sincronização.")
        return {"results": results, "dispatched_count": 0}

    token = (docs_sync_token or "").strip()
    for plugin_id in plugin_ids:
        payload = build_readme_sync_payload(plugin_id=plugin_id, repo=repo, repo_root=repo_root)
        version = payload["version"]

        if dry_run:
            print(f"Dry-run ativo (readme_source): {plugin_id} v{version}.")
            results.append({"plugin_id": plugin_id, "dispatched": False, "reason": "dry_run", "payload": payload})
            continue

        if not token:
            print(
                "::warning::Secret TOOLBOX_DOCS_SYNC_TOKEN não configurado; "
                f"evento '{EVENT_TYPE}' (readme_source) para {target_repo} ({plugin_id} v{version}) não foi enviado."
            )
            results.append({"plugin_id": plugin_id, "dispatched": False, "reason": "missing_token"})
            continue

        ok, detail = send_repository_dispatch(token, payload, target_repo=target_repo)
        if ok:
            print(f"Evento '{EVENT_TYPE}' (readme_source) enviado para {target_repo}: {plugin_id} v{version} ({detail}).")
            dispatched_count += 1
            results.append({"plugin_id": plugin_id, "dispatched": True, "reason": detail})
        else:
            print(
                f"::warning::Falha ao enviar evento '{EVENT_TYPE}' (readme_source) para {target_repo} "
                f"({plugin_id}: {detail}). O workflow não será interrompido."
            )
            results.append({"plugin_id": plugin_id, "dispatched": False, "reason": f"dispatch_error: {detail}"})

    return {"results": results, "dispatched_count": dispatched_count}


def send_repository_dispatch(
    token: str,
    client_payload: dict[str, Any],
    target_repo: str = TARGET_REPO,
    event_type: str = EVENT_TYPE,
    timeout: int = 15,
) -> tuple[bool, str]:
    url = f"https://api.github.com/repos/{target_repo}/dispatches"
    body = json.dumps({"event_type": event_type, "client_payload": client_payload}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "toolbox-plugins-docs-sync",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 204)
            return True, f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTPError {exc.code}: {exc.reason}"
    except Exception as exc:
        return False, str(exc)


def run_notify(
    plugin_id: str,
    version: str,
    tag_name: str,
    repo: str,
    docs_sync_token: str = "",
    github_token: str = "",
    repo_root: Path = REPO_ROOT,
    tags_override: list[str] | None = None,
    release_notes_override: str | None = None,
    target_repo: str = TARGET_REPO,
    dry_run: bool = False,
) -> dict[str, Any]:
    tags = tags_override if tags_override is not None else list_plugin_tags(plugin_id, repo_root=repo_root)
    previous_tag, previous_version = find_previous_tag(tags, plugin_id, version)
    bump_type = classify_bump(previous_version, version)

    print(
        f"Sync docs check: plugin={plugin_id} tag={tag_name} "
        f"previous={previous_version or 'none'} bump={bump_type}"
    )

    if bump_type not in ELIGIBLE_BUMPS:
        print(f"Bump '{bump_type}' não dispara sincronização de documentação.")
        return {
            "dispatched": False,
            "reason": "bump_not_eligible",
            "bump_type": bump_type,
            "previous_version": previous_version or "",
            "version": version,
        }

    if release_notes_override is not None:
        release_notes = release_notes_override
    else:
        release_notes = fetch_github_release_notes(repo, tag_name, github_token=github_token)
        if not release_notes:
            release_notes = get_git_commit_notes(plugin_id, tag_name, previous_tag, repo_root=repo_root)

    payload = build_payload(
        plugin_id=plugin_id,
        version=version,
        previous_version=previous_version,
        bump_type=bump_type,
        tag_name=tag_name,
        repo=repo,
        release_notes=release_notes,
        repo_root=repo_root,
    )

    if dry_run:
        print("Dry-run ativo: payload montado sem envio.")
        return {
            "dispatched": False,
            "reason": "dry_run",
            "bump_type": bump_type,
            "previous_version": previous_version or "",
            "version": version,
            "payload": payload,
        }

    token = (docs_sync_token or "").strip()
    if not token:
        print(
            "::warning::Secret TOOLBOX_DOCS_SYNC_TOKEN não configurado; "
            f"evento '{EVENT_TYPE}' para {target_repo} ({plugin_id} v{version}) não foi enviado."
        )
        return {
            "dispatched": False,
            "reason": "missing_token",
            "bump_type": bump_type,
            "previous_version": previous_version or "",
            "version": version,
        }

    ok, detail = send_repository_dispatch(token, payload, target_repo=target_repo)
    if ok:
        print(f"Evento '{EVENT_TYPE}' enviado para {target_repo} ({detail}).")
        return {
            "dispatched": True,
            "reason": detail,
            "bump_type": bump_type,
            "previous_version": previous_version or "",
            "version": version,
        }

    print(
        f"::warning::Falha ao enviar evento '{EVENT_TYPE}' para {target_repo} "
        f"({detail}). O release do plugin não será interrompido."
    )
    return {
        "dispatched": False,
        "reason": f"dispatch_error: {detail}",
        "bump_type": bump_type,
        "previous_version": previous_version or "",
        "version": version,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classifica bump ou mudanças de README e dispara plugin-docs-sync no repo toolbox.")
    parser.add_argument("--mode", choices=["release", "readme-source"], default="release")
    parser.add_argument("--plugin-id", default=os.environ.get("PLUGIN_ID", ""))
    parser.add_argument("--version", default=os.environ.get("PLUGIN_VERSION", ""))
    parser.add_argument("--tag-name", default=os.environ.get("TAG_NAME", ""))
    parser.add_argument("--before", default=os.environ.get("GIT_BEFORE", ""))
    parser.add_argument("--after", default=os.environ.get("GIT_AFTER", "HEAD"))
    parser.add_argument("--changed-files", nargs="*", default=None)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "rodrigolessadev/toolbox-plugins"))
    parser.add_argument("--target-repo", default=TARGET_REPO)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.mode == "readme-source":
        raw_pid = str(args.plugin_id or "").strip()
        if raw_pid == "all":
            catalog_map = load_catalog_map(REPO_ROOT)
            plugin_ids = extract_changed_plugin_ids(
                [f"plugins/{pid}/README.md" for pid in catalog_map],
                repo_root=REPO_ROOT,
            )
        elif raw_pid:
            plugin_ids = extract_changed_plugin_ids([f"plugins/{raw_pid}/README.md"], repo_root=REPO_ROOT)
            if not plugin_ids:
                print(f"ERRO: plugin_id inválido ou README.md ausente: {raw_pid!r}", file=sys.stderr)
                return 1
        elif args.changed_files is not None:
            plugin_ids = extract_changed_plugin_ids(args.changed_files, repo_root=REPO_ROOT)
        else:
            changed = list_changed_readme_files(args.before, args.after, repo_root=REPO_ROOT)
            plugin_ids = extract_changed_plugin_ids(changed, repo_root=REPO_ROOT)

        run_readme_sync(
            plugin_ids=plugin_ids,
            repo=args.repo,
            docs_sync_token=os.environ.get("TOOLBOX_DOCS_SYNC_TOKEN", ""),
            repo_root=REPO_ROOT,
            target_repo=args.target_repo,
            dry_run=bool(args.dry_run),
        )
        return 0

    if not args.plugin_id or not args.version:
        print("ERRO: PLUGIN_ID e PLUGIN_VERSION são obrigatórios.", file=sys.stderr)
        return 1

    tag_name = args.tag_name or f"{args.plugin_id}-{args.version}"
    run_notify(
        plugin_id=args.plugin_id,
        version=args.version,
        tag_name=tag_name,
        repo=args.repo,
        docs_sync_token=os.environ.get("TOOLBOX_DOCS_SYNC_TOKEN", ""),
        github_token=os.environ.get("GITHUB_TOKEN", ""),
        target_repo=args.target_repo,
        dry_run=bool(args.dry_run),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
