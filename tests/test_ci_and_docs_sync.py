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
