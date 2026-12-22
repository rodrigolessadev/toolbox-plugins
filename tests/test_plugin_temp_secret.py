"""Testes unitários e de segurança para o plugin temp-secret (Issue #301)."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "temp-secret"

_domain_spec = importlib.util.spec_from_file_location("temp_secret_domain", PLUGIN_DIR / "domain.py")
ts_domain = importlib.util.module_from_spec(_domain_spec)
sys.modules["temp_secret_domain"] = ts_domain
_domain_spec.loader.exec_module(ts_domain)


def _fake_protect(raw: bytes) -> bytes:
    """Protetor reversível determinístico para testes agnósticos de SO."""
    return b"FAKE:" + bytes(b ^ 0x5A for b in raw)


def _fake_unprotect(wrapped: bytes) -> bytes:
    assert wrapped.startswith(b"FAKE:")
    return bytes(b ^ 0x5A for b in wrapped[5:])


def test_encrypt_decrypt_structured_roundtrip() -> None:
    payload = {
        "mode": "structured",
        "cliente": "Acme Corp",
        "ambiente": "PROD",
        "url": "https://app.acme.example",
        "usuario": "suporte@acme",
        "senha": "S3nhaSuperSecreta!@#",
        "notas": "Expiração após chamado",
    }
    envelope = ts_domain.encrypt_secret_payload(payload, key_protector=_fake_protect)
    assert envelope["schema_version"] == 1
    assert envelope["algorithm"] == "AES-256-GCM"
    assert envelope["key_protection"] == "WIN-DPAPI-USER"
    serialized = json.dumps(envelope)
    assert "S3nhaSuperSecreta!@#" not in serialized
    assert "suporte@acme" not in serialized

    decrypted = ts_domain.decrypt_secret_payload(envelope, key_unprotector=_fake_unprotect)
    assert decrypted["mode"] == "structured"
    assert decrypted["cliente"] == "Acme Corp"
    assert decrypted["senha"] == "S3nhaSuperSecreta!@#"


def test_encrypt_decrypt_free_text_roundtrip() -> None:
    payload = {"mode": "free_text", "raw_text": "user: admin\npass: 123456\n"}
    envelope = ts_domain.encrypt_secret_payload(payload, key_protector=_fake_protect)
    decrypted = ts_domain.decrypt_secret_payload(envelope, key_unprotector=_fake_unprotect)
    assert decrypted["mode"] == "free_text"
    assert decrypted["raw_text"] == "user: admin\npass: 123456\n"


def test_decrypt_rejects_tampered_ciphertext() -> None:
    envelope = ts_domain.encrypt_secret_payload(
        {"mode": "structured", "usuario": "u", "senha": "p"},
        key_protector=_fake_protect,
    )
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext"]))
    raw_ct[0] ^= 0xFF
    envelope["ciphertext"] = base64.b64encode(bytes(raw_ct)).decode("ascii")

    with pytest.raises(ts_domain.InvalidSecretEnvelopeError):
        ts_domain.decrypt_secret_payload(envelope, key_unprotector=_fake_unprotect)


def test_decrypt_rejects_invalid_schema_and_algorithm() -> None:
    with pytest.raises(ts_domain.InvalidSecretEnvelopeError):
        ts_domain.decrypt_secret_payload({"schema_version": 99}, key_unprotector=_fake_unprotect)

    with pytest.raises(ts_domain.InvalidSecretEnvelopeError):
        ts_domain.decrypt_secret_payload(
            {"schema_version": 1, "algorithm": "AES-128-CBC", "key_protection": "WIN-DPAPI-USER"},
            key_unprotector=_fake_unprotect,
        )


def test_save_load_preserves_mtime_and_is_atomic(tmp_path: Path) -> None:
    folder = tmp_path / "cliente_ticket_123"
    folder.mkdir()

    saved = ts_domain.save_secret_file(
        folder,
        {"mode": "structured", "usuario": "admin", "senha": "topsecret-value"},
        key_protector=_fake_protect,
    )
    assert saved.name == "secret.enc"
    assert "topsecret-value" not in saved.read_text(encoding="utf-8")
    assert not list(folder.glob("*.tmp"))

    # Fixa mtime antigo no arquivo e na pasta
    old_ts = 1_700_000_000.0
    os.utime(saved, (old_ts, old_ts))
    os.utime(folder, (old_ts, old_ts))

    file_mtime_before = saved.stat().st_mtime
    folder_mtime_before = folder.stat().st_mtime

    info = ts_domain.inspect_evidence_folder(folder)
    assert info["has_secret"] is True
    assert info["status"] == "protected"

    loaded = ts_domain.load_secret_file(folder, key_unprotector=_fake_unprotect)
    assert loaded["senha"] == "topsecret-value"

    assert saved.stat().st_mtime == file_mtime_before
    assert folder.stat().st_mtime == folder_mtime_before


def test_save_cleans_temp_file_on_error(tmp_path: Path) -> None:
    def _boom(_: bytes) -> bytes:
        raise RuntimeError("falha simulada")

    with pytest.raises(RuntimeError):
        ts_domain.save_secret_file(tmp_path, {"usuario": "a", "senha": "b"}, key_protector=_boom)
    assert not (tmp_path / "secret.enc").exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_delete_secret_file_and_path_traversal(tmp_path: Path) -> None:
    assert ts_domain.delete_secret_file(tmp_path) is False
    ts_domain.save_secret_file(tmp_path, {"usuario": "a", "senha": "b"}, key_protector=_fake_protect)
    assert ts_domain.delete_secret_file(tmp_path) is True
    assert not (tmp_path / "secret.enc").exists()

    with pytest.raises(ValueError):
        ts_domain.load_secret_file(tmp_path, filename="../fora.enc", key_unprotector=_fake_unprotect)


def test_load_corrupted_json_raises_explicit_error(tmp_path: Path) -> None:
    (tmp_path / "secret.enc").write_text("{json invalido", encoding="utf-8")
    with pytest.raises(ts_domain.InvalidSecretEnvelopeError):
        ts_domain.load_secret_file(tmp_path, key_unprotector=_fake_unprotect)


def test_list_recent_evidence_folders(tmp_path: Path) -> None:
    f_old = tmp_path / "old_ticket"
    f_new = tmp_path / "new_ticket"
    f_old.mkdir()
    f_new.mkdir()
    ts_domain.save_secret_file(f_new, {"senha": "abc"}, key_protector=_fake_protect)
    os.utime(f_old, (1_700_000_000.0, 1_700_000_000.0))
    os.utime(f_new, (1_700_005_000.0, 1_700_005_000.0))

    folders = ts_domain.list_recent_evidence_folders(tmp_path)
    assert [f["name"] for f in folders] == ["new_ticket", "old_ticket"]
    assert folders[0]["has_secret"] is True
    assert folders[1]["has_secret"] is False


def test_preferences_use_central_db_without_secrets(tmp_path: Path) -> None:
    db_file = tmp_path / "toolbox.db"
    defaults = ts_domain.load_preferences(db_path=db_file)
    assert defaults["clipboard_ttl_seconds"] == 20
    assert defaults["root_evidences_dir"] == ""

    saved = ts_domain.save_preferences(
        root_evidences_dir="C:\\Evidencias",
        clipboard_ttl_seconds=999,
        db_path=db_file,
    )
    assert saved["clipboard_ttl_seconds"] == 300
    loaded = ts_domain.load_preferences(db_path=db_file)
    assert loaded["root_evidences_dir"] == "C:\\Evidencias"
    assert loaded["clipboard_ttl_seconds"] == 300

    with sqlite3.connect(str(db_file)) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    assert "plugin_temp_secret_config" in tables


def test_clipboard_clear_only_when_matching() -> None:
    written: list[str] = []
    state = {"clip": "my-secret"}
    ctrl = ts_domain.ClipboardClearController(
        clipboard_reader=lambda: state["clip"],
        clipboard_writer=lambda val: (written.append(val) or True),
    )

    # Usuário já copiou outro texto -> NÃO deve apagar
    state["clip"] = "other-text"
    assert ctrl.clear_if_matching("my-secret") is False
    assert written == []

    # Ainda é o segredo -> deve limpar
    state["clip"] = "my-secret"
    assert ctrl.clear_if_matching("my-secret") is True
    assert written == [""]


def test_dpapi_raises_explicit_error_on_non_windows() -> None:
    if sys.platform == "win32":
        pytest.skip("Teste específico para plataformas não-Windows")
    with pytest.raises(ts_domain.DpapiUnavailableError):
        ts_domain.dpapi_protect(b"12345678901234567890123456789012")
    with pytest.raises(ts_domain.DpapiUnavailableError):
        ts_domain.dpapi_unprotect(b"blob")


@pytest.mark.windows_only
def test_dpapi_real_roundtrip_windows(tmp_path: Path) -> None:
    raw = os.urandom(32)
    wrapped = ts_domain.dpapi_protect(raw)
    assert wrapped != raw
    assert ts_domain.dpapi_unprotect(wrapped) == raw

    saved = ts_domain.save_secret_file(
        tmp_path,
        {"mode": "structured", "usuario": "win_user", "senha": "win_password"},
    )
    assert "win_password" not in saved.read_text(encoding="utf-8")
    loaded = ts_domain.load_secret_file(tmp_path)
    assert loaded["usuario"] == "win_user"
    assert loaded["senha"] == "win_password"


def test_taskbar_icon_asset_and_main_delegates_to_web_utils() -> None:
    """Garante shield-check.ico multi-resolução válido e ausência de setup duplicado em main.py."""
    import struct

    plugins_root = str(ROOT / "plugins")
    if plugins_root not in sys.path:
        sys.path.insert(0, plugins_root)
    from shared.web_utils import resolve_plugin_icon

    icon_path = PLUGIN_DIR / "ui" / "assets" / "shield-check.ico"
    assert icon_path.is_file(), "shield-check.ico deve existir em plugins/temp-secret/ui/assets/"
    data = icon_path.read_bytes()
    assert len(data) > 0

    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0
    assert ico_type == 1
    assert count >= 4

    sizes: set[int] = set()
    for i in range(count):
        w, h, _cc, _res, _planes, _bpp, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
        width = w or 256
        height = h or 256
        assert width == height
        assert size > 0
        assert offset + size <= len(data)
        payload = data[offset:offset + 4]
        is_png = payload == b"\x89PNG"
        is_bmp = struct.unpack_from("<I", data, offset)[0] == 40
        assert is_png or is_bmp, f"Formato inesperado para entrada {width}x{height}"
        sizes.add(width)

    assert {16, 32, 48, 256}.issubset(sizes)
    assert resolve_plugin_icon(PLUGIN_DIR, "shield-check") == icon_path

    main_src = (PLUGIN_DIR / "main.py").read_text(encoding="utf-8")
    assert "SetCurrentProcessExplicitAppUserModelID" not in main_src
    assert "set_window_taskbar_icon" not in main_src

