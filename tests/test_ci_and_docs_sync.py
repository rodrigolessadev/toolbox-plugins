"""Testes para scripts/validate_catalog.py, scripts/notify_docs_sync.py e workflows CI/Release."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).parent.parent


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"test_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validate_catalog_mod = _load_script("validate_catalog")
notify_docs_sync_mod = _load_script("notify_docs_sync")
integrity_mod = _load_script("generate_integrity_artifacts")


def _write_plugin_fixture(tmp_path: Path, plugin_id: str, manifest: dict, readme: str | None = None) -> None:
    pdir = tmp_path / "plugins" / plugin_id
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if readme is not None:
        (pdir / "README.md").write_text(readme, encoding="utf-8")


# ─────────────────────── validate_catalog.py ───────────────────────

def test_real_catalog_parity_is_valid():
    errors = validate_catalog_mod.validate_catalog(ROOT / "catalog.json", ROOT / "plugins")
    assert errors == [], f"Divergências inesperadas no catalog.json real: {errors}"


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("version", "9.9.9"),
        ("name", "Nome Diferente"),
        ("icon", "outro-icone"),
        ("min_toolbox_version", "9.0.0"),
    ],
)
def test_validate_catalog_detects_field_divergence(tmp_path: Path, field: str, bad_value: str):
    manifest = {
        "id": "demo",
        "name": "Demo Plugin",
        "description": "Descrição válida.",
        "version": "1.2.0",
        "icon": "code",
        "min_toolbox_version": "1.37.0",
    }
    _write_plugin_fixture(tmp_path, "demo", manifest)
    cat_entry = dict(manifest)
    cat_entry["download_url"] = "https://github.com/org/repo/releases/download/demo-1.2.0/demo.zip"
    cat_entry[field] = bad_value
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(json.dumps({"plugins": [cat_entry]}), encoding="utf-8")

    errors = validate_catalog_mod.validate_catalog(cat_path, tmp_path / "plugins")
    assert any(field in err and "demo" in err for err in errors)


def test_validate_catalog_detects_empty_description_and_bad_url(tmp_path: Path):
    manifest = {
        "id": "demo",
        "name": "Demo",
        "description": "   ",
        "version": "1.0.0",
        "icon": "code",
        "min_toolbox_version": "1.37.0",
    }
    _write_plugin_fixture(tmp_path, "demo", manifest)
    cat_entry = dict(manifest)
    cat_entry["download_url"] = "http://inseguro.example/demo.zip"
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(json.dumps({"plugins": [cat_entry, cat_entry]}), encoding="utf-8")

    errors = validate_catalog_mod.validate_catalog(cat_path, tmp_path / "plugins")
    joined = "\n".join(errors)
    assert "ID duplicado" in joined
    assert "download_url" in joined
    assert "description" in joined


# ─────────────────────── notify_docs_sync.py ───────────────────────

@pytest.mark.parametrize(
    "prev,curr,expected",
    [
        (None, "1.0.0", "new"),
        ("1.0.0", "2.0.0", "major"),
        ("1.2.3", "1.3.0", "minor"),
        ("1.2.3", "1.2.4", "patch"),
        ("1.2.3", "1.2.3", "same"),
        ("2.0.0", "1.9.9", "downgrade"),
    ],
)
def test_classify_bump(prev, curr, expected):
    assert notify_docs_sync_mod.classify_bump(prev, curr) == expected


def test_find_previous_tag_ignores_other_plugins_and_current():
    tags = [
        "foo-1.0.0",
        "foo-1.2.0",
        "foo-1.3.0",  # current
        "foo-bar-9.9.9",  # outro plugin com prefixo parecido
        "foo-invalid-tag",
        "v1.37.0",
    ]
    prev_tag, prev_ver = notify_docs_sync_mod.find_previous_tag(tags, "foo", "1.3.0")
    assert prev_tag == "foo-1.2.0"
    assert prev_ver == "1.2.0"

    assert notify_docs_sync_mod.find_previous_tag(["foo-1.0.0"], "foo", "1.0.0") == (None, None)


def test_patch_bump_does_not_dispatch(tmp_path: Path):
    _write_plugin_fixture(tmp_path, "stract-json", {"name": "Stract JSON", "version": "2.0.1"})
    with patch.object(notify_docs_sync_mod, "send_repository_dispatch") as mock_send:
        res = notify_docs_sync_mod.run_notify(
            plugin_id="stract-json",
            version="2.0.1",
            tag_name="stract-json-2.0.1",
            repo="rodrigolessadev/toolbox-plugins",
            docs_sync_token="fake-token",
            repo_root=tmp_path,
            tags_override=["stract-json-2.0.0", "stract-json-2.0.1"],
            release_notes_override="- fix typo",
        )
    assert res["dispatched"] is False
    assert res["bump_type"] == "patch"
    mock_send.assert_not_called()


def test_missing_token_warns_without_failing(tmp_path: Path, capsys):
    _write_plugin_fixture(tmp_path, "stract-json", {"name": "Stract JSON", "version": "2.0.0"})
    res = notify_docs_sync_mod.run_notify(
        plugin_id="stract-json",
        version="2.0.0",
        tag_name="stract-json-2.0.0",
        repo="rodrigolessadev/toolbox-plugins",
        docs_sync_token="",
        repo_root=tmp_path,
        tags_override=["stract-json-1.2.0", "stract-json-2.0.0"],
        release_notes_override="- Novo editor",
    )
    out = capsys.readouterr().out
    assert res["dispatched"] is False
    assert res["reason"] == "missing_token"
    assert "::warning::" in out
    assert "TOOLBOX_DOCS_SYNC_TOKEN" in out


def test_minor_major_new_dispatch_with_and_without_readme(tmp_path: Path):
    _write_plugin_fixture(
        tmp_path,
        "stract-json",
        {"name": "Stract JSON", "version": "2.0.0", "description": "Editor JSON"},
        readme=None,  # sem README.md
    )
    captured = {}

    def _fake_urlopen(req, timeout=15):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        resp = MagicMock()
        resp.status = 204
        resp.__enter__.return_value = resp
        return resp

    with patch.object(notify_docs_sync_mod.urllib.request, "urlopen", side_effect=_fake_urlopen):
        res = notify_docs_sync_mod.run_notify(
            plugin_id="stract-json",
            version="2.0.0",
            tag_name="stract-json-2.0.0",
            repo="rodrigolessadev/toolbox-plugins",
            docs_sync_token="ghp_test",
            repo_root=tmp_path,
            tags_override=["stract-json-1.2.0", "stract-json-2.0.0"],
            release_notes_override="## Novidades\n- Tudo novo",
        )

    assert res["dispatched"] is True
    assert captured["url"] == "https://api.github.com/repos/rodrigolessadev/toolbox/dispatches"
    assert captured["auth"] == "Bearer ghp_test"
    assert captured["body"]["event_type"] == "plugin-docs-sync"
    cp = captured["body"]["client_payload"]
    assert cp["plugin_id"] == "stract-json"
    assert cp["previous_version"] == "1.2.0"
    assert cp["bump_type"] == "major"
    assert cp["readme_markdown"] == ""
    assert cp["manifest"]["name"] == "Stract JSON"
    assert "Tudo novo" in cp["release_notes"]


def test_build_payload_includes_readme_when_present(tmp_path: Path):
    _write_plugin_fixture(
        tmp_path,
        "office-viewer",
        {"name": "Office Viewer", "version": "1.0.0"},
        readme="# Office Viewer\n\nSuporte XLSX.",
    )
    cp = notify_docs_sync_mod.build_payload(
        plugin_id="office-viewer",
        version="1.0.0",
        previous_version=None,
        bump_type="new",
        tag_name="office-viewer-1.0.0",
        repo="rodrigolessadev/toolbox-plugins",
        release_notes="Primeira release",
        repo_root=tmp_path,
    )
    assert cp["readme_markdown"] == "# Office Viewer\n\nSuporte XLSX."
    assert cp["previous_version"] == ""
    assert cp["release_url"].endswith("/office-viewer-1.0.0")
    assert cp["download_url"].endswith("/office-viewer.zip")


# ─────────────────────── Workflows YAML ───────────────────────

def test_ci_and_release_workflows_structure():
    ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "python scripts/validate_catalog.py" in ci_text

    rel_text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "permissions: {}" in rel_text
    assert "notify-docs-sync:" in rel_text
    assert "needs: build" in rel_text
    assert "fetch-depth: 0" in rel_text
    assert "contents: read" in rel_text
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in rel_text
    assert "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0" in rel_text
    assert "python scripts/notify_docs_sync.py" in rel_text
    assert "TOOLBOX_DOCS_SYNC_TOKEN" in rel_text
    assert "python scripts/generate_integrity_artifacts.py" in rel_text
    assert "dist/SHA256SUMS.txt" in rel_text
    assert "dist/sbom.cdx.json" in rel_text
    assert "GITHUB_STEP_SUMMARY" in rel_text

    # Garante que toda GitHub Action usada nos workflows está pinada por SHA completo (40 hex)
    import re
    uses_re = re.compile(r"uses:\s*([^\s#]+)")
    for wf_name in ("ci.yml", "release.yml"):
        wf_text = (ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
        for ref in uses_re.findall(wf_text):
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", ref), f"Action não pinada por SHA em {wf_name}: {ref}"


# ─────────────────────── Issue #372: SHA-256 & SBOM ───────────────────────

@pytest.mark.parametrize(
    "sha_value,should_pass",
    [
        ("a" * 64, True),
        ("0123456789abcdef" * 4, True),
        ("", True),
        (None, True),
        ("A" * 64, False),  # uppercase proibido
        ("abc123", False),  # curto demais
        ("z" * 64, False),  # não-hex
        (12345, False),     # não-string
    ],
)
def test_validate_catalog_sha256_format(tmp_path: Path, sha_value, should_pass: bool):
    manifest = {
        "id": "demo",
        "name": "Demo",
        "description": "Descrição válida.",
        "version": "1.0.0",
        "icon": "code",
        "min_toolbox_version": "1.37.0",
    }
    _write_plugin_fixture(tmp_path, "demo", manifest)
    cat_entry = dict(manifest)
    cat_entry["download_url"] = "https://github.com/org/repo/releases/download/demo-1.0.0/demo.zip"
    cat_entry["sha256"] = sha_value
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(json.dumps({"plugins": [cat_entry]}), encoding="utf-8")

    errors = validate_catalog_mod.validate_catalog(cat_path, tmp_path / "plugins")
    if should_pass:
        assert errors == []
    else:
        assert any("sha256" in err for err in errors)


def test_generate_integrity_artifacts_zip_merge_exe_and_sbom(tmp_path: Path):
    import zipfile

    plugin_dir = tmp_path / "plugins" / "logon-aws"
    pkg_dir = plugin_dir / "packaging"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "requirements-standalone.txt").write_text(
        "# comentário\nboto3>=1.35,<2\npywebview==5.4\n-r base.txt\n",
        encoding="utf-8",
    )

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    zip_path = dist_dir / "logon-aws.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("main.py", "print('ok')\n")
        zf.writestr("plugin.json", '{"name":"Logon AWS","version":"1.7.2"}')

    summary_file = tmp_path / "step_summary.md"
    rc = integrity_mod.main([
        "--plugin-id", "logon-aws",
        "--version", "1.7.2",
        "--zip", str(zip_path),
        "--out-dir", str(dist_dir),
        "--plugin-dir", str(plugin_dir),
        "--summary-file", str(summary_file),
    ])
    assert rc == 0

    sums_path = dist_dir / "SHA256SUMS.txt"
    sbom_path = dist_dir / "sbom.cdx.json"
    assert sums_path.is_file()
    assert sbom_path.is_file()

    sums = integrity_mod.parse_existing_sha256sums(sums_path)
    assert sums["logon-aws.zip"] == integrity_mod.compute_sha256(zip_path)

    sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
    assert sbom["bomFormat"] == "CycloneDX"
    assert sbom["specVersion"] == "1.5"
    assert sbom["metadata"]["component"]["name"] == "logon-aws"
    assert sbom["metadata"]["component"]["version"] == "1.7.2"
    assert sbom["metadata"]["component"]["hashes"][0]["content"] == sums["logon-aws.zip"]
    comp_names = {c["name"] for c in sbom["components"]}
    assert "boto3" in comp_names
    assert "pywebview" in comp_names
    assert "main.py" in comp_names
    assert "plugin.json" in comp_names

    # Merge do instalador .exe (como no job build-standalone-windows)
    exe_path = tmp_path / "LogonAWS-Setup-1.7.2.exe"
    exe_path.write_bytes(b"MZ_FAKE_INSTALLER")
    rc2 = integrity_mod.main([
        "--plugin-id", "logon-aws",
        "--version", "1.7.2",
        "--append-artifact", str(exe_path),
        "--sums-file", str(sums_path),
        "--summary-file", str(summary_file),
    ])
    assert rc2 == 0

    merged_sums = integrity_mod.parse_existing_sha256sums(sums_path)
    assert merged_sums["logon-aws.zip"] == integrity_mod.compute_sha256(zip_path)
    assert merged_sums["LogonAWS-Setup-1.7.2.exe"] == integrity_mod.compute_sha256(exe_path)

    summary_text = summary_file.read_text(encoding="utf-8")
    assert "logon-aws.zip" in summary_text
    assert "LogonAWS-Setup-1.7.2.exe" in summary_text
    assert "sbom.cdx.json" in summary_text
    assert merged_sums["logon-aws.zip"] in summary_text


# ─────────────────────── Issue #374: README Single Source of Truth ───────────────────────

def test_all_catalog_plugins_have_valid_readme_without_frontmatter():
    catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    plugin_ids = [entry["id"] for entry in catalog["plugins"]]
    assert len(plugin_ids) == 9

    for pid in plugin_ids:
        readme_path = ROOT / "plugins" / pid / "README.md"
        assert readme_path.is_file(), f"README.md ausente para o plugin {pid}"
        text = readme_path.read_text(encoding="utf-8").strip()
        assert len(text) > 100, f"README.md muito curto para {pid}"
        assert not text.startswith("---\n"), f"README.md de {pid} não deve conter YAML frontmatter"
        assert text.startswith("# "), f"README.md de {pid} deve iniciar com título H1"


def test_root_readme_lists_all_plugins_with_links_and_active_pytest_markers():
    catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")

    for entry in catalog["plugins"]:
        pid = entry["id"]
        assert f"plugins/{pid}/README.md" in root_readme, f"Link para plugins/{pid}/README.md ausente no README.md raiz"
        assert f"`{pid}`" in root_readme, f"ID `{pid}` ausente na tabela do README.md raiz"

    assert "pytest -m safe" not in root_readme
    assert "pytest -m calc_jornadas" not in root_readme
    assert "pytest -m stract_json -v" in root_readme
    assert "pytest -m logon_aws -v" in root_readme


def test_extract_changed_plugin_ids_filters_invalid_entries(tmp_path: Path):
    _write_plugin_fixture(tmp_path, "stract-json", {"name": "Stract JSON", "version": "2.3.0"}, readme="# Stract JSON\n\nOK.")
    _write_plugin_fixture(tmp_path, "office-viewer", {"name": "Office Viewer", "version": "1.0.0"}, readme="# Office Viewer\n\nOK.")
    _write_plugin_fixture(tmp_path, "orphan", {"name": "Orphan", "version": "1.0.0"}, readme="# Orphan\n\nOK.")
    (tmp_path / "plugins" / "shared").mkdir(parents=True)
    (tmp_path / "plugins" / "shared" / "README.md").write_text("# Shared", encoding="utf-8")
    (tmp_path / "catalog.json").write_text(
        json.dumps({"plugins": [{"id": "stract-json"}, {"id": "office-viewer"}]}),
        encoding="utf-8",
    )

    changed = [
        "plugins/stract-json/README.md",
        "plugins/stract-json/README.md",  # duplicado
        "plugins/office-viewer/README.md",
        "plugins/orphan/README.md",  # fora do catalog.json
        "plugins/shared/README.md",  # pasta compartilhada
        "plugins/stract-json/ui/README.md",  # subpasta ignorada
        "plugins/../README.md",  # traversal
        "README.md",
    ]
    assert notify_docs_sync_mod.extract_changed_plugin_ids(changed, repo_root=tmp_path) == [
        "stract-json",
        "office-viewer",
    ]


def test_readme_source_sync_payload_and_dispatch(tmp_path: Path, capsys):
    _write_plugin_fixture(
        tmp_path,
        "logon-aws",
        {"name": "Logon AWS", "version": "1.7.2", "icon": "cloud-cog"},
        readme="# Logon AWS\n\nConteúdo canônico.",
    )
    (tmp_path / "catalog.json").write_text(
        json.dumps({
            "plugins": [{
                "id": "logon-aws",
                "name": "Logon AWS & Port Forwarding",
                "version": "1.7.2",
                "tags": ["aws", "ssm"],
                "command": "logon-aws",
                "download_url": "https://github.com/rodrigolessadev/toolbox-plugins/releases/download/logon-aws-1.7.2/logon-aws.zip",
            }]
        }),
        encoding="utf-8",
    )

    # Sem token -> emite ::warning:: sem falhar
    res_warn = notify_docs_sync_mod.run_readme_sync(
        plugin_ids=["logon-aws"],
        repo="rodrigolessadev/toolbox-plugins",
        docs_sync_token="",
        repo_root=tmp_path,
    )
    out = capsys.readouterr().out
    assert res_warn["dispatched_count"] == 0
    assert res_warn["results"][0]["reason"] == "missing_token"
    assert "::warning::" in out

    # Com token -> envia sync_mode='readme_source' e manifest mesclado com catalog.json
    captured = {}

    def _fake_urlopen(req, timeout=15):
        captured["body"] = json.loads(req.data.decode("utf-8"))
        resp = MagicMock()
        resp.status = 204
        resp.__enter__.return_value = resp
        return resp

    with patch.object(notify_docs_sync_mod.urllib.request, "urlopen", side_effect=_fake_urlopen):
        res_ok = notify_docs_sync_mod.run_readme_sync(
            plugin_ids=["logon-aws"],
            repo="rodrigolessadev/toolbox-plugins",
            docs_sync_token="ghp_test",
            repo_root=tmp_path,
        )

    assert res_ok["dispatched_count"] == 1
    assert captured["body"]["event_type"] == "plugin-docs-sync"
    cp = captured["body"]["client_payload"]
    assert cp["sync_mode"] == "readme_source"
    assert cp["plugin_id"] == "logon-aws"
    assert cp["version"] == "1.7.2"
    assert cp["bump_type"] == "docs"
    assert cp["release_notes"] == ""
    assert cp["readme_markdown"] == "# Logon AWS\n\nConteúdo canônico."
    assert cp["manifest"]["tags"] == ["aws", "ssm"]
    assert cp["manifest"]["command"] == "logon-aws"


def test_docs_sync_on_readme_workflow_structure_and_sha_pinning():
    import re

    wf_path = ROOT / ".github" / "workflows" / "docs-sync-on-readme.yml"
    assert wf_path.is_file()
    wf_text = wf_path.read_text(encoding="utf-8")
    assert "plugins/*/README.md" in wf_text
    assert "contents: read" in wf_text
    assert "python scripts/notify_docs_sync.py --mode readme-source" in wf_text
    assert "TOOLBOX_DOCS_SYNC_TOKEN" in wf_text

    uses_re = re.compile(r"uses:\s*([^\s#]+)")
    refs = uses_re.findall(wf_text)
    assert len(refs) == 2
    for ref in refs:
        assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", ref), f"Action não pinada por SHA em docs-sync-on-readme.yml: {ref}"


# ─────────────────────── Issue #384: SHA-256 obrigatório no catalog.json ───────────────────────

def test_real_catalog_has_valid_sha256_for_all_plugins_and_ci_enforces_it():
    errors = validate_catalog_mod.validate_catalog(
        ROOT / "catalog.json",
        ROOT / "plugins",
        require_sha256=True,
    )
    assert errors == [], f"catalog.json real sem sha256 válido: {errors}"

    ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "python scripts/validate_catalog.py --require-sha256" in ci_text


@pytest.mark.parametrize("bad_sha", [None, "", "absent"])
def test_validate_catalog_require_sha256_rejects_missing_or_empty(tmp_path: Path, bad_sha):
    manifest = {
        "id": "demo",
        "name": "Demo",
        "description": "Descrição válida.",
        "version": "1.0.0",
        "icon": "code",
        "min_toolbox_version": "1.37.0",
    }
    _write_plugin_fixture(tmp_path, "demo", manifest)
    cat_entry = dict(manifest)
    cat_entry["download_url"] = "https://github.com/org/repo/releases/download/demo-1.0.0/demo.zip"
    if bad_sha != "absent":
        cat_entry["sha256"] = bad_sha
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(json.dumps({"plugins": [cat_entry]}), encoding="utf-8")

    errors = validate_catalog_mod.validate_catalog(cat_path, tmp_path / "plugins", require_sha256=True)
    assert any("sha256" in err and "obrigatório" in err for err in errors)


# ─────────────────────── Issue #391: Auto-update sha256 em catalog.json ───────────────────────

def test_update_catalog_sha256_lifecycle_and_guards(tmp_path: Path):
    update_mod = _load_script("update_catalog_sha256")

    cat_path = tmp_path / "catalog.json"
    initial = {
        "version": "1.3.0",
        "plugins": [
            {
                "id": "markdown-viewer",
                "name": "Visualizador de Markdown",
                "version": "1.19.0",
                "sha256": "a" * 64,
                "tags": ["markdown"],
            },
            {
                "id": "office-viewer",
                "name": "Visualizador de Documentos",
                "version": "1.1.0",
                "sha256": "b" * 64,
            },
        ],
    }
    cat_path.write_text(json.dumps(initial, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 1. Atualização válida quando id e version coincidem
    new_sha = "0123456789abcdef" * 4
    res = update_mod.update_catalog_sha256(cat_path, "markdown-viewer", "1.19.0", new_sha)
    assert res["updated"] is True
    assert res["reason"] == "updated"
    loaded = json.loads(cat_path.read_text(encoding="utf-8"))
    assert loaded["plugins"][0]["sha256"] == new_sha
    assert loaded["plugins"][0]["tags"] == ["markdown"]  # preserva demais chaves
    assert loaded["plugins"][1]["sha256"] == "b" * 64  # não toca outro plugin

    # 2. Idempotência: mesmo hash não altera nem marca updated
    res_same = update_mod.update_catalog_sha256(cat_path, "markdown-viewer", "1.19.0", new_sha)
    assert res_same["updated"] is False
    assert res_same["reason"] == "unchanged"

    # 3. Guarda de versão: release antiga não sobrescreve versão mais nova
    res_mismatch = update_mod.update_catalog_sha256(cat_path, "markdown-viewer", "1.18.1", "c" * 64)
    assert res_mismatch["updated"] is False
    assert res_mismatch["reason"] == "version_mismatch"
    assert json.loads(cat_path.read_text(encoding="utf-8"))["plugins"][0]["sha256"] == new_sha

    # 4. Plugin ausente não quebra
    res_missing = update_mod.update_catalog_sha256(cat_path, "novo-plugin", "1.0.0", "d" * 64)
    assert res_missing["updated"] is False
    assert res_missing["reason"] == "plugin_not_found"

    # 5. Rejeita SHA-256 inválido
    for bad in ("A" * 64, "1234", "z" * 64, ""):
        with pytest.raises(ValueError):
            update_mod.update_catalog_sha256(cat_path, "markdown-viewer", "1.19.0", bad)

    # 6. Leitura de SHA256SUMS.txt
    sums_path = tmp_path / "SHA256SUMS.txt"
    sums_path.write_text(f"{new_sha}  markdown-viewer.zip\n", encoding="utf-8")
    assert update_mod.read_sha256_from_sums_file(sums_path, "markdown-viewer.zip") == new_sha


def test_release_workflow_updates_catalog_sha256_safely():
    import re

    rel_text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "zip_sha256: ${{ steps.integrity.outputs.zip_sha256 }}" in rel_text
    assert "update-catalog-sha256:" in rel_text
    assert "group: catalog-sha256-sync" in rel_text
    assert "cancel-in-progress: false" in rel_text
    assert "ref: main" in rel_text
    assert "permissions:\n      contents: write" in rel_text
    assert "python scripts/update_catalog_sha256.py" in rel_text
    assert "[skip ci]" in rel_text
    assert "git pull --rebase origin main" in rel_text

    assert "softprops/action-gh-release" not in rel_text
    assert 'gh release create "$TAG_NAME"' in rel_text
    assert 'gh release upload "$TAG_NAME" --repo "$GITHUB_REPOSITORY" --clobber' in rel_text
    assert "gh release upload $env:TAG_NAME --repo $env:GITHUB_REPOSITORY --clobber" in rel_text

    uses_re = re.compile(r"uses:\s*([^\s#]+)")
    refs = uses_re.findall(rel_text)
    assert len(refs) == 8
    for ref in refs:
        assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", ref), f"Action não pinada por SHA em release.yml: {ref}"
