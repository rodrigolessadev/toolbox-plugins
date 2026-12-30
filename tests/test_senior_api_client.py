"""Testes unitários e de segurança do plugin senior-api-client (Issue #390)."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "senior-api-client"


def _load_domain():
    spec = importlib.util.spec_from_file_location(
        "senior_api_client_domain_test", PLUGIN_DIR / "domain.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


domain = _load_domain()


# ─────────────────────── Construtor de URLs ───────────────────────

def test_build_senior_x_url_and_query_params():
    url = domain.build_senior_x_url(
        host="platform.senior.com.br",
        tenant="minhaempresa",
        domain="hcm",
        service="recruitment",
        kind="queries",
        primitive="listVacancies",
        query_params={"offset": 0, "limit": 20},
    )
    assert url == (
        "https://platform.senior.com.br/t/minhaempresa/bridge/1.0/rest/"
        "hcm/recruitment/queries/listVacancies?offset=0&limit=20"
    )


def test_build_jobconvo_url_relative_and_absolute():
    rel = domain.build_jobconvo_url("vagas/", {"page": 2})
    assert rel == "https://app.jobconvo.com/pt-br/api/v2/vagas/?page=2"
    abs_url = domain.build_jobconvo_url("https://app.jobconvo.com/pt-br/api/v2/candidatos/")
    assert abs_url == "https://app.jobconvo.com/pt-br/api/v2/candidatos/"


@pytest.mark.parametrize("bad_url", ["", "file:///etc/passwd", "ftp://example.com/a", "javascript:alert(1)"])
def test_validate_http_url_rejects_unsafe_schemes(bad_url):
    with pytest.raises(ValueError):
        domain.validate_http_url(bad_url)


# ─────────────────────── Autenticação em memória & Sanitização ───────────────────────

def test_auth_session_login_refresh_manual_and_clear():
    store = domain.AuthSessionStore()

    def fake_http(method, url, headers=None, body_text=""):
        if url.endswith("/login"):
            inner = json.dumps({
                "access_token": "tok_access_1",
                "refresh_token": "tok_refresh_1",
                "expires_in": 3600,
            })
            return {"success": True, "status_code": 200, "body": json.dumps({"jsonToken": inner})}
        if url.endswith("/refreshToken"):
            inner = json.dumps({
                "access_token": "tok_access_2",
                "refresh_token": "tok_refresh_2",
                "expires_in": 7200,
            })
            return {"success": True, "status_code": 200, "body": json.dumps({"jsonToken": inner})}
        return {"success": False, "error": "URL inesperada"}

    res = store.login_senior_x("platform.senior.com.br", "demo", "user@demo", "s3cr3t!", http_fn=fake_http)
    assert res["success"] is True
    assert res["authenticated"] is True
    assert res["has_refresh_token"] is True
    assert store.get_auth_header() == "Bearer tok_access_1"

    ref = store.refresh_senior_x_token(http_fn=fake_http)
    assert ref["success"] is True
    assert store.get_auth_header() == "Bearer tok_access_2"

    store.set_token_data("Bearer manual_tok_xyz", source="manual")
    assert store.get_auth_header() == "Bearer manual_tok_xyz"

    cleared = store.clear()
    assert cleared["authenticated"] is False
    assert store.get_auth_header() is None


def test_sanitize_headers_and_body_remove_secrets():
    dirty_headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer super-secret-jwt",
        "Cookie": "sid=abc123",
        "X-Api-Key": "k-999",
        "X-Tenant": "demo",
    }
    clean = domain.sanitize_headers(dirty_headers)
    assert clean == {"Content-Type": "application/json", "X-Tenant": "demo"}

    dirty_body = json.dumps({
        "username": "alice",
        "password": "my-password",
        "nested": {"access_token": "abc", "keep": 42},
    })
    clean_body = json.loads(domain.sanitize_body_text(dirty_body))
    assert clean_body["username"] == "alice"
    assert clean_body["password"] == "[REDACTED]"
    assert clean_body["nested"]["access_token"] == "[REDACTED]"
    assert clean_body["nested"]["keep"] == 42


# ─────────────────────── OpenAPI / Swagger ───────────────────────

def test_openapi_json_and_yaml_parsing_rules_example_and_validation():
    spec_json = json.dumps({
        "openapi": "3.0.3",
        "info": {"title": "Demo API"},
        "paths": {
            "/vagas": {
                "post": {
                    "summary": "Cria vaga",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/VagaInput"}
                            }
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "VagaInput": {
                    "type": "object",
                    "required": ["titulo", "quantidade"],
                    "properties": {
                        "titulo": {"type": "string", "description": "Nome da vaga"},
                        "quantidade": {"type": "integer"},
                        "status": {"type": "string", "enum": ["ABERTA", "FECHADA"]},
                    },
                }
            }
        },
    })
    spec = domain.load_openapi_from_text(spec_json)
    eps = domain.list_openapi_endpoints(spec)
    assert eps == [{
        "method": "POST",
        "path": "/vagas",
        "full_url": "/vagas",
        "summary": "Cria vaga",
        "tags": [],
    }]

    rules_info = domain.extract_endpoint_rules(spec, "/vagas", "POST")
    assert rules_info["has_schema"] is True
    rule_names = {r["field"] for r in rules_info["rules"]}
    assert rule_names == {"titulo", "quantidade", "status"}

    example = json.loads(domain.generate_example_payload(spec, "/vagas", "POST"))
    assert example["titulo"] == "string"
    assert example["quantidade"] == 0
    assert example["status"] == "ABERTA"

    # Validação detecta campo obrigatório ausente e tipo inválido
    issues = domain.validate_payload_against_schema(
        json.dumps({"quantidade": "dez"}), spec, "/vagas", "POST"
    )
    by_field = {i["field"]: i["issue"] for i in issues}
    assert "titulo" in by_field
    assert "quantidade" in by_field

    # Parser YAML fallback stdlib
    yaml_text = """
openapi: 3.0.0
info:
  title: Simple YAML
paths:
  /ping:
    get:
      summary: Healthcheck
"""
    yaml_spec = domain.load_openapi_from_text(yaml_text)
    assert domain.list_openapi_endpoints(yaml_spec) == [{
        "method": "GET",
        "path": "/ping",
        "full_url": "/ping",
        "summary": "Healthcheck",
        "tags": [],
    }]


# ─────────────────────── Parser de Erros & Auto-Correção ───────────────────────

def test_parse_api_error_formats_and_insert_missing_fields():
    # Senior X genericError
    sx_err = json.dumps({
        "message": "Erro de validação",
        "reason": "BAD_REQUEST",
        "errorCode": "E400",
        "fieldErrors": [
            {"field": "employee.name", "message": "obrigatório", "expectedType": "string", "received": None}
        ],
    })
    parsed_sx = domain.parse_api_error(sx_err, 400)
    assert parsed_sx["format"] == "senior-genericError"
    assert parsed_sx["items"][0]["field"] == "employee.name"

    # DRF / JobConvo
    drf_err = json.dumps({"email": ["Este campo é obrigatório."], "age": ["Deve ser inteiro."]})
    parsed_drf = domain.parse_api_error(drf_err, 400)
    assert parsed_drf["format"] == "drf"
    assert len(parsed_drf["items"]) == 2

    # RFC 7807
    rfc_err = json.dumps({"title": "Unprocessable", "status": 422, "detail": "Payload inválido"})
    parsed_rfc = domain.parse_api_error(rfc_err, 422)
    assert parsed_rfc["format"] == "rfc7807"
    assert "Unprocessable" in parsed_rfc["summary"]

    # FastAPI
    fa_err = json.dumps({
        "detail": [{"loc": ["body", "limit"], "msg": "Input should be a valid integer", "type": "int_parsing", "input": "abc"}]
    })
    parsed_fa = domain.parse_api_error(fa_err, 422)
    assert parsed_fa["format"] == "fastapi"
    assert parsed_fa["items"][0]["field"] == "limit"

    # Inserção de campos faltantes preserva valores existentes
    updated = json.loads(domain.insert_missing_fields(
        json.dumps({"existing": True}),
        [{"field": "employee.name", "expected_type": "string"}, {"field": "count", "expected_type": "integer"}],
    ))
    assert updated["existing"] is True
    assert updated["employee"]["name"] == ""
    assert updated["count"] == 0


# ─────────────────────── SQLite Central (Abordagem B) & Retenção de Logs ───────────────────────

def test_sqlite_central_dao_and_no_local_plugin_db(tmp_path: Path):
    db_path = tmp_path / "central.db"
    domain.init_db(db_path)

    saved = domain.save_favorite(
        {
            "name": "Listar Vagas",
            "preset": "senior-x",
            "method": "POST",
            "host": "platform.senior.com.br",
            "tenant": "demo",
            "domain": "hcm",
            "service": "recruitment",
            "kind": "queries",
            "primitive": "listVacancies",
            "url": "https://platform.senior.com.br/t/demo/bridge/1.0/rest/hcm/recruitment/queries/listVacancies",
            "headers": {"Authorization": "Bearer secret-token", "X-Custom": "ok"},
            "body_text": json.dumps({"password": "123", "offset": 0}),
        },
        db_path=db_path,
    )
    assert saved["success"] is True

    favs = domain.list_favorites(db_path=db_path)
    assert len(favs) == 1
    assert "Authorization" not in favs[0]["headers"]
    assert favs[0]["headers"]["X-Custom"] == "ok"
    assert json.loads(favs[0]["body_text"])["password"] == "[REDACTED]"

    assert domain.delete_favorite(saved["id"], db_path=db_path) is True
    assert domain.list_favorites(db_path=db_path) == []

    domain.record_history(
        {
            "preset": "jobconvo",
            "method": "GET",
            "url": "https://app.jobconvo.com/pt-br/api/v2/vagas/",
            "status_code": 200,
            "duration_ms": 145,
            "headers": {"Authorization": "Bearer hide-me"},
            "body_text": "",
        },
        db_path=db_path,
    )
    hist = domain.list_history(db_path=db_path)
    assert len(hist) == 1
    assert "Authorization" not in hist[0]["headers"]

    assert domain.clear_history(db_path=db_path) == 1
    assert domain.list_history(db_path=db_path) == []

    # Garante que nenhum plugin.db local foi criado dentro da pasta do plugin
    assert not (PLUGIN_DIR / "plugin.db").exists()


def test_log_retention_7_days_and_secret_redaction(tmp_path: Path):
    old_day = date.today() - timedelta(days=9)
    recent_day = date.today() - timedelta(days=2)
    old_file = tmp_path / f"senior-api-client-{old_day.strftime('%d-%m-%Y')}.log"
    recent_file = tmp_path / f"senior-api-client-{recent_day.strftime('%d-%m-%Y')}.log"
    old_file.write_text("old\n", encoding="utf-8")
    recent_file.write_text("recent\n", encoding="utf-8")

    log_path = domain.write_log("INFO", "test", "Authorization: Bearer abc.def.ghi", logs_dir=tmp_path)
    assert log_path is not None and log_path.is_file()
    assert not old_file.exists()
    assert recent_file.exists()
    content = log_path.read_text(encoding="utf-8")
    assert "abc.def.ghi" not in content
    assert "Bearer [REDACTED]" in content


# ─────────────────────── UI Offline & Segurança XSS ───────────────────────

def test_ui_is_offline_and_avoids_raw_innerhtml_for_api_data():
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert "https://cdn." not in html
    assert "vendor/codemirror.bundle.js" in html
    # Garante zero uso de innerHTML bruto em app.js (ícones usam data-icon + window.renderIcons)
    occurrences = [line.strip() for line in js.splitlines() if "innerHTML" in line]
    assert len(occurrences) == 0


# ─────────────────────── Issue #403: Auth JobConvo & Lista de Endpoints ───────────────────────

def test_jobconvo_auth_modes_and_custom_header_sanitization():
    store = domain.AuthSessionStore()

    # 1. API Key com header customizado
    st_key = store.set_api_key("jc-secret-123", header_name="X-Custom-Token")
    assert st_key["authenticated"] is True
    assert st_key["auth_header_name"] == "X-Custom-Token"
    assert store.get_auth_headers() == {"X-Custom-Token": "jc-secret-123"}

    # Sanitização remove header customizado e X-API-Key
    clean = domain.sanitize_headers(
        {"X-Custom-Token": "jc-secret-123", "X-API-Key": "k1", "Accept": "application/json"},
        extra_sensitive={"x-custom-token"},
    )
    assert clean == {"Accept": "application/json"}

    # 2. Basic Auth em memória
    st_basic = store.set_basic_auth("alice", "s3cr3t")
    assert st_basic["authenticated"] is True
    assert st_basic["source"] == "basic"
    assert store.get_auth_header().startswith("Basic ")

    # 3. Login via endpoint POST configurável (extrai token / access_token / access)
    def fake_post(method, url, headers=None, body_text=""):
        assert method == "POST"
        return {"success": True, "status_code": 200, "body": json.dumps({"access": "jwt-drf-abc", "refresh": "ref-xyz"})}

    res = store.login_token_endpoint(
        "https://app.jobconvo.com/pt-br/api/v2/token/",
        payload={"username": "alice", "password": "pwd"},
        http_fn=fake_post,
    )
    assert res["success"] is True
    assert store.get_auth_header() == "Bearer jwt-drf-abc"

    # 4. Clear limpa tudo da memória
    cleared = store.clear()
    assert cleared["authenticated"] is False
    assert store.get_auth_headers() == {}


def test_openapi_base_url_security_schemes_and_full_url():
    # OpenAPI 3.x
    spec_oa3 = {
        "openapi": "3.0.3",
        "servers": [{"url": "https://api.exemplo.com/v1/"}],
        "components": {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer"},
                "apiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
            }
        },
        "paths": {
            "/users/{id}": {
                "get": {"summary": "Detalha usuário", "tags": ["users"]}
            }
        },
    }
    assert domain.extract_openapi_base_url(spec_oa3) == "https://api.exemplo.com/v1"
    schemes3 = domain.extract_security_schemes(spec_oa3)
    assert {s["name"] for s in schemes3} == {"bearerAuth", "apiKeyAuth"}
    eps3 = domain.list_openapi_endpoints(spec_oa3)
    assert eps3[0]["full_url"] == "https://api.exemplo.com/v1/users/{id}"
    assert eps3[0]["tags"] == ["users"]

    # Swagger 2.0
    spec_sw2 = {
        "swagger": "2.0",
        "schemes": ["https"],
        "host": "app.jobconvo.com",
        "basePath": "/pt-br/api/v2",
        "securityDefinitions": {
            "Token": {"type": "apiKey", "in": "header", "name": "Authorization"}
        },
        "paths": {
            "/jobs/": {
                "get": {"summary": "Lista vagas", "tags": ["jobs"]}
            }
        },
    }
    assert domain.extract_openapi_base_url(spec_sw2) == "https://app.jobconvo.com/pt-br/api/v2"
    schemes2 = domain.extract_security_schemes(spec_sw2)
    assert schemes2[0]["name"] == "Token"
    eps2 = domain.list_openapi_endpoints(spec_sw2)
    assert eps2[0]["full_url"] == "https://app.jobconvo.com/pt-br/api/v2/jobs/"

    # Fallback URL
    spec_no_server = {"openapi": "3.0.0", "paths": {"/ping": {"get": {}}}}
    assert domain.extract_openapi_base_url(
        spec_no_server, fallback_url="https://app.jobconvo.com/pt-br/api/v2/"
    ) == "https://app.jobconvo.com/pt-br/api/v2"


# ─────────────────────── Issue #406: Catálogo dev.senior.com.br & Auth UX ───────────────────────

def test_dev_senior_catalog_allowlist_html_parse_cache_and_fallback():
    domain.clear_dev_senior_cache()

    # 1. Allowlist bloqueia domínios externos e HTTP
    for bad in ("http://dev.senior.com.br/apis_privadas/", "https://evil.example/apis_privadas/", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            domain._validate_dev_senior_url(bad)

    calls = []

    def fake_fetch(url: str) -> str:
        calls.append(url)
        if url == "https://dev.senior.com.br/apis_privadas/":
            return (
                '<nav><a href="/apis_privadas/menu_ignorado/">Menu</a></nav>'
                '<ul class="kbse"><li class="cat inner"><a href="/apis_privadas/ignorado_kbse/">Cat</a></li></ul>'
                '<h5><a href="/apis_privadas/hcm/">Gestão de Pessoas (HCM)</a></h5>'
                '<h5><a href="/apis_privadas/agro/">Agro</a></h5>'
                '<h5><a href="https://evil.example/apis_privadas/hack/">Evil</a></h5>'
            )
        if url == "https://dev.senior.com.br/apis_privadas/hcm/":
            return (
                '<a href="/apis_privadas/hcm/analytics/">Analytics</a>'
                '<a href="/apis_privadas/hcm/recruitment/">Recrutamento</a>'
            )
        if url == "https://dev.senior.com.br/api_privada/hcm_analytics/":
            return '<a href="/api_privada/hcm_analytics/swagger.yaml">Baixar YAML</a>'
        if url == "https://dev.senior.com.br/api_privada/hcm_analytics/swagger.yaml":
            return json.dumps({
                "openapi": "3.0.0",
                "info": {"title": "HCM Analytics"},
                "servers": [{"url": "https://platform.senior.com.br"}],
                "paths": {
                    "/t/senior.com.br/bridge/1.0/rest/hcm/analytics/queries/listMetrics": {
                        "post": {"summary": "Lista métricas", "tags": ["analytics"]}
                    }
                },
            })
        raise RuntimeError(f"404 {url}")

    # Produtos + cache
    r1 = domain.fetch_senior_products(fetch_fn=fake_fetch)
    assert r1["success"] is True and r1["cached"] is False
    assert [p["id"] for p in r1["products"]] == ["agro", "hcm"]  # evil filtrado
    r1_cached = domain.fetch_senior_products(fetch_fn=fake_fetch)
    assert r1_cached["cached"] is True

    # Categorias + cache
    c1 = domain.fetch_senior_categories("hcm", fetch_fn=fake_fetch)
    assert c1["success"] is True and c1["cached"] is False
    assert {c["id"] for c in c1["categories"]} == {"analytics", "recruitment"}

    # Spec + endpoints
    s1 = domain.fetch_senior_category_spec("hcm", "analytics", fetch_fn=fake_fetch)
    assert s1["success"] is True and s1["title"] == "HCM Analytics"
    assert len(s1["endpoints"]) == 1
    assert "listMetrics" in s1["endpoints"][0]["full_url"]

    # Fallback em erro de rede
    domain.clear_dev_senior_cache()
    err = domain.fetch_senior_products(fetch_fn=lambda _u: (_ for _ in ()).throw(RuntimeError("rede bloqueada")))
    assert err["success"] is False
    assert "local" in err["error"].lower()


def test_issue_406_auth_labels_direct_default_and_bridge_sync():
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    readme = (PLUGIN_DIR / "README.md").read_text(encoding="utf-8")

    # Rótulos e padrão Direto
    assert ">JobConvo</button>" in html
    assert ">Login POST JobConvo</button>" in html
    assert ">Aplicar Auth JobConvo</button>" in html
    assert '<option value="direct" selected>' in html
    assert 'id="auth-host-wrap" class="hidden"' in html
    assert 'id="auth-tenant-wrap" class="hidden"' in html
    assert 'id="btn-load-senior-catalog"' in html

    # Helpers JS
    assert "function withButtonLoading(" in js
    assert "function syncAuthLoginModeFields(" in js
    assert "function parseSeniorBridgeUrl(" in js
    assert "function applyTenantPlaceholder(" in js
    assert "dev.senior.com.br" in readme


# ─────────────────────── Issue #407: UI/UX, Prefs Centrais & Performance ───────────────────────

def test_ui_prefs_allowlist_and_central_db_isolation(tmp_path: Path):
    db_path = tmp_path / "central.db"
    defaults = domain.get_ui_prefs(db_path=db_path)
    assert defaults == {
        "theme": "dark",
        "zoom_percent": 100,
        "sidebar_collapsed": False,
        "split_layout": "side",
    }

    updated = domain.set_ui_prefs(
        {
            "theme": "light",
            "zoom_percent": 130,
            "sidebar_collapsed": True,
            "split_layout": "stacked",
            "password": "must-be-ignored",
            "access_token": "must-be-ignored",
        },
        db_path=db_path,
    )
    assert updated == {
        "theme": "light",
        "zoom_percent": 130,
        "sidebar_collapsed": True,
        "split_layout": "stacked",
    }
    assert "password" not in updated
    assert "access_token" not in updated
    assert not (PLUGIN_DIR / "plugin.db").exists()


def test_log_cleanup_runs_once_per_day_and_auth_expires_at(tmp_path: Path):
    from unittest.mock import patch

    domain._LAST_LOG_CLEANUP_DATE.clear()
    with patch.object(domain, "cleanup_old_logs", wraps=domain.cleanup_old_logs) as spy:
        domain.write_log("INFO", "t", "msg1", logs_dir=tmp_path)
        domain.write_log("INFO", "t", "msg2", logs_dir=tmp_path)
        assert spy.call_count == 1

    store = domain.AuthSessionStore()
    st = store.set_token_data("tok123", expires_in=120)
    assert st["expires_at"] > 0
    assert domain.cancel_http_request("nao-existe") is False


def test_issue_407_ui_contracts_and_perf_guards():
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    css = (PLUGIN_DIR / "ui" / "style.css").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")

    assert 'data-theme="dark"' in html
    assert 'data-icon="send"' in html
    assert 'data-icon="sun"' in html
    assert 'id="zoomControlWidget"' in html
    assert 'id="modal-favorite"' in html
    assert 'id="modal-confirm-clear"' in html
    assert 'id="pane-splitter"' in html
    assert 'id="btn-cancel-request"' in html
    assert "[data-theme=\"light\"]" in css
    assert "--bg-canvas" not in css
    assert "window.prompt" not in js
    assert "setInterval(refreshAuthStatus" not in js
    assert "function buildSeniorXUrlLocal(" in js


# ─────────────────────── Issue #409: Ambientes, Pastas, 401 Retry & Extração ───────────────────────

def test_environments_crud_anti_secret_guard_and_interpolation(tmp_path: Path):
    db_path = tmp_path / "central.db"

    # 1. Bloqueio estrito de chaves sensíveis
    for bad_key in ("password", "senha", "api_key", "access_token", "client_secret", "Authorization"):
        with pytest.raises(ValueError):
            domain.validate_environment_variables({bad_key: "segredo"})

    # 2. CRUD de ambientes
    r1 = domain.save_environment(
        {"name": "HML", "variables": {"host": "hml.senior.com.br", "tenant": "demo-hml"}, "is_active": True},
        db_path=db_path,
    )
    assert r1["success"] is True
    active = domain.get_active_environment(db_path=db_path)
    assert active and active["name"] == "HML"

    # 3. Interpolação + variáveis não resolvidas
    out, missing = domain.interpolate_variables(
        "https://{{host}}/t/{{tenant}}/{{extra}}", active["variables"]
    )
    assert out == "https://hml.senior.com.br/t/demo-hml/{{extra}}"
    assert missing == ["extra"]

    assert domain.delete_environment(r1["id"], db_path=db_path) is True
    assert domain.list_environments(db_path=db_path) == []
    assert not (PLUGIN_DIR / "plugin.db").exists()


def test_folder_migration_export_import_sanitized_and_size_limit(tmp_path: Path):
    import sqlite3

    db_path = tmp_path / "legacy.db"
    # Simula tabela antiga sem coluna `folder`
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE plugin_senior_api_client_favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                preset TEXT NOT NULL DEFAULT 'senior-x',
                method TEXT NOT NULL,
                host TEXT, tenant TEXT, domain TEXT, service TEXT, kind TEXT, primitive TEXT,
                url TEXT NOT NULL, headers_json TEXT DEFAULT '{}', query_params_json TEXT DEFAULT '{}',
                body_text TEXT DEFAULT '', created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.commit()

    # Migração idempotente adiciona `folder`
    domain.init_db(db_path)
    domain.init_db(db_path)  # segunda chamada não pode falhar

    domain.save_favorite(
        {
            "name": "Listar Vagas",
            "folder": "HCM",
            "method": "POST",
            "url": "https://platform.senior.com.br/t/demo/bridge/1.0/rest/hcm/recruitment/queries/list",
            "headers": {"Authorization": "Bearer secret", "X-Custom": "1"},
            "body_text": json.dumps({"password": "123", "limit": 10}),
        },
        db_path=db_path,
    )
    exported = domain.export_favorites_collection(folder="HCM", db_path=db_path)
    assert exported["schema_version"] == 1
    assert exported["plugin"] == "senior-api-client"
    assert len(exported["favorites"]) == 1
    assert "Authorization" not in exported["favorites"][0]["headers"]
    assert json.loads(exported["favorites"][0]["body_text"])["password"] == "[REDACTED]"

    # Importação sanitizada em novo banco
    db2 = tmp_path / "import.db"
    imp_res = domain.import_favorites_collection(json.dumps(exported), db_path=db2)
    assert imp_res == {"success": True, "imported": 1}
    assert domain.list_favorites(db_path=db2)[0]["folder"] == "HCM"

    # Rejeita arquivo > 10 MB
    big_json = " " * (domain.MAX_RESPONSE_BYTES + 10)
    assert domain.import_favorites_collection(big_json, db_path=db2)["success"] is False


def test_extract_json_path_and_401_single_retry():
    body = json.dumps({"contextId": "ctx-99", "data": {"items": [{"employeeId": "emp-42"}]}})
    assert domain.extract_json_path(body, "contextId")["value"] == "ctx-99"
    assert domain.extract_json_path(body, "data.items[0].employeeId")["value"] == "emp-42"
    assert domain.extract_json_path(body, "data.items[9].employeeId")["success"] is False
    assert domain.extract_json_path("not-json", "id")["success"] is False

    # Garante contrato de retry único na UI e main.py
    main_py = (PLUGIN_DIR / "main.py").read_text(encoding="utf-8")
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    assert "auto_refresh_401" in main_py
    assert 'id="auth-auto-refresh-401"' in html
    assert "checked" not in html.split('id="auth-auto-refresh-401"')[1].split(">")[0]


# ─────────────────────── Issue #408: Abas, Path Params, cURL & Timeout ───────────────────────

def test_extract_and_apply_path_params_preserve_env_vars():
    url = "https://{{host}}/t/{{tenant}}/employees/{employeeId}/contracts/{contractId}/copy/{employeeId}"
    assert domain.extract_path_params(url) == ["employeeId", "contractId"]

    resolved = domain.apply_path_params(url, {"employeeId": "123 456", "contractId": "a/b"})
    assert "{{host}}" in resolved and "{{tenant}}" in resolved
    assert "123%20456" in resolved
    assert "a%2Fb" in resolved

    with pytest.raises(ValueError):
        domain.apply_path_params(url, {"employeeId": "123"})


def test_parse_and_build_curl_command_safe_and_sanitized():
    curl = """curl -X POST \\\n  'https://api.exemplo.com/v1/items' \\\n  -H 'Authorization: Bearer segredo-123' \\\n  -H 'Content-Type: application/json' \\\n  -d '{"name":"Ana","password":"123"}'"""
    parsed = domain.parse_curl_command(curl)
    assert parsed["success"] is True
    assert parsed["method"] == "POST"
    assert parsed["url"] == "https://api.exemplo.com/v1/items"
    assert "Authorization" not in parsed["headers"]
    assert parsed["detected_auth"] == {"type": "bearer", "token": "segredo-123"}

    # Detecção de -u user:pass
    parsed_u = domain.parse_curl_command("curl -u alice:s3cr3t https://app.jobconvo.com/pt-br/api/v2/vagas/")
    assert parsed_u["detected_auth"] == {"type": "basic", "username": "alice", "password": "s3cr3t"}

    # Entrada inválida nunca executa comandos
    assert domain.parse_curl_command("curl 'unterminated")["success"] is False

    # build_curl_command sanitiza segredos por padrão
    out = domain.build_curl_command(
        "POST",
        "https://api.exemplo.com/v1/login",
        {"Authorization": "Bearer super-secret", "X-API-Key": "k-99", "Accept": "application/json"},
        json.dumps({"username": "alice", "password": "pwd"}),
    )
    assert "super-secret" not in out
    assert "k-99" not in out
    assert "Authorization: Bearer [REDACTED]" in out
    assert "[REDACTED]" in out


def test_issue_408_ui_contracts():
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert 'id="request-tabs-bar"' in html
    assert 'id="path-params-bar"' in html
    assert 'id="modal-import-curl"' in html
    assert 'id="timeout-select"' in html
    assert "function extractPathParamsLocal(" in js
    assert "function addRequestTab(" in js


# ─────────────────────── Issue #423: Filtro <h5>, kbse e feedback Endpoints ───────────────────────

def test_issue_423_products_h5_categories_kbse_and_spec_extraction():
    domain.clear_dev_senior_cache()

    def fake_fetch(url: str) -> str:
        if url == "https://dev.senior.com.br/apis_privadas/":
            return (
                '<header><a href="/apis_privadas/nav/">Nav</a></header>'
                '<ul class="kbse"><li class="cat inner"><a href="/apis_privadas/cat_ignorado/">Cat</a></li></ul>'
                '<h5><a href="https://dev.senior.com.br/apis_privadas/hcm/">Gestão de Pessoas (hcm)</a></h5>'
                '<h5><a href="/apis_privadas/erp/">ERP</a></h5>'
            )
        if url == "https://dev.senior.com.br/apis_privadas/hcm/":
            return (
                '<nav><a href="/api_privada/menu_extra/">Extra</a></nav>'
                '<ul class="kbse">'
                '  <li class="cat inner"><a href="https://dev.senior.com.br/api_privada/hcm_analytics/">analytics</a></li>'
                '  <li class="cat inner"><a href="https://dev.senior.com.br/api_privada/hcm_payroll/">payroll</a></li>'
                '</ul>'
            )
        raise RuntimeError(f"404 {url}")

    prods = domain.fetch_senior_products(fetch_fn=fake_fetch)
    assert prods["success"] is True
    assert [p["id"] for p in prods["products"]] == ["erp", "hcm"]

    cats = domain.fetch_senior_categories("hcm", fetch_fn=fake_fetch)
    assert cats["success"] is True
    assert [c["id"] for c in cats["categories"]] == ["hcm_analytics", "hcm_payroll"]

    # _extract_spec_urls_from_html aceita href, spec-url, data-url e script inline; bloqueia host externo
    html_spec = (
        '<a href="/api_privada/hcm_analytics/a.yaml">A</a>'
        '<redoc spec-url="https://dev.senior.com.br/api_privada/hcm_analytics/b.json"></redoc>'
        '<div data-url="https://dev.senior.com.br/api_privada/hcm_analytics/c.yml"></div>'
        '<script>SwaggerUIBundle({ url: "https://dev.senior.com.br/api_privada/hcm_analytics/d.json" });</script>'
        '<script>SwaggerUIBundle({ url: "https://evil.example/spec.yaml" });</script>'
    )
    urls = domain._extract_spec_urls_from_html(html_spec, "https://dev.senior.com.br/api_privada/hcm_analytics/")
    assert urls == [
        "https://dev.senior.com.br/api_privada/hcm_analytics/a.yaml",
        "https://dev.senior.com.br/api_privada/hcm_analytics/b.json",
        "https://dev.senior.com.br/api_privada/hcm_analytics/c.yml",
        "https://dev.senior.com.br/api_privada/hcm_analytics/d.json",
    ]

    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert "function renderEndpointsStatus(" in js
    assert "renderEndpointsStatus(errMsg, true, true);" in js





