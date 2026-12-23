"""Testes unitários para o plugin Logon AWS & Port Forwarding (Issue #67).
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.plugin("logon-aws")
import sys
import importlib.util

ROOT = Path(__file__).parent.parent
PLUGIN_DIR = ROOT / "plugins" / "logon-aws"
PLUGINS_ROOT = ROOT / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

import shared.db_utils as shared_db_utils

spec = importlib.util.spec_from_file_location("logon_aws_domain", PLUGIN_DIR / "domain.py")
domain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(domain)

db_spec = importlib.util.spec_from_file_location("logon_aws_db", PLUGIN_DIR / "db.py")
db_module = importlib.util.module_from_spec(db_spec)
db_spec.loader.exec_module(db_module)


@pytest.fixture(autouse=True)
def isolate_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Garante que nenhum teste crie config.json ou altere o toolbox.db real do usuário."""
    temp_config = tmp_path / "config.json"
    temp_db = tmp_path / "toolbox.db"
    monkeypatch.setattr(domain, "CONFIG_FILE", temp_config)
    monkeypatch.setattr(shared_db_utils, "get_central_db_path", lambda: temp_db)
    return temp_db


def test_logon_aws_config_load_and_save() -> None:
    """Testa leitura e gravação de configurações com profile e porta vazios iniciais."""
    # Config padrão inicial sem usuário ou porta fixos
    cfg = domain.load_config()
    assert cfg["profile"] == ""
    assert cfg["local_port"] == ""

    # Salva customização
    domain.save_config({"profile": "prod-admin", "local_port": 5433})
    saved = domain.load_config()
    assert saved["profile"] == "prod-admin"
    assert saved["local_port"] == 5433


def test_initial_status_is_disconnected_even_if_port_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida que sem processo ativo o status é sempre desconectado ao abrir o plugin."""
    mgr = domain.AwsTunnelManager()
    mgr.process = None

    # Simula porta aberta no sistema operacional por outro serviço
    monkeypatch.setattr(domain, "is_port_open", lambda port, host="127.0.0.1", timeout=0.6: True)

    status = mgr.get_status(42586)
    assert status["connected"] is False
    assert status["process_running"] is False


@patch("subprocess.run")
def test_discover_ec2_target(mock_run: MagicMock) -> None:
    """Testa busca automática de instância EC2 em sa-east-1."""
    mock_run.return_value = MagicMock(
        returncode=0,
        stdout="i-0123456789abcdef0\n",
        stderr=""
    )

    ok, inst_id = domain.discover_ec2_target("test-profile", "sa-east-1")
    assert ok is True
    assert inst_id == "i-0123456789abcdef0"


def test_aws_tunnel_manager_logs() -> None:
    """Valida manipulação do histórico de logs."""
    mgr = domain.AwsTunnelManager()
    mgr.clear_logs()
    mgr.append_log("Mensagem de teste 1")
    mgr.append_log("Mensagem de teste 2")

    logs = mgr.get_logs()
    assert len(logs) == 2
    assert "Mensagem de teste 1" in logs[0]
    assert "Mensagem de teste 2" in logs[1]

    mgr.clear_logs()
    assert len(mgr.get_logs()) == 0


@patch("subprocess.Popen")
def test_aws_tunnel_manager_start_and_stop(mock_popen: MagicMock) -> None:
    """Testa inicialização e encerramento de processos de túnel com mock."""
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.wait.return_value = 0
    mock_popen.return_value = mock_proc

    mgr = domain.AwsTunnelManager()
    # Inicia com target fixo mockado
    res = mgr.start_tunnel(profile="test-profile", local_port=42586, target_instance_id="i-mocked123")
    assert res["success"] is True
    assert res["instance_id"] == "i-mocked123"

    # Bloqueia iniciar túnel duplicado
    res2 = mgr.start_tunnel(profile="test-profile", local_port=42586)
    assert res2["success"] is False
    assert "Já existe um túnel ativo" in res2["error"]

    # Encerra túnel
    res_stop = mgr.stop_tunnel()
    assert res_stop["success"] is True
    assert mock_proc.terminate.called
    assert mgr.process is None


@patch("subprocess.run")
def test_check_sts_session(mock_run: MagicMock) -> None:
    """Valida checagem de sessão AWS STS com sessão válida e expirada."""
    # 1. Sessão ativa
    mock_run.return_value = MagicMock(
        returncode=0,
        stdout='{"UserId": "AROA...", "Account": "123456789012", "Arn": "arn:aws:sts::123456789012:assumed-role/..."}',
        stderr=""
    )
    ok, msg = domain.check_sts_session("test-profile")
    assert ok is True
    assert "UserId" in msg

    # 2. Sessão expirada / erro
    mock_run.return_value = MagicMock(
        returncode=254,
        stdout="",
        stderr="The SSO session associated with this profile has expired or is invalid."
    )
    ok, err = domain.check_sts_session("test-profile")
    assert ok is False
    assert "expired" in err


@patch.object(domain, "check_sts_session")
@patch.object(domain.AwsTunnelManager, "start_tunnel")
def test_one_click_connect_with_active_session(
    mock_start_tunnel: MagicMock,
    mock_check_sts: MagicMock,
) -> None:
    """Valida que sessão ativa pula o SSO e inicia o túnel diretamente."""
    mock_check_sts.return_value = (True, "Session Active")
    mock_start_tunnel.return_value = {"success": True}

    mgr = domain.AwsTunnelManager()
    res = mgr.one_click_connect("test-profile", 42586, "sa-east-1")
    assert res["success"] is True

    # Aguarda a thread do one_click executar
    import time
    time.sleep(0.1)

    mock_check_sts.assert_called_once_with("test-profile")
    mock_start_tunnel.assert_called_once_with("test-profile", 42586, "sa-east-1")


@patch.object(domain, "check_sts_session")
@patch.object(domain.AwsTunnelManager, "run_sso_login")
def test_one_click_connect_with_expired_session(
    mock_sso_login: MagicMock,
    mock_check_sts: MagicMock,
) -> None:
    """Valida que sessão expirada aciona o fluxo de login SSO com callback."""
    mock_check_sts.return_value = (False, "Expired")
    mock_sso_login.return_value = {"success": True}

    mgr = domain.AwsTunnelManager()
    res = mgr.one_click_connect("test-profile", 42586, "sa-east-1")
    assert res["success"] is True

    import time
    time.sleep(0.1)

    mock_check_sts.assert_called_once_with("test-profile")
    mock_sso_login.assert_called_once()


def test_cancel_sso_login() -> None:
    """Valida cancelamento do processo de login SSO."""
    mgr = domain.AwsTunnelManager()
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mgr.sso_process = mock_proc

    res = mgr.cancel_sso_login()
    assert res["success"] is True
    assert mock_proc.terminate.called
    assert mgr.sso_process is None
    assert mgr.current_state == "idle"


@patch("subprocess.Popen")
def test_run_sso_login_browser(mock_popen: MagicMock) -> None:
    """Valida que aws sso login é invocado diretamente para abrir o navegador padrão."""
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.stdout = None
    mock_proc.wait.return_value = 0
    mock_popen.return_value = mock_proc

    mgr = domain.AwsTunnelManager()
    mgr.run_sso_login("test-profile")
    import time
    time.sleep(0.05)
    cmd_called = mock_popen.call_args[0][0]
    assert cmd_called == ["aws", "sso", "login", "--profile", "test-profile"]


def test_status_icon_assets_exist() -> None:
    """Valida que os arquivos .ico conectados e desconectados existem e têm tamanho válido."""
    assert domain.ICON_CONNECTED_PATH.exists(), "icon-connected.ico deve existir"
    assert domain.ICON_DISCONNECTED_PATH.exists(), "icon-disconnected.ico deve existir"
    assert domain.ICON_CONNECTED_PATH.stat().st_size > 1000
    assert domain.ICON_DISCONNECTED_PATH.stat().st_size > 1000


def test_empty_profile_validation_rejects_execution() -> None:
    """Valida que chamadas com profile vazio são rejeitadas com erro amigável."""
    mgr = domain.AwsTunnelManager()
    
    res_sso = mgr.run_sso_login("")
    assert res_sso["success"] is False
    assert "informe seu usuário/profile" in res_sso["error"]

    res_tunnel = mgr.start_tunnel("", local_port=42586)
    assert res_tunnel["success"] is False
    assert "informe seu usuário/profile" in res_tunnel["error"]


def test_set_window_taskbar_icon_win32_execution() -> None:
    """Valida que set_window_taskbar_icon lida com execução segura em ambiente Windows."""
    # Teste com connected=True
    res_conn = domain.set_window_taskbar_icon(True)
    assert isinstance(res_conn, bool)

    # Teste com connected=False
    res_disc = domain.set_window_taskbar_icon(False)
    assert isinstance(res_disc, bool)


def test_terminate_process_tree() -> None:
    """Valida que terminate_process_tree lida com processos None ou ativos com segurança."""
    # Com None
    domain.terminate_process_tree(None)

    # Com processo mock
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.pid = 99999
    
    with patch("subprocess.run") as mock_run:
        domain.terminate_process_tree(mock_proc)
        mock_proc.terminate.assert_called_once()
        if sys.platform == "win32":
            mock_run.assert_called_once()
            args = mock_run.call_args[0][0]
            assert "taskkill" in args
            assert "99999" in args


def test_stop_all_cleans_active_processes() -> None:
    """Valida que stop_all encerra tanto o processo de túnel quanto o processo de SSO."""
    mgr = domain.AwsTunnelManager()
    mock_t_proc = MagicMock()
    mock_t_proc.poll.return_value = None
    mock_t_proc.pid = 11111

    mock_s_proc = MagicMock()
    mock_s_proc.poll.return_value = None
    mock_s_proc.pid = 22222

    mgr.process = mock_t_proc
    mgr.sso_process = mock_s_proc
    mgr.current_state = "connected"

    with patch.object(domain, "terminate_process_tree") as mock_term, \
         patch.object(domain, "set_window_taskbar_icon") as mock_icon:
        mgr.stop_all()
        assert mock_term.call_count == 2
        assert mgr.process is None
        assert mgr.sso_process is None
        assert mgr.current_state == "idle"
        mock_icon.assert_called_once_with(False)


def test_api_methods_handle_empty_payload_without_hardcoded_fallback() -> None:
    """Valida que todos os métodos da LogonAwsApi em main.py tratam payloads vazios sem fallback hardcoded."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("logon_aws_main", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logon_main)

    api = logon_main.LogonAwsApi()

    # check_sts com {}
    res_sts = api.check_sts({})
    assert res_sts["active"] is False
    assert "não informado" in res_sts["message"]

    # one_click_connect com {}
    res_occ = api.one_click_connect({})
    assert res_occ["success"] is False
    assert "informe seu usuário/profile" in res_occ["error"]

    # sso_login com {}
    res_sso = api.sso_login({})
    assert res_sso["success"] is False
    assert "informe seu usuário/profile" in res_sso["error"]

    # connect_tunnel com {}
    res_tunnel = api.connect_tunnel({})
    assert res_tunnel["success"] is False
    assert "informe seu usuário/profile" in res_tunnel["error"]


def test_no_hardcoded_user_in_codebase() -> None:
    """Audita os arquivos de código-fonte do plugin para garantir que 'rodrigo.lessa' não está hardcoded."""
    target_files = [
        PLUGIN_DIR / "main.py",
        PLUGIN_DIR / "domain.py",
        PLUGIN_DIR / "db.py",
        PLUGIN_DIR / "ui" / "index.html",
        PLUGIN_DIR / "ui" / "app.js",
    ]
    for file_path in target_files:
        assert file_path.exists()
        content = file_path.read_text(encoding="utf-8")
        assert "rodrigo.lessa" not in content, f"Encontrada referência hardcoded em {file_path.name}"


def test_empty_port_validation() -> None:
    """Valida que start_tunnel e one_click_connect rejeitam chamadas com portas vazias ou inválidas."""
    mgr = domain.AwsTunnelManager()

    # Porta vazia
    res1 = mgr.start_tunnel(profile="meu-usuario", local_port="")
    assert res1["success"] is False
    assert "informe uma porta local válida" in res1["error"]

    # Porta 0 ou negativa
    res2 = mgr.start_tunnel(profile="meu-usuario", local_port=0)
    assert res2["success"] is False
    assert "informe uma porta local válida" in res2["error"]

    # One-Click com porta vazia
    res3 = mgr.one_click_connect(profile="meu-usuario", local_port="")
    assert res3["success"] is False
    assert "informe uma porta local válida" in res3["error"]


def test_config_json_not_present_in_repo() -> None:
    """Garante que nenhum config.json de preferências de usuário está salvo na pasta do plugin no repositório."""
    config_file = PLUGIN_DIR / "config.json"
    assert not config_file.exists(), "config.json não deve existir no repositório limpo!"


@patch("subprocess.Popen")
def test_ssm_tunnel_exit_updates_icon_and_state(mock_popen: MagicMock) -> None:
    """Valida que o encerramento do túnel SSM (código 0 ou erro) atualiza o ícone para desconectado."""
    import time
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.returncode = 0
    mock_proc.stdout.readline.side_effect = ["Starting session...", ""]
    mock_proc.wait.return_value = 0
    mock_popen.return_value = mock_proc

    mgr = domain.AwsTunnelManager()
    with patch.object(domain, "set_window_taskbar_icon") as mock_icon:
        res = mgr.start_tunnel(profile="user-test", local_port=42586, target_instance_id="i-test123")
        assert res["success"] is True

        # Aguarda thread _reader_worker finalizar
        time.sleep(0.1)

        assert mgr.process is None
        assert mgr.current_state == "idle"
        # Verifica se set_window_taskbar_icon(False) foi chamado
        mock_icon.assert_called_with(False)


@patch("subprocess.Popen")
def test_ssm_tunnel_abnormal_exit_updates_icon(mock_popen: MagicMock) -> None:
    """Valida que o encerramento do túnel SSM com erro (código 255) atualiza o ícone para desconectado."""
    import time
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.returncode = 255
    mock_proc.stdout.readline.side_effect = ["Session ended with error", ""]
    mock_proc.wait.return_value = 255
    mock_popen.return_value = mock_proc

    mgr = domain.AwsTunnelManager()
    with patch.object(domain, "set_window_taskbar_icon") as mock_icon:
        res = mgr.start_tunnel(profile="user-test", local_port=42586, target_instance_id="i-test123")
        assert res["success"] is True

        time.sleep(0.1)

        assert mgr.process is None
        assert mgr.current_state == "idle"
        mock_icon.assert_called_with(False)


def test_list_aws_profiles_parses_config_and_ignores_sso_session(tmp_path: Path) -> None:
    """Valida parsing de ~/.aws/config com [default], [profile ...] e exclusão de [sso-session ...]."""
    aws_cfg = tmp_path / "config"
    aws_cfg.write_text(
        """
[sso-session senior-sso]
sso_start_url = https://senior.awsapps.com/start
sso_region = us-east-1

[default]
region = sa-east-1

[profile esocial-db]
sso_account_id = 570116671005
sso_role_name = hcmprod-rds-iam-esocialdb
region = sa-east-1
output = json

[profile seniorx-db]
sso_role_name = hcmprod-rds-iam-seniorxdb
region = sa-east-1
""".strip(),
        encoding="utf-8",
    )

    profiles = domain.list_aws_profiles(aws_cfg)
    names = [p["name"] for p in profiles]
    assert names == ["default", "esocial-db", "seniorx-db"]

    esocial = next(p for p in profiles if p["name"] == "esocial-db")
    assert esocial["sso_role_name"] == "hcmprod-rds-iam-esocialdb"
    assert esocial["sso_account_id"] == "570116671005"
    assert esocial["region"] == "sa-east-1"


def test_list_aws_profiles_missing_file(tmp_path: Path) -> None:
    """Valida retorno vazio seguro quando ~/.aws/config não existe."""
    assert domain.list_aws_profiles(tmp_path / "inexistente") == []


def test_list_aws_profiles_permission_error_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida retorno vazio seguro quando ~/.aws/config gera PermissionError."""
    def _raise_perm(_self: Path) -> bool:
        raise PermissionError("Acesso negado")

    monkeypatch.setattr(Path, "is_file", _raise_perm)
    assert domain.list_aws_profiles() == []


def test_db_crud_central_sqlite_and_no_local_db(tmp_path: Path) -> None:
    """Valida CRUD de conexões no SQLite central isolado e ausência de .db na pasta do plugin."""
    central_db = tmp_path / "toolbox.db"
    db = db_module.LogonAwsDatabase(central_db)
    db.init_schema()

    res1 = db.save_connection(
        name="eSocial PROD",
        aws_profile="esocial-db",
        rds_hostname="hcm-esocial.rds.amazonaws.com",
        rds_port=5432,
        local_port=56789,
        region="sa-east-1",
    )
    assert res1["success"] is True
    conn1 = res1["connection"]
    assert conn1["is_last_used"] is True

    res2 = db.save_connection(
        name="SeniorX PROD",
        aws_profile="seniorx-db",
        rds_hostname="hcm-seniorx.rds.amazonaws.com",
        rds_port=5432,
        local_port=56790,
        region="sa-east-1",
    )
    assert res2["success"] is True
    conn2 = res2["connection"]

    # Último salvo deve estar marcado como last_used
    last = db.get_last_used()
    assert last is not None
    assert last["id"] == conn2["id"]

    # Marcar primeiro novamente
    assert db.mark_last_used(conn1["id"]) is True
    assert db.get_last_used()["id"] == conn1["id"]

    # Atualizar por ID
    upd = db.save_connection(
        name="eSocial PROD Editado",
        aws_profile="esocial-db",
        rds_hostname="novo-host.rds.amazonaws.com",
        rds_port=5433,
        local_port=56799,
        region="us-east-1",
        connection_id=conn1["id"],
    )
    assert upd["success"] is True
    assert upd["connection"]["rds_port"] == 5433
    assert upd["connection"]["local_port"] == 56799

    # Excluir
    assert db.delete_connection(conn1["id"]) is True
    remaining = db.list_connections()
    assert len(remaining) == 1
    assert remaining[0]["id"] == conn2["id"]

    # Garantir que nenhum arquivo .db foi criado dentro da pasta do plugin
    assert list(PLUGIN_DIR.glob("*.db")) == []


def test_db_validation_and_legacy_migration(tmp_path: Path) -> None:
    """Valida rejeição de portas/campos inválidos e migração única de config.json legado."""
    db = db_module.LogonAwsDatabase(tmp_path / "toolbox.db")
    db.init_schema()

    err_name = db.save_connection(name="", aws_profile="esocial-db")
    assert err_name["success"] is False

    err_port = db.save_connection(name="Inválido", aws_profile="esocial-db", rds_port=70000)
    assert err_port["success"] is False

    legacy_cfg = tmp_path / "legacy_config.json"
    legacy_cfg.write_text(json.dumps({"profile": "meu-profile", "local_port": 56789}), encoding="utf-8")

    migrated = db.migrate_legacy_config(legacy_cfg)
    assert migrated is True
    conns = db.list_connections()
    assert len(conns) == 1
    assert conns[0]["aws_profile"] == "meu-profile"
    assert conns[0]["local_port"] == 56789
    assert conns[0]["is_last_used"] is True

    # Segunda execução não duplica
    assert db.migrate_legacy_config(legacy_cfg) is False
    assert len(db.list_connections()) == 1


@patch("subprocess.run")
def test_check_sts_session_forces_json_output(mock_run: MagicMock) -> None:
    """Garante que check_sts_session envia --output json explicitamente."""
    mock_run.return_value = MagicMock(returncode=0, stdout='{"UserId": "AROA..."}', stderr="")
    ok, _ = domain.check_sts_session("esocial-db")
    assert ok is True
    cmd = mock_run.call_args[0][0]
    assert "--output" in cmd
    assert cmd[cmd.index("--output") + 1] == "json"


@patch("subprocess.run")
def test_get_sts_user_id_and_generate_rds_auth_token(mock_run: MagicMock) -> None:
    """Valida obtenção de UserId via STS e geração de token temporário RDS com expiração de 900s."""
    mock_run.side_effect = [
        MagicMock(returncode=0, stdout="AROAYJPM2AYO5BRGJTDY2:usuario@senior.com.br\n", stderr=""),
        MagicMock(returncode=0, stdout="hcm-esocial.rds.amazonaws.com:5432/?Action=connect&X-Amz-Expires=900&Token=SECRET_XYZ\n", stderr=""),
    ]

    res = domain.generate_rds_auth_token(
        profile="esocial-db",
        hostname="hcm-esocial.rds.amazonaws.com",
        port=5432,
        region="sa-east-1",
    )
    assert res["success"] is True
    assert res["username"] == "AROAYJPM2AYO5BRGJTDY2:usuario@senior.com.br"
    assert "SECRET_XYZ" in res["token"]
    assert res["expires_in_seconds"] == 900
    assert res["expires_at"] > res["generated_at"]

    # Verifica argumentos passados ao generate-db-auth-token
    rds_cmd = mock_run.call_args_list[1][0][0]
    assert rds_cmd[:3] == ["aws", "rds", "generate-db-auth-token"]
    assert "--hostname" in rds_cmd
    assert "--username" in rds_cmd
    assert "AROAYJPM2AYO5BRGJTDY2:usuario@senior.com.br" in rds_cmd


@patch("subprocess.run")
def test_generate_rds_token_expired_session_and_security_audit(mock_run: MagicMock, tmp_path: Path) -> None:
    """Valida sinalização de sessão expirada e garante que tokens nunca vazam em logs ou SQLite."""
    # 1. Sessão expirada no STS
    mock_run.return_value = MagicMock(
        returncode=255,
        stdout="",
        stderr="Error loading SSO Token: Token for https://senior.awsapps.com/start does not exist",
    )
    mgr = domain.AwsTunnelManager()
    mgr.clear_logs()
    res_exp = mgr.generate_rds_credentials(
        profile="esocial-db",
        hostname="hcm-esocial.rds.amazonaws.com",
    )
    assert res_exp["success"] is False
    assert res_exp["session_expired"] is True

    # 2. Sucesso: token NUNCA deve aparecer nos logs nem no banco
    secret_token = "SUPER_SECRET_RDS_TOKEN_DO_NOT_LOG_987654"
    mock_run.side_effect = [
        MagicMock(returncode=0, stdout="AROA123:usuario@senior.com.br\n", stderr=""),
        MagicMock(returncode=0, stdout=f"{secret_token}\n", stderr=""),
    ]
    mgr.clear_logs()
    res_ok = mgr.generate_rds_credentials(
        profile="esocial-db",
        hostname="hcm-esocial.rds.amazonaws.com",
        port=5432,
        region="sa-east-1",
    )
    assert res_ok["success"] is True
    assert res_ok["token"] == secret_token

    logs_joined = "\n".join(mgr.get_logs())
    assert secret_token not in logs_joined
    assert "válido por 15 min" in logs_joined

    # Verifica validações de entrada
    invalid_host = domain.generate_rds_auth_token(profile="esocial-db", hostname="")
    assert invalid_host["success"] is False
    invalid_port = domain.generate_rds_auth_token(profile="esocial-db", hostname="db.local", port="abc")
    assert invalid_port["success"] is False


def test_api_connections_and_save_preferences_empty_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida novos métodos da LogonAwsApi e preservação de porta vazia em save_preferences."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("logon_aws_main_v2", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logon_main)
    monkeypatch.setattr(logon_main.domain, "CONFIG_FILE", tmp_path / "api_config.json")

    api = logon_main.LogonAwsApi(database=db_module.LogonAwsDatabase(tmp_path / "api_test.db"))

    # save_preferences com porta vazia não deve forçar 42586
    pref_res = api.save_preferences({"profile": "esocial-db", "local_port": ""})
    assert pref_res["success"] is True
    cfg = logon_main.domain.load_config()
    assert cfg["profile"] == "esocial-db"
    assert cfg["local_port"] == ""

    # CRUD de conexão via API
    saved = api.save_connection({
        "name": "eSocial PROD",
        "aws_profile": "esocial-db",
        "rds_hostname": "hcm-esocial.rds.amazonaws.com",
        "rds_port": 5432,
        "local_port": 56789,
        "region": "sa-east-1",
    })
    assert saved["success"] is True
    conn_id = saved["connection"]["id"]

    initial = api.get_initial_data()
    assert len(initial["connections"]) == 1
    assert initial["active_connection"]["id"] == conn_id

    deleted = api.delete_connection({"id": conn_id})
    assert deleted["success"] is True
    assert deleted["connections"] == []


def test_db_global_settings_defaults_and_partial_updates(tmp_path: Path) -> None:
    """Valida defaults, validações e atualizações parciais em plugin_logon_aws_settings."""
    db = db_module.LogonAwsDatabase(tmp_path / "settings.db")
    db.init_schema()

    initial = db.get_global_settings()
    assert initial == {"local_port": "", "region": "sa-east-1", "last_profile": ""}

    res1 = db.save_global_settings(local_port=56789, region="sa-east-1", last_profile="esocial-db")
    assert res1["success"] is True
    assert res1["settings"] == {"local_port": 56789, "region": "sa-east-1", "last_profile": "esocial-db"}

    # Atualização parcial apenas de last_profile preserva local_port e region
    res2 = db.save_global_settings(last_profile="seniorx-db")
    assert res2["success"] is True
    assert res2["settings"] == {"local_port": 56789, "region": "sa-east-1", "last_profile": "seniorx-db"}

    # Porta inválida rejeitada
    err = db.save_global_settings(local_port=70000)
    assert err["success"] is False
    assert db.get_global_settings()["local_port"] == 56789


def test_db_profile_rds_configs_upsert_and_retrieval(tmp_path: Path) -> None:
    """Valida UPSERT e recuperação de Host/Porta RDS por profile em plugin_logon_aws_profiles."""
    db = db_module.LogonAwsDatabase(tmp_path / "profiles.db")
    db.init_schema()

    saved1 = db.save_profile_config("esocial-db", "hcm-esocial-db.local", 5432)
    assert saved1["success"] is True
    assert saved1["profile_config"]["rds_hostname"] == "hcm-esocial-db.local"
    assert saved1["profile_config"]["rds_port"] == 5432

    saved2 = db.save_profile_config("seniorx-db", "hcm-seniorx-db.local", 5433)
    assert saved2["success"] is True

    # Atualiza existente via UPSERT
    updated = db.save_profile_config("esocial-db", "novo-esocial.local", 5439)
    assert updated["success"] is True
    assert db.get_profile_config("esocial-db")["rds_hostname"] == "novo-esocial.local"
    assert db.get_profile_config("esocial-db")["rds_port"] == 5439

    all_cfgs = db.get_all_profile_configs()
    assert set(all_cfgs.keys()) == {"esocial-db", "seniorx-db"}

    # Validação de profile vazio e porta inválida
    assert db.save_profile_config("", "host.local")["success"] is False
    assert db.save_profile_config("esocial-db", "host.local", 0)["success"] is False


def test_db_migrate_from_legacy_connections_and_config_json(tmp_path: Path) -> None:
    """Valida migração idempotente de plugin_logon_aws_connections (#280) e config.json legado."""
    # 1. Migração de plugin_logon_aws_connections -> settings + profiles
    db1 = db_module.LogonAwsDatabase(tmp_path / "migrate_conn.db")
    db1.init_schema()
    db1.save_connection(
        name="eSocial PROD",
        aws_profile="esocial-db",
        rds_hostname="hcm-esocial.local",
        rds_port=5432,
        local_port=56789,
        region="sa-east-1",
    )
    db1.save_connection(
        name="SeniorX PROD",
        aws_profile="seniorx-db",
        rds_hostname="hcm-seniorx.local",
        rds_port=5433,
        local_port=56789,
        region="us-east-1",
    )

    migrated = db1.migrate_from_legacy_connections()
    assert migrated == 2
    assert db1.migrate_from_legacy_connections() == 0

    settings = db1.get_global_settings()
    assert settings["local_port"] == 56789
    assert settings["region"] == "us-east-1"
    assert settings["last_profile"] == "seniorx-db"

    all_profiles = db1.get_all_profile_configs()
    assert all_profiles["esocial-db"]["rds_hostname"] == "hcm-esocial.local"
    assert all_profiles["seniorx-db"]["rds_port"] == 5433

    # 2. Migração de config.json legado para settings
    db2 = db_module.LogonAwsDatabase(tmp_path / "migrate_json.db")
    db2.init_schema()
    legacy_cfg = tmp_path / "config.json"
    legacy_cfg.write_text(json.dumps({"profile": "seniorx-db-20", "local_port": 56789}), encoding="utf-8")
    assert db2.migrate_legacy_config(legacy_cfg) is True
    s2 = db2.get_global_settings()
    assert s2["last_profile"] == "seniorx-db-20"
    assert s2["local_port"] == 56789


def test_api_auto_save_global_settings_and_profile_rds_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida endpoints de auto-save da LogonAwsApi e ausência de .db na pasta do plugin."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("logon_aws_main_v3", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logon_main)
    monkeypatch.setattr(logon_main.domain, "CONFIG_FILE", tmp_path / "api_cfg.json")

    api = logon_main.LogonAwsApi(database=db_module.LogonAwsDatabase(tmp_path / "api_autosave.db"))

    g_res = api.save_global_settings({"local_port": 56789, "region": "sa-east-1", "last_profile": "esocial-db"})
    assert g_res["success"] is True
    assert g_res["settings"]["local_port"] == 56789

    p_res = api.save_profile_rds_config({
        "aws_profile": "esocial-db",
        "rds_hostname": "hcm-esocial.local",
        "rds_port": 5432,
    })
    assert p_res["success"] is True
    assert p_res["profile_configs"]["esocial-db"]["rds_hostname"] == "hcm-esocial.local"

    got = api.get_profile_rds_config({"aws_profile": "esocial-db"})
    assert got["success"] is True
    assert got["profile_config"]["rds_hostname"] == "hcm-esocial.local"

    # Troca para outro profile preserva porta global
    g_res2 = api.save_global_settings({"last_profile": "seniorx-db"})
    assert g_res2["settings"]["local_port"] == 56789

    initial = api.get_initial_data()
    assert initial["settings"]["local_port"] == 56789
    assert initial["settings"]["last_profile"] == "seniorx-db"
    assert "esocial-db" in initial["profile_configs"]
    assert list(PLUGIN_DIR.glob("*.db")) == []


def test_ui_html_removed_preset_bar_and_uses_profile_select() -> None:
    """Valida que a barra manual de presets foi removida e substituída pelo seletor de profiles e auto-save."""
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="profileSelect"' in html
    assert 'id="customProfileInput"' in html
    assert 'id="autoSaveBadge"' in html
    assert 'id="connectionSelect"' not in html
    assert 'id="presetNameInput"' not in html


@patch("subprocess.run")
def test_generate_rds_credentials_logs_profile_and_user_without_token(mock_run: MagicMock) -> None:
    """Valida que os logs registram profile e UserId resolvido sem jamais expor o token secreto."""
    secret_token = "SECRET_TOKEN_NEVER_LOG_284"
    mock_run.side_effect = [
        MagicMock(returncode=0, stdout="AROA284XYZ:usuario@senior.com.br\n", stderr=""),
        MagicMock(returncode=0, stdout=f"{secret_token}\n", stderr=""),
    ]
    mgr = domain.AwsTunnelManager()
    mgr.clear_logs()
    res = mgr.generate_rds_credentials(
        profile="seniorx-db-0",
        hostname="hcm-seniorx-db-0.local",
        port=5432,
        region="sa-east-1",
    )
    assert res["success"] is True
    logs_joined = "\n".join(mgr.get_logs())
    assert "Profile: seniorx-db-0" in logs_joined
    assert "AROA284XYZ:usuario@senior.com.br" in logs_joined
    assert secret_token not in logs_joined


def test_save_profile_rds_config_does_not_overwrite_tunnel_last_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida que salvar hosts de múltiplos profiles RDS não sobrescreve o last_profile do túnel SSM."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("logon_aws_main_v4", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logon_main)
    monkeypatch.setattr(logon_main.domain, "CONFIG_FILE", tmp_path / "api_cfg_v4.json")

    api = logon_main.LogonAwsApi(database=db_module.LogonAwsDatabase(tmp_path / "api_v4.db"))
    api.save_global_settings({"local_port": 44586, "region": "sa-east-1", "last_profile": "esocial-db"})

    api.save_profile_rds_config({
        "aws_profile": "seniorx-db-0",
        "rds_hostname": "hcm-seniorx-db-0.local",
        "rds_port": 5432,
    })
    api.save_profile_rds_config({
        "aws_profile": "seniorx-db",
        "rds_hostname": "hcm-seniorx-db.local",
        "rds_port": 5432,
    })

    initial = api.get_initial_data()
    assert initial["settings"]["last_profile"] == "esocial-db"
    assert initial["profile_configs"]["seniorx-db-0"]["rds_hostname"] == "hcm-seniorx-db-0.local"
    assert initial["profile_configs"]["seniorx-db"]["rds_hostname"] == "hcm-seniorx-db.local"


def test_ui_rds_profiles_list_and_clipboard_fallback() -> None:
    """Valida container de blocos RDS por profile e fallback condicional de UTF-8 no clipboard."""
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")

    assert 'id="rdsProfilesList"' in html
    assert 'id="rdsAutoSaveBadge"' in html
    assert 'id="rdsHostInput"' not in html

    assert "tokenTimersByProfile" in js
    assert "rdsSaveTimersByProfile" in js
    assert "renderRdsProfilesList" in js
    assert "if (!copied &&" in js


def test_db_migrate_adds_display_name_column_preserving_existing_rows(tmp_path: Path) -> None:
    """Valida migração idempotente ALTER TABLE para coluna display_name preservando registros prévios."""
    import sqlite3

    db_path = tmp_path / "legacy_v16.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE plugin_logon_aws_profiles (
            aws_profile TEXT PRIMARY KEY,
            rds_hostname TEXT NOT NULL DEFAULT '',
            rds_port INTEGER NOT NULL DEFAULT 5432,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        "INSERT INTO plugin_logon_aws_profiles (aws_profile, rds_hostname, rds_port) VALUES (?, ?, ?)",
        ("esocial-db", "hcm-esocial-db.local", 5432),
    )
    conn.commit()
    conn.close()

    db = db_module.LogonAwsDatabase(db_path)
    db.init_schema()
    db.init_schema()  # deve ser idempotente

    cfg = db.get_profile_config("esocial-db")
    assert cfg is not None
    assert cfg["rds_hostname"] == "hcm-esocial-db.local"
    assert cfg["rds_port"] == 5432
    assert cfg["display_name"] == ""


def test_db_and_api_display_name_persistence_and_partial_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida persistência de display_name e preservação quando chamadas omitem o apelido."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("logon_aws_main_v5", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(logon_main)
    monkeypatch.setattr(logon_main.domain, "CONFIG_FILE", tmp_path / "api_cfg_v5.json")

    db = db_module.LogonAwsDatabase(tmp_path / "api_v5.db")
    api = logon_main.LogonAwsApi(database=db)

    res = api.save_profile_rds_config({
        "aws_profile": "seniorx-db-0",
        "display_name": "SeniorX DB 0 (Réplica)",
        "rds_hostname": "hcm-seniorx-db-0-rr.chj16mrd3hhq.sa-east-1.rds.amazonaws.com",
        "rds_port": 5432,
    })
    assert res["success"] is True
    assert res["profile_config"]["display_name"] == "SeniorX DB 0 (Réplica)"

    # Atualização parcial sem display_name deve preservar o apelido salvo
    res_partial = api.save_profile_rds_config({
        "aws_profile": "seniorx-db-0",
        "rds_hostname": "hcm-seniorx-db-0-rr.novo.sa-east-1.rds.amazonaws.com",
        "rds_port": 5433,
    })
    assert res_partial["success"] is True
    assert res_partial["profile_config"]["display_name"] == "SeniorX DB 0 (Réplica)"
    assert res_partial["profile_config"]["rds_port"] == 5433


def test_ui_app_js_supports_display_name_and_short_host_badge() -> None:
    """Valida presença dos helpers e elementos de apelido e chip de host curto em ui/app.js."""
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert "extractShortRdsHost" in js
    assert "rdsAlias_" in js
    assert "rdsHostBadge_" in js
    assert "rdsTitle_" in js
    assert "updateProfileCardHeaderLive" in js


def test_frozen_path_resolution_and_readonly_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida resolução via sys._MEIPASS e save_config no-op quando em modo frozen."""
    fake_meipass = tmp_path / "_internal"
    fake_meipass.mkdir(parents=True)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)

    assert domain.is_frozen_mode() is True
    assert domain.get_plugin_dir() == fake_meipass.resolve()
    assert domain.save_config({"profile": "blocked", "local_port": 9999}) is False
    assert not (tmp_path / "config.json").exists()


def test_check_cli_prerequisites_all_scenarios(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida diagnóstico de pré-requisitos CLI externos nos quatro cenários possíveis."""
    monkeypatch.setattr(domain, "_find_cli_binary", lambda cmd, fallbacks: f"/usr/bin/{cmd}")
    both_ok = domain.check_cli_prerequisites()
    assert both_ok["all_ok"] is True
    assert both_ok["missing"] == []
    assert both_ok["aws_cli"]["installed"] is True
    assert both_ok["session_manager_plugin"]["installed"] is True

    monkeypatch.setattr(
        domain,
        "_find_cli_binary",
        lambda cmd, fallbacks: "" if cmd == "aws" else "/usr/bin/session-manager-plugin",
    )
    only_ssm = domain.check_cli_prerequisites()
    assert only_ssm["all_ok"] is False
    assert only_ssm["missing"] == ["AWS CLI v2"]

    monkeypatch.setattr(
        domain,
        "_find_cli_binary",
        lambda cmd, fallbacks: "/usr/bin/aws" if cmd == "aws" else "",
    )
    only_aws = domain.check_cli_prerequisites()
    assert only_aws["all_ok"] is False
    assert only_aws["missing"] == ["AWS Session Manager Plugin"]

    monkeypatch.setattr(domain, "_find_cli_binary", lambda cmd, fallbacks: "")
    none_ok = domain.check_cli_prerequisites()
    assert none_ok["all_ok"] is False
    assert none_ok["missing"] == ["AWS CLI v2", "AWS Session Manager Plugin"]


def _load_updater_module():
    spec_u = importlib.util.spec_from_file_location("logon_aws_updater_test", PLUGIN_DIR / "updater.py")
    mod = importlib.util.module_from_spec(spec_u)
    spec_u.loader.exec_module(mod)
    return mod


def test_updater_noop_outside_standalone_and_semver(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auto-updater não faz rede fora do standalone e compara SemVer corretamente."""
    updater = _load_updater_module()
    monkeypatch.delattr(sys, "frozen", raising=False)

    def _boom(*args, **kwargs):
        raise AssertionError("urlopen não deveria ser chamado fora do modo standalone")

    monkeypatch.setattr(updater.urllib.request, "urlopen", _boom)
    res = updater.check_for_updates(plugin_dir=PLUGIN_DIR)
    assert res["standalone"] is False
    assert res["update_available"] is False

    assert updater.parse_semver("v1.10.0") == (1, 10, 0)
    assert updater.is_newer_version("1.10.0", "1.7.0") is True
    assert updater.is_newer_version("1.7.0", "1.7.0") is False
    assert updater.is_newer_version("1.6.9", "1.7.0") is False


def test_updater_check_for_updates_from_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida parse do catalog.json raw em modo standalone e montagem da URL do instalador."""
    updater = _load_updater_module()
    (tmp_path / "plugin.json").write_text(json.dumps({"version": "1.6.0"}), encoding="utf-8")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    catalog_payload = json.dumps({
        "plugins": [
            {"id": "outro-plugin", "version": "9.9.9"},
            {"id": "logon-aws", "version": "1.10.0"},
        ]
    }).encode("utf-8")

    mock_resp = MagicMock()
    mock_resp.read.return_value = catalog_payload
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, timeout=8: mock_resp)
    res = updater.check_for_updates(plugin_dir=tmp_path)

    assert res["standalone"] is True
    assert res["update_available"] is True
    assert res["current_version"] == "1.6.0"
    assert res["latest_version"] == "1.10.0"
    assert res["download_url"] == (
        "https://github.com/rodrigolessadev/toolbox-plugins/releases/download/"
        "logon-aws-1.10.0/LogonAWS-Setup-1.10.0.exe"
    )
    assert res["error"] is None


def test_updater_download_and_apply_validates_url_and_launches_silent_inno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rejeita URLs não oficiais e executa instalador baixado com flags silenciosas do Inno Setup."""
    updater = _load_updater_module()

    bad = updater.download_and_apply_update(
        download_url="https://evil.example.com/LogonAWS-Setup-1.7.0.exe",
        version="1.7.0",
        temp_dir=tmp_path,
    )
    assert bad["success"] is False

    chunks = [b"MZ_FAKE_INSTALLER_BYTES", b""]
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.read.side_effect = chunks
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, timeout=120: mock_resp)

    popen_calls = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda cmd, **kwargs: popen_calls.append((cmd, kwargs)))
    exited = []

    res = updater.download_and_apply_update(
        download_url=(
            "https://github.com/rodrigolessadev/toolbox-plugins/releases/download/"
            "logon-aws-1.7.0/LogonAWS-Setup-1.7.0.exe"
        ),
        version="1.7.0",
        temp_dir=tmp_path,
        on_before_exit=lambda: exited.append(True),
    )

    assert res["success"] is True
    expected_exe = tmp_path / "LogonAWS-Setup-1.7.0.exe"
    assert expected_exe.is_file()
    assert len(popen_calls) == 1
    cmd_args, _ = popen_calls[0]
    assert cmd_args == [str(expected_exe), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
    assert exited == [True]


def test_api_exposes_prerequisites_and_standalone_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida novos campos e endpoints de pré-requisitos e standalone update na LogonAwsApi."""
    spec_main = importlib.util.spec_from_file_location("logon_aws_main_v6", PLUGIN_DIR / "main.py")
    logon_main = importlib.util.module_from_spec(spec_main)
    spec_main.loader.exec_module(logon_main)

    monkeypatch.setattr(logon_main.domain, "CONFIG_FILE", tmp_path / "api_cfg_v6.json")
    monkeypatch.setattr(
        logon_main.domain,
        "check_cli_prerequisites",
        lambda: {"aws_cli": {"installed": True}, "session_manager_plugin": {"installed": True}, "missing": [], "all_ok": True},
    )

    db = db_module.LogonAwsDatabase(tmp_path / "api_v6.db")
    api = logon_main.LogonAwsApi(database=db)

    initial = api.get_initial_data()
    assert "prerequisites" in initial
    assert initial["prerequisites"]["all_ok"] is True
    assert "standalone_mode" in initial
    assert initial["app_version"]

    prereq_res = api.get_prerequisites_status()
    assert prereq_res["success"] is True
    assert prereq_res["all_ok"] is True

    update_res = api.check_standalone_update()
    assert update_res["standalone"] is False
    assert update_res["update_available"] is False


def test_standalone_packaging_ui_and_release_workflow_structure() -> None:
    """Valida presença dos banners na UI, scripts packaging e job condicional em release.yml."""
    html = (PLUGIN_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js = (PLUGIN_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    assert 'id="updateBanner"' in html
    assert 'id="prereqBanner"' in html
    assert "handleInstallStandaloneUpdate" in js
    assert "renderPrerequisitesBanner" in js

    pkg_dir = PLUGIN_DIR / "packaging"
    assert (pkg_dir / "requirements-standalone.txt").is_file()
    build_script = (pkg_dir / "build_standalone.py").read_text(encoding="utf-8")
    iss_script = (pkg_dir / "installer.iss").read_text(encoding="utf-8")
    assert "--onedir" in build_script
    assert "PrivilegesRequired=lowest" in iss_script
    assert "AppMutex=LogonAWSStandaloneMutex" in iss_script
    assert "/SILENT" not in iss_script or "OutputBaseFilename=LogonAWS-Setup-{#AppVersion}" in iss_script
    assert "OutputBaseFilename=LogonAWS-Setup-{#AppVersion}" in iss_script

    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "build-standalone-windows:" in workflow
    assert "if: needs.build.outputs.plugin_id == 'logon-aws'" in workflow
    assert "runs-on: windows-latest" in workflow
    assert "LogonAWS-Setup-${{ needs.build.outputs.plugin_version }}.exe" in workflow


def test_taskbar_icon_deduplication_and_retry_and_disconnect() -> None:
    """Valida cache _last_taskbar_icon_connected no polling, retry quando retorna False e force no disconnect."""
    mgr = domain.AwsTunnelManager()

    # 1. Falha inicial (False) NÃO trava o cache -> próximo poll tenta novamente
    with patch.object(domain, "set_window_taskbar_icon", side_effect=[False, True, True]) as mock_icon:
        mgr.get_status(42586)
        assert mgr._last_taskbar_icon_connected is None
        mgr.get_status(42586)
        assert mgr._last_taskbar_icon_connected is False
        # Mesmo estado e última atualização bem-sucedida -> não chama novamente
        mgr.get_status(42586)
        assert mock_icon.call_count == 2

    # 2. Transição False -> True -> False dispara apenas nas mudanças
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mgr.process = mock_proc
    with (
        patch.object(domain, "is_port_open", return_value=True),
        patch.object(domain, "set_window_taskbar_icon", return_value=True) as mock_icon,
    ):
        mgr.get_status(42586)
        mgr.get_status(42586)
        assert mock_icon.call_count == 1
        assert mock_icon.call_args.args == (True,)
        assert mgr._last_taskbar_icon_connected is True

    # 3. stop_tunnel e stop_all forçam atualização para False
    with (
        patch.object(domain, "terminate_process_tree"),
        patch.object(domain, "set_window_taskbar_icon", return_value=True) as mock_icon,
    ):
        mgr.stop_tunnel()
        assert mgr._last_taskbar_icon_connected is False
        mock_icon.assert_called_with(False)

        mock_icon.reset_mock()
        mgr.stop_all()
        mock_icon.assert_called_once_with(False)
        assert mgr._last_taskbar_icon_connected is False


def test_standalone_build_hidden_imports_and_sqlite_validation(tmp_path: Path) -> None:
    """Garante hidden imports da stdlib no PyInstaller e validação de sqlite3.dll/_sqlite3.pyd no Windows."""
    import importlib.util

    build_path = PLUGIN_DIR / "packaging" / "build_standalone.py"
    spec = importlib.util.spec_from_file_location("logon_aws_build_standalone", build_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    staged = tmp_path / "plugin.json"
    staged.write_text('{"version": "1.7.2"}', encoding="utf-8")
    cmd = mod.build_pyinstaller_cmd(staged, tmp_path / "dist", tmp_path / "work")

    hidden_imports = [
        cmd[i + 1] for i, token in enumerate(cmd) if token == "--hidden-import" and i + 1 < len(cmd)
    ]
    for required_mod in ("sqlite3", "_sqlite3", "configparser", "urllib.request", "webbrowser"):
        assert required_mod in hidden_imports, f"Hidden import ausente: {required_mod}"

    # Bundle Windows sem sqlite3.dll/_sqlite3.pyd deve falhar explicitamente
    bundle = tmp_path / "dist" / "LogonAWS"
    internal = bundle / "_internal"
    internal.mkdir(parents=True)
    (bundle / "LogonAWS.exe").write_bytes(b"exe")
    with pytest.raises(RuntimeError, match="sqlite3\\.dll"):
        mod.validate_windows_bundle(bundle)

    (internal / "sqlite3.dll").write_bytes(b"dll")
    with pytest.raises(RuntimeError, match="_sqlite3\\.pyd"):
        mod.validate_windows_bundle(bundle)

    (internal / "_sqlite3.pyd").write_bytes(b"pyd")
    mod.validate_windows_bundle(bundle)
