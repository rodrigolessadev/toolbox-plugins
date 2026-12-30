"""Entrypoint pywebview do plugin senior-api-client (Senior X Bridge & JobConvo API v2)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from shared.web_utils import BasePluginApi, create_plugin_window

try:
    import webview
except ImportError:
    webview = None

_domain_spec = importlib.util.spec_from_file_location(
    "senior_api_client_domain", PLUGIN_DIR / "domain.py"
)
domain = importlib.util.module_from_spec(_domain_spec)
_domain_spec.loader.exec_module(domain)


class SeniorApiClientApi(BasePluginApi):
    """Bridge IPC exposta ao frontend JS do plugin senior-api-client."""

    def __init__(self) -> None:
        super().__init__()
        self.auth = domain.AuthSessionStore()
        self.session_vars: Dict[str, str] = {}
        self.openapi_spec: Optional[dict[str, Any]] = None
        self.openapi_source: str = ""
        domain.init_db()

    # ─────────────────────── Metadados & Utilitários ───────────────────────

    def get_plugin_version(self) -> Dict[str, Any]:
        try:
            pj = PLUGIN_DIR / "plugin.json"
            if pj.is_file():
                data = json.loads(pj.read_text(encoding="utf-8"))
                return {"success": True, "version": data.get("version", "1.0.0")}
        except Exception:
            pass
        return {"success": True, "version": "1.0.0"}

    def get_defaults(self) -> Dict[str, Any]:
        return {
            "success": True,
            "jobconvo_base_url": domain.JOBCONVO_BASE_URL,
            "jobconvo_swagger_url": domain.JOBCONVO_SWAGGER_URL,
            "senior_x_default_host": "platform.senior.com.br",
            "can_open_stract_json": domain.find_stract_json_main() is not None,
        }

    def can_open_stract_json(self) -> Dict[str, Any]:
        return {"success": True, "available": domain.find_stract_json_main() is not None}

    def build_url(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            url = domain.build_request_url(payload or {})
            return {"success": True, "url": url}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ─────────────────────── Execução HTTP ───────────────────────

    def send_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = dict(payload or {})
        preset = str(data.get("preset") or "custom").strip().lower()
        method = str(data.get("method") or "GET").strip().upper()
        timeout_sec = int(data.get("timeout_sec") or domain.DEFAULT_TIMEOUT_SEC)
        auto_refresh_401 = bool(data.get("auto_refresh_401"))

        # Mescla variáveis do ambiente ativo + variáveis de sessão em memória (sessão sobrescreve ambiente)
        active_env = domain.get_active_environment()
        merged_vars: Dict[str, str] = {}
        if active_env and isinstance(active_env.get("variables"), dict):
            merged_vars.update({str(k): str(v) for k, v in active_env["variables"].items()})
        merged_vars.update(self.session_vars)

        unresolved_all: List[str] = []

        def _interp(val: Any) -> str:
            res_txt, miss = domain.interpolate_variables(str(val or ""), merged_vars)
            for m in miss:
                if m not in unresolved_all:
                    unresolved_all.append(m)
            return res_txt

        for field_key in ("host", "tenant", "domain", "service", "primitive", "url"):
            if field_key in data and data[field_key] is not None:
                data[field_key] = _interp(data[field_key])

        body_text = _interp(data.get("body_text") or "")
        raw_headers = data.get("headers") if isinstance(data.get("headers"), dict) else {}
        headers: Dict[str, str] = {
            str(k).strip(): _interp(v)
            for k, v in raw_headers.items()
            if str(k).strip()
        }
        raw_qparams = data.get("query_params") if isinstance(data.get("query_params"), dict) else {}
        data["query_params"] = {
            str(k).strip(): _interp(v)
            for k, v in raw_qparams.items()
            if str(k).strip()
        }

        try:
            url = domain.build_request_url(data)
            url = domain.apply_path_params(url, data.get("path_params"))
        except Exception as exc:
            return {"success": False, "error": str(exc), "unresolved_variables": unresolved_all}

        # Injeta header(s) de autenticação da sessão em memória se não sobrescritos manualmente
        auth_headers = self.auth.get_auth_headers()
        existing_lower = {k.lower() for k in headers}
        extra_sensitive = {k.lower() for k in auth_headers}
        for hk, hv in auth_headers.items():
            if hk.lower() not in existing_lower:
                headers[hk] = hv

        request_id = str(data.get("request_id") or "").strip()
        resp = domain.execute_http_request(
            method=method,
            url=url,
            headers=headers,
            body_text=body_text,
            timeout_sec=timeout_sec,
            request_id=request_id,
        )

        # Auto-refresh opcional em 401 (no máximo 1 retry)
        auto_refreshed = False
        if (
            auto_refresh_401
            and resp.get("success")
            and int(resp.get("status_code") or 0) == 401
            and self.auth.get_status().get("has_refresh_token")
        ):
            refresh_res = self.auth.refresh_senior_x_token()
            if refresh_res.get("success"):
                auto_refreshed = True
                new_auth = self.auth.get_auth_header()
                if new_auth:
                    # Atualiza Authorization mantendo case-insensitive
                    for existing_k in list(headers.keys()):
                        if existing_k.lower() == "authorization":
                            del headers[existing_k]
                    headers["Authorization"] = new_auth
                    extra_sensitive.add("authorization")
                resp = domain.execute_http_request(
                    method=method,
                    url=url,
                    headers=headers,
                    body_text=body_text,
                    timeout_sec=timeout_sec,
                    request_id=request_id,
                )

        # Persiste histórico sanitizado no SQLite Central (Abordagem B)
        try:
            domain.record_history(
                {
                    "preset": preset,
                    "method": method,
                    "url": url,
                    "status_code": resp.get("status_code"),
                    "duration_ms": resp.get("duration_ms"),
                    "body_text": body_text,
                    "headers": domain.sanitize_headers(headers, extra_sensitive=extra_sensitive),
                }
            )
        except Exception:
            pass

        resp["auto_refreshed"] = auto_refreshed
        resp["unresolved_variables"] = unresolved_all
        if not resp.get("success"):
            return resp

        status_code = int(resp.get("status_code") or 0)
        if status_code >= 400:
            openapi_path = str(data.get("openapi_path") or data.get("url") or url)
            resp["parsed_error"] = domain.parse_api_error(
                body_text=resp.get("body", ""),
                status_code=status_code,
                spec=self.openapi_spec,
                path=openapi_path,
                method=method,
            )
        else:
            resp["parsed_error"] = None

        return resp

    # ─────────────────────── Autenticação (EM MEMÓRIA) ───────────────────────

    def auth_login(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = payload or {}
        return self.auth.login_senior_x(
            host=str(data.get("host") or "platform.senior.com.br"),
            tenant=str(data.get("tenant") or ""),
            username=str(data.get("username") or ""),
            password=str(data.get("password") or ""),
            login_mode=str(data.get("login_mode") or "bridge"),
        )

    def auth_refresh(self) -> Dict[str, Any]:
        return self.auth.refresh_senior_x_token()

    def auth_set_manual_token(
        self, token: str, expires_in: int = 0
    ) -> Dict[str, Any]:
        clean = str(token or "").strip()
        if not clean:
            return {"success": False, "error": "Informe o token Bearer."}
        status = self.auth.set_token_data(
            access_token=clean,
            refresh_token="",
            expires_in=int(expires_in or 0),
            source="manual",
        )
        domain.write_log("INFO", "auth", "Token Bearer manual definido em memória.")
        return {"success": True, **status}

    def auth_set_api_key(
        self, api_key: str, header_name: str = "X-API-Key"
    ) -> Dict[str, Any]:
        try:
            status = self.auth.set_api_key(api_key, header_name=header_name)
            domain.write_log("INFO", "auth", f"API Key definida em memória (header={status['auth_header_name']}).")
            return {"success": True, **status}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def auth_set_basic(self, username: str, password: str) -> Dict[str, Any]:
        try:
            status = self.auth.set_basic_auth(username, password)
            domain.write_log("INFO", "auth", "Basic Auth definido em memória.")
            return {"success": True, **status}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def auth_login_token_endpoint(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = payload or {}
        raw_body = data.get("body")
        if isinstance(raw_body, str):
            try:
                body_obj = json.loads(raw_body or "{}")
            except Exception as exc:
                return {"success": False, "error": f"JSON inválido para login: {exc}"}
        elif isinstance(raw_body, dict):
            body_obj = raw_body
        else:
            body_obj = {}
        return self.auth.login_token_endpoint(
            url=str(data.get("url") or ""),
            payload=body_obj,
            headers=data.get("headers") if isinstance(data.get("headers"), dict) else None,
        )

    def auth_get_status(self) -> Dict[str, Any]:
        return {"success": True, **self.auth.get_status()}

    def auth_logout(self) -> Dict[str, Any]:
        status = self.auth.clear()
        domain.write_log("INFO", "auth", "Sessão Bearer limpa da memória.")
        return {"success": True, **status}

    # ─────────────────────── OpenAPI / Swagger ───────────────────────

    def import_openapi_file_dialog(self) -> Dict[str, Any]:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=(
                    "Contratos OpenAPI/Swagger (*.json;*.yaml;*.yml)",
                    "Todos os arquivos (*.*)",
                ),
            )
            if not result:
                return {"success": False, "cancelled": True}
            file_path = result[0] if isinstance(result, (list, tuple)) else result
            spec = domain.load_openapi_from_file(file_path)
            self.openapi_spec = spec
            self.openapi_source = str(file_path)
            base_url = domain.extract_openapi_base_url(spec)
            endpoints = domain.list_openapi_endpoints(spec, base_url=base_url)
            security_schemes = domain.extract_security_schemes(spec)
            title = str((spec.get("info") or {}).get("title") or Path(file_path).name)
            return {
                "success": True,
                "source": self.openapi_source,
                "title": title,
                "base_url": base_url,
                "security_schemes": security_schemes,
                "endpoints": endpoints,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def import_openapi_url(self, url: str) -> Dict[str, Any]:
        try:
            spec = domain.load_openapi_from_url(url)
            self.openapi_spec = spec
            self.openapi_source = str(url).strip()
            fallback = (
                domain.JOBCONVO_BASE_URL
                if "jobconvo.com" in self.openapi_source.lower()
                else self.openapi_source
            )
            base_url = domain.extract_openapi_base_url(spec, fallback_url=fallback)
            endpoints = domain.list_openapi_endpoints(spec, base_url=base_url)
            security_schemes = domain.extract_security_schemes(spec)
            title = str((spec.get("info") or {}).get("title") or self.openapi_source)
            return {
                "success": True,
                "source": self.openapi_source,
                "title": title,
                "base_url": base_url,
                "security_schemes": security_schemes,
                "endpoints": endpoints,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def get_openapi_endpoints(self) -> Dict[str, Any]:
        if not self.openapi_spec:
            return {"success": True, "loaded": False, "source": "", "base_url": "", "security_schemes": [], "endpoints": []}
        fallback = (
            domain.JOBCONVO_BASE_URL
            if "jobconvo.com" in self.openapi_source.lower()
            else self.openapi_source
        )
        base_url = domain.extract_openapi_base_url(self.openapi_spec, fallback_url=fallback)
        return {
            "success": True,
            "loaded": True,
            "source": self.openapi_source,
            "base_url": base_url,
            "security_schemes": domain.extract_security_schemes(self.openapi_spec),
            "endpoints": domain.list_openapi_endpoints(self.openapi_spec, base_url=base_url),
        }

    def get_openapi_rules(self, path: str, method: str) -> Dict[str, Any]:
        if not self.openapi_spec:
            return {"success": True, "has_schema": False, "rules": []}
        info = domain.extract_endpoint_rules(self.openapi_spec, path, method)
        return {"success": True, "has_schema": info["has_schema"], "rules": info["rules"]}

    # ─────────────────────── Catálogo dev.senior.com.br (#406) ───────────────────────

    def fetch_senior_products(self) -> Dict[str, Any]:
        return domain.fetch_senior_products()

    def fetch_senior_categories(self, product_id: str) -> Dict[str, Any]:
        return domain.fetch_senior_categories(product_id)

    def fetch_senior_category_spec(self, product_id: str, category_id: str) -> Dict[str, Any]:
        res = domain.fetch_senior_category_spec(product_id, category_id)
        if not res.get("success"):
            return res
        spec = res.get("spec")
        if isinstance(spec, dict):
            self.openapi_spec = spec
            self.openapi_source = str(res.get("source") or "")
        return {k: v for k, v in res.items() if k != "spec"}

    def generate_example_payload(self, path: str, method: str) -> Dict[str, Any]:
        if not self.openapi_spec:
            return {"success": False, "error": "Importe um contrato OpenAPI/Swagger primeiro."}
        payload = domain.generate_example_payload(self.openapi_spec, path, method)
        return {"success": True, "payload": payload}

    def validate_payload(self, body_text: str, path: str, method: str) -> Dict[str, Any]:
        if not self.openapi_spec:
            return {
                "success": False,
                "error": "Importe um contrato OpenAPI/Swagger para validar o payload.",
            }
        issues = domain.validate_payload_against_schema(
            body_text=body_text,
            spec=self.openapi_spec,
            path=path,
            method=method,
        )
        return {"success": True, "valid": len(issues) == 0, "issues": issues}

    def insert_missing_fields(
        self, body_text: str, error_items: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        try:
            updated = domain.insert_missing_fields(body_text, error_items or [])
            return {"success": True, "body_text": updated}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ─────────────────────── Favoritos & Histórico (SQLite Central) ───────────────────────

    def list_favorites(self) -> Dict[str, Any]:
        try:
            return {"success": True, "favorites": domain.list_favorites()}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def save_favorite(self, fav: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return domain.save_favorite(fav or {})
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def delete_favorite(self, fav_id: int) -> Dict[str, Any]:
        try:
            deleted = domain.delete_favorite(int(fav_id))
            return {"success": deleted}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def list_history(self, limit: int = 50) -> Dict[str, Any]:
        try:
            return {"success": True, "history": domain.list_history(limit=limit)}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def clear_history(self) -> Dict[str, Any]:
        try:
            removed = domain.clear_history()
            return {"success": True, "removed": removed}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ─────────────────────── Cancelamento, Preferências & Exportação ───────────────────────

    def cancel_request(self, request_id: str) -> Dict[str, Any]:
        return {"success": domain.cancel_http_request(request_id)}

    def get_ui_prefs(self) -> Dict[str, Any]:
        try:
            return {"success": True, "prefs": domain.get_ui_prefs()}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def set_ui_prefs(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return {"success": True, "prefs": domain.set_ui_prefs(prefs or {})}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def save_response_file_dialog(self, content: str, default_name: str = "resposta.json") -> Dict[str, Any]:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            clean_name = str(default_name or "resposta.json").strip() or "resposta.json"
            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=clean_name,
                file_types=("JSON (*.json)", "Todos os arquivos (*.*)"),
            )
            if not result:
                return {"success": False, "cancelled": True}
            save_path = Path(result[0] if isinstance(result, (list, tuple)) else result)
            save_path.write_text(str(content or ""), encoding="utf-8")
            return {"success": True, "path": str(save_path)}
        except Exception as exc:
            return {"success": False, "error": f"Erro ao salvar arquivo: {exc}"}

    # ─────────────────────── Ambientes, Coleções & Extração (#409) ───────────────────────

    def list_environments(self) -> Dict[str, Any]:
        try:
            return {"success": True, "environments": domain.list_environments()}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def save_environment(self, env: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return domain.save_environment(env or {})
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def delete_environment(self, env_id: int) -> Dict[str, Any]:
        try:
            return {"success": domain.delete_environment(int(env_id))}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def set_active_environment(self, env_id: Optional[int] = None) -> Dict[str, Any]:
        try:
            ok = domain.set_active_environment(int(env_id) if env_id is not None else None)
            return {"success": ok}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def export_collection_dialog(self, folder: str = "") -> Dict[str, Any]:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            default_name = f"colecao-{folder}.json" if folder else "colecao-senior-api-client.json"
            result = win.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=default_name,
                file_types=("JSON (*.json)", "Todos os arquivos (*.*)"),
            )
            if not result:
                return {"success": False, "cancelled": True}
            save_path = Path(result[0] if isinstance(result, (list, tuple)) else result)
            payload = domain.export_favorites_collection(folder=folder or None)
            save_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            return {"success": True, "path": str(save_path), "count": len(payload["favorites"])}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def import_collection_dialog(self) -> Dict[str, Any]:
        try:
            if not webview or not webview.windows:
                return {"success": False, "error": "Janela principal não encontrada."}
            win = webview.windows[0]
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("JSON (*.json)", "Todos os arquivos (*.*)"),
            )
            if not result:
                return {"success": False, "cancelled": True}
            fp = Path(result[0] if isinstance(result, (list, tuple)) else result)
            if fp.stat().st_size > domain.MAX_RESPONSE_BYTES:
                return {"success": False, "error": "Arquivo excede o limite de 10 MB."}
            return domain.import_favorites_collection(fp.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def extract_response_value(self, body_text: str, path_expr: str) -> Dict[str, Any]:
        return domain.extract_json_path(body_text, path_expr)

    def set_session_var(self, name: str, value: str) -> Dict[str, Any]:
        clean = str(name or "").strip()
        if not clean:
            return {"success": False, "error": "Informe o nome da variável."}
        self.session_vars[clean] = str(value or "")
        return {"success": True, "session_vars": dict(self.session_vars)}

    def list_session_vars(self) -> Dict[str, Any]:
        return {"success": True, "session_vars": dict(self.session_vars)}

    def clear_session_vars(self) -> Dict[str, Any]:
        self.session_vars.clear()
        return {"success": True, "session_vars": {}}

    # ─────────────────────── cURL Seguro (#408) ───────────────────────

    def parse_curl(self, curl_text: str) -> Dict[str, Any]:
        return domain.parse_curl_command(curl_text)

    def build_curl(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = payload or {}
        try:
            url = domain.build_request_url(data)
        except Exception:
            url = str(data.get("url") or "")
        headers = dict(data.get("headers") or {})
        auth_headers = self.auth.get_auth_headers()
        existing_lower = {k.lower() for k in headers}
        for hk, hv in auth_headers.items():
            if hk.lower() not in existing_lower:
                headers[hk] = hv
        cmd = domain.build_curl_command(
            method=str(data.get("method") or "GET"),
            url=url,
            headers=headers,
            body_text=str(data.get("body_text") or ""),
            include_auth_placeholder=True,
        )
        return {"success": True, "curl": cmd}

    # ─────────────────────── Integração Stract JSON ───────────────────────

    def open_in_stract_json(self, response_text: str) -> Dict[str, Any]:
        return domain.open_response_in_stract_json(response_text)


def main() -> None:
    api = SeniorApiClientApi()
    ui_index = PLUGIN_DIR / "ui" / "index.html"
    window = create_plugin_window(
        title="Senior X API Client",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=1240,
        height=820,
        min_size=(900, 620),
    )

    if window is not None and hasattr(window, "events"):
        def _on_closing() -> None:
            api.auth.clear()
            api.session_vars.clear()

        window.events.closing += _on_closing

    if webview:
        webview.start(debug=False)


if __name__ == "__main__":
    main()
