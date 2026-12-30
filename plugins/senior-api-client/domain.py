"""Domínio do plugin senior-api-client (Senior X Bridge & JobConvo API v2).

100% Python stdlib — sem dependências externas obrigatórias:
- Logger diário estruturado com retenção automática de 7 dias e sanitização de segredos.
- Construtor de URLs Senior X Bridge, JobConvo API v2 e URL livre (http/https).
- Sessão Bearer em memória (login Senior X, refresh, manual, logout).
- Cliente HTTP com timeout configurável e limite de tamanho (10 MB).
- Parser OpenAPI/Swagger (.json e .yaml via PyYAML opcional ou fallback stdlib).
- Validação pré-envio e parser de erros (genericError Senior X, DRF/JobConvo, RFC 7807, FastAPI).
- DAO SQLite Central (Abordagem B — shared.db_utils.get_central_db_path()).
"""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

PLUGIN_ID = "senior-api-client"
DEFAULT_TIMEOUT_SEC = 30
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB
LOG_RETENTION_DAYS = 7
JOBCONVO_BASE_URL = "https://app.jobconvo.com/pt-br/api/v2/"
JOBCONVO_SWAGGER_URL = "https://app.jobconvo.com/pt-br/api/v2/public/swagger/"
SENIOR_X_DIRECT_LOGIN_URL = "https://api.senior.com.br/platform/authentication/login"

VALID_PRESETS = {"senior-x", "jobconvo", "custom"}
VALID_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
VALID_SENIOR_KINDS = {"queries", "actions", "entities"}

SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "proxy-authorization",
    "x-auth-token",
    "x-access-token",
}
SENSITIVE_BODY_KEYS = {
    "password",
    "passwd",
    "senha",
    "access_token",
    "refresh_token",
    "client_secret",
    "token",
    "secret",
    "jsontoken",
    "id_token",
    "api_key",
    "apikey",
}

_LOG_DATE_RE = re.compile(r"^senior-api-client-(\d{2})-(\d{2})-(\d{4})\.log$")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def _get_shared_db_utils():
    try:
        from shared import db_utils
    except ImportError:
        from plugins.shared import db_utils
    return db_utils


def get_central_db_path() -> Path:
    return _get_shared_db_utils().get_central_db_path()


def get_logs_dir() -> Path:
    return _get_shared_db_utils().get_central_logs_dir()


# ─────────────────────── Sanitização de Segredos ───────────────────────

def redact_inline_secrets(text: str) -> str:
    """Remove tokens Bearer e valores de senha/token em strings de log."""
    if not text:
        return ""
    out = _BEARER_RE.sub(r"\1[REDACTED]", str(text))
    out = re.sub(
        r'("(?:password|senha|access_token|refresh_token|client_secret|token|secret)"\s*:\s*)"[^"]*"',
        r'\1"[REDACTED]"',
        out,
        flags=re.IGNORECASE,
    )
    return out


def sanitize_headers(headers: Optional[dict[str, Any]], extra_sensitive: Optional[set[str]] = None) -> dict[str, str]:
    """Remove headers sensíveis antes de persistir no SQLite ou registrar em log."""
    if not isinstance(headers, dict):
        return {}
    blocked = SENSITIVE_HEADERS | {str(h).strip().lower() for h in (extra_sensitive or set()) if str(h).strip()}
    clean: dict[str, str] = {}
    for k, v in headers.items():
        key = str(k or "").strip()
        if not key:
            continue
        if key.lower() in blocked:
            continue
        clean[key] = redact_inline_secrets(str(v or ""))
    return clean


def _redact_json_value(value: Any) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).strip().lower() in SENSITIVE_BODY_KEYS:
                result[k] = "[REDACTED]"
            else:
                result[k] = _redact_json_value(v)
        return result
    if isinstance(value, list):
        return [_redact_json_value(item) for item in value]
    return value


def sanitize_body_text(body_text: str) -> str:
    """Sanitiza chaves sensíveis em JSON (ou aplica redação regex se não for JSON válido)."""
    raw = str(body_text or "")
    if not raw.strip():
        return ""
    try:
        parsed = json.loads(raw)
        redacted = _redact_json_value(parsed)
        return json.dumps(redacted, ensure_ascii=False, indent=2)
    except Exception:
        return redact_inline_secrets(raw)


# ─────────────────────── Logger Diário (Retenção 7 dias) ───────────────────────

_LAST_LOG_CLEANUP_DATE: dict[str, date] = {}
_LOG_CLEANUP_LOCK = threading.Lock()


def cleanup_old_logs(logs_dir: Optional[Path] = None, retention_days: int = LOG_RETENTION_DAYS, today: Optional[date] = None) -> int:
    target_dir = logs_dir or get_logs_dir()
    if not target_dir.is_dir():
        return 0
    ref_day = today or date.today()
    removed = 0
    for fp in target_dir.iterdir():
        if not fp.is_file():
            continue
        match = _LOG_DATE_RE.match(fp.name)
        if not match:
            continue
        try:
            file_day = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        except ValueError:
            continue
        if ref_day - file_day >= timedelta(days=retention_days):
            try:
                fp.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def write_log(level: str, event: str, message: str, logs_dir: Optional[Path] = None) -> Optional[Path]:
    try:
        target_dir = logs_dir or get_logs_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        today = date.today()
        dir_key = str(target_dir.resolve())
        with _LOG_CLEANUP_LOCK:
            if _LAST_LOG_CLEANUP_DATE.get(dir_key) != today:
                cleanup_old_logs(target_dir, today=today)
                _LAST_LOG_CLEANUP_DATE[dir_key] = today
        now = datetime.now()
        log_file = target_dir / f"senior-api-client-{now.strftime('%d-%m-%Y')}.log"
        safe_msg = redact_inline_secrets(str(message)).replace("\r", " ").replace("\n", " ")
        line = f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] [{level.upper()}] [{event}] {safe_msg}\n"
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(line)
        return log_file
    except Exception:
        return None


# ─────────────────────── Construtor de URLs ───────────────────────

def validate_http_url(url: str) -> str:
    clean = str(url or "").strip()
    if not clean:
        raise ValueError("URL não pode estar vazia.")
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Esquema de URL inválido ({parsed.scheme!r}). Use apenas http:// ou https://.")
    if not parsed.netloc:
        raise ValueError("URL sem host válido.")
    return clean


def append_query_params(url: str, query_params: Optional[dict[str, Any]]) -> str:
    if not query_params:
        return url
    parsed = urllib.parse.urlparse(url)
    existing = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    for k, v in query_params.items():
        key = str(k or "").strip()
        if not key:
            continue
        existing.append((key, "" if v is None else str(v)))
    new_query = urllib.parse.urlencode(existing)
    return urllib.parse.urlunparse(parsed._replace(query=new_query))


def build_senior_x_url(
    host: str,
    tenant: str,
    domain: str,
    service: str,
    kind: str,
    primitive: str,
    query_params: Optional[dict[str, Any]] = None,
) -> str:
    clean_host = str(host or "").strip()
    if not clean_host:
        raise ValueError("Informe o host da Senior X (ex.: platform.senior.com.br).")
    if not clean_host.startswith(("http://", "https://")):
        clean_host = f"https://{clean_host}"
    clean_host = clean_host.rstrip("/")

    clean_tenant = str(tenant or "").strip().strip("/")
    clean_domain = str(domain or "").strip().strip("/")
    clean_service = str(service or "").strip().strip("/")
    clean_kind = str(kind or "queries").strip().lower().strip("/")
    clean_primitive = str(primitive or "").strip().strip("/")

    if not clean_tenant:
        raise ValueError("Informe o tenant da Senior X.")
    if not clean_domain or not clean_service or not clean_primitive:
        raise ValueError("Informe domain, service e primitive da rota Senior X.")
    if clean_kind not in VALID_SENIOR_KINDS:
        raise ValueError(f"Tipo inválido ({clean_kind!r}). Use: queries, actions ou entities.")

    base = f"{clean_host}/t/{clean_tenant}/bridge/1.0/rest/{clean_domain}/{clean_service}/{clean_kind}/{clean_primitive}"
    return append_query_params(validate_http_url(base), query_params)


def build_jobconvo_url(path: str, query_params: Optional[dict[str, Any]] = None) -> str:
    clean_path = str(path or "").strip().lstrip("/")
    if clean_path.startswith(("http://", "https://")):
        url = clean_path
    else:
        url = urllib.parse.urljoin(JOBCONVO_BASE_URL, clean_path)
    return append_query_params(validate_http_url(url), query_params)


def build_request_url(payload: dict[str, Any]) -> str:
    preset = str(payload.get("preset") or "custom").strip().lower()
    query_params = payload.get("query_params") or {}
    if preset == "senior-x":
        return build_senior_x_url(
            host=payload.get("host", ""),
            tenant=payload.get("tenant", ""),
            domain=payload.get("domain", ""),
            service=payload.get("service", ""),
            kind=payload.get("kind", "queries"),
            primitive=payload.get("primitive", ""),
            query_params=query_params,
        )
    if preset == "jobconvo":
        raw_path = payload.get("url") or payload.get("primitive") or ""
        return build_jobconvo_url(raw_path, query_params=query_params)
    return append_query_params(validate_http_url(payload.get("url", "")), query_params)


# ─────────────────────── Cliente HTTP & Cancelamento ───────────────────────

_ACTIVE_REQUESTS_LOCK = threading.Lock()
_ACTIVE_REQUESTS: dict[str, threading.Event] = {}


def cancel_http_request(request_id: str) -> bool:
    rid = str(request_id or "").strip()
    if not rid:
        return False
    with _ACTIVE_REQUESTS_LOCK:
        ev = _ACTIVE_REQUESTS.get(rid)
        if ev is not None:
            ev.set()
            return True
    return False


def _read_bounded(resp: Any, max_bytes: int, cancel_event: Optional[threading.Event] = None) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Requisição cancelada pelo usuário.")
        chunk = resp.read(65536)
        if not chunk:
            break
        remaining = max_bytes - total
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            total += remaining
            truncated = True
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks), truncated


def execute_http_request(
    method: str,
    url: str,
    headers: Optional[dict[str, str]] = None,
    body_text: str = "",
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    max_bytes: int = MAX_RESPONSE_BYTES,
    request_id: str = "",
) -> dict[str, Any]:
    clean_method = str(method or "GET").strip().upper()
    if clean_method not in VALID_METHODS:
        return {"success": False, "error": f"Método HTTP não suportado: {clean_method}"}
    try:
        safe_url = validate_http_url(url)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}

    timeout = max(1, min(120, int(timeout_sec or DEFAULT_TIMEOUT_SEC)))
    req_headers: dict[str, str] = {"User-Agent": "Toolbox-SeniorApiClient/1.3.0"}
    if isinstance(headers, dict):
        for k, v in headers.items():
            key = str(k or "").strip()
            if key:
                req_headers[key] = str(v or "")

    data_bytes: Optional[bytes] = None
    if clean_method in ("POST", "PUT", "PATCH", "DELETE") and body_text is not None and str(body_text) != "":
        data_bytes = str(body_text).encode("utf-8")
        if not any(k.lower() == "content-type" for k in req_headers):
            req_headers["Content-Type"] = "application/json; charset=utf-8"

    rid = str(request_id or "").strip()
    cancel_event: Optional[threading.Event] = None
    if rid:
        cancel_event = threading.Event()
        with _ACTIVE_REQUESTS_LOCK:
            _ACTIVE_REQUESTS[rid] = cancel_event

    req = urllib.request.Request(safe_url, data=data_bytes, headers=req_headers, method=clean_method)
    started = time.monotonic()

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if cancel_event is not None and cancel_event.is_set():
                return {"success": False, "cancelled": True, "error": "Requisição cancelada pelo usuário."}
            raw_bytes, truncated = _read_bounded(resp, max_bytes, cancel_event=cancel_event)
            duration_ms = int((time.monotonic() - started) * 1000)
            resp_headers = {k: v for k, v in resp.headers.items()}
            text = raw_bytes.decode("utf-8", errors="replace")
            write_log("INFO", "http", f"{clean_method} {safe_url} -> {resp.status} ({duration_ms}ms, {len(raw_bytes)}B)")
            return {
                "success": True,
                "status_code": int(resp.status),
                "reason": str(getattr(resp, "reason", "") or ""),
                "duration_ms": duration_ms,
                "size_bytes": len(raw_bytes),
                "truncated": truncated,
                "headers": resp_headers,
                "body": text,
                "url": safe_url,
                "method": clean_method,
            }
    except urllib.error.HTTPError as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        raw_bytes, truncated = _read_bounded(exc, max_bytes, cancel_event=cancel_event)
        resp_headers = {k: v for k, v in (exc.headers.items() if exc.headers else [])}
        text = raw_bytes.decode("utf-8", errors="replace")
        write_log("WARN", "http", f"{clean_method} {safe_url} -> {exc.code} ({duration_ms}ms)")
        return {
            "success": True,
            "status_code": int(exc.code),
            "reason": str(exc.reason or ""),
            "duration_ms": duration_ms,
            "size_bytes": len(raw_bytes),
            "truncated": truncated,
            "headers": resp_headers,
            "body": text,
            "url": safe_url,
            "method": clean_method,
        }
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        is_cancelled = cancel_event is not None and cancel_event.is_set()
        write_log("INFO" if is_cancelled else "ERROR", "http", f"{clean_method} {safe_url} {'cancelada' if is_cancelled else f'falhou: {exc}'}")
        return {
            "success": False,
            "cancelled": is_cancelled,
            "duration_ms": duration_ms,
            "error": "Requisição cancelada pelo usuário." if is_cancelled else redact_inline_secrets(str(exc)),
        }
    finally:
        if rid:
            with _ACTIVE_REQUESTS_LOCK:
                _ACTIVE_REQUESTS.pop(rid, None)


# ─────────────────────── Autenticação Senior X (SOMENTE EM MEMÓRIA) ───────────────────────

def _extract_token_payload(raw_body: str) -> dict[str, Any]:
    """Extrai access_token, refresh_token e expires_in da resposta Senior X (jsonToken pode ser string JSON)."""
    parsed = json.loads(raw_body)
    token_obj: Any = parsed.get("jsonToken") if isinstance(parsed, dict) else None
    if isinstance(token_obj, str):
        token_obj = json.loads(token_obj)
    if not isinstance(token_obj, dict):
        token_obj = parsed if isinstance(parsed, dict) else {}

    access_token = str(token_obj.get("access_token") or "").strip()
    if not access_token:
        raise ValueError("Resposta de autenticação não contém 'access_token'.")
    refresh_token = str(token_obj.get("refresh_token") or "").strip()
    try:
        expires_in = int(token_obj.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_in": expires_in,
        "token_type": str(token_obj.get("token_type") or "Bearer"),
    }


class AuthSessionStore:
    """Mantém credenciais de autenticação (Bearer, API Key, Basic, POST Login) EXCLUSIVAMENTE em memória."""

    def __init__(self) -> None:
        self._access_token: str = ""
        self._refresh_token: str = ""
        self._expires_at: float = 0.0
        self._source: str = ""
        self._host: str = ""
        self._tenant: str = ""
        self._login_mode: str = "bridge"
        self._header_name: str = "Authorization"
        self._header_value: str = ""

    def set_token_data(
        self,
        access_token: str,
        refresh_token: str = "",
        expires_in: int = 0,
        source: str = "login",
        host: str = "",
        tenant: str = "",
        login_mode: str = "bridge",
    ) -> dict[str, Any]:
        clean_access = str(access_token or "").strip()
        if clean_access.lower().startswith("bearer "):
            clean_access = clean_access[7:].strip()
        self._access_token = clean_access
        self._refresh_token = str(refresh_token or "").strip()
        self._expires_at = (time.time() + max(0, int(expires_in or 0))) if expires_in else 0.0
        self._source = source
        self._host = host
        self._tenant = tenant
        self._login_mode = login_mode
        self._header_name = "Authorization"
        self._header_value = f"Bearer {clean_access}" if clean_access else ""
        return self.get_status()

    def set_api_key(self, api_key: str, header_name: str = "X-API-Key") -> dict[str, Any]:
        clean_key = str(api_key or "").strip()
        clean_header = str(header_name or "X-API-Key").strip()
        if not clean_key:
            raise ValueError("Informe a chave de API / token.")
        if not clean_header or any(ch in clean_header for ch in ("\r", "\n", ":")):
            raise ValueError("Nome de header inválido.")
        self._access_token = ""
        self._refresh_token = ""
        self._expires_at = 0.0
        self._source = "api-key"
        self._host = ""
        self._tenant = ""
        self._login_mode = "api-key"
        self._header_name = clean_header
        self._header_value = clean_key
        return self.get_status()

    def set_basic_auth(self, username: str, password: str) -> dict[str, Any]:
        user = str(username or "")
        pwd = str(password or "")
        if not user:
            raise ValueError("Informe o usuário para Basic Auth.")
        encoded = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
        self._access_token = ""
        self._refresh_token = ""
        self._expires_at = 0.0
        self._source = "basic"
        self._host = ""
        self._tenant = ""
        self._login_mode = "basic"
        self._header_name = "Authorization"
        self._header_value = f"Basic {encoded}"
        return self.get_status()

    def clear(self) -> dict[str, Any]:
        self._access_token = ""
        self._refresh_token = ""
        self._expires_at = 0.0
        self._source = ""
        self._host = ""
        self._tenant = ""
        self._header_name = "Authorization"
        self._header_value = ""
        return self.get_status()

    def get_auth_header(self) -> Optional[str]:
        if self._header_value and self._header_name.lower() == "authorization":
            return self._header_value
        if self._access_token:
            return f"Bearer {self._access_token}"
        return None

    def get_auth_headers(self) -> dict[str, str]:
        if self._header_value and self._header_name:
            return {self._header_name: self._header_value}
        if self._access_token:
            return {"Authorization": f"Bearer {self._access_token}"}
        return {}

    def get_status(self) -> dict[str, Any]:
        has_auth = bool(self._header_value or self._access_token)
        remaining = max(0, int(round(self._expires_at - time.time()))) if self._expires_at else 0
        return {
            "authenticated": has_auth,
            "auth_header_name": self._header_name if has_auth else "",
            "has_refresh_token": bool(self._refresh_token),
            "expires_at": self._expires_at,
            "expires_in_remaining": remaining,
            "expired": bool(has_auth and self._expires_at and remaining <= 0),
            "source": self._source,
            "host": self._host,
            "tenant": self._tenant,
            "login_mode": self._login_mode,
        }

    def login_token_endpoint(
        self,
        url: str,
        payload: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        http_fn=execute_http_request,
    ) -> dict[str, Any]:
        """Envia POST JSON para um endpoint de login configurável e extrai token/access_token/access."""
        try:
            safe_url = validate_http_url(url)
        except ValueError as exc:
            return {"success": False, "error": str(exc)}
        req_headers = {"Content-Type": "application/json"}
        if isinstance(headers, dict):
            for k, v in headers.items():
                key = str(k or "").strip()
                if key:
                    req_headers[key] = str(v or "")
        body = json.dumps(payload or {}, ensure_ascii=False)
        resp = http_fn("POST", safe_url, headers=req_headers, body_text=body)
        if not resp.get("success"):
            return {"success": False, "error": resp.get("error") or "Falha ao conectar no endpoint de login."}
        status = int(resp.get("status_code") or 0)
        if status < 200 or status >= 300:
            err_info = parse_api_error(resp.get("body", ""), status)
            msg = err_info.get("summary") or f"Falha no login (HTTP {status})."
            return {"success": False, "status_code": status, "error": msg}
        try:
            parsed = json.loads(resp.get("body", "") or "{}")
            token_obj: Any = parsed.get("jsonToken") if isinstance(parsed, dict) else None
            if isinstance(token_obj, str):
                token_obj = json.loads(token_obj)
            if not isinstance(token_obj, dict):
                token_obj = parsed if isinstance(parsed, dict) else {}
            access_token = str(
                token_obj.get("access_token")
                or token_obj.get("token")
                or token_obj.get("access")
                or ""
            ).strip()
            if not access_token:
                raise ValueError("Resposta não contém 'token', 'access_token' ou 'access'.")
            refresh_token = str(token_obj.get("refresh_token") or token_obj.get("refresh") or "").strip()
            try:
                expires_in = int(token_obj.get("expires_in") or 0)
            except (TypeError, ValueError):
                expires_in = 0
        except Exception as exc:
            return {"success": False, "error": str(exc)}

        status_info = self.set_token_data(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
            source="post-login",
            login_mode="post-login",
        )
        write_log("INFO", "auth", f"Login via endpoint POST concluído ({safe_url})")
        return {"success": True, **status_info}

    def login_senior_x(
        self,
        host: str,
        tenant: str,
        username: str,
        password: str,
        login_mode: str = "bridge",
        http_fn=execute_http_request,
    ) -> dict[str, Any]:
        if not username or not password:
            return {"success": False, "error": "Informe usuário e senha."}
        mode = "direct" if str(login_mode).lower() == "direct" else "bridge"
        if mode == "direct":
            login_url = SENIOR_X_DIRECT_LOGIN_URL
        else:
            try:
                login_url = build_senior_x_url(host, tenant, "platform", "authentication", "actions", "login")
            except ValueError as exc:
                return {"success": False, "error": str(exc)}

        payload = json.dumps({"username": username, "password": password})
        resp = http_fn("POST", login_url, headers={"Content-Type": "application/json"}, body_text=payload)
        if not resp.get("success"):
            return {"success": False, "error": resp.get("error") or "Falha ao conectar no servidor de login."}
        status = int(resp.get("status_code") or 0)
        if status < 200 or status >= 300:
            err_info = parse_api_error(resp.get("body", ""), status)
            msg = err_info.get("summary") or f"Falha na autenticação (HTTP {status})."
            return {"success": False, "status_code": status, "error": msg}
        try:
            tok = _extract_token_payload(resp.get("body", ""))
        except Exception as exc:
            return {"success": False, "error": str(exc)}

        status_info = self.set_token_data(
            access_token=tok["access_token"],
            refresh_token=tok["refresh_token"],
            expires_in=tok["expires_in"],
            source="login",
            host=host,
            tenant=tenant,
            login_mode=mode,
        )
        write_log("INFO", "auth", f"Login Senior X concluído ({mode}, expires_in={tok['expires_in']}s)")
        return {"success": True, **status_info}

    def refresh_senior_x_token(self, http_fn=execute_http_request) -> dict[str, Any]:
        if not self._refresh_token:
            return {"success": False, "error": "Nenhum refresh_token disponível em memória."}
        if self._login_mode == "direct":
            refresh_url = "https://api.senior.com.br/platform/authentication/refreshToken"
        else:
            try:
                refresh_url = build_senior_x_url(
                    self._host, self._tenant, "platform", "authentication", "actions", "refreshToken"
                )
            except ValueError as exc:
                return {"success": False, "error": str(exc)}

        payload = json.dumps({"refreshToken": self._refresh_token})
        resp = http_fn("POST", refresh_url, headers={"Content-Type": "application/json"}, body_text=payload)
        if not resp.get("success"):
            return {"success": False, "error": resp.get("error") or "Falha ao renovar token."}
        status = int(resp.get("status_code") or 0)
        if status < 200 or status >= 300:
            return {"success": False, "status_code": status, "error": f"Falha ao renovar sessão (HTTP {status})."}
        try:
            tok = _extract_token_payload(resp.get("body", ""))
        except Exception as exc:
            return {"success": False, "error": str(exc)}

        status_info = self.set_token_data(
            access_token=tok["access_token"],
            refresh_token=tok["refresh_token"] or self._refresh_token,
            expires_in=tok["expires_in"],
            source="refresh",
            host=self._host,
            tenant=self._tenant,
            login_mode=self._login_mode,
        )
        write_log("INFO", "auth", f"Token Senior X renovado (expires_in={tok['expires_in']}s)")
        return {"success": True, **status_info}


# ─────────────────────── Parser OpenAPI / Swagger (JSON & YAML) ───────────────────────

def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if val == "" or val.lower() in ("null", "~"):
        return None
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in inner.split(",")]
    if re.fullmatch(r"-?\d+", val):
        try:
            return int(val)
        except ValueError:
            pass
    if re.fullmatch(r"-?\d+\.\d+", val):
        try:
            return float(val)
        except ValueError:
            pass
    return val


def _parse_yaml_subset(text: str) -> Any:
    """Parser YAML minimalista em stdlib para contratos OpenAPI/Swagger simples."""
    lines: list[tuple[int, str]] = []
    for raw in text.replace("\r\n", "\n").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, stripped))

    if not lines:
        return {}

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        indent, content = lines[idx]
        if content.startswith("- "):
            arr: list[Any] = []
            while idx < len(lines):
                cur_indent, cur_content = lines[idx]
                if cur_indent < indent or not cur_content.startswith("- "):
                    break
                item_raw = cur_content[2:].strip()
                idx += 1
                if ":" in item_raw and not item_raw.startswith(("http://", "https://", '"', "'")):
                    k, v = item_raw.split(":", 1)
                    obj: dict[str, Any] = {k.strip(): _parse_yaml_scalar(v) if v.strip() else None}
                    if idx < len(lines) and lines[idx][0] > cur_indent:
                        nested, idx = _parse_block(idx, cur_indent + 1)
                        if isinstance(nested, dict):
                            obj.update(nested)
                    arr.append(obj)
                elif item_raw:
                    arr.append(_parse_yaml_scalar(item_raw))
                elif idx < len(lines) and lines[idx][0] > cur_indent:
                    nested, idx = _parse_block(idx, cur_indent + 1)
                    arr.append(nested)
            return arr, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines):
            cur_indent, cur_content = lines[idx]
            if cur_indent < min_indent or cur_indent < indent:
                break
            if cur_content.startswith("- "):
                break
            if ":" not in cur_content:
                idx += 1
                continue
            key_raw, val_raw = cur_content.split(":", 1)
            key = key_raw.strip().strip('"').strip("'")
            val_clean = val_raw.strip()
            idx += 1
            if val_clean and val_clean not in ("|", ">", "|-", ">-"):
                mapping[key] = _parse_yaml_scalar(val_clean)
            elif idx < len(lines) and lines[idx][0] > cur_indent:
                nested, idx = _parse_block(idx, cur_indent + 1)
                mapping[key] = nested
            else:
                mapping[key] = None
        return mapping, idx

    parsed, _ = _parse_block(0, 0)
    return parsed


def load_openapi_from_text(raw_text: str) -> dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Contrato OpenAPI/Swagger vazio.")
    if text.startswith("{"):
        spec = json.loads(text)
    else:
        try:
            import yaml  # type: ignore

            spec = yaml.safe_load(text)
        except ImportError:
            spec = _parse_yaml_subset(text)
    if not isinstance(spec, dict) or ("paths" not in spec and "openapi" not in spec and "swagger" not in spec):
        raise ValueError("Arquivo não parece ser um contrato OpenAPI/Swagger válido.")
    return spec


def load_openapi_from_file(file_path: str) -> dict[str, Any]:
    path = Path(str(file_path or "").strip())
    if not path.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")
    if path.stat().st_size > MAX_RESPONSE_BYTES:
        raise ValueError("Contrato excede o limite de 10 MB.")
    raw = path.read_text(encoding="utf-8", errors="replace")
    return load_openapi_from_text(raw)


def load_openapi_from_url(url: str, timeout_sec: int = DEFAULT_TIMEOUT_SEC) -> dict[str, Any]:
    safe_url = validate_http_url(url)
    resp = execute_http_request("GET", safe_url, timeout_sec=timeout_sec)
    if not resp.get("success"):
        raise ValueError(resp.get("error") or "Falha ao baixar contrato OpenAPI.")
    status = int(resp.get("status_code") or 0)
    if status < 200 or status >= 300:
        raise ValueError(f"Erro HTTP {status} ao baixar contrato OpenAPI.")
    return load_openapi_from_text(resp.get("body", ""))


def _resolve_ref(spec: dict[str, Any], schema: Any, depth: int = 0) -> dict[str, Any]:
    if not isinstance(schema, dict) or depth > 8:
        return {}
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        node: Any = spec
        for part in ref[2:].split("/"):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return {}
        return _resolve_ref(spec, node, depth + 1)
    return schema


def extract_openapi_base_url(spec: dict[str, Any], fallback_url: str = "") -> str:
    """Resolve base_url na ordem: OpenAPI 3.x servers[0].url -> Swagger 2.0 -> fallback_url."""
    if not isinstance(spec, dict):
        return str(fallback_url or "").strip()

    # 1. OpenAPI 3.x: servers[0].url
    servers = spec.get("servers")
    if isinstance(servers, list) and servers:
        first = servers[0]
        if isinstance(first, dict) and str(first.get("url") or "").strip():
            return str(first["url"]).strip().rstrip("/")

    # 2. Swagger 2.0: schemes[0]://host + basePath
    host = str(spec.get("host") or "").strip()
    if host:
        schemes = spec.get("schemes")
        scheme = str(schemes[0]).strip().lower() if isinstance(schemes, list) and schemes else "https"
        if scheme not in ("http", "https"):
            scheme = "https"
        base_path = str(spec.get("basePath") or "").strip()
        if base_path and not base_path.startswith("/"):
            base_path = "/" + base_path
        return f"{scheme}://{host}{base_path}".rstrip("/")

    # 3. Fallback explícito (ex.: JOBCONVO_BASE_URL ou origem da URL importada)
    fb = str(fallback_url or "").strip()
    if fb.startswith(("http://", "https://")):
        parsed = urllib.parse.urlparse(fb)
        if parsed.path.endswith((".json", ".yaml", ".yml")) or "/swagger" in parsed.path.lower():
            return f"{parsed.scheme}://{parsed.netloc}"
        return fb.rstrip("/")
    return ""


def extract_security_schemes(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Extrai esquemas de autenticação de OpenAPI 3.x (components.securitySchemes) e Swagger 2.0 (securityDefinitions)."""
    if not isinstance(spec, dict):
        return []
    raw_schemes = (
        (spec.get("components") or {}).get("securitySchemes")
        if isinstance(spec.get("components"), dict)
        else None
    ) or spec.get("securityDefinitions")
    if not isinstance(raw_schemes, dict):
        return []
    result: list[dict[str, str]] = []
    for name, info in raw_schemes.items():
        if not isinstance(info, dict):
            continue
        result.append({
            "name": str(name),
            "type": str(info.get("type") or ""),
            "scheme": str(info.get("scheme") or ""),
            "in": str(info.get("in") or ""),
            "header_name": str(info.get("name") or ""),
            "description": str(info.get("description") or "").strip()[:160],
        })
    return result


def list_openapi_endpoints(spec: dict[str, Any], base_url: str = "") -> list[dict[str, Any]]:
    paths = spec.get("paths") or {}
    if not isinstance(paths, dict):
        return []
    resolved_base = str(base_url or "").strip().rstrip("/") or extract_openapi_base_url(spec)
    endpoints: list[dict[str, Any]] = []
    for path, methods_obj in paths.items():
        if not isinstance(methods_obj, dict):
            continue
        path_str = str(path)
        for method, op in methods_obj.items():
            m = method.upper()
            if m in VALID_METHODS and isinstance(op, dict):
                full_url = f"{resolved_base}/{path_str.lstrip('/')}" if resolved_base else path_str
                raw_tags = op.get("tags")
                tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
                endpoints.append({
                    "method": m,
                    "path": path_str,
                    "full_url": full_url,
                    "summary": str(op.get("summary") or op.get("description") or "").strip()[:160],
                    "tags": tags,
                })
    return endpoints


def _extract_request_schema(spec: dict[str, Any], path: str, method: str) -> dict[str, Any]:
    paths = spec.get("paths") or {}
    op = None
    target_method = str(method or "POST").lower()
    if path in paths and isinstance(paths[path], dict):
        op = paths[path].get(target_method)
    else:
        for p, methods_obj in paths.items():
            if not isinstance(methods_obj, dict):
                continue
            if path.endswith(p) or p.endswith(path):
                if target_method in methods_obj:
                    op = methods_obj[target_method]
                    break
    if not isinstance(op, dict):
        return {}

    # OpenAPI 3.x
    req_body = op.get("requestBody")
    if isinstance(req_body, dict):
        req_body = _resolve_ref(spec, req_body)
        content = req_body.get("content") or {}
        if isinstance(content, dict):
            json_entry = content.get("application/json") or next(iter(content.values()), None)
            if isinstance(json_entry, dict) and isinstance(json_entry.get("schema"), dict):
                return _resolve_ref(spec, json_entry["schema"])

    # Swagger 2.0
    for param in op.get("parameters") or []:
        if not isinstance(param, dict):
            continue
        p = _resolve_ref(spec, param)
        if p.get("in") == "body" and isinstance(p.get("schema"), dict):
            return _resolve_ref(spec, p["schema"])

    return {}


def _flatten_schema_rules(
    spec: dict[str, Any],
    schema: dict[str, Any],
    prefix: str = "",
    depth: int = 0,
) -> list[dict[str, Any]]:
    if depth > 4:
        return []
    resolved = _resolve_ref(spec, schema)
    props = resolved.get("properties")
    if not isinstance(props, dict):
        return []
    required_set = set(resolved.get("required") or [])
    rules: list[dict[str, Any]] = []
    for field_name, field_schema_raw in props.items():
        field_schema = _resolve_ref(spec, field_schema_raw)
        full_name = f"{prefix}.{field_name}" if prefix else str(field_name)
        ftype = str(field_schema.get("type") or ("object" if "properties" in field_schema else "any"))
        fmt_parts: list[str] = []
        if field_schema.get("format"):
            fmt_parts.append(str(field_schema["format"]))
        if isinstance(field_schema.get("enum"), list):
            enum_vals = ", ".join(str(x) for x in field_schema["enum"][:8])
            fmt_parts.append(f"enum: {enum_vals}")
        rules.append({
            "field": full_name,
            "type": ftype,
            "required": field_name in required_set,
            "format": " | ".join(fmt_parts),
            "description": str(field_schema.get("description") or "").strip(),
            "example": field_schema.get("example"),
            "enum": field_schema.get("enum"),
        })
        if ftype == "object" and isinstance(field_schema.get("properties"), dict):
            rules.extend(_flatten_schema_rules(spec, field_schema, full_name, depth + 1))
    return rules


def extract_endpoint_rules(spec: dict[str, Any], path: str, method: str) -> dict[str, Any]:
    schema = _extract_request_schema(spec, path, method)
    rules = _flatten_schema_rules(spec, schema) if schema else []
    return {
        "has_schema": bool(schema),
        "schema": schema,
        "rules": rules,
    }


def _build_example_value(spec: dict[str, Any], schema: dict[str, Any], depth: int = 0) -> Any:
    if depth > 4:
        return None
    s = _resolve_ref(spec, schema)
    if "example" in s and s["example"] is not None:
        return s["example"]
    if isinstance(s.get("enum"), list) and s["enum"]:
        return s["enum"][0]
    t = str(s.get("type") or "")
    if t == "object" or isinstance(s.get("properties"), dict):
        obj: dict[str, Any] = {}
        for k, v in (s.get("properties") or {}).items():
            obj[k] = _build_example_value(spec, v, depth + 1)
        return obj
    if t == "array":
        items = s.get("items") or {}
        return [_build_example_value(spec, items, depth + 1)]
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    if t == "boolean":
        return False
    fmt = str(s.get("format") or "").lower()
    if fmt == "date":
        return "2026-01-01"
    if fmt == "date-time":
        return "2026-01-01T12:00:00Z"
    if fmt == "email":
        return "usuario@exemplo.com.br"
    return "string"


def generate_example_payload(spec: dict[str, Any], path: str, method: str) -> str:
    schema = _extract_request_schema(spec, path, method)
    if not schema:
        return "{}"
    example = _build_example_value(spec, schema)
    return json.dumps(example, indent=2, ensure_ascii=False)


def _matches_openapi_type(expected_type: str, value: Any) -> bool:
    t = str(expected_type or "").lower()
    if not t or t == "any":
        return True
    if t == "string":
        return isinstance(value, str)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    return True


def validate_payload_against_schema(
    body_text: str,
    spec: Optional[dict[str, Any]],
    path: str,
    method: str,
) -> list[dict[str, Any]]:
    if not spec:
        return []
    info = extract_endpoint_rules(spec, path, method)
    rules = info.get("rules") or []
    if not rules:
        return []
    try:
        payload = json.loads(body_text or "{}")
    except Exception as exc:
        return [{"field": "$body", "issue": f"JSON inválido: {exc}", "expected_type": "object", "received": "texto inválido"}]
    if not isinstance(payload, dict):
        return [{"field": "$body", "issue": "Body deve ser um objeto JSON.", "expected_type": "object", "received": type(payload).__name__}]

    issues: list[dict[str, Any]] = []
    for rule in rules:
        parts = rule["field"].split(".")
        cur: Any = payload
        missing = False
        for part in parts:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                missing = True
                break
        if missing:
            if rule["required"]:
                issues.append({
                    "field": rule["field"],
                    "issue": "Campo obrigatório ausente",
                    "expected_type": rule["type"],
                    "received": "(ausente)",
                })
        elif cur is None and rule["required"]:
            issues.append({
                "field": rule["field"],
                "issue": "Campo obrigatório nulo",
                "expected_type": rule["type"],
                "received": "null",
            })
        elif cur is not None and not _matches_openapi_type(rule["type"], cur):
            issues.append({
                "field": rule["field"],
                "issue": "Tipo incompatível",
                "expected_type": rule["type"],
                "received": type(cur).__name__,
            })
    return issues


# ─────────────────────── Parser de Erros (genericError / DRF / RFC 7807) ───────────────────────

def parse_api_error(
    body_text: str,
    status_code: int = 0,
    spec: Optional[dict[str, Any]] = None,
    path: str = "",
    method: str = "",
) -> dict[str, Any]:
    """Interpreta erros Senior X genericError, DRF/JobConvo, RFC 7807 e FastAPI."""
    rule_map: dict[str, dict[str, Any]] = {}
    if spec and path:
        for r in extract_endpoint_rules(spec, path, method).get("rules", []):
            rule_map[r["field"]] = r

    raw = str(body_text or "").strip()
    if not raw:
        return {"format": "empty", "summary": f"Erro HTTP {status_code}" if status_code else "", "items": [], "dependency": None}

    try:
        data = json.loads(raw)
    except Exception:
        return {"format": "text", "summary": raw[:300], "items": [], "dependency": None}

    if not isinstance(data, dict):
        return {"format": "json", "summary": str(data)[:300], "items": [], "dependency": None}

    items: list[dict[str, Any]] = []
    fmt = "generic"
    summary = str(data.get("message") or data.get("detail") or data.get("title") or data.get("error") or "").strip()
    dependency = data.get("dependency") if isinstance(data.get("dependency"), dict) else None

    # 1. Senior X genericError (message, reason, errorCode, fieldErrors[])
    if "fieldErrors" in data or "errorCode" in data or "reason" in data:
        fmt = "senior-genericError"
        if not summary and data.get("reason"):
            summary = str(data.get("reason"))
        for fe in data.get("fieldErrors") or []:
            if not isinstance(fe, dict):
                continue
            field = str(fe.get("field") or fe.get("name") or "")
            msg = str(fe.get("message") or fe.get("error") or "Inválido")
            expected = rule_map.get(field, {}).get("type", str(fe.get("expectedType") or ""))
            items.append({
                "field": field,
                "issue": msg,
                "expected_type": expected,
                "received": str(fe.get("received") if fe.get("received") is not None else fe.get("rejectedValue", "")),
            })

    # 2. FastAPI (detail como lista)
    elif isinstance(data.get("detail"), list):
        fmt = "fastapi"
        for err in data["detail"]:
            if not isinstance(err, dict):
                continue
            loc = [str(p) for p in (err.get("loc") or []) if str(p) != "body"]
            field = ".".join(loc)
            items.append({
                "field": field,
                "issue": str(err.get("msg") or "Inválido"),
                "expected_type": rule_map.get(field, {}).get("type", str(err.get("type") or "")),
                "received": str(err.get("input", "")),
            })

    # 3. RFC 7807 (type, title, status, detail)
    elif any(k in data for k in ("title", "instance")) and "detail" in data:
        fmt = "rfc7807"
        summary = f"{data.get('title', '')}: {data.get('detail', '')}".strip(": ")

    # 4. DRF / JobConvo ({ "campo": ["mensagem"] })
    else:
        drf_found = False
        for key, val in data.items():
            if isinstance(val, list) and val and all(isinstance(x, str) for x in val):
                drf_found = True
                items.append({
                    "field": str(key),
                    "issue": "; ".join(val),
                    "expected_type": rule_map.get(str(key), {}).get("type", ""),
                    "received": "",
                })
        if drf_found:
            fmt = "drf"
            if not summary:
                summary = f"Erro de validação em {len(items)} campo(s)."

    return {
        "format": fmt,
        "summary": summary or (f"Erro HTTP {status_code}" if status_code else "Erro na requisição"),
        "reason": str(data.get("reason") or ""),
        "errorCode": str(data.get("errorCode") or ""),
        "dependency": dependency,
        "items": items,
    }


def _default_for_type(expected_type: str) -> Any:
    t = str(expected_type or "").lower()
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    if t == "boolean":
        return False
    if t == "array":
        return []
    if t == "object":
        return {}
    return ""


def insert_missing_fields(body_text: str, error_items: list[dict[str, Any]]) -> str:
    """Insere campos faltantes/reportados no JSON atual sem sobrescrever valores já preenchidos."""
    try:
        payload = json.loads(body_text or "{}")
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}

    for item in error_items or []:
        field_path = str(item.get("field") or "").strip()
        if not field_path or field_path.startswith("$"):
            continue
        parts = field_path.split(".")
        cur = payload
        for part in parts[:-1]:
            if part not in cur or not isinstance(cur[part], dict):
                cur[part] = {}
            cur = cur[part]
        leaf = parts[-1]
        if leaf not in cur:
            cur[leaf] = _default_for_type(str(item.get("expected_type") or ""))

    return json.dumps(payload, indent=2, ensure_ascii=False)


# ─────────────────────── DAO SQLite Central (Abordagem B) ───────────────────────

def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else get_central_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[Path] = None) -> Path:
    target = Path(db_path) if db_path else get_central_db_path()
    with _connect(target) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS plugin_senior_api_client_favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                preset TEXT NOT NULL DEFAULT 'senior-x',
                method TEXT NOT NULL,
                host TEXT,
                tenant TEXT,
                domain TEXT,
                service TEXT,
                kind TEXT,
                primitive TEXT,
                url TEXT NOT NULL,
                headers_json TEXT DEFAULT '{}',
                query_params_json TEXT DEFAULT '{}',
                body_text TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS plugin_senior_api_client_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                preset TEXT NOT NULL DEFAULT 'senior-x',
                method TEXT NOT NULL,
                url TEXT NOT NULL,
                status_code INTEGER,
                duration_ms INTEGER,
                body_text TEXT DEFAULT '',
                headers_sanitized_json TEXT DEFAULT '{}',
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_senior_api_history_created
                ON plugin_senior_api_client_history(created_at DESC);

            CREATE TABLE IF NOT EXISTS plugin_senior_api_client_prefs (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS plugin_senior_api_client_environments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                variables_json TEXT NOT NULL DEFAULT '{}',
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );
            """
        )
        # Migração idempotente: adiciona coluna `folder` em plugin_senior_api_client_favorites (#409)
        cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(plugin_senior_api_client_favorites)").fetchall()
        }
        if "folder" not in cols:
            conn.execute(
                "ALTER TABLE plugin_senior_api_client_favorites ADD COLUMN folder TEXT DEFAULT ''"
            )
        conn.commit()
    return target


# ─────────────────────── Preferências de UI (SQLite Central) ───────────────────────

DEFAULT_UI_PREFS: dict[str, Any] = {
    "theme": "dark",
    "zoom_percent": 100,
    "sidebar_collapsed": False,
    "split_layout": "side",
}
ALLOWED_UI_PREF_KEYS = set(DEFAULT_UI_PREFS.keys())


def get_ui_prefs(db_path: Optional[Path] = None) -> dict[str, Any]:
    init_db(db_path)
    prefs = dict(DEFAULT_UI_PREFS)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM plugin_senior_api_client_prefs").fetchall()
    for row in rows:
        key = str(row["key"])
        if key not in ALLOWED_UI_PREF_KEYS:
            continue
        raw = row["value"]
        try:
            val = json.loads(raw)
        except Exception:
            val = raw
        if key == "theme" and val in ("dark", "light"):
            prefs[key] = val
        elif key == "zoom_percent":
            try:
                z = int(val)
                prefs[key] = max(60, min(200, z))
            except (TypeError, ValueError):
                pass
        elif key == "sidebar_collapsed":
            prefs[key] = bool(val)
        elif key == "split_layout" and val in ("side", "stacked"):
            prefs[key] = val
    return prefs


def set_ui_prefs(prefs: dict[str, Any], db_path: Optional[Path] = None) -> dict[str, Any]:
    if not isinstance(prefs, dict):
        return get_ui_prefs(db_path)
    init_db(db_path)
    updates: list[tuple[str, str]] = []
    for key, val in prefs.items():
        if key not in ALLOWED_UI_PREF_KEYS:
            continue
        if key == "theme":
            if val not in ("dark", "light"):
                continue
            updates.append((key, json.dumps(val)))
        elif key == "zoom_percent":
            try:
                z = max(60, min(200, int(val)))
            except (TypeError, ValueError):
                continue
            updates.append((key, json.dumps(z)))
        elif key == "sidebar_collapsed":
            updates.append((key, json.dumps(bool(val))))
        elif key == "split_layout":
            if val not in ("side", "stacked"):
                continue
            updates.append((key, json.dumps(val)))
    if updates:
        with _connect(db_path) as conn:
            for key, json_val in updates:
                conn.execute(
                    """
                    INSERT INTO plugin_senior_api_client_prefs (key, value, updated_at)
                    VALUES (?, ?, datetime('now'))
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now')
                    """,
                    (key, json_val),
                )
            conn.commit()
    return get_ui_prefs(db_path)


def save_favorite(fav: dict[str, Any], db_path: Optional[Path] = None) -> dict[str, Any]:
    init_db(db_path)
    name = str(fav.get("name") or "").strip()
    if not name:
        raise ValueError("Informe um nome para o favorito.")
    preset = str(fav.get("preset") or "senior-x").strip().lower()
    if preset not in VALID_PRESETS:
        preset = "custom"
    method = str(fav.get("method") or "GET").strip().upper()
    if method not in VALID_METHODS:
        method = "GET"

    safe_headers = sanitize_headers(fav.get("headers") or {})
    safe_body = sanitize_body_text(fav.get("body_text") or "")
    qparams_json = json.dumps(fav.get("query_params") or {}, ensure_ascii=False)
    headers_json = json.dumps(safe_headers, ensure_ascii=False)

    fav_id = fav.get("id")
    folder = str(fav.get("folder") or "").strip()
    with _connect(db_path) as conn:
        if fav_id:
            conn.execute(
                """
                UPDATE plugin_senior_api_client_favorites
                   SET name=?, folder=?, preset=?, method=?, host=?, tenant=?, domain=?, service=?,
                       kind=?, primitive=?, url=?, headers_json=?, query_params_json=?,
                       body_text=?, updated_at=datetime('now')
                 WHERE id=?
                """,
                (
                    name, folder, preset, method, fav.get("host", ""), fav.get("tenant", ""),
                    fav.get("domain", ""), fav.get("service", ""), fav.get("kind", "queries"),
                    fav.get("primitive", ""), str(fav.get("url") or ""),
                    headers_json, qparams_json, safe_body, int(fav_id),
                ),
            )
            saved_id = int(fav_id)
        else:
            cur = conn.execute(
                """
                INSERT INTO plugin_senior_api_client_favorites
                    (name, folder, preset, method, host, tenant, domain, service, kind, primitive, url,
                     headers_json, query_params_json, body_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name, folder, preset, method, fav.get("host", ""), fav.get("tenant", ""),
                    fav.get("domain", ""), fav.get("service", ""), fav.get("kind", "queries"),
                    fav.get("primitive", ""), str(fav.get("url") or ""),
                    headers_json, qparams_json, safe_body,
                ),
            )
            saved_id = int(cur.lastrowid)
        conn.commit()
    return {"success": True, "id": saved_id}


def list_favorites(db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM plugin_senior_api_client_favorites ORDER BY updated_at DESC, id DESC"
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        try:
            item["headers"] = json.loads(item.get("headers_json") or "{}")
        except Exception:
            item["headers"] = {}
        try:
            item["query_params"] = json.loads(item.get("query_params_json") or "{}")
        except Exception:
            item["query_params"] = {}
        result.append(item)
    return result


def delete_favorite(fav_id: int, db_path: Optional[Path] = None) -> bool:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM plugin_senior_api_client_favorites WHERE id = ?", (int(fav_id),))
        conn.commit()
        return cur.rowcount > 0


# ─────────────────────── Ambientes, Variáveis & Coleções (#409) ───────────────────────

FORBIDDEN_ENV_VAR_NAMES = {
    "password",
    "passwd",
    "senha",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "client_secret",
    "access_token",
    "refresh_token",
}
_TEMPLATE_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*\}\}")
_PATH_TOKEN_RE = re.compile(r"([^[.\]]+)|\[(\d+)\]")


def validate_environment_variables(variables: Optional[dict[str, Any]]) -> dict[str, str]:
    """Valida e bloqueia gravação de chaves sensíveis em ambientes persistidos no SQLite."""
    if not isinstance(variables, dict):
        return {}
    clean: dict[str, str] = {}
    for raw_k, raw_v in variables.items():
        key = str(raw_k or "").strip()
        if not key:
            continue
        low = key.lower()
        if low in FORBIDDEN_ENV_VAR_NAMES or any(
            tok in low for tok in ("password", "senha", "secret", "api_key", "apikey", "token")
        ):
            raise ValueError(
                f"Chave sensível bloqueada ('{key}'): não armazene senhas, tokens ou chaves de API "
                "em ambientes persistidos. Use a sessão de autenticação em memória."
            )
        clean[key] = str(raw_v if raw_v is not None else "")
    return clean


def list_environments(db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM plugin_senior_api_client_environments ORDER BY is_active DESC, name COLLATE NOCASE ASC"
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["is_active"] = bool(item.get("is_active"))
        try:
            item["variables"] = json.loads(item.get("variables_json") or "{}")
        except Exception:
            item["variables"] = {}
        result.append(item)
    return result


def get_active_environment(db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    for env in list_environments(db_path):
        if env.get("is_active"):
            return env
    return None


def save_environment(env: dict[str, Any], db_path: Optional[Path] = None) -> dict[str, Any]:
    init_db(db_path)
    name = str(env.get("name") or "").strip()
    if not name:
        raise ValueError("Informe um nome para o ambiente.")
    clean_vars = validate_environment_variables(env.get("variables") or {})
    vars_json = json.dumps(clean_vars, ensure_ascii=False)
    is_active = 1 if env.get("is_active") else 0
    env_id = env.get("id")
    with _connect(db_path) as conn:
        if is_active:
            conn.execute("UPDATE plugin_senior_api_client_environments SET is_active = 0")
        if env_id:
            conn.execute(
                """
                UPDATE plugin_senior_api_client_environments
                   SET name=?, variables_json=?, is_active=?, updated_at=datetime('now')
                 WHERE id=?
                """,
                (name, vars_json, is_active, int(env_id)),
            )
            saved_id = int(env_id)
        else:
            cur = conn.execute(
                """
                INSERT INTO plugin_senior_api_client_environments (name, variables_json, is_active)
                VALUES (?, ?, ?)
                """,
                (name, vars_json, is_active),
            )
            saved_id = int(cur.lastrowid)
        conn.commit()
    return {"success": True, "id": saved_id}


def set_active_environment(env_id: Optional[int], db_path: Optional[Path] = None) -> bool:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute("UPDATE plugin_senior_api_client_environments SET is_active = 0")
        if env_id is not None:
            cur = conn.execute(
                "UPDATE plugin_senior_api_client_environments SET is_active = 1, updated_at=datetime('now') WHERE id = ?",
                (int(env_id),),
            )
            conn.commit()
            return cur.rowcount > 0
        conn.commit()
        return True


def delete_environment(env_id: int, db_path: Optional[Path] = None) -> bool:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM plugin_senior_api_client_environments WHERE id = ?", (int(env_id),))
        conn.commit()
        return cur.rowcount > 0


def interpolate_variables(text: str, variables: Optional[dict[str, Any]]) -> tuple[str, list[str]]:
    """Substitui placeholders `{{variavel}}` e retorna `(texto_interpolado, variaveis_nao_resolvidas)`."""
    raw = str(text or "")
    if "{{" not in raw:
        return raw, []
    env = variables or {}
    unresolved: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in env and env[key] is not None:
            return str(env[key])
        if key not in unresolved:
            unresolved.append(key)
        return match.group(0)

    return _TEMPLATE_VAR_RE.sub(_repl, raw), unresolved


def export_favorites_collection(folder: Optional[str] = None, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Exporta favoritos sanitizados (headers e body) com metadados de schema."""
    favs = list_favorites(db_path)
    clean_folder = str(folder or "").strip()
    if clean_folder:
        favs = [f for f in favs if str(f.get("folder") or "").strip() == clean_folder]
    exported: list[dict[str, Any]] = []
    for f in favs:
        exported.append({
            "name": str(f.get("name") or ""),
            "folder": str(f.get("folder") or ""),
            "preset": str(f.get("preset") or "custom"),
            "method": str(f.get("method") or "GET"),
            "host": str(f.get("host") or ""),
            "tenant": str(f.get("tenant") or ""),
            "domain": str(f.get("domain") or ""),
            "service": str(f.get("service") or ""),
            "kind": str(f.get("kind") or "queries"),
            "primitive": str(f.get("primitive") or ""),
            "url": str(f.get("url") or ""),
            "headers": sanitize_headers(f.get("headers") or {}),
            "query_params": f.get("query_params") or {},
            "body_text": sanitize_body_text(f.get("body_text") or ""),
        })
    return {
        "schema_version": 1,
        "plugin": PLUGIN_ID,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "favorites": exported,
    }


def import_favorites_collection(raw_json: str, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Importa coleção JSON sanitizada validando tamanho máximo (10 MB) e estrutura."""
    raw = str(raw_json or "")
    if len(raw.encode("utf-8")) > MAX_RESPONSE_BYTES:
        return {"success": False, "error": "Arquivo de coleção excede o limite de 10 MB."}
    try:
        data = json.loads(raw)
    except Exception as exc:
        return {"success": False, "error": f"JSON inválido: {exc}"}
    if not isinstance(data, dict) or not isinstance(data.get("favorites"), list):
        return {"success": False, "error": "Formato de coleção inválido (esperado objeto com lista 'favorites')."}
    imported = 0
    for item in data["favorites"]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        safe_item = dict(item)
        safe_item.pop("id", None)
        safe_item["headers"] = sanitize_headers(item.get("headers") or {})
        safe_item["body_text"] = sanitize_body_text(item.get("body_text") or "")
        save_favorite(safe_item, db_path=db_path)
        imported += 1
    return {"success": True, "imported": imported}


def extract_json_path(body_text: str, path_expr: str) -> dict[str, Any]:
    """Extrai valor de resposta JSON percorrendo apenas dict/list (sem eval)."""
    expr = str(path_expr or "").strip()
    if not expr:
        return {"success": False, "error": "Informe o caminho do campo (ex.: data.items[0].employeeId)."}
    try:
        cur: Any = json.loads(body_text or "")
    except Exception as exc:
        return {"success": False, "error": f"Resposta não é JSON válido: {exc}"}

    for match in _PATH_TOKEN_RE.finditer(expr):
        key, idx_str = match.group(1), match.group(2)
        if key is not None:
            if isinstance(cur, dict) and key in cur:
                cur = cur[key]
            else:
                return {"success": False, "error": f"Campo '{key}' não encontrado em '{expr}'."}
        else:
            idx = int(idx_str)
            if isinstance(cur, list) and 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return {"success": False, "error": f"Índice [{idx}] fora do intervalo em '{expr}'."}

    value_str = (
        json.dumps(cur, ensure_ascii=False)
        if isinstance(cur, (dict, list))
        else ("" if cur is None else str(cur))
    )
    return {"success": True, "value": value_str, "raw_type": type(cur).__name__}


# ─────────────────────── Path Params & cURL Seguro (#408) ───────────────────────

_SINGLE_BRACE_PARAM_RE = re.compile(r"(?<!\{)\{([A-Za-z_][A-Za-z0-9_.-]*)\}(?!\})")


def extract_path_params(url: str) -> list[str]:
    """Extrai nomes únicos de placeholders `{param}` ignorando `{{variavel}}`."""
    raw = str(url or "")
    seen: set[str] = set()
    params: list[str] = []
    for match in _SINGLE_BRACE_PARAM_RE.finditer(raw):
        name = match.group(1)
        if name not in seen:
            seen.add(name)
            params.append(name)
    return params


def apply_path_params(url: str, path_params: Optional[dict[str, Any]]) -> str:
    """Valida e aplica URL-encoding aos `{param}` sem alterar `{{variavel}}`."""
    raw = str(url or "")
    required = extract_path_params(raw)
    if not required:
        return raw
    values = path_params if isinstance(path_params, dict) else {}
    missing = [name for name in required if not str(values.get(name) if values.get(name) is not None else "").strip()]
    if missing:
        raise ValueError(f"Preencha o(s) Path Param(s) obrigatório(s): {', '.join(missing)}.")

    def _repl(match: re.Match[str]) -> str:
        name = match.group(1)
        return urllib.parse.quote(str(values[name]).strip(), safe="")

    return _SINGLE_BRACE_PARAM_RE.sub(_repl, raw)


def parse_curl_command(curl_text: str) -> dict[str, Any]:
    """Parser seguro de comandos cURL usando exclusivamente `shlex.split` (zero shell/subprocess)."""
    raw = str(curl_text or "").strip()
    if not raw:
        return {"success": False, "error": "Cole um comando cURL válido."}

    # Normaliza continuações de linha `\` + quebra de linha
    normalized = re.sub(r"\\\r?\n\s*", " ", raw).strip()
    try:
        tokens = shlex.split(normalized)
    except ValueError as exc:
        return {"success": False, "error": f"Erro ao interpretar aspas do cURL: {exc}"}

    if not tokens:
        return {"success": False, "error": "Comando cURL vazio."}
    if tokens[0].lower() in ("curl", "curl.exe"):
        tokens = tokens[1:]

    method = ""
    url = ""
    headers: dict[str, str] = {}
    body_parts: list[str] = []
    detected_auth: Optional[dict[str, str]] = None

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-X", "--request") and i + 1 < len(tokens):
            method = tokens[i + 1].strip().upper()
            i += 2
        elif tok in ("-H", "--header") and i + 1 < len(tokens):
            hdr = tokens[i + 1]
            if ":" in hdr:
                k, v = hdr.split(":", 1)
                key = k.strip()
                val = v.strip()
                if key.lower() == "authorization" and val.lower().startswith("bearer "):
                    detected_auth = {"type": "bearer", "token": val[7:].strip()}
                else:
                    headers[key] = val
            i += 2
        elif tok in ("-d", "--data", "--data-raw", "--data-binary", "--data-ascii") and i + 1 < len(tokens):
            body_parts.append(tokens[i + 1])
            i += 2
        elif tok in ("-u", "--user") and i + 1 < len(tokens):
            creds = tokens[i + 1]
            if ":" in creds:
                user, pwd = creds.split(":", 1)
            else:
                user, pwd = creds, ""
            detected_auth = {"type": "basic", "username": user, "password": pwd}
            i += 2
        elif tok in ("--url",) and i + 1 < len(tokens):
            url = tokens[i + 1].strip()
            i += 2
        elif not tok.startswith("-") and not url and tok.startswith(("http://", "https://")):
            url = tok.strip()
            i += 1
        elif tok in ("-L", "--location", "-s", "--silent", "-i", "--include", "-k", "--insecure", "-v", "--verbose", "--compressed"):
            i += 1
        else:
            i += 1

    if not url:
        return {"success": False, "error": "Nenhuma URL http:// ou https:// encontrada no comando cURL."}

    body_text = "\n".join(body_parts)
    if not method:
        method = "POST" if body_text else "GET"
    if method not in VALID_METHODS:
        method = "GET"

    return {
        "success": True,
        "method": method,
        "url": url,
        "headers": headers,
        "body_text": body_text,
        "detected_auth": detected_auth,
    }


def build_curl_command(
    method: str,
    url: str,
    headers: Optional[dict[str, Any]] = None,
    body_text: str = "",
    include_auth_placeholder: bool = True,
) -> str:
    """Gera comando cURL escapado com `shlex.quote` e sanitização obrigatória por padrão."""
    clean_method = str(method or "GET").strip().upper()
    if clean_method not in VALID_METHODS:
        clean_method = "GET"
    clean_url = str(url or "").strip()

    parts = ["curl", "-X", clean_method, shlex.quote(clean_url)]
    raw_headers = headers if isinstance(headers, dict) else {}
    safe_headers = sanitize_headers(raw_headers)
    has_auth = any(k.lower() == "authorization" for k in raw_headers)
    if has_auth and include_auth_placeholder:
        parts.extend(["-H", shlex.quote("Authorization: Bearer [REDACTED]")])
    for k, v in safe_headers.items():
        parts.extend(["-H", shlex.quote(f"{k}: {v}")])

    safe_body = sanitize_body_text(body_text or "")
    if clean_method in ("POST", "PUT", "PATCH", "DELETE") and safe_body.strip():
        parts.extend(["-d", shlex.quote(safe_body)])
    return " ".join(parts)


def record_history(entry: dict[str, Any], db_path: Optional[Path] = None) -> int:
    init_db(db_path)
    safe_headers = sanitize_headers(entry.get("headers") or {})
    safe_body = sanitize_body_text(entry.get("body_text") or "")
    preset = str(entry.get("preset") or "custom").strip().lower()
    method = str(entry.get("method") or "GET").strip().upper()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO plugin_senior_api_client_history
                (preset, method, url, status_code, duration_ms, body_text, headers_sanitized_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                preset,
                method,
                str(entry.get("url") or ""),
                int(entry["status_code"]) if entry.get("status_code") is not None else None,
                int(entry["duration_ms"]) if entry.get("duration_ms") is not None else None,
                safe_body,
                json.dumps(safe_headers, ensure_ascii=False),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_history(limit: int = 50, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    init_db(db_path)
    safe_limit = max(1, min(200, int(limit or 50)))
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM plugin_senior_api_client_history ORDER BY created_at DESC, id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        try:
            item["headers"] = json.loads(item.get("headers_sanitized_json") or "{}")
        except Exception:
            item["headers"] = {}
        result.append(item)
    return result


def clear_history(db_path: Optional[Path] = None) -> int:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM plugin_senior_api_client_history")
        conn.commit()
        return cur.rowcount


# ─────────────────────── Integração opcional com Stract JSON ───────────────────────

def find_stract_json_main() -> Optional[Path]:
    plugins_root = Path(__file__).resolve().parent.parent
    candidate = plugins_root / "stract-json" / "main.py"
    return candidate if candidate.is_file() else None


def open_response_in_stract_json(response_text: str) -> dict[str, Any]:
    stract_main = find_stract_json_main()
    if not stract_main:
        return {"success": False, "error": "Plugin stract-json não encontrado neste ambiente."}
    tmp_dir = Path(tempfile.gettempdir()) / "toolbox_senior_api_client"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = tmp_dir / f"response_{int(time.time())}.json"
    tmp_file.write_text(str(response_text or ""), encoding="utf-8")
    try:
        subprocess.Popen([sys.executable, str(stract_main), str(tmp_file)])
        return {"success": True, "path": str(tmp_file)}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


# ─────────────────────── Catálogo dev.senior.com.br (#406) ───────────────────────

DEV_SENIOR_HOST = "dev.senior.com.br"
DEV_SENIOR_ORIGIN = f"https://{DEV_SENIOR_HOST}"
DEV_SENIOR_PRODUCTS_URL = f"{DEV_SENIOR_ORIGIN}/apis_privadas/"
DEV_SENIOR_CACHE_TTL_SEC = 15 * 60  # 15 min (somente em memória)

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_DEV_SENIOR_CACHE: dict[str, tuple[float, Any]] = {}


def clear_dev_senior_cache() -> None:
    _DEV_SENIOR_CACHE.clear()


def _cache_get(key: str) -> Any:
    entry = _DEV_SENIOR_CACHE.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if time.monotonic() >= expires_at:
        _DEV_SENIOR_CACHE.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: Any, ttl_sec: int = DEV_SENIOR_CACHE_TTL_SEC) -> None:
    _DEV_SENIOR_CACHE[key] = (time.monotonic() + ttl_sec, value)


def _validate_dev_senior_url(url: str) -> str:
    clean = validate_http_url(url)
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() != DEV_SENIOR_HOST:
        raise ValueError(f"URL fora da allowlist permitida ({DEV_SENIOR_ORIGIN}): {clean}")
    return clean


class _AllowlistRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia qualquer redirecionamento para fora de https://dev.senior.com.br."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        abs_url = urllib.parse.urljoin(req.full_url, newurl)
        _validate_dev_senior_url(abs_url)
        return super().redirect_request(req, fp, code, msg, headers, abs_url)


def _fetch_dev_senior_text(url: str, timeout_sec: int = DEFAULT_TIMEOUT_SEC) -> str:
    safe_url = _validate_dev_senior_url(url)
    req = urllib.request.Request(
        safe_url,
        headers={"User-Agent": "Toolbox-SeniorApiClient/1.2.0"},
        method="GET",
    )
    opener = urllib.request.build_opener(_AllowlistRedirectHandler())
    with opener.open(req, timeout=max(1, min(60, int(timeout_sec or DEFAULT_TIMEOUT_SEC)))) as resp:
        final_url = resp.geturl()
        _validate_dev_senior_url(final_url)
        raw_bytes, truncated = _read_bounded(resp, MAX_RESPONSE_BYTES)
        if truncated:
            raise ValueError("Resposta de dev.senior.com.br excede o limite de 10 MB.")
        return raw_bytes.decode("utf-8", errors="replace")


def _parse_catalog_links(
    html_text: str,
    base_url: str,
    path_prefix: str,
    parent_tag: Optional[str] = None,
    parent_class: Optional[str] = None,
) -> list[dict[str, str]]:
    from html.parser import HTMLParser

    want_tag = parent_tag.lower() if parent_tag else None
    want_class = parent_class.lower() if parent_class else None
    void_tags = frozenset({
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    })

    class _LinkParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self._stack: list[tuple[str, frozenset[str]]] = []
            self._cur_href: Optional[str] = None
            self._cur_text: list[str] = []
            self._cur_allowed: bool = False
            self.items: list[tuple[str, str]] = []

        def _matches_ancestors(self) -> bool:
            if want_tag and not any(t == want_tag for t, _ in self._stack):
                return False
            if want_class and not any(want_class in cls for _, cls in self._stack):
                return False
            return True

        def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
            t_low = tag.lower()
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            if t_low == "a":
                self._cur_href = attr_map.get("href", "").strip()
                self._cur_text = []
                self._cur_allowed = self._matches_ancestors()
            if t_low not in void_tags:
                classes = frozenset(c.lower() for c in attr_map.get("class", "").split() if c)
                self._stack.append((t_low, classes))

        def handle_data(self, data: str) -> None:
            if self._cur_href is not None and self._cur_allowed:
                self._cur_text.append(data)

        def handle_endtag(self, tag: str) -> None:
            t_low = tag.lower()
            if t_low == "a" and self._cur_href is not None:
                if self._cur_allowed:
                    label = " ".join("".join(self._cur_text).split()).strip()
                    self.items.append((self._cur_href, label))
                self._cur_href = None
                self._cur_text = []
                self._cur_allowed = False
            for idx in range(len(self._stack) - 1, -1, -1):
                if self._stack[idx][0] == t_low:
                    del self._stack[idx:]
                    break

    parser = _LinkParser()
    parser.feed(html_text or "")

    seen: set[str] = set()
    results: list[dict[str, str]] = []
    prefix = path_prefix.rstrip("/") + "/"
    for href, label in parser.items:
        abs_url = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme.lower() != "https" or parsed.netloc.lower() != DEV_SENIOR_HOST:
            continue
        if not parsed.path.startswith(prefix):
            continue
        rest = parsed.path[len(prefix):].strip("/")
        if not rest or "/" in rest:
            continue
        slug = rest
        if not _SLUG_RE.match(slug) or slug in seen:
            continue
        seen.add(slug)
        clean_url = f"{DEV_SENIOR_ORIGIN}{prefix}{slug}/"
        results.append({
            "id": slug,
            "label": label or slug,
            "url": clean_url,
        })
    return sorted(results, key=lambda item: item["label"].lower())


def _extract_spec_urls_from_html(html_text: str, page_url: str) -> list[str]:
    candidates: list[str] = []
    text = html_text or ""
    patterns = (
        r"""(?:href|src|url|spec-url|data-url|spec)\s*[:=]\s*["']?([^"'\s>)]+\.(?:ya?ml|json))(?:\?[^"'\s>)]*)?""",
        r"""["'](https?://[^"'\s>)]+\.(?:ya?ml|json)|/[^"'\s>)]+\.(?:ya?ml|json)|[A-Za-z0-9._/-]+\.(?:ya?ml|json))(?:\?[^"'\s>)]*)?["']""",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            raw = match.group(1).strip()
            abs_url = urllib.parse.urljoin(page_url, raw)
            try:
                safe = _validate_dev_senior_url(abs_url)
                if safe not in candidates:
                    candidates.append(safe)
            except ValueError:
                continue
    return candidates


def fetch_senior_products(fetch_fn=_fetch_dev_senior_text) -> dict[str, Any]:
    """Lista produtos públicos de https://dev.senior.com.br/apis_privadas/ (apenas links em <h5>)."""
    cache_key = "products"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"success": True, "products": cached, "cached": True}
    try:
        html_text = fetch_fn(DEV_SENIOR_PRODUCTS_URL)
        products = _parse_catalog_links(
            html_text,
            DEV_SENIOR_PRODUCTS_URL,
            "/apis_privadas/",
            parent_tag="h5",
        )
        if not products:
            return {
                "success": False,
                "error": "Nenhum produto encontrado em dev.senior.com.br/apis_privadas/. Use a importação local (.json/.yaml).",
            }
        _cache_set(cache_key, products)
        return {"success": True, "products": products, "cached": False}
    except Exception as exc:
        write_log("WARN", "catalog", f"Falha ao consultar produtos Senior: {exc}")
        return {
            "success": False,
            "error": f"Não foi possível consultar dev.senior.com.br ({redact_inline_secrets(str(exc))}). Use a importação local (.json/.yaml).",
        }


def fetch_senior_categories(product_id: str, fetch_fn=_fetch_dev_senior_text) -> dict[str, Any]:
    """Lista categorias do produto em https://dev.senior.com.br/apis_privadas/{produto}/."""
    prod = str(product_id or "").strip()
    if not _SLUG_RE.match(prod):
        return {"success": False, "error": "Identificador de produto inválido."}
    cache_key = f"categories:{prod}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"success": True, "categories": cached, "cached": True}
    url = f"{DEV_SENIOR_ORIGIN}/apis_privadas/{prod}/"
    try:
        html_text = fetch_fn(url)
        # Prioriza <ul class="kbse"> com links /api_privada/{produto}_{categoria}/
        categories = _parse_catalog_links(
            html_text,
            url,
            "/api_privada/",
            parent_class="kbse",
        )
        if not categories:
            categories = _parse_catalog_links(html_text, url, f"/apis_privadas/{prod}/")
        if not categories:
            categories = _parse_catalog_links(html_text, url, "/api_privada/")
        if not categories:
            return {
                "success": False,
                "error": f"Nenhuma categoria encontrada para '{prod}'. Use a importação local (.json/.yaml).",
            }
        _cache_set(cache_key, categories)
        return {"success": True, "categories": categories, "cached": False}
    except Exception as exc:
        write_log("WARN", "catalog", f"Falha ao consultar categorias Senior ({prod}): {exc}")
        return {
            "success": False,
            "error": f"Não foi possível consultar categorias de '{prod}' ({redact_inline_secrets(str(exc))}).",
        }


def fetch_senior_category_spec(
    product_id: str,
    category_id: str,
    fetch_fn=_fetch_dev_senior_text,
) -> dict[str, Any]:
    """Baixa e interpreta o spec OpenAPI/Swagger (.yaml/.json) de /api_privada/{produto}_{categoria}/."""
    prod = str(product_id or "").strip()
    cat = str(category_id or "").strip()
    if not _SLUG_RE.match(prod) or not _SLUG_RE.match(cat):
        return {"success": False, "error": "Produto ou categoria inválido."}
    cache_key = f"spec:{prod}:{cat}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    page_slug = cat if cat.startswith(f"{prod}_") else f"{prod}_{cat}"
    page_url = f"{DEV_SENIOR_ORIGIN}/api_privada/{page_slug}/"
    try:
        html_text = fetch_fn(page_url)
        spec_urls = _extract_spec_urls_from_html(html_text, page_url)
        if not spec_urls:
            # Fallback para convenções comuns de Swagger/OpenAPI na pasta
            spec_urls = [
                f"{page_url}swagger.yaml",
                f"{page_url}openapi.yaml",
                f"{page_url}swagger.json",
                f"{page_url}openapi.json",
            ]
        last_err = ""
        for spec_url in spec_urls:
            try:
                raw_spec = fetch_fn(spec_url)
                spec = load_openapi_from_text(raw_spec)
                base_url = extract_openapi_base_url(spec, fallback_url="https://platform.senior.com.br")
                endpoints = list_openapi_endpoints(spec, base_url=base_url)
                security_schemes = extract_security_schemes(spec)
                title = str((spec.get("info") or {}).get("title") or f"{prod} / {cat}")
                result = {
                    "success": True,
                    "source": spec_url,
                    "title": title,
                    "base_url": base_url,
                    "security_schemes": security_schemes,
                    "endpoints": endpoints,
                    "spec": spec,
                }
                _cache_set(cache_key, result)
                return {**result, "cached": False}
            except Exception as exc:
                last_err = str(exc)
                continue
        write_log(
            "WARN",
            "catalog",
            f"Spec OpenAPI/Swagger não encontrado para {prod}/{cat} ({len(spec_urls)} tentativa(s))",
        )
        return {
            "success": False,
            "error": (
                f"Não foi possível localizar spec OpenAPI/Swagger válido para {prod}/{cat}"
                f"{f' ({redact_inline_secrets(last_err)})' if last_err else ''}. "
                "Use a importação local (.json/.yaml)."
            ),
        }
    except Exception as exc:
        write_log("WARN", "catalog", f"Falha ao consultar spec Senior ({prod}/{cat}): {exc}")
        return {
            "success": False,
            "error": f"Falha ao consultar {page_url} ({redact_inline_secrets(str(exc))}). Use a importação local (.json/.yaml).",
        }

