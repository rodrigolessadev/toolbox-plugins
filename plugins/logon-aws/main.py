"""Ponto de entrada do plugin Logon AWS & Port Forwarding.
Inicializa a janela do aplicativo baseada em pywebview e registra a API de ponte JavaScript.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

def _resolve_plugin_dir() -> Path:
    """Resolve o diretório raiz do plugin em desenvolvimento ou empacotado (_MEIPASS)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent


PLUGIN_DIR = _resolve_plugin_dir()
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))
PLUGINS_ROOT = PLUGIN_DIR.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

try:
    import webview
except ImportError:
    webview = None

import importlib.util
from shared.web_utils import BasePluginApi, create_plugin_window

domain_path = PLUGIN_DIR / "domain.py"
spec = importlib.util.spec_from_file_location("logon_aws_domain", domain_path)
domain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(domain)

db_path = PLUGIN_DIR / "db.py"
db_spec = importlib.util.spec_from_file_location("logon_aws_db", db_path)
db_module = importlib.util.module_from_spec(db_spec)
db_spec.loader.exec_module(db_module)

updater_path = PLUGIN_DIR / "updater.py"
updater_spec = importlib.util.spec_from_file_location("logon_aws_updater", updater_path)
updater = importlib.util.module_from_spec(updater_spec)
updater_spec.loader.exec_module(updater)


class LogonAwsApi(BasePluginApi):
    """API JS exposta para a interface webview do plugin."""

    def __init__(self, database: Optional[Any] = None) -> None:
        super().__init__()
        self._window: Optional[Any] = None
        self.db = database or db_module.LogonAwsDatabase()
        try:
            self.db.init_schema()
            self.db.migrate_legacy_config(domain.CONFIG_FILE)
            self.db.migrate_from_legacy_connections()
        except Exception as exc:
            domain.tunnel_manager.append_log(f"Aviso ao inicializar banco central: {exc}")

    def attach_window(self, window: Any) -> None:
        """Registra a referência da janela principal para encerramento limpo em atualizações."""
        self._window = window

    def get_initial_data(self) -> dict:
        config = domain.load_config()
        connections: list[dict] = []
        active_connection: Optional[dict] = None
        settings: dict = {"local_port": "", "region": "sa-east-1", "last_profile": ""}
        profile_configs: dict = {}
        try:
            settings = self.db.get_global_settings()
            profile_configs = self.db.get_all_profile_configs()
            connections = self.db.list_connections()
            active_connection = self.db.get_last_used()
        except Exception:
            connections = []
            active_connection = None

        initial_port = (
            settings.get("local_port")
            or (active_connection.get("local_port") if active_connection and active_connection.get("local_port") else "")
            or config.get("local_port", "")
        )
        status = domain.tunnel_manager.get_status(initial_port)
        return {
            "config": config,
            "status": status,
            "logs": domain.tunnel_manager.get_logs(),
            "aws_profiles": domain.list_aws_profiles(),
            "settings": settings,
            "profile_configs": profile_configs,
            "connections": connections,
            "active_connection": active_connection,
            "prerequisites": domain.check_cli_prerequisites(),
            "standalone_mode": updater.is_standalone_mode(),
            "app_version": updater.get_local_version(PLUGIN_DIR),
        }

    def get_prerequisites_status(self) -> dict:
        """Retorna status atualizado dos pré-requisitos externos (AWS CLI e Session Manager Plugin)."""
        return {"success": True, **domain.check_cli_prerequisites()}

    def check_standalone_update(self) -> dict:
        """Consulta atualização disponível exclusivamente quando executando em modo standalone."""
        return updater.check_for_updates(plugin_dir=PLUGIN_DIR)

    def install_standalone_update(self, data: Optional[dict] = None) -> dict:
        """Baixa e executa o instalador silencioso do Inno Setup encerrando a instância atual."""
        payload = data or {}
        download_url = str(payload.get("download_url", "")).strip()
        version = str(payload.get("version", "")).strip()

        def _close_before_update() -> None:
            domain.tunnel_manager.stop_all()
            if self._window is not None and hasattr(self._window, "destroy"):
                import threading
                threading.Timer(0.4, self._window.destroy).start()

        return updater.download_and_apply_update(
            download_url=download_url,
            version=version,
            on_before_exit=_close_before_update,
        )

    def list_aws_profiles(self) -> dict:
        profiles = domain.list_aws_profiles()
        try:
            profile_configs = self.db.get_all_profile_configs()
        except Exception:
            profile_configs = {}
        return {"success": True, "profiles": profiles, "profile_configs": profile_configs}

    def save_global_settings(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        kwargs: dict[str, Any] = {}
        if "local_port" in payload:
            kwargs["local_port"] = payload.get("local_port")
        if "region" in payload:
            kwargs["region"] = payload.get("region")
        if "last_profile" in payload:
            kwargs["last_profile"] = payload.get("last_profile")
        return self.db.save_global_settings(**kwargs)

    def save_profile_rds_config(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        aws_profile = str(payload.get("aws_profile") or payload.get("profile") or "").strip()
        rds_hostname = str(payload.get("rds_hostname") or payload.get("hostname") or "").strip()
        rds_port = payload.get("rds_port", payload.get("port", 5432))

        save_kwargs: dict[str, Any] = {
            "aws_profile": aws_profile,
            "rds_hostname": rds_hostname,
            "rds_port": rds_port,
        }
        if "display_name" in payload:
            save_kwargs["display_name"] = payload.get("display_name")
        elif "alias" in payload:
            save_kwargs["display_name"] = payload.get("alias")

        res = self.db.save_profile_config(**save_kwargs)
        if res.get("success"):
            res["profile_configs"] = self.db.get_all_profile_configs()
        return res

    def get_profile_rds_config(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        aws_profile = str(payload.get("aws_profile") or payload.get("profile") or "").strip()
        if not aws_profile:
            return {"success": False, "error": "Profile AWS não informado."}
        cfg = self.db.get_profile_config(aws_profile)
        return {
            "success": True,
            "profile_config": cfg or {
                "aws_profile": aws_profile,
                "rds_hostname": "",
                "rds_port": 5432,
                "display_name": "",
            },
        }

    def list_connections(self) -> dict:
        try:
            connections = self.db.list_connections()
            return {"success": True, "connections": connections}
        except Exception as exc:
            return {"success": False, "error": str(exc), "connections": []}

    def save_connection(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        raw_id = payload.get("id")
        conn_id: Optional[int] = None
        if raw_id not in ("", None):
            try:
                conn_id = int(raw_id)
            except (ValueError, TypeError):
                conn_id = None

        res = self.db.save_connection(
            name=payload.get("name", ""),
            aws_profile=payload.get("aws_profile", ""),
            rds_hostname=payload.get("rds_hostname", ""),
            rds_port=payload.get("rds_port", 5432),
            local_port=payload.get("local_port", 56789),
            region=payload.get("region", "sa-east-1"),
            connection_id=conn_id,
            mark_last_used=True,
        )
        if res.get("success"):
            res["connections"] = self.db.list_connections()
        return res

    def select_connection(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        conn_id = payload.get("id")
        if conn_id in ("", None):
            return {"success": False, "error": "ID da conexão não informado."}
        ok = self.db.mark_last_used(conn_id)
        if not ok:
            return {"success": False, "error": "Conexão não encontrada."}
        return {
            "success": True,
            "active_connection": self.db.get_last_used(),
            "connections": self.db.list_connections(),
        }

    def delete_connection(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        conn_id = payload.get("id")
        if conn_id in ("", None):
            return {"success": False, "error": "ID da conexão não informado."}
        ok = self.db.delete_connection(conn_id)
        if not ok:
            return {"success": False, "error": "Conexão não encontrada."}
        return {
            "success": True,
            "connections": self.db.list_connections(),
            "active_connection": self.db.get_last_used(),
        }

    def generate_rds_credentials(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        profile = str(payload.get("profile", "")).strip()
        hostname = str(payload.get("hostname", "")).strip()
        port = payload.get("port", 5432)
        region = str(payload.get("region", "sa-east-1")).strip() or "sa-east-1"

        if profile and hostname:
            try:
                save_kwargs: dict[str, Any] = {
                    "aws_profile": profile,
                    "rds_hostname": hostname,
                    "rds_port": port,
                }
                if "display_name" in payload:
                    save_kwargs["display_name"] = payload.get("display_name")
                elif "alias" in payload:
                    save_kwargs["display_name"] = payload.get("alias")
                self.db.save_profile_config(**save_kwargs)
                self.db.save_global_settings(region=region)
            except Exception:
                pass

        return domain.tunnel_manager.generate_rds_credentials(
            profile=profile,
            hostname=hostname,
            port=port,
            region=region,
            username=payload.get("username"),
        )

    def check_sts(self, data: dict) -> dict:
        profile = data.get("profile", "").strip()
        ok, msg = domain.check_sts_session(profile)
        return {"active": ok, "message": msg}

    def one_click_connect(self, data: dict) -> dict:
        profile = data.get("profile", "").strip()
        local_port = data.get("local_port", "")
        region = str(data.get("region", "sa-east-1")).strip() or "sa-east-1"
        if profile:
            try:
                kwargs: dict[str, Any] = {"region": region, "last_profile": profile}
                if str(local_port).strip():
                    kwargs["local_port"] = local_port
                self.db.save_global_settings(**kwargs)
            except Exception:
                pass
        return domain.tunnel_manager.one_click_connect(
            profile=profile,
            local_port=local_port,
            region=region,
        )

    def sso_login(self, data: dict) -> dict:
        profile = data.get("profile", "").strip()
        return domain.tunnel_manager.run_sso_login(
            profile=profile,
        )

    def cancel_sso(self, data: Optional[dict] = None) -> dict:
        return domain.tunnel_manager.cancel_sso_login()

    def connect_tunnel(self, data: dict) -> dict:
        profile = data.get("profile", "").strip()
        local_port = data.get("local_port", "")
        region = str(data.get("region", "sa-east-1")).strip() or "sa-east-1"
        if profile:
            try:
                kwargs: dict[str, Any] = {"region": region, "last_profile": profile}
                if str(local_port).strip():
                    kwargs["local_port"] = local_port
                self.db.save_global_settings(**kwargs)
            except Exception:
                pass
        return domain.tunnel_manager.start_tunnel(
            profile=profile,
            local_port=local_port,
            region=region,
        )

    def disconnect_tunnel(self) -> dict:
        return domain.tunnel_manager.stop_tunnel()

    def check_status(self, data: dict) -> dict:
        port = data.get("local_port", "")
        return domain.tunnel_manager.get_status(port)

    def get_logs(self) -> list:
        return domain.tunnel_manager.get_logs()

    def save_preferences(self, data: Optional[dict] = None) -> dict:
        payload = data or {}
        profile = str(payload.get("profile", "")).strip()
        raw_port = payload.get("local_port", "")
        if raw_port in ("", None):
            local_port: Any = ""
        else:
            try:
                local_port = int(raw_port)
            except (ValueError, TypeError):
                local_port = ""
        ok = domain.save_config({"profile": profile, "local_port": local_port})
        return {"success": ok}

    def clear_logs(self) -> dict:
        domain.tunnel_manager.clear_logs()
        return {"success": True}


if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("toolbox.plugin.logonaws")
    except Exception:
        pass


import atexit
import signal

_STANDALONE_MUTEX_HANDLE: Optional[Any] = None


def _ensure_standalone_mutex() -> None:
    """Registra o mutex nomeado no Windows para coordenação de upgrade do Inno Setup."""
    global _STANDALONE_MUTEX_HANDLE
    if sys.platform != "win32" or not updater.is_standalone_mode():
        return
    try:
        import ctypes
        _STANDALONE_MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(
            None, False, updater.STANDALONE_MUTEX_NAME
        )
    except Exception:
        pass


def _setup_lifecycle_cleanup() -> None:
    """Registra rotinas de limpeza para encerramento de processos em atexit e sinais."""
    atexit.register(domain.tunnel_manager.stop_all)

    def _sig_handler(sig: int, frame: Any) -> None:
        domain.tunnel_manager.stop_all()
        sys.exit(0)

    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, sig_name):
            try:
                signal.signal(getattr(signal, sig_name), _sig_handler)
            except Exception:
                pass


def main() -> None:
    _ensure_standalone_mutex()
    _setup_lifecycle_cleanup()

    api = LogonAwsApi()
    ui_index = PLUGIN_DIR / "ui" / "index.html"
    window = create_plugin_window(
        title="Logon AWS & Port Forwarding",
        entry_html=ui_index,
        js_api=api,
        plugin_dir=PLUGIN_DIR,
        width=820,
        height=840,
        min_size=(720, 680),
    )
    api.attach_window(window)
    if webview and window:
        # Define ícone inicial desconectado assim que a janela estiver pronta
        def on_shown():
            domain.set_window_taskbar_icon(False)
            import threading
            threading.Timer(0.6, lambda: domain.set_window_taskbar_icon(False)).start()

        def on_closing():
            domain.tunnel_manager.stop_all()
            return True

        def on_closed():
            domain.tunnel_manager.stop_all()

        window.events.shown += on_shown
        window.events.closing += on_closing
        window.events.closed += on_closed
        webview.start(debug=False)


if __name__ == "__main__":
    main()
