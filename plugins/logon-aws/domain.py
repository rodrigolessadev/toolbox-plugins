"""Módulo de domínio do plugin Logon AWS & Port Forwarding.
Gerencia processos de autenticação AWS SSO, túneis SSM, verificação de sessão STS e monitoramento de portas via TCP sockets.
"""
from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

def is_frozen_mode() -> bool:
    """Indica se o plugin está executando empacotado (PyInstaller frozen)."""
    return bool(getattr(sys, "frozen", False))


def get_plugin_dir() -> Path:
    """Resolve o diretório raiz do plugin em desenvolvimento ou empacotado (_MEIPASS)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen_mode() and meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent


PLUGIN_DIR = get_plugin_dir()
CONFIG_FILE = PLUGIN_DIR / "config.json"
ASSETS_DIR = PLUGIN_DIR / "ui" / "assets"
ICON_CONNECTED_PATH = ASSETS_DIR / "icon-connected.ico"
ICON_DISCONNECTED_PATH = ASSETS_DIR / "icon-disconnected.ico"

DEFAULT_CONFIG: Dict[str, Any] = {
    "profile": "",
    "local_port": "",
}

# Flag para evitar abrir prompt no Windows
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def set_window_taskbar_icon(is_connected: bool, hwnd: Optional[int] = None) -> bool:
    """Atualiza o ícone da janela e da barra de tarefas no Windows (delega para shared.web_utils)."""
    try:
        from shared.web_utils import set_window_taskbar_icon as _set_icon
    except ImportError:
        from plugins.shared.web_utils import set_window_taskbar_icon as _set_icon
    icon_path = ICON_CONNECTED_PATH if is_connected else ICON_DISCONNECTED_PATH
    return _set_icon(icon_path=icon_path, hwnd=hwnd)

def load_config() -> Dict[str, Any]:
    """Carrega as preferências salvas do plugin."""
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return {**DEFAULT_CONFIG, **data}
        except Exception:
            return DEFAULT_CONFIG.copy()
    return DEFAULT_CONFIG.copy()


def save_config(config: Dict[str, Any]) -> bool:
    """Salva preferências do usuário no config.json (no-op seguro em modo frozen)."""
    if is_frozen_mode():
        return False
    try:
        data = {**load_config(), **config}
        CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception:
        return False


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.6) -> bool:
    """Verifica se uma porta TCP local está aberta e respondendo."""
    if port <= 0 or port > 65535:
        return False
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except Exception:
        return False


def _find_cli_binary(command: str, windows_fallbacks: List[Path]) -> str:
    """Localiza um binário CLI no PATH ou em caminhos padrão de instalação no Windows."""
    resolved = shutil.which(command)
    if resolved:
        return str(resolved)
    if sys.platform == "win32":
        for candidate in windows_fallbacks:
            try:
                if candidate.is_file():
                    return str(candidate)
            except Exception:
                continue
    return ""


def check_cli_prerequisites() -> Dict[str, Any]:
    """Verifica se os utilitários externos AWS CLI v2 e Session Manager Plugin estão disponíveis."""
    aws_fallbacks = [
        Path(r"C:\Program Files\Amazon\AWSCLIV2\aws.exe"),
        Path(r"C:\Program Files (x86)\Amazon\AWSCLIV2\aws.exe"),
    ]
    ssm_fallbacks = [
        Path(r"C:\Program Files\Amazon\SessionManagerPlugin\bin\session-manager-plugin.exe"),
        Path(r"C:\Program Files (x86)\Amazon\SessionManagerPlugin\bin\session-manager-plugin.exe"),
    ]
    aws_path = _find_cli_binary("aws", aws_fallbacks)
    ssm_path = _find_cli_binary("session-manager-plugin", ssm_fallbacks)

    missing: List[str] = []
    if not aws_path:
        missing.append("AWS CLI v2")
    if not ssm_path:
        missing.append("AWS Session Manager Plugin")

    return {
        "aws_cli": {
            "installed": bool(aws_path),
            "path": aws_path,
            "name": "AWS CLI v2",
            "install_url": "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
        },
        "session_manager_plugin": {
            "installed": bool(ssm_path),
            "path": ssm_path,
            "name": "AWS Session Manager Plugin",
            "install_url": "https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html",
        },
        "missing": missing,
        "all_ok": bool(aws_path and ssm_path),
    }


def list_aws_profiles(config_path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Lê ~/.aws/config e retorna lista ordenada de profiles configurados."""
    try:
        target_path = Path(config_path) if config_path else (Path.home() / ".aws" / "config")
        if not target_path.is_file():
            return []
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(target_path, encoding="utf-8")
    except Exception:
        return []

    profiles: List[Dict[str, str]] = []
    for section in parser.sections():
        sec_name = section.strip()
        if sec_name == "default":
            profile_name = "default"
        elif sec_name.startswith("profile "):
            profile_name = sec_name[len("profile "):].strip()
        else:
            # Ignora seções auxiliares como [sso-session ...]
            continue

        if not profile_name:
            continue

        profiles.append({
            "name": profile_name,
            "sso_role_name": str(parser.get(section, "sso_role_name", fallback="")).strip(),
            "region": str(parser.get(section, "region", fallback="")).strip(),
            "sso_account_id": str(parser.get(section, "sso_account_id", fallback="")).strip(),
        })

    profiles.sort(key=lambda item: item["name"].lower())
    return profiles


def _is_session_expired_error(err_msg: str) -> bool:
    """Identifica mensagens de erro indicando sessão SSO/STS ausente ou expirada."""
    normalized = str(err_msg or "").lower()
    indicators = (
        "expired",
        "sso",
        "unable to locate credentials",
        "unauthorized",
        "invalidclienttokenid",
        "error loading sso token",
        "reauthenticate",
        "token has expired",
        "not logged in",
    )
    return any(token in normalized for token in indicators)


def check_sts_session(profile: str, timeout: float = 8.0) -> Tuple[bool, str]:
    """Executa 'aws sts get-caller-identity --output json' para verificar se a sessão AWS está ativa."""
    profile = profile.strip()
    if not profile:
        return False, "Profile AWS não informado."
    cmd = ["aws", "sts", "get-caller-identity", "--output", "json", "--profile", profile]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=timeout,
        )
        if res.returncode == 0:
            return True, res.stdout.strip()
        err = res.stderr.strip() or f"Código de saída {res.returncode}"
        return False, err
    except Exception as e:
        return False, str(e)


def get_sts_user_id(profile: str, timeout: float = 8.0) -> Tuple[bool, str]:
    """Obtém o UserId da sessão STS ativa para uso como username na autenticação IAM RDS."""
    profile = str(profile or "").strip()
    if not profile:
        return False, "Profile AWS não informado."
    cmd = [
        "aws", "sts", "get-caller-identity",
        "--query", "UserId",
        "--output", "text",
        "--profile", profile,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=timeout,
        )
        if res.returncode == 0:
            user_id = res.stdout.strip()
            if user_id and user_id != "None":
                return True, user_id
            return False, "Não foi possível obter o UserId da sessão AWS."
        err = res.stderr.strip() or f"Código de saída {res.returncode}"
        return False, err
    except Exception as e:
        return False, str(e)


def generate_rds_auth_token(
    profile: str,
    hostname: str,
    port: Any = 5432,
    region: str = "sa-east-1",
    username: Optional[str] = None,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Gera token temporário IAM RDS (válido por 15 min) sem persistir ou logar o segredo."""
    clean_profile = str(profile or "").strip()
    clean_host = str(hostname or "").strip()
    clean_region = str(region or "").strip() or "sa-east-1"

    if not clean_profile:
        return {"success": False, "error": "Por favor, informe seu profile AWS.", "session_expired": False}
    if not clean_host:
        return {"success": False, "error": "Por favor, informe o endpoint (Host RDS).", "session_expired": False}

    try:
        port_num = int(port) if port not in ("", None) else 5432
    except (ValueError, TypeError):
        return {"success": False, "error": "Por favor, informe uma porta RDS válida (1-65535).", "session_expired": False}

    if port_num < 1 or port_num > 65535:
        return {"success": False, "error": "Por favor, informe uma porta RDS válida (1-65535).", "session_expired": False}

    resolved_user = str(username or "").strip()
    if not resolved_user:
        ok_user, user_or_err = get_sts_user_id(clean_profile)
        if not ok_user:
            return {
                "success": False,
                "error": f"Falha ao obter UserId STS: {user_or_err}",
                "session_expired": _is_session_expired_error(user_or_err),
            }
        resolved_user = user_or_err

    cmd = [
        "aws", "rds", "generate-db-auth-token",
        "--hostname", clean_host,
        "--port", str(port_num),
        "--region", clean_region,
        "--username", resolved_user,
        "--profile", clean_profile,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=timeout,
        )
        if res.returncode != 0:
            err = res.stderr.strip() or f"Código de saída {res.returncode}"
            return {
                "success": False,
                "error": f"Falha ao gerar token IAM RDS: {err}",
                "session_expired": _is_session_expired_error(err),
            }

        token = res.stdout.strip()
        if not token:
            return {
                "success": False,
                "error": "AWS CLI retornou token RDS vazio.",
                "session_expired": False,
            }

        now = time.time()
        expires_in = 900
        return {
            "success": True,
            "username": resolved_user,
            "token": token,
            "hostname": clean_host,
            "port": port_num,
            "region": clean_region,
            "expires_in_seconds": expires_in,
            "generated_at": now,
            "expires_at": now + expires_in,
        }
    except Exception as e:
        err_str = str(e)
        return {
            "success": False,
            "error": f"Erro ao executar geração de token RDS: {err_str}",
            "session_expired": _is_session_expired_error(err_str),
        }


def discover_ec2_target(profile: str, region: str = "sa-east-1") -> Tuple[bool, str]:
    """Busca a instância EC2 com a tag Name='SSH Tunneling Instance' em estado running."""
    profile = profile.strip()
    if not profile:
        return False, "Profile AWS não informado."
    cmd = [
        "aws", "ec2", "describe-instances",
        "--filters", "Name=tag:Name,Values=SSH Tunneling Instance", "Name=instance-state-name,Values=running",
        "--output", "text",
        "--query", "Reservations[*].Instances[*].InstanceId",
        "--region", region,
        "--profile", profile,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=15.0,
        )
        if res.returncode != 0:
            err_msg = res.stderr.strip() or f"Código de saída {res.returncode}"
            return False, f"Falha ao consultar instâncias EC2: {err_msg}"

        instance_id = res.stdout.strip()
        if not instance_id or instance_id == "None":
            return False, f"Nenhuma instância EC2 'SSH Tunneling Instance' em execução encontrada na região {region}"

        # Se vier mais de uma instância, pega a primeira
        first_instance = instance_id.split()[0]
        return True, first_instance
    except Exception as e:
        return False, f"Erro ao executar consulta EC2: {e}"


def terminate_process_tree(proc: Optional[subprocess.Popen[str]]) -> None:
    """Encerra um processo e toda a sua árvore de subprocessos filhos recursivamente."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        pass

    pid = proc.pid
    if sys.platform == "win32":
        try:
            # /F força o término, /T mata a árvore inteira de processos filhos (como session-manager-plugin.exe)
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=3.0,
            )
        except Exception:
            pass

    # Fallback / garantia de encerramento via interface Python
    try:
        proc.terminate()
        try:
            proc.wait(timeout=1.0)
        except Exception:
            proc.kill()
    except Exception:
        pass


class AwsTunnelManager:
    """Gerenciador singleton para túneis AWS, sessões SSO no navegador e fluxo One-Click."""

    def __init__(self) -> None:
        self.process: Optional[subprocess.Popen[str]] = None
        self.sso_process: Optional[subprocess.Popen[str]] = None
        self.logs: List[str] = []
        self.active_profile: str = ""
        self.active_port: int = 42586
        self.current_state: str = "idle"  # idle, checking_sts, authenticating_sso, starting_tunnel, connected
        self._last_taskbar_icon_connected: Optional[bool] = None
        self._lock = threading.RLock()

    def _sync_taskbar_icon(self, is_connected: bool, force: bool = False) -> None:
        """Sincroniza o ícone da barra de tarefas evitando chamadas redundantes no polling."""
        with self._lock:
            if not force and self._last_taskbar_icon_connected == is_connected:
                return
        if set_window_taskbar_icon(is_connected):
            with self._lock:
                self._last_taskbar_icon_connected = is_connected

    def append_log(self, text: str) -> None:
        """Adiciona linha ao histórico de logs com timestamp."""
        ts = time.strftime("%H:%M:%S")
        entry = f"[{ts}] {text.strip()}"
        with self._lock:
            self.logs.append(entry)
            if len(self.logs) > 300:
                self.logs.pop(0)

    def get_logs(self) -> List[str]:
        """Retorna cópia dos logs recentes."""
        with self._lock:
            return list(self.logs)

    def clear_logs(self) -> None:
        """Limpa o histórico de logs."""
        with self._lock:
            self.logs.clear()

    def cancel_sso_login(self) -> Dict[str, Any]:
        """Cancela o processo de login SSO em andamento e seus processos filhos."""
        with self._lock:
            if self.sso_process:
                self.append_log("Cancelando processo de login AWS SSO...")
                terminate_process_tree(self.sso_process)
                self.sso_process = None

            self.current_state = "idle"
            self.append_log("Autenticação SSO cancelada pelo usuário.")
            return {"success": True, "message": "Login SSO cancelado."}

    def run_sso_login(
        self,
        profile: str,
        on_success_callback: Optional[Callable[[], None]] = None,
    ) -> Dict[str, Any]:
        """Executa login AWS SSO em background delegando a autorização ao navegador padrão."""
        profile = profile.strip()
        if not profile:
            return {"success": False, "error": "Por favor, informe seu usuário/profile AWS."}

        with self._lock:
            if self.sso_process and self.sso_process.poll() is None:
                return {"success": False, "error": "Já existe uma autenticação SSO em andamento."}

            self.active_profile = profile
            self.current_state = "authenticating_sso"

        self.append_log(f"Iniciando AWS SSO Login para o profile '{profile}' no navegador padrão...")

        cmd = ["aws", "sso", "login", "--profile", profile]

        def _login_worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
                with self._lock:
                    self.sso_process = proc

                if proc.stdout:
                    for line in iter(proc.stdout.readline, ""):
                        if not line:
                            break
                        line_str = line.strip()
                        self.append_log(line_str)

                proc.wait()

                if proc.returncode == 0:
                    self.append_log(f"✔ AWS SSO Login concluído com sucesso para '{profile}'!")
                    if on_success_callback:
                        on_success_callback()
                    else:
                        with self._lock:
                            self.current_state = "idle"
                else:
                    self.append_log(f"✖ AWS SSO Login finalizou com código {proc.returncode}.")
                    with self._lock:
                        self.current_state = "idle"

            except Exception as e:
                self.append_log(f"Erro ao executar login AWS: {e}")
                with self._lock:
                    self.current_state = "idle"
            finally:
                with self._lock:
                    if self.sso_process == proc:
                        self.sso_process = None

        threading.Thread(target=_login_worker, daemon=True).start()
        return {"success": True, "message": f"Login SSO iniciado para profile '{profile}'."}

    def start_tunnel(
        self,
        profile: str,
        local_port: Any = "",
        region: str = "sa-east-1",
        target_instance_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Inicia túnel SSM Port Forwarding com porta 22 fixa e target EC2 automático."""
        profile = profile.strip()
        if not profile:
            return {"success": False, "error": "Por favor, informe seu usuário/profile AWS."}

        try:
            port_num = int(local_port) if local_port else 0
        except (ValueError, TypeError):
            port_num = 0

        if port_num <= 0:
            return {"success": False, "error": "Por favor, informe uma porta local válida para abrir o túnel."}

        local_port = port_num

        with self._lock:
            if self.process and self.process.poll() is None:
                return {
                    "success": False,
                    "error": "Já existe um túnel ativo. Desconecte antes de iniciar outro.",
                }
            self.current_state = "starting_tunnel"

        self.active_profile = profile
        self.active_port = local_port

        save_config({
            "profile": profile,
            "local_port": local_port,
        })

        if target_instance_id:
            instance_id = target_instance_id
        else:
            self.append_log(f"Descobrindo instância EC2 'SSH Tunneling Instance' em {region}...")
            ok, inst = discover_ec2_target(profile, region)
            if not ok:
                self.append_log(f"Erro na busca de EC2: {inst}")
                with self._lock:
                    self.current_state = "idle"
                return {"success": False, "error": inst}
            instance_id = inst
            self.append_log(f"Instância encontrada: {instance_id}")

        params = json.dumps({"portNumber": ["22"], "localPortNumber": [str(local_port)]})
        cmd = [
            "aws", "ssm", "start-session",
            "--target", instance_id,
            "--document-name", "AWS-StartPortForwardingSession",
            "--parameters", params,
            "--region", region,
            "--profile", profile,
        ]

        self.append_log(f"Iniciando túnel SSM: 127.0.0.1:{local_port} -> {instance_id}:22")

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
            )
            with self._lock:
                self.process = proc
                self.current_state = "starting_tunnel"
        except Exception as e:
            self.append_log(f"Falha ao executar comando SSM: {e}")
            with self._lock:
                self.current_state = "idle"
            return {"success": False, "error": str(e)}

        def _reader_worker(p: subprocess.Popen[str]) -> None:
            try:
                if p.stdout:
                    for line in iter(p.stdout.readline, ""):
                        if not line:
                            break
                        self.append_log(line.strip())
                p.wait()
                self.append_log(f"Túnel SSM encerrado (código: {p.returncode}).")
            except Exception as e:
                self.append_log(f"Erro no monitoramento do túnel: {e}")
            finally:
                with self._lock:
                    if self.process == p:
                        self.process = None
                        self.current_state = "idle"
                self._sync_taskbar_icon(False, force=True)
                threading.Timer(0.2, lambda: self._sync_taskbar_icon(False, force=True)).start()

        threading.Thread(target=_reader_worker, args=(proc,), daemon=True).start()
        return {"success": True, "message": f"Túnel iniciado na porta {local_port}.", "instance_id": instance_id}

    def one_click_connect(
        self,
        profile: str,
        local_port: Any = "",
        region: str = "sa-east-1",
    ) -> Dict[str, Any]:
        """Fluxo unificado One-Click Connect:

        1. Verifica sessão STS prévia.
        2. Se ativa, conecta o túnel SSM diretamente.
        3. Se expirada, abre navegador padrão para autenticação SSO e conecta automaticamente ao finalizar.
        """
        profile = profile.strip()
        if not profile:
            return {"success": False, "error": "Por favor, informe seu usuário/profile AWS."}

        try:
            port_num = int(local_port) if local_port else 0
        except (ValueError, TypeError):
            port_num = 0

        if port_num <= 0:
            return {"success": False, "error": "Por favor, informe uma porta local válida para abrir o túnel."}

        local_port = port_num

        with self._lock:
            if self.process and self.process.poll() is None:
                return {
                    "success": False,
                    "error": "Já existe um túnel ativo. Desconecte antes de iniciar outro.",
                }
            if self.sso_process and self.sso_process.poll() is None:
                return {
                    "success": False,
                    "error": "Já existe uma autenticação SSO em andamento.",
                }

        save_config({
            "profile": profile,
            "local_port": local_port,
        })

        def _one_click_worker() -> None:
            with self._lock:
                self.current_state = "checking_sts"
            self.append_log(f"Verificando sessão ativa para '{profile}' via AWS STS...")

            is_active, sts_msg = check_sts_session(profile)

            if is_active:
                self.append_log(f"✔ Sessão AWS ativa para '{profile}'! Pulando autenticação SSO...")
                self.start_tunnel(profile, local_port, region)
            else:
                self.append_log(f"⚠️ Sessão AWS não autenticada ou expirada para '{profile}'.")
                self.append_log("Abrindo navegador padrão para autorização AWS SSO...")

                def _on_sso_success() -> None:
                    self.append_log(f"🚀 Autenticação concluída! Conectando túnel SSM automaticamente na porta {local_port}...")
                    self.start_tunnel(profile, local_port, region)

                self.run_sso_login(
                    profile=profile,
                    on_success_callback=_on_sso_success,
                )

        threading.Thread(target=_one_click_worker, daemon=True).start()
        return {"success": True, "message": "Fluxo One-Click Connect iniciado."}

    def stop_tunnel(self) -> Dict[str, Any]:
        """Interrompe o processo do túnel SSM ativo e toda a sua árvore de subprocessos."""
        with self._lock:
            if not self.process:
                self.append_log("Nenhum processo de túnel em execução.")
                self._sync_taskbar_icon(False, force=True)
                return {"success": True, "message": "Nenhum túnel ativo."}

            try:
                self.append_log("Encerrando processo do túnel SSM e processos filhos...")
                terminate_process_tree(self.process)
                self.process = None
                self.current_state = "idle"
                self.append_log("✔ Túnel desconectado com sucesso.")
                self._sync_taskbar_icon(False, force=True)
                return {"success": True, "message": "Túnel desconectado."}
            except Exception as e:
                self.append_log(f"Erro ao interromper túnel: {e}")
                self.process = None
                self.current_state = "idle"
                self._sync_taskbar_icon(False, force=True)
                return {"success": False, "error": str(e)}

    def stop_all(self) -> None:
        """Encerra imediatamente todos os subprocessos ativos (túnel SSM e login SSO) e libera recursos."""
        with self._lock:
            if self.process:
                terminate_process_tree(self.process)
                self.process = None
            if self.sso_process:
                terminate_process_tree(self.sso_process)
                self.sso_process = None
            self.current_state = "idle"
        self._sync_taskbar_icon(False, force=True)

    def get_status(self, custom_port: Any = None) -> Dict[str, Any]:
        """Retorna o estado detalhado da conexão e dos subprocessos, sincronizando o ícone da barra de tarefas."""
        try:
            port = int(custom_port) if custom_port else (int(self.active_port) if self.active_port else 0)
        except (ValueError, TypeError):
            port = 0

        has_tunnel = self.process is not None and self.process.poll() is None
        port_active = is_port_open(port) if (has_tunnel and port > 0) else False
        has_sso = self.sso_process is not None and self.sso_process.poll() is None

        state = self.current_state
        if has_tunnel and port_active:
            state = "connected"
        elif has_tunnel and not port_active:
            state = "starting_tunnel"
        elif has_sso:
            state = "authenticating_sso"
        elif not has_tunnel and not has_sso and state not in ("checking_sts", "starting_tunnel"):
            state = "disconnected"

        is_connected = has_tunnel and port_active
        self._sync_taskbar_icon(is_connected)

        return {
            "connected": is_connected,
            "process_running": has_tunnel,
            "sso_running": has_sso,
            "state": state,
            "port": port,
            "profile": self.active_profile,
        }

    def generate_rds_credentials(
        self,
        profile: str,
        hostname: str,
        port: Any = 5432,
        region: str = "sa-east-1",
        username: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Gera credenciais temporárias RDS IAM registrando apenas logs sanitizados."""
        clean_profile = str(profile or "").strip()
        clean_host = str(hostname or "").strip()
        clean_region = str(region or "").strip() or "sa-east-1"
        self.append_log(
            f"Gerando credenciais temporárias IAM RDS para '{clean_host or 'N/D'}' (profile '{clean_profile or 'N/D'}')..."
        )
        result = generate_rds_auth_token(
            profile=clean_profile,
            hostname=clean_host,
            port=port,
            region=clean_region,
            username=username,
        )
        if result.get("success"):
            self.append_log(
                f"✔ Token IAM RDS gerado para {result['hostname']}:{result['port']} | Profile: {clean_profile} | Usuário: {result.get('username', '')} (válido por 15 min)."
            )
        else:
            self.append_log(f"✖ {result.get('error', 'Falha ao gerar credenciais RDS.')}")
        return result


# Instância global gerenciadora
tunnel_manager = AwsTunnelManager()
